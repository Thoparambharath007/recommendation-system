# SmartShirts — Natural-Language Shirt & T-Shirt Recommender

Type what you want in plain English — *"green and white striped shirt under 1500"*,
*"budget friendly black oversized t-shirt"* — and SmartShirts returns matching products from a
vision-verified catalog of **139,000+ men's shirt and T-shirt photos**, with the exact SQL it ran
and a plain explanation of every filter it applied.

The core idea: **the LLM understands the request, but never touches the data.** It only extracts
typed requirements. The application compiles those requirements into SQL, a SQLGlot validator
proves the SQL is a single read-only `SELECT`, and DuckDB runs it directly over Parquet files.
No database server, no write access, no hallucinated products.

![SmartShirts architecture](DuckDB%20idea/docs/architecture.png)

---

## Contents

1. [Highlights](#highlights)
2. [How a request is answered](#how-a-request-is-answered)
3. [The catalog](#the-catalog)
4. [Quick start](#quick-start)
5. [Configuration](#configuration)
6. [Using the app](#using-the-app)
7. [API](#api)
8. [Project structure](#project-structure)
9. [Evaluation with 1,024 synthetic shoppers](#evaluation-with-1024-synthetic-shoppers)
10. [Tests](#tests)
11. [Limits](#limits)

---

## Highlights

- **LLM-first understanding.** An LLM turns free text (typos and all) into typed requirements:
  category, colours, pattern, sleeve, fit, fabric, neckline, size, brand, price and sort order.
- **Safe by construction.** The LLM never writes SQL. Generated SQL is parsed into an AST and
  rejected unless it is one `SELECT` over the catalog view with whitelisted columns and functions.
  `UPDATE`, `DELETE`, `INSERT`, `DROP`, `ALTER`, `CREATE`, `TRUNCATE`, `ATTACH` and `COPY` are
  all refused.
- **Serverless retrieval.** DuckDB scans the Parquet catalog in-process with external access
  disabled — the catalog is read-only by design.
- **Honest answers.** Filters are never silently relaxed. If nothing matches, the app says so and
  shows clearly labelled *nearest matches* (related shades, then slightly over budget) and tells you
  when the other category (shirt ↔ T-shirt) has matches. Unsupported requests (button colour, live
  stock, delivery) are explained instead of guessed.
- **Works with any OpenAI-compatible LLM** (NVIDIA, OpenRouter, xKiro, a local vLLM/llama.cpp
  server …) with automatic model fallbacks, and keeps working on rules alone if the LLM is down.
- **Fast.** Rule-resolved searches return in 0.1–0.2 s.

## How a request is answered

The diagram above shows the full flow. In order:

| Step | Module | What happens |
|---|---|---|
| 1. Relevance check | `query_relevance.py`, `request_policy.py` | Off-topic requests and unsupported attributes (button colour, stock, delivery) are detected. Common typos are normalised (*stripped → striped*, *whte → white*, *tshrt → t-shirt*). |
| 2. LLM feature extraction | `search_intent.py`, `llm_sql.py` | The LLM returns typed JSON: `{field, operator, values, evidence}`. Every value must be backed by words in the request and exist in the catalog vocabulary. Results are cached per request. |
| 3. Rule planner (fallback & guard) | `query_contract.py`, `request_guard.py` | A deterministic parser handles requests when the LLM is unavailable, and overrides the LLM when it wrongly refuses or asks for clarification on a searchable request. |
| 4. Category & preference signals | `app.py` | *shirt* / *T-shirt* / either; budget words (*budget friendly, cheap, affordable, pocket friendly*) mean cheapest-first; *office* and *comfort* become ranking preferences, not hard filters. |
| 5. SQL compilation | `search_intent.py` | The application — not the LLM — writes `SELECT parent_asin FROM shirts WHERE …`. |
| 6. SQLGlot validation | `query_engine.py` | AST check: one statement, one view, no joins, subqueries, mutations or unknown columns. Colour predicates are normalised to exact tokens (maroon ≠ red). |
| 7. Request guard & UI filters | `request_guard.py`, `app.py` | Explicit constraints from the text are re-enforced; filters picked in the UI are AND-combined. |
| 8. DuckDB retrieval | `query_engine.py` | `read_parquet` views over shirts ∪ T-shirts; products under the minimum price (₹120) are excluded. |
| 9. Ranking & grouping | `query_engine.py` | Price provenance (real price before estimate) → Bayesian-smoothed rating → review count. One card per product photo; sizes and listing variants stay in the details page. |

### Example

```
"green and white stripped shirt under 1500"
 └─ typo fix ............ stripped → striped
 └─ requirements ........ category = shirt · colours ⊇ {green, white} · pattern ∈ striped · price ≤ 1500
 └─ SQL ................. SELECT parent_asin FROM shirts WHERE …   (compiled by the app, SQLGlot-validated)
 └─ result .............. no exact match → nearest matches in related shades and just over budget,
                          plus a hint that 2 T-shirts match
```

## The catalog

Built offline from the public **Amazon Reviews 2023** clothing metadata (7.2M listings):

1. **Text candidates** — title and category rules select topwear.
2. **Garment verification** — Marqo FashionSigLIP zero-shot classification with two prompt banks,
   a SigLIP SO400M four-vote check and title exclusions remove non-shirts.
3. **Visual attributes** — SegFormer garment masks and a CIEDE2000 colour palette give dominant
   colours; design, neckline, sleeve and pocket are predicted from the image.
4. **Listing enrichment** — brand, sizes, fabric, fit and price (2023 listing price or a labelled estimate).

| Catalog | Product photos (cards) | Listings | File |
|---|---|---|---|
| Shirts | 19,834 | 50,224 | `data/shirts_catalog.parquet` |
| T-shirts | 119,363 | 158,000 | `data/tshirts_catalog.parquet` |

Size options and product details live in separate Parquet files so a size and its price always come
from the same listing. All catalog files ship with the repo — no dataset download is needed to run the app.

## Quick start

**Requirements:** Windows, Python **3.11+** (tick *Add to PATH* when installing), internet for the first run.

```bash
git clone https://github.com/Thoparambharath007/recommendation-system.git
```

1. Open `recommendation-system/DuckDB idea/` and double-click **`start.bat`**
   (or `Start_Query_App.bat`).
   - The first run creates a `.venv`, installs the packages from `requirements-query.txt`
     (a few minutes) and creates `.env` from `.env.example`.
2. Put your LLM API key in `DuckDB idea/.env` (`LLM_API_KEY=...`). Without a key the app still
   works using the rule planner.
3. Open **http://127.0.0.1:8010**. Keep the server window open while you use the app.

**macOS / Linux / manual setup:**

```bash
cd "recommendation-system/DuckDB idea"
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-query.txt
cp .env.example .env        # then add your key
python launch.py            # http://127.0.0.1:8010
```

## Configuration

All settings live in `DuckDB idea/.env` (never committed). The LLM settings are re-read on every
search, so a new key or model applies without restarting; `MIN_PRICE_INR` and the port apply on restart.

| Variable | Default | Purpose |
|---|---|---|
| `LLM_BASE_URL` | NVIDIA endpoint | Any OpenAI-compatible `/v1` base URL |
| `LLM_MODEL` | `nvidia/nemotron-3.5-lightning-30b-a3b` | Main extraction model |
| `LLM_API_KEY` | — | API key (`NVIDIA_API_KEY` / `OPENROUTER_API_KEY` also accepted) |
| `LLM_MODEL_FALLBACKS` | — | Comma-separated models tried on HTTP 402/403/404/429/503 |
| `LLM_JSON_MODE` | per endpoint | `prompt` or `json_object` |
| `LLM_FIRST` | `1` | `1`: LLM first, rules as fallback. `0`: rules first, LLM only when rules can't parse |
| `MIN_PRICE_INR` | `120` | Products cheaper than this are hidden |
| `SHIRT_APP_PORT` | `8010` | Server port |

Only the request and the catalog vocabulary are sent to the LLM — never catalog rows, and keys never reach the browser.

## Using the app

- **Search box** — any natural-language request, e.g.
  *"plain maroon casual shirt under 1500"*, *"white v-neck t-shirt size M"*,
  *"budget friendly checked shirt"*, *"oversized black graphic tee under 700"*.
- **Filters** — Shirt / T-shirt, brand (3,000+ searchable), colour, pattern, size, sleeve,
  neckline, fabric, fit, pockets and max price. They combine with the text using AND.
- **Results** — product cards with price source, rating, the SQL that ran and an explanation of
  every enforced field.
- **Product page** — click a photo to see all images, recorded sizes (each size loads its own
  listing and price), colour type, neckline and price source.

## API

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/search` | `{"query": "...", "filters": {...}}` → products, SQL, plan source, explanation, nearest matches |
| `GET` | `/api/filters` | Full filter vocabulary with counts |
| `GET` | `/api/browse` | Browse without a query |
| `GET` | `/api/products/{parent_asin}` | Product details, images and size options |
| `GET` | `/api/health` | Server and catalog status |
| `GET` | `/product/{parent_asin}` | Product page |

## Project structure

```
DuckDB idea/
├── app.py                  FastAPI server: orchestration, nearest matches, explanations
├── search_intent.py        LLM requirement extraction + SQL compilation
├── llm_sql.py              OpenAI-compatible client, model fallbacks, .env reload
├── query_contract.py       Rule-based requirement parser
├── request_guard.py        Explicit-constraint enforcement, budget & sort words
├── request_policy.py       Unsupported attributes, typo normalisation
├── query_relevance.py      Off-topic / relevance gate
├── query_engine.py         DuckDB views, SQLGlot validation, colour matching, ranking
├── catalog_quality.py      Catalog sanity checks
├── launch.py · start.bat   Server entry points
├── web/                    Search UI and product page (HTML/JS/CSS)
├── data/                   Parquet catalogs, size options, product details, build reports
├── tests/                  Unit and API tests
├── scripts/
│   ├── build_compact_catalog.py, build_tshirt_catalog.py   catalog builds
│   ├── garment_verification*/, tshirt_verification*/       Kaggle vision verification
│   ├── tshirt_attributes/, tshirt_integration/             T-shirt attribute pipeline
│   ├── kaggle_upload/                                      Kaggle notebooks and metadata
│   └── shopper_evaluation_v3/                              MiroFish evaluation tooling
├── evaluation/             Evaluation reports and case files
├── docs/                   Architecture diagram, SRS, design notes
└── paper/                  Pipeline figures
```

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

Main failure groups found: *"button shirt"* read as a button-colour request, budget words not mapped
to a sort, unnecessary clarification questions, and typos. All of these have since been fixed and
covered by tests. Full report:
[`evaluation/mirofish_v3/full_kaggle/REPORT.md`](DuckDB%20idea/evaluation/mirofish_v3/full_kaggle/REPORT.md).

## Tests

```bash
cd "DuckDB idea"
python -m unittest discover -s tests -v
```

Covers unsafe-SQL rejection, LLM-first extraction and rule fallback, budget words and typos,
T-shirt search, nearest matches, the ₹120 floor, ranking on the real Parquet files and every API endpoint.
Tests mock the LLM, so no API key is needed.

## Limits

- Colour, pattern, neckline and sleeve labels are vision-model predictions and can be wrong.
- Prices are 2023 listing prices or clearly labelled estimates (83 INR/USD).
- Sizes are recorded listing mentions, not live stock.
- Button colour, delivery and live availability are not in the source data and are reported as unsupported.
