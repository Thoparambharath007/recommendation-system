"""Stream the original Amazon metadata once and keep raw fields for the T-shirt catalog listings."""
import gzip, json, sys, time
from pathlib import Path
import pandas as pd
HERE=Path(__file__).resolve().parent
SRC=Path(sys.argv[1]); CAT=Path(sys.argv[2]); OUT=Path(sys.argv[3])
want=set(pd.read_parquet(CAT,columns=['parent_asin']).parent_asin.astype(str))
rows=[];n=0;t0=time.time();key=b'"parent_asin": "'
with gzip.open(SRC,'rb') as f:
    for line in f:
        n+=1
        i=line.find(key)
        if i<0:continue
        a=line[i+len(key):line.find(b'"',i+len(key))].decode()
        if a not in want:continue
        d=json.loads(line)
        imgs=[(im.get('hi_res') or im.get('large')) for im in (d.get('images') or []) if isinstance(im,dict)]
        rows.append({'parent_asin':a,'source_title':d.get('title'),'average_rating':d.get('average_rating'),'rating_number':d.get('rating_number'),
            'price':d.get('price'),'store':d.get('store'),'main_category':d.get('main_category'),
            'categories':json.dumps(d.get('categories') or []),'source_features':json.dumps(d.get('features') or [],ensure_ascii=False),
            'source_description':json.dumps(d.get('description') or [],ensure_ascii=False),'source_details':json.dumps(d.get('details') or {},ensure_ascii=False),
            'source_image_urls':json.dumps([u for u in imgs if u])})
        if n%500000==0:print(n,len(rows),round(time.time()-t0),flush=True)
pd.DataFrame(rows).to_parquet(OUT,index=False)
print('DONE',n,len(rows),round(time.time()-t0),flush=True)
