"""Bounded real-LLM API pilot. This is not an executed MiroFish simulation."""
import argparse,csv,json,sys,time,hashlib
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from fastapi.testclient import TestClient
from app import app,catalog
from llm_sql import field_guidance
from shopper_checks import check_results

def cases():
    rows=[]
    def add(q,c=None,expect='search',category='single'):
        rows.append(dict(id=f'case-{len(rows)+1:03}',query=q,constraints=c or {},expect=expect,category=category))
    add('Show me shirts')
    for c in ['black','white','blue','maroon','light blue','gold']:
        add(f'Show me {c} shirts',{'color':c,'dominant_color':c})
    for size in ['M','XL','XXL']:add(f'Shirts size {size}',{'size':size})
    for s,label in [('full','long'),('half','short')]:add(f'{label} sleeve shirts',{'sleeve':s})
    add('Cotton shirts',{'fabric':'cotton'})
    add('Shirts under 1500 rupees',{'max_price':1500})
    add('Shirts rated at least 4 stars',{'min_rating':4})
    add('Blue cotton shirt size M under 1500 INR',{'color':'blue','dominant_color':'blue','fabric':'cotton','size':'M','max_price':1500},category='combined')
    add('Comfortable white shirt for office under 2000 rupees',{'color':'white','dominant_color':'white','max_price':2000},category='preferences')
    add('a white shrt for officie work',{'color':'white','dominant_color':'white'},category='typo')
    add('Shirts under 1 rupee',{'max_price':1},category='empty_boundary')
    add('Black shirt with red buttons',expect='unsupported',category='unsupported')
    add('Shirt delivered tomorrow',expect='unsupported',category='unsupported')
    return rows

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--run',action='store_true');parser.add_argument('--limit',type=int,default=5)
    args=parser.parse_args()
    if not 1<=args.limit<=100:parser.error('limit must be 1..100')
    out=ROOT/'evaluation'/'shopper_pilot';out.mkdir(parents=True,exist_ok=True)
    c=catalog();mapping={'VARCHAR':'string','DOUBLE':'number','INTEGER':'integer','BIGINT':'integer','BOOLEAN':'boolean'}
    schema={'searchable_fields':[{**x,'json_type':mapping.get(x['type'],'string'),'nullable':True} for x in c.overview()['columns']],
            'all_catalog_fields':[{'name':n,'database_type':t,'json_type':mapping.get(t,'string'),'nullable':True} for n,t in c.schema],
            'guidance':field_guidance(c.overview()),'vocabulary':c.overview()['vocabulary'],'openapi':app.openapi()}
    (out/'schema.json').write_text(json.dumps(schema,indent=2),encoding='utf-8')
    pool=cases();(out/'cases.json').write_text(json.dumps(pool,indent=2),encoding='utf-8')
    instruction='''# SmartShirts simulated shopper instructions

Scenario: Customers search for shirts with different budgets, sizes, visual attributes and style preferences. Each shopper must send a natural-language query to the actual application and inspect its returned listings.

Interface: POST /api/search with JSON {"query":"Blue cotton shirt size M under 1500 INR","limit":5,"include_uncertain":true}. Optional filters include brands (array of strings), category, neckline, fabric and fit (strings); colour, size, sleeve, pocket and price go in the query text. GET /api/filters returns actual allowed values. GET /api/products/{parent_asin} returns listing details. Do not fabricate requests or responses. Browser interaction is separate from this API workflow.

Response: products is an array of product objects; total_matches is an integer; sql, explanation and mode are strings; unsupported is an array of strings. Success responses can also include selected_filters (object), preferences (object), elapsed_seconds (number), and enforced_fields (array). Product strings/numbers may be null. schema.json contains actual fields and database/JSON types plus OpenAPI definitions. HTTP 422/503 are failures to retain, not successful recommendations.

Queries: Show me shirts; maroon long sleeve shirts; blue and white striped shirts under 2000 INR; cotton shirts size XL; highest rated shirts; comfortable white shirt for office; black shirts with two pockets. Specify INR or USD when asking about prices. Do not assume under-budget implies cheapest-first.

Sizes are recorded mentions, not stock. Prices are historical or estimated, not live prices. Colors/patterns are model-derived evidence. Office and comfort are soft preferences. Unsupported requests include live delivery/stock, button color and body-measurement sizing advice. Retain unsupported requests and no-result responses instead of dropping them. Shopper opinions are synthetic evidence.

Record the shopper ID, original requirements, exact query, actual response and time. Never change requirements after viewing results. Use independently specified constraints for checks. A valid empty result is not a relevant product recommendation. Human image audits are required to verify physical color/pattern accuracy.
'''
    (out/'agent_instructions.md').write_text(instruction,encoding='utf-8')
    if not args.run:print('Prepared schema, instructions and',len(pool),'cases in',out);return
    run=out/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');run.mkdir()
    records=[]
    with TestClient(app) as client:
        for case in pool[:args.limit]:
            start=time.perf_counter()
            try:
                response=client.post('/api/search',json={'query':case['query'],'limit':5})
                data=response.json();issues=check_results(case,data) if response.status_code==200 else ['http_error']
                record={**case,'http_status':response.status_code,'response':data,'issues':issues}
            except Exception as exc:record={**case,'issues':['request_exception'],'error_type':type(exc).__name__}
            record['wall_seconds']=round(time.perf_counter()-start,3);records.append(record)
            with (run/'results.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(record)+'\n')
            print(case['id'],case['query'],record['issues'],flush=True)
    unanswered=[r for r in records if not r.get('response',{}).get('products')]
    mismatches=[r for r in records if any(i.startswith('product[') for i in r['issues'])]
    for name,items in [('unanswered',unanswered),('mismatches',mismatches)]:
        (run/(name+'.json')).write_text(json.dumps(items,indent=2),encoding='utf-8')
        with (run/(name+'.csv')).open('w',newline='',encoding='utf-8') as f:
            w=csv.writer(f);w.writerow(['id','query','issues']);w.writerows((r['id'],r['query'],'; '.join(r['issues'])) for r in items)
    summary={'mode':'real_application_api_pilot_not_mirofish_simulation','requests':len(records),'unanswered':len(unanswered),'mismatched_queries':len(mismatches),
             'issues_by_query':{r['id']:r['issues'] for r in records},'catalog_sha256':hashlib.sha256(c.path.read_bytes()).hexdigest(),
             'scope':'Recorded fields only; no browser, image-ground-truth or subjective relevance validation.'}
    (run/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8');print(run)

if __name__=='__main__':main()
