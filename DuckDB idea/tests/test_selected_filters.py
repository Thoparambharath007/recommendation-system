import os
os.environ.setdefault('LLM_FIRST', '0')  # these tests cover the rules-first order; see test_llm_first.py
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd
from fastapi.testclient import TestClient

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app import app
from query_engine import Catalog


class SelectedFilterTests(unittest.TestCase):
    def test_catalog_selections_intersect_query_and_unselected_fields_are_unrestricted(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'shirts_master.parquet'
            pd.DataFrame([dict(parent_asin=asin,title=asin,brand=brand,color='black',pattern='plain',
                sizes='M',sleeve='full',fabric=fabric,fit_type=fit,pocket='single',
                average_rating=4.0,rating_number=20,price_source='exact',price_inr_est=price)
                for asin,brand,fabric,fit,price in [
                    ('A',"O'Neill",'cotton','slim fit',900),('B','Other','cotton;polyester','regular fit',900),
                    ('C',"O'Neill",'linen','slim fit',900),('D',"O'Neill",'cotton','slim fit',1700),
                    ('E','Other','polyester','slim fit',900)]]).to_parquet(path,index=False)
            catalog=Catalog(path)
            sql='SELECT parent_asin FROM shirts WHERE price_inr_est < 1200'
            self.assertEqual(catalog.search(sql,selected_filters={})['total_matches'],4)
            result=catalog.search(sql,selected_filters={'brands':["O'Neill"],'fabric':'cotton','fit':'slim fit'})
            self.assertEqual([p['parent_asin'] for p in result['products']],['A'])
            multi=catalog.search(sql,selected_filters={'brands':["O'Neill",'Other'],'fabric':'cotton'})
            self.assertEqual({p['parent_asin'] for p in multi['products']},{'A','B'})
            self.assertEqual(catalog.search(sql+" AND fit_type='regular fit'",selected_filters={'fit':'slim fit'})['total_matches'],0)
            with self.assertRaises(ValueError): catalog.search(sql,selected_filters={'brands':["x' OR 1=1 --"]})
            # Colour, pattern, size, sleeve, pocket and price are no longer selectable filters.
            for removed in [{'color':'black'},{'pattern':'plain'},{'size':'M'},{'sleeve':'full'},{'pocket':'single'},{'max_price':950}]:
                with self.assertRaises(ValueError): catalog.search(sql,selected_filters=removed)

    def test_api_returns_complete_brand_list_and_choices(self):
        with TestClient(app) as client:
            response=client.get('/api/filters')
            self.assertEqual(response.status_code,200)
            options=response.json()
            self.assertTrue(any(b['name']=='JMIERR' for b in options['brands']))
            self.assertGreater(len(options['brands']),100)
            self.assertEqual(len({b['name'].casefold() for b in options['brands']}),len(options['brands']))
            self.assertIn('cotton',options['fabrics'])
            self.assertEqual(set(options),{'brands','categories','necklines','fabrics','fits'})

    def test_selected_brand_is_enforced_even_when_llm_does_not_mention_it(self):
        with patch('app.IntentGenerator.generate',side_effect=AssertionError('deterministic plan expected')),TestClient(app) as client:
            response=client.post('/api/search',json={'query':'shirts under 2000','filters':{'brands':['JMIERR']},'limit':50})
            self.assertEqual(response.status_code,200,response.text)
            self.assertGreater(response.json()['total_matches'],0)
            self.assertTrue(all(p['brand'].lower()=='jmierr' and p['price_inr_est']<2000 for p in response.json()['products']))

    def test_filter_only_search_does_not_need_llm_and_invalid_choices_are_rejected(self):
        with patch('app.IntentGenerator.generate') as generate,TestClient(app) as client:
            response=client.post('/api/search',json={'filters':{'brands':['JMIERR'],'category':'shirt'}})
            self.assertEqual(response.status_code,200,response.text)
            self.assertGreater(response.json()['total_matches'],0)
            generate.assert_not_called()
            for filters in [{'brands':['Not a real brand']},{'fabric':'made up'},{'fit':'bogus'},{'color':'black'},{'size':'M'},{'max_price':900},{'extra_field':'bad'}]:
                self.assertEqual(client.post('/api/search',json={'query':'shirts','filters':filters}).status_code,422)


if __name__=='__main__': unittest.main()
