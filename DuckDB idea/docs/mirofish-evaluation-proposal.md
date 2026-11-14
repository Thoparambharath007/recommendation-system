# MiroFish shopper evaluation proposal

## Objective
Evaluate SmartShirts using simulated shoppers who submit diverse natural-language shirt requests and inspect actual search results. Record reproducible evidence for a research paper.

## Approaches considered

1. **MiroFish scenarios only:** simulate shoppers discussing the product. This uses MiroFish directly but does not test the search application.
2. **MiroFish-generated shopper profiles plus a SmartShirts test adapter (recommended):** use MiroFish/OASIS for simulated personas and an adapter to execute the actual search and check returned products. This requires integration work; no built-in website-testing integration was identified in the upstream documentation.
3. **Independent shopper test harness:** call SmartShirts without MiroFish. This is simpler and more directly reproducible, but does not satisfy the desire to use MiroFish.

## Proposed pilot

- Inspect the upstream source and a pinned revision to determine whether to integrate through agent actions or export shopper profiles to an external adapter. Record the mechanism honestly.
- Start with a small sample, such as 10–20 distinct synthetic shopper requests. Expand only after the pilot works, the service limits and costs are understood, and reproducibility is established.
- Run SmartShirts locally. Submit each request to `POST /api/search`, including the original query; retrieve product detail records when needed. This tests the application's search API end to end, but does not exercise website clicks. Browser interaction would be a separate integration.
- Capture each shopper's independently specified required constraints and preferences, full responses, timestamps, errors and latency, and the catalog/model/version used. Do not record API keys.
- Evaluate supported hard constraints against returned listing fields with an independent checker. Distinguish empty responses, unsupported requests, errors and successful matches. Estimated prices and image-based labels must retain their provenance.
- Report totals and denominators, per-query compliance, per-result violations, no-result/error rates, latency and API usage. Use human-audited image/price labels and relevance judgments for quality; catalog checks alone cannot validate catalog accuracy.
- Include simple and adversarial requests, contradictions, misspellings, varied budgets, known unknowns and near-boundary prices. Avoid using the same logic as the production request guard to generate expected answers.
- Compare a predefined baseline and the full system on the same held-out queries, where a controlled baseline is available. Avoid asserting superiority without measurements.

## Dependencies and limits

The upstream configuration specifies an OpenAI-compatible LLM API and Zep Cloud API. Availability and usage limits must be checked without exposing credentials. Each natural-language SmartShirts search can also call its configured hosted LLM. Use bounded concurrency, retries, a request ceiling and an explicit cost budget before scaling. Cloud simulations may send supplied seed material and prompts to configured providers; use synthetic or authorized non-sensitive inputs.

Simulation does not establish real customer preferences, purchase intent, UX satisfaction or actual stock and price. MiroFish's documented default simulates social-platform interactions; connecting actual product search requires verified custom integration. Any report must clearly describe whether requests were sent to the API or made through a browser, the actual number of agents and queries, and whether they ran sequentially or concurrently.

## Completion criteria

A pilot produces saved shopper cases, actual SmartShirts responses, a reproducible machine-readable results file, a summary with denominators and observed failures, and instructions for scaling within provider limits. Browser UI testing and human-user validation are separate extensions.
