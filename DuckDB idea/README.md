# SmartShirts

## Status (2026-11-14)

- **LLM-first extraction** (`search_intent.py`): the LLM reads each request and returns typed
  requirements; the app compiles and SQLGlot-validates the SQL. Rule-based parsing is the fallback
  and overrides LLM refusals of searchable requests. Plans are cached. `LLM_FIRST=0` switches back
  to rules first.
- **Any OpenAI-compatible provider**, with `LLM_MODEL_FALLBACKS` tried on 402/403/404/429/503.
  `.env` is re-read per search, so key or model changes need no restart.
- **Minimum price ₹120** (`MIN_PRICE_INR`): cheaper products are hidden in the DuckDB views.
- **Budget words** ("budget friendly", "cheap", "affordable", "pocket friendly" ...) sort cheapest
  first; "budget of 800" is a price cap. "Button shirt" means the garment, not a button colour.
- **Typos** ("stripped", "whte", "tshrt" ...) are normalised. **Nearest matches** (related shades,
  then slightly over budget) and an other-category hint are shown when nothing matches exactly.
- **Speed:** rule-based searches 0.1–0.2 s (brand pre-filter, regex warm-up at start-up).
- **Evaluation:** 3,072 MiroFish shopper queries, see `evaluation/mirofish_v3/full_kaggle/REPORT.md`
  and `scripts/shopper_evaluation_v3/`.
- Paper figures: `paper/`.

**Shirts and T-shirts (added 2026-11-05).** The app now searches 19,834 shirt photos and
119,363 verified T-shirt photos (158,000 T-shirt listings) together. Each product has a
`category` (`shirt` or `tshirt`). A request that says "shirt" searches shirts only; "T-shirt",
"tee" or "tshirt" searches T-shirts only; a request naming neither searches both. The
"Shirt or T-shirt" filter does the same from the UI. T-shirts add `neckline` (crew, v_neck,
scoop, mock_neck, boat), `three_quarter` sleeves, `color_label`/`color_type` (plain only when no
other colour is on the shirt) and the designs text_print, small_logo, all_over_print, tie_dye,
raglan and ringer. T-shirt files: `data/tshirts_catalog.parquet`, `data/tshirt_size_options.parquet`,
`data/tshirt_product_details.parquet` (built by `python scripts/build_tshirt_catalog.py`; report in
`data/reports/tshirt_catalog_build.json`). The shirt files are unchanged. T-shirt prices are the
2023 listing price (56,316 listings) or a labelled store-median estimate. Pre-change code is kept in
`_reserved_leftovers/docs/history/pre_tshirt_code/`. Tests: `tests/test_tshirts.py`.


Search a 50,224-product shirt catalog using natural language and optional filters.
The app translates required constraints into validated SQL, runs DuckDB over
Parquet, and ranks matches. Office and comfort wording are ranking preferences.
Results show one card per image URL, with recorded size/listing choices in the
details dialog. The 50,224 underlying listings are retained across 31,793 image
groups so size-specific evidence and prices are not lost.

## Start the app

Double-click **start.bat**, then use http://127.0.0.1:8010/.
Keep the server window open. An already-running server is reused.
The private `.env` holds API settings; `.env.example` is the public template.
See [QUERY_APP.md](QUERY_APP.md) for configuration, query rules and limitations.

## Folder guide

| Location | Contents |
|---|---|
| Root Python files | Live API, SQL generation/validation, ranking, startup and current maintenance modules |
| `web/` | Website HTML, JavaScript and CSS |
| `data/shirts_master.parquet` | Current enriched catalog |
| `data/product_details.parquet` | Original listing details and images |
| `data/models/` | Saved price-estimation model |
| `data/reports/` | Color/pattern, size/brand and sleeve enrichment summaries |
| `data/intermediate/` | Earlier build datasets, historical CSV exports and screening evidence |
| `data/exports/` | Fresh CSV exports, created when current maintenance scripts run |
| `data/backups/` | Recovery copies from before catalog enrichment |
| `scripts/check_live.py` | Optional real-provider smoke check |
| `scripts/legacy/` | Original numbered dataset-building scripts |
| `scripts/garment_verification/` | Dima806 Kaggle notebook, upload ZIP, varied sample and resume tools |
| `tests/` | Automated API, SQL, enrichment and ranking checks |
| `docs/srs/` | SRS Word/PDF, diagrams and generation sources |
| `docs/templates/` | Original college document template |
| `docs/verification/` | Verification notes and recorded live searches |
| `docs/history/` | Earlier plans, handoff and folder guide |
| `docs/Shirt_Recommendation_Project_Team_Guide.docx` | Project walkthrough document |
| `ppt/` | Current presentation, original template and recovery backups |
| `.vendor/` | Local runtime dependency, retained for the app |

## Development and maintenance

Run commands from this folder:

```powershell
python launch.py
python -m unittest discover -s tests -v
python scripts/check_live.py
```

Current maintenance modules are `merge_vision.py`, `enrich_sleeves.py`, and
`product_enrichment.py`. They preserve backups before applying catalog changes.
Sleeve/size enrichment reads original evidence from the parent project's `data/`.
Kaggle scripts and source archives are also outside this app folder. Copying this
folder alone does not include all rebuild inputs.

Legacy jobs write older build outputs into `data/intermediate/`. Do not replace
the enriched live master with these outputs without the later enrichment stages.
`data/intermediate/shirts_master.csv` is historical and may differ from the current
Parquet. The app always reads the live Parquet files listed above.

## Limits

Color and pattern predictions can be wrong. Sizes are recorded listing mentions,
not live stock. Prices are historical or labeled estimates. Missing attributes
remain unknown; requested filters are not silently relaxed.

The 2026-10-14 cleanup removed generated caches and empty placeholders and grouped
files by purpose. Data, API settings, SRS and presentation contents were preserved.
[Cleanup manifest](docs/cleanup_manifest.json) records moves and removed folders.
# Active compact shirt catalog

The app now uses `data/shirts_catalog.parquet`: 19,834 shirt-candidate records,
one per image URL. `data/shirt_size_options.parquet` separately retains recorded
size/listing IDs, prices and other listing-specific fields. Filtering operates
on these options before one card per photo is selected, so size and price cannot
be matched from different options.

**`data/shirts_master.parquet` is preserved unchanged** with all 50,224 original
listings. Uncertain and non-shirt classifier results remain in the source result
archive; they are not part of the active compact catalog. Rebuild the compact
files with `python scripts/build_compact_catalog.py`, which checks source ID/data
alignment and the original master's hash before and after writing new files.

Click a product photo to open `/product/<parent_asin>` in a new tab. Its recorded
size buttons load the associated listing's information and price while retaining
the same primary photo. Missing sizes are shown as unavailable, never invented.
These image groups and size mentions are historical evidence, not confirmed
live Amazon variant families or stock. The classification remains model output.

