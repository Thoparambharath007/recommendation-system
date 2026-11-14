# SmartShirts × MiroFish v3 — full run, all generated queries (shirts + T-shirts)

## Scope
- **Shoppers:** 1024 synthetic shoppers from MiroFish (simulation `sim_e8825b642449`, 43 shopper agents; 41 own personas plus 983 seeded profiles voiced by the agents).
- **Queries:** 3072 generated (3 per shopper: ordinary, hard, unsupported or ambiguous). **All were sent to SmartShirts.**
- **HTTP 200 answers:** 3052. HTTP errors: 20.
- **Run:** Kaggle (T4 ×2). The SmartShirts code and catalog are identical to the laptop version. The LLM fallback was the local open model Qwen2.5-14B-Instruct-AWQ served with vLLM; it was used for 769 queries.
- **Languages:** 2240 English and 812 Chinese answers. Some agents answered in Chinese because MiroFish's interview wrapper is Chinese; those queries are reported separately.
- **Checks:** an independent annotator (`annotate.py`) derived the constraints from each query. Every returned product was checked against the recorded fields. Every empty answer was re-checked against the raw Parquet catalog.

## Result groups (all 3052 evaluated)
| Group | Queries | Share |
|---|---|---|
| correct | 1156 | 37.9% |
| possible defect | 866 | 28.4% |
| acceptable | 622 | 20.4% |
| defect | 260 | 8.5% |
| review | 82 | 2.7% |
| by design | 66 | 2.2% |

## Detailed outcomes (all evaluated)
| Outcome | Queries | Share |
|---|---|---|
| Clarification (vague/ambiguous request) | 622 | 20.4% |
| Empty: catalog truly has no match | 605 | 19.8% |
| Clarification for a searchable request | 601 | 19.7% |
| Correct refusal | 461 | 15.1% |
| Refusal without an unsupported attribute | 265 | 8.7% |
| Wrong refusal: "button shirt" read as button colour | 141 | 4.6% |
| All returned products satisfy the request | 90 | 2.9% |
| Empty although catalog has candidates | 82 | 2.7% |
| Empty: needs manual review | 82 | 2.7% |
| Empty: single-colour rule (colour not dominant) | 66 | 2.2% |
| Returned product breaks a requirement | 35 | 1.1% |
| Unsupported requirement ignored, products returned | 2 | 0.1% |

## English queries (2240)
| Outcome | Queries | Share |
|---|---|---|
| Empty: catalog truly has no match | 600 | 26.8% |
| Correct refusal | 442 | 19.7% |
| Clarification (vague/ambiguous request) | 278 | 12.4% |
| Clarification for a searchable request | 223 | 10.0% |
| Refusal without an unsupported attribute | 206 | 9.2% |
| Wrong refusal: "button shirt" read as button colour | 138 | 6.2% |
| All returned products satisfy the request | 90 | 4.0% |
| Empty: needs manual review | 82 | 3.7% |
| Empty although catalog has candidates | 80 | 3.6% |
| Empty: single-colour rule (colour not dominant) | 66 | 2.9% |
| Returned product breaks a requirement | 33 | 1.5% |
| Unsupported requirement ignored, products returned | 2 | 0.1% |

## Chinese queries (812)
| Outcome | Queries | Share |
|---|---|---|
| Clarification for a searchable request | 378 | 46.6% |
| Clarification (vague/ambiguous request) | 344 | 42.4% |
| Refusal without an unsupported attribute | 59 | 7.3% |
| Correct refusal | 19 | 2.3% |
| Empty: catalog truly has no match | 5 | 0.6% |
| Wrong refusal: "button shirt" read as button colour | 3 | 0.4% |
| Empty although catalog has candidates | 2 | 0.2% |
| Returned product breaks a requirement | 2 | 0.2% |

## By garment named in the query
- **not stated** (1006): possible defect 441, acceptable 402, correct 99, review 51, defect 12, by design 1
- **shirt** (1158): correct 528, possible defect 254, defect 195, acceptable 122, by design 40, review 19
- **tshirt** (888): correct 529, possible defect 171, acceptable 98, defect 53, by design 25, review 12

## By query type
- **ordinary** (1016): correct 419, possible defect 380, defect 95, acceptable 63, review 31, by design 28
- **hard** (1013): correct 287, acceptable 283, possible defect 272, defect 111, review 39, by design 21
- **unsupported_or_ambiguous** (1023): correct 450, acceptable 276, possible defect 214, defect 54, by design 17, review 12

## Requirement violations by field
- pattern: 20 queries
- non_garment_title: 12 queries
- color: 2 queries
- sleeve: 1 queries
- pocket: 1 queries
- dominant_color: 1 queries

## Latency (Kaggle CPU, 6 concurrent requests; not a production benchmark)
- Rule-based answers: median 13.9 s, 90th percentile 23.3 s.
- LLM-route answers: median 37.5 s, 90th percentile 49.8 s.

## Main defects found
1. **"Button shirt" refused as "button colour".** The rule that detects button-colour requests also matches ordinary "button shirt" or "button-down shirt" searches that mention a colour.
2. **The LLM fallback treats occasion and context words as unsupported requirements.** Examples: "beach holiday", "work from home", a city name, "fashion jargon". It refuses instead of ignoring them.
3. **Design labels for ringer and raglan.** Some T-shirts returned for "ringer" or "raglan" carry the design label "plain".
4. **Hybrid jacket listings.** A few "shirt" results are jacket hybrids (a "shirt jacket" or "padded coat").
5. **Empty answers although catalog candidates exist** (see the table): these need checking case by case.

## Limitations
- MiroFish shoppers are synthetic. Opinions and expectations are not ground truth, and image labels are model estimates.
- The LLM fallback here is Qwen2.5-14B-Instruct, not the Nemotron model used on the laptop. LLM-route behaviour can differ by model.
- The independent annotator is English-only, so Chinese queries are judged only by mode (refusal, clarification, empty or products).
