"""Kaggle runner: SmartShirts answers every MiroFish v3 query, with a local open LLM (vLLM) as the fallback.
Writes results.jsonl in the same shape as the browser runner (runner.js), plus the independent checks."""
import json, os, re, sys, time, subprocess, glob, shutil, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

MODEL = os.environ.get('EVAL_MODEL', 'Qwen/Qwen2.5-14B-Instruct-AWQ')
SERVED = 'qwen2.5-14b-instruct-awq'
OUT = Path('/kaggle/working'); OUT.mkdir(exist_ok=True, parents=True)
log = open(OUT/'run_log.txt', 'a', buffering=1)
def say(*a):
    msg = time.strftime('%H:%M:%S ') + ' '.join(map(str, a)); print(msg, flush=True); log.write(msg + '\n')

# ---------- locate dataset ----------
APP = Path('/kaggle/working/smartshirts')
src = 'kaggle inputs'
if not (APP / 'app.py').exists():
    import zipfile, pyarrow as pa, pyarrow.parquet as pq
    hits = glob.glob('/kaggle/input/**/app.py', recursive=True)
    zips = glob.glob('/kaggle/input/**/smartshirts_code.zip', recursive=True)
    say('input app.py hits', hits[:3], 'zips', zips[:3])
    if hits: shutil.copytree(Path(hits[0]).parent, APP, dirs_exist_ok=True)
    else: zipfile.ZipFile(zips[0]).extractall(APP)
    (APP / 'data').mkdir(exist_ok=True)
    parts = sorted(glob.glob('/kaggle/input/**/*.part*.parquet', recursive=True))
    for name in ['shirts_catalog', 'shirt_size_options', 'tshirts_catalog', 'tshirt_size_options']:
        files = sorted([f for f in parts if Path(f).name.startswith(name + '.part')], key=lambda f: int(Path(f).name.split('.part')[1].split('.')[0]))
        tables = [pq.read_table(f) for f in files]
        pq.write_table(pa.concat_tables(tables, promote_options='default'), APP / 'data' / f'{name}.parquet')
        say(name, len(files), 'parts', sum(t.num_rows for t in tables), 'rows')
say('app copied from', src)

# ---------- start vLLM ----------
def up():
    try: urllib.request.urlopen('http://127.0.0.1:8000/v1/models', timeout=3); return True
    except Exception: return False
if not up():
    subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'vllm'], check=False)
    srv = open(OUT/'vllm_server.log', 'w')
    subprocess.Popen([sys.executable, '-m', 'vllm.entrypoints.openai.api_server', '--model', MODEL, '--served-model-name', SERVED,
                      '--port', '8000', '--dtype', 'half', '--max-model-len', '6144', '--tensor-parallel-size', '2',
                      '--gpu-memory-utilization', '0.90', '--enforce-eager'], stdout=srv, stderr=subprocess.STDOUT)
    for i in range(180):
        if up(): break
        time.sleep(10)
    else:
        say('vLLM did not start; tail of log:'); say(open(OUT/'vllm_server.log').read()[-3000:]); raise SystemExit(1)
say('vLLM up with', MODEL)

subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'duckdb>=1.4,<2', 'fastapi>=0.115,<1', 'python-dotenv', 'httpx'], check=False)
os.environ.update({'LLM_BASE_URL': 'http://127.0.0.1:8000/v1', 'LLM_API_KEY': 'local', 'LLM_MODEL': SERVED,
                   'LLM_JSON_MODE': 'json_object', 'LLM_MODEL_FALLBACKS': ''})
sys.path.insert(0, str(APP)); sys.path.insert(0, str(APP / '.vendor')); sys.path.insert(0, str(APP / 'vendor')); os.chdir(APP)
import app
from app import SearchRequest, search
from fastapi import HTTPException
app.catalog().search_connection().close(); app.metadata()
say('catalog warm')

