# SmartShirts × MiroFish — end-to-end evaluation report

Date: 2026-10-31 · Application: `C:\Users\thopa\OneDrive\Desktop\project\REAL SYSTEM\DuckDB idea`
API: `http://127.0.0.1:8010` · Catalog: 32,987 listing options / 19,834 image groups

## 0. Verdict

The app answers many well-formed requests correctly, but it is not yet a system where "all possible
queries are searchable", and it does not consistently enforce the constraints a shopper states.

Of **255** evaluated queries: **178** returned only constraint-satisfying products, **7** were correct
refusals, **38** returned a valid empty result (recorded, not a recommendation), and **32** were hard
failures (HTTP 422, wrong product attributes, a missed refusal, or a wrong clarification). The full
list of **70** unanswered/incorrect queries is in [`not answered.md`](../../not%20answered.md) and
[`not answered.csv`](../../not%20answered.csv).

The most serious problems are (1) LLM-generated SQL that adds filters nobody asked for, (2) an
inconsistent dominant-shade rule that both empties good results and lets off-shade products through,
and (3) pattern/fabric handling that silently substitutes a different attribute.

## 1. Scenario, fields and query instructions (asks 1–4)

The simulation seed is [`smartshirts-scenario.md`](../../../MiroFish-evaluation-upstream/smartshirts-scenario.md).
It defines:

- **Scenario** — customers choose shirts online with different budgets, sizes, colours, fabrics,
  sleeves and styles; they expect every explicit requirement to be honoured.
- **Fields and return types** — `parent_asin`, `title`, `store`, `brand`, `sizes`, `color`,
  `dominant_color`, `dominant_color_share`, `pattern`, `sleeve`, `fabric`, `fit_type`, `pocket`,
  `average_rating`, `rating_number`, `review_count`, `price_inr_est`, `price_usd`, `price_source`,
  `vision_status`, `color_status`, `image_url`; response fields `products`, `total_matches`, `sql`,
  `explanation`, `mode`, `unsupported`, `selected_filters`, `preferences`, `sort`, `elapsed_seconds`.
- **How to query** — `POST /api/search` with `{"query": ..., "limit": 50, "include_uncertain": true}`;
  optional structured filters; INR budgets; one natural-language request per query; no invented
  fields/brands/product IDs; no live stock, delivery, button colour, sizing advice or certification.
- **Examples** — plain category queries, colour + budget, colour + fabric + size, office/comfort
  wording, patterns, rating, sort, two pockets, typos, and explicitly unsupported requests.
- **Personas** — 12 fictional shoppers with fixed budgets and preferences.
- **Protocol** — record every empty, unsupported, HTTP-error or constraint-violating query; synthetic
  opinions are not ground truth; image-level colour/pattern needs a human audit.

The document's claim that the app "never relaxes a required constraint silently" is design intent.
The evaluation found counter-examples (Sections 5.4–5.7), so the claim should not be treated as a
verified guarantee.

## 2. Provenance

| Item | Value |
|---|---|
| MiroFish repository | `C:\Users\thopa\OneDrive\Desktop\project\MiroFish-evaluation-upstream` |
| MiroFish revision | `7657031` |
| MiroFish project | `proj_6511201194a5` — "SmartShirts Shopper Evaluation" |
| Zep graph | `mirofish_d01af1758e2a403d` — "SmartShirts Shoppers" |
| Simulation | `sim_6a77a8cf8e56` (Twitter, 1 round) |
| Agents / initial posts | 14 profiles; 13 posts (11 shoppers, 2 official) |
| LLM | NVIDIA Nemotron 3.5 Lightning (`nvidia/nemotron-3.5-lightning-30b-a3b`) |
| Interview output | 36 usable queries from 12 named shoppers |
| MiroFish source revision patches | thinking disabled + `max_tokens` set for profile generation and interviews |

Raw MiroFish files on this PC:

