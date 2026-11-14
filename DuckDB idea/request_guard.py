"""Application-owned constraints for explicit, supported request wording."""
import re
from query_engine import validate_sql
import sqlglot
from sqlglot import exp
from request_policy import ALIASES, COLOR_PATTERN, color_matches, DENIM_AS_COLOR
from product_enrichment import SIZE_RE, canonical_size

NEGATION=re.compile(r'\b(?:not|no|without|except|excluding|exclude|avoid)\s+(?:a\s+|any\s+|the\s+)?$',re.I)
MATERIALS=r'cotton|polyester|linen|nylon|viscose|rayon|spandex|elastane|silk|wool|modal|bamboo|canvas|cashmere|chambray|corduroy|denim|flannel|fleece|jersey|lace|lycra|lyocell|oxford|poplin|satin|seersucker|twill|velvet'
COMPARATORS={'no more than':'<=','under':'<','below':'<','less than':'<','up to':'<=','within':'<=','at most':'<=',
             'over':'>','above':'>','more than':'>','at least':'>=',
             'budget of':'<=','budget is':'<=','budget':'<='}
AMOUNT=r'([0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?)'
CURRENCY_PREFIX=r'(₹|\$|rs\.?|inr|usd)?'
CURRENCY_SUFFIX=r'(rupees?|inr|rs\.?|usd|dollars?)?'
BUDGET_RE=re.compile(r'\b(no more than|under|below|less than|up to|within|at most|over|above|more than|at least|budget of|budget is|budget)\s*'+CURRENCY_PREFIX+r'\s*'+AMOUNT+r'\s*'+CURRENCY_SUFFIX,re.I)
BETWEEN_RE=re.compile(r'\bbetween\s*'+CURRENCY_PREFIX+r'\s*'+AMOUNT+r'\s*'+CURRENCY_SUFFIX+r'\s*(?:and|to|-)\s*'+CURRENCY_PREFIX+r'\s*'+AMOUNT+r'\s*'+CURRENCY_SUFFIX,re.I)
# Size words that describe a feature rather than a garment size ("medium weight").
SIZE_NOUN=re.compile(r'\s+(?:pockets?|prints?|buttons?|checks?|collars?|weight|logos?|patterns?|stripes?|designs?|graphics?|motifs?|flowers?|florals?|dots?|plaids?)\b',re.I)
# 'check' is also a verb ("check out", "check if"); only the pattern sense filters.
CHECK_VERB=re.compile(r'\s+(?:out|if|whether|this|these|that|those|my|the|it|them)\b',re.I)

SLEEVE_RE=re.compile(r'(?<![\w/])(?:full|long|half|short|3/4|three[ -]quarter)(?:[ -]length)?[ -]?sleeve(?:d|s)?\b',re.I)
NECKLINE_RE=re.compile(r'\b(?:v[ -]?neck(?:ed|s)?|crew[ -]?neck(?:ed|s)?|round[ -]neck(?:ed)?|scoop[ -]neck(?:ed)?|mock[ -]neck|turtle[ -]?neck|boat[ -]neck)\b',re.I)
NECKLINES={'v':'v_neck','crew':'crew','round':'crew','scoop':'scoop','mock':'mock_neck','turtle':'mock_neck','boat':'boat'}

def sleeve_value(text):
    text=text.lower()
    if text.startswith(('full','long')):return 'full'
    if text.startswith(('half','short')):return 'half'
    return 'three_quarter'

def neckline_value(text):
    return NECKLINES[re.match(r'[a-z]+',text.lower()).group()]

PATTERN_WORDS={'plain':'plain','solid':'plain','checked':'checked_plaid','checkered':'checked_plaid','plaid':'checked_plaid',
        'checks':'checked_plaid','check':'checked_plaid',
        'floral':'floral','polka dot':'polka_dot','polka-dot':'polka_dot','camouflage':'camouflage',
        'horizontal stripes':'horizontal_stripes','horizontal striped':'horizontal_stripes','horizontally striped':'horizontal_stripes',
        'vertical stripes':'vertical_stripes','vertical striped':'vertical_stripes','vertically striped':'vertical_stripes',
        'diagonal stripes':'diagonal_stripes','diagonal striped':'diagonal_stripes','diagonally striped':'diagonal_stripes',
        'other pattern':'other','camo':'camouflage',
        'color block':'color_block','colour block':'color_block','graphic print':'graphic_print',
        # T-shirt designs.
        'graphic':'graphic_print','graphic tee':'graphic_print','tie dye':'tie_dye','tie-dye':'tie_dye','tie dyed':'tie_dye','tie-dyed':'tie_dye',
        'all over print':'all_over_print','all-over print':'all_over_print','allover print':'all_over_print','3d print':'all_over_print','3d printed':'all_over_print',
        'raglan':'raglan','baseball tee':'raglan','ringer':'ringer','text print':'text_print','slogan':'text_print','small logo':'small_logo'}
