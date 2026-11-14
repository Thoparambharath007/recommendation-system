import unittest
from shopper_checks import check_results

class Checks(unittest.TestCase):
    def test_combined_constraints_and_exact_size(self):
        case={'expect':'search','constraints':{'size':'M','max_price':1500}}
        result={'products':[{'parent_asin':'A','sizes':'XL|XXL','price_inr_est':1600}]}
        self.assertEqual(len(check_results(case,result)),2)
    def test_empty_is_unanswered_not_correct(self):
        self.assertIn('no_results',check_results({'expect':'search','constraints':{}},{'products':[]}))
    def test_expected_unsupported_is_handled(self):
        self.assertEqual(check_results({'expect':'unsupported'},{'mode':'unsupported','products':[]}),[])
        self.assertEqual(check_results({'expect':'unsupported'},{'mode':'clarification','products':[]}),[])
    def test_dominance_requires_evidence(self):
        c={'expect':'search','constraints':{'dominant_color':'black'}}
        self.assertTrue(check_results(c,{'products':[{'parent_asin':'A','color':'black|white','dominant_color':'black','dominant_color_share':0.4}]}))
    def test_brand_pattern_sleeve_pocket(self):
        case={'expect':'search','constraints':{'brand':'Van Heusen','pattern':['horizontal_stripes','vertical_stripes'],
                                               'sleeve':'full','pocket':'single'}}
        good={'products':[{'parent_asin':'A','brand':'van heusen','pattern':'horizontal_stripes','sleeve':'full','pocket':'single'}]}
        bad={'products':[{'parent_asin':'B','brand':'Other','pattern':'floral','sleeve':'half','pocket':'double'}]}
        self.assertEqual(check_results(case,good),[])
        self.assertEqual(len(check_results(case,bad)),4)
    def test_negation_and_alternatives(self):
        case={'expect':'search','constraints':{'color_excludes':['black'],'fabric_excludes':['polyester'],'size':['M','L']}}
        good={'products':[{'parent_asin':'A','color':'navy','fabric':'cotton','sizes':'M|XL'}]}
        bad={'products':[{'parent_asin':'B','color':'black','fabric':'polyester','sizes':'S'}]}
        self.assertEqual(check_results(case,good),[])
        self.assertEqual(len(check_results(case,bad)),3)
    def test_sort_violations(self):
        case={'expect':'search','constraints':{},'sort':'lowest_price'}
        result={'products':[{'parent_asin':'A','price_inr_est':1000},{'parent_asin':'B','price_inr_est':900}]}
        self.assertTrue(any('sort order' in issue for issue in check_results(case,result)))
    def test_non_shirt_title(self):
        case={'expect':'search','constraints':{}}
        result={'products':[{'parent_asin':'A','title':'Men Cotton Pants'}]}
        self.assertTrue(any('non-shirt' in issue for issue in check_results(case,result)))
    def test_brand_jeans_shirt_is_a_shirt(self):
        case={'expect':'search','constraints':{}}
        result={'products':[{'parent_asin':'A','title':'Calvin Klein Jeans Men Garment-Dye Short-Sleeve Shirt'}]}
        self.assertEqual(check_results(case,result),[])
    def test_shirt_jacket_is_hybrid(self):
        case={'expect':'search','constraints':{}}
        result={'products':[{'parent_asin':'A','title':'RVCA Men Victory Long Sleeve Shirt Jacket'}]}
        self.assertTrue(any('non-shirt' in issue for issue in check_results(case,result)))

if __name__=='__main__':unittest.main()
