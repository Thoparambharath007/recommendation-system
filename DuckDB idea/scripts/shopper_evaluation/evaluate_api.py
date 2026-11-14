"""Run an independent query corpus against the live SmartShirts API.

Every empty, refused, erroneous or constraint-violating response is retained.
Synthetic shopper opinions are not treated as ground truth.
"""
import argparse, csv, json, re, sys, threading, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from shopper_checks import check_results

FIELDS = ['parent_asin', 'title', 'brand', 'sizes', 'color', 'dominant_color', 'dominant_color_share',
          'pattern', 'sleeve', 'fabric', 'fit_type', 'pocket', 'price_inr_est', 'price_source',
          'average_rating', 'rating_number', 'image_url']

def snapshot(products, limit):
    rows = []
    for p in products[:limit]:
        rows.append({k: p.get(k) for k in FIELDS})
    return rows

def post_search(base, payload, timeout, attempts):
    errors = []
    for attempt in range(1, attempts + 1):
        start = time.perf_counter()
        try:
            req = Request(base + '/api/search', data=json.dumps(payload).encode('utf-8'),
                          headers={'Content-Type': 'application/json'}, method='POST')
            with urlopen(req, timeout=timeout) as response:
                return response.status, json.load(response), round(time.perf_counter() - start, 2), attempt, errors
        except HTTPError as exc:
            detail = exc.read().decode('utf-8', 'replace')
            try:
                body = json.loads(detail)
            except ValueError:
                body = {'detail': detail[:500]}
            errors.append({'attempt': attempt, 'status': exc.code, 'body': body})
            if exc.code not in (502, 503, 504) or attempt == attempts:
                return exc.code, body, round(time.perf_counter() - start, 2), attempt, errors
        except (URLError, TimeoutError, OSError) as exc:
            errors.append({'attempt': attempt, 'error': type(exc).__name__, 'detail': str(exc)[:300]})
            if attempt == attempts:
                return None, {'detail': f'{type(exc).__name__}: {exc}'}, round(time.perf_counter() - start, 2), attempt, errors
        time.sleep(min(30, 2 ** attempt))
    return None, {'detail': 'retry loop exhausted'}, 0, attempts, errors

def run_case(case, base, timeout, attempts, limit):
    status, body, seconds, tries, errors = post_search(
        base, {'query': case['query'], 'limit': limit, 'include_uncertain': True}, timeout, attempts)
    result = body if isinstance(body, dict) else {}
    if status == 200:
        issues = check_results(case, result)
    else:
        issues = ['http_error']
    products = result.get('products', []) if isinstance(result.get('products'), list) else []
    reasons = []
    if status != 200:
        reasons.append('http_error' if status else 'request_exception')
    elif case.get('expect') == 'unsupported' and issues == ['expected_unsupported']:
        reasons.append('expected_unsupported_mismatch')
    elif case.get('expect') == 'clarification' and issues == ['expected_clarification']:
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
    if case.get('expect') == 'search' and result.get('mode') in ('clarification', 'unsupported'):
        reasons.append(f"{result.get('mode')}_for_search")
    reasons = list(dict.fromkeys(reasons))
    if status == 200 and not reasons:
        outcome = 'refused_correctly' if case.get('expect') in ('unsupported', 'clarification') else 'answered_ok'
    elif reasons == ['no_results']:
        outcome = 'no_results'
    else:
        outcome = 'failed'
    record = {
        'case_id': case['id'], 'shopper': case.get('shopper'), 'category': case.get('category'),
        'query': case['query'], 'constraints': case.get('constraints', {}), 'expect': case.get('expect', 'search'),
        'sort': case.get('sort'), 'http_status': status, 'attempts': tries, 'retry_errors': errors,
        'mode': result.get('mode'), 'total_matches': result.get('total_matches'),
        'explanation': result.get('explanation'), 'sql': result.get('sql'),
        'unsupported_fields': result.get('unsupported'), 'issues': issues, 'reasons': reasons,
        'outcome': outcome, 'wall_seconds': seconds,
        'returned_count': len(products),
        'products': snapshot(products, 12 if outcome in ('failed', 'no_results') else 3),
        'response_keys': sorted(result.keys()),
    }
    return record

def write_not_answered(run_dir, records):
    items = [r for r in records if r['outcome'] not in ('answered_ok', 'refused_correctly')]
    items.sort(key=lambda r: (r['category'], r['case_id']))
    (run_dir / 'not_answered.json').write_text(json.dumps({
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'definition': 'Queries with no result, wrong refusal mode, HTTP error or any recorded-field constraint violation.',
        'count': len(items), 'items': items}, indent=2), encoding='utf-8')
    with (run_dir / 'not_answered.csv').open('w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['case_id', 'shopper', 'category', 'query', 'constraints', 'reason', 'http_status', 'mode',
                    'total_matches', 'issues', 'returned_products'])
        for r in items:
            w.writerow([r['case_id'], r.get('shopper') or '', r['category'], r['query'],
                        json.dumps(r['constraints'], ensure_ascii=False), '; '.join(r['reasons']),
                        r['http_status'], r.get('mode'), r['total_matches'], '; '.join(r['issues']),
                        ' | '.join(str(p.get('parent_asin')) for p in r['products'][:3])])
    return items

