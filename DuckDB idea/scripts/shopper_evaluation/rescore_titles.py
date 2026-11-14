"""Re-score recorded title flags after the non-shirt rule correction.

The full run used a word list that treated the brand name "Calvin Klein Jeans"
as a jeans product. This pass re-evaluates only title issues from the recorded
evidence; all other constraints and API responses are unchanged.
"""
import argparse, ast, json, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate_api as ev
from shopper_checks import _non_shirt_hit

def rescore_issue(issue):
    marker = ' in '
    if '.title: non-shirt term' not in issue or marker not in issue:
        return True
    try:
        title = ast.literal_eval(issue[issue.rfind(marker) + len(marker):])
    except (ValueError, SyntaxError):
        return True
    return _non_shirt_hit(title) is not None

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', required=True)
    args = parser.parse_args()
    run = Path(args.run)
    cases = {c['id']: c for c in json.loads((run / 'cases.json').read_text(encoding='utf-8'))}
    records = [json.loads(line) for line in (run / 'results.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
    kept_count = removed_count = 0
    for record in records:
        case = cases[record['case_id']]
        if record.get('http_status') == 200:
            kept = []
            for issue in record['issues']:
                if rescore_issue(issue):
                    kept.append(issue)
                    kept_count += 1
                else:
                    removed_count += 1
            record['issues'] = kept
        reasons = []
        issues = record['issues']
        if record.get('http_status') != 200:
            reasons.append('http_error' if record.get('http_status') else 'request_exception')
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
        if case.get('expect') == 'search' and record.get('mode') in ('clarification', 'unsupported'):
            reasons.append(f"{record.get('mode')}_for_search")
        reasons = list(dict.fromkeys(reasons))
        if record.get('http_status') == 200 and not reasons:
            outcome = 'refused_correctly' if case.get('expect') in ('unsupported', 'clarification') else 'answered_ok'
        elif reasons == ['no_results']:
            outcome = 'no_results'
        else:
            outcome = 'failed'
        record['reasons'] = reasons
        record['outcome'] = outcome
        record['rescored_with'] = 'non_shirt_rule_v2'
    out = run / 'rescored'
    out.mkdir(exist_ok=True)
    (out / 'cases.json').write_text(json.dumps(list(cases.values()), indent=2, ensure_ascii=False), encoding='utf-8')
    with (out / 'results.jsonl').open('w', encoding='utf-8') as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + '\n')
    items = ev.write_not_answered(out, records)
    summary = ev.summarize(records, run / 'cases.json', 'http://127.0.0.1:8010', 0)
    summary['rescored_from'] = str(run)
    summary['rescored_with'] = 'non_shirt_rule_v2'
    summary['title_issues_removed'] = removed_count
    (out / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    (out / 'report.md').write_text(ev.report_md(summary, items), encoding='utf-8')
    print(json.dumps({'records': len(records), 'title_issues_removed': removed_count,
                      'outcomes': summary['outcomes'], 'not_answered': len(items)}, indent=2))

if __name__ == '__main__':
    main()