POCKET_RE=re.compile(r'\b(?:without|no|zero|0|one|single|1|two|double|2)\s+pockets?\b|\bwith\s+(?:a\s+|one\s+)?(?:chest\s+|front\s+)?pockets?\b|\bpocket(?:ed)?\s+(?:tees?|t[ -]?shirts?|shirts?)\b',re.I)
GARMENT_WORDS=re.compile(r'\b(?:t[ -]?shirts?|tee[ -]?shirts?|tshirts?|tees?|shirts?)\b',re.I)

def attribute_spans(query):
    """Spans of recognized attribute/garment wording. A catalog brand that merely
    repeats such words ('Tee', 'Dye', 'Black') is not inferred as a brand."""
    spans=[(m.start(),m.end()) for m in color_matches(query)]
    for regex in (re.compile(r'\b(?:'+MATERIALS+r')\b',re.I),SLEEVE_RE,NECKLINE_RE,GARMENT_WORDS,POCKET_RE,
                  re.compile(r'\b(?:'+'|'.join(re.escape(x) for x in sorted(PATTERN_WORDS,key=len,reverse=True))+r'|striped|stripes|stripe)\b',re.I)):
        spans+=[(m.start(),m.end()) for m in regex.finditer(query)]
    return spans

def inside_attribute(match,spans,query,brand):
    if re.search(r'\bbrand\s+'+re.escape(brand)+r'\b',query,re.I):return False
    return any(a<=match.start() and match.end()<=b for a,b in spans) or any(max(a,match.start())<min(b,match.end()) for a,b in spans)

def requested_sort(query):
    choices=[]
    for sort,pattern in [
        ('lowest_price',r'cheapest|cheaper|cheap|budget[ -]friendly|budget(?=\s+(?:shirts?|t[ -]?shirts?|tshirts?|tees?|options?|picks?))|on a budget|affordable|inexpensive|low[ -]cost|low[ -]priced?|economical|economic|pocket[ -]friendly|value for money|lowest[ -]price|least expensive|price\s+(?:low to high|ascending)'),
        ('highest_rating',r'highest[ -]rated|highest[ -]rating|best[ -]rated|top[ -]rated'),
        ('most_reviewed',r'most[ -]reviewed|most popular|most ratings')]:
        for m in re.finditer(r'\b(?:'+pattern+r')\b',query,re.I):
            if not NEGATION.search(query[:m.start()]):choices.append(sort)
    if len(set(choices))>1:raise ValueError('Choose one sort order: cheapest, highest rated, or most reviewed.')
    return choices[0] if choices else 'recommended'

def literal(value):
    return exp.Literal.string(value).sql(dialect='duckdb')

def token(field,value,delimiter):
    return f"contains({literal(delimiter)} || lower(coalesce({field},'')) || {literal(delimiter)}, {literal(delimiter+value.lower()+delimiter)})"

def terms(query,matches,field,make):
    """Support conjunctions/alternatives, reject ambiguous mixed grouping."""
    matches=list(matches)
    if not matches:return None
    clauses=[];joins=[];negative=[]
    for i,m in enumerate(matches):
        neg=bool(NEGATION.search(query[:m.start()]))
        clause=make(m)
        clauses.append('NOT ('+clause+')' if neg else clause);negative.append(neg)
        if i:
            span=query[matches[i-1].end():m.start()]
            joins.append('OR' if re.search(r'\bor\b',span,re.I) else 'AND')
    if len(set(joins))>1 or ('OR' in joins and any(negative)):
        raise ValueError(f'Ambiguous {field} alternatives; use a simple AND or OR request.')
    join=joins[0] if joins else 'AND'
    return '('+f' {join} '.join(dict.fromkeys(clauses))+')'

