"""Independent checker: judge every saved response against the corpus expectations.

Returned products are re-checked field by field. Every empty answer is re-checked with
an SQL query written here (not the app's SQL) against the catalog tables.
"""
import collections, json, sys, os
sys.path.insert(0, os.path.expanduser('~/work'))
from query_engine import Catalog

corpus, results, out_prefix = sys.argv[1], sys.argv[2], sys.argv[3]
cases = {c['id']: c for c in json.load(open(corpus, encoding='utf-8'))}
rows = {}
for line in open(results, encoding='utf-8'):
    r = json.loads(line); rows[r['id']] = r
con = Catalog().search_connection()
OPS = {'<': '<', '<=': '<=', '>': '>', '>=': '>='}


def audit_sql(c):
    where, args = ['q.eligible'], []
    where.append('s.category = ?'); args.append(c['category'])
    if 'color' in c:
        where.append("q.main_color = ? AND q.main_color_share >= 0.5"); args.append(c['color'])
        where.append("contains('|' || lower(coalesce(s.color,'')) || '|', ?)"); args.append('|' + c['color'] + '|')
        if c.get('pattern') == ['plain']:
            where.append("lower(trim(coalesce(s.color,''))) = ?"); args.append(c['color'])
    if 'pattern' in c:
        where.append('s.pattern IN (' + ','.join('?' * len(c['pattern'])) + ')'); args += c['pattern']
    if 'size' in c:
        where.append("contains('|' || lower(coalesce(s.sizes,'')) || '|', ?)"); args.append('|' + c['size'].lower() + '|')
    for field in ('sleeve', 'neckline'):
        if field in c: where.append(f's.{field} = ?'); args.append(c[field])
    if 'fabric' in c:
        where.append("contains(';' || lower(coalesce(s.fabric,'')) || ';', ?)"); args.append(';' + c['fabric'] + ';')
    if 'brand' in c:
        where.append('lower(trim(s.brand)) = ?'); args.append(c['brand'])
    for op, value in c.get('price', []):
        where.append(f's.price_inr_est {OPS[op]} ?'); args.append(value)
    return ('SELECT count(DISTINCT coalesce(s.image_url, s.parent_asin)) FROM shirts s JOIN catalog_quality q USING(parent_asin) WHERE '
            + ' AND '.join(where)), args


def violations(p, c):
    bad = []
    if p.get('category') != c['category']: bad.append(f"category={p.get('category')}")
    if 'color' in c and p.get('dominant_color') != c['color']: bad.append(f"colour={p.get('dominant_color')}/{p.get('color')}")
    if 'pattern' in c and p.get('pattern') not in c['pattern']: bad.append(f"pattern={p.get('pattern')}")
    if 'size' in c and c['size'] not in str(p.get('sizes') or '').split('|'): bad.append(f"sizes={p.get('sizes')}")
    for field in ('sleeve', 'neckline'):
        if field in c and p.get(field) != c[field]: bad.append(f"{field}={p.get(field)}")
    if 'fabric' in c and c['fabric'] not in str(p.get('fabric') or '').lower().split(';'): bad.append(f"fabric={p.get('fabric')}")
    if 'brand' in c and str(p.get('brand') or '').strip().lower() != c['brand']: bad.append(f"brand={p.get('brand')}")
    price = p.get('price_inr_est')
    for op, value in c.get('price', []):
        ok = price is not None and eval(f'{price} {op} {value}')
        if not ok: bad.append(f'price={price}')
    return bad


verdicts = []
for cid, case in cases.items():
    r = rows.get(cid)
    if r is None: continue
    b = r['body'] if isinstance(r['body'], dict) else {}
    mode = b.get('mode'); n = b.get('total_matches') or 0; products = b.get('products') or []
    v = {'id': cid, 'q': case['q'], 'group': case['group'], 'status': r['status'], 'mode': mode, 'n': n,
         'seconds': r['seconds'], 'plan': b.get('plan_source'), 'detail': b.get('detail') or b.get('explanation') or b.get('unsupported')}
    if r['status'] >= 500 or r['status'] < 0:
        v['verdict'] = 'SERVER_ERROR'
    elif case['expect'] == 'safe':
        v['verdict'] = 'ok' if r['status'] in (200, 422) else 'SERVER_ERROR'
    elif r['status'] == 422:
        v['verdict'] = 'rejected_422'
    elif case['group'] == 'generated':
        c = case['constraints']
        if mode == 'clarification': v['verdict'] = 'clarified_searchable'
        elif mode == 'unsupported': v['verdict'] = 'wrong_refusal'
        elif n > 0:
            bad = {p.get('parent_asin'): violations(p, c) for p in products}
            bad = {k: x for k, x in bad.items() if x}
            v['verdict'] = 'wrong_product' if bad else 'correct'
            if bad: v['violations'] = bad
        else:
            sql, args = audit_sql(c)
            expected = con.execute(sql, args).fetchone()[0]
            v['catalog_matches'] = expected
            if expected and (case.get('partial') or ' casual ' in ' ' + case['q'].lower() + ' '):
                v['verdict'] = 'empty_unverified'  # the query has a requirement this checker cannot express
            else:
                v['verdict'] = 'missed_matches' if expected else 'correct_empty'
            if b.get('nearest_matches'): v['nearest'] = b['nearest_matches'].get('reason')
    else:
        expect = case['expect']
        if expect == 'clarify':
            v['verdict'] = 'ok' if mode in ('clarification', 'unsupported') or n == 0 else 'answered_off_topic'
        elif expect == 'unsupported':
            v['verdict'] = 'ok' if mode == 'unsupported' else ('clarified' if mode == 'clarification' else 'ignored_unsupported')
        elif expect == 'products':
            v['verdict'] = 'answered' if n > 0 else ('clarified' if mode == 'clarification' else 'empty')
        else:
            v['verdict'] = 'answered' if n > 0 else ('clarified' if mode == 'clarification' else ('refused' if mode == 'unsupported' else 'empty'))
        v['sample'] = [(p.get('title') or '')[:70] + f" | {p.get('dominant_color')} {p.get('category')} ₹{p.get('price_inr_est')}" for p in products[:3]]
    verdicts.append(v)

json.dump(verdicts, open(out_prefix + '_verdicts.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
by = collections.defaultdict(collections.Counter)
for v in verdicts: by[v['group']][v['verdict']] += 1
print('cases judged:', len(verdicts))
for g, cnt in by.items(): print(f'{g:18}', dict(cnt))
lat = sorted(v['seconds'] for v in verdicts)
print('latency median %.2fs p90 %.2fs max %.2fs' % (lat[len(lat)//2], lat[int(len(lat)*.9)], lat[-1]))
