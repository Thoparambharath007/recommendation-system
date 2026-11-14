"""Build the T-shirt catalog in the same compact shape as the shirt catalog.

Inputs (never modified):
  scripts/tshirt_attributes/tshirts_with_features.parquet   verified T-shirts + image features
  scripts/tshirt_integration/tshirt_source_metadata.parquet  original Amazon 2023 listing fields
Outputs:
  data/tshirts_catalog.parquet        one record per T-shirt photo (like data/shirts_catalog.parquet)
  data/tshirt_size_options.parquet    every listing sharing that photo (like data/shirt_size_options.parquet)
  data/tshirt_product_details.parquet listing features/description/details/images (like data/product_details.parquet)
  data/reports/tshirt_catalog_build.json
The shirt files are not touched.
"""
from pathlib import Path
import json, sys, hashlib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from product_enrichment import extract_sizes, clean_text, json_value, SIZE_NAMES, BASE_SIZES

INR_PER_USD = 83.0
PATTERN = {'plain': 'plain', 'heather': 'plain', 'graphic_print': 'graphic_print', 'tone_on_tone_print': 'graphic_print',
           'text_print': 'text_print', 'small_logo': 'small_logo', 'all_over_print': 'all_over_print',
           'striped': 'horizontal_stripes', 'tie_dye': 'tie_dye', 'camouflage': 'camouflage', 'color_block': 'color_block',
           'raglan_contrast': 'raglan', 'ringer': 'ringer', 'unknown': 'unknown'}
SLEEVE = {'half_sleeve': 'half', 'full_sleeve': 'full', 'three_quarter_sleeve': 'three_quarter'}
FIT = {'regular_fit': 'regular fit', 'relaxed_fit': 'relaxed fit', 'slim_fit': 'slim fit', 'athletic_fit': 'athletic fit',
       'muscle_fit': 'muscle fit', 'oversized': 'oversized', 'longline': 'longline'}
FABRIC = {'cotton': 'cotton', 'polyester': 'polyester', 'spandex': 'spandex', 'rayon': 'rayon', 'modal': 'modal',
          'bamboo': 'bamboo', 'linen': 'linen', 'merino_wool': 'wool'}


def fabric(value):
    parts = [FABRIC[p] for p in str(value or '').split('|') if p in FABRIC]
    return ';'.join(dict.fromkeys(parts)) or None


def build(features, meta):
    if features.parent_asin.duplicated().any() or meta.parent_asin.duplicated().any():
        raise ValueError('Product IDs must be unique')
    missing = set(features.parent_asin) - set(meta.parent_asin)
    if missing: raise ValueError(f'{len(missing)} T-shirts have no source metadata')
    df = features.merge(meta, on='parent_asin', how='left', suffixes=('', '_meta'))
    out = pd.DataFrame({'parent_asin': df.parent_asin, 'title': df.title, 'store': df.store_meta.fillna(df.store),
                        'image_url': df.image_url.str.strip(), 'category': 'tshirt', 'style': 'casual'})
    out['sleeve'] = df.sleeve_length.map(SLEEVE).fillna('unknown')
    out['sleeve_source'] = np.where(out.sleeve.eq('unknown'), 'unresolved', 'tshirt_vision_v3')
    out['sleeve_style'] = df.sleeve_style
    # Colour: pipe list of distinct shirt colours, as in the shirt catalog.
    out['color'] = df.colors.fillna('')
    out['color_main'] = df.color_main.fillna('')
    out['color_all'] = df.colors.fillna('')
    out['color_candidates'] = df.color_candidates
    out['color_label'] = df.color_label
    out['color_type'] = df.color_type
    out['color_source'] = df.color_source
    ok = df.mask_source.isin(['segformer', 'background_removal']) & df.color_type.ne('unknown')
    out['vision_status'] = np.where(ok, 'ok', 'needs_review')
    out['color_status'] = np.where(ok, 'candidate', np.where(df.color_type.eq('unknown'), 'unknown', 'needs_review'))
    out['design'] = df.design
    out['pattern'] = df.design.map(PATTERN).fillna('unknown')
    out['pattern_source'] = 'tshirt_vision_v1'
    out['neckline'] = df.neckline.fillna('unknown')
    out['neckline_source'] = df.neckline_source
    out['pocket'] = df.pocket.map({'yes': 'single', 'no': 'no'}).fillna('unknown')
    out['pocket_source'] = df.pocket_source
    out['fit_type'] = df.fit.map(FIT)
    out['fit_source'] = np.where(out.fit_type.notna(), 'text', '')
    out['fabric'] = df.fabric.map(fabric)
    out['fabric_source'] = np.where(out.fabric.notna(), 'text', '')
    out['pack_size'] = df.pack_size
    out['average_rating'] = pd.to_numeric(df.average_rating, errors='coerce')
    out['rating_number'] = pd.to_numeric(df.rating_number, errors='coerce').fillna(0).astype(int)
    out['review_count'] = pd.NA
    # Price: the 2023 listing price when recorded; otherwise the store's median exact
    # price (global median when the store has fewer than 3), clearly labelled.
    price = pd.to_numeric(df.price, errors='coerce').where(lambda v: v > 0)
    stores = out.store.fillna('').str.strip().str.lower()
    exact = pd.DataFrame({'store': stores, 'price': price}).dropna()
    med = exact.groupby('store').price.agg(['median', 'count'])
    med = med[med['count'] >= 3]['median']
    glob = float(exact.price.median())
    estimate = stores.map(med).fillna(glob)
    out['price_usd'] = price.fillna(estimate).round(2)
    out['price_source'] = np.where(price.notna(), 'exact-metadata', np.where(stores.isin(med.index), 'estimated-store-median', 'estimated-global-median'))
    out['price_inr_est'] = (out.price_usd * INR_PER_USD).round(0)
    # Brand and recorded sizes use the same extraction as the shirt catalog.
    sizes, brands, details_rows = [], [], []
    for row in df.to_dict('records'):
        det = json_value(row.get('source_details'), dict)
        feats = [clean_text(v) for v in json_value(row.get('source_features'), list) if isinstance(v, str)]
        descs = [clean_text(v) for v in json_value(row.get('source_description'), list) if isinstance(v, str)]
        sizes.append(extract_sizes(row['title'], det, feats, descs))
        brand = next((clean_text(v) for k, v in det.items() if k.strip().lower() in ('brand', 'brand name') and isinstance(v, str) and v.strip()), None)
        src = 'details'
        if not brand:
            brand = clean_text(row.get('store_meta') or row.get('store') or ''); src = 'store' if brand else 'unavailable'
        brands.append({'brand': brand, 'brand_source': src})
        urls = json_value(row.get('source_image_urls'), list)
        details_rows.append({'parent_asin': row['parent_asin'], 'features_json': json.dumps(feats, ensure_ascii=False),
                             'description_json': json.dumps(descs, ensure_ascii=False), 'details_json': json.dumps(det, ensure_ascii=False),
                             'image_urls_json': json.dumps([u for u in urls if isinstance(u, str) and u.startswith(('https://', 'http://'))]),
                             'listing_title': row.get('source_title') or '', 'metadata_year': 2023})
    for frame in (pd.DataFrame(sizes), pd.DataFrame(brands)):
        for c in frame: out[c] = frame[c].values
    return out, pd.DataFrame(details_rows)


