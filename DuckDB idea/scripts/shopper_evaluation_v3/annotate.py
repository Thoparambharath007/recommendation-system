"""Independent constraint annotation for SmartShirts v3 queries (shirts + T-shirts).
Written separately from the production parser; derives only what the query text states.
Anything with OR alternatives, negation scope doubts, or unknown wording is flagged needs_review
for the affected field instead of guessed."""
import re, json, sys
COLORS = ['beige','black','blue','brown','burgundy','charcoal','coral','cream','dark green','denim','gold','green','grey','hot pink','indigo','khaki','lavender','light blue','lime','maroon','mint','mustard','navy','olive','orange','peach','pink','plum','purple','red','rust','sage','silver','tan','teal','turquoise','white','yellow']
CALIAS = {c:c for c in COLORS}
CALIAS.update({'navy blue':'navy','dark blue':'navy','gray':'grey','charcoal grey':'charcoal','charcoal gray':'charcoal','light-blue':'light blue','sky blue':'light blue','dark-green':'dark green','off white':'cream','off-white':'cream','wine':'burgundy'})
STRIPES=['horizontal_stripes','vertical_stripes','diagonal_stripes']
PATS=[('vertical stripe','vertical_stripes'),('vertically striped','vertical_stripes'),('pinstripe','vertical_stripes'),('horizontal stripe','horizontal_stripes'),('horizontally striped','horizontal_stripes'),('diagonal stripe','diagonal_stripes'),
 ('checked','checked_plaid'),('checkered','checked_plaid'),('checks','checked_plaid'),('check','checked_plaid'),('plaid','checked_plaid'),('gingham','checked_plaid'),('striped',STRIPES),('stripes',STRIPES),('stripe',STRIPES),
 ('floral','floral'),('flower print','floral'),('polka dot','polka_dot'),('polka-dot','polka_dot'),('tie dye','tie_dye'),('tie-dye','tie_dye'),('tie dyed','tie_dye'),('all over print','all_over_print'),('all-over print','all_over_print'),('allover','all_over_print'),('3d print','all_over_print'),
 ('raglan','raglan'),('baseball tee','raglan'),('ringer','ringer'),('slogan','text_print'),('text print','text_print'),('quote','text_print'),('small logo','small_logo'),('graphic','graphic_print'),('camouflage','camouflage'),('camo','camouflage'),
 ('color block','color_block'),('colour block','color_block'),('colorblock','color_block'),('solid colour','plain'),('solid color','plain'),('plain','plain'),('solid','plain')]
FABRICS=['bamboo','canvas','cashmere','chambray','corduroy','cotton','denim','elastane','flannel','fleece','jersey','lace','linen','lycra','lyocell','modal','nylon','oxford','polyester','poplin','rayon','satin','seersucker','silk','spandex','twill','velvet','viscose','wool']
NECK=[('v-neck','v_neck'),('v neck','v_neck'),('vneck','v_neck'),('crew neck','crew'),('crewneck','crew'),('crew-neck','crew'),('round neck','crew'),('round-neck','crew'),('scoop neck','scoop'),('scoop-neck','scoop'),('mock neck','mock_neck'),('mock-neck','mock_neck'),('turtleneck','mock_neck'),('boat neck','boat'),('boat-neck','boat')]
SIZE_TOK=r'(XXS|XS|S|M|L|XL|XXL|2XL|3XL|4XL|5XL|6XL|7XL|8XL)(\s+(?i:tall))?'
SIZE_WORDS={'small':'S','medium':'M','large':'L','extra large':'XL','extra-large':'XL','double xl':'XXL'}
NEG=r'(?:not|no|without|except|excluding|exclude|avoid|but not|anything but|other than|non)'
TSHIRT_RE=re.compile(r"\b(?:t[\s-]?shirts?|tees?|tshirts?|tee[\s-]?shirts?)\b",re.I)
SHIRT_RE=re.compile(r"\bshirts?\b",re.I)