def summarize(records, cases_path, base, elapsed):
    by_category = {}
    for r in records:
        slot = by_category.setdefault(r['category'], Counter())
        slot[r['outcome']] += 1
        slot['total'] += 1
    field_hits = Counter()
    for r in records:
        for issue in r['issues']:
            if issue.startswith('product['):
                m = re.search(r'\.([a-z_]+):', issue)
                if m:
                    field_hits[m.group(1)] += 1
    reason_hits = Counter()
    for r in records:
        for reason in r['reasons']:
            reason_hits[reason] += 1
    outcomes = Counter(r['outcome'] for r in records)
    return {
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'api_base': base,
        'cases_file': str(cases_path),
        'cases': len(records),
        'outcomes': dict(outcomes),
        'answered_ok': outcomes.get('answered_ok', 0),
        'refused_correctly': outcomes.get('refused_correctly', 0),
        'no_results': outcomes.get('no_results', 0),
        'failed': outcomes.get('failed', 0),
        'by_category': {k: dict(v) for k, v in sorted(by_category.items())},
        'failure_reasons': dict(reason_hits),
        'violated_fields': dict(field_hits),
        'http_status': dict(Counter(str(r['http_status']) for r in records)),
        'retried_requests': sum(1 for r in records if r['attempts'] > 1),
        'wall_seconds': round(elapsed, 1),
        'scope': 'Recorded catalog fields only. No image-ground-truth, visual audit, live stock, live price or subjective human relevance.',
    }

def report_md(summary, items):
    lines = ['# SmartShirts end-to-end query evaluation', '',
             f"Generated: {summary['generated_at']}", f"API: `{summary['api_base']}`",
             f"Queries: **{summary['cases']}** · answered correctly: **{summary['answered_ok']}** · "
             f"correct refusals: **{summary['refused_correctly']}** · no results: **{summary['no_results']}** · "
             f"failed: **{summary['failed']}**", '',
             '## Outcomes by category', '', '| Category | Total | Answered | Refused | No results | Failed |',
             '|---|---:|---:|---:|---:|---:|']
    for category, values in summary['by_category'].items():
        lines.append(f"| {category} | {values['total']} | {values.get('answered_ok', 0)} | "
                     f"{values.get('refused_correctly', 0)} | {values.get('no_results', 0)} | {values.get('failed', 0)} |")
    lines += ['', '## Failure reasons', '']
    for reason, count in sorted(summary['failure_reasons'].items(), key=lambda x: -x[1]):
        lines.append(f'- `{reason}`: {count}')
    lines += ['', '## Recorded field violations', '']
    for field, count in sorted(summary['violated_fields'].items(), key=lambda x: -x[1]):
        lines.append(f'- `{field}`: {count} product matches')
    lines += ['', '## Not answered', '', f"See `not_answered.json` / `not_answered.csv` ({len(items)} queries).", '']
    if items:
        lines += ['| Query | Category | Reason | Issue sample |', '|---|---|---|---|']
        for r in items[:30]:
            sample = r['issues'][0] if r['issues'] else (r['explanation'] or '')
            lines.append(f"| {r['query']} | {r['category']} | {', '.join(r['reasons'])} | {str(sample)[:140]} |")
    lines += ['', '## Scope limits', '',
              '- Checks use recorded catalog fields; they do not prove the shirt image physically matches the label.',
              '- Prices are historical metadata or model estimates, not live retail prices.',
              '- Sizes are recorded listing mentions, not verified live stock.',
              '- Synthetic shopper reactions are not human satisfaction evidence.',
              '- "All possible queries" cannot be enumerated; coverage is the recorded field taxonomy plus mixed, typo, refusal and boundary cases.']
    return '\n'.join(lines) + '\n'

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--cases', required=True)
    parser.add_argument('--api', default='http://127.0.0.1:8010')
    parser.add_argument('--limit', type=int, default=50)
    parser.add_argument('--workers', type=int, default=3)
    parser.add_argument('--timeout', type=int, default=120)
    parser.add_argument('--attempts', type=int, default=4)
    parser.add_argument('--out', default=None)
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    cases_path = Path(args.cases)
    cases = json.loads(cases_path.read_text(encoding='utf-8'))
    run_dir = Path(args.out) if args.out else ROOT / 'evaluation' / 'mirofish_e2e' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / 'cases.json').write_text(json.dumps(cases, indent=2), encoding='utf-8')
    done = {}
    results_path = run_dir / 'results.jsonl'
    if args.resume and results_path.exists():
        for line in results_path.read_text(encoding='utf-8').splitlines():
            if line.strip():
                row = json.loads(line)
                done[row['case_id']] = row
    pending = [c for c in cases if c['id'] not in done]
    print(f'{len(cases)} cases, {len(done)} resumed, {len(pending)} to run', flush=True)
    start = time.perf_counter()
    lock = threading.Lock()
    with results_path.open('a' if done else 'w', encoding='utf-8') as f, ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(run_case, c, args.api.rstrip('/'), args.timeout, args.attempts, args.limit): c for c in pending}
        for future in as_completed(futures):
            record = future.result()
            with lock:
                f.write(json.dumps(record, ensure_ascii=False) + '\n')
                f.flush()
                done[record['case_id']] = record
            print(f"{record['case_id']} {record['outcome']:<17} {record['query'][:80]}", flush=True)
    records = [done[c['id']] for c in cases if c['id'] in done]
    items = write_not_answered(run_dir, records)
    summary = summarize(records, cases_path, args.api, time.perf_counter() - start)
    (run_dir / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    (run_dir / 'report.md').write_text(report_md(summary, items), encoding='utf-8')
    print(json.dumps(summary, indent=2))
    print(run_dir)

if __name__ == '__main__':
    main()
