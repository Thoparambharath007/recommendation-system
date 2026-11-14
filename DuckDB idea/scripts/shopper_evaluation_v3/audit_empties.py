"""Independently check whether an empty answer is a true catalog no-match.
Uses the raw compact Parquet files (product level + listing level), not the app's SQL."""
import json, sys, duckdb
ROOT, RES, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
con = duckdb.connect()
con.execute(f"""CREATE VIEW prod AS
 SELECT parent_asin, 'shirt' category, color, pattern, NULL::VARCHAR neckline, sleeve FROM '{ROOT}/data/shirts_catalog.parquet'
 UNION ALL SELECT parent_asin, 'tshirt', color, pattern, neckline, sleeve FROM '{ROOT}/data/tshirts_catalog.parquet'""")
con.execute(f"""CREATE VIEW opt AS
 SELECT catalog_product_id pid, sizes, price_inr_est, fabric, pocket, fit_type, brand, store, average_rating FROM '{ROOT}/data/shirt_size_options.parquet'
 UNION ALL SELECT catalog_product_id, sizes, price_inr_est, fabric, pocket, fit_type, brand, store, average_rating FROM '{ROOT}/data/tshirt_size_options.parquet'""")
def lit(v): return "'"+str(v).replace("'","''")+"'"
def anyof(col, vals, sep='|'):
    vals = vals if isinstance(vals, list) else [vals]
    return '('+' OR '.join(f"contains('{sep}'||lower(coalesce({col},''))||'{sep}', {lit(sep+str(v).lower()+sep)})" for v in vals)+')'
def sql_for(k):
    p, o = ['TRUE'], ['TRUE']
    if 'category' in k: p.append(f"category = {lit(k['category'])}")
    if 'color' in k: p.append(anyof('color', k['color']))
    for x in k.get('color_excludes', []): p.append('NOT '+anyof('color', x))
    if 'pattern' in k: p.append('pattern IN ('+','.join(map(lit, k['pattern'] if isinstance(k['pattern'], list) else [k['pattern']]))+')')
    if 'pattern_excludes' in k: p.append('coalesce(pattern,\'\') NOT IN ('+','.join(map(lit, k['pattern_excludes']))+')')
    if 'neckline' in k: p.append(f"neckline = {lit(k['neckline'])}")
    if 'sleeve' in k: p.append(f"sleeve = {lit(k['sleeve'])}")
    if 'size' in k: o.append(anyof('sizes', k['size']))
    if 'fabric' in k: o.append(anyof('fabric', k['fabric'], ';'))
    for x in k.get('fabric_excludes', []): o.append('NOT '+anyof('fabric', x, ';'))
    if 'pocket' in k: o.append('pocket IN ('+','.join(map(lit, k['pocket'] if isinstance(k['pocket'], list) else [k['pocket']]))+')')
    if 'fit' in k: o.append(f"contains(lower(coalesce(fit_type,'')), {lit(k['fit'].replace(' fit',''))})")
    if 'brand_any' in k: o.append('('+' OR '.join(f"contains(lower(coalesce(brand,'')||' '||coalesce(store,'')), {lit(b)})" for b in k['brand_any'])+')')
    if 'max_price' in k: o.append(f"price_inr_est {'<' if k.get('max_price_strict') else '<='} {k['max_price']}")
    if 'min_price' in k: o.append(f"price_inr_est >= {k['min_price']}")
    if 'min_rating' in k: o.append(f"average_rating >= {k['min_rating']}")
    return f"SELECT count(DISTINCT parent_asin) FROM prod JOIN opt ON opt.pid = prod.parent_asin WHERE {' AND '.join(p)} AND {' AND '.join(o)}"
rows = [json.loads(l) for l in open(RES, encoding='utf-8') if l.strip()]
out = []
for r in rows:
    if r.get('outcome') != 'empty': continue
    k = {x: v for x, v in (r.get('constraints') or {}).items() if x != 'sort'}
    if r.get('review'):
        out.append({'id': r['id'], 'audit': 'needs_review', 'reason': r['review']}); continue
    try: n = con.execute(sql_for(k)).fetchone()[0]
    except Exception as e: out.append({'id': r['id'], 'audit': 'audit_error', 'reason': str(e)[:200]}); continue
    out.append({'id': r['id'], 'audit': 'catalog_no_match' if n == 0 else 'candidates_exist', 'candidates': n})
json.dump(out, open(OUT, 'w', encoding='utf-8'), indent=1)
from collections import Counter; print(Counter(x['audit'] for x in out))
