"""Send every corpus query to a running SmartShirts server; save every full response (resumable)."""
import json, sys, time, concurrent.futures as cf
import requests

corpus, url, out, workers, budget = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), float(sys.argv[5])
cases = json.load(open(corpus, encoding='utf-8'))
done = set()
try:
    done = {json.loads(l)['id'] for l in open(out, encoding='utf-8')}
except FileNotFoundError:
    pass
todo = [c for c in cases if c['id'] not in done]
start = time.time()


def one(case):
    t = time.time()
    try:
        r = requests.post(url + '/api/search', json={'query': case['q'], 'limit': 12}, timeout=150)
        try: body = r.json()
        except ValueError: body = {'raw': r.text[:300]}
        return {'id': case['id'], 'status': r.status_code, 'seconds': round(time.time() - t, 2), 'body': body}
    except requests.RequestException as exc:
        return {'id': case['id'], 'status': -1, 'seconds': round(time.time() - t, 2), 'body': {'error': str(exc)[:200]}}


with open(out, 'a', encoding='utf-8') as f, cf.ThreadPoolExecutor(workers) as pool:
    futures = []
    for case in todo:
        futures.append(pool.submit(one, case))
    for fut in cf.as_completed(futures):
        f.write(json.dumps(fut.result(), ensure_ascii=False) + '\n'); f.flush()
        if time.time() - start > budget:
            for other in futures: other.cancel()
            break
n = sum(1 for _ in open(out, encoding='utf-8'))
print(f'{n}/{len(cases)} answered so far')
