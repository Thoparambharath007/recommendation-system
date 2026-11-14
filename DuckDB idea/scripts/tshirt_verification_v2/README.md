# T-shirt verification v2 — stage 1 only

Upload tshirt_verification_v2.zip as a Kaggle input and import
Kaggle_Verify_Tshirts.ipynb. Enable Internet and T4 x2. Run the setup, test and
sample-rescore cells. Then set RUN_FULL_VERIFICATION=True in the full-run cell.
Do not run the old v1 full attribute notebook for this task.

This version verifies garment type only. SegFormer, color extraction and attribute
inference are not imported, downloaded or executed. Color, pattern, graphic,
sleeve and neckline extraction remain a separate later stage requiring correction.

## Changes

- The same pinned FashionSigLIP image encoder is reused.
- Two equally populated prompt banks explicitly include short- and long-sleeve
  T-shirts. Both must agree with enough cosine margin; otherwise the image is uncertain.
- A stronger ambiguity gate covers T-shirts, sweatshirts and sweaters.
- Listing-title contradictions become uncertain. Titles never force acceptance.
  For example, an image predicted sweatshirt with a title saying long-sleeve
  T-shirt is retained as uncertain rather than silently rejected.
- The two banks are two prompt sets for ONE model, not independent vision models.
  Agreement and thresholds are heuristics, not measured correctness probabilities.
- The existing sample's 160 original-image embeddings are bundled and rescored;
  its images need no download or re-encoding. New images are encoded once per URL.
- Sample results and full results share compatible checkpoints within v2.

## Output files

- garment_verification.parquet: all listing IDs, raw image decision and final
  listing decision (after title-conflict checks), with margins and evidence.
- tshirt_candidates.parquet: supported T-shirt candidates only.
- non_tshirt_candidates.parquet: alternative garment candidates without explicit
  title conflict.
- uncertain.parquet: ambiguous, conflicting, failed, missing or pending cases.
- image_attributes.parquet: raw per-image classification evidence (legacy filename).
- tshirt_attributes.parquet: alias of complete listing verification (legacy filename;
  it does not contain newly extracted colors or patterns).
- listing_image_map.parquet: complete ID/image mapping.
- checkpoint.sqlite, embeddings/, run_config.json, summary.json and review.html.

Identical photo URLs can map to several product IDs. All IDs are preserved and
title conflicts are evaluated per listing. No original Parquet or old backup is
modified. Missing images and download failures are never classified as non-shirts.

## Resume

Download tshirt_verification_v2_results_backup.zip after the process stops. In a
new session, attach the v2 input ZIP and this results ZIP. Set RESTORE_ZIP to its
Kaggle input path and run the restore cell before processing. Skip the sample cell
when resuming a full run. Use the same code and inference settings. Batch size can
be lowered if GPU memory is insufficient; model/threshold changes require a new
output directory. v1 SQLite checkpoints cannot be restored into v2.

The included cached embeddings have model/revision/preprocessing identity and a
checksum. These are rescored with the new prompts, not copied as old decisions.
Cached sample speed must not be used to estimate a full run that encodes images.
The full run prints its own throughput and ETA. No fixed runtime is promised.

## Limits

The code routes doubtful results conservatively; it cannot guarantee accurate
classification. It has not been fine-tuned on manually labeled examples. A
comparison on the existing sample measures decision changes, not accuracy gains.
Review a small set of disputed cases rather than labeling the entire catalog.
Do not automatically delete uncertain or non-target source rows.
