"""Regression tests for the bugs fixed in the 2026-11-27 code review."""
import sys, unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / '.vendor'))

from fastapi.testclient import TestClient
import app as app_module
from app import app
from llm_sql import LLMError
from query_contract import local_plan
from query_relevance import clarification_reason
from request_guard import explicit_constraints, brand_matches, neckline_value
from request_policy import category_intent, normalize_typos, search_preferences

BRANDS = ['Brand', 'Other', 'Me', 'NOT', 'JUST', 'Work', 'REAL', 'Pure', 'Fashion', 'XL', '24', 'It', 'Levi\'s', 'COOFANDY']


class UnitFixes(unittest.TestCase):
    def test_joined_neckline_words_do_not_crash(self):
        for text, value in [('vneck', 'v_neck'), ('crewneck', 'crew'), ('turtleneck', 'mock_neck'),
                            ('roundneck', 'crew'), ('v-neck', 'v_neck'), ('scoop neck', 'scoop')]:
            self.assertEqual(neckline_value(text), value)
            self.assertIn(value, explicit_constraints('black ' + text + ' tshirt')['neckline'])

    def test_common_words_are_not_brands(self):
        for query in ['show me a black shirt', 'i just want a white shirt', 'black shirt for work',
                      'real black shirt', 'not cheap black shirt', 'pure cotton white shirt',
                      'fashion tee black', 'black shirt size XL', 'show me other options', 'white shirt under 24 dollars', 'it is a blue shirt']:
            self.assertEqual(brand_matches(query, BRANDS), [], query)
            self.assertNotIn('brand', explicit_constraints(query, BRANDS), query)

    def test_real_brands_still_match(self):
        self.assertEqual([m.group() for m in brand_matches('blue COOFANDY shirt', BRANDS)], ['COOFANDY'])
        self.assertEqual([m.group() for m in brand_matches("levi's denim shirt", BRANDS)], ["levi's"])
        # A common-word brand is used when written as a brand or typed on its own.
        self.assertEqual(len(brand_matches('brand Work black shirt', BRANDS)), 1)
        self.assertEqual(len(brand_matches('Fashion', BRANDS)), 1)
        # Garment and size words are never brands unless written as "brand X".
        self.assertEqual(brand_matches('tee', BRANDS + ['Tee']), [])
        self.assertEqual(brand_matches('XL', BRANDS), [])
        self.assertEqual([m.group() for m in brand_matches('brand Tee shirts', BRANDS + ['Tee'])], ['Tee'])

    def test_sleeve_shorthand_is_not_two_sizes(self):
        long = explicit_constraints('L/S shirt black')
        self.assertEqual(long['sleeve'], "(sleeve = 'full')"); self.assertNotIn('sizes', long)
        short = explicit_constraints('S/S white tee')
        self.assertEqual(short['sleeve'], "(sleeve = 'half')"); self.assertNotIn('sizes', short)
        self.assertIn("'|m|'", explicit_constraints('black shirt size M')['sizes'])

    def test_occasion_words_are_not_hard_filters(self):
        for query in ['white shirt for party', 'black shirt for a wedding party', 'red shirt for a birthday']:
            self.assertNotIn('style', explicit_constraints(query), query)
            plan = local_plan(query, [])
            self.assertIsNotNone(plan, query)
            self.assertNotIn('party', plan['sql'])
        # Real style words still filter.
        self.assertIn('formal', explicit_constraints('white formal shirt')['style'])

    def test_negated_budget_comparisons(self):
        self.assertEqual(explicit_constraints('coral tee not above 500 rupees')['price_inr_est'], 'price_inr_est <= 500')
        self.assertEqual(explicit_constraints('black shirt not under 800')['price_inr_est'], 'price_inr_est >= 800')
        self.assertEqual(explicit_constraints('black shirt no more than 900')['price_inr_est'], 'price_inr_est <= 900')
        with self.assertRaises(ValueError):
            explicit_constraints('shirt except under 500')

    def test_typos_reach_the_relevance_gate_and_garment_type(self):
        self.assertEqual(normalize_typos('blck tshrt'), 'black t-shirt')
        self.assertIsNone(clarification_reason(normalize_typos('blck tshrt')))
        self.assertEqual(category_intent(normalize_typos('gren teeshirt')), 'tshirt')


