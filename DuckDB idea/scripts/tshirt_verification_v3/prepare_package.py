"""Build the v3 Kaggle package (garment type + sleeve length). Reuses v2 inputs and cached sample embeddings."""
import hashlib,json,shutil,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
V2=ROOT.with_name('tshirt_verification_v2')
NAME='tshirt_verification_v3'

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def notebook():
    cells=[]
    def md(s):cells.append({'cell_type':'markdown','metadata':{},'source':s.splitlines(True)})
    def code(s):
        compile(s,'<notebook>','exec')
        cells.append({'cell_type':'code','metadata':{},'source':s.splitlines(True),'execution_count':None,'outputs':[]})
    md('''# T-shirt verification v3: is it a T-shirt, and is it half or full sleeve?
Settings: **Accelerator = GPU T4 x2**, **Internet = On**. Add `tshirt_verification_v3.zip` as Input.

Best way to run the full job: set the switches below, then **Save Version -> Save & Run All (Commit)**.
A commit keeps running after you close the browser (up to 12 hours). When it finishes, open the version's
**Output** tab and download `tshirt_verification_v3_results_backup.zip`.''')
    code('''# ---- Switches ----
RUN_SAMPLE = True        # quick smoke test on 160 cached sample images (no downloads)
RUN_FULL = True          # full run over every unique image URL
RESTORE_ZIP = ''         # path of a previous v3 results backup ZIP, only when resuming
BATCH_SIZE = 32          # per GPU; lower to 16 if CUDA runs out of memory
DOWNLOAD_WORKERS = 32
''')
    code('''from pathlib import Path
import sys, subprocess, json, hashlib, zipfile, shutil
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
roots = [p.parent for p in Path('/kaggle/input').rglob('package_manifest.json')
         if (p.parent/'verify_tshirts.py').exists() and json.loads(p.read_text()).get('version') == '3.0.0']
if not roots:
    archives = sorted(Path('/kaggle/input').rglob('tshirt_verification_v3.zip'))
    assert archives, 'Attach tshirt_verification_v3.zip as Input.'
    assert len({sha(p) for p in archives}) == 1, 'Different v3 ZIPs attached; keep one.'
    unpack = Path('/kaggle/working/tshirt_code_v3'); unpack.mkdir(exist_ok=True)
    with zipfile.ZipFile(archives[0]) as z:
        assert all((unpack/n).resolve().is_relative_to(unpack.resolve()) for n in z.namelist())
        z.extractall(unpack)
    roots = [p.parent for p in unpack.rglob('package_manifest.json')]
assert roots, 'v3 package not found'
CODE = sorted(roots)[0]
manifest = json.loads((CODE/'package_manifest.json').read_text())
for name, expected in manifest['files'].items(): assert sha(CODE/name) == expected, f'File mismatch: {name}'
DATA, SAMPLE, SCRIPT = CODE/'tshirts_input.parquet', CODE/'sample_input.parquet', CODE/'verify_tshirts.py'
OUT = Path('/kaggle/working/tshirt_verification_results_v3')
SAMPLE_OUT = Path('/kaggle/working/tshirt_sample_check_v3')
subprocess.run([sys.executable,'-m','pip','install','-q','-r',str(CODE/'requirements-kaggle.txt')],check=True)
import torch
assert torch.cuda.is_available(), 'No GPU: select Accelerator GPU T4 x2.'
NGPU = min(torch.cuda.device_count(), 2)
DEVICES = ','.join(str(i) for i in range(NGPU))
print(torch.__version__, [torch.cuda.get_device_name(i) for i in range(NGPU)])
subprocess.run([sys.executable,'-m','unittest','discover','-s',str(CODE/'tests'),'-v'],check=True)
def common(out): return ['--output-dir',str(out),'--devices',DEVICES,'--batch-size',str(BATCH_SIZE),
    '--download-workers',str(DOWNLOAD_WORKERS),'--cached-features',str(CODE/'cached_sample_embeddings.npz')]
print('Code:',CODE,'| listings:',manifest['listing_rows'],'| unique images:',manifest['unique_image_urls'])
''')
    md('## 1. Sample smoke test\nRescores the 160 cached sample images with the real model (no downloads). Writes to a separate folder so it never mixes with the full run. Open `tshirt_sample_check_v3/review.html` to eyeball sleeve labels.')
    code('''if RUN_SAMPLE:
    shutil.rmtree(SAMPLE_OUT, ignore_errors=True); (SAMPLE_OUT/'previews').mkdir(parents=True)
    for p in (CODE/'sample_previews').glob('*.jpg'): shutil.copy2(p, SAMPLE_OUT/'previews'/p.name)
    subprocess.run([sys.executable,'-u',str(SCRIPT),'--input',str(SAMPLE),'--preview-count','0',*common(SAMPLE_OUT)],check=True)
    import pandas as pd
    s = json.loads((SAMPLE_OUT/'summary.json').read_text())
    print('Listing status:', s['listing_status_counts']); print('Sleeve:', s['tshirt_sleeve_counts'])
    r = pd.read_parquet(SAMPLE_OUT/'garment_verification.parquet')
    print(r[['parent_asin','title','garment_type','vision_status','sleeve_length','sleeve_source']].head(30).to_string())
''')
    md('## 2. Restore (only when resuming an interrupted v3 run)')
    code('''if RESTORE_ZIP:
    assert not OUT.exists(), 'Output already exists; do not overwrite it.'
    with zipfile.ZipFile(RESTORE_ZIP) as z:
        assert all((OUT.parent/n).resolve().is_relative_to(OUT.parent.resolve()) for n in z.namelist())
        z.extractall(OUT.parent)
    assert (OUT/'checkpoint.sqlite').exists(); print('Restored', OUT)
''')
    md('## 3. Full run\nProcesses every remaining unique image URL; checkpointed after every batch. The backup ZIP is written even if the run stops with an error.')
    code('''def backup():
    if (OUT/'checkpoint.sqlite').exists():
        archive = shutil.make_archive('/kaggle/working/tshirt_verification_v3_results_backup','zip',OUT.parent,OUT.name)
        print('Backup written:', archive)
if RUN_FULL:
    try:
        subprocess.run([sys.executable,'-u',str(SCRIPT),'--input',str(DATA),'--preview-count','400',*common(OUT)],check=True)
    finally:
        backup()
    s = json.loads((OUT/'summary.json').read_text())
    print(json.dumps({k:s[k] for k in ('complete','processed_images','pending_images','listing_status_counts','tshirt_sleeve_counts')},indent=2))
''')
    return {'cells':cells,'metadata':{'kernelspec':{'name':'python3','display_name':'Python 3','language':'python'},'language_info':{'name':'python'}},'nbformat':4,'nbformat_minor':4}

