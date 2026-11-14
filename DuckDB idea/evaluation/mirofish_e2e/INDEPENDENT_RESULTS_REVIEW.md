# Independent review of saved SmartShirts and MiroFish results

Reviewed 2026-10-31. Read-only analysis of the supplied handoff, canonical result records, SQL audit, simulation state, SQLite trace and logs. No searches were rerun and no baseline artifacts or application code were changed.

## Verified application results

The final JSONL contains 255 records: 178 answered_ok (69.8%), 7 refused_correctly (2.7%), 38 no_results (14.9%) and 32 failed (12.5%). Answered plus expected refusals is 185/255 (72.5%). These are corpus-specific, recorded-field outcomes, not real-customer satisfaction or independently established recommendation accuracy. HTTP status was 200 for 247 cases and 422 for eight.

The 47 MiroFish-derived cases have 20 answered, 22 empty and five failed. The other 208 cases are systematic coverage cases. MiroFish generated queries; an external evaluator executed them against SmartShirts. Browser navigation, purchases and thousands of concurrent customers were not tested.

The saved SQL/explanation audit reports 45 flagged cases, including 20 labeled answered_ok. A nonempty subset satisfying requested attributes can still contain an unjustified restriction and omit other suitable products. Therefore 178 is the recorded-field checker pass count, not a fully verified semantic retrieval pass count. Flags are review candidates, not automatically proven bugs. The JSON audit retains only 40 example records despite reporting 45 flagged cases; the full flagged set should be exported before publishing a per-case audit.

The empty audit distinguishes nine over-constrained SQL cases, 16 shade-policy empties, two strict-plain empties and 11 genuinely empty catalog intersections. Empty does not necessarily mean application error; count service coverage and correctness separately.

The canonical summary's failure_reasons.no_results is 45 while outcome.no_results is 38. These fields have different or stale accounting and should be reconciled before use in a paper. Outcome counts were independently recounted from final/results.jsonl and match the stated totals.

## Verified MiroFish errors and warnings

- backend/logs/2026-10-31.log:211: configured maximum active agents 30 exceeded 14 total agents and was automatically corrected.
- Same log:247 and :249: no agent matched the official role; a high-influence agent was substituted. Initial official messaging was therefore not authored by a separately matched official persona.
- Same log:316–319: a stop was requested, the process failed to terminate normally and was forcibly terminated; monitoring logged simulation failure with error=None. This proves a shutdown/runtime incident, not its root cause or that the dependency installation failed.
- Same log:335: interview IPC request timed out after approximately 60 seconds. A completed response file for the same command ID exists later, consistent with a response arriving after the caller deadline.
- simulation log/social.twitter.log:2: recommendation-cache refresh logged list index out of range. Later refresh entries exist, but the log alone does not establish the error's root cause or full effect on social recommendations.
- simulation.log: newly initialized BERT pooler weights and fallback from SDPA to manual attention are warnings. They do not by themselves establish a failed installation or invalid shopper queries.

## Simulation-completion caveat

Saved run_state.json says runner_status=running, current_round=0, total_rounds=1, completed_at=null. state.json also says running; env_status.json says alive. These persisted files do not prove a process is currently alive, and they do not prove successful completion of a full round.

Read-only SQLite inspection found 14 users, 11 posts and 54 trace entries: 14 sign_up, 11 create_post and 29 interview actions. There are zero likes, follows and comments. These files establish profile creation, posting and interviews; they do not establish broad autonomous social evolution or a completed one-round shopping simulation.

The supplied narrative's 13 initial posts are configured inputs, whereas 11 posts exist in the inspected SQLite database. Distinguish configured posts, seeded shopper cases and executed post actions in the manuscript.

## Interpretation and priorities

Useful evidence exists for API behavior and failure discovery. Strongest observed weaknesses are unstated SQL restrictions, fabric/pattern routing, inconsistent shade handling, unsupported-request handling and nondeterministic query plans. The stability sample records 36 requests and the prior report identifies two of 12 repeated-query groups with changed outcomes; stability rates should use final checker corrections consistently.

Before publication: reconcile counters and flagged-case exports; label this a MiroFish-assisted synthetic-query API evaluation; correct the simulation-completion claim; keep valid empties separate from defects; independently annotate query requirements and relevance; enlarge the visual audit beyond its small sample. Do not describe classifier-based clearing of shirt-jacket flags as human validation of garment identity. Preserve the current baseline for subsequent fixes and comparisons.
