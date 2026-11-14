"""Compare generated SQL with the shopper's stated requirements.

The returned products can satisfy every stated constraint while the SQL still
adds or replaces a filter the shopper never asked for. That is a recall and
faithfulness problem the product-level checks cannot see, so this pass reads
the recorded SQL and explanation for each case.
"""
import argparse, json, re
from collections import Counter, defaultdict
from pathlib import Path

COLORS = ['beige', 'black', 'blue', 'brown', 'burgundy', 'charcoal', 'coral', 'cream',
          'dark green', 'denim', 'gold', 'green', 'grey', 'hot pink', 'indigo', 'khaki',
          'lavender', 'light blue', 'lime', 'maroon', 'mint', 'mustard', 'navy', 'olive',
          'orange', 'peach', 'pink', 'plum', 'purple', 'red', 'rust', 'sage', 'silver',
          'tan', 'teal', 'turquoise', 'white', 'yellow']
FABRICS = ['bamboo', 'canvas', 'cashmere', 'chambray', 'corduroy', 'cotton', 'denim',
           'elastane', 'flannel', 'fleece', 'jersey', 'lace', 'linen', 'lycra', 'lyocell',
           'modal', 'nylon', 'oxford', 'polyester', 'poplin', 'rayon', 'satin',
           'seersucker', 'silk', 'spandex', 'twill', 'velvet', 'viscose', 'wool']
PATTERNS = ['plain', 'checked', 'checkered', 'plaid', 'striped', 'floral', 'polka dot',
            'graphic', 'camouflage', 'color block', 'solid']
COLUMN_CASE_KEY = {'color': 'color', 'fabric': 'fabric', 'sizes': 'size', 'pattern': 'pattern',
                   'sleeve': 'sleeve', 'pocket': 'pocket', 'fit_type': 'fit_type',
                   'brand': 'brand', 'price_inr_est': 'max_price', 'average_rating': 'min_rating'}

def norm(value):
    return str(value or '').strip().strip('|;').strip().lower()

def sql_filters(sql):
    filters = defaultdict(set)
    if not sql:
        return filters
    contains = re.compile(
        r"CONTAINS\('([|;])'\s*\|\|\s*LOWER\(COALESCE\((\w+),\s*''\)\)\s*\|\|\s*'([|;])'\s*,\s*'([^']+)'\)", re.I)
    for _, column, _, value in contains.findall(sql):
        filters[column.lower()].add(norm(value))
    for column in ('color', 'fabric', 'sleeve', 'pocket', 'fit_type', 'brand'):
        for value in re.findall(rf"\b{column}\s*=\s*'([^']+)'", sql, re.I):
            filters[column].add(norm(value))
        for values in re.findall(rf"\b{column}\s+IN\s*\(([^)]+)\)", sql, re.I):
            filters[column].update(norm(v) for v in re.findall(r"'([^']+)'", values))
    for values in re.findall(r"\bpattern\s+IN\s*\(([^)]+)\)", sql, re.I):
        filters['pattern'].update(norm(v) for v in re.findall(r"'([^']+)'", values))
    for value in re.findall(r"\bpattern\s*=\s*'([^']+)'", sql, re.I):
        filters['pattern'].add(norm(value))
    for column in ('price_inr_est', 'average_rating', 'rating_number'):
        for op, value in re.findall(rf'\b{column}\s*(<=|>=|<|>)\s*([0-9.]+)', sql):
            filters[column].add(f'{op}{value}')
    for value in re.findall(r"\btitle\s+ILIKE\s+'%([^%]+)%'", sql, re.I):
        filters['title'].add(value.strip().lower())
    for value in re.findall(r"\bstyle\s+ILIKE\s+'%([^%]+)%'", sql, re.I):
        filters['style'].add(value.strip().lower())
    return filters

def case_values(case):
    out = {}
    for key, value in case.get('constraints', {}).items():
        if isinstance(value, list):
            out[key] = {str(v).lower() for v in value}
        else:
            out[key] = {str(value).lower()}
    if case.get('sort'):
        out['sort'] = {case['sort']}
    return out

