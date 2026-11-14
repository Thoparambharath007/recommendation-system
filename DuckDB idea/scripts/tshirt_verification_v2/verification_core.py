"""CPU decisions and durable exports; image scores are evidence, not accuracy."""
import hashlib
import html
import json
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit
import numpy as np
import pandas as pd

VERSION='2.0.0'
MODEL='Marqo/marqo-fashionSigLIP'
REVISION='c56244cc94f92419e8369fa71efdaf403b124ce8'
from garment_prompts import PROMPT_BANKS
import re

def decide_type(scores_a,scores_b,min_margin,knit_margin):
    decisions=[choose_attribute(list(scores),list(scores.values()),min_margin) for scores in (scores_a,scores_b)]
    a,b=decisions
    candidate=a['candidate']
    reason='two_prompt_banks_agree'
    status='supported_candidate' if candidate=='tshirt' else 'non_target_candidate'
    if a['value']=='unknown' or b['value']=='unknown':status='uncertain_type';reason='small_margin'
    elif a['candidate']!=b['candidate']:status='uncertain_type';reason='prompt_disagreement'
    elif candidate in ('tshirt','sweatshirt','sweater'):
        for scores in (scores_a,scores_b):
            alternatives=[v for k,v in scores.items() if k in ('tshirt','sweatshirt','sweater') and k!=candidate]
            if alternatives and scores[candidate]-max(alternatives)<knit_margin:
                status='uncertain_type';reason='tshirt_knitwear_ambiguity'
    return {'vision_status':status,'garment_type':candidate if status!='uncertain_type' else 'unknown',
      'garment_candidate':candidate,'decision_reason':reason,'bank_a':a,'bank_b':b,
      'score_kind':'relative_cosine_similarity_not_accuracy','attribute_status':'not_attempted_stage1'}

def listing_decision(title,garment,status):
    """Text can flag disagreement but cannot turn an image rejection into acceptance."""
    text=str(title).lower()
    tshirt=bool(re.search(r'\b(?:t[\s-]?shirts?|tees?)\b',text))
    alternative=bool(re.search(r'\b(?:hoodies?|sweatshirts?|sweaters?|blazers?|jackets?|henleys?|polos?|bodysuits?|leotards?|tank\s+tops?)\b',text))
    if status in ('supported_candidate','non_target_candidate'):
        if tshirt and alternative:return 'uncertain_type','conflicting_title_terms'
        if tshirt and garment!='tshirt':return 'uncertain_type','title_vision_disagreement'
        if alternative and garment=='tshirt':return 'uncertain_type','title_vision_disagreement'
    return status,'no_explicit_title_conflict'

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
    merged['image_vision_status']=merged.vision_status
    titles=merged['title'] if 'title' in merged else ['']*len(merged)
    garments=merged['garment_type'] if 'garment_type' in merged else ['unknown']*len(merged)
    resolved=[listing_decision(t,g,s) for t,g,s in zip(titles,garments,merged.vision_status)]
    merged['vision_status']=[x[0] for x in resolved]
    merged['listing_decision_reason']=[x[1] for x in resolved]
    atomic_parquet(merged,directory/'tshirt_attributes.parquet')
    atomic_parquet(merged,directory/'garment_verification.parquet')
    atomic_parquet(products[['parent_asin','image_key','image_url']],directory/'listing_image_map.parquet')
    accepted=merged[merged.vision_status.eq('supported_candidate')].copy()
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
    (directory/'review.html').write_text('<!doctype html><meta charset="utf-8"><title>T-shirt verification</title><style>body{font:16px Arial;background:#eee;margin:20px}article{background:white;padding:16px;margin:16px 0}img{max-width:100%}</style><h1>Stage 1: garment verification</h1><p>Original images only. Predictions are candidates, not verified labels. Listing-title conflicts are recorded in garment_verification.parquet.</p>'+''.join(cards),encoding='utf-8')
    return summary
