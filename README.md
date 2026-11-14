# SmartShirts — Natural-Language Shirt & T-Shirt Recommender

Type what you want in plain English — *"green and white striped shirt under 1500"*,
*"budget friendly black oversized t-shirt"* — and SmartShirts returns matching products from a
vision-verified catalog of **139,000+ men's shirt and T-shirt photos** (139,197 records), with the exact SQL it ran
and a plain explanation of every filter it applied.

The core idea: **the LLM understands the request, but never touches the data.** It only extracts
typed requirements. The application compiles those requirements into SQL, a SQLGlot validator
proves the SQL is a single read-only `SELECT`, and DuckDB runs it directly over Parquet files.
No database server, no write access, no hallucinated products.

![SmartShirts architecture — offline catalog construction on the left, online request handling on the right](DuckDB%20idea/docs/architecture.png)

**At a glance:** Python 3.11+ · FastAPI · DuckDB 1.4+ · SQLGlot · 139,197 catalog records ·
190,987 listing options · 122 automated tests · no database server, no vector index, no write access.

---

## Contents

1. [What it does](#what-it-does)
2. [Architecture](#architecture)
3. [How a request is answered](#how-a-request-is-answered)
4. [Worked example](#worked-example)
5. [The catalog](#the-catalog)
6. [Data files and schema](#data-files-and-schema)
7. [Quick start](#quick-start)
8. [Configuration](#configuration)
9. [Using the app](#using-the-app)
10. [API](#api)
11. [Project structure](#project-structure)
12. [Performance and safety guarantees](#performance-and-safety-guarantees)
13. [Evaluation with 1,024 synthetic shoppers](#evaluation-with-1024-synthetic-shoppers)
14. [Tests](#tests)
15. [Troubleshooting](#troubleshooting)
16. [Limits and deliberately unsupported requests](#limits-and-deliberately-unsupported-requests)
17. [Contributors](#contributors)

---

## What it does

- **Understands free text, including typos.** *stripped → striped*, *whte → white*,
  *tshrt → t-shirt*. The request is parsed into typed fields: category, colours, pattern,
  sleeve, neckline, fit, fabric, size, brand, price cap and sort order.
- **Searches shirts and T-shirts together — but only when asked.** If the request names a
  *shirt*, only shirts are searched. *T-shirt*, *tee* or *tshirt* searches T-shirts only.
  A request that names neither searches both.
- **Applies hard filters exactly.** A colour, pattern, size, fabric or price cap in the request
  is a requirement, not a suggestion. Filters are never silently relaxed.
- **Ranks the survivors.** Exact listing prices before estimates, then a Bayesian-smoothed
  average rating with a 20-review prior, then review count. One product card per photo, with
  size-specific listings kept for the details page.
- **Explains itself.** Every response includes the SQL that ran, the plan source
  (`llm_extraction`, `rules_fallback`, `deterministic`, `structured_intent`, `selected_filters`),
  the enforced fields and a plain-language explanation.
- **Handles dead ends honestly.** If nothing matches, it says so and shows clearly labelled
  *nearest matches* — related shades first, then slightly over budget — instead of guessing.
  If the other garment category has matches, it says how many.
- **Refuses unsupported requests.** Button colour, live stock, delivery time and similar
  properties are not in the source data; the app explains that instead of inventing an answer.
- **Keeps working without an LLM.** If the provider is down or no key is configured, the
  deterministic rule planner still answers searchable requests.
- **Fast on the rules path.** Rule-resolved searches typically return in **0.1–0.2 s** because
  the catalog is loaded once into an in-process DuckDB table and reused.

---

## Architecture

The full diagram is at the top of this page. The same system as a GitHub-native flowchart,
with the module that owns each step:

```mermaid
flowchart TB
    subgraph OFFLINE["Offline — catalog construction (rebuildable)"]
        direction LR
        D1["Amazon Reviews 2023<br/>7.2M clothing listings"] --> D2["Text screening<br/>title + category rules"]
        D2 --> D3["Garment verification<br/>FashionSigLIP + SigLIP four-vote check<br/>+ non-garment title exclusions"]
        D3 --> D4["Visual attributes<br/>SegFormer masks + CIEDE2000 palette<br/>colours · pattern · neckline · sleeve"]
        D4 --> D5["Listing enrichment<br/>brand · sizes · fabric · fit · price"]
        D5 --> D6[("Parquet catalog<br/>139,197 catalog records<br/>190,987 listing options")]
    end

    subgraph ONLINE["Online — one search request"]
        direction TB
        U["Browser UI<br/>free text + optional filters"] --> R["POST /api/search<br/>app.py"]
        R --> G["Relevance and unsupported check<br/>query_relevance.py · request_policy.py"]
        G -->|off-topic or unavailable| X["Explained answer<br/>no product search"]
        G --> P["Requirement extraction<br/>search_intent.py · llm_sql.py<br/>LLM first, rules fallback"]
        P --> C["SQL compilation<br/>search_intent.py<br/>the application, never the model"]
        C --> V["SQLGlot AST validation<br/>query_engine.py<br/>one read-only SELECT"]
        V --> E["Request guard<br/>request_guard.py<br/>explicit constraints re-enforced"]
        E --> Q["DuckDB in-memory table<br/>external access disabled"]
        D6 --> Q
        Q --> K["Ranking and grouping<br/>price provenance · Bayesian rating<br/>one card per image URL"]
        K --> O["Product cards<br/>SQL + explanation + labelled nearest matches"]
    end
```

### Component map

| Layer | Modules | Responsibility |
|---|---|---|
| HTTP and UI | `app.py`, `web/` | FastAPI server, request models, search orchestration, nearest matches, product and details pages |
| Request policy | `query_relevance.py`, `request_policy.py`, `query_contract.py` | Off-topic and unsupported detection, typo normalisation, preference words, category intent, deterministic parsing |
| Understanding | `search_intent.py`, `llm_sql.py` | Strict typed-JSON extraction prompt and parser; OpenAI-compatible transport, provider defaults, retries, model fallbacks, `.env` reload |
| SQL contract | `query_engine.py` | SQLGlot AST validation, request-guard repair, colour normalisation, DuckDB views, ranking and image grouping |
| Catalog quality | `catalog_quality.py`, `scripts/` | Catalog sanity checks, compact-catalog builds, vision verification, enrichment and evaluation tooling |
| Entry points | `launch.py`, `start.bat`, `Start_Query_App.bat` | Environment creation, dependency install, warm-up and local server start |

### Design invariants

1. **The model never writes SQL.** It returns typed requirements
   (`{field, operator, values, evidence}`); the application compiles the `SELECT` itself.
2. **Every SQL statement is validated.** SQLGlot parses it into an AST and rejects anything except
   a single `SELECT` over the catalog view with whitelisted columns and functions. Joins,
   subqueries, `UPDATE`, `DELETE`, `INSERT`, `DROP`, `ALTER`, `CREATE`, `TRUNCATE`, `ATTACH`
   and `COPY` are refused.
3. **The database is read-only and sealed.** DuckDB runs with external file access disabled,
   an explicit allow-list of catalog files, and configuration locked after start-up.
4. **Explicit requirements survive the model.** Rules re-extract the user's hard constraints
   and re-enforce them after the model's plan, so a dropped constraint cannot widen the result.
5. **Filters are never silently relaxed.** Near misses are a separate, labelled
   `nearest_matches` block; the main result set remains exact.
6. **The garment category is application-owned.** *shirt* / *T-shirt* comes from the request
   wording, not from the model.
7. **Values must exist in the catalog vocabulary.** Brands, colours, sizes and filter values are
   validated against the actual Parquet data; free text cannot inject SQL.
8. **Secrets stay server-side.** Only the request text and catalog vocabulary are sent to the LLM —
   never catalog rows, and never the API key to the browser.

### Plan sources and failure behaviour

| `plan_source` | When it is used |
|---|---|
| `llm_extraction` | LLM-first (default): the model returns typed requirements that pass catalog validation |
| `rules_fallback` | LLM-first, but the provider failed or over-cautiously refused a searchable request; the deterministic parser answers |
| `deterministic` | `LLM_FIRST=0`: rules parsed the request successfully |
| `structured_intent` | `LLM_FIRST=0`: rules could not parse it, so the model's typed extraction was used |
| `selected_filters` | No text query; only UI filters were selected |

Provider failures never crash a search: HTTP 402/403/404/429/503 trigger the configured
`LLM_MODEL_FALLBACKS`, transient 429/500/502/503/504 responses are retried once, and the rule
planner remains available.

---

## How a request is answered

| Step | Module | What happens |
|---|---|---|
| 1. Validate input | `app.py` | Pydantic enforces a query of at most 1,000 characters, a result limit of 1–50, and a strict filter schema with no unknown keys. |
| 2. Relevance gate | `query_relevance.py`, `request_policy.py` | Off-topic requests, unsupported attributes (button colour, stock, delivery) and common typos are detected and normalised. |
| 3. Clarification check | `query_relevance.py` | A request that is only a brand name, or too vague to search, gets a clarification prompt with suggestions. |
| 4. Requirement extraction | `query_contract.py`, `search_intent.py`, `llm_sql.py` | The deterministic parser and the LLM run in the configured order (`LLM_FIRST`). Model values must be backed by words in the request and exist in the catalog vocabulary. Parsed plans are cached. |
| 5. Constraint repair | `request_guard.py` | Explicit constraints from the text are re-enforced. Ambiguous mixed-field conditions are rejected rather than silently weakened. |
| 6. Intent signals | `request_policy.py`, `app.py` | Category (*shirt* / *T-shirt* / either), budget words (*budget friendly, cheap, affordable, pocket friendly*), sort order, dominant-colour intent and *office* / *comfort* preferences are applied. Preferences affect ranking, not eligibility. |
| 7. SQL compilation and validation | `search_intent.py`, `query_engine.py` | The application writes the `SELECT`; SQLGlot proves it is one safe, read-only statement. Colour predicates are normalised to exact catalog tokens (maroon is not red). |
| 8. Retrieval | `query_engine.py` | DuckDB scans an in-memory copy of the photo catalog plus size options. UI filters are AND-combined, the ₹120 price floor is applied in the views, and a query is interrupted after 8 s. |
| 9. Ranking and grouping | `query_engine.py`, `app.py` | Exact price tier → Bayesian rating (20-review prior) → review count, with preference and dominant-colour signals when applicable. Results are grouped to one card per image URL; sizes and listing variants stay in the details page. |
| 10. Explanation and near matches | `app.py` | The response reports the SQL, plan source, model, enforced fields and an explanation. If nothing matched, clearly labelled related-shade or over-budget matches are added. |

---

## Worked example

```
"green and white stripped shirt under 1500"
 └─ typo fix ............ stripped → striped
 └─ requirements ........ category = shirt · colours ⊇ {green, white} · pattern ∈ striped · price ≤ 1500
 └─ SQL ................. SELECT parent_asin FROM shirts WHERE …   (compiled by the app, SQLGlot-validated)
 └─ result .............. no exact match → nearest matches in related shades and just over budget,
                          plus a hint that 2 T-shirts match
```

The same request through the API:

```bash
curl -s http://127.0.0.1:8010/api/search \
  -H "Content-Type: application/json" \
  -d '{"query":"plain maroon casual shirt under 1500","limit":5}'
```

```json
{
  "sql": "SELECT parent_asin FROM shirts WHERE ...",
  "total_matches": 42,
  "products": [
    {
      "parent_asin": "B0XXXXXXXX",
      "title": "Men's Plain Casual Shirt",
      "brand": "Example",
      "sizes": "M|L|XL",
      "image_url": "https://...",
      "price_inr_est": 1299,
      "price_source": "exact-metadata",
      "average_rating": 4.3,
      "rating_number": 812,
      "category": "shirt"
    }
  ],
  "mode": "llm_sql",
  "plan_source": "llm_extraction",
  "llm_model": "nvidia/nemotron-3.5-lightning-30b-a3b",
  "enforced_fields": ["color", "pattern", "price_inr_est"],
  "explanation": "Showing only shirts (not T-shirts), as named in your request. ...",
  "elapsed_seconds": 0.184
}
```

Exact product fields depend on the catalog source; missing attributes are returned as empty
values rather than invented ones.

---

## The catalog

The catalog is built **offline**, once, and shipped with the repository — a fresh clone does not
need to download the 7.2M-listing source dataset to run the app.

1. **Text candidates.** Title and category rules select men's topwear from the public
   **Amazon Reviews 2023** clothing metadata (7.2M listings).
2. **Garment verification.** Marqo FashionSigLIP zero-shot classification with two prompt banks, a
   SigLIP SO400M four-vote check and title exclusions remove non-shirts. T-shirts were verified as
   a separate pipeline.
3. **Visual attributes.** SegFormer garment masks and a CIEDE2000 colour palette produce dominant
   colours and colour shares; pattern, design, neckline, sleeve and pocket are predicted from the
   image. Every prediction keeps its status and uncertainty — an unknown label stays unknown.
4. **Listing enrichment.** Brand, sizes, fabric, fit and price are attached from the listing.
   Prices are the recorded 2023 listing price (`exact-metadata`) or a labelled estimate from the
   saved model, store median or global median (83 INR/USD).
5. **Compact catalogs.** Photo-level records are written one per image URL; size and listing
   options are written to separate Parquet files so a size and its price always come from the
   same listing. Build scripts verify IDs, alignment and source hashes, and write audit reports.

| Catalog | Catalog records (photo-level) | Listing/size options | Original listings |
|---|---|---|---|
| Shirts | 19,834 | 32,987 | 50,224 |
| T-shirts | 119,363 | 158,000 | 158,000 |
| **Total** | **139,197** | **190,987** | — |

---

## Data files and schema

All paths below are inside `DuckDB idea/`.

| File | Rows | One row per | Key fields |
|---|---:|---|---|
| `data/shirts_catalog.parquet` | 19,834 | Shirt photo (image URL) | `parent_asin`, `title`, `brand`, `store`, `color`, `color_main`, `color_all`, `color_candidates`, `pattern`, `sleeve`, `style`, `fabric`, `fit_type`, `pocket`, `image_url`, `price_inr_est`, `price_source`, `average_rating`, `rating_number`, `review_count`, `vision_status`, `catalog_option_count` |
| `data/shirt_size_options.parquet` | 32,987 | Listing/size option | `parent_asin`, `catalog_product_id`, `sizes`, `size_evidence`, `price_inr_est`, `price_source`, `rating_number`, `fabric`, `fit_type`, `pocket` |
| `data/product_details.parquet` | 50,224 | Original listing | `parent_asin`, `listing_title`, `features_json`, `description_json`, `details_json`, `image_urls_json`, `metadata_year` |
| `data/tshirts_catalog.parquet` | 119,363 | T-shirt photo (image URL) | Same as shirts plus `category`, `neckline`, `sleeve_style`, `color_label`, `color_type`, `design`, `pack_size` |
| `data/tshirt_size_options.parquet` | 158,000 | Listing/size option | Same shape as shirt size options |
| `data/tshirt_product_details.parquet` | 158,000 | Original listing | Same shape as shirt product details |
| `data/models/price_model.joblib` | — | — | Saved price-estimation model used during enrichment |
| `data/reports/*.json` | — | — | Build audits: counts, rejected titles, vision and enrichment summaries |

The app joins the photo catalog to its size options through `catalog_product_id`; the validated SQL
view is always named `shirts`, and a `category` column (`shirt` or `tshirt`) distinguishes the two
garments. Products with a price below **₹120** are excluded from the views.

---

## Quick start

**Requirements:** Windows, Python **3.11+** (tick *Add to PATH* when installing), and internet for
the first run.

```bash
git clone https://github.com/Thoparambharath007/recommendation-system.git
```

1. Open `recommendation-system/DuckDB idea/` and double-click **`start.bat`**
   (or `Start_Query_App.bat`).
   - If a healthy server is already running on port 8010, it opens the browser and reuses it.
   - The first run creates `.venv`, installs `requirements-query.txt` (a few minutes) and copies
     `.env.example` to `.env` if no `.env` exists.
2. Put your LLM API key in `DuckDB idea/.env` (`LLM_API_KEY=...`). Without a key the app still
   works through the deterministic rule planner.
3. Open **http://127.0.0.1:8010**. Keep the server window open while you use the app.

**macOS / Linux / manual setup:**

```bash
cd "recommendation-system/DuckDB idea"
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-query.txt
cp .env.example .env        # then add your key
python launch.py            # http://127.0.0.1:8010
```

`launch.py` also adds the bundled `.vendor/` directory to `sys.path`, so a clone that already has
the vendored SQLGlot can start without reinstalling it.

---

## Configuration

All settings live in `DuckDB idea/.env` (never committed). LLM settings are re-read on every
search, so a new key or model applies without restarting; `MIN_PRICE_INR` and the port apply on
restart.

| Variable | Default | Purpose |
|---|---|---|
| `LLM_BASE_URL` | `https://integrate.api.nvidia.com/v1` | Any OpenAI-compatible `/v1` base URL |
| `LLM_MODEL` | `nvidia/nemotron-3.5-lightning-30b-a3b` | Main extraction model |
| `LLM_API_KEY` | — | API key (`NVIDIA_API_KEY` / `OPENROUTER_API_KEY` are also accepted) |
| `LLM_MODEL_FALLBACKS` | — | Comma-separated models tried in order on HTTP 402/403/404/429/503 |
| `LLM_JSON_MODE` | per endpoint | `prompt` or `json_object` |
| `LLM_FIRST` | `1` | `1`: LLM first, rules as fallback. `0`: rules first, LLM only when rules cannot parse |
| `MIN_PRICE_INR` | `120` | Products cheaper than this are hidden |
| `SHIRT_APP_PORT` | `8010` | Server port (edit `start.bat` or run `launch.py` directly to change it) |

Provider defaults are inferred from the host: `api.openai.com`, `integrate.api.nvidia.com` and
`openrouter.ai` each get their own key variable and default model. An unrelated provider's
credential is never forwarded to another endpoint.

---

## Using the app

- **Search box** — any natural-language request, for example
  *"plain maroon casual shirt under 1500"*, *"white v-neck t-shirt size M"*,
  *"budget friendly checked shirt"*, *"oversized black graphic tee under 700"*.
- **Filters** — Shirt / T-shirt, brand (20,800+ catalog values), colour, pattern, size, sleeve,
  neckline, fabric, fit, pockets and maximum price. They combine with the text using AND.
- **Results** — product cards with price source, rating, the SQL that ran and an explanation of
  every enforced field.
- **Near matches** — when nothing matches exactly, a separate labelled block shows related shades
  or items just over budget; the exact result count is not inflated.
- **Product page** — click a photo to see all saved images, recorded sizes (each size loads its
  own listing and price), colour type, neckline and price source.
- **API docs** — the FastAPI schema is available at **http://127.0.0.1:8010/docs**.

---

## API

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/search` | `{"query": "...", "limit": 12, "include_uncertain": true, "filters": {...}}` → products, SQL, plan source, explanation, ranking, nearest matches |
| `GET` | `/api/filters` | Full filter vocabulary with counts |
| `GET` | `/api/browse` | Browse the catalog without a text query |
| `GET` | `/api/products/{parent_asin}` | Product details, images and size options |
| `GET` | `/api/health` | Server and catalog status |
| `GET` | `/product/{parent_asin}` | Product details page |
| `GET` | `/docs` | Interactive OpenAPI documentation |

`filters` accepts `brands` (list, up to 50), `category`, `color`, `pattern`, `size`, `sleeve`,
`neckline`, `fabric`, `fit`, `pocket` and `max_price`. Every value is validated against the live
catalog vocabulary; unknown keys are rejected with HTTP 422. Provider failures surface as HTTP 503.

---

## Project structure

```
DuckDB idea/
├── app.py                  FastAPI server: orchestration, nearest matches, explanations
├── search_intent.py        LLM requirement extraction + SQL compilation
├── llm_sql.py              OpenAI-compatible client, provider defaults, fallbacks, .env reload
├── query_contract.py       Deterministic rule-based requirement parser
├── request_guard.py        Explicit-constraint enforcement, budget and sort words
├── request_policy.py       Unsupported attributes, typo normalisation, preferences, intent
├── query_relevance.py      Off-topic / relevance gate and clarification prompts
├── query_engine.py         DuckDB views, SQLGlot validation, colour matching, ranking
├── catalog_quality.py      Catalog sanity checks
├── launch.py · start.bat   Server entry points
├── web/                    Search UI and product page (HTML/JS/CSS)
├── data/                   Parquet catalogs, size options, product details, build reports
├── tests/                  122 unit and API tests
├── scripts/
│   ├── build_compact_catalog.py, build_tshirt_catalog.py   compact catalog builds
│   ├── garment_verification*/, tshirt_verification*/       Kaggle vision verification
│   ├── tshirt_attributes/, tshirt_integration/             T-shirt attribute pipeline
│   ├── kaggle_upload/                                      Kaggle notebooks and metadata
│   └── shopper_evaluation_v3/                              MiroFish evaluation tooling
├── evaluation/             Evaluation reports and case files
├── docs/                   Architecture diagram, SRS, design notes
├── paper/                  Pipeline figures
└── requirements-query.txt  Runtime dependencies
```

---

## Performance and safety guarantees

- **Catalog loaded once.** At start-up a background warm-up builds one in-memory DuckDB table from
  the photo catalog and size options, compiles the request regexes and loads filter metadata.
  Searches reuse that table instead of re-reading ~139k Parquet rows on every request.
- **Bounded queries.** Every search runs with an 8-second interrupt guard, a 1,536 MB DuckDB memory
  limit and four threads. Results are capped at 50 (default 12).
- **No SQL escape hatch.** SQLGlot validation rejects multiple statements, joins, subqueries,
  mutations, DDL and unknown columns before execution. DuckDB external access is disabled and its
  allowed paths are restricted to the catalog files.
- **No silent widening.** UI filters and explicit text constraints are AND-combined. Near matches
  are returned in a separate `nearest_matches` field with the reason (`related_shades`,
  `over_budget`, `related_shades_over_budget`).
- **Ranking is deterministic.** Tie-breaking is stable: price provenance, Bayesian rating,
  review count and product ID.
- **Secrets stay local.** The server binds `127.0.0.1`; there is no authentication because it is a
  local single-user app. Do not expose it to a public network without adding one.

---

## Evaluation with 1,024 synthetic shoppers

The system was stress-tested with the [MiroFish](https://github.com/666ghj/MiroFish) multi-agent
simulator: **1,024 shopper personas** wrote **3,072 queries** (ordinary, hard, and
unsupported/ambiguous). All were run through the full system on a Kaggle GPU
(Qwen2.5-14B-Instruct-AWQ served with vLLM). An independent annotator derived each query's
constraints, checked every returned product against the catalog fields and re-checked every
empty answer against the raw Parquet files.

| Result (2,240 English queries) | Value |
|---|---|
| Recommended products meeting every requirement | **87%** (2,286 / 2,623) |
| Product-returning queries fully correct | 72% (90 / 125) |
| Queries handled correctly (correct results, correct "no match", correct refusal) | 51% |
| … including acceptable clarifications | 63% |
| Answered without server error | 3,052 / 3,072 |

Main failure groups found: *"button shirt"* read as a button-colour request, budget words not
mapped to a sort, unnecessary clarification questions, and typos. All of these have since been
fixed and covered by tests. Full report:
[`evaluation/mirofish_v3/full_kaggle/REPORT.md`](DuckDB%20idea/evaluation/mirofish_v3/full_kaggle/REPORT.md).

---

## Tests

```bash
cd "DuckDB idea"
python -m unittest discover -s tests -v
```

**122 tests across 17 files**, currently all passing (about 100 s on a laptop). They cover:

- unsafe-SQL rejection and the single-`SELECT` contract;
- LLM-first extraction, rule fallback and plan-source selection;
- budget words, typo normalisation and search preferences;
- category separation (shirts vs T-shirts) and T-shirt attributes;
- nearest matches, related shades, the ₹120 floor and dominant-colour rules;
- ranking and image grouping on the real Parquet files;
- every API endpoint, input validation and product details.

Tests mock the LLM, so no API key is needed. If SQLGlot is not installed globally, run
`run_tests.bat` (it sets `PYTHONPATH` to `.vendor`) or install `requirements-query.txt`.

---

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Browser opens but the page does not load | The first run is still installing packages, or the server window was closed. Keep the console open and wait for the install to finish. |
| "Python 3.11 or newer is required" | Install Python 3.11+ from python.org and tick **Add to PATH**, then run `start.bat` again. |
| Package installation failed | Check the internet connection and rerun `start.bat`. It removes the broken `.venv` so the next run starts clean. |
| LLM requests fail or return 503 | Check `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY`. Searches still work through the rule fallback; add `LLM_MODEL_FALLBACKS` for provider outages. |
| Answers look rule-based | Inspect `plan_source` in the response. `rules_fallback` means the LLM was unavailable or its plan was rejected. |
| Port 8010 is busy | `start.bat` reuses an already-running healthy server. To serve on another port, edit `SHIRT_APP_PORT` in `start.bat` or run `python launch.py` with the variable set. |
| The first search is slow | Start-up builds the in-memory table in a background thread. Wait a few seconds after the server banner. |
| "Master Parquet is missing" | The catalog files did not clone. Ensure `DuckDB idea/data/*.parquet` are present (they ship with the repository). |
| No products for a reasonable request | Check the stated reason: unsupported attribute, clarification needed, no exact match (see `nearest_matches`), or a price below the ₹120 floor. |
| Generated SQL could not run | The request was too ambiguous for a safe compiled query. Rephrase with a colour, fabric, size or budget. |

---

## Limits and deliberately unsupported requests

- Colour, pattern, neckline, sleeve and design labels are **vision-model predictions** and can be
  wrong. Uncertainty is preserved in the data instead of being hidden.
- Prices are **2023 listing prices or clearly labelled estimates** (83 INR/USD); they are not live
  Amazon prices.
- Sizes are **recorded listing mentions**, not live stock or confirmed variant families.
- Button colour, delivery time and live availability are **not in the source data** and are
  reported as unsupported rather than guessed.
- The catalog covers **men's shirts and T-shirts only**. Other garments are out of scope.
- Search understanding is tuned for **English**; common typos are normalised, but arbitrary
  multilingual queries are not guaranteed.
- There is **no personalisation or collaborative filtering**: ranking uses catalog evidence,
  ratings and listing wording, not a user profile.
- This is a **local, single-user application**. It binds to `127.0.0.1` and has no authentication;
  add auth and a reverse proxy before exposing it to a network.
- All searchable fields come from the **saved catalog**; product images are loaded from the
  recorded image URLs. No live Amazon API is called at query time.

---

## Contributors

- **T BharathChandra** ([@Thoparambharath007](https://github.com/Thoparambharath007)) — author and
  maintainer: catalog pipeline, search engine, API, UI and evaluation.
