"""Verify garment type and sleeve length; no color or other attribute extraction."""
import os
os.environ.setdefault('USE_TF','0');os.environ.setdefault('USE_FLAX','0')
os.environ.setdefault('HF_HUB_DISABLE_XET','1');os.environ.setdefault('TOKENIZERS_PARALLELISM','false')
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed, wait
import hashlib
import io
import json
from pathlib import Path
import time
import pandas as pd
import requests
from PIL import Image, ImageOps
from verification_core import VERSION,MODEL,REVISION,PROMPT_BANKS,SLEEVE_BANKS,Checkpoint,prepare_input,export_results
import numpy as np

def download(record,max_side):
    for attempt in range(3):
        try:
            with requests.get(record['image_url'],stream=True,timeout=(8,25),headers={'User-Agent':'TshirtResearch/3.0'}) as response:
                response.raise_for_status();parts=[];size=0
                for part in response.iter_content(65536):
                    size+=len(part)
                    if size>16*1024*1024:raise ValueError('Image larger than 16 MB')
                    parts.append(part)
            blob=b''.join(parts)
            with Image.open(io.BytesIO(blob)) as source:
                if source.width*source.height>25_000_000:raise ValueError('Image exceeds 25 megapixels')
                image=ImageOps.exif_transpose(source).convert('RGBA')
                base=Image.new('RGBA',image.size,'white');base.alpha_composite(image)
                image=base.convert('RGB');image.thumbnail((max_side,max_side),Image.Resampling.LANCZOS)
            return {**record,'image_sha256':hashlib.sha256(blob).hexdigest(),'image_width':image.width,'image_height':image.height},image
        except (requests.RequestException,OSError,ValueError,Image.DecompressionBombError) as exc:
            error=type(exc).__name__+': '+str(exc)[:220]
            if attempt<2:time.sleep(.5*(attempt+1))
    return {**record,'vision_status':'download_failed','error':error},None

def resolve_models():
    from huggingface_hub import snapshot_download
    return snapshot_download(MODEL,revision=REVISION,
        allow_patterns=['open_clip_config.json','open_clip_model.safetensors','tokenizer.json','tokenizer_config.json','special_tokens_map.json','spiece.model'])

def load_cached(path,max_side):
    if not path:return {}
    path=Path(path);meta=json.loads(path.with_suffix('.json').read_text())
    if meta.get('model')!=MODEL or meta.get('revision')!=REVISION or meta.get('max_side')!=max_side or meta.get('kind')!='full_original_image':
        raise ValueError('Cached embeddings are incompatible with this encoder or preprocessing')
    if hashlib.sha256(path.read_bytes()).hexdigest()!=meta['sha256']:raise ValueError('Cached embedding checksum mismatch')
    with np.load(path,allow_pickle=False) as data:
        keys=data['keys'];features=data['full']
        if features.ndim!=2 or len(keys)!=len(features) or len(set(keys))!=len(keys):raise ValueError('Invalid cached embedding manifest')
        if not np.isfinite(features).all() or (np.linalg.norm(features,axis=1)<.5).any():raise ValueError('Invalid cached embedding values')
        return {str(k):f.copy() for k,f in zip(keys,features)}