class StressTestFixes(unittest.TestCase):
    def test_single_colour_keeps_tshirt_designs(self):
        from query_engine import FILTER_COLUMNS
        from request_policy import preference_filter_sql
        for design, value in [('tie dye', 'tie_dye'), ('ringer', 'ringer'), ('raglan', 'raglan'), ('slogan', 'text_print'),
                              ('small logo', 'small_logo'), ('all over print', 'all_over_print'), ('tiedye', 'tie_dye')]:
            query = 'red ' + design + ' tee'
            sql = local_plan(query, [])['sql']
            self.assertIn(value, preference_filter_sql(sql, query, FILTER_COLUMNS), query)

    def test_rules_ignore_polite_and_context_words(self):
        for query in ['pls show lavender shirt less than 1500 rupees?', 'grey crew neck tee within 1200 for daily wear',
                      "I'm searching for mustard T-Shirt please", 'white checked shirt up to 2000 for my brother',
                      'rayon 3/4 sleeve tee between 500 and 1000 asap', 'suggest me plain denim shirt M size',
                      'get me green polyester tshirt', 'can you find flannel crewneck short sleeve tee']:
            self.assertIsNotNone(local_plan(query, []), query)
        self.assertIsNone(local_plan('shirt with anime print', []))

    def test_hinglish_words_and_budgets(self):
        self.assertEqual(normalize_typos('lal tshirt 500 tak'), 'red tshirt up to 500')
        self.assertEqual(normalize_typos('neela shirt 1,200 rs ke andar'), 'blue shirt under 1,200 rupees')
        for query in ['mujhe black shirt chahiye 1000 ke andar', 'safed shirt dikhao', 'mere bhai ke liye blue tshirt',
                      'cotton shirt ₹800 se kam', 'white tee dikha do yaar']:
            self.assertIsNotNone(local_plan(search_preferences(query)[0], []), query)
        self.assertIn('price_inr_est < 1000', local_plan(search_preferences('mujhe black shirt chahiye 1000 ke andar')[0], [])['sql'])

    def test_other_scripts_get_an_english_hint(self):
        for query in ['काली शर्ट', 'నల్ల షర్ట్', '黑色衬衫']:
            self.assertIn('English', clarification_reason(query))
        self.assertIsNone(clarification_reason('café shirt'))

    def test_print_words_are_valid_design_evidence(self):
        from search_intent import compile_intent
        plan = compile_intent({'filters': [{'field': 'pattern', 'operator': 'not_any', 'values': ['graphic_print', 'text_print'],
                               'evidence': 'without print'}], 'unsupported': [], 'clarification': None}, 'tshirt without print')
        self.assertIn('NOT', plan['sql'])

    def test_without_print_means_plain(self):
        from search_intent import compile_intent
        for query in ['tshirt without print', 'white tee no logo', 'non printed tee']:
            self.assertEqual(explicit_constraints(query)['pattern'], "(pattern = 'plain')", query)
            self.assertIsNotNone(local_plan(query, []), query)
        plan = compile_intent({'filters': [{'field': 'pattern', 'operator': 'eq', 'values': ['plain'], 'evidence': 'without print'}],
                               'unsupported': [], 'clarification': None}, 'tshirt without print')
        self.assertIn("'plain'", plan['sql'])

    def test_full_hands_and_half_hands_mean_sleeves(self):
        from search_intent import compile_intent
        self.assertEqual(explicit_constraints('plain black shirt under 2000 rupees full hands')['sleeve'], "(sleeve = 'full')")
        self.assertEqual(explicit_constraints('half hand white shirt')['sleeve'], "(sleeve = 'half')")
        self.assertEqual(explicit_constraints('long hands shirt')['sleeve'], "(sleeve = 'full')")
        self.assertIsNotNone(local_plan('plain black shirt under 2000 rupees full hands', []))
        # The LLM's answer for "full hands" passes the evidence check.
        plan = compile_intent({'filters': [{'field': 'sleeve', 'operator': 'eq', 'values': ['full'], 'evidence': 'long hands'}],
                               'unsupported': [], 'clarification': None}, 'black shirt long hands')
        self.assertIn("'full'", plan['sql'])

    def test_everyday_shopping_words(self):
        cases = {
            'plain black shirt under 2000 rupees full hands': 'plain black shirt under 2000 rupees full sleeve',
            'half shirt white': 'half sleeve shirt white', 'quarter sleeve tee': '3/4 sleeve tee',
            'black shirt upto 1000': 'black shirt up to 1000', 'white tee under 2k': 'white tee under 2000',
            'shirt below 1.5k': 'shirt below 1500', 'black shirt under 1000/-': 'black shirt under 1000',
            'white shirt 1000 rs max': 'white shirt up to 1000', 'black shirt below rupees 900': 'black shirt below 900 rupees',
            'orange tee less than 1500 rupees 3XL': 'orange tee less than 1500 rupees 3XL',
            'wine colour shirt': 'burgundy colour shirt', 'off white shirt': 'cream shirt', 'royal blue shirt': 'blue shirt',
            'dark grey shirt': 'charcoal shirt', 'lining shirt blue': 'striped shirt blue', 'dotted shirt': 'polka dot shirt',
            'jeans shirt': 'denim shirt', 'black tee double XL': 'black tee XXL', 'free size tshirt': 'One Size tshirt',
            'gents black shirt': 'men black shirt', 'dry fit tee': 'polyester tee', 'dri-fit tee': 'polyester tee', 'three quarter sleeve tee': 'three quarter sleeve tee',
            'light blue shirt': 'light blue shirt', 'blue jeans': 'blue jeans'}
        for raw, expected in cases.items():
            self.assertEqual(normalize_typos(raw), expected, raw)
        for query in ['white half hands round neck tee upto 500', 'wine colour full sleeve shirt under 2k',
                      'navy lining shirt medium size max 1200', 'jeans shirt full hands below 1500/-', 'plain black tee double XL under 1k']:
            self.assertIsNotNone(local_plan(search_preferences(query)[0], []), query)

    def test_tee_up_to_a_budget_is_a_tshirt(self):
        self.assertEqual(category_intent('cream full sleeve tee up to 2000 for my brother'), 'tshirt')
        self.assertEqual(category_intent('golf shirt to tee up in'), 'shirt')


