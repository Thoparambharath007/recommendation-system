# T-shirt verification and attribute extraction: Kaggle design

Status: an initial runnable implementation is now in scripts/tshirt_verification.
Its README documents the shipped scope: fast SegFormer masking, conservative
mask failures, and whole-configuration checkpoint compatibility. Heavy fallback
and selective stage invalidation below remain future design work. GPU validation
is pending; local CPU integration and unit checks are recorded in VALIDATION.json.

## Goal and input

Enrich the existing T-shirt candidates with image evidence for garment type,
colors, pattern, sleeve length and neckline. Preserve listing metadata and
parent_asin relationships. Never overwrite the original shirt catalog.

Input: data/mens_topwear/text_candidates_20261016/tshirts.parquet.
The recorded inventory contains 232,680 listing rows, 171,068 distinct nonempty
image URLs, and 2,387 rows without an image URL. Counts must be recomputed when
preparing a package. These are text candidates, not verified T-shirts.

## Processing flow

1. Prepare an image manifest and a listing-to-image mapping on the CPU.
2. Download each distinct URL once per run, with bounded concurrency and retries.
3. Encode images in batches with FashionSigLIP; compare against all garment classes.
4. For T-shirt candidates, obtain an upper-garment mask and check its plausibility.
5. Extract color shares from original RGB pixels inside the accepted mask.
6. Encode the garment crop and score separate pattern, sleeve and neckline prompts.
7. Save each stage's evidence and status, then join image results to listing rows.

Each GPU runs an independent worker processing different image batches. Each
worker has its own model instances; workers must not concurrently update SQLite.
A coordinator commits completed results transactionally and writes summaries.

## Models and reuse

Reuse the existing native OpenCLIP loading approach for
Marqo/marqo-fashionSigLIP, initially pinned to the existing classifier revision
c56244cc94f92419e8369fa71efdaf403b124ce8. Cache normalized embeddings and prompt
definitions. Compute new text similarities without repeating image encoding.
Original-image embeddings serve garment classification; garment-crop embeddings
serve attributes. These are separate encodings, not one universal image pass.

The existing mattmdjaga/segformer_b2_clothes model is the initial fast masking
candidate. Its upper-clothes output is not inherently T-shirt-specific and may
fail on folded or standalone products. Its suitability must be measured on the
sample, including white garments and products without a person.

Use the existing Grounding DINO and SAM approach only as an explicitly selected
fallback for suspicious masks. Do not automatically run the heavy fallback across
the entire dataset. Record fallback rate and throughput before enabling it at
scale. Pin all resolved model revisions in the package manifest.

FashionSigLIP's garment-attribute prompts are a proposed baseline, not proven
attribute classifiers. Attribute-level evaluation determines whether any output
can be accepted automatically. A strong garment-type score cannot certify color,
pattern, sleeve or neckline accuracy.

## Attribute definitions

| Field | Proposed values or representation | Evidence |
| --- | --- | --- |
| garment_type | tshirt, polo, henley, shirt, hoodie, sweatshirt, sweater, jacket, blazer, tank, bodysuit, other | Full-image embedding and metadata separately |
| colors | List of named colors with pixel shares | Accepted garment mask and original image pixels |
| dominant_color | Largest accepted color component, plus share | Same mask |
| pattern | plain, striped, checked, camouflage, floral, tie_dye, color_block, other, unknown | Garment crop; retain alternative scores |
| graphic_present | yes, no, unknown | Separate from pattern; graphics and stripes can coexist |
| sleeve_length | short, elbow, three_quarter, long, sleeveless, unknown | Crop and explicit metadata evidence |
| neckline | crew, v_neck, scoop, boat, mock_neck, other, unknown | Visible garment neckline and metadata evidence |

Rolled sleeves do not prove the underlying sleeve length. Hidden necklines,
folded garments and cropped sleeves may require unknown. A collar or short
button opening can indicate a polo or Henley rather than a T-shirt.

Keep maroon, red, gold and yellow distinct. Store color evidence and representative
RGB/Lab values rather than merging shades into broad families. Metallic gold vs
yellow is not reliably determined by pixel hue alone; ambiguous cases remain
uncertain. Shadows and highlights are not automatically separate garment colors.
The minimum color share is configurable and recorded: a threshold cannot promise
to recover every tiny logo or accent. Do not claim all visible colors are captured.

## Quality gates

Mask diagnostics include selected area, fragmentation, boundary contact, number
of substantial garment regions, and inclusion of skin/lower-clothes predictions.
No single area threshold proves mask correctness. Do not fill large mask holes
blindly or label every unmasked white region as background.

