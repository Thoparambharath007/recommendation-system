"""Build classification-only v2; reuse original-image embeddings from the v1 sample."""
import hashlib,io,json,shutil,zipfile
from pathlib import Path
import numpy as np
import pandas as pd
from PIL import Image
ROOT=Path(__file__).resolve().parent
OLD=ROOT.with_name('tshirt_verification')

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def prepare_cache():
    from verification_core import MODEL,REVISION
    cache={};thumbs=ROOT/'sample_previews';thumbs.mkdir(exist_ok=True)
    with zipfile.ZipFile(OLD/'tshirt_results_backup.zip') as z:
        config=json.loads(z.read('tshirt_results_v1/run_config.json'))
        assert config['fashion']==[MODEL,REVISION] and config['max_side']==640
        for name in z.namelist():
            if '/embeddings/' in name and name.endswith('.npz'):
                with np.load(io.BytesIO(z.read(name)),allow_pickle=False) as data:
                    for key,feature in zip(data['keys'],data['full']):
                        key=str(key)
                        if key in cache:assert np.allclose(cache[key],feature,atol=.002)
                        cache[key]=feature.copy()
            if '/previews/' in name and name.endswith('.jpg'):
                # v1 review panels are Original | Overlay | Masked. Keep only Original.
                with Image.open(io.BytesIO(z.read(name))) as im:
                    im.crop((0,0,im.width//3,im.height)).save(thumbs/Path(name).name,quality=90)
    keys=sorted(cache)
    from verification_core import prepare_input
    _,sample_images=prepare_input(pd.read_parquet(ROOT/'sample_input.parquet'))
    assert set(keys)=={r['image_key'] for r in sample_images}, 'Cached embeddings must cover the exact sample'
    np.savez_compressed(ROOT/'cached_sample_embeddings.npz',keys=np.asarray(keys),full=np.stack([cache[k] for k in keys]))
    (ROOT/'cached_sample_embeddings.json').write_text(json.dumps({'model':MODEL,'revision':REVISION,'max_side':640,
      'kind':'full_original_image','count':len(keys),'sha256':sha(ROOT/'cached_sample_embeddings.npz')},indent=2))

def notebook():
    cells=[]
    def md(s):cells.append({'cell_type':'markdown','metadata':{},'source':s.splitlines(True)})
    def code(s):
        compile(s,'<notebook>','exec')
        cells.append({'cell_type':'code','metadata':{},'source':s.splitlines(True),'execution_count':None,'outputs':[]})
    md('# Stage 1: T-shirt verification only — v2\nEnable Internet and GPU T4 x2. Upload tshirt_verification_v2.zip. This notebook does not run color, masking or attribute models. Your existing 160 sample embeddings are included.')
    code('''from pathlib import Path
import sys, subprocess, json, hashlib, zipfile, shutil
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
roots = []
for p in Path('/kaggle/input').rglob('package_manifest.json'):
    if (p.parent/'verify_tshirts.py').exists() and json.loads(p.read_text()).get('version') == '2.0.0': roots.append(p.parent)
if not roots:
    archives = sorted(Path('/kaggle/input').rglob('tshirt_verification_v2.zip'))
    assert archives, 'Attach tshirt_verification_v2.zip as Input.'
    assert len({sha(p) for p in archives}) == 1, 'Different v2 ZIPs attached; keep one.'
    unpack = Path('/kaggle/working/tshirt_code_v2'); unpack.mkdir(exist_ok=True)
    with zipfile.ZipFile(archives[0]) as z:
        assert all((unpack/n).resolve().is_relative_to(unpack.resolve()) for n in z.namelist())
        z.extractall(unpack)
    roots = [p.parent for p in unpack.rglob('package_manifest.json')]
assert roots and len({sha(p/'package_manifest.json') for p in roots}) == 1
CODE = sorted(roots)[0]
manifest = json.loads((CODE/'package_manifest.json').read_text())
for name, expected in manifest['files'].items(): assert sha(CODE/name) == expected, f'File mismatch: {name}'
DATA = CODE/'tshirts_input.parquet'
SAMPLE = CODE/'sample_input.parquet'
SCRIPT = CODE/'verify_tshirts.py'
OUT = Path('/kaggle/working/tshirt_verification_results_v2')
subprocess.run([sys.executable,'-m','pip','install','-q','-r',str(CODE/'requirements-kaggle.txt')],check=True)
print('Code:',CODE,'Input:',DATA,'Output:',OUT)
''')
    code('''import torch
assert torch.cuda.is_available() and torch.cuda.device_count() >= 2, 'Select GPU T4 x2.'
print(torch.__version__,[torch.cuda.get_device_name(i) for i in range(2)])
subprocess.run([sys.executable,'-m','unittest','discover','-s',str(CODE/'tests'),'-v'],check=True)
COMMON = ['--output-dir',str(OUT),'--devices','0,1','--batch-size','24','--cached-features',str(CODE/'cached_sample_embeddings.npz')]
''')
    md('## Restore only a v2 results backup, if continuing a later session\nLeave blank on your first v2 run. Do not restore v1 checkpoints here; the reusable v1 sample embeddings are already bundled.')
    code('''RESTORE_ZIP = ''
if RESTORE_ZIP:
    assert not OUT.exists(), 'Output already exists; do not overwrite it.'
    with zipfile.ZipFile(RESTORE_ZIP) as z:
        assert all((OUT.parent/n).resolve().is_relative_to(OUT.resolve()) for n in z.namelist())
        z.extractall(OUT.parent)
    assert (OUT/'checkpoint.sqlite').exists()
''')
    md('## Rescore the existing sample\nThis reuses 160 image embeddings. It does not redownload or re-encode those images. The results are reused by the full verification run. Skip when resuming an already-started full run.')
    code('''(OUT/'previews').mkdir(parents=True,exist_ok=True)
for p in (CODE/'sample_previews').glob('*.jpg'): shutil.copy2(p,OUT/'previews'/p.name)
subprocess.run([sys.executable,'-u',str(SCRIPT),'--input',str(SAMPLE),'--preview-count','160',*COMMON],check=True)
''')
    code('''from IPython.display import display
import pandas as pd
display(json.loads((OUT/'summary.json').read_text()))
results = pd.read_parquet(OUT/'garment_verification.parquet')
display(results[['parent_asin','title','garment_type','vision_status','listing_decision_reason']].head(20))
print('Cached sample speed is NOT full-run image-encoding throughput.')
''')
    md('## Full garment verification / resume\nSet RUN_FULL_VERIFICATION=True. This classifies all remaining unique URLs only. No masking, color or pattern processing runs. The three output groups are candidates, not verified ground truth.')
    code('''RUN_FULL_VERIFICATION = False
if RUN_FULL_VERIFICATION:
    subprocess.run([sys.executable,'-u',str(SCRIPT),'--input',str(DATA),'--limit-images','0','--preview-count','100',*COMMON],check=True)
''')
    md('## Download backup after processing exits\nSave this ZIP before ending the session. Reattach it and restore it in a later session to continue.')
    code('''from IPython.display import FileLink
assert (OUT/'checkpoint.sqlite').exists()
archive = shutil.make_archive('/kaggle/working/tshirt_verification_v2_results_backup','zip',OUT.parent,OUT.name)
display(FileLink(archive))
''')
    return {'cells':cells,'metadata':{'kernelspec':{'name':'python3','display_name':'Python 3','language':'python'},'language_info':{'name':'python'}},'nbformat':4,'nbformat_minor':4}

def main():
    for name in ('tshirts_input.parquet','sample_input.parquet'):shutil.copy2(OLD/name,ROOT/name)
    prepare_cache()
    (ROOT/'Kaggle_Verify_Tshirts.ipynb').write_text(json.dumps(notebook(),indent=2),encoding='utf-8')
    files=[p for p in ROOT.iterdir() if p.suffix in ('.py','.txt','.md','.ipynb','.parquet','.npz')]
    files += [ROOT/'cached_sample_embeddings.json']+list((ROOT/'tests').glob('*.py'))+list((ROOT/'sample_previews').glob('*.jpg'))
    for name in ('VALIDATION.json','sample_comparison.csv'):
        if (ROOT/name).exists():files.append(ROOT/name)
    from verification_core import prepare_input
    products,images=prepare_input(pd.read_parquet(ROOT/'tshirts_input.parquet'))
    manifest={'version':'2.0.0','stage':'garment_verification_only','listing_rows':len(products),'unique_image_urls':len(images),
       'cached_sample_images':json.loads((ROOT/'cached_sample_embeddings.json').read_text())['count'],
       'files':{p.relative_to(ROOT).as_posix():sha(p) for p in sorted(files)}}
    (ROOT/'package_manifest.json').write_text(json.dumps(manifest,indent=2));files.append(ROOT/'package_manifest.json')
    with zipfile.ZipFile(ROOT/'tshirt_verification_v2.zip','w',zipfile.ZIP_DEFLATED) as z:
        for p in files:z.write(p,'tshirt_verification_v2/'+p.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(ROOT/'tshirt_verification_v2.zip') as z:assert z.testzip() is None
    print('Package:',ROOT/'tshirt_verification_v2.zip')

if __name__=='__main__':main()
