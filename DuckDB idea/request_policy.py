"""Explicit single-color wording is enforced independently of the LLM's SQL."""
import re
from query_engine import COLOR_NAMES, validate_sql
import sqlglot
from sqlglot import exp

ALIASES={'gray':'grey','sky blue':'light blue','navy blue':'navy','dark blue':'navy','denim blue':'denim'}
COLOR_PATTERN=re.compile(r'\b(?:'+ '|'.join(re.escape(c) for c in sorted(COLOR_NAMES|set(ALIASES),key=lambda c:(-len(c),c)))+r')\b',re.I)
# 'denim' is both a recorded shade and a fabric. In shopper wording ("blue denim
# shirt") it names the material; it is a color only when stated as one.
DENIM_AS_COLOR=re.compile(r'\s*(?:colou?r(?:ed)?|shade|blue)\b',re.I)


def color_matches(text):
    """Color-name matches, excluding 'denim' used as a material."""
    return [m for m in COLOR_PATTERN.finditer(text)
            if m.group().lower()!='denim' or DENIM_AS_COLOR.match(text[m.end():])]


TYPOS={'shrt':'shirt','shrit':'shirt','officie':'office','offce':'office','uder':'under','blak':'black','sleve':'sleeve',
    'cottn':'cotton','shws':'show','florl':'floral','chekered':'checkered','stripped':'striped','stiped':'striped',
    'strped':'striped','stripesd':'striped','stripedd':'striped','chequered':'checkered','checkerd':'checkered',
    'whte':'white','whit':'white','blck':'black','gren':'green','grean':'green','bleu':'blue','navey':'navy',
    'tshrt':'t-shirt','teeshirt':'t-shirt'}
TYPO_RE=re.compile(r'\b(?:'+'|'.join(TYPOS)+r')\b',re.I)


# Common Hinglish shopping words (Roman script) mapped to the catalog's English words.
HINGLISH={'safed':'white','safaid':'white','kala':'black','kaala':'black','kali':'black','kaali':'black',
    'lal':'red','laal':'red','neela':'blue','neeli':'blue','nila':'blue','nili':'blue','hara':'green','hari':'green',
    'peela':'yellow','peeli':'yellow','pila':'yellow','gulabi':'pink','bhura':'brown','jamuni':'purple',
    'aasmani':'sky blue','sasta':'cheap','sasti':'cheap','saste':'cheap'}
HINGLISH_RE=re.compile(r'\b(?:'+'|'.join(HINGLISH)+r')\b',re.I)
# "1000 ke andar" / "1000 se kam" = under 1000; "500 tak" = up to 500.
HINGLISH_BUDGET=re.compile(r'(₹\s*)?(\d[\d,]*(?:\.\d+)?)\s*(rs\.?|rupees?|rupaye|rupay|₹)?\s*(ke\s+andar|ke\s+under|se\s+kam|ke\s+neeche|ke\s+niche|tak)\b',re.I)


def normalize_typos(query):
    """Correct common misspellings and Hinglish words ("blck tshrt" -> "black t-shirt", "lal" -> "red")."""
    text=TYPO_RE.sub(lambda m:TYPOS[m.group().lower()],str(query or ''))
    text=HINGLISH_RE.sub(lambda m:HINGLISH[m.group().lower()],text)
    return HINGLISH_BUDGET.sub(lambda m:('up to ' if m[4].lower()=='tak' else 'under ')+m[2]+(' rupees' if m[1] or m[3] else ''),text)


def search_preferences(query):
    """Keep occasion/comfort as ranking hints rather than unavailable hard fields."""
    text = normalize_typos(query)
    preferences = {}
    for name, phrase in [('office', r'(?:office(?:\s+work)?|workplace|business\s+casual)'),
                         ('comfort', r'(?:comfortable|comfy|comfort)')]:
        pattern = re.compile(r'\b'+phrase+r'\b', re.I)
        matches = list(pattern.finditer(text))
        # Preserve negative requests for the LLM; never reverse their meaning.
        if matches and not any(re.search(r'\b(?:not|no|without|except|avoid|excluding)\s+(?:for\s+)?$',text[:m.start()],re.I) for m in matches):
            preferences[name] = True
            text = re.sub(r'\b(?:for|at|to)\s+(?:the\s+)?('+phrase+r')\b', ' ', text, flags=re.I)
            text = pattern.sub(' ', text)
    return re.sub(r'\s+', ' ', text).strip() or 'shirts', preferences


