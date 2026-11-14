"""Local natural-language apparel search over the merged Parquet catalog."""
from functools import lru_cache
from pathlib import Path
import time
import os
import re
from typing import Annotated

import duckdb
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Path as PathParam
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / '.env', override=False)
from query_engine import MIN_PRICE_INR, Catalog, validate_sql
from llm_sql import LLMError, LLMResponseError, reload_env
from request_policy import single_color_intent, search_preferences, preference_filter_sql, dominant_color_intent, category_intent
from request_guard import enforce_request_sql, requested_sort, explicit_constraints
from query_relevance import clarification_reason, SUGGESTIONS
from query_contract import local_plan, unsupported_requirements
from search_intent import IntentGenerator, compile_intent

app = FastAPI(title='Shirt and T-shirt catalog: LLM + DuckDB', docs_url='/docs')
app.mount('/assets', StaticFiles(directory=ROOT/'web'), name='assets')


@lru_cache(maxsize=1)
def catalog(): return Catalog()


@lru_cache(maxsize=1)
def metadata(): return catalog().overview()


def _warm_up():
    # Load the catalog and its in-memory search table once, right after start,
    # so the first shopper search is not slowed down by the load.
    try:
        catalog().search_connection().close(); metadata(); catalog().filter_options()
        # Compile the request-parsing patterns once, so the first real search is fast too (no LLM call).
        brands=[b['name'] for b in catalog().filter_options()['brands']]
        local_plan('black cotton shirt size M under 1000', brands); explicit_constraints('black cotton shirt size M under 1000', brands)
    except Exception:
        pass  # A real error will surface on the first request instead.


@app.on_event('startup')
def warm_catalog():
    import threading
    threading.Thread(target=_warm_up,daemon=True).start()


class SelectedFilters(BaseModel):
    model_config = ConfigDict(extra='forbid')
    brands: list[Annotated[str,Field(min_length=1,max_length=2000)]] = Field(default_factory=list,max_length=50)
    category: str | None = None
    color: str | None = None
    pattern: str | None = None
    size: str | None = None
    sleeve: str | None = None
    neckline: str | None = None
    fabric: str | None = None
    fit: str | None = None
    pocket: str | None = None
    max_price: float | None = Field(default=None,gt=0,le=10000000,allow_inf_nan=False)


class SearchRequest(BaseModel):
    query: str = Field(default='', max_length=1000)
    limit: int = Field(default=12, ge=1, le=50)
    include_uncertain: bool = True
    filters: SelectedFilters = Field(default_factory=SelectedFilters)


@app.get('/')
def index(): return FileResponse(ROOT / 'web/index.html')


@app.get('/product/{parent_asin}')
def product_page(parent_asin: str = PathParam(pattern=r'^[A-Z0-9]{10}$')):
    return FileResponse(ROOT/'web/product.html')


@app.get('/api/health')
def health():
    generator = IntentGenerator()
    return {'ready':True, **metadata(), 'llm_configured':bool(generator.api_key), 'model':generator.model}


@app.get('/api/browse')
def browse(limit: int = Query(default=12,ge=1,le=50), include_uncertain: bool = True,
           category: str | None = Query(default=None,pattern=r'^(?:shirt|tshirt)$')):
    return {**catalog().search('SELECT parent_asin FROM shirts',limit=limit,include_uncertain=include_uncertain,category=category),
            'explanation':'Browse the catalog, ranked by price provenance and rating evidence.',
            'unsupported':[], 'mode':'catalog_browse'}


@app.get('/api/filters')
def filter_options(): return catalog().filter_options()


@app.get('/api/products/{parent_asin}')
def product_details(parent_asin: str = PathParam(pattern=r'^[A-Z0-9]{10}$')):
    product = catalog().product(parent_asin)
    if product is None: raise HTTPException(404,'This product is not in the catalog.')
    return product


