"""Check exported dataset integrity and write a readable category inventory."""
import argparse
import csv
import json
from pathlib import Path
import sqlite3
import pyarrow.parquet as pq
from prepare_topwear import FILES, SCHEMA

def verify(directory):
    summary=json.loads((directory/'summary.json').read_text(encoding='utf-8'))
    if not summary.get('completed') or (directory/'INCOMPLETE.json').exists() or (directory/'SCOPE_REVIEW_IN_PROGRESS.json').exists():
        raise ValueError('The preparation job did not finish successfully.')
    con=sqlite3.connect('file:'+str((directory/'record_index.sqlite').resolve())+'?mode=ro',uri=True)
    seen=set();inventory=[];sample_checks=0
    for bucket in [*FILES.values(),'uncertain']:
        file=directory/(bucket+'.parquet');parquet=pq.ParquetFile(file)
        if not parquet.schema_arrow.equals(SCHEMA):raise ValueError('Unexpected schema: '+bucket)
        expected=con.execute('SELECT count(*),count(DISTINCT image_url),sum(image_url IS NULL),sum(gender_scope=\'unisex\') FROM records WHERE bucket=?',[bucket]).fetchone()
        if parquet.metadata.num_rows!=expected[0]:raise ValueError('Row count mismatch: '+bucket)
        kind=next((k for k,v in FILES.items() if v==bucket),None)
        rows_checked=0
        for batch in parquet.iter_batches(batch_size=10000,columns=['parent_asin','product_type','gender_scope','classification_status']):
            for row in batch.to_pylist():
                if row['parent_asin'] in seen:raise ValueError('Duplicate exported ID: '+row['parent_asin'])
                seen.add(row['parent_asin']);rows_checked+=1
                if kind and (row['product_type']!=kind or row['classification_status']!='text_candidate' or row['gender_scope'] not in ['men','unisex']):
                    raise ValueError('Category/status mismatch in '+bucket)
                if not kind and row['classification_status']!='uncertain':raise ValueError('Quarantine status mismatch')
        if rows_checked:
            sample=next(parquet.iter_batches(batch_size=25,columns=['parent_asin','title','source_metadata_json']))
            for row in sample.to_pylist():
                original=json.loads(row['source_metadata_json'])
                if str(original['parent_asin']).strip()!=row['parent_asin'] or str(original.get('title') or '')!=row['title']:
                    raise ValueError('Original metadata mismatch')
                sample_checks+=1
        inventory.append({'category':bucket,'listing_rows':expected[0],'unique_image_urls':expected[1],
                          'missing_image_urls':expected[2] or 0,'explicit_unisex_rows':expected[3] or 0})
    if len(seen)!=summary['statistics']['written']:raise ValueError('Total output mismatch')
    con.close()
    with (directory/'category_counts.csv').open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(inventory[0]));writer.writeheader();writer.writerows(inventory)
    report={'passed':True,'exported_ids_checked':len(seen),'source_identity_sample_checked':sample_checks,
            'checks':['Parquet readability and schema','Every exported ID unique across files','Rows agree with disk index',
                      'Category, gender scope, and classification status consistent','Sample source metadata identity'],
            'classification_accuracy_evaluated':False,'inventory':inventory}
    (directory/'integrity_report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('directory',type=Path)
    verify(parser.parse_args().directory)
