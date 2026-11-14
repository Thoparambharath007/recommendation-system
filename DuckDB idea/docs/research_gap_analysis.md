# Base-paper gaps and supported project contributions

Reviewed: 2026-10-31. Scope: comparison with Roy, Kumar and Kumar, *Metadata and Review-Based Hybrid Apparel Recommendation System Using Cascaded Large Language Models*, IEEE Access 2024, DOI 10.1109/ACCESS.2024.3462793. Differences from this paper do not establish novelty across the research literature.

## Recommended research position

Present SmartShirts as a constraint-aware apparel retrieval and recommendation system that combines offline image-derived catalog enrichment, validated natural-language-to-SQL queries, provenance-aware attributes and prices, and listing-consistent result grouping.

The strongest contribution is the separation of mandatory product constraints from soft ranking preferences. Do not present the project as a new CLIP model, a new transformer architecture, or an experimentally superior replacement for CasT5RoBERT.

## What the base paper actually implements

- Section III-A and Algorithm 1, PDF pages 6–7: TF-IDF similarity over brand, category, size and color; top-100 initial candidate selection; expansion using also-bought/also-viewed links; cascaded description/review embeddings; Flair sentiment; weighted recommendation scores.
- Sections III-B and IV: CasT5RoBERT cascades sentence-t5-xl and all-distilroberta-v1. The experiments use Amazon Reviews 2018, not this project's Amazon Reviews 2023 lineage.
- Section IV-A, PDF pages 10–11: 793,872 reviews after initial filtering, reduced to 221,167 reviews after cleaning, null removal and verified-review filtering. These are review counts, not unique-product counts.
- Tables 5–7, PDF pages 13–14: illustrative outputs for three test inputs.
- Discussion, PDF pages 16–17: 94.76% is the mean embedding cosine similarity of the top five results for test input 1. It is not 94.76% independently measured recommendation accuracy.
- Conclusion, PDF pages 17–18: larger-scale processing and multimodal recommendation are identified as future directions.

The paper already uses metadata, reviews, user preferences and natural-language custom phrases. These alone are not new contributions of our project.

## Gaps and implemented differences

| Gap relative to the base paper | Project mechanism | Evidence and claim boundary |
|---|---|---|
| Attribute similarity does not ensure all requested attributes are satisfied. Table 5 requests Large but includes a Small-only listing; Table 7 requests White but includes Red. | Validated SQL predicates, exact size/color tokens, backend-selected filters, and independent repair of supported explicit constraints. Empty matches stay empty. | `request_guard.py`, `query_engine.py`, `app.py`, request/filter tests. Claim enforcement for supported query forms and recorded attributes; do not claim perfect language understanding or correct real-world labels. |
| The reported method uses textual metadata and reviews, without an implemented image-based attribute-verification stage. | Offline garment classification and imported visual color/pattern evidence; dominant-color filtering requires a unique largest palette share of at least 0.5. | `catalog_quality.py`, `merge_vision.py`, garment-verification scripts and reports. This is image-enriched catalog retrieval, not user-uploaded image search or learned image-text fusion ranking. |
| The recommendation algorithm does not specify numerical budget filtering or price completion with provenance. | Historical prices and ML estimates support numerical INR constraints and explicit price ordering; `price_source` distinguishes the two. | `scripts/legacy/03b_price_estimator_v2.py`, `query_engine.py`. Budget compliance is relative to stored prices, including estimates, not a guarantee about live retail prices. |
| Brand/category/size/color and a custom phrase are separate inputs; a database query compiler with independent safety/semantic checks is not described. | One natural-language request becomes restricted SQL; AST validation, table/column/function restrictions, configuration locking and execution limits protect retrieval. | `llm_sql.py`, `request_guard.py`, `query_engine.py`, `app.py`. An engineering contribution requiring evaluation; not a claim to have invented text-to-SQL. |
| The weighted framework does not describe an explicit mandatory-constraint versus soft-preference policy. | Color, size, material, price and selected filters restrict eligibility; office/comfort evidence orders eligible results. Explicit sort requests take priority. | `query_engine.py`, `query_relevance.py`, preference tests. Office and comfort are heuristic listing signals, not measured comfort or user personalization. |
| Algorithm 1 groups by product ID, without a documented mechanism for shared-photo listings whose size and price evidence differ. | A compact image-group catalog retains separate listing options. Filters apply to the same listing before grouping, ranking and limiting cards. | `scripts/build_compact_catalog.py`, `query_engine.py`, `tests/test_compact_catalog.py`. A shared URL does not prove a unique physical product or a confirmed Amazon variant family. |
| Removing all null-valued records may restrict coverage; the reported method does not describe field-level uncertainty and estimate provenance as a retrieval policy. | Unknown attributes remain unknown; source/evidence fields are retained, estimates are labeled, uncertain classifications are partitioned, and the original master remains preserved. | Enrichment code, reports and compact-catalog builder. The active catalog excludes uncertain garment candidates; do not claim every incomplete record stays searchable. |