def preference_filter_sql(sql, query, columns):
    """Office does not imply an obligatory plain pattern."""
    normalized=validate_sql(sql,columns)
    from request_guard import PATTERN_WORD_RE  # late import: request_guard imports this module
    # Keep any pattern or T-shirt design the shopper named ("tie dye", "ringer", "raglan", "slogan" ...).
    if PATTERN_WORD_RE.search(query) or re.search(r'\b(?:pattern\w*|strip\w*|check\w*|dot\w*|flower\w*|graphic\w*|print\w*|logo\w*)\b',query,re.I):
        return normalized
    tree=sqlglot.parse_one(normalized,read='duckdb')
    for node in list(tree.find_all(exp.In,exp.EQ,exp.NEQ,exp.Like,exp.ILike,exp.Contains)):
        fields=list(node.find_all(exp.Column))
        if not fields or any(c.name!='pattern' for c in fields):continue
        ancestor=node.parent
        while ancestor is not None and not isinstance(ancestor,exp.Where):
            if not isinstance(ancestor,(exp.And,exp.Paren)):
                raise ValueError('The model added an ambiguous pattern restriction. Please retry your query.')
            ancestor=ancestor.parent
        node.replace(exp.Boolean(this=True))
    return tree.sql(dialect='duckdb')


def single_color_intent(query):
    text=query.lower()
    plain=bool(re.search(r'\b(?:plain|solid)\b',text))
    exclusive=bool(re.search(r'\b(?:only|single[- ]colou?red|monochrome)\b',text))
    if not (plain or exclusive) or re.search(r'\bnot\s+(?:plain|solid)\b',text):return None,False
    matches=color_matches(text)
    colors={ALIASES.get(m.group(),m.group()) for m in matches}
    if len(colors)!=1:return None,False
    for m in matches:
        if re.search(r'\b(?:not|except|exclude|excluding|without)\s*$',text[:m.start()]):
            return None,False
    return next(iter(colors)),plain


def dominant_color_intent(query):
    """A single positive shade means the shirt's predominant color."""
    text=query.lower()
    matches=color_matches(text)
    colors={ALIASES.get(m.group(),m.group()) for m in matches}
    if len(colors)!=1:return None
    for match in matches:
        if re.search(r'\b(?:not|except|exclude|excluding|without|no)\s*$',text[:match.start()]):return None
    return next(iter(colors))


# Garment named in the request. "Shirt" means a (button/collared) shirt, "T-shirt"/"tee"
# means a T-shirt; a request naming neither (or both) searches the whole catalog.
TSHIRT_WORDS=re.compile(r'\b(?:t[ -]?shirts?|tee[ -]?shirts?|tshirts?|tees)\b|\btee\b(?![ -]?(?:time|box|off|up(?!\s+to\b))\b)',re.I)
SHIRT_ONLY_WORDS=re.compile(r'\b(?:shirts?|shrt|shrit|button[ -]?downs?|button[ -]?ups?|dress[ -]shirts?|polos?|blouses?)\b',re.I)
CATEGORY_NEGATION=re.compile(r'\b(?:not|no|without|except|excluding|exclude|avoid|instead of)\s+(?:a\s+|an\s+|any\s+|the\s+)?$',re.I)


def category_intent(query):
    """Return 'tshirt', 'shirt' or None (no garment restriction)."""
    text=str(query or '')
    wanted=set();excluded=set()
    for match in TSHIRT_WORDS.finditer(text):
        (excluded if CATEGORY_NEGATION.search(text[:match.start()]) else wanted).add('tshirt')
    remainder=TSHIRT_WORDS.sub(' ',text)
    for match in SHIRT_ONLY_WORDS.finditer(remainder):
        (excluded if CATEGORY_NEGATION.search(remainder[:match.start()]) else wanted).add('shirt')
    wanted-=excluded
    if len(wanted)==1:return next(iter(wanted))
    if not wanted and len(excluded)==1:return ({'shirt','tshirt'}-excluded).pop()
    return None
