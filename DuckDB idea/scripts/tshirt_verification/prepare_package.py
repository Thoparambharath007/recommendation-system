"""Build notebook and upload archive from the existing candidate catalog."""
import hashlib
import json
from pathlib import Path
import zipfile
import pandas as pd
from tshirt_core import VERSION, prepare_input

ROOT=Path(__file__).resolve().parent
SOURCE=ROOT.parents[1]/'data/mens_topwear/text_candidates_20261016/tshirts.parquet'

def sha(path):
    digest=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
    return digest.hexdigest()

def notebook():
    cells=[]
    def md(text):cells.append({'cell_type':'markdown','metadata':{},'source':text.splitlines(True)})
    def code(text):cells.append({'cell_type':'code','metadata':{},'source':text.splitlines(True),'outputs':[],'execution_count':None})
    md('# T-shirt segregation and attributes — T4 x2\nUpload tshirt_kaggle_v1.zip as Input. Enable Internet and GPU T4 x2. The full T-shirt input is included. Run cells in order; full processing is a separate explicit cell.')
    code('''from pathlib import Path
import sys, subprocess, json, zipfile, shutil, hashlib
def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024*1024), b''): h.update(chunk)
    return h.hexdigest()
roots = sorted({p.parent for p in Path('/kaggle/input').rglob('package_manifest.json') if p.parent.joinpath('run_tshirts.py').exists()})
if not roots:
    archives = sorted(Path('/kaggle/input').rglob('tshirt_kaggle_v1.zip'))
    assert archives, 'Attach tshirt_kaggle_v1.zip using Add Input / Upload.'
    assert len({digest(p) for p in archives}) == 1, 'Different code ZIPs attached; keep one version.'
    unpack = Path('/kaggle/working/tshirt_code_v1')
    unpack.mkdir(exist_ok=True)
    with zipfile.ZipFile(archives[0]) as z:
        assert all((unpack / n).resolve().is_relative_to(unpack.resolve()) for n in z.namelist())
        z.extractall(unpack)
    roots = [p.parent for p in unpack.rglob('package_manifest.json') if p.parent.joinpath('run_tshirts.py').exists()]
assert roots, 'Code folder not found.'
assert len({digest(p/'package_manifest.json') for p in roots}) == 1, 'Different package versions attached.'
CODE = roots[0]
manifest = json.loads((CODE/'package_manifest.json').read_text())
assert manifest['version'] == '1.0.0'
for name, expected in manifest['files'].items():
    assert digest(CODE/name) == expected, f'Package integrity failure: {name}'
DATA = CODE/'tshirts_input.parquet'
SAMPLE = CODE/'sample_input.parquet'
SCRIPT = CODE/'run_tshirts.py'
OUT = Path('/kaggle/working/tshirt_results_v1')
print('Code:', CODE, '\\nData:', DATA, '\\nOutput:', OUT)
subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', '-r', str(CODE/'requirements-kaggle.txt')], check=True)
''')
    code('''import torch
assert torch.cuda.is_available() and torch.cuda.device_count() >= 2, 'Select GPU T4 x2.'
print(torch.__version__, [torch.cuda.get_device_name(i) for i in range(2)])
subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', str(CODE/'tests'), '-v'], check=True)
COMMON = ['--output-dir', str(OUT), '--devices', '0,1', '--batch-size', '8', '--min-color-share', '0.05']
''')
    md('## Optional: restore a previous results backup\nSkip on the first session. On a later session, attach the backup ZIP and enter its exact /kaggle/input path below. Restore before running the sample or full dataset.')
    code('''RESTORE_ZIP = ''  # e.g. /kaggle/input/my-results/tshirt_results_backup.zip
if RESTORE_ZIP:
    assert not OUT.exists(), f'{OUT} already exists; do not overwrite active results.'
    working = OUT.parent.resolve()
    with zipfile.ZipFile(RESTORE_ZIP) as z:
        assert all((working/n).resolve().is_relative_to(OUT.resolve()) for n in z.namelist()), 'Backup must contain only tshirt_results_v1/.'
        z.extractall(working)
    assert (OUT/'checkpoint.sqlite').exists(), 'Checkpoint missing from backup.'
    print('Restored:', OUT)
''')
    md('## Sample run\n160 diverse unique images. These completed images are reused in the full run. Skip this cell when resuming a full run.')
    code('''subprocess.run([sys.executable, '-u', str(SCRIPT), '--input', str(SAMPLE), '--preview-count', '160', *COMMON], check=True)
''')
    code('''from IPython.display import display, Image as DisplayImage
summary = json.loads((OUT/'summary.json').read_text())
display(summary)
for path in sorted((OUT/'previews').glob('*.jpg'))[:8]:
    display(DisplayImage(filename=str(path)))
if summary.get('new_images_this_run', 0):
    speed = summary['new_images_this_run'] / summary['elapsed_seconds']
    print(f'Measured integrated speed including startup: {speed:.2f} images/s')
    print(f'Illustrative full time at this sample speed: {manifest["unique_image_urls"]/speed/3600:.2f} hours; not a guarantee.')
''')
    md('## Full dataset / resume\nSet RUN_FULL_DATASET to True and run this cell. It processes all remaining unique URLs. Leave model and color settings unchanged when resuming. For CUDA memory errors, lower only batch-size in COMMON to 4.')
    code('''RUN_FULL_DATASET = False
if RUN_FULL_DATASET:
    subprocess.run([sys.executable, '-u', str(SCRIPT), '--input', str(DATA), '--limit-images', '0', '--preview-count', '100', *COMMON], check=True)
''')
    md('## Download results\nRun after the processing cell exits or is stopped cleanly. Download this ZIP before ending your session. Keep review.html and previews together.')
    code('''from IPython.display import FileLink
assert (OUT/'checkpoint.sqlite').exists(), 'No results checkpoint yet.'
archive = shutil.make_archive('/kaggle/working/tshirt_results_backup', 'zip', OUT.parent, OUT.name)
display(FileLink(archive))
''')
    return {'cells':cells,'metadata':{'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python','version':'3.11'}},'nbformat':4,'nbformat_minor':4}