def compact(listings):
    """One card per photo; all listings sharing that photo become size options."""
    listings = listings.copy()
    listings['_exact'] = listings.price_source.str.startswith('exact')
    listings = listings.sort_values(['_exact', 'rating_number', 'average_rating', 'parent_asin'], ascending=[False, False, False, True])
    products = listings.drop_duplicates('image_url').drop(columns=['_exact']).copy()
    mapping = dict(zip(products.image_url, products.parent_asin))
    listings['catalog_product_id'] = listings.image_url.map(mapping)
    order = {name: i for i, name in enumerate(BASE_SIZES)}
    grouped = listings.groupby('catalog_product_id').sizes.apply(lambda values: '|'.join(sorted(
        {s for v in values.fillna('') for s in v.split('|') if s in SIZE_NAMES}, key=lambda s: (order.get(s.replace(' Tall', ''), 100), s))))
    products['sizes'] = products.parent_asin.map(grouped).fillna('')
    products['size_note'] = 'Recorded size options across listings sharing this image; current stock is not verified.'
    products['catalog_option_count'] = products.parent_asin.map(listings.groupby('catalog_product_id').size())
    option_cols = ['parent_asin', 'title', 'store', 'sleeve', 'style', 'average_rating', 'rating_number', 'price_usd', 'price_source',
                   'price_inr_est', 'fabric', 'fit_type', 'pocket', 'review_count', 'sizes', 'size_source', 'size_evidence',
                   'size_note', 'brand', 'brand_source', 'catalog_product_id']
    options = listings[option_cols].copy()
    assert products.image_url.nunique() == len(products)
    return products.reset_index(drop=True), options.reset_index(drop=True)


def main():
    feats = pd.read_parquet(ROOT / 'scripts/tshirt_attributes/tshirts_with_features.parquet')
    meta = pd.read_parquet(ROOT / 'scripts/tshirt_integration/tshirt_source_metadata.parquet')
    listings, details = build(feats, meta)
    products, options = compact(listings)
    shirt_hash = hashlib.sha256((ROOT / 'data/shirts_catalog.parquet').read_bytes()).hexdigest()
    for frame, name in [(products, 'tshirts_catalog.parquet'), (options, 'tshirt_size_options.parquet'), (details, 'tshirt_product_details.parquet')]:
        dest = ROOT / 'data' / name
        tmp = dest.with_suffix('.parquet.tmp'); frame.to_parquet(tmp, index=False); tmp.replace(dest)
    assert hashlib.sha256((ROOT / 'data/shirts_catalog.parquet').read_bytes()).hexdigest() == shirt_hash
    report = {'tshirt_listings': len(listings), 'tshirt_photo_products': len(products), 'size_options': len(options),
              'price_sources': listings.price_source.value_counts().to_dict(), 'sizes_recorded': int(products.sizes.ne('').sum()),
              'pattern': products.pattern.value_counts().to_dict(), 'neckline': products.neckline.value_counts().to_dict(),
              'sleeve': products.sleeve.value_counts().to_dict(), 'color_type': products.color_type.value_counts().to_dict(),
              'shirt_catalog_unchanged': True,
              'note': 'One record per verified T-shirt photo. Colours, pattern, neckline and pocket are image/text estimates; prices are 2023 listing prices or labelled store-median estimates.'}
    (ROOT / 'data/reports/tshirt_catalog_build.json').write_text(json.dumps(report, indent=2, default=int))
    print(json.dumps(report, indent=2, default=int))


if __name__ == '__main__':
    main()