def audit(case, record):
    sql = record.get('sql') or ''
    filters = sql_filters(sql)
    stated = case_values(case)
    query = case['query'].lower()
    flags = []
    for column, values in filters.items():
        if column == 'title':
            for value in values:
                if value not in query and value not in ' '.join(case.get('constraints', {}).get('title_excludes', [])):
                    flags.append({'kind': 'unstated_title_filter', 'column': 'title', 'value': value})
            continue
        if column == 'style':
            for value in values:
                if value not in query:
                    flags.append({'kind': 'unstated_style_filter', 'column': 'style', 'value': value})
            continue
        key = COLUMN_CASE_KEY.get(column)
        if not key:
            continue
        pattern_tokens = {'plain', 'checked', 'checkered', 'checked_plaid', 'striped', 'floral',
                          'polka_dot', 'graphic_print', 'camouflage', 'color_block',
                          'horizontal_stripes', 'vertical_stripes', 'diagonal_stripes', 'other'}
        if column == 'fabric' and (values & pattern_tokens):
            flags.append({'kind': 'pattern_value_in_fabric_column', 'values': sorted(values & pattern_tokens)})
        if column == 'color' and (values & pattern_tokens):
            flags.append({'kind': 'pattern_value_in_color_column', 'values': sorted(values & pattern_tokens)})
        wanted = stated.get(key)
        if not wanted:
            if not (column in ('fabric', 'color') and values & pattern_tokens):
                flags.append({'kind': 'unstated_filter', 'column': column, 'value': sorted(values)})
            continue
        if key == 'max_price':
            numbers = {float(v.lstrip('<>=')) for v in values if re.search(r'[0-9]', v)}
            if numbers and min(numbers) != float(next(iter(wanted))):
                flags.append({'kind': 'price_filter_changed', 'column': column,
                              'stated': sorted(wanted), 'sql': sorted(values)})
            continue
        if key == 'min_rating':
            numbers = {float(v.lstrip('<>=')) for v in values if re.search(r'[0-9]', v)}
            if numbers and max(numbers) != float(next(iter(wanted))):
                flags.append({'kind': 'rating_filter_changed', 'column': column,
                              'stated': sorted(wanted), 'sql': sorted(values)})
            continue
        if column == 'sizes' and not values & wanted:
            flags.append({'kind': 'size_replaced', 'stated': sorted(wanted), 'sql': sorted(values)})
            continue
        if column == 'fabric' and not values & wanted and not values & pattern_tokens:
            flags.append({'kind': 'fabric_replaced', 'stated': sorted(wanted), 'sql': sorted(values)})
            continue
        extra = {v for v in values - wanted if v not in query}
        if extra:
            flags.append({'kind': 'unstated_filter_value', 'column': column,
                          'stated': sorted(wanted), 'sql': sorted(values), 'extra': sorted(extra)})
    explanation = str(record.get('explanation') or '')
    low = explanation.lower()
    for color in COLORS:
        if re.search(r'\b' + re.escape(color) + r'\b', low) and not re.search(r'\b' + re.escape(color) + r'\b', query):
            flags.append({'kind': 'explanation_unstated_color', 'value': color})
    for fabric in FABRICS:
        if re.search(r'\b' + re.escape(fabric) + r'\b', low) and not re.search(r'\b' + re.escape(fabric) + r'\b', query):
            flags.append({'kind': 'explanation_unstated_fabric', 'value': fabric})
    for value in re.findall(r'(?:under|below|budget|price)\D{0,20}([0-9][0-9,]*)', low):
        if value.replace(',', '') not in query.replace(',', ''):
            flags.append({'kind': 'explanation_unstated_price', 'value': value})
    for value in re.findall(r'\bsize\s+([a-z0-9]+)\b', low):
        if value not in query:
            flags.append({'kind': 'explanation_unstated_size', 'value': value})
    for value in re.findall(r'\b(full|long|half|short)[- ]sleeve\b', low):
        if f'{value} sleeve' not in query and f'{value}-sleeve' not in query:
            flags.append({'kind': 'explanation_unstated_sleeve', 'value': value})
    return flags

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', required=True)
    args = parser.parse_args()
    run = Path(args.run)
    cases = {c['id']: c for c in json.loads((run / 'cases.json').read_text(encoding='utf-8'))}
    records = [json.loads(line) for line in (run / 'results.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
    audited = []
    by_kind = Counter()
    by_column = Counter()
    for record in records:
        case = cases.get(record['case_id'], {})
        flags = audit(case, record)
        for flag in flags:
            by_kind[flag['kind']] += 1
            if flag.get('column'):
                by_column[flag['column']] += 1
        if flags:
            audited.append({'case_id': record['case_id'], 'query': record['query'],
                            'category': record.get('category'), 'outcome': record['outcome'],
                            'constraints': case.get('constraints', {}), 'flags': flags,
                            'http_status': record.get('http_status'), 'mode': record.get('mode'),
                            'sql': record.get('sql'), 'explanation': record.get('explanation')})
    answered_over = [a for a in audited if a['outcome'] == 'answered_ok']
    empty_with_flags = [a for a in audited if a['outcome'] == 'no_results']
    http422 = Counter()
    for record in records:
        if record.get('http_status') == 422:
            body = record.get('retry_errors', [{}])[0].get('body', {}) if record.get('retry_errors') else {}
            detail = body.get('detail') if isinstance(body, dict) else str(body)
            if 'catalog column' in str(detail):
                http422['unknown catalog column: size'] += 1
            elif 'budget' in str(detail).lower():
                http422['unparseable budget phrase'] += 1
            elif 'SQL could not run' in str(detail):
                http422['generated SQL could not run'] += 1
            else:
                http422[str(detail)[:120]] += 1
    result = {
        'run': str(run),
        'cases': len(records),
        'cases_with_sql_or_explanation_flags': len(audited),
        'answered_ok_with_flags': len(answered_over),
        'no_results_with_flags': len(empty_with_flags),
        'flag_kinds': dict(by_kind),
        'flag_columns': dict(by_column),
        'http_422_reasons': dict(http422),
        'examples': audited[:40],
    }
    (run / 'analysis.json').write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
    lines = ['# SQL / explanation audit', '', f"Run: `{run}`", f"Cases: **{len(records)}**",
             f"Cases with an SQL or explanation flag: **{len(audited)}**",
             f"Answered-ok cases that are still over-constrained: **{len(answered_over)}**",
             f"No-result cases with parser flags: **{len(empty_with_flags)}**", '',
             '## Flags by kind', '', '| Kind | Count |', '|---|---:|']
    for kind, count in by_kind.most_common():
        lines.append(f'| {kind} | {count} |')
    if by_column:
        lines += ['', '## Flags by SQL column', '', '| Column | Count |', '|---|---:|']
        for column, count in by_column.most_common():
            lines.append(f'| {column} | {count} |')
    if http422:
        lines += ['', '## HTTP 422 reasons', '', '| Reason | Count |', '|---|---:|']
        for reason, count in http422.most_common():
            lines.append(f'| {reason} | {count} |')
    lines += ['', '## Examples', '']
    for item in audited[:25]:
        lines.append(f"### {item['case_id']} · {item['outcome']}")
        lines.append(f"Query: {item['query']}")
        lines.append(f"Stated: `{json.dumps(item['constraints'], ensure_ascii=False)}`")
        lines.append('Flags: ' + '; '.join(f"{f['kind']}={f.get('value') or f.get('sql')}" for f in item['flags'][:6]))
        if item.get('sql'):
            lines.append(f"SQL: `{item['sql'][:400]}`")
        lines.append('')
    (run / 'analysis.md').write_text('\n'.join(lines), encoding='utf-8')
    print(json.dumps({k: result[k] for k in ('cases', 'cases_with_sql_or_explanation_flags',
                                             'answered_ok_with_flags', 'no_results_with_flags',
                                             'flag_kinds', 'http_422_reasons')}, indent=2))

if __name__ == '__main__':
    main()
