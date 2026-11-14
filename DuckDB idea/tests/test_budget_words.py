import os
os.environ.setdefault('LLM_FIRST', '0')  # these tests cover the rules-first order; see test_llm_first.py
import sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / '.vendor'))
from request_guard import requested_sort, explicit_constraints
from query_contract import local_plan, unsupported_requirements


class BudgetWordTests(unittest.TestCase):
    def test_budget_words_mean_cheapest_first(self):
        for q in ['budget friendly shirt', 'cheap shirt', 'affordable white tee', 'budget-friendly t-shirt',
                  'low cost shirt', 'pocket friendly tee', 'budget shirts', 'inexpensive black shirt']:
            self.assertEqual(requested_sort(q), 'lowest_price', q)

    def test_budget_words_are_planned_locally(self):
        plan = local_plan('budget friendly shirt', [])
        self.assertIsNotNone(plan)
        self.assertEqual(plan['sort'], 'lowest_price')

    def test_negated_cheap_is_not_a_sort(self):
        self.assertEqual(requested_sort('not cheap shirt'), 'recommended')

    def test_stated_budget_amount_is_an_upper_limit(self):
        self.assertIn('price_inr_est <= 800', explicit_constraints('shirt within my budget of 800')['price_inr_est'])
        self.assertIn('price_inr_est <= 1000', explicit_constraints('my budget is 1000 for a white tshirt')['price_inr_est'])


class ButtonShirtTests(unittest.TestCase):
    def test_button_shirt_is_a_garment_not_a_button_colour(self):
        for q in ['black button shirt under 1000', 'white button-down shirt', 'blue button up shirt size M']:
            self.assertEqual(unsupported_requirements(q), [], q)
            self.assertIsNotNone(local_plan(q, []), q)

    def test_real_button_colour_requests_stay_unsupported(self):
        for q in ['black shirt with red buttons', 'shirt with gold buttons', 'button colour should be white']:
            self.assertIn('button color', unsupported_requirements(q), q)


class MinimumPriceTests(unittest.TestCase):
    def test_nothing_below_the_minimum_price_is_searchable(self):
        import app
        from query_engine import MIN_PRICE_INR
        with app.catalog().connect() as con:
            self.assertGreaterEqual(con.execute('SELECT min(price_inr_est) FROM shirts').fetchone()[0], MIN_PRICE_INR)

    def test_budget_below_minimum_explains_the_floor(self):
        from app import SearchRequest, search
        result = search(SearchRequest(query='shirt under 100 rupees', limit=3))
        self.assertEqual(result['total_matches'], 0)
        self.assertIn('start at', result['explanation'])


class TypoAndOtherTypeTests(unittest.TestCase):
    def test_stripped_typo_is_read_as_striped(self):
        from request_policy import search_preferences
        self.assertIn('striped', search_preferences('green and white stripped shirt under 1500')[0])

    def test_empty_shirt_search_points_to_matching_tshirts(self):
        from app import SearchRequest, search
        result = search(SearchRequest(query='green and white stripped shirt under 1500', limit=3))
        self.assertEqual(result['mode'], 'llm_sql')
        self.assertIn('T-shirts do', result['explanation'])


class NearestMatchTests(unittest.TestCase):
    def test_no_exact_colour_match_offers_related_shades_clearly_labelled(self):
        from app import SearchRequest, search
        r = search(SearchRequest(query='green and white striped shirt', limit=5))
        self.assertEqual(r['total_matches'], 0)
        self.assertEqual(r['nearest_matches']['reason'], 'related_shades')
        self.assertTrue(r['products'])
        self.assertIn('related shades', r['explanation'])

    def test_no_match_in_budget_offers_cheapest_above_budget(self):
        from app import SearchRequest, search
        r = search(SearchRequest(query='olive linen shirt under 400', limit=5))
        self.assertEqual(r['total_matches'], 0)
        self.assertEqual(r['nearest_matches']['reason'], 'over_budget')
        prices = [p['price_inr_est'] for p in r['products']]
        self.assertEqual(prices, sorted(prices))
        self.assertGreater(min(prices), 400)

    def test_exact_matches_are_not_mixed_with_near_matches(self):
        from app import SearchRequest, search
        r = search(SearchRequest(query='black shirt under 1000', limit=5))
        self.assertGreater(r['total_matches'], 0)
        self.assertNotIn('nearest_matches', r)


if __name__ == '__main__':
    unittest.main()