def explicit_constraints(query,brands=()):
    filters={}
    color=terms(query,color_matches(query),'color',
        lambda m:token('color',ALIASES.get(m.group().lower(),m.group().lower()),'|'))
    if color:filters['color']=color
    materials=MATERIALS
    def fabric_matches(text):
        # 'denim blue' / 'denim colour' names a shade, not the material.
        return [m for m in re.finditer(r'\b(?:'+materials+r')\b',text,re.I)
                if m.group().lower()!='denim' or not DENIM_AS_COLOR.match(text[m.end():])]
    fabric=terms(query,fabric_matches(query),'fabric',lambda m:token('fabric',m.group().lower(),';'))
    if fabric:filters['fabric']=fabric
    # Bare one-letter sizes must be uppercase; lowercase sizes need explicit context.
    sizes=[m for m in SIZE_RE.finditer(query) if re.search(r'\bsize(?:s)?\s*[:=]?\s*$',query[:m.start()],re.I)
           or re.fullmatch(r'(?:XXS|XS|S|M|L|XL|XXL|[3-8]XL)(?: Tall)?',m.group())
           or (len(m.group())>1 and canonical_size(m.group()) and not SIZE_NOUN.match(query[m.end():]))]
    size=terms(query,sizes,'size',lambda m:token('sizes',canonical_size(m.group()),'|'))
    if size:filters['sizes']=size
    sleeve=terms(query,SLEEVE_RE.finditer(query),'sleeve',lambda m:'sleeve = '+literal(sleeve_value(m.group())))
    if sleeve:filters['sleeve']=sleeve
    patterns=PATTERN_WORDS
    regex=r'\b(?:'+'|'.join(re.escape(x) for x in sorted(patterns,key=len,reverse=True))+r'|striped|stripes|stripe)\b'
    def pattern_matches(text):
        return [m for m in re.finditer(regex,text,re.I) if m.group().lower()!='check' or not CHECK_VERB.match(text[m.end():])]
    def pattern_clause(m):
        value=patterns.get(m.group().lower())
        return 'pattern = '+literal(value) if value else "pattern IN ('horizontal_stripes','vertical_stripes','diagonal_stripes')"
    pattern=terms(query,pattern_matches(query),'pattern',pattern_clause)
    if pattern:filters['pattern']=pattern
    neckline=terms(query,NECKLINE_RE.finditer(query),'neckline',lambda m:'neckline = '+literal(neckline_value(m.group())))
    if neckline:filters['neckline']=neckline
    def pocket_clause(m):
        first=m.group().lower().split()[0]
        if first in ('with','pocket','pocketed'):return "pocket IN ('single', 'double')"
        return 'pocket = '+literal({'without':'no','no':'no','zero':'no','0':'no','one':'single','single':'single','1':'single','two':'double','double':'double','2':'double'}[first])
    pocket=terms(query,POCKET_RE.finditer(query),'pocket',pocket_clause)
    if pocket:filters['pocket']=pocket
    fit=terms(query,re.finditer(r'\b(?:(?:extra slim|super slim|regular|slim|relaxed|loose|athletic|classic|heritage|modern|muscle|skinny|standard|straight|tailored) fit|fitted|oversized|tapered)\b',query,re.I),'fit_type',
        lambda m:'lower(fit_type) = '+literal(m.group().lower()))
    if fit:filters['fit_type']=fit
    style=terms(query,re.finditer(r'\b(?:formal|casual|business|party|dress)\b',query,re.I),'style',
        lambda m:"(contains(lower(coalesce(style,'')), "+literal(m.group().lower())+") OR contains(lower(coalesce(title,'')), "+literal(m.group().lower())+'))')
    if style:filters['style']=style
    # Attribute words may also be catalog brand names. Do not infer those brands.
    brand_matches=[];spans=attribute_spans(query)
    lowered=query.lower()
    for brand in sorted(brands,key=len,reverse=True):
        if not brand.strip():continue
        # Fast skip: a brand can only match if its text occurs in the request (avoids compiling ~20k regexes).
        if brand.lower() not in lowered:continue
        if (re.fullmatch(materials,brand,re.I) or COLOR_PATTERN.fullmatch(brand) or brand.lower() in patterns) and not re.search(r'\bbrand\s+'+re.escape(brand)+r'\b',query,re.I):continue
        for match in re.finditer(r'(?<!\w)'+re.escape(brand)+r'(?!\w)',query,re.I):
            if inside_attribute(match,spans,query,brand):continue
            if not any(max(match.start(),other.start())<min(match.end(),other.end()) for other in brand_matches):
                brand_matches.append(match)
    if brand_matches:
        filters['brand']=terms(query,sorted(brand_matches,key=lambda m:m.start()),'brand',
            lambda m:'lower(trim(brand)) = '+literal(m.group().lower()))
    # 'Black or white, cotton or linen' is independent alternatives; 'black
    # cotton or white linen' pairs the fields. Do not invent cross combinations.
    spans=[]
    for field,find in [('color',color_matches),('fabric',fabric_matches),
                       ('pattern',pattern_matches),('sizes',SIZE_RE.finditer),
                       ('sleeve',SLEEVE_RE.finditer),('neckline',NECKLINE_RE.finditer)]:
        if ' OR ' not in filters.get(field,''):continue
        found=list(find(query))
        if len(found)>1:spans.append((found[0].start(),found[-1].end()))
    for i,(start,end) in enumerate(spans):
        if any(max(start,a)<min(end,b) for a,b in spans[i+1:]):
            raise ValueError('Paired alternatives across fields need separate searches; please split this request.')
    ranges=[]
    for m in BETWEEN_RE.finditer(query):
        if NEGATION.search(query[:m.start()]):raise ValueError('Rephrase the budget as under, up to, above, or at least an amount.')
        currency=' '.join(x or '' for x in [m[1],m[3],m[4],m[6]]).lower()
        field='price_usd' if any(x in currency for x in ['usd','dollar','$']) else 'price_inr_est'
        low,high=sorted([m[2].replace(',',''),m[5].replace(',','')],key=float)
        condition=f'{field} >= {low} AND {field} <= {high}'
        filters[field]=filters[field]+' AND '+condition if field in filters else condition
        ranges.append((m.start(),m.end()))
    prior_budget=None
    for m in BUDGET_RE.finditer(query):
        if any(a<=m.start()<b for a,b in ranges):continue
        suffix=re.match(r'\s*(stars?|ratings?|reviews?)\b',query[m.end():],re.I)
        # 'rated at least 4 stars under 1000': 'stars' closes the rating amount,
        # so the following budget is a price, not a second rating bound.
        before=query[:m.start()]
        prefix=None if re.search(r'\d\s*(?:stars?|ratings?|reviews?)\s*$',before,re.I) else re.search(r'\b(?:rating|rated|ratings|reviews|stars)\s*$',before,re.I)
        if suffix or prefix:
            if m[2] or m[4]:raise ValueError('Clarify whether this amount is a price or a rating.')
            label=(suffix[1] if suffix else prefix[0]).strip().lower()
            field='review_count' if label.startswith('review') else 'rating_number' if label=='ratings' else 'average_rating'
            op=COMPARATORS[m[1].lower()]
            if NEGATION.search(before):raise ValueError('Please state the rating threshold directly.')
            condition=f"{field} {op} {m[3].replace(',','')}"
            filters[field]=filters[field]+' AND '+condition if field in filters else condition
            continue
        if NEGATION.search(before):raise ValueError('Rephrase the budget as under, up to, above, or at least an amount.')
        if prior_budget and re.search(r'\bor\b',query[prior_budget.end():m.start()],re.I):
            raise ValueError('Alternative price ranges need separate searches; please split this request.')
        prior_budget=m
        currency=' '.join(x or '' for x in [m[2],m[4]]).lower()
        field='price_usd' if any(x in currency for x in ['usd','dollar','$']) else 'price_inr_est'
        condition=f'{field} {COMPARATORS[m[1].lower()]} {m[3].replace(",","")}'
        filters[field]=filters[field]+' AND '+condition if field in filters else condition
    return filters

