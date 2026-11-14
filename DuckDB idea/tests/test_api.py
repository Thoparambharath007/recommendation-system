import os
os.environ.setdefault('LLM_FIRST', '0')  # these tests cover the rules-first order; see test_llm_first.py
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from fastapi.testclient import TestClient
from app import app
from query_engine import Catalog


class APITests(unittest.TestCase):
    def test_pink_full_sleeve_budget_regression(self):
        with patch('app.IntentGenerator.generate',side_effect=AssertionError('deterministic plan expected')),patch('app.catalog',return_value=Catalog(ROOT/'data/shirts_master.parquet')),TestClient(app) as client:
            response=client.post('/api/search',json={'query':'plain pink shirt full sleeve under 1200','limit':50})
            self.assertEqual(response.status_code,200,response.text)
            data=response.json()
            self.assertTrue({'B005CHVJJ2','B005CHVJQK','B005CHVK50'} & {p['parent_asin'] for p in data['products']})
            self.assertEqual(len(data['products']),len({p['image_url'] for p in data['products']}))
            self.assertTrue(all(p['sleeve']=='full' and p['color']=='pink' and p['pattern']=='plain' and p['price_inr_est']<1200 for p in data['products']))

    def test_plain_black_rejects_mixed_colors_even_when_llm_uses_contains(self):
        with patch('app.IntentGenerator.generate',side_effect=AssertionError('deterministic plan expected')),TestClient(app) as client:
            data=client.post('/api/search',json={'query':'plain black shirt uder 1500','limit':50}).json()
            self.assertGreater(data['total_matches'],0)
            self.assertTrue(all(p['color']=='black' and p['pattern']=='plain' and p['price_inr_est']<1500 for p in data['products']))

    def test_real_catalog_health_and_browse(self):
        with TestClient(app) as client:
            health = client.get('/api/health').json()
            # 19,834 shirt photos + 119,363 verified T-shirt photos, minus listings
            # priced below the app minimum (MIN_PRICE_INR, 120 rupees).
            self.assertEqual(health['products'],19834+119363-2)
            self.assertEqual(health['recorded_listing_options'],32987+158000-3)
            self.assertLessEqual(health['searchable_by_category']['tshirt'],119363)
            browse = client.get('/api/browse?limit=3')
            self.assertEqual(browse.status_code,200)
            self.assertEqual(len(browse.json()['products']),3)
            self.assertIn('image_url',browse.json()['products'][0])
            self.assertEqual(client.get('/').status_code,200)

    def test_llm_sql_is_validated_before_real_duckdb_search(self):
        plan = dict(sql="SELECT parent_asin FROM shirts WHERE contains('|' || color || '|','|maroon|')",
                    explanation='Maroon shirts',unsupported=[])
        with patch('app.IntentGenerator.generate',side_effect=AssertionError('deterministic plan expected')), TestClient(app) as client:
            response = client.post('/api/search',json={'query':'maroon shirts','limit':5})
            self.assertEqual(response.status_code,200,response.text)
            data = response.json()
            self.assertGreater(data['total_matches'],0)
            self.assertTrue(all('maroon' in x['color'].split('|') for x in data['products']))
        with patch('app.local_plan',return_value=None), patch('app.IntentGenerator.generate',return_value={**plan,'sql':"SELECT parent_asin FROM read_csv('secret')"}), TestClient(app) as client:
            result=client.post('/api/search',json={'query':'shirts'})
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()['mode'],'clarification')

    def test_unsupported_attribute_does_not_silently_drop_filter(self):
        with patch('app.IntentGenerator.generate',side_effect=AssertionError('deterministic plan expected')), TestClient(app) as client:
            data = client.post('/api/search',json={'query':'black shirt with white buttons'}).json()
            self.assertEqual(data['products'],[])
            self.assertEqual(data['unsupported'],['button color'])

    def test_invalid_input(self):
        with TestClient(app) as client:
            self.assertEqual(client.post('/api/search',json={'query':''}).status_code,422)
            self.assertEqual(client.post('/api/search',json={'query':'shirts','limit':10000}).status_code,422)


if __name__=='__main__':unittest.main()
