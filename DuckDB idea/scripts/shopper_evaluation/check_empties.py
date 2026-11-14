"""Independently count catalog matches for queries the app answered with zero results.

Uses recorded parquet fields and the same eligibility table as the app, but not the
app's query planner, so a zero from the app can be classified as:
  catalog_has_matches  -> the application failed to answer a searchable request
  catalog_truly_empty  -> valid empty result for the recorded catalog
"""
import argparse, json
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
import sys
sys.path.insert(0, str(ROOT))
from query_engine import Catalog


def sql_literal(v):
    return "'" + str(v).replace("'", "''") + "'"


def token_clause(column, sep, values):
    parts = []
    for v in values:
        parts.append(
            f"EXISTS (SELECT 1 FROM unnest(string_split(lower(coalesce(s.{column},'')), {sql_literal(sep)})) AS t(v) "
            f"WHERE trim(t.v) = lower({sql_literal(v)}))")
    return '(' + ' OR '.join(parts) + ')'


def build_where(constraints):
    clauses = ['q.eligible']
    for field, want in constraints.items():
        if field in ('color', 'fabric', 'size'):
            values = want if isinstance(want, list) else [want]
            col, sep = ('sizes', '|') if field == 'size' else (field, '|' if field == 'color' else ';')
            clauses.append(token_clause(col, sep, values))
        elif field == 'dominant_color':
            values = want if isinstance(want, list) else [want]
            clauses.append('(q.main_color IN (' + ','.join(sql_literal(v) for v in values) +
                           ') AND q.main_color_share IS NOT NULL AND q.main_color_share >= 0.5)')
        elif field == 'pattern':
            values = want if isinstance(want, list) else [want]
            clauses.append('s.pattern IN (' + ','.join(sql_literal(v) for v in values) + ')')
        elif field in ('sleeve', 'pocket', 'fit_type'):
            values = want if isinstance(want, list) else [want]
            clauses.append('lower(s.' + field + ') IN (' + ','.join(sql_literal(str(v).lower()) for v in values) + ')')
        elif field == 'brand':
            clauses.append('lower(trim(s.brand)) = lower(' + sql_literal(want) + ')')
        elif field == 'max_price':
            clauses.append(f's.price_inr_est IS NOT NULL AND s.price_inr_est <= {float(want)}')
        elif field == 'min_rating':
            clauses.append(f's.average_rating IS NOT NULL AND s.average_rating >= {float(want)}')
        elif field == 'color_excludes':
            clauses.append('NOT ' + token_clause('color', '|', want))
        elif field == 'fabric_excludes':
            clauses.append('NOT ' + token_clause('fabric', ';', want))
        elif field == 'title_excludes':
            for term in want:
                clauses.append('s.title NOT ILIKE ' + sql_literal('%' + str(term) + '%'))
        elif field in ('style', 'pocket'):
            values = want if isinstance(want, list) else [want]
            clauses.append('lower(s.' + field + ') IN (' + ','.join(sql_literal(str(v).lower()) for v in values) + ')')
    return ' AND '.join(clauses)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', required=True)
    ap.add_argument('--out', default=None)
    args = ap.parse_args()
    run = Path(args.run)
    records = [json.loads(l) for l in (run / 'rescored' / 'results.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
    cases = {c['id']: c for c in json.loads((run / 'rescored' / 'cases.json').read_text(encoding='utf-8'))}
    targets = [r for r in records if r['outcome'] == 'no_results']
    out_dir = Path(args.out) if args.out else run / 'empty_audit'
    out_dir.mkdir(parents=True, exist_ok=True)

    catalog = Catalog()
    results = []
    with catalog.connect() as con:
        con.execute('CREATE TEMP VIEW quality AS SELECT * FROM catalog_quality')
        for r in targets:
            case = cases[r['case_id']]
            where = build_where(case.get('constraints') or {})
            group = "CASE WHEN trim(coalesce(s.image_url,'')) <> '' THEN 'url:' || trim(s.image_url) ELSE 'id:' || s.parent_asin END"
            try:
                count = con.execute(
                    'SELECT count(DISTINCT ' + group + ') FROM shirts s JOIN quality q USING(parent_asin) WHERE ' + where
                ).fetchone()[0]
                sample = [row[0] for row in con.execute(
                    'SELECT DISTINCT s.parent_asin FROM shirts s JOIN quality q USING(parent_asin) WHERE ' + where +
                    ' ORDER BY 1 LIMIT 5').fetchall()]
                error = None
            except Exception as exc:
                count, sample, error = None, [], f'{type(exc).__name__}: {exc}'
            results.append({
                'case_id': r['case_id'], 'query': r['query'], 'category': r['category'],
                'constraints': case.get('constraints'), 'class': (
                    'catalog_has_matches' if count else 'catalog_truly_empty' if count == 0 else 'audit_error'),
                'independent_matches': count, 'sample_asins': sample, 'sql_where': where, 'error': error,
                'app_mode': r.get('mode'), 'app_explanation': r.get('explanation'), 'app_sql': r.get('sql'),
            })
            print(f"{r['case_id']:<22} {str(count):>7}  {r['query'][:70]}")

    has = [x for x in results if x['class'] == 'catalog_has_matches']
    empty = [x for x in results if x['class'] == 'catalog_truly_empty']
    err = [x for x in results if x['class'] == 'audit_error']
    summary = {
        'run': str(run), 'no_results_cases': len(results),
        'catalog_has_matches': len(has), 'catalog_truly_empty': len(empty), 'audit_errors': len(err),
        'items': results,
    }
    (out_dir / 'empty_audit.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    lines = ['# Empty-result audit', '',
             f"Cases with zero results: **{len(results)}** · catalog has matches: **{len(has)}** · truly empty: **{len(empty)}**", '',
             '| Case | Query | Independent matches | Class |', '|---|---|---:|---|']
    for x in results:
        lines.append(f"| {x['case_id']} | {x['query']} | {x['independent_matches']} | {x['class']} |")
    (out_dir / 'empty_audit.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps({'no_results': len(results), 'has_matches': len(has), 'truly_empty': len(empty), 'errors': len(err)}))
    print(out_dir)


if __name__ == '__main__':
    main()
