"""Quarantine explicit non-requested items and unsupported generic pullovers.

Uses already-exported records; no original metadata rescan or record deletion.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import pyarrow as pa
import pyarrow.parquet as pq
from prepare_topwear import FILES, SCHEMA, primary_title, text

TITLE_OUTSIDE=re.compile(r'\b(?:sweater\s+vests?|tank[ -]tops?|nightshirts?|nightgowns?|nightwear|sleepwear|pajamas?|pyjamas?|cardigans?|bodysuits?|leotards?|rompers?|jumpsuits?)\b',re.I)
LEAF_OUTSIDE=re.compile(r'\b(?:caps?|hats?|beanies|shoes?|boots?|sneakers?|sandals?|socks?|scarves|scarfs|belts?|wallets?|backpacks?|handbags?|necklaces?|bracelets?|watches|jewelry|gloves?|pants|trousers|jeans|shorts|briefs|boxers|underwear|nightshirts?|nightgowns?|pajamas?|pyjamas?|cardigans?|sweater vests?|tank tops?|bodysuits?|leotards?)\b',re.I)
SWEATER=re.compile(r'\bsweaters?\b|\bknitwear\b',re.I)

def reason(row):
    title=primary_title(row['title'] or '')
    if (match:=TITLE_OUTSIDE.search(title)):return 'Explicit out-of-scope title: '+match.group()
    categories=json.loads(row['categories_json'] or '[]')
    leaf=text(categories[-1]) if isinstance(categories,list) and categories else ''
    if (match:=LEAF_OUTSIDE.search(leaf)):return 'Incompatible leaf category: '+leaf
    if row['product_type']=='sweater':
        details=json.loads(row['details_json'] or '{}') or {}
        style=' '.join(text(v) for k,v in details.items() if str(k).lower() in {'product type','item type','shirt type','style','style name','apparel type'}) if isinstance(details,dict) else ''
        if not SWEATER.search(' '.join([title,text(categories),style])):
            return 'Generic pullover is insufficient evidence of a sweater'
    return None

def refine(directory):
    marker=directory/'SCOPE_REVIEW_IN_PROGRESS.json'
    if (directory/'scope_review.json').exists():raise ValueError('Scope review already applied')
    marker.write_text('{"in_progress":true}')
    staging=directory/'scope_staging';staging.mkdir()
    writers={bucket:pq.ParquetWriter(staging/(bucket+'.parquet'),SCHEMA,compression='zstd') for bucket in [*FILES.values(),'uncertain']}
    moved=[];counts=Counter();examples=[]
    try:
        for bucket in [*FILES.values(),'uncertain']:
            for batch in pq.ParquetFile(directory/(bucket+'.parquet')).iter_batches(batch_size=1000):
                keep=[];quarantine=[]
                for row in batch.to_pylist():
                    why=reason(row) if bucket!='uncertain' else None
                    if why:
                        row['product_type']=None;row['product_subtype']=None;row['classification_status']='uncertain'
                        row['classification_reason']='scope_review: '+why
                        moved.append(row['parent_asin']);counts[why.split(':',1)[0]]+=1;quarantine.append(row)
                        if len(examples)<30:examples.append({'parent_asin':row['parent_asin'],'title':row['title'],'previous_category':bucket,'reason':why})
                    else:keep.append(row)
                if keep:writers[bucket].write_table(pa.Table.from_pylist(keep,schema=SCHEMA))
                if quarantine:writers['uncertain'].write_table(pa.Table.from_pylist(quarantine,schema=SCHEMA))
        for writer in writers.values():writer.close()
        con=sqlite3.connect(directory/'record_index.sqlite')
        con.executemany("UPDATE records SET bucket='uncertain' WHERE id=?",[(x,) for x in moved]);con.commit()
        summary=json.loads((directory/'summary.json').read_text())
        (directory/'summary_before_scope_review.json').write_text(json.dumps(summary,indent=2))
        summary['category_files']=[dict(zip(['file','rows','unique_image_urls','explicit_unisex_rows'],r)) for r in con.execute("SELECT bucket,count(*),count(DISTINCT image_url),sum(gender_scope='unisex') FROM records GROUP BY bucket")]
        for category in [*FILES.values(),'uncertain']:
            summary['statistics'][category]=con.execute('SELECT count(*) FROM records WHERE bucket=?',[category]).fetchone()[0]
        con.close()
        for bucket in writers:(staging/(bucket+'.parquet')).replace(directory/(bucket+'.parquet'))
        staging.rmdir()
        summary['scope_review']={'quarantined_rows':len(moved),'script_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
        summary['policy']+=' A second scope pass quarantines explicit excluded garment subtypes, incompatible leaf categories, and pullovers without primary sweater evidence.'
        (directory/'summary.json').write_text(json.dumps(summary,indent=2))
        report={'quarantined_rows':len(moved),'reasons':dict(counts),'examples':examples,'all_original_exported_ids_preserved':True}
        (directory/'scope_review.json').write_text(json.dumps(report,indent=2))
        marker.unlink()
        print(json.dumps({'quarantined_rows':len(moved),'reasons':dict(counts)},indent=2))
    finally:
        for writer in writers.values():writer.close()

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('directory',type=Path)
    refine(parser.parse_args().directory)
