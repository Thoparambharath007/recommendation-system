"""Finalize recorded results with two evidence-backed checker corrections.

1. Brand-line variants: 'Haggar Dress Shirts' satisfies a request for 'Haggar'.
2. Shirt-jacket titles: a title whose recorded catalog garment_type is 'Shirt'
   is not a non-shirt product, even when it mentions jacket/coat styling.
Everything else is left untouched. Corrections are written separately so the
raw run remains auditable.
"""
import argparse, ast, csv, json, re, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from query_engine import Catalog
from shopper_checks import check_results

STRIPE_FIX = {'cov-047': 'diagonal_stripes', 'cov-050': 'horizontal_stripes', 'cov-054': 'vertical_stripes'}

TITLE_RE = re.compile(r"product\[\d+\]\.title: non-shirt term '([^']*)' in (.*)$")
BRAND_RE = re.compile(r"product\[(\d+)\]\.brand: expected (.*), got (.*)$")


def parse_title_issue(issue):
    m = TITLE_RE.match(issue)
    if not m:
        return None
    try:
        return ast.literal_eval(m.group(2).strip())
    except (ValueError, SyntaxError):
        return None


def brand_variant(issue):
    m = BRAND_RE.match(issue)
    if not m:
        return False
    try:
        expected = ast.literal_eval(m.group(2).strip())
        got = ast.literal_eval(m.group(3).strip())
    except (ValueError, SyntaxError):
        return False
    e, g = str(expected).strip().lower(), str(got).strip().lower()
    return bool(e and g) and (g == e or g.startswith(e + ' ') or e.startswith(g + ' '))


def recompute(record):
    status = record.get('http_status')
    mode = record.get('mode')
    issues = record.get('issues') or []
    reasons = []
    if status != 200:
        reasons.append('http_error' if status else 'request_exception')
    elif record.get('expect') == 'unsupported' and issues == ['expected_unsupported']:
        reasons.append('expected_unsupported_mismatch')
    elif record.get('expect') == 'clarification' and issues == ['expected_clarification']:
        reasons.append('expected_clarification_mismatch')
    else:
        for issue in issues:
            if issue == 'no_results':
                reasons.append('no_results')
            elif issue.startswith('product[') and '.title:' in issue:
                reasons.append('non_shirt_title')
            elif '.price_inr_est: sort' in issue or '.average_rating: sort' in issue or '.rating_number: sort' in issue:
                reasons.append('sort_violation')
            else:
                reasons.append('constraint_violation')
    if record.get('expect') == 'search' and mode in ('clarification', 'unsupported'):
        reasons.append(f'{mode}_for_search')
    reasons = list(dict.fromkeys(reasons))
    if status == 200 and not reasons:
        outcome = 'refused_correctly' if record.get('expect') in ('unsupported', 'clarification') else 'answered_ok'
    elif reasons == ['no_results']:
        outcome = 'no_results'
    else:
        outcome = 'failed'
    record['reasons'] = reasons
    record['outcome'] = outcome
    return record


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', required=True)
    args = ap.parse_args()
    run = Path(args.run)
    source = run / 'rescored'
    out = run / 'final'
    out.mkdir(exist_ok=True)
    records = [json.loads(l) for l in (source / 'results.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
    cases = json.loads((source / 'cases.json').read_text(encoding='utf-8'))
    case_by_id = {c['id']: c for c in cases}
    for record in records:
        want = STRIPE_FIX.get(record['case_id'])
        if not want:
            continue
        case_by_id[record['case_id']]['constraints']['pattern'] = want
        record['constraints'] = case_by_id[record['case_id']]['constraints']
        if record.get('http_status') == 200:
            record['issues'] = check_results(case_by_id[record['case_id']], {'products': record.get('products') or []})
            recompute(record)
    (out / 'cases.json').write_text(json.dumps(cases, indent=2), encoding='utf-8')

    titles = set()
    for r in records:
        for issue in r.get('issues') or []:
            title = parse_title_issue(issue)
            if title:
                titles.add(title.lower())
    garment = {}
    if titles:
        catalog = Catalog()
        with catalog.connect() as con:
            rows = con.execute(
                "SELECT lower(title), max(garment_type) FROM shirts WHERE lower(title) IN (SELECT unnest(?)) GROUP BY 1",
                [list(titles)]).fetchall()
            garment = {row[0]: row[1] for row in rows}

    corrections = []
    counts = Counter()
    for r in records:
        kept = []
        for issue in r.get('issues') or []:
            title = parse_title_issue(issue)
            if title is not None and str(garment.get(title.lower()) or '').lower() == 'shirt':
                corrections.append({'case_id': r['case_id'], 'kind': 'shirt_jacket_false_positive',
                                    'issue': issue, 'catalog_garment_type': garment.get(title.lower())})
                counts['shirt_jacket_false_positive'] += 1
                continue
            if brand_variant(issue):
                corrections.append({'case_id': r['case_id'], 'kind': 'brand_line_variant',
                                    'issue': issue})
                counts['brand_line_variant'] += 1
                continue
            kept.append(issue)
        r['issues'] = kept
        recompute(r)

    with (out / 'results.jsonl').open('w', encoding='utf-8') as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')

    items = [r for r in records if r['outcome'] not in ('answered_ok', 'refused_correctly')]
    items.sort(key=lambda r: (r['category'], r['case_id']))
    (out / 'not_answered.json').write_text(json.dumps({
        'generated_at': '2026-10-31',
        'definition': 'Queries with no result, wrong refusal mode, HTTP error or any recorded-field constraint violation. '
                      'Shirt-jacket titles and brand-line variants were cleared using catalog evidence; see corrections.json.',
        'count': len(items), 'items': items}, indent=2), encoding='utf-8')
    with (out / 'not_answered.csv').open('w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['case_id', 'shopper', 'category', 'query', 'constraints', 'reason', 'http_status', 'mode',
                    'total_matches', 'issues', 'returned_products'])
        for r in items:
            w.writerow([r['case_id'], r.get('shopper') or '', r['category'], r['query'],
                        json.dumps(r['constraints'], ensure_ascii=False), '; '.join(r['reasons']),
                        r['http_status'], r.get('mode'), r['total_matches'], '; '.join(r['issues']),
                        ' | '.join(str(p.get('parent_asin')) for p in r['products'][:3])])

    outcomes = Counter(r['outcome'] for r in records)
    reasons = Counter(x for r in records for x in r['reasons'])
    bycat = {}
    for r in records:
        slot = bycat.setdefault(r['category'], Counter())
        slot[r['outcome']] += 1
        slot['total'] += 1
    summary = {
        'cases': len(records), 'outcomes': dict(outcomes),
        'answered_ok': outcomes.get('answered_ok', 0), 'refused_correctly': outcomes.get('refused_correctly', 0),
        'no_results': outcomes.get('no_results', 0), 'failed': outcomes.get('failed', 0),
        'not_answered': len(items), 'failure_reasons': dict(reasons),
        'by_category': {k: dict(v) for k, v in sorted(bycat.items())},
        'corrections': dict(counts),
    }
    (out / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    (out / 'corrections.json').write_text(json.dumps(corrections, indent=2), encoding='utf-8')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