def main():
    frame=pd.read_parquet(SOURCE,columns=['parent_asin','title','store','gender_scope','image_url'])
    products,images=prepare_input(frame)
    frame.to_parquet(ROOT/'tshirts_input.parquet',index=False,compression='zstd')
    unique=products[products.image_key.notna()].drop_duplicates('image_key').sort_values('image_key')
    selected=[];seen=set()
    hints=['long sleeve','short sleeve','v-neck|v neck','crew|round neck','graphic|print','white|cream','black|navy','oversized|loose','polo|henley|hood|sweat|jacket']
    for hint in hints:
        candidates=unique[unique.title.fillna('').str.contains(hint,case=False,regex=True)]
        for row in candidates.itertuples():
            if row.image_key not in seen:
                seen.add(row.image_key);selected.append(row.parent_asin)
                if sum(unique.parent_asin.isin(selected)&unique.title.fillna('').str.contains(hint,case=False,regex=True))>=14:break
    for row in unique.itertuples():
        if len(selected)>=160:break
        if row.image_key not in seen:seen.add(row.image_key);selected.append(row.parent_asin)
    selected=selected[:160]
    sample=frame.set_index('parent_asin').loc[selected].reset_index()
    sample.to_parquet(ROOT/'sample_input.parquet',index=False,compression='zstd')
    nb=notebook()
    for cell in nb['cells']:
        if cell['cell_type']=='code':compile(''.join(cell['source']),'<notebook>','exec')
    (ROOT/'Kaggle_Start.ipynb').write_text(json.dumps(nb,indent=2),encoding='utf-8')
    files=sorted([p for p in ROOT.iterdir() if p.suffix in ('.py','.txt','.md','.ipynb','.parquet')]+list((ROOT/'tests').glob('*.py')))
    if (ROOT/'VALIDATION.json').exists():files.append(ROOT/'VALIDATION.json')
    manifest={'version':VERSION,'listing_rows':len(frame),'unique_image_urls':len(images),
      'missing_image_rows':int(products.image_key.isna().sum()),'sample_images':len(sample),
      'source':str(SOURCE),'source_sha256':sha(SOURCE),
      'files':{p.relative_to(ROOT).as_posix():sha(p) for p in files}}
    (ROOT/'package_manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    files.append(ROOT/'package_manifest.json')
    archive=ROOT/'tshirt_kaggle_v1.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for path in files:z.write(path,'tshirt_verification/'+path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    print(json.dumps({k:v for k,v in manifest.items() if k!='files'},indent=2))
    print('Archive:',archive,'bytes:',archive.stat().st_size)

if __name__=='__main__':main()