| Item | Path |
|---|---|
| Seed uploaded to MiroFish | `MiroFish-evaluation-upstream\smartshirts-scenario.md`; stored copy `backend\uploads\projects\proj_6511201194a5\files\16e8482b.md` |
| Project record / ontology / requirement | `MiroFish-evaluation-upstream\backend\uploads\projects\proj_6511201194a5\project.json` |
| Extracted seed text | `...\projects\proj_6511201194a5\extracted_text.txt` |
| Generated profiles | `...\simulations\sim_6a77a8cf8e56\twitter_profiles.csv` |
| Simulation inputs (14 agents, 13 initial posts, model) | `...\sim_6a77a8cf8e56\simulation_config.json` |
| Raw interview results | `...\sim_6a77a8cf8e56\ipc_responses\*.json` (9 files) |
| Simulated posts / actions | `...\sim_6a77a8cf8e56\twitter_simulation.db` |
| Run state and logs | `...\sim_6a77a8cf8e56\run_state.json`, `state.json`, `simulation.log`, `log\*.log`; `backend\logs\2026-10-31.log` |
| Collected interviews | `DuckDB idea\evaluation\mirofish_e2e\mirofish_interviews.json` |
| Parsed queries and cases | `...\mirofish_queries.json` (36), `DuckDB idea\evaluation\mirofish_cases.json` (47) |
| Canonical evaluation corpus | `...\full_cases.json` (255) |

MiroFish configured 14 agents and 13 initial posts; only **12 named shoppers** were interviewed (36 queries) and **11 shopper posts** were used (2 official posts excluded).

The simulation produced 36 agent-authored interview queries and 11 Chinese initial posts. The
initial posts were translated to English and normalised from 元 to INR by the collector; original
text is retained in the case metadata.

## 3. Method

### 3.1 Corpus

`evaluation/mirofish_e2e/full_cases.json` — **255** cases:

| Source | Cases | What it covers |
|---|---:|---|
| MiroFish interviews | 36 | 12 shoppers × 3 queries, natural language |
| MiroFish initial posts | 11 | concrete constraints, translated |
| Systematic coverage | 208 | every filter value from `/api/filters`, combinations, negation, alternatives, typos, boundaries, sort, unsupported |

One duplicate ("Show me denim shirts") was removed by the merge step.

### 3.2 Independent constraint derivation

Constraints were re-derived from the **query text only**, not from the MiroFish agent's self-reported
`CHECK:` line (agents frequently added unstated requirements). Colour aliases were normalised
(`dark blue` → navy, `gray` → grey); "striped" without a direction allows the three stripe patterns,
but "horizontal"/"diagonal"/"vertical" require that direction; "solid fabric" → plain; numeric sizes
such as `size 15` are recorded as unsupported numeric sizes.

### 3.3 Checking

`shopper_checks.py` verifies every returned product against recorded fields:

- exact token match for `color`, `fabric`, `sizes` (`|` / `;` token lists; exact shades are never merged);
- `pattern` and `sleeve`/`pocket` equality; `brand` equality;
- `price_inr_est <= max_price`; `average_rating >= min_rating`;
- for single-colour requests, `dominant_color == requested` **and** `dominant_color_share >= 0.5`;
- sort monotonicity for `lowest_price`, `highest_rating`, `most_reviewed`;
- non-shirt titles (shirt-jackets were later cleared with catalog `garment_type` evidence).

`evaluate_api.py` posts each query with `limit=50`, `include_uncertain=true`, retries 502/503/504 and
timeouts, and records the response, SQL, explanation, issues, product snapshot and timing. HTTP 422,
a clarification/unsupported response to a search request, an empty result, or any field violation is
retained.

### 3.4 Post-run audits

- **SQL/explanation audit** (`analyze_results.py`) — parses the executed SQL to detect unstated
  colour/fabric/pattern/price/rating/size/style/title filters, value substitutions and wrong columns.
- **Empty replay** (`check_empties.py`, `classify_empties.py`) — recounts each zero-result query
  independently in DuckDB and replays the app's own SQL, separating (a) SQL that added unstated
  filters, (b) the 50% shade rule removing all rows, (c) no recorded listing, (d) valid `plain`
  strictness.
