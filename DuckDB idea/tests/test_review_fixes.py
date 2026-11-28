import os
os.environ.setdefault('LLM_FIRST', '0')  # these tests cover the rules-first order; see test_llm_first.py
"""Regression tests for the 2026-10-31 code review fixes (no DuckDB needed)."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / '.vendor'))
from catalog_quality import non_shirt_reason
from query_contract import local_plan
from request_guard import explicit_constraints
from request_policy import dominant_color_intent, search_preferences, single_color_intent
from search_intent import compile_intent


def condition(field, values, evidence, operator='eq'):
    return {'field': field, 'operator': operator, 'values': values, 'evidence': evidence}


def intent(*filters):
    return {'filters': list(filters), 'unsupported': [], 'clarification': None}


class ReviewFixTests(unittest.TestCase):
    def test_budget_after_star_rating_is_a_price(self):
        f = explicit_constraints('shirts rated at least 4 stars under 1000')
        self.assertEqual(f['average_rating'], 'average_rating >= 4')
        self.assertEqual(f['price_inr_est'], 'price_inr_est < 1000')
        # The model path can now ground the same budget.
        p = compile_intent(intent(condition('average_rating', [4], 'at least 4 stars', 'gte'),
                                  condition('price_inr_est', [1000], 'under 1000', 'lt')),
                           'shirts rated at least 4 stars under 1000')
        self.assertIn('price_inr_est < 1000', p['sql'])

    def test_size_words_describing_features_are_not_sizes(self):
        for q in ['medium weight cotton shirt', 'shirt with large logo', 'shirt with small collar',
                  'white shirt with large pockets', 'shirt with large print']:
            self.assertNotIn('sizes', explicit_constraints(q), q)
        self.assertIn('sizes', explicit_constraints('shirt in medium'))

    def test_check_and_stripe_wording(self):
        for q in ['red check shirt', 'blue checks shirt size L']:
            self.assertEqual(explicit_constraints(q)['pattern'], "(pattern = 'checked_plaid')", q)
            self.assertIsNotNone(local_plan(q, []), q)
        self.assertNotIn('pattern', explicit_constraints('check out black shirts'))
        self.assertIn('horizontal_stripes', explicit_constraints('red stripe shirt')['pattern'])
        p = compile_intent(intent(condition('pattern', ['checked_plaid'], 'check')), 'red check shirt')
        self.assertIn('checked_plaid', p['sql'])

    def test_within_and_between_budgets(self):
        self.assertEqual(explicit_constraints('grey shirt budget within 900 rupees')['price_inr_est'], 'price_inr_est <= 900')
        self.assertEqual(explicit_constraints('shirts between ₹1,000 and ₹500')['price_inr_est'],
                         'price_inr_est >= 500 AND price_inr_est <= 1000')
        self.assertEqual(explicit_constraints('shirts between 10 and 20 dollars')['price_usd'],
                         'price_usd >= 10 AND price_usd <= 20')
        p = compile_intent(intent(condition('price_inr_est', [500], 'between 500', 'gte'),
                                  condition('price_inr_est', [1000], 'and 1000', 'lte')),
                           'shirts between 500 and 1000')
        self.assertIn('price_inr_est >= 500', p['sql'])
        self.assertIn('price_inr_est <= 1000', p['sql'])

    def test_denim_is_a_fabric_unless_stated_as_a_color(self):
        f = explicit_constraints('Blue denim shirt size XL under 2000')
        self.assertNotIn('|denim|', f['color'])
        self.assertIn(';denim;', f['fabric'])
        self.assertEqual(dominant_color_intent('blue denim shirt'), 'blue')
        f = explicit_constraints('denim blue shirt')
        self.assertIn('|denim|', f['color'])
        self.assertNotIn('fabric', f)
        self.assertEqual(single_color_intent('plain blue denim shirt'), ('blue', True))

    def test_common_wording_uses_deterministic_plans(self):
        for q in ["men's shirts", 'White formal shirt size L under 2000',
                  'I need a maroon long-sleeve shirt, size S, for a party.',
                  'I need a grey casual shirt, size XL, budget within 900 rupees.',
                  'business shirt long sleeve solid color under 900 rupees',
                  'casual checked shirt size S under 1600 rupees']:
            required, _ = search_preferences(q)
            self.assertIsNotNone(local_plan(required, []), q)
        self.assertIn('formal', local_plan('White formal shirt size L under 2000', [])['sql'])
        # Unknown wording still defers to the LLM; occasion words ("beach") are ignored like the LLM contract says.
        self.assertIsNone(local_plan('linen shirt with mandarin collar', []))
        self.assertIsNotNone(local_plan('linen shirt for beach', []))

    def test_costume_outfit_sets_are_not_shirts(self):
        self.assertTrue(non_shirt_reason('Joker Cosplay Costume Jacket Pants Vest Shirt Complete Set'))
        self.assertEqual(non_shirt_reason('Hawaiian Costume Party Shirt for Men'), '')


if __name__ == '__main__':
    unittest.main()
