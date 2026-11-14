"""Conservative local plans for fully recognized requests; unknown words defer."""
import re
from request_guard import explicit_constraints, requested_sort, literal, MATERIALS as MATERIAL_REGEX, BUDGET_RE, BETWEEN_RE, SLEEVE_RE, NECKLINE_RE, POCKET_RE, attribute_spans, inside_attribute
from request_policy import COLOR_PATTERN
from product_enrichment import SIZE_RE

MATERIALS=MATERIAL_REGEX.split('|')
PATTERNS={'plain':'plain','solid':'plain','checked':'checked_plaid','checkered':'checked_plaid','plaid':'checked_plaid','check':'checked_plaid','checks':'checked_plaid','floral':'floral','camouflage':'camouflage','camo':'camouflage','polka dot':'polka_dot','polka-dot':'polka_dot','graphic print':'graphic_print','color block':'color_block','colour block':'color_block','other pattern':'other',
    'graphic':'graphic_print','graphic tee':'graphic_print','tie dye':'tie_dye','tie-dye':'tie_dye','tie dyed':'tie_dye','tie-dyed':'tie_dye',
    'all over print':'all_over_print','all-over print':'all_over_print','allover print':'all_over_print','3d print':'all_over_print','3d printed':'all_over_print',
    'raglan':'raglan','baseball tee':'raglan','ringer':'ringer','text print':'text_print','slogan':'text_print','small logo':'small_logo'}

def unsupported_requirements(query):
    rules=[('delivery',r'\b(?:deliver(?:y|ed)?|shipping|arrive[sd]?)\b'),
           ('live stock',r'\b(?:in[ -]stock|live stock|stock availability|available now)\b'),
           ('button color',r'\bbutton\s+colou?rs?\b|\bbuttons?\s+(?:in|of|that are|which are|should be|must be|coloured|colored)\b|\bbuttons\b(?![\s-]*(?:down|up|front)?[\s-]*shirts?\b).*\b(?:colou?r|black|white|red|blue|gold|golden|silver|brown|wooden|metal|pearl)\b|\b(?:black|white|red|blue|gold|golden|silver|brown|wooden|metal|pearl|contrast)\s+buttons?\b(?![\s-]*(?:down|up|front)?[\s-]*shirts?\b)'),
           ('waterproof certification',r'\bwaterproof\b'),('wrinkle resistance',r'\bwrinkle[ -]free\b'),
           ('certification',r'\b(?:certified|certification|organic|skin[ -]free)\b'),
           ('numeric collar sizing',r'\bsize\s+\d+(?:\.\d+)?\b'),
           ('sleeveless construction',r'\bsleeveless\b'),
           ('exact material percentage',r'\b\d+(?:\.\d+)?\s*%\s*(?:'+'|'.join(MATERIALS)+r')\b'),
           ('body measurement sizing',r'\b(?:my chest|chest measures|my measurements)\b')]
    return [name for name,pattern in rules if re.search(pattern,query,re.I)]

def local_plan(query,brands):
    # A local plan is allowed only when every meaningful word is recognized.
    # Keep unknown concepts, qualified fits, and complex cross-field OR for the LLM.
    text=query;clauses=[];spans=attribute_spans(query)
    lowered=query.lower()
    for brand in sorted(brands,key=len,reverse=True):
        if not brand.strip():continue
        # Fast skip: a brand can only match if its text occurs in the request (avoids compiling ~20k regexes).
        if brand.lower() not in lowered:continue
        # Catalog brand names can collide with ordinary attributes ("Cotton").
        # Such words mean the attribute unless the user explicitly names a brand.
        if (brand.lower() in MATERIALS or brand.lower() in PATTERNS or COLOR_PATTERN.fullmatch(brand)) and not re.search(r'\bbrand\s+'+re.escape(brand)+r'\b',query,re.I):
            continue
        regex=r'(?<!\w)'+re.escape(brand)+r'(?!\w)'
        found=re.search(regex,query,re.I)
        if found and inside_attribute(found,spans,query,brand):continue
        if re.search(regex,text,re.I):
            clauses.append('lower(trim(brand)) = '+literal(brand.lower()))
            text=re.sub(regex,' ',text,flags=re.I);break
    # Rating phrases must not be mistaken for currency-free price bounds.
    rating=re.search(r'\b(?:rated\s+)?(?:at least|minimum)\s+(\d(?:\.\d+)?)\s*(?:stars?|rating)\b',text,re.I)
    if rating:
        clauses.append('average_rating >= '+rating[1]);text=text[:rating.start()]+' '+text[rating.end():]
    try:filters=explicit_constraints(text);sort=requested_sort(text)
    except ValueError:return None
    fits=re.search(r'\b(?:(?:extra slim|super slim|regular|slim|relaxed|loose|athletic|classic|heritage|modern|muscle|skinny|standard|straight|tailored) fit|fitted|oversized|tapered)\b',text,re.I)
    if fits:
        clauses.append('lower(fit_type) = '+literal(fits.group().lower()));text=text[:fits.start()]+' '+text[fits.end():]
    remaining=COLOR_PATTERN.sub(' ',text)
    remaining=SIZE_RE.sub(' ',remaining)
    patterns=[r'\b(?:'+'|'.join(MATERIALS)+r')\b',
              r'\b(?:horizontal|vertical|diagonal|horizontally|vertically|diagonally)\s+(?:striped|stripes)\b',
              r'\b(?:'+'|'.join(re.escape(p) for p in sorted(PATTERNS,key=len,reverse=True))+r'|striped|stripes|stripe)\b',
              SLEEVE_RE.pattern,NECKLINE_RE.pattern,
              POCKET_RE.pattern,
              BETWEEN_RE.pattern,BUDGET_RE.pattern,
              # Style words are enforced by explicit_constraints (style or title).
              r'\b(?:formal|casual|business|party|dress)\b',
              # "button shirt" / "button-down shirt" name the garment itself.
              r'\bbutton(?:ed)?[\s-]*(?:down|up|front)?(?=[\s-]*shirts?\b)',
              r'\b(?:cheapest|cheaper|cheap|budget[ -]friendly|budget(?=\s+(?:shirts?|t[ -]?shirts?|tshirts?|tees?|options?|picks?))|on a budget|affordable|inexpensive|low[ -]cost|low[ -]priced?|economical|economic|pocket[ -]friendly|value for money|lowest[ -]price|least expensive|highest[ -]rated|highest[ -]rating|best[ -]rated|top[ -]rated|most[ -]reviewed|most popular|most ratings)\b',
              r"\b(?:show|me|find|i|i'm|im|need|want|looking|a|an|the|that|are|shirts?|t[ -]?shirts?|tshirts?|tee[ -]?shirts?|tees?|please|with|within|in|for|wear|size|sizes|budget|my|pure|only|and|or|not|no|without|except|excluding|exclude|avoid|men's|mens|men|man|male|colou?r|colou?red|some|options|all|any)\b"]
    for pattern in patterns:remaining=re.sub(pattern,' ',remaining,flags=re.I)
    if re.search(r'[\w]',remaining):return None
    if clauses and re.search(r'\bor\b',text,re.I):return None
    clauses.extend(filters.values())
    sql='SELECT parent_asin FROM shirts'+(' WHERE '+' AND '.join('('+c+')' for c in clauses) if clauses else '')
    return {'sql':sql,'sort':sort,'unsupported':[],'explanation':'Applied the explicitly requested catalog constraints.'}