# ---------- independent checker (port of runner.js) ----------
NON_SHIRT = ['pants','trousers','jeans','shorts','socks','shoes','sneakers','jacket','blazer','coat','sweater','hoodie','sweatshirt','vest','leggings','dress','skirt','hat','cap','mug','poster','sticker','bag']
NON_TEE = ['polo','tank top','tank','hoodie','sweatshirt','henley','jersey dress','button down','button-down','button up','flannel shirt','dress shirt','romper','onesie','bodysuit']
rx = lambda w: re.compile(r'\b' + re.escape(w) + r's?\b', re.I)
toks = lambda v, sep: {x.strip().lower() for x in str(v or '').split(sep) if x.strip()}
arr = lambda w: w if isinstance(w, list) else [w]
def non_garment(p):
    t = str(p.get('title') or '').lower()
    if p.get('category') == 'tshirt':
        for w in NON_TEE:
            if rx(w).search(t): return w
    has = re.search(r'\b(?:t-?)?shirts?\b|\btees?\b', t)
    for w in NON_SHIRT:
        if rx(w).search(t):
            if has and w not in ('jacket','coat','blazer','vest','hoodie','sweatshirt'): continue
            return w
    return None
def num(v): return isinstance(v, (int, float)) and not isinstance(v, bool)
def check(c, res):
    issues = []; P = res.get('products') or []; k = c.get('constraints') or {}
    for i, p in enumerate(P):
        def bad(f, e, g): issues.append(f'p{i}.{f}: want {json.dumps(e)} got {json.dumps(g, default=str)}')
        if k.get('category') and p.get('category') != k['category']: bad('category', k['category'], p.get('category'))
        if k.get('color') and not (toks(p.get('color'), '|') & set(arr(k['color']))): bad('color', k['color'], p.get('color'))
        if isinstance(k.get('color'), str) and 'pattern' not in k and 'pattern_excludes' not in k:
            s = p.get('dominant_color_share')
            if s is not None and (p.get('dominant_color') != k['color'] or not s >= 0.5): bad('dominant_color', k['color'], [p.get('dominant_color'), s])
        if k.get('color_excludes') and toks(p.get('color'), '|') & set(k['color_excludes']): bad('color_excludes', k['color_excludes'], p.get('color'))
        if k.get('pattern') and p.get('pattern') not in arr(k['pattern']): bad('pattern', k['pattern'], p.get('pattern'))
        if k.get('pattern_excludes') and p.get('pattern') in k['pattern_excludes']: bad('pattern_excludes', k['pattern_excludes'], p.get('pattern'))
        if k.get('neckline') and p.get('neckline') != k['neckline']: bad('neckline', k['neckline'], p.get('neckline'))
        if k.get('neckline_excludes') and p.get('neckline') in k['neckline_excludes']: bad('neckline_excludes', k['neckline_excludes'], p.get('neckline'))
        if k.get('sleeve') and p.get('sleeve') != k['sleeve']: bad('sleeve', k['sleeve'], p.get('sleeve'))
        if k.get('size') and not (toks(p.get('sizes'), '|') & {str(x).lower() for x in arr(k['size'])}): bad('size', k['size'], p.get('sizes'))
        if k.get('fabric') and not (toks(p.get('fabric'), ';') & set(arr(k['fabric']))): bad('fabric', k['fabric'], p.get('fabric'))
        if k.get('fabric_excludes') and toks(p.get('fabric'), ';') & set(k['fabric_excludes']): bad('fabric_excludes', k['fabric_excludes'], p.get('fabric'))
        if k.get('pocket') and p.get('pocket') not in arr(k['pocket']): bad('pocket', k['pocket'], p.get('pocket'))
        pr = p.get('price_inr_est')
        if k.get('max_price') is not None and not (num(pr) and (pr < k['max_price'] if k.get('max_price_strict') else pr <= k['max_price'])): bad('max_price', k['max_price'], pr)
        if k.get('min_price') is not None and not (num(pr) and pr >= k['min_price']): bad('min_price', k['min_price'], pr)
        if k.get('min_rating') is not None and not (num(p.get('average_rating')) and p['average_rating'] >= k['min_rating']): bad('min_rating', k['min_rating'], p.get('average_rating'))
        if k.get('brand_any'):
            b, s = str(p.get('brand') or '').lower(), str(p.get('store') or '').lower()
            if not any(x in b or x in s for x in k['brand_any']): bad('brand', k['brand_any'], p.get('brand'))
        if k.get('fit') and k['fit'].replace(' fit', '') not in str(p.get('fit_type') or '').lower(): bad('fit', k['fit'], p.get('fit_type'))
        ng = non_garment(p)
        if ng: bad('non_garment_title', ng, p.get('title'))
        if i:
            q = P[i-1]
            if k.get('sort') == 'lowest_price' and num(pr) and num(q.get('price_inr_est')) and pr < q['price_inr_est']: bad('sort_price', 'ascending', [q['price_inr_est'], pr])
            if k.get('sort') == 'highest_rating' and num(p.get('average_rating')) and num(q.get('average_rating')) and p['average_rating'] > q['average_rating']: bad('sort_rating', 'descending', [q['average_rating'], p['average_rating']])
            if k.get('sort') == 'most_reviewed' and num(p.get('rating_number')) and num(q.get('rating_number')) and p['rating_number'] > q['rating_number']: bad('sort_reviews', 'descending', [q['rating_number'], p['rating_number']])
    return issues
