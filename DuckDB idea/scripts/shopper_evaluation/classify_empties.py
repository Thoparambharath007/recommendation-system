"""Classify every empty response by replaying its SQL and counting catalog rows."""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from query_engine import Catalog
from check_empties import build_where

RUN = ROOT / 'evaluation' / 'mirofish_e2e' / 'full_20261031'
GROUP = "CASE WHEN trim(coalesce(s.image_url,'')) <> '' THEN 'url:' || trim(s.image_url) ELSE 'id:' || s.parent_asin END"


def load_jsonl(path):
    return [json.loads(l) for l in Path(path).read_text(encoding='utf-8').splitlines() if l.strip()]


def count(con, where):
    return con.execute('SELECT count(DISTINCT ' + GROUP + ') FROM shirts s JOIN catalog_quality q USING(parent_asin) WHERE ' + where).fetchone()[0]


def main():
    records = [r for r in load_jsonl(RUN / 'final' / 'results.jsonl') if r['outcome'] == 'no_results']
    cases = {c['id']: c for c in json.loads((RUN / 'final' / 'cases.json').read_text(encoding='utf-8'))}
    catalog = Catalog()
    items = []
    with catalog.connect() as con:
        for r in records:
            case = cases[r['case_id']]
            cons = dict(case.get('constraints') or {})
            dominant = cons.pop('dominant_color', None)
            loose_where = build_where(cons) if cons else 'q.eligible'
            independent_loose = count(con, loose_where)
            independent_strict = count(con, build_where(case.get('constraints') or {})) if case.get('constraints') else independent_loose
            sql = r.get('sql')
            app_rows = eligible = after_dom = None
            sql_error = None
            color_guess = cons.get('color')
            color_guess = color_guess[0] if isinstance(color_guess, list) else color_guess
            dominant_guess = dominant or color_guess
            if sql:
                try:
                    app_rows = con.execute('SELECT count(*) FROM (' + sql + ')').fetchone()[0]
                    eligible = con.execute('SELECT count(*) FROM (' + sql + ') m JOIN shirts s USING(parent_asin) '
                                           'JOIN catalog_quality q USING(parent_asin) WHERE q.eligible').fetchone()[0]
                    if dominant_guess:
                        after_dom = con.execute('SELECT count(*) FROM (' + sql + ') m JOIN shirts s USING(parent_asin) '
                                                'JOIN catalog_quality q USING(parent_asin) WHERE q.eligible AND q.main_color = ? '
                                                'AND (q.main_color_share >= 0.5 OR q.label_fallback)', [dominant_guess]).fetchone()[0]
                except Exception as exc:
                    sql_error = f'{type(exc).__name__}: {exc}'
            exact_color = bool(sql and re.search(r"lower\(trim\(coalesce\(color\s*,\s*''\)\)\)\s*=\s*'", sql, re.I))
            plain_policy = bool(sql and re.search(r"pattern\s*=\s*'plain'", sql))
            literal_fabric = bool(sql and "';fabric;'" in sql)
            if sql_error or app_rows is None:
                cls = 'sql_error'
            elif app_rows == 0:
                if exact_color and plain_policy and independent_loose and not literal_fabric:
                    cls = 'strict_plain_policy'
                elif independent_loose:
                    cls = 'sql_overconstrained'
                else:
                    cls = 'catalog_truly_empty'
            elif after_dom == 0:
                cls = 'strict_dominance'
            elif eligible == 0:
                cls = 'ineligible_products'
            else:
                cls = 'post_sql_unknown'
            items.append({
                'case_id': r['case_id'], 'query': r['query'], 'category': r['category'],
                'constraints': case.get('constraints') or {},
                'independent_strict': independent_strict,
                'independent_without_dominance': independent_loose,
                'app_sql_rows': app_rows, 'eligible_rows': eligible, 'after_dominance': after_dom,
                'class': cls, 'sql_error': sql_error, 'sql': sql,
            })
    out = Path(RUN) / 'empty_audit'
    (out / 'classification.json').write_text(json.dumps(items, indent=2), encoding='utf-8')
    lines = ['# Empty-result classification', '',
             '| Case | Query | Independent (strict) | Without dominance | App SQL rows | Class |', '|---|---|---:|---:|---:|---|']
    for x in items:
        lines.append(f"| {x['case_id']} | {x['query']} | {x['independent_strict']} | {x['independent_without_dominance']} | "
                     f"{x['app_sql_rows']} | {x['class']} |")
    (out / 'classification.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    from collections import Counter
    print(json.dumps(dict(Counter(x['class'] for x in items)), indent=2))
    for x in items:
        print(f"{x['case_id']:<22} {x['class']:<24} strict={x['independent_strict']:<5} loose={x['independent_without_dominance']:<5} app={x['app_sql_rows']} {x['query'][:55]}")


if __name__ == '__main__':
    main()