## Current dataset facts: verify the version in the manuscript

Direct Parquet inspection confirmed:

| Artifact | Count | Interpretation |
|---|---:|---|
| `data/shirts_master.parquet` | 50,224 | Preserved earlier listing master |
| `data/shirts_catalog.parquet` | 19,834 | Active records grouped by primary image URL |
| `data/shirt_size_options.parquet` | 32,987 | Listing options associated with active image groups |
| Active catalog representative rows with `exact-metadata` price | 3,972 | Historical metadata prices |
| Active catalog representative rows with `estimated-ml` price | 15,862 | Model-estimated prices |
| Active catalog records without recorded size labels | 16,343 | Missing evidence, not proof sizes do not exist |

Price-source counts above describe catalog representative rows, not all listing options. Do not substitute them for option-level counts.

`data/reports/garment_v2_import_audit.json` records 32,987 shirt-candidate listings, 16,024 uncertain listings, 1,210 non-shirt-candidate listings and three failed downloads across the 50,224-row master. Candidate classifications are not ground truth. Status-specific unique-URL counts overlap when titles differ.

The project has multiple model stages: earlier CLIP screening, saved visual color/pattern enrichment, and later Dima806 ViT garment screening. The current compact catalog is built from the later garment result archive. Do not attribute every visual result to CLIP or describe later T-shirt experiments as the active shirt-catalog pipeline.

## Contributions worth leading with

1. A retrieval architecture that enforces supported explicit constraints independently of LLM-generated SQL and separates these constraints from soft preference ranking.
2. A catalog construction and query pipeline that combines visual garment/color/pattern evidence with metadata, evidence sources and uncertainty handling.
3. Listing-consistent image grouping that preserves size and price associations while reducing duplicate result cards.

Price completion and transparent ranking are useful supporting contributions. Web pages, dropdowns, use of DuckDB/Parquet, pretrained CLIP and a hosted LLM are implementation choices rather than independently established research novelties.

## Evidence still required for a research paper

The current test suite ran successfully: `python -m unittest discover -s tests -v`, 59 tests, OK. Tests cover defined behavior; they do not establish ranking relevance or outperforming the base paper.

Recommended evaluation:

- Build a held-out query set with single and combined constraints, negation, alternatives, ambiguous requests, missing attributes and genuine no-match cases. Have independent annotators label requirements and relevance.
- Report all-constraint satisfaction@k and individual constraint violation rates. Separately audit labels against images and source listings: SQL compliance alone cannot establish visual correctness.
- Report judged Precision@k, Recall@k where exhaustive ground truth is feasible, and nDCG@k for graded relevance. Include no-result correctness rather than rewarding empty answers for everything.
- Compare TF-IDF retrieval, a faithfully reproduced base-paper-style baseline where feasible, LLM SQL without independent repair, and the full pipeline. Clearly name approximations instead of calling them the original paper.
- Ablate the request guard, visual enrichment/dominance rules, soft preference ranking, price provenance and listing grouping.
- Use a manually labeled image sample for garment precision/recall, abstention coverage, color and pattern quality; evaluate uncertainty as well as confident predictions.
- Evaluate estimated prices on unseen product/image groups, with preprocessing fitted only on training data. Report MAE and interval coverage on a separate test set. The existing out-of-fold residual quantile is not proof of an independently validated conformal coverage guarantee.
- Measure end-to-end latency including the LLM, local query latency, token usage, memory and SQL rejection rates on reported hardware. Do not infer efficiency gains merely from using DuckDB.

## Claims to avoid

- Better recommendation accuracy than the base paper without a shared evaluation.
- Comparing its 94.76% cosine score with our precision, test pass rate or constraint satisfaction percentage.
- Fully verified shirts, perfect visual extraction, live prices/stock or personalized sizing.
- Learned user personalization, collaborative filtering, or cascaded review-embedding ranking in the current live search path.
- Counting 221,167 base-paper reviews against 50,224 project listings as evidence of scale superiority.
- Claiming field-wide novelty without a separate related-work search.

## Suggested title and gap statement

Title: **Constraint-Aware Apparel Recommendation Using Visual Catalog Enrichment and Validated Natural-Language-to-SQL Retrieval**

Gap statement: The base system prioritizes similarity between user preferences and product metadata/reviews, but its reported outputs illustrate that high similarity can coexist with violations of requested product attributes. We investigate an alternative architecture that separates mandatory catalog constraints from soft ranking preferences, incorporates image-derived catalog evidence, and preserves listing-level size and price associations during grouped retrieval. Its effectiveness should be evaluated through constraint compliance, independently judged relevance, data quality and operational cost.