def run(args):
    if args.batch_size<1 or args.download_workers<1 or args.limit_images<0 or args.preview_count<0:raise ValueError('Invalid batch/limit options')
    if not 0<=args.type_margin<=2 or not 0<=args.knit_margin<=2 or not 0<=args.sleeve_margin<=2:raise ValueError('Invalid thresholds')
    if args.max_side<128 or args.max_side>1500:raise ValueError('max-side must be 128..1500')
    directory=Path(args.output_dir).resolve(); source=Path(args.input).resolve()
    if directory==source.parent:raise ValueError('Use a separate output directory')
    frame=pd.read_parquet(source);products,images=prepare_input(frame)
    cached=load_cached(args.cached_features,args.max_side)
    code=Path(__file__).parent
    digest=hashlib.sha256(b''.join((code/n).read_bytes() for n in ('verify_tshirts.py','verification_core.py','verification_model.py','garment_prompts.py'))).hexdigest()
    identity={'version':VERSION,'code_sha256':digest,'fashion':[MODEL,REVISION],'stage':'garment_and_sleeve_verification',
      'prompts':PROMPT_BANKS,'sleeve_prompts':SLEEVE_BANKS,'max_side':args.max_side,'type_margin':args.type_margin,
      'knit_margin':args.knit_margin,'sleeve_margin':args.sleeve_margin}
    directory.mkdir(parents=True,exist_ok=True)
    for name in ('previews','embeddings'):(directory/name).mkdir(exist_ok=True)
    options=vars(args).copy(); options['preview_keys']={r['image_key'] for r in images[:args.preview_count]}
    started=time.perf_counter();processed=0;error=None;cached_count=0;download_count=0
    with Checkpoint(directory,identity) as state:
        if args.retry_failed:state.retry_failed()
        done=state.keys();pending=[r for r in images if r['image_key'] not in done]
        if args.limit_images:pending=pending[:args.limit_images]
        print(f'{len(products):,} listings; {len(images):,} unique URLs; {len(pending):,} remaining in this run.',flush=True)
        (directory/'run_config.json').write_text(json.dumps(identity,indent=2),encoding='utf-8')
        try:
            if pending:
                import torch
                from verification_model import GarmentVerifier
                torch.set_num_threads(2)
                devices=['cpu'] if args.devices=='cpu' else ['cuda:'+x.strip() for x in args.devices.split(',')]
                if len(set(devices))!=len(devices):raise ValueError('Duplicate GPU devices')
                for device in devices:
                    if device!='cpu' and (not torch.cuda.is_available() or int(device.split(':')[1])>=torch.cuda.device_count()):raise ValueError('Select GPU T4 x2 in Kaggle')
                snapshots=resolve_models()
                workers=[GarmentVerifier(snapshots,d,directory,options) for d in devices]
                step=args.batch_size*len(workers)
                blocks=[pending[o:o+step] for o in range(0,len(pending),step)]
                with ThreadPoolExecutor(max_workers=args.download_workers) as downloads,ThreadPoolExecutor(max_workers=len(workers)) as inference:
                    def fetch(block):return [downloads.submit(download,r,args.max_side) for r in block if r['image_key'] not in cached]
                    upcoming=fetch(blocks[0]) if blocks else []
                    try:
                        for index,block in enumerate(blocks):
                            # Downloads for the next block run while the GPUs process this one.
                            current,upcoming=upcoming,(fetch(blocks[index+1]) if index+1<len(blocks) else [])
                            good=[];failed=[]
                            cached_items=[({**r,'embedding_reused':True},cached[r['image_key']]) for r in block if r['image_key'] in cached]
                            for future in as_completed(current):
                                record,image=future.result()
                                if image is None:failed.append(record)
                                else:good.append((record,image))
                            state.put(failed)
                            futures=[]
                            try:
                                futures=[inference.submit(worker.process,good[i::len(workers)],cached_items[i::len(workers)]) for i,worker in enumerate(workers) if good[i::len(workers)] or cached_items[i::len(workers)]]
                                for future in as_completed(futures):state.put(future.result())
                            finally:
                                wait(futures)
                                for _,image in good:image.close()
                            processed+=len(block);cached_count+=len(cached_items);download_count+=len(block)-len(cached_items)
                            seconds=time.perf_counter()-started
                            speed=processed/seconds
                            print(f'{processed:,}/{len(pending):,} | {speed:.2f} items/s including startup | remaining this run {(len(pending)-processed)/speed/3600:.2f} h | cached rescored {cached_count} | download failures {len(failed)}',flush=True)
                            # SQLite is committed every batch; avoid repeatedly rebuilding a huge catalog.
                            if processed%(step*25)<step:
                                (directory/'progress.json').write_text(json.dumps({'new_images':processed,'planned_images':len(pending),'elapsed_seconds':seconds}),encoding='utf-8')
                    finally:
                        for future in upcoming:future.cancel()
        except BaseException as exc:
            error=type(exc).__name__+': '+str(exc)[:500];raise
        finally:
            summary=export_results(products,state.results(),directory)
            summary.update(elapsed_seconds=time.perf_counter()-started,new_images_this_run=processed,
                cached_embeddings_rescored=cached_count,downloaded_images_attempted=download_count,
                error=error,interrupted_or_failed=error is not None,complete=summary['pending_images']==0 and error is None)
            (directory/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
            print(json.dumps(summary,indent=2),flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True);parser.add_argument('--output-dir',required=True)
    parser.add_argument('--devices',default='0,1');parser.add_argument('--batch-size',type=int,default=24)
    parser.add_argument('--download-workers',type=int,default=32);parser.add_argument('--limit-images',type=int,default=0)
    parser.add_argument('--preview-count',type=int,default=100);parser.add_argument('--max-side',type=int,default=640)
    parser.add_argument('--type-margin',type=float,default=.01);parser.add_argument('--knit-margin',type=float,default=.025)
    parser.add_argument('--sleeve-margin',type=float,default=.01)
    parser.add_argument('--cached-features',help='Compatible full-image embeddings NPZ, with adjacent JSON provenance')
    parser.add_argument('--retry-failed',action='store_true')
    run(parser.parse_args())

if __name__=='__main__':main()