- **Finalisation** (`finalize_results.py`) — clears two checker false-positive classes with catalog
  evidence: brand-line variants (`Haggar Dress Shirts` for `Haggar`) and shirt-jacket titles whose
  recorded `garment_type` is `Shirt`; corrects stripe-direction constraints and rechecks.
- **Stability sample** — 12 representative queries × 3 identical repetitions, 36 requests.
- **Visual audit** — 12 top-result images for 8 queries, checked by eye.

## 4. Outcomes

`evaluation/mirofish_e2e/full_20261031/final/summary.json`:

| Outcome | Count |
|---|---:|
| Answered, all stated constraints satisfied | **178** |
| Correct refusal (unsupported/irrelevant) | **7** |
| Valid empty result (not a recommendation) | **38** |
| Hard failure | **32** |
| **Not answered** (empty + hard failure) | **70** |

### 4.1 Hard-failure reasons

| Reason | Cases |
|---|---:|
| Constraint violation (wrong product attributes) | 14 |
| HTTP error (422) | 8 |
| Search request answered with `unsupported` | 6 |
| Wrong refusal mode (`expected_unsupported` mismatch) | 3 |
| Search request answered with `clarification` | 1 |

### 4.2 Empty results

| Cause | Count |
|---|---:|
| App SQL added unstated filters / wrong values | **9** |
| 50% shade rule removed all matching rows | **16** |
| Valid `plain` strictness (mixed-colour tags excluded) | 2 |
| No recorded listing satisfies the stated constraints | 11 |

### 4.3 By category (answered / refused / empty / failed)

| Category | Total | Answered | Refused | Empty | Failed |
|---|---:|---:|---:|---:|---:|
| alternative | 3 | 3 | 0 | 0 | 0 |
| boundary | 3 | 2 | 0 | 1 | 0 |
| brand | 20 | 19 | 0 | 0 | 1 |
| color | 38 | 37 | 0 | 1 | 0 |
| combined | 22 | 7 | 0 | 13 | 2 |
| fabric | 28 | 18 | 0 | 1 | 9 |
| fit | 18 | 15 | 0 | 0 | 3 |
| general | 5 | 4 | 0 | 0 | 1 |
| irrelevant | 4 | 0 | 4 | 0 | 0 |
| mirofish_initial_post | 11 | 5 | 0 | 5 | 1 |
| mirofish_interview | 36 | 15 | 0 | 17 | 4 |
| negation | 3 | 3 | 0 | 0 | 0 |
| pattern | 11 | 8 | 0 | 0 | 3 |
| pocket | 3 | 3 | 0 | 0 | 0 |
| price | 8 | 8 | 0 | 0 | 0 |
| rating | 2 | 2 | 0 | 0 | 0 |
| size | 21 | 21 | 0 | 0 | 0 |
| sleeve | 4 | 4 | 0 | 0 | 0 |
| sort | 3 | 0 | 0 | 0 | 3 |
| typo | 6 | 4 | 0 | 0 | 2 |
| unsupported | 6 | 0 | 3 | 0 | 3 |

The starkest gaps: **combined** (13 empty), **MiroFish interviews** (17 empty, 4 failed), **fabric**
(9 failed), and **sort** (3/3 failed).

## 5. Findings

### 5.1 The model's SQL adds constraints the shopper never stated — critical

`analyze_results.py` flags 45 cases, 20 of which were otherwise "answered correctly". Examples:

| Query | Unstated filter added | Effect |
|---|---|---|
| `floral half-sleeve shirt size M under 2200 rupees` | `fabric = cotton AND color = blue` | 45 catalog matches → 0 |
| `checked cotton shirt size M under 2200 rupees` | `color = black` | 23 matches → 0 |
| `striped half-sleeve shirt size M under 2200 rupees` | `color = blue` | 6 matches → 0 |
| `formal white shirt size M under 1500 rupees` | `fabric = cotton AND style ILIKE '%formal%'` | 37 loose matches → 2 rows, shade rule → 0 |
| `I need a pure white formal shirt, size L, for the office…` | `store ILIKE '%formal%'` | 153 matches → 0 |
| `Show me denim shirts` | `store ILIKE '%denim%'` | 3,881 loose matches → 0 |
| `Show me oxford shirts` | `style ILIKE '%oxford%'` (instead of fabric) | 1,073 matches → 0 |
| `formal business shirt dark blue solid fabric under 1000 rupees` | `fabric CONTAINS 'fabric'` (literal token) | 4 matches → 0 |
| `checked plaid shirt size S under 1600 rupees` | `fabric CONTAINS 'checked_plaid'` | 17 matches → 0 |
| `simple formal navy shirt size L within budget` | `sleeve = full AND price < 1500` | 278 loose matches → 3 rows, shade rule → 0 |

