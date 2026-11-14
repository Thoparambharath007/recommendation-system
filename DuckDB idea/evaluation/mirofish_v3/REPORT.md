# SmartShirts × MiroFish v3 — shirt and T-shirt shopper test

## Scope
- **Shoppers:** 1024 synthetic shoppers produced through MiroFish (simulation `sim_e8825b642449`, 43 shopper agents, NVIDIA Nemotron 3.5 Lightning). 41 agents spoke for themselves; the other 983 were seeded profiles voiced by those agents.
- **Queries generated:** 3072 (3 per shopper: ordinary, hard, unsupported or ambiguous).
- **Queries not evaluated:**
  - Non-English (Chinese) queries: 821, excluded from the main results. MiroFish's interview wrapper is in Chinese, so some agents answered in Chinese.
  - LLM-route English queries not tested: 1082, because of provider quota.
- **Evaluated (English, valid HTTP 200 answer): 1166 queries.**
  - First pass: 917. This is mostly rule-based answers; the LLM fallback (NVIDIA) ran until the quota hit HTTP 429.
  - LLM-route sample: 249. These were drawn at random (seed 20261112) from the 1,332 queries that had failed with HTTP 429, and re-run with xKiro Mistral Large 2512 ({'mistralai/mistral-large-2512': 83}).
- **Checks:** an independent annotator (`annotate.py`, not the app's parser) derived the constraints from each query text. Every returned product was checked against the recorded fields. Each empty answer was re-checked against the raw Parquet catalog (`audit_empties.py`).

## Result groups (all 1166 evaluated)
| Group | Queries | Share |
|---|---|---|
| correct | 697 | 59.8% |
| defect | 222 | 19.0% |
| possible defect | 128 | 11.0% |
| acceptable | 62 | 5.3% |
| review | 30 | 2.6% |
| by design | 27 | 2.3% |

## Detailed outcomes (all evaluated)
| Outcome | Queries | Share |
|---|---|---|
| Correct refusal | 432 | 37.0% |
| Empty: catalog truly has no match | 219 | 18.8% |
| Wrong refusal: "button shirt" read as button colour | 180 | 15.4% |
| Refusal without an unsupported attribute | 93 | 8.0% |
| Clarification (vague/ambiguous request) | 62 | 5.3% |
| All returned products satisfy the request | 46 | 3.9% |
| Clarification for a searchable request | 35 | 3.0% |
| Empty although catalog has candidates | 30 | 2.6% |
| Empty: needs manual review | 30 | 2.6% |
| Empty: single-colour rule (colour not dominant) | 27 | 2.3% |
| Returned product breaks a requirement | 12 | 1.0% |

## Rule-based / first pass (917)
| Outcome | Queries | Share |
|---|---|---|
| Correct refusal | 427 | 46.6% |
| Empty: catalog truly has no match | 174 | 19.0% |
| Wrong refusal: "button shirt" read as button colour | 132 | 14.4% |
| All returned products satisfy the request | 37 | 4.0% |
| Refusal without an unsupported attribute | 36 | 3.9% |
| Clarification (vague/ambiguous request) | 33 | 3.6% |
| Empty although catalog has candidates | 23 | 2.5% |
| Empty: needs manual review | 20 | 2.2% |
| Empty: single-colour rule (colour not dominant) | 18 | 2.0% |
| Returned product breaks a requirement | 9 | 1.0% |
| Clarification for a searchable request | 8 | 0.9% |

## LLM-route random sample (249)
| Outcome | Queries | Share |
|---|---|---|
| Refusal without an unsupported attribute | 57 | 22.9% |
| Wrong refusal: "button shirt" read as button colour | 48 | 19.3% |
| Empty: catalog truly has no match | 45 | 18.1% |
| Clarification (vague/ambiguous request) | 29 | 11.6% |
| Clarification for a searchable request | 27 | 10.8% |
| Empty: needs manual review | 10 | 4.0% |
| Empty: single-colour rule (colour not dominant) | 9 | 3.6% |
| All returned products satisfy the request | 9 | 3.6% |
| Empty although catalog has candidates | 7 | 2.8% |
| Correct refusal | 5 | 2.0% |
| Returned product breaks a requirement | 3 | 1.2% |

## By garment named in the query
- **not stated** (133): correct 75, acceptable 27, review 16, possible defect 13, defect 2
- **shirt** (598): correct 297, defect 201, possible defect 62, by design 17, acceptable 15, review 6
- **tshirt** (435): correct 325, possible defect 53, acceptable 20, defect 19, by design 10, review 8

## By query type
- **ordinary** (327): correct 177, defect 95, possible defect 34, by design 11, review 8, acceptable 2
- **hard** (325): correct 132, defect 94, possible defect 45, acceptable 25, review 19, by design 10
- **unsupported_or_ambiguous** (514): correct 388, possible defect 49, acceptable 35, defect 33, by design 6, review 3

## Requirement violations by field
- pattern: 7 queries
- non_garment_title: 5 queries

## Latency (laptop, 2–4 concurrent test requests)
- Rule-based answers: median 10.2 s, 90th percentile 14.5 s.
- LLM-route answers: median 10.0 s, 90th percentile 11.8 s.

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
