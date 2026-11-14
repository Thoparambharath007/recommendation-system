"""LLM-first extraction: the model reads every request, the app validates and builds SQL,
and the catalog rules are the fallback and the guard against over-cautious refusals."""
import os, sys, unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / '.vendor'))
from fastapi.testclient import TestClient
import app as app_module
from app import app
from llm_sql import LLMError


def intent(filters=(), unsupported=(), clarification=None):
    return {'filters': list(filters), 'unsupported': list(unsupported), 'clarification': clarification}


def cond(field, values, evidence, op='eq'):
    return {'field': field, 'operator': op, 'values': values, 'evidence': evidence}


class LLMFirstTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict('os.environ', {'LLM_FIRST': '1'}); self.env.start(); self.addCleanup(self.env.stop)
        app_module._PLAN_CACHE.clear()

    def post(self, client, query):
        r = client.post('/api/search', json={'query': query, 'limit': 5})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_model_extraction_is_used_for_every_query(self):
        with patch('app.IntentGenerator.generate', return_value=intent([cond('color', ['black'], 'black')])) as g, TestClient(app) as client:
            data = self.post(client, 'black shirt')
        self.assertEqual(g.call_count, 1)
        self.assertEqual(data['plan_source'], 'llm_extraction')
        self.assertTrue(all(p['category'] == 'shirt' for p in data['products']))

    def test_model_refusal_is_overridden_when_every_word_is_known(self):
        with patch('app.IntentGenerator.generate', return_value=intent(unsupported=['budget friendly'])), TestClient(app) as client:
            data = self.post(client, 'budget friendly shirt')
        self.assertEqual(data['plan_source'], 'rules_fallback')
        self.assertGreater(data['total_matches'], 0)
        self.assertEqual(data['sort'], 'lowest_price')

    def test_provider_outage_falls_back_to_rules(self):
        with patch('app.IntentGenerator.generate', side_effect=LLMError('Provider unavailable')), TestClient(app) as client:
            data = self.post(client, 'black shirt size M')
        self.assertEqual(data['plan_source'], 'rules_fallback')
        self.assertGreater(data['total_matches'], 0)

    def test_repeated_query_uses_cache(self):
        with patch('app.IntentGenerator.generate', return_value=intent([cond('color', ['white'], 'white')])) as g, TestClient(app) as client:
            self.post(client, 'white tshirt'); self.post(client, 'white tshirt')
        self.assertEqual(g.call_count, 1)

    def test_model_cannot_add_unrequested_values(self):
        # 'blue' has no evidence in the request, so the plan fails validation and the rules answer instead.
        with patch('app.IntentGenerator.generate', return_value=intent([cond('color', ['blue'], 'blue')])), TestClient(app) as client:
            data = self.post(client, 'black shirt')
        self.assertEqual(data['plan_source'], 'rules_fallback')
        self.assertNotIn('blue', data['sql'])


if __name__ == '__main__':
    unittest.main()