class ApiFixes(unittest.TestCase):
    def setUp(self):
        app_module._PLAN_CACHE.clear()
        # Other test modules default LLM_FIRST to 0 for the whole run; these tests cover LLM-first.
        env = patch.dict('os.environ', {'LLM_FIRST': '1'}); env.start(); self.addCleanup(env.stop)

    def search(self, client, query):
        r = client.post('/api/search', json={'query': query, 'limit': 3})
        self.assertEqual(r.status_code, 200, query + ': ' + r.text)
        return r.json()

    def test_rules_path_answers_fixed_queries(self):
        with patch('app.IntentGenerator.generate', side_effect=LLMError('offline')), TestClient(app) as client:
            for query in ['black vneck tshirt', 'white crewneck tee', 'show me a black shirt', 'blck tshrt',
                          'white shirt for party', 'red tie dye tee', 'pls show black shirt for my brother']:
                data = self.search(client, query)
                self.assertEqual(data['mode'], 'llm_sql', query)
                self.assertGreater(data['total_matches'], 0, query)
                self.assertNotIn("brand", data['sql'].lower(), query)
            self.assertEqual(self.search(client, 'blck tshrt')['category'], 'tshirt')
            tie_dye = self.search(client, 'red tie dye tee')
            self.assertTrue(all(p['pattern'] == 'tie_dye' for p in tie_dye['products']))

    def test_plan_cache_depends_on_the_model(self):
        calls = []
        def fake(self_, query, schema):
            calls.append(self_.model)
            return {'filters': [{'field': 'color', 'operator': 'eq', 'values': ['white'], 'evidence': 'white'}],
                    'unsupported': [], 'clarification': None}
        with patch('app.IntentGenerator.generate', fake), patch('app.reload_env'), TestClient(app) as client:
            with patch.dict('os.environ', {'LLM_MODEL': 'model-a', 'LLM_API_KEY': 'x'}):
                self.search(client, 'white tshirt'); self.search(client, 'white tshirt')
            with patch.dict('os.environ', {'LLM_MODEL': 'model-b', 'LLM_API_KEY': 'x'}):
                self.search(client, 'white tshirt')
        self.assertEqual(calls, ['model-a', 'model-b'])


if __name__ == '__main__':
    unittest.main()