def main():
    for name in ('tshirts_input.parquet','sample_input.parquet','cached_sample_embeddings.npz','cached_sample_embeddings.json'):
        if not (ROOT/name).exists():shutil.copy2(V2/name,ROOT/name)
    if not (ROOT/'sample_previews').exists():shutil.copytree(V2/'sample_previews',ROOT/'sample_previews')
    old=json.loads((V2/'package_manifest.json').read_text())
    assert sha(ROOT/'tshirts_input.parquet')==sha(V2/'tshirts_input.parquet'), 'Input differs from v2; recount needed'
    (ROOT/'Kaggle_Verify_Tshirts_v3.ipynb').write_text(json.dumps(notebook(),indent=1),encoding='utf-8')
    files=[ROOT/n for n in ('verify_tshirts.py','verification_core.py','verification_model.py','garment_prompts.py',
        'requirements-kaggle.txt','README.md','Kaggle_Verify_Tshirts_v3.ipynb','tshirts_input.parquet','sample_input.parquet',
        'cached_sample_embeddings.npz','cached_sample_embeddings.json')]
    files+=sorted((ROOT/'tests').glob('*.py'))+sorted((ROOT/'sample_previews').glob('*.jpg'))
    manifest={'version':'3.0.0','stage':'garment_and_sleeve_verification','listing_rows':old['listing_rows'],
       'unique_image_urls':old['unique_image_urls'],'cached_sample_images':old['cached_sample_images'],
       'files':{p.relative_to(ROOT).as_posix():sha(p) for p in files}}
    (ROOT/'package_manifest.json').write_text(json.dumps(manifest,indent=2));files.append(ROOT/'package_manifest.json')
    with zipfile.ZipFile(ROOT/(NAME+'.zip'),'w',zipfile.ZIP_DEFLATED) as z:
        for p in files:z.write(p,NAME+'/'+p.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(ROOT/(NAME+'.zip')) as z:assert z.testzip() is None
    print('Package:',ROOT/(NAME+'.zip'),'| files:',len(files))

if __name__=='__main__':main()