def outcome(c, status, res):
    if status != 200: return 'http_error', []
    mode, n = res.get('mode'), len(res.get('products') or [])
    unsup = any(x.startswith('unsupported') for x in c.get('notes') or [])
    if mode == 'unsupported': return ('correct_refusal' if unsup or c.get('expectation') == 'unsupported' else 'refusal_of_search'), []
    if mode == 'clarification': return ('clarification' if unsup or c.get('expectation') != 'search' or c.get('review') else 'clarification_of_search'), []
    if unsup and n: return 'ignored_unsupported', []
    if not n: return 'empty', []
    iss = check(c, res)
    if iss: return 'constraint_violation', iss
    return ('pass_partial_review' if c.get('review') else 'pass'), []

def run_one(c):
    t = time.perf_counter(); status, res, err = None, {}, None
    for attempt in range(3):
        try:
            res = search(SearchRequest(query=c['query'][:1000], limit=50, include_uncertain=True)); status = 200; break
        except HTTPException as e:
            status, res = e.status_code, {'detail': str(e.detail)}
            if e.status_code not in (502, 503, 504): break
        except Exception as e:
            status, res, err = 500, {'detail': f'{type(e).__name__}: {e}'[:300]}, 'exception'
        time.sleep(2 * (attempt + 1))
    oc, iss = outcome(c, status, res)
    P = res.get('products') or []
    return {'id': c['id'], 'status': status, 'err': err, 'mode': res.get('mode'), 'plan_source': res.get('plan_source'), 'llm_model': res.get('llm_model'),
            'sql': res.get('sql'), 'explanation': res.get('explanation'), 'unsupported': res.get('unsupported'), 'detail': res.get('detail'),
            'total': res.get('total_matches'), 'n': len(P), 'outcome': oc, 'issues': iss[:12], 'n_issue_products': len({s.split('.')[0] for s in iss}),
            'top': [{'id': p.get('parent_asin'), 'cat': p.get('category'), 't': str(p.get('title') or '')[:90], 'c': p.get('color'), 'dc': p.get('dominant_color'),
                     'ds': p.get('dominant_color_share'), 'pat': p.get('pattern'), 'nk': p.get('neckline'), 'sl': p.get('sleeve'), 'sz': p.get('sizes'),
                     'fb': p.get('fabric'), 'pk': p.get('pocket'), 'pr': p.get('price_inr_est'), 'r': p.get('average_rating')} for p in P[:5]],
            'secs': round(time.perf_counter() - t, 3)}

cases = json.load(open(APP / 'cases_all.json', encoding='utf-8'))
done = set()
resf = OUT / 'results.jsonl'
if resf.exists(): done = {json.loads(l)['id'] for l in resf.read_text().splitlines() if l.strip()}
todo = [c for c in cases if c['id'] not in done]
say('cases', len(cases), 'todo', len(todo))
with open(resf, 'a', encoding='utf-8') as f, ThreadPoolExecutor(int(os.environ.get('EVAL_WORKERS', '6'))) as ex:
    futs = {ex.submit(run_one, c): c for c in todo}
    for i, fu in enumerate(as_completed(futs), 1):
        c = futs[fu]
        try: r = fu.result()
        except Exception as e: r = {'id': c['id'], 'status': None, 'outcome': 'runner_error', 'detail': str(e)[:300]}
        f.write(json.dumps(r, ensure_ascii=False, default=str) + '\n'); f.flush()
        if i % 100 == 0: say('done', i, '/', len(todo))
say('finished')
