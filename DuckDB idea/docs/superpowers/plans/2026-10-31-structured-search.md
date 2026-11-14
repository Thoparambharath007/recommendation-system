# Structured Search Implementation Plan
> Execute inline using superpowers:executing-plans.
Goal: remove model-generated SQL from the live application.
Architecture: strict Pydantic requirements, evidence validation, allowlisted local SQL compiler, shared provider transport. Existing deterministic parser and catalog execution remain.
Tech stack: Python, Pydantic, FastAPI, DuckDB, requests.
Spec: ../specs/2026-10-31-structured-search-design.md

- [ ] Add failing compiler/provider/API tests, including injection, invented filters, booleans and numbers.
- [ ] Implement search_intent.py and reuse existing provider configuration/transport with a new system prompt and parser.
- [ ] Switch app fallback and adapt boundary tests; keep response compatibility and independently enforced constraints.
- [ ] Run full tests and resolve regressions; replay saved cases and stability cases on a fresh server.
- [ ] Verify browser flow, record remaining failures, compare results and deliver evidence.
Constraints: preserve user edits/data; no commits or pushes; never print secrets. Work in the existing authorized checkout to preserve uncommitted dependent changes.
Review focus: malformed provider output, missing constraints, negated fits and budgets, selected filters without a query, unsupported capabilities and boolean alternatives.