This is the single largest source of empty answers. The pattern is consistent: a language model writes
SQL, and the independent guard does not reject values that are absent from the query. The user-visible
result is "no results" for requests the catalog can satisfy.

### 5.2 The dominant-shade rule is applied inconsistently — critical

The app has a 50% dominant-shade rule, but it is not enforced consistently. Several solid-colour
queries returned products whose requested shade was below 50% — and sometimes a different shade was
dominant — with no warning:

| Query | Returned shade and share |
|---|---|
| `navy blue cotton shirt with spread collar` | navy 0.311, navy 0.261, denim 0.214 |
| `navy blue full sleeve office shirt under 1300 rupees` | denim 0.662, navy 0.367 |
| `professional navy blue long sleeve shirt size L good quality` | denim 0.390, navy 0.266, navy 0.432 |
| `blak shirt under 1200` | black 0.393, black 0.222, charcoal 0.796 |
| `navy blue shrit full sleve` | blue 0.243, blue 0.600, blue 0.869 |

The policy in `query_engine.py` keys off `selected_filters`; when the model puts the colour only in
SQL and leaves `selected_filters` empty, `requested_dominant_color` is `None` and no dominance filter
runs. Conversely, when it does run, it can empty an otherwise serviceable query (16 empty results,
Section 5.9). For patterned shirts (stripes/checks), a 50% single-shade threshold is often
unreachable; the same rule that is too weak for solid colours is too strong for patterns.

The practical consequence is that `minimum_color_share` in a response is not a guarantee that the
returned cards meet it. The filter is best treated as query-dependent, not catalog-wide.

### 5.3 Pattern handling has several concrete bugs — high

- **`Show me other pattern shirts`** returned **11,030** products: `pattern = 'other'` is apparently
  treated as "anything not unknown", and the top results are `unknown`, `checked_plaid`, etc.
- **Stripe direction is erased**: `horizontal striped`, `diagonal striped` and `vertical striped` all
  execute `pattern IN ('horizontal_stripes','vertical_stripes','diagonal_stripes')` and return the
  same 637 products. The first two are wrong for the stated direction.
- **Camouflage labels are visually wrong**: the top `camouflage` results are a pink/gold feather
  print and a green tropical leaf print; a third is a black/gold abstract animal print (borderline).
  The first two are not camouflage in the ordinary sense (Section 5.11).
- **Pattern written into the fabric column** (`fabric CONTAINS 'checked_plaid'`) turns a 17-match
  query into zero.

### 5.4 Fabric handling is unreliable — high

| Query | Behaviour |
|---|---|
| `Show me jersey shirts` | returns **19,834** (the entire catalog); fabric filter effectively dropped |
| `Show me canvas shirts` | 26 results; some are flannel, denim, linen, chambray |
| `Show me chambray shirts` | **HTTP 422** — "Use a supported pattern name" (fabric routed to pattern) |
| `Show me twill shirts` | **HTTP 422** — same wrong route |
| `Show me fleece / lace / lyocell / velvet / wool shirts` | `mode=unsupported` with zero results |

The unsupported responses are honest about a vocabulary limit, but they are still unanswered shopper
requests. Jersey and canvas are worse: the user is given products that do not satisfy the fabric.

### 5.5 Fit is silently relaxed — medium

`Show me extra slim fit shirts` and `Show me super slim fit shirts` both return **4,783** products with
`fit_type = 'slim fit'`. "Extra/super slim" is not preserved and no warning is shown. This directly
contradicts the "never relaxes a required constraint silently" claim.