SHADE_FAMILIES={'green':['green','dark green','lime','mint','sage','olive'],'blue':['blue','light blue','navy','indigo','denim','teal','turquoise'],
    'red':['red','maroon','burgundy','coral','rust'],'pink':['pink','hot pink','peach','plum'],'white':['white','cream'],
    'grey':['grey','charcoal','silver'],'yellow':['yellow','mustard','gold'],'brown':['brown','tan','khaki','beige','rust'],
    'purple':['purple','lavender','plum'],'orange':['orange','coral','rust','peach'],'black':['black','charcoal']}
_COLOR_TOKEN=re.compile(r"CONTAINS\('\|' \|\| LOWER\(COALESCE\(color, ''\)\) \|\| '\|', '\|([a-z ]+)\|'\)")


def with_shade_families(sql):
    """Widen each exact colour token to its shade family, e.g. green -> green, dark green, lime, mint, sage, olive."""
    changed=False
    def widen(m):
        nonlocal changed
        family=SHADE_FAMILIES.get(m[1])
        if not family or len(family)<2:return m[0]
        changed=True
        return '('+' OR '.join(f"CONTAINS('|' || LOWER(COALESCE(color, '')) || '|', '|{c}|')" for c in family)+')'
    out=_COLOR_TOKEN.sub(widen,sql or '')
    return out if changed else None


def without_price_cap(sql):
    """Return the SQL with upper price limits (price_inr_est < / <= N) removed, or None if there is none."""
    import sqlglot
    from sqlglot import exp
    tree=sqlglot.parse_one(sql,read='duckdb'); changed=False
    for node in list(tree.find_all(exp.LT,exp.LTE)):
        col=node.this if isinstance(node.this,exp.Column) else None
        if col is not None and col.name=='price_inr_est':
            node.replace(exp.true()); changed=True
    return tree.sql(dialect='duckdb') if changed else None


def llm_first():
    # LLM-first extraction is the default; LLM_FIRST=0 restores the rules-first order.
    return os.getenv('LLM_FIRST', '1').strip().lower() not in ('0', 'false', 'no')
_PLAN_CACHE = {}


def llm_plan(required_query):
    """Ask the language model for typed requirements and compile them.
    Returns (plan or None, model name or None). Errors and failed validation return None."""
    key = re.sub(r'\s+', ' ', required_query.strip().lower())
    use_cache = llm_first()
    if use_cache and key in _PLAN_CACHE:
        cached, model = _PLAN_CACHE[key]
        return ({**cached} if cached else None), model
    reload_env()
    generator = IntentGenerator(); guidance = metadata(); plan = None
    for _attempt in range(2):
        try:
            intent = generator.generate(required_query, guidance)
            plan = compile_intent(intent, required_query, metadata())
            break
        except (ValueError, LLMResponseError):
            # A bounded fresh interpretation; never repair values by guessing.
            guidance = {**metadata(), 'validation_feedback':
                'Your previous requirements failed validation. Copy evidence exactly; each value must occur in its evidence or be a documented alias. Never infer formal from collar. If unsure, return clarification.'}
        except LLMError:
            if not llm_first(): raise
            return None, None
    model = getattr(generator, 'last_model', None)
    if use_cache:
        if len(_PLAN_CACHE) > 5000: _PLAN_CACHE.clear()
        _PLAN_CACHE[key] = ({**plan} if plan else None, model)
    return plan, model


