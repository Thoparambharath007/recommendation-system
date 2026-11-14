"""Final classification + report for the SmartShirts x MiroFish v3 test (shirts + T-shirts)."""
import json, re, csv, statistics as st, sys
from collections import Counter, defaultdict
from pathlib import Path
D = Path(sys.argv[1])
ALL = [json.loads(l) for l in (D/'SmartShirts_eval_v3_results.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
audit = {a['id']: a for a in json.loads((D/'empty_audit.json').read_text(encoding='utf-8'))}
BTN_SHIRT = re.compile(r'\bbutton[\s-]*(?:down|up)?[\s-]*shirts?\b', re.I)
REAL_BTN = re.compile(r'buttons?\s+(?:in|colou?r|of)|(?:gold|golden|black|white|red|blue|silver|wooden|metal|pearl|brown|contrast)\s+buttons|button colou?r', re.I)
def classify(r):
    o, mode = r['outcome'], r.get('mode')
    indep = any(n.startswith('unsupported') for n in r.get('notes') or [])
    if mode == 'unsupported':
        if indep: return 'Correct refusal', 'correct'
        if BTN_SHIRT.search(r['query']) and any('button' in u.lower() for u in r.get('unsupported') or []) and not REAL_BTN.search(r['query']):
            return 'Wrong refusal: "button shirt" read as button colour', 'defect'
        return 'Refusal without an unsupported attribute', 'possible defect'
    if mode == 'clarification':
        return ('Clarification (vague/ambiguous request)', 'acceptable') if (r.get('expectation') != 'search' or r.get('review')) else ('Clarification for a searchable request', 'possible defect')
    if o == 'ignored_unsupported': return 'Unsupported requirement ignored, products returned', 'defect'
    if o == 'empty':
        a = audit.get(r['id'], {}).get('audit'); k = r.get('constraints') or {}
        single = isinstance(k.get('color'), str) and 'pattern' not in k and 'pattern_excludes' not in k
        if a == 'catalog_no_match': return 'Empty: catalog truly has no match', 'correct'
        if a == 'candidates_exist' and single: return 'Empty: single-colour rule (colour not dominant)', 'by design'
        if a == 'candidates_exist': return 'Empty although catalog has candidates', 'defect'
        return 'Empty: needs manual review', 'review'
    if o == 'constraint_violation': return 'Returned product breaks a requirement', 'defect'
    if o in ('pass', 'pass_partial_review'): return 'All returned products satisfy the request', 'correct'
    return o, 'other'
ev = [r for r in ALL if r['language'] == 'en' and r['run'] != 'not_run' and r.get('status') == 200]
for r in ev: r['final'], r['group'] = classify(r)
def tab(rows):
    c = Counter(r['final'] for r in rows); n = len(rows)
    return '\n'.join(f'| {k} | {v} | {100*v/n:.1f}% |' for k, v in c.most_common())
def gtab(rows):
    c = Counter(r['group'] for r in rows); n = len(rows)
    return '\n'.join(f'| {k} | {v} | {100*v/n:.1f}% |' for k, v in c.most_common())
fp = [r for r in ev if r['run'] == 'first_pass_nvidia']; sm = [r for r in ev if r['run'] == 'llm_sample_mistral']
cat = lambda r: (r.get('constraints') or {}).get('category') or 'not stated'
viol = [r for r in ev if r['final'].startswith('Returned product')]
vf = Counter()
for r in viol:
    for f in {i.split('.')[1].split(':')[0] for i in r.get('issues', [])}: vf[f] += 1
det = sorted(r['secs'] for r in ev if r.get('plan_source') == 'deterministic')
llm = sorted(r['secs'] for r in sm if r.get('llm_model'))
models = Counter(r.get('llm_model') for r in sm if r.get('llm_model'))
cov = Counter((r['language'], r['run']) for r in ALL)
shoppers = len({r['shopper'] for r in ALL})
md = f"""# SmartShirts × MiroFish v3 — shirt and T-shirt shopper test

## Scope
- **Shoppers:** {shoppers} synthetic shoppers produced through MiroFish (simulation `sim_e8825b642449`, 43 shopper agents, NVIDIA Nemotron 3.5 Lightning). 41 agents spoke for themselves; the other 983 were seeded profiles voiced by those agents.
- **Queries generated:** {len(ALL)} (3 per shopper: ordinary, hard, unsupported or ambiguous).
- **Queries not evaluated:**
  - Non-English (Chinese) queries: {cov[('zh','not_run')]+cov[('zh','first_pass_nvidia')]}, excluded from the main results. MiroFish's interview wrapper is in Chinese, so some agents answered in Chinese.
  - LLM-route English queries not tested: {cov[('en','not_run')]}, because of provider quota.
- **Evaluated (English, valid HTTP 200 answer): {len(ev)} queries.**
  - First pass: {len(fp)}. This is mostly rule-based answers; the LLM fallback (NVIDIA) ran until the quota hit HTTP 429.
  - LLM-route sample: {len(sm)}. These were drawn at random (seed 20261112) from the 1,332 queries that had failed with HTTP 429, and re-run with xKiro Mistral Large 2512 ({dict(models)}).
- **Checks:** an independent annotator (`annotate.py`, not the app's parser) derived the constraints from each query text. Every returned product was checked against the recorded fields. Each empty answer was re-checked against the raw Parquet catalog (`audit_empties.py`).

## Result groups (all {len(ev)} evaluated)
| Group | Queries | Share |
|---|---|---|
{gtab(ev)}

## Detailed outcomes (all evaluated)
| Outcome | Queries | Share |
|---|---|---|
{tab(ev)}

## Rule-based / first pass ({len(fp)})
| Outcome | Queries | Share |
|---|---|---|
{tab(fp)}

## LLM-route random sample ({len(sm)})
| Outcome | Queries | Share |
|---|---|---|
{tab(sm)}

## By garment named in the query
""" + '\n'.join(f"- **{k}** ({len(v)}): " + ', '.join(f'{a} {b}' for a, b in Counter(r['group'] for r in v).most_common()) for k, v in sorted(defaultdict(list, {c: [r for r in ev if cat(r) == c] for c in {cat(r) for r in ev}}).items())) + f"""

## By query type
""" + '\n'.join(f"- **{k}** ({len(v)}): " + ', '.join(f'{a} {b}' for a, b in Counter(r['group'] for r in v).most_common()) for k, v in {s: [r for r in ev if r.get('slot') == s] for s in ('ordinary', 'hard', 'unsupported_or_ambiguous')}.items()) + f"""

## Requirement violations by field
""" + ('\n'.join(f'- {k}: {v} queries' for k, v in vf.most_common()) or '- none') + f"""

## Latency (laptop, 2–4 concurrent test requests)
- Rule-based answers: median {st.median(det):.1f} s, 90th percentile {det[int(.9*len(det))]:.1f} s.
""" + (f"- LLM-route answers: median {st.median(llm):.1f} s, 90th percentile {llm[int(.9*len(llm))]:.1f} s.\n" if llm else '') + """
## Main defects found
1. **"Button shirt" refused as "button colour".** The rule that detects button-colour requests also matches ordinary "button shirt" or "button-down shirt" searches that mention a colour.
2. **The LLM fallback treats occasion and context words as unsupported requirements.** Examples: "beach holiday", "work from home", a city name, "fashion jargon". It refuses instead of ignoring them.
3. **Design labels for ringer and raglan.** Some T-shirts returned for "ringer" or "raglan" carry the design label "plain".
4. **Hybrid jacket listings.** A few "shirt" results are jacket hybrids (a "shirt jacket" or "padded coat").
5. **Empty answers although catalog candidates exist** (see the table): these need checking case by case.

## Limitations
- MiroFish shoppers are synthetic. Opinions and expectations are not ground truth, and image labels are model estimates.
- The LLM-route results come from a random sample under a free-tier quota, on Mistral Large 2512 (not Nemotron), and are reported separately.
- The Chinese queries and the remaining LLM-route queries were not evaluated.
"""
(D/'REPORT.md').write_text(md, encoding='utf-8')
bad = [r for r in ev if r['group'] in ('defect', 'possible defect', 'review')]
with open(D/'not_answered.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['id', 'run', 'llm_model', 'group', 'outcome', 'query', 'shopper_expectation', 'checked_constraints', 'app_mode', 'app_unsupported', 'total_matches', 'issues', 'sql'])
    for r in bad: w.writerow([r['id'], r['run'], r.get('llm_model'), r['group'], r['final'], r['query'], r.get('expectation'), json.dumps(r.get('constraints'), ensure_ascii=False), r.get('mode'), '|'.join(r.get('unsupported') or []), r.get('total'), ' ; '.join((r.get('issues') or [])[:4]), r.get('sql')])
summary = {'shoppers': shoppers, 'queries_generated': len(ALL), 'coverage': {f'{a}/{b}': v for (a, b), v in cov.items()}, 'evaluated': len(ev),
           'groups': Counter(r['group'] for r in ev), 'outcomes': Counter(r['final'] for r in ev),
           'first_pass': Counter(r['final'] for r in fp), 'llm_sample': Counter(r['final'] for r in sm), 'llm_models': models,
           'violations_by_field': vf, 'latency_det_median': st.median(det) if det else None, 'latency_llm_median': st.median(llm) if llm else None}
(D/'summary.json').write_text(json.dumps(summary, indent=1, default=dict), encoding='utf-8')
print(json.dumps({'evaluated': len(ev), 'groups': summary['groups'], 'not_answered_rows': len(bad)}, indent=1, default=dict))