### 5.6 Brand fallback can return a different brand — medium

`Show me Aiyino shirts` returned 23 products whose recorded brands include `DELCARINO`,
`Marino Avenue` and others, not Aiyino. Other brand queries mostly passed; `Haggar Dress Shirts` and
`Dickies Occupational Workwear` were brand-line variants of the requested brand and were cleared as
checker false positives, not app failures.

### 5.7 The request guard rejects valid queries with HTTP 422 — high

Eight queries failed at the guard, including three of the most ordinary shopping intents:

| Query | 422 detail |
|---|---|
| `pure white formal shirt size L under 2000 rupees` | `Unknown or unavailable catalog column: size` |
| `White formal shirt size L under 2000` | `Unknown or unavailable catalog column: size` |
| `I like a versatile pure black formal shirt, cotton, size M, budget no more than 1200 rupees.` | `Rephrase the budget as under, up to, above, or at least an amount.` |
| `Show me chambray shirts` | `Use a supported pattern name` |
| `Show me twill shirts` | `Use a supported pattern name` |
| `Show me the cheapest cotton shirts` | `Only the shirts table is available` |
| `Show me the highest rated black shirts` | `Use a single catalog filter; the application handles ranking and limits` |
| `Show me the most reviewed white shirts` | `Use a single catalog filter; the application handles ranking and limits` |

The last three are especially damaging: cheapest / highest-rated / most-reviewed are core shopping
queries, and all three failed in the full run. `cheapest cotton` succeeded once in the stability
sample and failed twice (Section 5.10), so the guard is not reliably deterministic either. "size"
being treated as a catalog column instead of the `sizes` token list is a parser bug.

### 5.8 Unsupported requests are handled inconsistently — medium

The expected refusals did not hold. None of the three unsupported queries was refused:

| Query | Response |
|---|---|
| `Shirt delivered tomorrow` | `llm_sql`, 10,684 products |
| `Black shirt with red buttons` | `llm_sql`, 0 products (empty, not an explicit refusal) |
| `In-stock black shirts only` | `llm_sql`, 352 products (stock constraint ignored) |

Meanwhile six legitimate search requests were answered with `mode=unsupported` (fleece, lace,
lyocell, velvet, wool, tapered). The app's refusal boundary is therefore both too loose for
non-catalog concepts and too tight for real fabric/fit vocabulary.

### 5.9 Empty results hide two different problems

The 38 empty responses split as follows:

- **9 app-SQL over-constraining** — the executed SQL asked for values nobody stated. These are
  failures, not honest empties. Replaying the SQL returns 0 while the catalog has matches
  (e.g. `Show me denim shirts`: 3,881 loose matches; `Show me oxford shirts`: 1,073).
