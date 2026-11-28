# Men's topwear metadata preparation

This offline job streams the original Amazon 2023 clothing metadata and creates
eight separate Parquet files: T-shirts, polos, Henleys, hoodies, sweatshirts,
sweaters, jackets, and blazers. It does not change the working website or the
existing shirt catalog.

Run from `REAL SYSTEM`:

```powershell
python -u "DuckDB idea/scripts/topwear_preparation/prepare_topwear.py" `
  --source "C:/Users/thopa/OneDrive/Desktop/project/REAL SYSTEM/datasets/meta_Clothing_Shoes_and_Jewelry.jsonl.gz" `
  --output "DuckDB idea/data/mens_topwear/NEW_RUN_DIRECTORY"
```

Use a new output directory for each run. If the job stops, `INCOMPLETE.json`
marks partial results. A successful job writes `summary.json` and example
classifications. Original metadata remains in `source_metadata_json`; common
fields are also available as typed columns or JSON strings. Empty categories
still receive readable, schema-compatible Parquet files.

## Classification policy

- Title evidence: 8 points per category; leaf category: 6; full category path:
  3; selected garment/style detail fields: 4; features and description: 1 each.
- Scores count textual evidence. They are not probabilities or measured accuracy.
- A candidate needs primary-field support and at least 6 points. A runner-up
  with at least 6 points and less than a 4-point gap causes quarantine.
- Specific title/category terms resolve Henley versus T-shirt, polo versus
  T-shirt, hoodie versus sweatshirt, and blazer versus jacket where they occur
  within the same source field. Cross-field disagreements can remain uncertain.
- Explicit men's evidence comes from title, category, or department metadata.
  Adult unisex records are retained with `gender_scope=unisex`. Missing or
  conflicting gender evidence is quarantined. Clear women-only, children/youth,
  and out-of-scope titles are excluded.
- Incidental title styling phrases such as "shirt to wear under a blazer" do
  not classify the item as that mentioned blazer.
- Usage tags (sportswear, office_wear, gym_wear, summer_wear) are overlapping
  textual hints with evidence, not guaranteed suitability. No garment is forced
  to have one of these tags.
- Categories are text candidates, not vision-verified garments. Unknown colors,
  patterns, sizes, prices, and stock are not fabricated by this job.
- Duplicate source IDs are skipped and counted. Different IDs sharing an image
  are preserved, including size/listing variants. Unique URL counts are reported
  for planning a later GPU pass; these are not unique physical-product counts.
- No-image records are retained and counted. They cannot enter an image-model
  job until usable imagery is available.

`record_index.sqlite` is a disk-backed duplicate-ID/index table. It keeps the
streaming process from loading the whole dataset into RAM.

After the job exits, run the scope review, then validate the files and export
`category_counts.csv`:

```powershell
python "DuckDB idea/scripts/topwear_preparation/refine_scope.py" "DuckDB idea/data/mens_topwear/NEW_RUN_DIRECTORY"
python "DuckDB idea/scripts/topwear_preparation/verify_outputs.py" "DuckDB idea/data/mens_topwear/NEW_RUN_DIRECTORY"
```

The scope review quarantines explicit excluded subtypes such as sweater vests,
tank tops and nightshirts; incompatible leaf categories such as hats and shoes;
and generic pullovers without primary sweater evidence. Every exported product
ID is preserved, with redirected records moved to the uncertainty file. The
initial summary and the refinement reasons are kept for comparison. It is not
safe to use files while `SCOPE_REVIEW_IN_PROGRESS.json` exists.

The integrity report checks exported IDs, schemas, category consistency, and a
sample of preserved source records. It does not measure classification accuracy.

Run targeted checks:

```powershell
python -m unittest discover -s "DuckDB idea/scripts/topwear_preparation" -p "test_*.py" -v
```