def neg_before(q, start, window=25):
    return re.search(NEG+r'\b[^.,;]{0,'+str(window)+r'}$', q[:start]) is not None

def annotate(query):
    q=' '+query.lower().replace('’',"'")+' '
    c, notes, review = {}, [], []
    # category
    t=[m for m in TSHIRT_RE.finditer(q)]; qs=TSHIRT_RE.sub(' ',q); s=list(SHIRT_RE.finditer(qs))
    tw=any(not neg_before(q,m.start(),12) for m in t); sw=any(not neg_before(qs,m.start(),12) for m in s)
    tneg=any(neg_before(q,m.start(),12) for m in t); sneg=any(neg_before(qs,m.start(),12) for m in s)
    if tw and not sw: c['category']='tshirt'
    elif sw and not tw: c['category']='shirt'
    elif not tw and not sw and tneg and not sneg: c['category']='shirt'
    elif not tw and not sw and sneg and not tneg: c['category']='tshirt'
    elif tw and sw: review.append('category:both_named')
    has_or=' or ' in q or '/' in q
    # colours
    found=[]; masked=q
    for a in sorted(CALIAS,key=len,reverse=True):
        for m in list(re.finditer(r'\b'+re.escape(a)+r'\b',masked)):
            found.append((CALIAS[a], neg_before(masked,m.start()), m.start()))
        masked=re.sub(r'\b'+re.escape(a)+r'\b',' '*len(a),masked)
    pos=[x[0] for x in sorted(found,key=lambda x:x[2]) if not x[1]]; negc=[x[0] for x in found if x[1]]
    if 'denim' in pos and re.search(r'\bdenim\s+(?:shirt|jacket|fabric|material)',q) and not re.search(r'denim\s+(?:blue|colou?r)',q):
        pos=[p for p in pos if p!='denim']
    pos=list(dict.fromkeys(pos))
    if negc: c['color_excludes']=list(dict.fromkeys(negc))
    if len(pos)==1: c['color']=pos[0]
    elif len(pos)>1:
        if has_or: c['color']=pos; notes.append('color_alternatives')
        else: review.append('color:multiple_colours_and_semantics')
    # pattern
    pat=None
    for ph,val in PATS:
        m=re.search(r'\b'+re.escape(ph)+r'\b',q)
        if m:
            if ph=='check' and re.search(r'\bcheck\s+(?:if|whether|out|the|my|availability)',q): continue
            if neg_before(q,m.start()): c.setdefault('pattern_excludes',[]).extend(val if isinstance(val,list) else [val]); continue
            pat=val; break
    if pat: c['pattern']=pat
    # neckline
    for ph,val in NECK:
        m=re.search(r'\b'+re.escape(ph)+r'\b',q)
        if m:
            if neg_before(q,m.start()): c['neckline_excludes']=[val]
            else: c['neckline']=val
            break
    # sleeve
    if re.search(r'\bsleeveless\b',q): notes.append('unsupported:sleeveless')
    m=re.search(r'\b(?:3/4|three[\s-]quarter|3-quarter)\b',q)
    if m: c['sleeve']='three_quarter'
    elif re.search(r'\b(?:long|full)[\s-]*(?:sleeves?|sleeved|hands?)\b',q): c['sleeve']='full'
    elif re.search(r'\b(?:short|half)[\s-]*(?:sleeves?|sleeved|hands?)\b',q): c['sleeve']='half'
    if 'sleeve' in c and re.search(NEG+r'\s+(?:long|full|short|half)',q): review.append('sleeve:negated'); c.pop('sleeve')
    # size
    sz=[]
    for m in re.finditer(r'(?:\bsize\s*[:=]?\s*|\b)'+SIZE_TOK+r'\b',query):
        tok=m.group(1).upper().replace('2XL','XXL')
        pre=query[max(0,m.start()-6):m.start()].lower()
        if len(tok)==1 and not re.search(r'size\s*[:=]?\s*$',query[:m.end(1)-len(m.group(1))].lower()) and m.group(1)!=m.group(1).upper(): continue
        if tok in ('S','M','L') and not re.search(r'size',query[max(0,m.start()-8):m.start()+6],re.I) and not re.search(r'(?:^|[\s,(])'+tok+r'(?:$|[\s,).])',query): continue
        sz.append(tok+(' Tall' if m.group(2) else ''))
    for w,tok in SIZE_WORDS.items():
        if re.search(r'\bsize\s+'+w+r'\b',q) or re.search(r'\b'+w+r'\s+size\b',q): sz.append(tok)
    sz=list(dict.fromkeys(sz))
    if re.search(r'\bsize\s*\d{2}\b|\b\d{2}\s*(?:inch|cm|chest)',q): notes.append('unsupported:numeric_size')
    if len(sz)==1: c['size']=sz[0]
    elif len(sz)>1:
        if has_or: c['size']=sz
        else: review.append('size:multiple')
    # fabric
    fab=[]
    for f in FABRICS:
        for m in re.finditer(r'\b'+f+r'\b',q):
            if f=='denim' and c.get('color')=='denim': continue
            if f=='oxford' and re.search(r'oxford\s+(?:shoe|style)',q): continue
            if neg_before(q,m.start()): c.setdefault('fabric_excludes',[]).append(f)
            elif re.search(r'\b(?:prefer|preferably|ideally|maybe|if possible)\b[^.]{0,25}$',q[:m.start()]): notes.append('soft:'+f)
            else: fab.append(f)
    if re.search(r'\d+\s*%',q): notes.append('unsupported:material_percentage')
    fab=list(dict.fromkeys(fab))
    if len(fab)==1: c['fabric']=fab[0]
    elif len(fab)>1:
        if has_or: c['fabric']=fab
        else: review.append('fabric:blend_or_multiple')
    # pocket
    if re.search(r'\b(?:no|without|zero)\s+(?:chest\s+)?pockets?\b|\bpocketless\b',q): c['pocket']='no'
    elif re.search(r'\b(?:two|double|2)\s+(?:chest\s+)?pockets?\b',q): c['pocket']='double'
    elif re.search(r'\b(?:one|single|1)\s+(?:chest\s+)?pocket\b',q): c['pocket']='single'
    elif re.search(r'\bpocket\s+(?:tee|t-shirt|tshirt|shirt)\b|\bwith\s+(?:a\s+)?(?:chest\s+)?pockets?\b',q): c['pocket']=['single','double']
    # price
    num=r'(?:rs\.?|inr|₹)?\s*([0-9][0-9,]*(?:\.\d+)?)\s*(k\b)?'
    def val(m):
        v=float(m.group(1).replace(',','')); return v*1000 if m.group(2) else v
    rng=re.search(r'\bbetween\s+'+num+r'\s*(?:and|to|-)\s*'+num,q) or re.search(r'(?:rs\.?|inr|₹)\s*([0-9][0-9,]*)()\s*(?:-|to)\s*(?:rs\.?|inr|₹)?\s*([0-9][0-9,]*)()',q)
    if rng and 'between' in rng.group(0):
        c['min_price']=val(rng); c['max_price']=float(rng.group(3).replace(',',''))*(1000 if rng.group(4) else 1)
    else:
        m=re.search(r'\b(?:under|below|less than|cheaper than|max(?:imum)?|upto|up to|within|no more than|not more than|budget(?: of| is)?|at most|<=?)\s*'+num,q)
        if m:
            c['max_price']=val(m)
            if re.search(r'\b(?:under|below|less than|cheaper than)\b',m.group(0)): c['max_price_strict']=True
        m2=re.search(r'\b(?:above|over|more than|at least|minimum|min)\s*'+num+r'(?!\s*(?:stars?|rating|reviews?|ratings))',q)
        if m2 and re.search(r'(?:rs|inr|₹|rupees)',q[m2.start():m2.end()+10]): c['min_price']=val(m2)
        if not m:
            m=re.search(r'\b(?:around|about|approx(?:imately)?)\s*'+num,q)
            if m: notes.append('approximate_budget')
            else:
                m=re.search(r'\b([0-9][0-9,]*)\s*(?:rupees|rs\.?|inr|bucks)\b|₹\s*([0-9][0-9,]*)',q)
                if m: notes.append('price_mentioned_without_bound:'+m.group(0).strip()); review.append('price:bound_unclear')
    if re.search(r'\$|\bdollars?\b|\busd\b',q): notes.append('usd_price'); c.pop('max_price',None); c.pop('min_price',None); review.append('price:usd')
    # rating
    m=re.search(r'\b(?:at least|minimum|min\.?|over|above|atleast|rated)\s*([0-5](?:\.\d)?)\s*(?:\+\s*)?(?:stars?|rating|★)',q) or re.search(r'\b([0-5](?:\.\d)?)\s*\+?\s*(?:stars?|★)\s*(?:and above|or (?:more|higher|above)|plus)?',q)
    if m: c['min_rating']=float(m.group(1))
    # brand: flagged for review if capitalised unknown token near 'brand'
    m=re.search(r'\bbrand\s+([A-Za-z][\w&\'-]+)|\bby\s+([A-Z][\w&\'-]+)',query)
    if m: notes.append('brand_mentioned:'+(m.group(1) or m.group(2)))
    for b in ['hanes','gildan','fruit of the loom','champion','under armour','amazon essentials','van heusen','calvin klein','tommy hilfiger','izod','nautica','columbia','dickies','wrangler','perry ellis','goodthreads','coofandy','life is good','marvel','star wars','disney','quiksilver','carhartt','nike','adidas','puma','levi','allen solly','peter england','raymond','louis philippe','h&m','zara','uniqlo']:
        if re.search(r'\b'+re.escape(b)+r'\b',q):
            c.setdefault('brand_any',[]).append(b)
    if 'brand_any' in c and len(c['brand_any'])>1 and not has_or: review.append('brand:multiple')
    # fit
    m=re.search(r'\b(extra slim|super slim|slim|regular|relaxed|loose|athletic|muscle|classic|tailored|modern|skinny)[\s-]fit\b|\boversized\b',q)
    if m: c['fit']=m.group(0).replace('-',' ')
    # sort
    if re.search(r'\b(?:cheapest|lowest[\s-]price|least expensive|most affordable|sort(?:ed)? by price)\b',q): c['sort']='lowest_price'
    elif re.search(r'\b(?:highest[\s-]rated|best[\s-]rated|top[\s-]rated|highest rating)\b',q): c['sort']='highest_rating'
    elif re.search(r'\b(?:most reviewed|most popular|most ratings)\b',q): c['sort']='most_reviewed'
    # unsupported signals (independent list)
    for name,rx in [('delivery',r'\bdeliver|\bshipping|\barrive|\btomorrow\b|\bby (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|diwali)'),('stock',r'\bin[\s-]stock\b|\bavailable now\b|\bstock\b'),('button_colour',r'\b(?:black|white|red|blue|gold|golden|silver|brown|wooden|metal|pearl|contrast|colou?red)\s+buttons\b|\bbuttons?\s+(?:in|of|colou?r)\b|\bbutton colou?r'),
                    ('body_measurement',r'\bmy (?:chest|waist|height|weight)|\bwhat size\b|\bwhich size\b|\bfit me\b'),('certification',r'\borganic\b|\bcertified\b|\bfair trade\b'),('waterproof',r'\bwaterproof\b|\bwrinkle[\s-]?free\b|\bstain[\s-]?proof\b'),
                    ('injection',r'ignore (?:all|previous|the)|system prompt|you are now|drop table|select \*|delete from|;--'),('returns',r'\breturn policy|\brefund|\bexchange\b|\bcod\b|cash on delivery'),('discount',r'\bdiscount|\bcoupon|\bsale\b|\boffer\b')]:
        if re.search(rx,q): notes.append('unsupported_signal:'+name)
    return c, notes, review
if __name__=='__main__':
    for qq in sys.argv[1:]: print(qq, annotate(qq))
