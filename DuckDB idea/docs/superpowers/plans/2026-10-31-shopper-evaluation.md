# Shopper evaluation implementation plan

Goal: document the current API for simulated shoppers, execute reproducible searches, and store unanswered queries and independently checked mismatches.

Architecture: external Python evaluator, isolated from the live ranking code. Export a MiroFish seed and schema, then execute a bounded API pilot. Full MiroFish orchestration depends on Zep credentials and requires an action adapter; the initial pilot must not be labeled a MiroFish simulation.

Spec: ../../mirofish-evaluation-proposal.md and the user's request to start with field documentation, query examples and logged verification.

- [ ] Add independent checker tests for exact size tokens, combined constraints, empty results and unsupported requests.
- [ ] Implement schema/instruction export and bounded pilot with machine-readable cases and results.
- [ ] Verify checker tests, then run actual application requests with its configured LLM.
- [ ] Summarize failures and evidence limits. Preserve source catalog and existing user changes.
- [ ] Connect MiroFish-generated cases/profiles when its required credentials are configured; record actual agent provenance and upstream revision.

Limits: no claim of exhaustive query coverage; no inference that catalog labels prove visual correctness; no simulated user satisfaction presented as human evidence. Every failed/unsupported/empty response must be retained.
