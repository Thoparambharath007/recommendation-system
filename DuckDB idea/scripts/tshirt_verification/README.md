# Kaggle T-shirt segregation and attributes — v1.0.0

Upload `tshirt_kaggle_v1.zip` as a Kaggle input dataset. Import the separate
`Kaggle_Start.ipynb` notebook. Enable Internet and GPU T4 x2.

The package contains the complete slim T-shirt input, a diverse 160-image sample,
code and tests. No need to upload the old 50k shirt dataset.

Run setup, hardware/test, optional-restore, sample and summary cells in order.
Then set `RUN_FULL_DATASET = True` in the full-dataset cell and run that cell.
The sample's completed images are reused. Run the backup cell after processing
stops; download `tshirt_results_backup.zip` and save the Kaggle output.

For a new Kaggle session, attach the same code/input ZIP and the results backup.
Set RESTORE_ZIP to the attached backup path in the restore cell, run it before any
processing, and run the full-dataset cell again. Restoring retains completed work.
There is no need to rerun the sample. Leave code and inference settings unchanged.
Lowering batch size after CUDA OOM is compatible with the checkpoint.

## Outputs

- `tshirt_attributes.parquet`: every input listing, with parent_asin, image URL,
  category result, colors, pattern, graphics, sleeve length, neckline and evidence.
- `image_attributes.parquet`: one row per completed unique URL.
- `tshirt_candidates.parquet`: supported T-shirt candidates, including those whose
  garment classification passed but mask failed (check attribute status).
- `non_tshirt_candidates.parquet`: confident alternative garment predictions.
- `uncertain.parquet`: ambiguous type, multiple regions, pending or missing images.
- `listing_image_map.parquet`: all product-to-image relationships.
- `checkpoint.sqlite`, `embeddings/`, `masks/`, `summary.json`, and `run_config.json`.
- `review.html` with `previews/`: open together after extraction; images are local.

All output labels are automated candidates. The script does not erase source rows.
The slim upload retains IDs, titles, brand/store, gender and image URL; the full
original metadata remains in the local text-candidate Parquet and can be joined
back using parent_asin. Photo deduplication does not prove product identity.

## What this version actually runs

1. Pinned Marqo FashionSigLIP classifies the original image against garment prompts.
2. Pinned SegFormer finds upper-clothes pixels for supported T-shirt candidates.
3. CIEDE2000 palette matching extracts color shares only inside accepted masks.
4. FashionSigLIP encodes the masked crop and scores pattern, graphics, sleeves,
   and neckline separately. Embeddings are saved for later rescoring.
5. A coordinator commits each batch to SQLite and exports joined Parquet files.

It uses two GPU workers with batch size 8 each by default. It does not run
Grounding DINO/SAM in this first package; suspicious masks stay flagged rather
than forcing a slow automatic fallback over 171k images. SegFormer can struggle
with folded or standalone products. Mask gates are heuristics, not guarantees.

Color names retain distinct maroon/red and gold/yellow entries. A photograph
cannot reliably establish metallic fabric. `color_candidates` retains all matched
palette shares; `color` includes shares >=5% by default. Small graphics may be
below that threshold. Neither the finite palette nor photos capture every shade
perfectly. Never use the green preview overlay as input for color extraction.

Raw cosine margins are used for uncertainty. Defaults are provisional and are not
calibrated accuracy probabilities. Attributes can still be wrong when a gate
passes. Hidden sleeves/necklines may remain unknown. Fabric composition, sizes,
comfort and live availability are not guessed from images.

The sample is selected using title hints and deterministic URL ordering. Those
hints are not ground truth. Use it to inspect examples and measure integrated
runtime. Do not use the previous classification-only speed to predict this run.

## CLI

```bash
python run_tshirts.py --input tshirts_input.parquet --output-dir /kaggle/working/tshirt_results_v1 --devices 0,1
```

`--limit-images 0` means all remaining unique URLs; positive values limit new work.
`--retry-failed` retries download failures. Normal resume skips recorded outcomes.
On inference errors, completed batches remain saved, uncommitted images remain
pending, and partial exports are written before the process exits with an error.
Save a backup before ending a Kaggle session. A forced runtime termination cannot
execute the final export, but committed SQLite work can still be resumed.

Local validation is recorded in VALIDATION.json. GPU throughput and accuracy must
be measured on Kaggle; CPU unit tests cannot establish those properties.
