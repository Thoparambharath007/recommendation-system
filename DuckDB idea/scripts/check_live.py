"""Small real-provider smoke check; never print credentials or provider raw errors."""
import json
import sys
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
load_dotenv(ROOT / '.env',override=False)
from llm_sql import LLMError
from query_engine import Catalog
from search_intent import IntentGenerator, compile_intent

if __name__=='__main__':
    c=Catalog(); generator=IntentGenerator(); schema=c.overview()
    query='Find maroon plain full sleeve shirts'
    print('Checking live structured-intent extraction...',flush=True)
    try:
        intent=generator.generate(query,schema)
        plan=compile_intent(intent,query,schema)
        if plan['unsupported'] or plan['clarification']: raise ValueError('Supported smoke query was rejected')
        result=c.search(plan['sql'],3)
        report={'query':query,'model':generator.model,'intent':intent,'sql':result['sql'],
                'matches':result['total_matches'],'ids':[r['parent_asin'] for r in result['products']],
                'live_llm_passed':True}
        print(json.dumps(report,indent=2))
    except (LLMError,ValueError) as exc:
        print(json.dumps({'live_llm_passed':False,'error':str(exc)}))
        raise SystemExit(1) from exc
