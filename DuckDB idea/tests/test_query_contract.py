import os
os.environ.setdefault('LLM_FIRST', '0')  # these tests cover the rules-first order; see test_llm_first.py
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app
from query_contract import local_plan, unsupported_requirements

class ContractTests(unittest.TestCase):
    def test_material_routes_and_direction(self):
        for material in ['jersey','canvas','chambray','twill','wool','lyocell']:
            p=local_plan('Show me '+material+' shirts',[])
            self.assertIsNotNone(p);self.assertIn(';'+material+';',p['sql'])
        self.assertIn("'horizontal_stripes'",local_plan('Show me horizontal striped shirts',[])['sql'])
        self.assertNotIn('vertical_stripes',local_plan('Show me horizontal striped shirts',[])['sql'])
        self.assertIn("'other'",local_plan('Show me other pattern shirts',[])['sql'])
    def test_sort_size_budget_and_brand(self):
        self.assertIn('sizes',local_plan('pure white shirt size L under 2000 rupees',[])['sql'])
        p=local_plan('Show me the cheapest cotton shirts',[])
        self.assertEqual(p['sort'],'lowest_price')
        self.assertIn('<= 1200',local_plan('cotton size M budget no more than 1200 rupees',[])['sql'])
        self.assertIn("'aiyino'",local_plan('Show me Aiyino shirts',['Aiyino'])['sql'])
    def test_unknown_terms_do_not_silently_disappear(self):
        self.assertIsNone(local_plan('black shirt with spread collar',[]))
        self.assertIsNone(local_plan('shirt with magical properties',[]))
        self.assertIsNone(local_plan('black cotton or white linen shirts',[]))
    def test_rating_does_not_drop_budget(self):
        p=local_plan('shirts rated at least 4 stars under 1500 rupees',[])
        self.assertIn('average_rating >= 4',p['sql']);self.assertIn('price_inr_est < 1500',p['sql'])
    def test_without_pockets_is_preserved(self):
        self.assertIn("pocket = 'no'", local_plan('shirts without pockets', [])['sql'])

    def test_simple_negation_does_not_depend_on_model(self):
        self.assertIn('NOT (',local_plan('Show me shirts that are not black',[])['sql'])

    def test_material_brand_collision_does_not_invent_brand_constraint(self):
        p=local_plan('Show me cotton or linen shirts under 2000',['Cotton'])
        self.assertIsNotNone(p)
        self.assertNotIn('brand',p['sql'])
        self.assertIn(';cotton;',p['sql']);self.assertIn(';linen;',p['sql'])

    def test_reviewed_typos_are_normalized_before_compilation(self):
        from request_policy import search_preferences
        for q,value in [('cottn shirt size m','cotton'),('shws me florl shirts','floral'),('chekered shirt under 1500','checked_plaid')]:
            normalized,_=search_preferences(q)
            plan=local_plan(normalized,[])
            self.assertIsNotNone(plan,q)
            self.assertIn(value,plan['sql'])

    def test_qualified_fit_is_not_relaxed(self):
        for fit in ['extra slim fit','super slim fit','tapered','athletic fit']:
            self.assertIn("'"+fit+"'",local_plan('Show me '+fit+' shirts',[])['sql'])
    def test_unavailable_requirements(self):
        for q in ['shirt delivered tomorrow','in-stock black shirts only','black shirt with red buttons','waterproof wrinkle-free shirt','100% cotton shirt','Certified organic cotton shirts','shirt size 15','sleeveless shirt']:
            self.assertTrue(unsupported_requirements(q),q)
        self.assertFalse(unsupported_requirements('cotton button down shirt'))
    def test_common_query_and_refusal_bypass_provider(self):
        with patch('app.IntentGenerator.generate',side_effect=AssertionError('provider should not be needed')),TestClient(app) as c:
            r=c.post('/api/search',json={'query':'Show me jersey shirts','limit':3})
            self.assertEqual(r.status_code,200,r.text)
            for p in r.json()['products']:self.assertIn('jersey',(p['fabric'] or '').split(';'))
            r=c.post('/api/search',json={'query':'shirt delivered tomorrow'})
            self.assertEqual(r.json()['mode'],'unsupported');self.assertEqual(r.json()['products'],[])

if __name__=='__main__':unittest.main()
