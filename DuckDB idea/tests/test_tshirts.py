import os
os.environ.setdefault('LLM_FIRST', '0')  # these tests cover the rules-first order; see test_llm_first.py
"""T-shirts share the shirt search pipeline but are a separate, request-named category."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fastapi.testclient import TestClient
from app import app
from request_policy import category_intent
from request_guard import explicit_constraints
from query_contract import local_plan


class CategoryWordingTests(unittest.TestCase):
    def test_request_names_the_garment(self):
        for query, expected in [('black t-shirt', 'tshirt'), ('graphic tee under 800', 'tshirt'), ('white tshirt', 'tshirt'),
                                ('tee shirt navy', 'tshirt'), ('black shirt', 'shirt'), ('button down', 'shirt'),
                                ('shirt not t-shirt', 'shirt'), ('not a t-shirt', 'shirt'), ('t-shirt or shirt', None),
                                ('black under 1000', None), ('golf tee time', None)]:
            self.assertEqual(category_intent(query), expected, query)

    def test_tshirt_attributes_are_explicit_constraints(self):
        filters = explicit_constraints('grey v-neck t-shirt with pocket 3/4 sleeve')
        self.assertEqual(filters['neckline'], "(neckline = 'v_neck')")
        self.assertEqual(filters['sleeve'], "(sleeve = 'three_quarter')")
        self.assertEqual(filters['pocket'], "(pocket IN ('single', 'double'))")
        self.assertEqual(explicit_constraints('tie dye tee')['pattern'], "(pattern = 'tie_dye')")
        self.assertEqual(explicit_constraints('crew neck tee')['neckline'], "(neckline = 'crew')")

    def test_brand_names_that_repeat_attribute_words_are_not_inferred(self):
        brands = ['Tee', 'Dye', 'Tie Dye', 'Black', 'Hanes']
        self.assertNotIn('brand', explicit_constraints('graphic tee under 800', brands))
        self.assertNotIn('brand', explicit_constraints('tie dye t-shirt', brands))
        self.assertIn('hanes', explicit_constraints('Hanes white t-shirt', brands)['brand'])
        self.assertIn("pattern = 'tie_dye'", local_plan('tie dye t-shirt', brands)['sql'])
        self.assertIn("'tee'", explicit_constraints('brand Tee t-shirt', brands)['brand'])


class TshirtSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.patcher = patch('app.IntentGenerator.generate', side_effect=AssertionError('deterministic plan expected'))
        cls.patcher.start()
        cls.client = TestClient(app).__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.patcher.stop()

    def search(self, query, **extra):
        response = self.client.post('/api/search', json={'query': query, 'limit': 50, **extra})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_plain_black_tshirt_is_only_single_colour_plain_tshirts(self):
        data = self.search('plain black t-shirt')
        self.assertGreater(data['total_matches'], 0)
        self.assertEqual(data['category'], 'tshirt')
        self.assertTrue(all(p['category'] == 'tshirt' and p['color'] == 'black' and p['pattern'] == 'plain' for p in data['products']))

    def test_shirt_wording_excludes_tshirts(self):
        data = self.search('black shirt')
        self.assertTrue(data['products'])
        self.assertTrue(all(p['category'] == 'shirt' for p in data['products']))

    def test_neckline_sleeve_and_design(self):
        data = self.search('grey v-neck t-shirt')
        self.assertTrue(data['products'])
        self.assertTrue(all(p['neckline'] == 'v_neck' and 'grey' in p['color'].split('|') for p in data['products']))
        data = self.search('3/4 sleeve raglan tee')
        self.assertTrue(data['products'])
        self.assertTrue(all(p['sleeve'] == 'three_quarter' and p['pattern'] == 'raglan' for p in data['products']))

    def test_unnamed_garment_searches_both_and_selected_category_filters(self):
        both = self.search('black under 1000')
        self.assertIsNone(both['category'])
        only = self.search('black under 1000', filters={'category': 'shirt'})
        self.assertTrue(all(p['category'] == 'shirt' for p in only['products']))
        self.assertLess(only['total_matches'], both['total_matches'])
        options = self.client.get('/api/filters').json()
        self.assertEqual(options['categories'], ['shirt', 'tshirt'])
        self.assertIn('v_neck', options['necklines'])
        self.assertIn('three_quarter', options['sleeves'])

    def test_tshirt_details_page_data(self):
        tee = self.search('plain black t-shirt')['products'][0]
        details = self.client.get('/api/products/' + tee['parent_asin']).json()
        self.assertEqual(details['category'], 'tshirt')
        self.assertIn('color_label', details)
        self.assertIsInstance(details['features'], list)


if __name__ == '__main__':
    unittest.main()
