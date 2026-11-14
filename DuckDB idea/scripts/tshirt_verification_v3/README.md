# T-shirt verification v3: garment type + sleeve length

What it does, for every unique photo in `tshirts_input.parquet` (232,680 listings, 171,068 unique image URLs):

1. **Is it a T-shirt?** Marqo FashionSigLIP (a CLIP-style fashion model) compares the photo with
   two independent sets of descriptions for 12 garment types (T-shirt, polo, Henley, shirt, sweatshirt,
   sweater, hoodie, jacket, blazer, tank, bodysuit, other). Both sets must agree with a margin, and
   T-shirt vs sweatshirt/sweater must be clearly separated; otherwise the listing is `uncertain`.
2. **Half or full sleeve?** The same image embedding is compared with sleeve descriptions
   (half, full, three-quarter, sleeveless). Both description sets must agree with a margin.
   The title is then cross-checked:
   - image and title agree, or title says nothing -> image value
   - image unsure, title states a sleeve -> title value (`sleeve_source = title_only`)
   - image and title disagree -> `unknown` (never guessed)
   - sleeveless evidence on a "T-shirt" -> moved to `uncertain` (probably a tank top)

The model runs once per unique URL; all `parent_asin` listings sharing that photo are kept.

## How to run (Kaggle)

1. Create a notebook, File -> Import notebook -> `Kaggle_Verify_Tshirts_v3.ipynb`.
2. Add Input -> upload `tshirt_verification_v3.zip` as a dataset.
3. Settings: Accelerator **GPU T4 x2**, Internet **On**.
4. Save Version -> **Save & Run All (Commit)**. It keeps running with the browser closed (12 h limit).
5. When done, download `tshirt_verification_v3_results_backup.zip` from the version's Output tab.

Resume after an interruption: attach the backup ZIP too, set `RESTORE_ZIP` to its path,
`RUN_SAMPLE = False`, and commit again. Changing prompts or thresholds needs a new output folder.

## Outputs (`tshirt_verification_results_v3/`)

- `tshirt_candidates.parquet` - T-shirts kept (with `sleeve_length`, `sleeve_source`)
- `tshirts_half_sleeve.parquet`, `tshirts_full_sleeve.parquet`, `tshirts_other_or_unknown_sleeve.parquet`
- `non_tshirt_candidates.parquet` - other garments (polos, sweatshirts, ...)
- `uncertain.parquet` - ambiguous, conflicting, download-failed or missing-image listings
- `garment_verification.parquet` - every listing with all evidence
- `image_attributes.parquet`, `listing_image_map.parquet`, `embeddings/`, `checkpoint.sqlite`,
  `summary.json`, `review.html` (400 preview images with labels)

## Changes from v2

- Sleeve length added (v2 only did garment type).
- Downloads of the next batch overlap with GPU inference; 32 download workers by default.
- Sample smoke test writes to its own folder; backup ZIP is written even if the run errors.

## Limits

Scores are relative similarities, not accuracy. No accuracy has been measured on labeled data yet.
After the run, hand-check a small random sample of each output group (especially long-sleeve
T-shirts vs sweatshirts and the sleeve labels) before using the results in the app.
Missing images and download failures are never treated as non-T-shirts.
