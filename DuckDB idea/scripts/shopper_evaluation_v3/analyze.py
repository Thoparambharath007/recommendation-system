"""Summarise SmartShirts v3 MiroFish evaluation results (independent checks)."""
import json, csv, sys, statistics as st
from collections import Counter, defaultdict
from pathlib import Path
RES, AUDIT, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
R = [json.loads(l) for l in RES.read_text(encoding='utf-8').splitlines() if l.strip()]
audit = {a['id']: a for a in json.loads(AUDIT.read_text(encoding='utf-8'))} if AUDIT.exists() else {}
for r in R:
    o = r['outcome']
    if o == 'empty':
        a = audit.get(r['id'], {}).get('audit')
        k = r.get('constraints') or {}
        single = isinstance(k.get('color'), str) and 'pattern' not in k and 'pattern_excludes' not in k
        r['final'] = {'catalog_no_match': 'empty_true_no_match', 'needs_review': 'empty_needs_review',
                      'candidates_exist': 'empty_dominance_rule' if single else 'empty_unexplained'}.get(a, 'empty_unaudited')
    else:
        r['final'] = o
GROUP = {'pass': 'correct', 'pass_partial_review': 'correct (partly unverifiable)', 'correct_refusal': 'correct', 'clarification': 'acceptable clarification',
         'empty_true_no_match': 'correct (true no-match)', 'empty_dominance_rule': 'empty by single-colour rule', 'empty_needs_review': 'needs review',
         'empty_unexplained': 'defect', 'empty_unaudited': 'needs review', 'constraint_violation': 'defect', 'ignored_unsupported': 'defect',
         'refusal_of_search': 'possible defect', 'clarification_of_search': 'possible defect', 'http_error': 'defect'}
fin = Counter(r['final'] for r in R); grp = Counter(GROUP.get(r['final'], r['final']) for r in R)
def table(counter, total):
    return '\n'.join(f'| {k} | {v} | {100*v/total:.1f}% |' for k, v in counter.most_common())
by = lambda key: {k: Counter(r['final'] for r in R if (r.get(key) or 'none') == k) for k in sorted({(r.get(key) or 'none') for r in R})}
cat_of = lambda r: (r.get('constraints') or {}).get('category') or 'unspecified'
bycat = defaultdict(Counter)
for r in R: bycat[cat_of(r)][r['final']] += 1
field_viol = Counter(); field_seen = Counter()
for r in R:
    for f in (r.get('constraints') or {}): field_seen[f] += 1
    if r['final'] == 'constraint_violation':
        for f in {i.split('.')[1].split(':')[0] for i in r.get('issues', [])}: field_viol[f] += 1
secs = [r['secs'] for r in R if r.get('secs') is not None]
plan = Counter(r.get('plan_source') or r.get('mode') or 'none' for r in R if r.get('status') == 200)
summary = {'queries': len(R), 'shoppers': len({r['shopper'] for r in R}), 'mirofish_agents': len({r.get('agent_id') for r in R}),
           'final_outcomes': fin, 'groups': grp, 'by_category': bycat, 'by_slot': by('slot'), 'by_source': by('source'),
           'violations_by_field': field_viol, 'constraint_fields_seen': field_seen, 'plan_source': plan,
           'latency_s': {'median': st.median(secs), 'p90': sorted(secs)[int(.9*len(secs))], 'max': max(secs)} if secs else None}
OUT.mkdir(parents=True, exist_ok=True)
(OUT/'summary.json').write_text(json.dumps(summary, indent=1, default=dict), encoding='utf-8')
bad = [r for r in R if GROUP.get(r['final']) in ('defect', 'possible defect', 'needs review')]
with open(OUT/'not_answered.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['id', 'shopper', 'slot', 'final_outcome', 'query', 'shopper_expectation', 'checked_constraints', 'mode', 'plan_source', 'total_matches', 'issues', 'sql'])
    for r in bad: w.writerow([r['id'], r['shopper'], r.get('slot'), r['final'], r['query'], r.get('expectation'), json.dumps(r.get('constraints'), ensure_ascii=False), r.get('mode'), r.get('plan_source'), r.get('total'), ' ; '.join(r.get('issues', [])[:4]), r.get('sql')])
N = len(R)
md = [f"# SmartShirts × MiroFish v3 evaluation (shirts + T-shirts)\n",
      f"- Queries evaluated: **{N}** from **{summary['shoppers']}** synthetic shoppers, voiced by **{summary['mirofish_agents']}** MiroFish agents.",
      f"- Median latency {summary['latency_s']['median']:.2f} s, 90th percentile {summary['latency_s']['p90']:.2f} s.\n" if secs else '',
      "## Outcome groups\n\n| Group | Queries | Share |\n|---|---|---|", table(grp, N),
      "\n## Detailed outcomes\n\n| Outcome | Queries | Share |\n|---|---|---|", table(fin, N),
      "\n## By garment named in the query\n"]
for k, c in bycat.items():
    t = sum(c.values()); md.append(f"- **{k}** ({t}): " + ', '.join(f'{a} {b}' for a, b in c.most_common()))
md += ["\n## By query type (shopper slot)\n"] + [f"- **{k}** ({sum(c.values())}): " + ', '.join(f'{a} {b}' for a, b in c.most_common()) for k, c in summary['by_slot'].items()]
md += ["\n## Constraint violations by field (queries)\n", '\n'.join(f'- {k}: {v}' for k, v in field_viol.most_common()) or '- none',
       "\n## Planner route\n", '\n'.join(f'- {k}: {v}' for k, v in plan.most_common())]
(OUT/'report.md').write_text('\n'.join(md), encoding='utf-8')
print(json.dumps({'N': N, 'groups': grp, 'final': fin}, indent=1, default=dict))
