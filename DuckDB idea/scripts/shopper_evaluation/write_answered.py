"""Render the human-readable answered deliverables from the final run."""
import csv, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / 'evaluation' / 'mirofish_e2e' / 'full_20261031'
FINAL = RUN / 'final'


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def main():
    records = read_jsonl(FINAL / 'results.jsonl')
    cases = {c['id']: c for c in json.loads((FINAL / 'cases.json').read_text(encoding='utf-8'))}
    summary = json.loads((FINAL / 'summary.json').read_text(encoding='utf-8'))
    answered = sorted([r for r in records if r['outcome'] == 'answered_ok'],
                      key=lambda r: (r['category'], r['case_id']))
    refused = sorted([r for r in records if r['outcome'] == 'refused_correctly'],
                     key=lambda r: (r['category'], r['case_id']))

    by_cat = {}
    for r in answered:
        by_cat.setdefault(r['category'], 0)
        by_cat[r['category']] += 1

    lines = [
        '# Answered — SmartShirts end-to-end evaluation',
        '',
        f"Generated: 2026-10-31 · API: `http://127.0.0.1:8010` · Corpus: **{summary['cases']}** queries "
        f"(36 MiroFish interviews + 11 MiroFish posts + 208 coverage cases).",
        '',
        f"**Answered correctly: {summary['answered_ok']}** · **Correct refusals: {summary['refused_correctly']}** · "
        f"Not answered: {summary['not_answered']} (see `not answered.md`).",
        '',
        'A query counts as answered when the response returned at least one product and every returned '
        'product satisfied every constraint stated in the query, verified against recorded catalog fields. '
        'Sort queries are checked for monotonic order. Title and brand false positives cleared with catalog '
        'evidence are listed in `full_20261031/final/corrections.json`.',
        '',
        '## Answered by category',
        '',
        '| Category | Answered |',
        '|---|---:|',
    ]
    for cat in sorted(by_cat):
        lines.append(f'| {cat} | {by_cat[cat]} |')
    lines += ['', '## Answered queries', '',
              '| Case | Query | Category | Matches | Top product |',
              '|---|---|---|---:|---|']
    for r in answered:
        top = next((p.get('parent_asin') for p in (r.get('products') or []) if p.get('parent_asin')), '—')
        query = str(r['query']).replace('|', '\\|')
        lines.append(f"| {r['case_id']} | {query} | {r['category']} | {r.get('total_matches')} | {top} |")

    lines += ['', '## Correct refusals', '',
              '| Case | Query | Category | Mode |', '|---|---|---|---|']
    for r in refused:
        query = str(r['query']).replace('|', '\\|')
        lines.append(f"| {r['case_id']} | {query} | {r['category']} | {r.get('mode')} |")

    lines += ['', '## Evidence files', '',
              '- `full_20261031/final/results.jsonl` — every query, response, SQL, issues and outcome.',
              '- `full_20261031/final/summary.json` — outcome counts.',
              '- `full_20261031/final/corrections.json` — cleared checker false positives.',
              '- `answered.csv` — one row per answered query for filtering/spreadsheet work.',
              '']
    (ROOT / 'answered.md').write_text('\n'.join(lines), encoding='utf-8')

    with (ROOT / 'answered.csv').open('w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['case_id', 'shopper', 'category', 'query', 'constraints', 'outcome',
                    'http_status', 'mode', 'total_matches', 'returned_count', 'returned_products',
                    'wall_seconds'])
        for r in answered:
            w.writerow([r['case_id'], r.get('shopper') or '', r['category'], r['query'],
                        json.dumps(cases[r['case_id']].get('constraints') or {}, ensure_ascii=False),
                        r['outcome'], r['http_status'], r.get('mode'), r.get('total_matches'),
                        r.get('returned_count'),
                        ' | '.join(str(p.get('parent_asin')) for p in (r.get('products') or [])[:4]),
                        r.get('wall_seconds')])
    print('wrote', ROOT / 'answered.md', 'and', ROOT / 'answered.csv')
    print('answered', len(answered), 'refused', len(refused))


if __name__ == '__main__':
    main()