@app.post('/api/search')
def search(request: SearchRequest):
    started = time.perf_counter()
    try:
        selected=catalog().validate_selected_filters(request.filters.model_dump(exclude_none=True))
        query=request.query.strip()
        if not query and not selected: raise HTTPException(422,'Describe a shirt or T-shirt, or select an optional filter.')
        required_query,preferences=search_preferences(query)
        unavailable=unsupported_requirements(query)
        if unavailable:
            return {'sql':'','products':[],'total_matches':0,'unsupported':unavailable,
                    'mode':'unsupported','explanation':'These requested properties are not available in the recorded catalog.',
                    'elapsed_seconds':round(time.perf_counter()-started,3)}
        brands=[b['name'] for b in catalog().filter_options()['brands']]
        if query:
            reason=clarification_reason(query,brands)
            if reason:
                return {'sql':'','products':[],'total_matches':0,'unsupported':[],
                    'mode':'clarification','explanation':reason,'suggestions':SUGGESTIONS,
                    'selected_filters':selected,'elapsed_seconds':round(time.perf_counter()-started,3)}
        local = local_plan(required_query,brands) if query else None
        plan = None; plan_source = 'selected_filters'; llm_model = None
        LLM_FIRST = llm_first()
        if query and LLM_FIRST:
            # LLM-first: the model reads every request and extracts typed features;
            # the application validates them and builds the SQL itself.
            plan, llm_model = llm_plan(required_query)
            if plan is not None and local is not None and (plan.get('unsupported') or plan.get('clarification')):
                # Every word was recognised by the catalog rules, so a refusal or a
                # clarification from the model is an over-cautious reading.
                plan = None
            if plan is not None: plan_source = 'llm_extraction'
        if query and plan is None:
            if local is not None:
                plan, plan_source = local, ('rules_fallback' if LLM_FIRST else 'deterministic')
            elif not LLM_FIRST:
                plan, llm_model = llm_plan(required_query); plan_source = 'structured_intent'
            if plan is None:
                plan={'sql':'','unsupported':[],'clarification':
                      'Please rephrase your shirt or T-shirt requirements with a color, material, size or budget.'}
        if not query:plan = {
            'sql':'SELECT parent_asin FROM shirts','explanation':'Products matching your selected filters.','unsupported':[]}
        if plan.get('clarification'):
            return {'sql':'','products':[],'total_matches':0,'unsupported':[],
                    'mode':'clarification','explanation':plan['clarification'],'suggestions':SUGGESTIONS,
                    'selected_filters':selected,'elapsed_seconds':round(time.perf_counter()-started,3)}
        if plan['unsupported']:
            return {**plan,'total_matches':0,'products':[],'mode':'unsupported',
                    'elapsed_seconds':round(time.perf_counter()-started,3)}
        plan['sql'],enforced_fields=enforce_request_sql(plan['sql'],required_query,catalog().filter_columns,
            brands=brands,trusted_compiled=True)
        plan['sort']=requested_sort(query)
        requested_dominant=dominant_color_intent(required_query)
        if preferences or requested_dominant:
            plan['sql']=preference_filter_sql(plan['sql'],required_query,catalog().filter_columns)
        # Use the typo-normalized text, as every other request rule does.
        only_color,require_plain=single_color_intent(required_query)
        # Shirt vs T-shirt comes from the request wording, never from the model.
        category=category_intent(query) if query else None
        if selected.get('color') and re.search(r'\b(?:plain|solid)\b',query,re.I) and not re.search(r'\bnot\s+(?:plain|solid)\b',query,re.I):
            if only_color is None:only_color=selected['color']
            require_plain=True
        results = catalog().search(plan['sql'],request.limit,request.include_uncertain,sort=plan.get('sort','recommended'),
            only_color=only_color,require_plain=require_plain,selected_filters=selected,preferences=preferences,
            dominant_color=requested_dominant,category=category)
        explanation=plan['explanation']
        other_hint=''
        if category and not results.get('total_matches') and plan.get('sql'):
            # Nothing in the named garment type: say whether the other type has matches instead of leaving a dead end.
            other='shirt' if category=='tshirt' else 'tshirt'
            try:
                alt=catalog().search(plan['sql'],1,request.include_uncertain,only_color=only_color,require_plain=require_plain,
                    selected_filters={k:v for k,v in selected.items() if k!='category'},preferences=preferences,
                    dominant_color=requested_dominant,category=other).get('total_matches',0)
            except Exception:
                alt=0
            if alt:
                other_hint=f" No {'T-shirts' if category=='tshirt' else 'shirts'} match all of these requirements, but {alt} {'shirts' if other=='shirt' else 'T-shirts'} do. Search for {'a shirt' if other=='shirt' else 'a T-shirt'} to see them."
        cap=re.search(r'price_inr_est\s*<=?\s*([0-9.]+)',plan['sql'] or '')
        if cap and float(cap[1])<=MIN_PRICE_INR and not results.get('total_matches'):
            explanation+=f' Prices in this catalog start at ₹{MIN_PRICE_INR:g}, so nothing is available below that budget.'
        if category:explanation+=' Showing only '+('T-shirts' if category=='tshirt' else 'shirts (not T-shirts)')+', as named in your request.'
        explanation+=other_hint
        nearest=None
        if query and not results.get('total_matches') and plan.get('sql'):
            # No exact match: try clearly labelled near matches instead of a dead end.
            # 1) related shades of the requested colours, 2) just above the budget, 3) both.
            capped=cap and float(cap[1])>MIN_PRICE_INR
            shaded=with_shade_families(plan['sql'])
            no_cap=without_price_cap(plan['sql']) if capped else None
            tries=[(shaded,'related_shades'),(no_cap,'over_budget'),(without_price_cap(shaded) if shaded and capped else None,'related_shades_over_budget')]
            for relaxed,reason in tries:
                if not relaxed:continue
                try:
                    over=catalog().search(validate_sql(relaxed,catalog().filter_columns),request.limit,request.include_uncertain,
                        sort='lowest_price' if 'over_budget' in reason else plan.get('sort','recommended'),only_color=None,require_plain=require_plain,
                        selected_filters=selected,preferences=preferences,dominant_color=None,category=category)
                except Exception:
                    over=None
                if over and over.get('total_matches'):
                    nearest={'reason':reason,'total_matches':over['total_matches'],'products':over['products']}
                    prices=[p['price_inr_est'] for p in over['products'] if p.get('price_inr_est') is not None]
                    budget=f"₹{float(cap[1]):g}" if cap else ''
                    if reason=='related_shades':
                        note=' Nothing matches the exact colours. Closest matches in related shades (for example dark green for green) are shown below.'
                    elif reason=='over_budget':
                        note=f" Nothing matches within {budget}. Closest matches just above your budget are shown below, cheapest first (from ₹{min(prices):g})."
                    else:
                        note=f" Nothing matches the exact colours within {budget}. Closest matches in related shades just above your budget are shown below, cheapest first (from ₹{min(prices):g})."
                    explanation+=note
                    break
        if only_color:explanation+=f' Only products tagged solely {only_color} are included; mixed color tags are excluded.'
        if selected:explanation+=' Your selected filters are also required.'
        if results['requested_dominant_color']:
            explanation+=f" {results['requested_dominant_color'].capitalize()} must be the largest shade and cover at least 50% of saved shirt pixels; small accents and shadows do not qualify."
        if preferences:
            descriptions=[]
            if preferences.get('office'): descriptions.append('office-style evidence')
            if preferences.get('comfort'): descriptions.append('comfort wording and fabric/fit evidence')
            if plan['sort']=='recommended':
                explanation+=' Ranked using '+ ' and '.join(descriptions)+' from recorded listings; these are suitability signals, not guarantees.'
            else:
                explanation+=' Office/comfort signals are calculated from listings, but your explicitly requested sort takes priority; these are suitability signals, not guarantees.'
        if nearest:
            results={**results,'products':nearest['products'],'nearest_matches':{k:v for k,v in nearest.items() if k!='products'}}
        return {**results,'explanation':explanation,'unsupported':[], 'mode':'llm_sql' if query else 'catalog_filters',
                'plan_source':plan_source,
                'llm_model':llm_model,
                'enforced_fields':enforced_fields,
                'elapsed_seconds':round(time.perf_counter()-started,3)}
    except LLMError as exc: raise HTTPException(503,str(exc)) from exc
    except ValueError as exc: raise HTTPException(422,str(exc)) from exc
    except duckdb.Error as exc:
        # SQL execution fails explicitly; never silently rerun an unfiltered query.
        raise HTTPException(422,'Generated SQL could not run against the catalog. Try rephrasing your request.') from exc
