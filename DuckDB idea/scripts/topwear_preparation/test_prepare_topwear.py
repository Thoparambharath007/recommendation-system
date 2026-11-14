import gzip
import json
from pathlib import Path
import tempfile
import unittest
import pyarrow.parquet as pq
from prepare_topwear import classify, gender, run
from refine_scope import reason as scope_reason

def product(title, leaf='', **extra):
    return {'parent_asin':'B000000001','title':title,'categories':['Men','Clothing',leaf],
            'images':[{'hi_res':'https://example.com/main.jpg'}], **extra}

class ClassificationTests(unittest.TestCase):
    def test_scope_review(self):
        def row(title,kind,leaf=''):
            return {'title':title,'product_type':kind,'categories_json':json.dumps(['Men',leaf]),'details_json':'{}'}
        self.assertIsNotNone(scope_reason(row('Wind resistant pullover','sweater','Windbreakers')))
        self.assertIsNotNone(scope_reason(row('Polo Ralph Lauren baseball cap','polo','Baseball Caps')))
        self.assertIsNotNone(scope_reason(row('Mens sweater vest','sweater','Sweaters')))
        self.assertIsNone(scope_reason(row('Mens crewneck sweater','sweater','Sweaters')))

    def test_specific_types_and_styling_mentions(self):
        for title, expected in [
            ("Men's Henley T-Shirt",'henley'),("Men's performance polo t-shirt",'polo'),
            ("Men's pullover hooded sweatshirt",'hoodie'),("Men's crewneck sweatshirt",'sweatshirt'),
            ("Men's pullover cable knit sweater",'sweater'),("Men's hooded rain jacket",'jacket'),
            ("Men's blazer jacket",'blazer'),("Men's cat graphic T-shirt",'tshirt')]:
            with self.subTest(title=title):self.assertEqual(classify(product(title))[0],expected)
        self.assertIsNone(classify(product("Men's shirt to wear under a blazer",'Shirts'))[0])

    def test_gender_and_conflicts(self):
        self.assertEqual(gender(product("Women's hoodie",categories=['Women']))[0],None)
        self.assertEqual(gender(product("Boys hoodie"))[0],None)
        self.assertEqual(gender(product('Unisex adult sweatshirt',categories=[]))[0],'unisex')
        self.assertEqual(gender(product('Casual hoodie',categories=[]))[0],'uncertain')
        self.assertIsNone(classify(product("Men's polo",'T-Shirts'))[0])

    def test_stream_preserves_source_and_writes_quarantine(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'source.gz';out=Path(tmp)/'output'
            rows=[product("Men's gym summer hoodie",'Hoodies'),
                  product('Sweater',categories=[],parent_asin='B000000002'),
                  product("Women's hoodie",categories=['Women'],parent_asin='B000000003')]
            rows.append(rows[0])
            with gzip.open(source,'wt',encoding='utf-8') as f:
                for row in rows:f.write(json.dumps(row)+'\n')
            before=source.read_bytes();run(source,out)
            self.assertEqual(before,source.read_bytes())
            hoodie=pq.read_table(out/'hoodies.parquet').to_pylist()
            self.assertEqual(len(hoodie),1)
            self.assertEqual(json.loads(hoodie[0]['source_metadata_json']),rows[0])
            self.assertIn('gym_wear',json.loads(hoodie[0]['usage_tags_json']))
            self.assertEqual(pq.read_metadata(out/'uncertain.parquet').num_rows,1)
            self.assertEqual(json.loads((out/'summary.json').read_text())['statistics']['duplicate_product_id_skipped'],1)

if __name__=='__main__':unittest.main()
