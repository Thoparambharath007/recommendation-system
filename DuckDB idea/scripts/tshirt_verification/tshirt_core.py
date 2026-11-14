"""CPU decisions and durable exports; image scores are evidence, not accuracy."""
import hashlib
import html
import json
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit
import numpy as np
import pandas as pd
from scipy import ndimage

VERSION='1.0.0'
MODEL='Marqo/marqo-fashionSigLIP'
REVISION='c56244cc94f92419e8369fa71efdaf403b124ce8'
SEG_MODEL='mattmdjaga/segformer_b2_clothes'
SEG_REVISION='584abc1e1d260e23c0fc627c5217a09b2b461046'
PROMPTS={
 'garment_type':{
  'tshirt':['a short sleeve crew neck T-shirt','a long sleeve V-neck T-shirt','a casual printed tee shirt'],
  'polo':['a polo shirt with collar and short button placket'],
  'henley':['a collarless Henley with a partial button placket'],
  'shirt':['a collared button down dress shirt','a folded button up shirt'],
  'hoodie':['a sweatshirt with a hood'], 'sweatshirt':['a thick crew neck sweatshirt without a hood'],
  'sweater':['a knitted sweater or wool jumper'], 'jacket':['an outerwear zip up jacket'],
  'blazer':['a tailored suit blazer with lapels'], 'tank':['a sleeveless tank top'],
  'bodysuit':['a one piece leotard or bodysuit extending below the waist'],
  'other':['trousers shorts or skirts','shoes hats or accessories','a dress or romper']},
 'pattern':{
  'plain':['a solid color T-shirt without an all-over pattern'],
  'striped':['a T-shirt with horizontal stripes','a vertically striped T-shirt'],
  'checked':['a checked or plaid T-shirt'], 'floral':['a floral print T-shirt'],
  'camouflage':['a camouflage print T-shirt'], 'tie_dye':['a tie dye T-shirt'],
  'color_block':['a T-shirt with large contrasting color panels'],
  'other':['a T-shirt with an abstract or unusual all-over pattern']},
 'graphic_present':{'yes':['a T-shirt with a printed graphic logo or lettering'],
                    'no':['a T-shirt without a printed graphic logo or lettering']},
 'sleeve_length':{'short':['a short sleeved T-shirt'], 'elbow':['an elbow length sleeved T-shirt'],
   'three_quarter':['a three quarter sleeve T-shirt'], 'long':['a long sleeved T-shirt'],
   'sleeveless':['a sleeveless T-shirt'], 'unknown':['a folded T-shirt with hidden sleeves']},
 'neckline':{'crew':['a round crew neck T-shirt'], 'v_neck':['a V-neck T-shirt'],
   'scoop':['a deep scoop neck T-shirt'], 'boat':['a wide boat neck T-shirt'],
   'mock_neck':['a high mock neck T-shirt'], 'other':['a T-shirt with an unusual neckline'],
   'unknown':['a T-shirt with a hidden neckline']}}

def prepare_input(frame):
    if not {'parent_asin','image_url'} <= set(frame): raise ValueError('Input needs parent_asin and image_url')
    products=frame.copy()
    if products.parent_asin.isna().any(): raise ValueError('Missing parent_asin')
    products['parent_asin']=products.parent_asin.astype(str).str.strip()
    if products.parent_asin.eq('').any() or products.parent_asin.duplicated().any():
        raise ValueError('parent_asin must be unique and nonempty')
    def key(value):
        if not isinstance(value,str): return None
        try:
            parts=urlsplit(value.strip())
            if parts.scheme not in ('https','http') or not parts.hostname:return None
        except ValueError:return None
        return hashlib.sha256(value.strip().encode()).hexdigest()
    products['image_key']=products.image_url.map(key)
    images=products.loc[products.image_key.notna(),['image_key','image_url']].drop_duplicates('image_key').copy()
    images['image_url']=images.image_url.str.strip()
    return products,images.to_dict('records')

def choose_attribute(labels,similarities,min_margin):
    sims=np.asarray(similarities,dtype=float)
    order=np.argsort(-sims,kind='stable')
    margin=float(sims[order[0]]-sims[order[1]])
    weights=np.exp((sims-sims.max())*100); weights/=weights.sum()
    return {'value':labels[order[0]] if margin>=min_margin else 'unknown',
      'candidate':labels[order[0]], 'margin':margin,
      'scores':dict(zip(labels,map(float,sims))),
      'relative_scores':dict(zip(labels,map(float,weights)))}

