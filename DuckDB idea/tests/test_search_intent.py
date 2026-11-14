import os
os.environ.setdefault('LLM_FIRST', '0')  # these tests cover the rules-first order; see test_llm_first.py
import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import app
from search_intent import IntentGenerator, compile_intent, parse_intent
from llm_sql import LLMError


def payload(filters=None, **kwargs):
    return dict(filters=filters or [], unsupported=[], clarification=None, **kwargs)


def condition(field, values, evidence, operator='eq'):
    return dict(field=field, operator=operator, values=values, evidence=evidence)


class IntentTests(unittest.TestCase):
    def test_compiler_escapes_text_and_has_no_model_sql(self):
        q="shirts by O'Brien"
        p=compile_intent(payload([condition('brand',["O'Brien"],"O'Brien")]),q)
        self.assertIn("o''brien",p['sql'])
        self.assertNotIn('OBrien',p['sql'])
        with self.assertRaises(ValueError):
            compile_intent({**payload(), 'sql':'DROP TABLE shirts'},q)

    def test_invalid_fields_operators_values_and_evidence_rejected(self):
        for c in [condition('secret',['x'],'black'),condition('color',['black'],'missing'),
                  condition('fabric',['cotton'],'black'),condition('price_inr_est',[True],'black'),
                  condition('price_inr_est',[float('inf')],'black'),
                  condition('price_inr_est',[-10],'-10'),
                  condition('color',['black'],'black','DROP')]:
            with self.subTest(c=c),self.assertRaises(ValueError):
                compile_intent(payload([c]),'black shirts -10')

    def test_boolean_material_and_numeric_compilation(self):
        q='cotton or linen shirts under 1500 rupees not black'
        p=compile_intent(payload([
            condition('fabric',['cotton','linen'],'cotton or linen','any'),
            condition('color',['black'],'not black','not_any'),
            condition('price_inr_est',[1500],'under 1500 rupees','lt')]),q)
        self.assertIn(' OR ',p['sql']);self.assertIn('NOT (',p['sql'])
        self.assertIn('price_inr_est < 1500',p['sql'])

    def test_numeric_field_and_direction_must_match_the_request(self):
        for c in [condition('average_rating',[4],'at least 4 stars','lt'),
                  condition('price_usd',[4],'at least 4 stars','gte')]:
            with self.subTest(c=c),self.assertRaises(ValueError):
                compile_intent(payload([c]),'shirts with at least 4 stars')

    def test_style_polarity_cannot_be_reversed_by_short_evidence(self):
        with self.assertRaises(ValueError):
            compile_intent(payload([condition('style',['casual'],'casual')]),'shirts not casual')

    def test_enforcement_covers_omitted_style_brand_rating_and_word_size(self):
        from request_guard import enforce_request_sql
        from query_engine import Catalog
        sql,fields=enforce_request_sql('SELECT parent_asin FROM shirts',
            'black casual Nike shirts in Medium with at least 4 stars',Catalog().filter_columns,brands=['Nike'])
        for field in ['color','style','brand','sizes','average_rating']:
            self.assertIn(field,fields)
        self.assertNotIn('price_inr_est',sql)

    def test_brand_alternatives_and_rating_counts_survive_enforcement(self):
        from request_guard import explicit_constraints
        f=explicit_constraints('Calvin Klein or Tommy Hilfiger shirts with at least 4 ratings',brands=['Calvin Klein','Tommy Hilfiger'])
        self.assertIn(' OR ',f['brand'])
        self.assertIn('calvin klein',f['brand']);self.assertIn('tommy hilfiger',f['brand'])
        self.assertEqual(f['rating_number'],'rating_number >= 4')
        self.assertNotIn('average_rating',f)

    def test_empty_unknown_intent_cannot_browse(self):
        p=compile_intent(payload(),'shirts with magical properties')
        self.assertTrue(p['clarification']);self.assertEqual(p['sql'],'')

    def test_unsupported_or_clarification_never_runs_sql(self):
        for d in [dict(filters=[],unsupported=['collar certification'],clarification=None),
                  dict(filters=[],unsupported=[],clarification='Which size?')]:
            p=compile_intent(d,'shirt with collar certification')
            self.assertEqual(p['sql'],'')

    def test_parse_json_rejects_sql_and_wrong_types(self):
        self.assertEqual(parse_intent(json.dumps(payload()))['filters'],[])
        for raw in ['null','[]','not JSON',json.dumps({'sql':'SELECT * FROM shirts'}),
                    json.dumps({**payload(),'filters':'black'})]:
            with self.assertRaises(ValueError):parse_intent(raw)

    def test_live_search_uses_intent_not_legacy_sql_generator(self):
        d=payload([condition('color',['black'],'black')])
        with patch('app.local_plan',return_value=None),patch('app.IntentGenerator.generate',return_value=d),TestClient(app) as client:
            r=client.post('/api/search',json={'query':'black shirts','limit':3})
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()['plan_source'],'structured_intent')
            self.assertGreater(r.json()['total_matches'],0)
            self.assertTrue(all('black' in p['color'].split('|') for p in r.json()['products']))

    def test_invalid_intent_asks_for_clarification_without_searching(self):
        with patch('app.local_plan',return_value=None),patch('app.IntentGenerator.generate',return_value={'sql':'SELECT 1'}),TestClient(app) as client:
            r=client.post('/api/search',json={'query':'black shirts'})
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()['mode'],'clarification')
            self.assertEqual(r.json()['products'],[])

    def test_invalid_grounding_has_one_bounded_correction_attempt(self):
        bad=payload([condition('fabric',['cotton'],'black')])
        good=payload([condition('color',['black'],'black')])
        with patch('app.local_plan',return_value=None),patch('app.IntentGenerator.generate',side_effect=[bad,good]) as generate,TestClient(app) as client:
            r=client.post('/api/search',json={'query':'black shirts'})
            self.assertEqual(r.status_code,200,r.text)
            self.assertGreater(r.json()['total_matches'],0)
            self.assertEqual(generate.call_count,2)

    def test_malformed_provider_json_is_retried_once_then_clarified(self):
        from llm_sql import LLMResponseError
        with patch('app.local_plan',return_value=None),patch('app.IntentGenerator.generate',side_effect=LLMResponseError('Invalid JSON')) as generate,TestClient(app) as client:
            r=client.post('/api/search',json={'query':'black shirts'})
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()['mode'],'clarification')
            self.assertEqual(generate.call_count,2)

    def test_provider_outage_is_not_disguised_as_an_empty_catalog(self):
        with patch('app.local_plan',return_value=None),patch('app.IntentGenerator.generate',side_effect=LLMError('Provider unavailable')),TestClient(app) as client:
            r=client.post('/api/search',json={'query':'black shirts'})
            self.assertEqual(r.status_code,503,r.text)

    def test_provider_uses_requirements_prompt_and_validates_response(self):
        class Response:
            status_code=200
            def json(self):return {'choices':[{'message':{'content':json.dumps(payload([condition('color',['black'],'black')]))}}]}
        class Session:
            def post(self,url,**kwargs):self.sent=kwargs['json'];return Response()
        session=Session()
        result=IntentGenerator(base_url='https://example.com/v1',api_key='fixture',model='fixture',session=session).generate('black shirts',{})
        self.assertEqual(result['filters'][0]['field'],'color')
        self.assertIn('Never output SQL',session.sent['messages'][0]['content'])
        self.assertNotIn('sql_example',session.sent['messages'][0]['content'])
        self.assertEqual(session.sent['temperature'],0)

    def test_unavailable_and_ambiguous_intents_return_no_products(self):
        for d,mode in [(dict(filters=[],unsupported=['certification'],clarification=None),'unsupported'),
                       (payload(),'clarification')]:
            with patch('app.local_plan',return_value=None),patch('app.IntentGenerator.generate',return_value=d),TestClient(app) as client:
                r=client.post('/api/search',json={'query':'shirts with magical properties'})
                self.assertEqual(r.status_code,200,r.text)
                self.assertEqual(r.json()['mode'],mode)
                self.assertEqual(r.json()['products'],[])

    def test_sql_metacharacters_are_data_not_executable_code(self):
        value="x'); DROP TABLE shirts; --"
        p=compile_intent(payload([condition('brand',[value],value)]),value)
        from query_engine import validate_sql, Catalog
        validate_sql(p['sql'],Catalog().filter_columns)
        self.assertEqual(Catalog().search(p['sql'])['total_matches'],0)


if __name__=='__main__':unittest.main()
