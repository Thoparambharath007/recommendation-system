"""Stream Amazon metadata into evidence-bearing men's topwear candidates.

Does not modify the current application, original metadata, or shirt catalog.
Text labels are candidates for later visual verification, not ground truth.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import time

import pyarrow as pa
import pyarrow.parquet as pq

VERSION = '1.0.0'
TYPES = {
    'tshirt': r'\bt[ -]?shirts?\b|\btees?\b',
    'polo': r'\bpolos?\b',
    'henley': r'\bhenleys?\b',
    'hoodie': r'\bhoodies?\b|\bhooded\s+sweatshirts?\b',
    'sweatshirt': r'\bsweatshirts?\b',
    'sweater': r'\bsweaters?\b|\bpullovers?\b|\bknitwear\b',
    'jacket': r'\bjackets?\b',
    'blazer': r'\bblazers?\b|\bsport(?:s)?\s+coats?\b',
}
FILES = dict(zip(TYPES, ['tshirts','polos','henleys','hoodies','sweatshirts','sweaters','jackets','blazers']))
PATTERNS = {k: re.compile(v, re.I) for k, v in TYPES.items()}
MEN = re.compile(r"\b(?:men|mens|man|male|gentlemen)(?:['’]s)?\b", re.I)
WOMEN = re.compile(r"\b(?:women|womens|woman|female|ladies|lady|maternity)(?:['’]s)?\b", re.I)
CHILD = re.compile(r'\b(?:boys?|girls?|kids?|children|child|toddler|baby|infant|youth)\b', re.I)
UNISEX = re.compile(r'\bunisex\b', re.I)
OUTSIDE = re.compile(r'\b(?:cardigans?|bodysuits?|leotards?|rompers?|jumpsuits?|costumes?)\b|\b(?:dog|cat|pet)\s+(?:clothing|apparel|hoodie|sweater)\b', re.I)
USAGE = {
    'sportswear': re.compile(r'\b(?:sportswear|athletic|sports?|golf|running|cycling|tennis|basketball|soccer)\b', re.I),
    'office_wear': re.compile(r'\b(?:office|workplace|business casual|business wear|formal wear)\b', re.I),
    'gym_wear': re.compile(r'\b(?:gym|workout|fitness|weightlifting|bodybuilding)\b', re.I),
    'summer_wear': re.compile(r'\b(?:summer|hot weather|warm weather)\b', re.I),
}

def dumps(x): return json.dumps(x, ensure_ascii=False, separators=(',', ':'))
def text(x):
    if isinstance(x, list): return ' '.join(text(y) for y in x)
    if isinstance(x, dict): return ' '.join(str(k)+': '+text(v) for k,v in x.items())
    return str(x or '')

def primary_title(title):
    # Styling references describe a different garment, not the item for sale.
    return re.split(r'\b(?:to wear (?:with|under|over)|pair(?:ed)? with|match(?:es|ing)? with|wear under)\b', title, maxsplit=1, flags=re.I)[0]

def resolve_hierarchy(labels):
    labels=set(labels)
    for specific, broad in [('henley','tshirt'),('polo','tshirt'),('hoodie','sweatshirt'),
                            ('hoodie','sweater'),('blazer','jacket')]:
        if specific in labels: labels.discard(broad)
    return labels

def gender(record):
    title=primary_title(text(record.get('title')))
    cats=text(record.get('categories'))
    details=record.get('details') if isinstance(record.get('details'),dict) else {}
    department=' '.join(text(v) for k,v in details.items() if str(k).lower() in {'department','gender','target gender','age range (description)'})
    evidence={'title':title,'categories':cats,'department':department}
    structured=' '.join([cats,department])
    if CHILD.search(title) or CHILD.search(structured): return None,'children_or_youth',evidence
    if OUTSIDE.search(title): return None,'out_of_scope_title',evidence
    male=bool(MEN.search(title) or MEN.search(structured))
    female=bool(WOMEN.search(title) or WOMEN.search(structured))
    unisex=bool(UNISEX.search(title) or UNISEX.search(department))
    if male and not female:return 'men','men_evidence',evidence
    if unisex:return 'unisex','explicit_unisex',evidence
    if male and female:return 'uncertain','conflicting_gender',evidence
    if female:return None,'women_only',evidence
    return 'uncertain','gender_not_established',evidence

def classify(record):
    title=primary_title(text(record.get('title')))
    cats=record.get('categories') or []
    details=record.get('details') if isinstance(record.get('details'),dict) else {}
    garment_details=' '.join(text(v) for k,v in details.items() if str(k).lower() in
        {'product type','item type','shirt type','style','style name','apparel type'})
    sources=[('title',title,8),('category_leaf',text(cats[-1]) if isinstance(cats,list) and cats else '',6),
             ('categories',text(cats),3),('details',garment_details,4),
             ('features',text(record.get('features')),1),('description',text(record.get('description')),1)]
    scores=Counter(); evidence=[]; strong=set()
    for source,value,weight in sources:
        found={k:m for k,p in PATTERNS.items() if (m:=p.search(value))}
        for kind in resolve_hierarchy(found):
            match=found[kind];scores[kind]+=weight
            if source in {'title','category_leaf','categories','details'}:strong.add(kind)
            evidence.append({'field':source,'type':kind,'weight':weight,
                             'text':value[max(0,match.start()-45):min(len(value),match.end()+75)]})
    if not scores:return None,[],[]
    ordered=sorted(scores,key=lambda k:(-scores[k],k))
    top=ordered[0]
    conflict=len(ordered)>1 and scores[ordered[1]]>=6 and scores[top]-scores[ordered[1]]<4
    selected=top if top in strong and scores[top]>=6 and not conflict else None
    return selected,[{'type':k,'evidence_score':scores[k]} for k in ordered],evidence

def subtype(kind,title):
    choices={'tshirt':[('v_neck',r'v[ -]neck'),('crew_neck',r'crew[ -]neck')],
             'polo':[('golf',r'\bgolf\b'),('performance',r'\bperformance\b')],
             'hoodie':[('zip_up',r'\bzip(?:per|ped)?[ -]?(?:up|front)?\b'),('pullover',r'\bpullover\b')],
             'sweatshirt':[('quarter_zip',r'quarter[ -]zip|1/4[ -]zip'),('crew_neck',r'crew[ -]neck')],
             'sweater':[('turtleneck',r'turtle[ -]neck'),('v_neck',r'v[ -]neck'),('crew_neck',r'crew[ -]neck'),('cable_knit',r'cable[ -]knit')]}
    return next((name for name,pattern in choices.get(kind,[]) if re.search(pattern,title,re.I)),None)

def image_urls(record):
    urls=[]
    for image in record.get('images') or []:
        if not isinstance(image,dict):continue
        url=next((image.get(k) for k in ['hi_res','large','thumb'] if isinstance(image.get(k),str) and image[k].startswith(('https://','http://'))),None)
        if url:urls.append(url.strip())
    return list(dict.fromkeys(urls))

STRINGS=['parent_asin','product_type','product_subtype','gender_scope','title','store','image_url',
         'image_urls_json','categories_json','features_json','description_json','details_json',
         'source_price_json','usage_tags_json','usage_evidence_json','classification_status',
         'classification_reason','classification_evidence_json','category_scores_json',
         'gender_evidence_json','source_metadata_json']
SCHEMA=pa.schema([(k,pa.string()) for k in STRINGS]+[('average_rating',pa.float64()),('rating_number',pa.int64()),('source_line',pa.int64())])

def number(value,integer=False):
    try:
        v=float(value)
        return int(v) if integer and math.isfinite(v) else v if math.isfinite(v) else None
    except (ValueError,TypeError,OverflowError):return None

def make_row(record,line,scope,kind,scores,evidence,reason,gevidence):
    urls=image_urls(record);title=text(record.get('title'))
    usage_text=' '.join(text(record.get(k)) for k in ['title','features','description'])
    usage_evidence=[]
    for tag,pattern in USAGE.items():
        if (match:=pattern.search(usage_text)):
            usage_evidence.append({'tag':tag,'text':usage_text[max(0,match.start()-35):match.end()+65]})
    row={k:None for k in STRINGS}
    row.update(parent_asin=str(record['parent_asin']).strip(),product_type=kind,
               product_subtype=subtype(kind,title),gender_scope=scope,title=title,store=text(record.get('store')),
               image_url=urls[0] if urls else None,image_urls_json=dumps(urls),
               source_price_json=dumps(record.get('price')),usage_tags_json=dumps([e['tag'] for e in usage_evidence]),
               usage_evidence_json=dumps(usage_evidence),classification_status='text_candidate' if kind and scope!='uncertain' else 'uncertain',
               classification_reason=reason,classification_evidence_json=dumps(evidence),category_scores_json=dumps(scores),
               gender_evidence_json=dumps(gevidence),source_metadata_json=dumps(record),
               average_rating=number(record.get('average_rating')),rating_number=number(record.get('rating_number'),True),source_line=line)
    for key in ['categories','features','description','details']:row[key+'_json']=dumps(record.get(key))
    return row

def run(source,output):
    if output.exists():raise FileExistsError(f'Output exists; choose a new run directory: {output}')
    output.mkdir(parents=True)
    started=time.monotonic();stats=Counter();writers={};buffers={};samples={};usage_counts=Counter()
    db=sqlite3.connect(output/'record_index.sqlite')
    db.execute('CREATE TABLE records (id TEXT PRIMARY KEY, bucket TEXT, image_url TEXT, gender_scope TEXT)')
    db.execute('PRAGMA journal_mode=WAL')
    def flush(bucket):
        rows=buffers.get(bucket,[])
        if rows:
            writers[bucket].write_table(pa.Table.from_pylist(rows,schema=SCHEMA));buffers[bucket]=[]
    for bucket in [*FILES.values(),'uncertain']:
        writers[bucket]=pq.ParquetWriter(output/(bucket+'.parquet'),SCHEMA,compression='zstd')
    source_stat=source.stat()
    try:
        with gzip.open(source,'rt',encoding='utf-8') as stream:
            for line,raw in enumerate(stream,1):
                stats['source_rows']+=1
                if line%250000==0:
                    db.commit();print(f'{line:,} metadata rows scanned | {stats["written"]:,} candidates retained | {(time.monotonic()-started)/60:.1f} min',flush=True)
                try:record=json.loads(raw)
                except (ValueError,TypeError):stats['malformed_json']+=1;continue
                if not isinstance(record,dict):stats['non_object']+=1;continue
                # Cheap prefilter avoids expensive processing for clearly unrelated records.
                hint=text(record.get('title'))+' '+text(record.get('categories'))
                if not any(p.search(hint) for p in PATTERNS.values()):stats['not_target_topwear']+=1;continue
                scope,greason,gevidence=gender(record)
                if scope is None:stats[greason]+=1;continue
                kind,scores,evidence=classify(record)
                if not scores:stats['not_target_topwear']+=1;continue
                if not isinstance(record.get('parent_asin'),str) or not record['parent_asin'].strip():stats['missing_product_id']+=1;continue
                reason=greason if scope=='uncertain' else 'conflicting_or_weak_type_evidence' if kind is None else 'text_evidence_candidate'
                row=make_row(record,line,scope,kind,scores,evidence,reason,gevidence)
                bucket=FILES[kind] if kind and scope!='uncertain' else 'uncertain'
                try:db.execute('INSERT INTO records VALUES (?,?,?,?)',(row['parent_asin'],bucket,row['image_url'],scope))
                except sqlite3.IntegrityError:stats['duplicate_product_id_skipped']+=1;continue
                buffers.setdefault(bucket,[]).append(row);stats['written']+=1;stats[bucket]+=1
                if not row['image_url']:stats['missing_image_url']+=1
                for tag in json.loads(row['usage_tags_json']):usage_counts[tag]+=1
                samples.setdefault(bucket,[])
                if len(samples[bucket])<12:samples[bucket].append({k:row[k] for k in ['parent_asin','title','gender_scope','product_type','classification_reason','classification_evidence_json']})
                if len(buffers[bucket])>=1000:flush(bucket)
        for bucket in writers:flush(bucket)
        db.commit()
        categories=[dict(zip(['file','rows','unique_image_urls','explicit_unisex_rows'],r)) for r in db.execute('SELECT bucket,count(*),count(DISTINCT image_url),sum(gender_scope=\'unisex\') FROM records GROUP BY bucket')]
        summary={'version':VERSION,'completed':True,'created_utc':datetime.now(timezone.utc).isoformat(),
                 'source':str(source),'source_bytes':source_stat.st_size,'source_modified_ns':source_stat.st_mtime_ns,
                 'script_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                 'elapsed_seconds':round(time.monotonic()-started,2),'statistics':dict(stats),'category_files':categories,
                 'global_unique_image_urls':db.execute('SELECT count(DISTINCT image_url) FROM records').fetchone()[0],
                 'usage_tag_counts_including_uncertain':dict(usage_counts),
                 'policy':'Text candidates only. Usage labels are overlapping text-evidence tags. Unisex is explicit; unknown/conflicting gender or product type is quarantined. No color, stock, or size values are fabricated. Source metadata and existing app datasets are unchanged.'}
        (output/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
        (output/'classification_examples.json').write_text(json.dumps(samples,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(summary,indent=2),flush=True)
    except BaseException as error:
        (output/'INCOMPLETE.json').write_text(json.dumps({'error':str(error),'statistics':dict(stats)}),encoding='utf-8')
        raise
    finally:
        for writer in writers.values():writer.close()
        db.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();run(args.source,args.output)