def assess_mask(mask,probability):
    mask=np.asarray(mask,bool)
    labels,count=ndimage.label(mask)
    sizes=np.bincount(labels.ravel())[1:]
    area=float(mask.mean()); largest=float(sizes.max()/mask.sum()) if sizes.size else 0.
    substantial=int((sizes>=max(64,mask.sum()*.15)).sum())
    confidence=float(np.asarray(probability)[mask].mean()) if mask.any() else 0.
    accepted=.04<=area<=.92 and largest>=.75 and confidence>=.55 and substantial<=1
    return dict(accepted=bool(accepted),area_share=area,largest_component_share=largest,
                mean_probability=confidence,substantial_components=substantial,
                reason='heuristic_pass' if accepted else 'mask_quality_failed')

class Checkpoint:
    def __init__(self,directory,identity):
        directory.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(directory/'checkpoint.sqlite')
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,value TEXT)')
        self.db.execute('CREATE TABLE IF NOT EXISTS results (key TEXT PRIMARY KEY,payload TEXT)')
        value=json.dumps(identity,sort_keys=True)
        old=self.db.execute("SELECT value FROM meta WHERE key='identity'").fetchone()
        if old and old[0]!=value:
            self.db.close();raise ValueError('Configuration changed. Keep this checkpoint; use a new output directory.')
        self.db.execute("INSERT OR REPLACE INTO meta VALUES ('identity',?)",(value,));self.db.commit()
    def __enter__(self):return self
    def __exit__(self,*exc): self.db.close()
    def keys(self):return {x[0] for x in self.db.execute('SELECT key FROM results')}
    def put(self,records):
        with self.db:self.db.executemany('INSERT OR REPLACE INTO results VALUES (?,?)',
           [(r['image_key'],json.dumps(r)) for r in records])
    def results(self):return [json.loads(x[0]) for x in self.db.execute('SELECT payload FROM results')]
    def retry_failed(self):
        keys=[r['image_key'] for r in self.results() if r.get('vision_status') in ('download_failed','processing_failed')]
        with self.db:self.db.executemany('DELETE FROM results WHERE key=?',[(k,) for k in keys])

def atomic_parquet(frame,path):
    temp=path.with_suffix('.tmp.parquet');frame.to_parquet(temp,index=False);temp.replace(path)

def export_results(products,records,directory):
    directory.mkdir(parents=True,exist_ok=True)
    valid=set(products.image_key.dropna())
    records=[r for r in records if r['image_key'] in valid]
    rows=pd.DataFrame([{k:json.dumps(v) if isinstance(v,(list,dict)) else v for k,v in r.items()} for r in records])
    if rows.empty:rows=pd.DataFrame({'image_key':pd.Series(dtype=str),'vision_status':pd.Series(dtype=str)})
    atomic_parquet(rows,directory/'image_attributes.parquet')
    # Source metadata is preserved; vision evidence has distinct field names.
    merged=products.merge(rows,on='image_key',how='left',validate='many_to_one',suffixes=('','_vision'))
    merged['vision_status']=merged.vision_status.fillna('pending')
    merged.loc[merged.image_key.isna(),'vision_status']='missing_image'
    atomic_parquet(merged,directory/'tshirt_attributes.parquet')
    atomic_parquet(products[['parent_asin','image_key','image_url']],directory/'listing_image_map.parquet')
    accepted=merged[merged.vision_status.isin(['supported_candidate','mask_failed'])].copy()
    rejected=merged[merged.vision_status.eq('non_target_candidate')].copy()
    uncertain=merged[~merged.index.isin(accepted.index) & ~merged.index.isin(rejected.index)].copy()
    for name,frame in [('tshirt_candidates',accepted),('non_tshirt_candidates',rejected),('uncertain',uncertain)]:
        atomic_parquet(frame,directory/(name+'.parquet'))
    summary={'listing_rows':len(products),'unique_image_urls':len(valid),'processed_images':len(records),
      'pending_images':len(valid)-len(records),'missing_image_rows':int(products.image_key.isna().sum()),
      'image_status_counts':rows.vision_status.value_counts().to_dict(),
      'listing_status_counts':merged.vision_status.value_counts().to_dict(),
      'note':'Candidate labels and heuristic scores do not establish verified accuracy.'}
    (directory/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    cards=[]
    for r in records:
        path=directory/'previews'/(r['image_key']+'.jpg')
        if path.exists():cards.append('<article><p>'+html.escape(str(r.get('garment_type',''))+' | '+str(r.get('color',''))+' | '+str(r.get('pattern',''))+' | '+r['vision_status'])+'</p><img loading="lazy" src="previews/'+path.name+'"></article>')
    (directory/'review.html').write_text('<!doctype html><meta charset="utf-8"><title>T-shirt review</title><style>body{font:16px Arial;background:#eee;margin:20px}article{background:white;padding:16px;margin:16px 0}img{max-width:100%}</style><h1>T-shirt image evidence</h1><p>Original | selected garment pixels | masked crop. Review a sample; labels remain predictions.</p>'+''.join(cards),encoding='utf-8')
    return summary
