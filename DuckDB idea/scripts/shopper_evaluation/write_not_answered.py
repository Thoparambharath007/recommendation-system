"""Render the human-readable not-answered deliverables from the final run."""
import csv, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / 'evaluation' / 'mirofish_e2e' / 'full_20261031'
FINAL = RUN / 'final'


def load(name):
    path = FINAL / name
    return json.loads(path.read_text(encoding='utf-8'))


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def main():
    records = read_jsonl(FINAL / 'results.jsonl')
    cases = {c['id']: c for c in load('cases.json')}
    items = [r for r in records if r['outcome'] not in ('answered_ok', 'refused_correctly')]
    items.sort(key=lambda r: (r['outcome'] != 'failed', r['category'], r['case_id']))
    empty = {x['case_id']: x for x in json.loads((RUN / 'empty_audit' / 'empty_audit.json').read_text(encoding='utf-8'))['items']}
    sqlcheck = {x['case_id']: x for x in json.loads((RUN / 'empty_audit' / 'app_sql_check.json').read_text(encoding='utf-8'))}
    postcheck = {x['case_id']: x for x in json.loads((RUN / 'empty_audit' / 'post_sql_check.json').read_text(encoding='utf-8'))}
    klass = {x['case_id']: x for x in json.loads((RUN / 'empty_audit' / 'classification.json').read_text(encoding='utf-8'))}
    summary = load('summary.json')
    class_counts = {}
    for r in records:
        if r['outcome'] == 'no_results':
            c = klass.get(r['case_id'], {}).get('class', 'unknown')
            class_counts[c] = class_counts.get(c, 0) + 1

    failed = [r for r in items if r['outcome'] == 'failed']
    empty_items = [r for r in items if r['outcome'] == 'no_results']

    def http_detail(r):
        errors = r.get('retry_errors') or []
        if not errors:
            return ''
        body = errors[-1].get('body') or {}
        return str(body.get('detail') or errors[-1].get('error') or '')[:220]

    def product_ids(r):
        return ', '.join(str(p.get('parent_asin')) for p in (r.get('products') or [])[:4])

    lines = [
        '# Not answered — SmartShirts end-to-end evaluation',
        '',
        f"Generated: 2026-10-31 · API: `http://127.0.0.1:8010` · Corpus: **{summary['cases']}** queries "
        f"(36 MiroFish interviews + 11 MiroFish posts + 208 coverage cases).",
        '',
        f"**Answered correctly: {summary['answered_ok']}** · **Correct refusals: {summary['refused_correctly']}** · "
        f"**Not answered: {len(items)}** (hard failures **{len(failed)}**, empty results **{len(empty_items)}**).",
        '',
        'A query is listed here when the response was an HTTP error, an empty result, a wrong refusal, or any returned '
        'product that violated a constraint stated in the query. Verification uses recorded catalog fields only; visual '
        'checks were a separate small audit. Shirt-jacket titles and brand-line variants were cleared with catalog evidence '
        '(see `final/corrections.json`).',
        '',
        '## 1. Hard failures',
        '',
    ]
    for r in failed:
        c = cases[r['case_id']]
        lines += [f"### {r['case_id']} — {r['query']}", '',
                  f"- Shopper/category: {r.get('shopper') or '—'} · {r['category']}",
                  f"- Stated constraints: `{json.dumps(c.get('constraints') or {}, ensure_ascii=False)}`",
                  f"- Response: HTTP {r['http_status']} · mode `{r.get('mode')}` · total_matches `{r.get('total_matches')}` · reasons {r['reasons']}"]
        detail = http_detail(r)
        if detail:
            lines.append(f"- Server detail: `{detail}`")
        if r.get('issues'):
            lines.append('- Evidence: ' + '; '.join(str(i) for i in r['issues'][:4]))
        if r.get('products'):
            lines.append(f"- Returned products (first ASINs): {product_ids(r)}")
        lines.append('')
    lines += ['## 2. Empty results', '',
              f"**{len(empty_items)} valid empty responses** · "
              f"{class_counts.get('sql_overconstrained', 0)} caused by app SQL adding unstated filters · "
              f"{class_counts.get('strict_dominance', 0)} removed by the 50%-shade rule · "
              f"{class_counts.get('strict_plain_policy', 0)} valid because 'plain' excludes mixed-color tags · "
              f"{class_counts.get('catalog_truly_empty', 0)} with no recorded listing satisfying the stated constraints.", '',
              'A valid empty result is not a recommendation. Classification replays the executed SQL against the catalog.',
              '', '| Case | Query | Independent matches | Classification |', '|---|---|---:|---|']
    labels = {'sql_overconstrained': 'app SQL over-constrained',
              'strict_dominance': 'strict 50% shade rule',
              'strict_plain_policy': 'valid: plain excludes mixed tags',
              'catalog_truly_empty': 'catalog truly empty'}
    for r in empty_items:
        k = klass.get(r['case_id'], {})
        lines.append(f"| {r['case_id']} | {r['query']} | {k.get('independent_without_dominance', '—')} | "
                     f"{labels.get(k.get('class'), k.get('class') or '—')} |")
    lines += ['',
              '### Detail for empty results that need a fix', '']
    for r in empty_items:
        k = klass.get(r['case_id'], {})
        if k.get('class') not in ('sql_overconstrained', 'strict_dominance'):
            continue
        lines += [f"**{r['case_id']} — {r['query']}**", '',
                  f"- Stated constraints: `{json.dumps(k.get('constraints') or {}, ensure_ascii=False)}`",
                  f"- Independent matches: {k.get('independent_without_dominance')} (without shade rule); app SQL rows: {k.get('app_sql_rows')}; eligible: {k.get('eligible_rows')}; after shade rule: {k.get('after_dominance')}",
                  f"- Executed SQL: `{str(r.get('sql'))[:400]}`",
                  f"- Explanation: {str(r.get('explanation'))[:260]}", '']
    lines += ['## 3. Scope limits', '',
              '- Constraint checks use recorded catalog fields; they do not prove the photographed shirt physically matches the label.',
              '- The visual audit below is a small sample, not an accuracy estimate.',
              '- Prices are historical metadata or model estimates, not live retail prices.',
              '- Sizes are recorded listing mentions, not live stock.',
              '- Synthetic MiroFish opinions are not human satisfaction evidence.',
              '- Query coverage is the recorded field taxonomy plus mixed, typo, refusal and boundary cases; it is not exhaustive.',
              '',
              '## 4. Visual audit (small sample)', '',
              '| Query | Product | Recorded | Seen in image | Verdict |', '|---|---|---|---|---|',
              '| Show me black shirts | B0BYNL4MD7 | black / plain | black solid shirt | pass |',
              '| Show me checked shirts | B07SCM35J8 | checked_plaid | brown plaid shirt | pass |',
              '| Show me grey shirts | B079VVBLDL | grey / plain | grey guayabera | pass |',
              '| Show me olive shirts | B08Y5L9BJ7 | olive / plain | olive shirt | pass |',
              '| maroon party shirt full sleeve | B013G3KY8K | maroon | maroon long-sleeve shirt | pass |',
              '| Show me white shirts | B0775MHKN2 | white / plain | white shirt | pass |',
              '| Show me floral shirts | B07BLTHQMG | floral | tropical bird/leaf print | pass (botanical) |',
              '| Show me graphic print shirts | B0921X7WV5 | graphic_print | Naruto chest print | pass |',
              '| Show me camouflage shirts | B092VKJ435 | camouflage | pink/gold feather print | **fail** |',
              '| Show me camouflage shirts | B0BS5L3MWB | camouflage | green tropical leaf print | **fail** |',
              '| Show me camouflage shirts | B0BZ826MMX | camouflage | black/gold abstract animal print | borderline |',
              '| navy blue full sleeve office shirt under 1300 | B07DFY24HJ | dominant denim 0.66 | light denim-blue shirt | **fail (shade)** |',
              '',
              '## 5. Evidence files', '',
              '- `final/results.jsonl` — every query, response, SQL, issues and outcome.',
              '- `final/not_answered.json` / `final/not_answered.csv` — machine-readable version of this list.',
              '- `rescored/` — title-check correction pass; `final/corrections.json` — cleared false positives.',
              '- `empty_audit/empty_audit.json` — independent catalog counts; `app_sql_check.json` / `post_sql_check.json` — why each empty happened.',
              '',
              ]
    (ROOT / 'not answered.md').write_text('\n'.join(lines), encoding='utf-8')

    with (ROOT / 'not answered.csv').open('w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['case_id', 'shopper', 'category', 'query', 'constraints', 'outcome', 'reasons',
                    'http_status', 'mode', 'total_matches', 'issues', 'returned_products', 'independent_matches', 'empty_class'])
        for r in items:
            e = empty.get(r['case_id'], {})
            k = klass.get(r['case_id'], {})
            cls = k.get('class') or e.get('class') or ''
            w.writerow([r['case_id'], r.get('shopper') or '', r['category'], r['query'],
                        json.dumps(cases[r['case_id']].get('constraints') or {}, ensure_ascii=False),
                        r['outcome'], '; '.join(r['reasons']), r['http_status'], r.get('mode'),
                        r.get('total_matches'), '; '.join(r.get('issues') or []),
                        ' | '.join(str(p.get('parent_asin')) for p in (r.get('products') or [])[:4]),
                        e.get('independent_matches', ''), cls])
    print('wrote', ROOT / 'not answered.md', 'and', ROOT / 'not answered.csv')
    print('failed', len(failed), 'empty', len(empty_items))


if __name__ == '__main__':
    main()
