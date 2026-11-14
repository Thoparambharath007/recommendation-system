# SmartShirts — Metadata & Review-Based Hybrid Apparel Recommendation System

Natural-language search and recommendation over a **vision-verified catalog of men's shirts
and T-shirts**, built on the methodology of:

> Roy, Kumar & Kumar — *"Metadata and Review-Based Hybrid Apparel Recommendation System Using Cascaded Large Language Models"* (IEEE Access, Vol. 12, 2024)

Dataset: **2023 UCSD Amazon Review Dataset** (7.2M metadata records → rule-segregated topwear →
CLIP/SigLIP-verified shirts and T-shirts).

| Catalog | Photos (cards) | Listings |
|---|---|---|
| Shirts | 19,834 | 50,224 |
| T-shirts (added Nov 2026) | 119,363 | 158,000 |

Products below **₹120** are hidden (`MIN_PRICE_INR`).

---

## Architecture (Nov 2026)

```
plain-English request  ("green and white striped shirt under 1500")
  -> 1. Requirement extraction   LLM-first: the LLM reads the request and returns typed
                                 requirements (category, colours, pattern, sleeve, fit,
                                 neckline, price, sort ...). Rules are the fallback and
                                 stop the LLM from refusing searchable requests.
  -> 2. SQL compilation          the app (not the LLM) compiles the requirements to SQL
  -> 3. SQLGlot validation       only a single SELECT on the catalog views is allowed;
                                 UPDATE / DELETE / INSERT / DROP / ALTER / CREATE /
                                 TRUNCATE / ATTACH / COPY, joins to unknown tables and
                                 unknown columns are rejected
  -> 4. DuckDB retrieval         serverless DuckDB scans the Parquet files directly
                                 (read-only catalog, no database server, no CRUD)
  -> 5. Ranking & grouping       price provenance -> Bayesian rating -> review count;
                                 one card per product photo, sizes in the details view
```

When nothing matches exactly, the app says so and shows labelled **nearest matches**
(related shades, then slightly over budget) and hints when the other category
(shirt ↔ T-shirt) has matches. Requested filters are never silently relaxed.

Everything lives in [`DuckDB idea/`](DuckDB%20idea/README.md):

| Path | What it is |
|---|---|
| `DuckDB idea/Start_Query_App.bat` | One-click entry point |
| `DuckDB idea/app.py` + `web/` | FastAPI server + search UI (http://127.0.0.1:8010) |
| `DuckDB idea/search_intent.py` | LLM requirement extraction (typed JSON) |
| `DuckDB idea/query_contract.py`, `request_guard.py`, `request_policy.py` | Rule-based extraction, budget/sort words, typo normalisation, unsupported-attribute policy |
| `DuckDB idea/llm_sql.py` | OpenAI-compatible LLM client with model fallbacks |
| `DuckDB idea/query_engine.py` | DuckDB views, SQLGlot validation, colour matching, ranking |
| `DuckDB idea/data/*.parquet` | Shirt and T-shirt catalogs, size options, product details (tracked in git) |
| `DuckDB idea/scripts/` | Catalog building, Kaggle vision verification, T-shirt integration, evaluation |
| `DuckDB idea/evaluation/` | MiroFish synthetic-shopper evaluation reports |
| `DuckDB idea/paper/` | Architecture and pipeline figures for the paper |
| `DuckDB idea/QUERY_APP.md` | Configuration, query rules, ranking and limits |
| `SRS.md` / `RESEARCH.md` | Software requirements spec and research notes |

## Run it

1. Install Python **3.11+** (tick "Add to PATH").
2. `git clone https://github.com/Thoparambharath007/recommendation-system.git`
3. Copy `DuckDB idea/.env.example` to `DuckDB idea/.env` and add an API key for any
   OpenAI-compatible endpoint (NVIDIA, OpenRouter, xKiro or a local server).
4. Double-click **`DuckDB idea/Start_Query_App.bat`** and open **http://127.0.0.1:8010**.

Try: *"budget friendly shirt"*, *"black oversized t-shirt under 600"*,
*"green and white striped shirt under 1500"*.
Edits to `.env` apply on the next search; no restart needed.

## Evaluation — MiroFish synthetic shoppers (Nov 2026)

[MiroFish](https://github.com/666ghj/MiroFish) multi-agent simulation generated **1,024 shopper
personas** who wrote **3,072 shopping queries**. Every query was run through the full system on a
Kaggle GPU (Qwen2.5-14B-Instruct-AWQ via vLLM as the LLM) and checked by an independent
annotator against the raw Parquet catalog. Full report:
[`DuckDB idea/evaluation/mirofish_v3/full_kaggle/REPORT.md`](DuckDB%20idea/evaluation/mirofish_v3/full_kaggle/REPORT.md).

| Result (English queries) | Value |
|---|---|
| Recommended products meeting every requirement | **87%** (2,286 / 2,623) |
| Product-returning queries fully correct | 72% (90 / 125) |
| Queries handled correctly overall | 51% (63% incl. acceptable clarifications) |
| Queries answered (HTTP 200) | 3,052 / 3,072 |

The main failure groups found — "button shirt" read as a button-colour request, budget words
("budget friendly", "affordable") not mapped to a cheapest-first sort, unnecessary
clarifications, typos such as "stripped" — have since been fixed and covered by tests
(`tests/test_budget_words.py`, `tests/test_llm_first.py`). A re-run on the fixed code is pending.

## Tests

```bash
cd "DuckDB idea"
python -m unittest discover -s tests -v
```

Covers SQL validation and unsafe-statement rejection, requirement extraction (LLM-first and
rules), budget and typo handling, T-shirt search, nearest matches, ranking on the real
Parquet files and the FastAPI endpoints.

## Honest scope

Colour, pattern and neckline labels are vision-model output and can be wrong. Prices are 2023
listing prices or labelled estimates. Sizes are recorded listing mentions, not live stock.
Button colour, delivery and live availability are not in the source data and are reported as
unsupported rather than guessed.

The earlier 7-phase cascaded-LLM pipeline was retired in Oct 2026; its code remains in the
commit history.

## Team

- T BharathChandra
- S Jagruth
- S Vijaya
- K PavanBalu
- N YagnaSai

Mentor: **T Venu**