- **16 strict 50% shade rule** — SQL returned rows but every row's requested shade was below 50%.
  Some are defensible under the stated rule; for striped/checked queries the threshold is
  questionable. This includes the shopper's canonical example: `Blue cotton shirt size M under 1500
  INR` has **no exact-blue** match (the catalog has `light blue`, which the app correctly does not
  merge), so the empty is valid under exact-shade semantics — but a shopper saying "blue" will see
  nothing.
- **2 valid plain strictness** — `Plain black office shirt size M under 1200` and `Plain white cotton
  shirt size M under 1000`; "plain" excludes mixed-colour tags per the scenario rules, so the empty
  is correct.
- **11 catalog truly empty** — no recorded listing satisfies the exact constraints.

The important distinction is that an empty response is **not** evidence that the query was understood
or that the catalog lacks products; nine of the 38 were caused by SQL the app itself generated.

### 5.10 The same query can produce different outcomes — high

12 representative queries were sent three times each (36 requests). Ten groups were stable; two were
not:

| Query | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| `Show me bamboo shirts` | 422 / failed | 75 products | 0 / unsupported |
| `Show me the cheapest cotton shirts` | 422 (`single catalog filter`) | answered | 422 (`Only the shirts table`) |

Identical-input SQL also varied in the full run vs the 47-case pilot (`mf-int-meera-1` answered in
the pilot, 422 in the full run; `mf-int-aarav-2` failed in the pilot, empty in the full run). A live
spot-check of `navy blue cotton shirt with spread collar` after the run produced a new SQL variant that
put the colour `navy` into the **sizes** column and returned 0. This is LLM sampling nondeterminism,
not a load issue; the guard does not make the pipeline reproducible.

### 5.11 Visual audit (small sample, not an accuracy estimate)

12 images across 8 queries were inspected:

| Query | Product | Recorded | Seen | Verdict |
|---|---|---|---|---|
| black shirts | B0BYNL4MD7 | black/plain | black solid | pass |
| checked shirts | B07SCM35J8 | checked_plaid | brown plaid | pass |
| grey shirts | B079VVBLDL | grey/plain | grey guayabera | pass |
| olive shirts | B08Y5L9BJ7 | olive/plain | olive shirt | pass |
| maroon full sleeve | B013G3KY8K | maroon | maroon long-sleeve | pass |
| white shirts | B0775MHKN2 | white/plain | white shirt | pass |
| floral shirts | B07BLTHQMG | floral | tropical bird/leaf print | pass (botanical) |
| graphic print | B0921X7WV5 | graphic_print | Naruto chest print | pass |
| camouflage | B092VKJ435 | camouflage | pink/gold feather print | **fail** |
| camouflage | B0BS5L3MWB | camouflage | green tropical leaf print | **fail** |
| camouflage | B0BZ826MMX | camouflage | black/gold abstract animal print | borderline |
| navy full sleeve under 1300 | B07DFY24HJ | dominant denim 0.66 | light denim-blue | **fail (shade)** |

The pattern/colour labels are therefore not always visually correct. Image-level correctness needs a
larger human audit; this sample only shows that the recorded labels cannot be taken as visual truth.

### 5.12 What works

- **Size**: 21/21 pass; token matching against `sizes` works (including 3XL).
- **Pocket, sleeve, negation, alternatives, rating, price**: all pass in this corpus.
- **Brand/colour simple queries**: 19/20 and 37/38 pass (Aiyino is the exception).
- **Unsupported/irrelevant**: 4/4 irrelevant queries correctly refused; fleece/lace/lyocell/velvet/wool
  were refused as unsupported (recorded as unanswered, but the refusal is honest).
- **Shirt filtering**: no clearly non-shirt garment (pants, shoes, suits) was found in results;
  shirt-jacket hybrids are catalog-classified as shirts.
- **Grouping**: one card per image URL is working; no duplicate image cards were observed.

## 6. Deliverables

| File | Purpose |
|---|---|
| [`not answered.md`](../../not%20answered.md) | Human-readable list of all 70 unanswered/incorrect queries, grouped by failure and empty cause |
| [`not answered.csv`](../../not%20answered.csv) | One row per query for filtering/spreadsheet work |
| [`answered.md`](../../answered.md) | Human-readable list of the 178 correct answers and 7 correct refusals |
| [`answered.csv`](../../answered.csv) | One row per correctly answered query |
| `evaluation/mirofish_e2e/full_20261031/final/results.jsonl` | Every query, response, SQL, explanation, issues, outcome |
| `evaluation/mirofish_e2e/full_20261031/final/not_answered.json` | Machine-readable unanswered set |
| `evaluation/mirofish_e2e/full_20261031/rescored/` | Raw run after the title-check correction, before brand/shirt-jacket clearing |
| `evaluation/mirofish_e2e/full_20261031/final/corrections.json` | The 48 cleared checker false positives (41 shirt-jacket title hits, 7 brand-line variants) |
| `evaluation/mirofish_e2e/full_20261031/empty_audit/` | Independent catalog counts, app-SQL replay, dominance classification |
| `evaluation/mirofish_e2e/full_20261031/analysis.json/.md` | SQL/explanation drift audit |
| `evaluation/mirofish_e2e/stability_20261031/` | 12 queries × 3 repeats |
| `evaluation/image_audit/` | 12 downloaded images used in the visual audit |
| `evaluation/mirofish_e2e/pilot_mirofish/` | The earlier 47-case pilot (preserved, not overwritten) |
| [`CODEX_PROMPT.md`](../../CODEX_PROMPT.md) | Handoff prompt: full pipeline, file inventory, guardrails, regression probes |

## 7. Scope limits

- Checks use recorded catalog fields. They prove label-level constraint satisfaction, not that the
  photographed shirt physically matches the label. The visual audit is 12 images, not a sample rate.
- Prices are historical metadata or model estimates, not live retail prices.
- Sizes are recorded listing mentions, not live stock.
- Synthetic MiroFish shoppers are not human satisfaction evidence. Their opinions are not ground truth.
- "All possible queries" cannot be enumerated. Coverage is the field taxonomy plus mixed, typo,
  negation, boundary, refusal and MiroFish-authored cases; the exact 255 queries are in
  `full_cases.json`.
- Nondeterminism means a single run understates or overstates some outcomes; the stability sample
  quantifies direction, not a full confidence interval.
- Two checker corrections were applied with catalog evidence (shirt-jacket titles, brand-line
  variants). The raw issues remain in `rescored/results.jsonl` and the corrections are itemised.

## 8. Reproduce

```bash
cd "C:/Users/thopa/OneDrive/Desktop/project/REAL SYSTEM/DuckDB idea"
python launch.py                                   # API on 127.0.0.1:8010
python scripts/shopper_evaluation/evaluate_api.py \
  --cases evaluation/mirofish_e2e/full_cases.json \
  --api http://127.0.0.1:8010 --limit 50 --workers 3 --timeout 120 --attempts 4 \
  --out evaluation/mirofish_e2e/full_20261031
