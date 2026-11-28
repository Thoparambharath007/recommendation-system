"""Conservative local plans for fully recognized requests; unknown words defer."""
import re
from request_guard import (explicit_constraints, requested_sort, literal, MATERIALS as MATERIAL_REGEX, BUDGET_RE, BETWEEN_RE,
    SLEEVE_RE, SLEEVE_SHORTHAND_RE, NECKLINE_RE, POCKET_RE, FIT_RE, STYLE_RE, CHEAP_WORDS, RATING_SORT_WORDS, REVIEW_SORT_WORDS, brand_matches)
from request_policy import COLOR_PATTERN
from product_enrichment import SIZE_RE

MATERIALS=MATERIAL_REGEX.split('|')
PATTERNS={'plain':'plain','solid':'plain','checked':'checked_plaid','checkered':'checked_plaid','plaid':'checked_plaid','check':'checked_plaid','checks':'checked_plaid','floral':'floral','camouflage':'camouflage','camo':'camouflage','polka dot':'polka_dot','polka-dot':'polka_dot','graphic print':'graphic_print','color block':'color_block','colour block':'color_block','other pattern':'other',
    'graphic':'graphic_print','graphic tee':'graphic_print','tie dye':'tie_dye','tie-dye':'tie_dye','tie dyed':'tie_dye','tie-dyed':'tie_dye',
    'all over print':'all_over_print','all-over print':'all_over_print','allover print':'all_over_print','3d print':'all_over_print','3d printed':'all_over_print',
    'raglan':'raglan','baseball tee':'raglan','ringer':'ringer','text print':'text_print','slogan':'text_print','small logo':'small_logo',
    'tiedye':'tie_dye',
    'without print':'plain','without prints':'plain','no print':'plain','no prints':'plain','non printed':'plain','non-printed':'plain','not printed':'plain','no logo':'plain','without logo':'plain','no graphic':'plain','without graphic':'plain'}

# The occasion and context words that the LLM contract (search_intent.SYSTEM) says to ignore.
OCCASION_WORDS=(r'\b(?:party|parties|wedding|weddings|beach|holiday|holidays|vacation|trip|gym|college|interview|'
    r'festival|birthday|date night|date|concert|work from home)\b')
# Politeness, request verbs, urgency, everyday wear and who the shirt is for: never catalog attributes.
FILLER_WORDS=(r"\b(?:pls|plz|kindly|thanks|thank you|asap|urgent|urgently|today|now|suggest|recommend|search|searching|"
    r"get|give|buy|purchase|order|help|can|could|would|you|u|something|daily wear|daily|everyday|regular wear|"
    r"my|brother|bro|dad|father|son|husband|boyfriend|friend|him|myself|gift|good|nice|new|one|pair|"
    # Hinglish: "mujhe ... chahiye", "dikhao", "mere bhai ke liye", "koi accha sa".
    r"mujhe|muje|chahiye|chaiye|dikhao|dikha|dikhaao|do|de|dena|yaar|yar|bhai|bhaiya|koi|accha|acha|achha|sa|si|batao|"
    r"ke liye|ke|liye|mere|mera|meri|hai|hain|wala|wali|wale)\b")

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
    text=query;clauses=[]
    # Keep the first brand here (others defer to the LLM); request_guard re-checks every brand.
    found=brand_matches(query,brands)
    if found:
        brand=found[0].group()
        clauses.append('lower(trim(brand)) = '+literal(brand.lower()))
        text=re.sub(r'(?<!\w)'+re.escape(brand)+r'(?!\w)',' ',text,flags=re.I)
    # Rating phrases must not be mistaken for currency-free price bounds.
    rating=re.search(r'\b(?:rated\s+)?(?:at least|minimum)\s+(\d(?:\.\d+)?)\s*(?:stars?|rating)\b',text,re.I)
    if rating:
        clauses.append('average_rating >= '+rating[1]);text=text[:rating.start()]+' '+text[rating.end():]
    try:filters=explicit_constraints(text);sort=requested_sort(text)
    except ValueError:return None
    fits=FIT_RE.search(text)
    if fits:
        clauses.append('lower(fit_type) = '+literal(fits.group().lower()));text=text[:fits.start()]+' '+text[fits.end():]
    remaining=COLOR_PATTERN.sub(' ',text)
    # Design names first, so "small logo" is not read as size "small".
    remaining=re.sub(r'\b(?:'+'|'.join(re.escape(p) for p in sorted(PATTERNS,key=len,reverse=True))+r')\b',' ',remaining,flags=re.I)
    remaining=SIZE_RE.sub(' ',remaining)
    patterns=[r'\b(?:'+'|'.join(MATERIALS)+r')\b',
              r'\b(?:horizontal|vertical|diagonal|horizontally|vertically|diagonally)\s+(?:striped|stripes)\b',
              r'\b(?:'+'|'.join(re.escape(p) for p in sorted(PATTERNS,key=len,reverse=True))+r'|striped|stripes|stripe)\b',
              SLEEVE_RE.pattern,SLEEVE_SHORTHAND_RE.pattern,NECKLINE_RE.pattern,
              POCKET_RE.pattern,
              BETWEEN_RE.pattern,BUDGET_RE.pattern,
              # Style words are enforced by explicit_constraints (style or title).
              STYLE_RE.pattern,
              # Occasion and context words are not catalog attributes; the LLM contract ignores them too.
              OCCASION_WORDS,FILLER_WORDS,
              # "button shirt" / "button-down shirt" name the garment itself.
              r'\bbutton(?:ed)?[\s-]*(?:down|up|front)?(?=[\s-]*shirts?\b)',
              r'\b(?:'+CHEAP_WORDS+'|'+RATING_SORT_WORDS+'|'+REVIEW_SORT_WORDS+r')\b',
              r"\b(?:show|me|find|it|is|i|i'm|im|need|want|looking|a|an|the|that|are|shirts?|t[ -]?shirts?|tshirts?|tee[ -]?shirts?|tees?|please|with|within|in|for|wear|size|sizes|budget|my|pure|only|and|or|not|no|without|except|excluding|exclude|avoid|men's|mens|men|man|male|colou?r|colou?red|some|options|all|any)\b"]
    for pattern in patterns:remaining=re.sub(pattern,' ',remaining,flags=re.I)
    if re.search(r'[\w]',remaining):return None
    if clauses and re.search(r'\bor\b',text,re.I):return None
    clauses.extend(filters.values())
    sql='SELECT parent_asin FROM shirts'+(' WHERE '+' AND '.join('('+c+')' for c in clauses) if clauses else '')
    return {'sql':sql,'sort':sort,'unsupported':[],'explanation':'Applied the explicitly requested catalog constraints.'}