Store top candidates, margins and raw similarities per semantic attribute.
Prompt softmax values are relative scores, not calibrated correctness probabilities.
Do not inherit the old garment classifier's 0.85 threshold without evaluation.
Preserve metadata-versus-vision disagreement explicitly instead of silently choosing
one. Missing images and failed downloads are not evidence of a non-T-shirt.

Image statuses: supported_candidate, uncertain_type, non_target_candidate,
download_failed, mask_failed, multiple_garments, pending. Attribute statuses are
independent: available, uncertain, unknown, not_attempted. A failed mask must not
erase usable garment-type evidence or metadata.

## Metadata-only fields

Read brand, stated sizes, fabric, fit, price, ratings and care instructions from
listing metadata, with source evidence. Unknown values stay unknown. Do not use
images to invent composition, size availability or comfort. Usage tags are
text-supported suggestions. Review sentiment is a later, separate task. Historical
data cannot establish current stock, shipping or return terms.

## Storage and resumability

Outputs go into a new results directory:

- image_attributes.parquet: one result per image key, including evidence/status.
- tshirt_attributes.parquet: one joined record per source listing, preserving IDs.
- listing_image_map.parquet: complete source ID-to-image relationships.
- embeddings/: compact arrays indexed by image key and encoder/crop identity.
- masks/: compressed masks for processed images; original dimensions recorded.
- checkpoint.sqlite: per-stage state and transactional progress.
- run_config.json, summary.json, review.html and bounded preview images.

Key URLs by SHA-256 of the trimmed URL; do not strip URL parameters indiscriminately.
Matching image URLs identify shared photos, not proven identical products. Missing
URLs remain in the listing export with missing-image status. Store downloaded-byte
hashes where available to identify exact duplicate image content across URLs.

Checkpoint compatibility includes model revision, preprocessing, prompt-set hash,
mask settings and color vocabulary. Changing one stage invalidates that stage and
its downstream results, while preserving compatible upstream artifacts. A new
configuration must never silently reuse incompatible predictions.

Do not retain all original full-resolution downloads by default: use a bounded
cache, with optional retention and a disk-space check. Crop embeddings, masks and
outputs are persisted; recreating crops after cache eviction may require download.
Back up checkpoints only after workers stop or through SQLite's backup API.
Exports use temporary files and atomic replacement. Export interrupted runs with
pending rows explicitly marked; never report incomplete work as complete.

## Kaggle notebook and package

Proposed scripts/tshirt_verification/ layout:

- prepare_package.py: create slim upload input, source mapping and sample manifest.
- tshirt_core.py: schemas, prompts, stage identity and evidence decisions.
- vision_pipeline.py: batching, encoders, segmentation and optional fallback.
- run_tshirts.py: download orchestration, two-GPU workers and checkpoint/export CLI.
- metadata_features.py: explicit metadata extraction with provenance.
- review_tools.py: local relative preview links and diagnostic summaries.
- Kaggle_Start.ipynb, requirements-kaggle.txt, README.md and tests/.

Notebook cells: resolve one code/input version; check GPU and dependencies;
run/resume sample; display speed, errors and example masks; run/resume full input;
export and download backup. Full mode is explicit, not triggered during setup.
Input discovery must handle bundled/direct copies deterministically and verify
matching content, rather than assert there can only be one matching filename.

## Validation and launch criteria

Use one reproducible diverse sample with short/long sleeves, crew/V necks, plain
and printed garments, light/dark colors, folded/model-worn images and likely
non-T-shirt contaminants. Sample strata come from metadata and are sampling hints,
not ground-truth labels. The sample consumes actual manifest images and its
compatible checkpoints carry forward to the full run.

CPU tests cover ID preservation, URL deduplication, partial exports, retry state,
stage invalidation and synthetic color-mask contamination. GPU checks cover native
model loading, output shapes, memory use, masked previews and end-to-end resume.
Measure attribute quality on independently checked examples. Report failures and
unknown rates rather than requiring the user to inspect every product.

Measure download, classification, segmentation, crop encoding and export time
separately. Project total runtime from integrated end-to-end throughput and the
observed fallback rate. Previous shirt classification speeds are not estimates for
this full attribute pipeline. No fixed GPU-hour promise before this measurement.

## Scope boundary

This package prepares T-shirt evidence only. It does not overwrite existing data,
delete uncertain listings, integrate new categories into the live app, fine-tune
models, or implement review sentiment. Those changes require their own subsequent
work after results exist.