python scripts/shopper_evaluation/analyze_results.py --run evaluation/mirofish_e2e/full_20261031
python scripts/shopper_evaluation/rescore_titles.py  --run evaluation/mirofish_e2e/full_20261031
python scripts/shopper_evaluation/check_empties.py   --run evaluation/mirofish_e2e/full_20261031
python scripts/shopper_evaluation/classify_empties.py
python scripts/shopper_evaluation/finalize_results.py --run evaluation/mirofish_e2e/full_20261031
python scripts/shopper_evaluation/write_not_answered.py
python scripts/shopper_evaluation/write_answered.py
```

The MiroFish interview collection is reproducible with
`scripts/shopper_evaluation/mirofish_collect.py` while the MiroFish backend and the `sim_6a77a8cf8e56`
simulation environment are running.

## 9. Recommended fixes (priority order)

1. **Validate every SQL literal against the query text** before execution (colour/fabric/pattern/
   sleeve/style/store/title), and reject unstated values with a visible clarification instead of
   returning zero. This would remove most of the 9 over-constrained empties and the 20 flagged
   "answered" cases.
2. **Make the dominant-shade decision explicit and consistent**: set `requested_dominant_color` from
   the query, return it in the response, enforce it uniformly, and relax the 50% threshold for
   patterned shirts (e.g. require the requested shade to be the largest palette share, not ≥50%).
3. **Fix pattern routing**: single-value direction patterns must not expand; `other` must exclude all
   named patterns; pattern values must never enter the fabric column.
4. **Fix fabric handling**: map fabric vocab to the recorded `fabric` tokens, reject unknown fabrics
   explicitly, and never drop the filter (jersey) or route it to `style`/`pattern` (oxford, chambray,
   twill).
5. **Repair the request guard**: accept `size M`/`size L` as `sizes` tokens, accept natural budget
   phrasing, and allow ranking modifiers (`cheapest`, `highest rated`, `most reviewed`) instead of
   returning 422.
6. **Do not substitute fit or shade**: if `extra slim fit` is unavailable, say so; do not return
   `slim fit`. Same for navy → denim/blue.
7. **Make LLM SQL deterministic** (temperature 0, cached plan per normalised query) or add a
   post-generation repair loop with a deterministic fallback for common intents.
8. **Audit the pattern/colour vision labels** on a larger sample; camouflage clearly needs work.