def enforce_request_sql(sql,query,columns,*,brands=(),trusted_compiled=False):
    """Repair controlled field predicates only after the SQL safety check.

    A mixed-field OR/NOT cannot be safely rewritten; reject instead of silently
    dropping part of the model's condition. Other explicit SQL conditions remain.
    """
    filters=explicit_constraints(query,brands)
    # Repair only the known singular-size alias, then run the full safety
    # validator. Never accept a second statement or an unrelated table.
    if 'sizes' in filters:
        statements=sqlglot.parse(sql,read='duckdb')
        if len(statements)==1 and statements[0] is not None:
            for col in statements[0].find_all(exp.Column):
                if col.name=='size':col.set('this',exp.to_identifier('sizes'))
            sql=statements[0].sql(dialect='duckdb')
    safe=validate_sql(sql,columns,normalize_predicates=False)
    missing=set(filters)-set(columns)
    if missing:raise ValueError('Requested fields are unavailable: '+', '.join(sorted(missing)))
    tree=sqlglot.parse_one(safe,read='duckdb')
    def preserve(node):
        if isinstance(node,exp.Paren):return preserve(node.this)
        if isinstance(node,exp.And):
            left,right=preserve(node.this),preserve(node.expression)
            if isinstance(left,exp.Boolean) and left.this is True:return right
            if isinstance(right,exp.Boolean) and right.this is True:return left
            return exp.and_(left,right)
        fields={c.name for c in node.find_all(exp.Column)}
        controlled=set(filters) if trusted_compiled else set(filters)|{'color','fabric','pattern','sizes','sleeve','pocket','fit_type','neckline'}
        if fields & controlled:
            if trusted_compiled and 'style' in fields and fields<=(controlled|{'title'}):
                return exp.Boolean(this=True)
            if not fields<=controlled:raise ValueError('Model combined requested and unrelated filters ambiguously. Please retry.')
            return exp.Boolean(this=True)
        return node.copy()
    where=tree.args.get('where')
    kept=preserve(where.this) if where else exp.Boolean(this=True)
    required=[sqlglot.parse_one(condition,read='duckdb') for condition in filters.values()]
    clauses=required if isinstance(kept,exp.Boolean) and kept.this is True else [kept,*required]
    tree.set('where',exp.Where(this=exp.and_(*clauses)) if clauses else None)
    return validate_sql(tree.sql(dialect='duckdb'),columns),list(filters)
