import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import tempfile
import unittest
import pandas as pd
import numpy as np
import json,hashlib
from verification_core import decide_type, listing_decision, prepare_input, export_results, Checkpoint, decide_sleeve, title_sleeve, resolve_sleeve

class VerificationTests(unittest.TestCase):
    def test_prompt_disagreement_is_uncertain(self):
        self.assertEqual(decide_type({'tshirt':.5,'sweatshirt':.4},{'tshirt':.4,'sweatshirt':.5},.01,.02)['vision_status'],'uncertain_type')
    def test_similar_knitwear_is_uncertain(self):
        result=decide_type({'tshirt':.5,'sweatshirt':.485},{'tshirt':.5,'sweatshirt':.48},.01,.025)
        self.assertEqual(result['vision_status'],'uncertain_type')
    def test_clear_tshirt_and_other(self):
        for label,status in [('tshirt','supported_candidate'),('polo','non_target_candidate')]:
            scores={label:.6,'sweater':.4}
            self.assertEqual(decide_type(scores,scores,.01,.02)['vision_status'],status)
    def test_long_sleeve_title_is_not_silently_rejected(self):
        self.assertEqual(listing_decision('Gildan Long Sleeve T-Shirt','sweatshirt','non_target_candidate')[0],'uncertain_type')
    def test_title_does_not_override_image_or_uncertainty(self):
        self.assertEqual(listing_decision('Basic T-Shirt','unknown','uncertain_type')[0],'uncertain_type')
        self.assertEqual(listing_decision('Mens Blazer Jacket','tshirt','supported_candidate')[0],'uncertain_type')
        self.assertEqual(listing_decision('Polo Shirt','polo','non_target_candidate')[0],'non_target_candidate')
    def test_dedup_export_partitions_and_missing(self):
        frame=pd.DataFrame({'parent_asin':['a','b','c','d'],'title':['tee','tee','blazer','missing'],
            'image_url':['https://example.org/x','https://example.org/x','https://example.org/y',None]})
        products,images=prepare_input(frame);self.assertEqual(len(images),2)
        rows=[{**images[0],'garment_type':'tshirt','vision_status':'supported_candidate'},
              {**images[1],'garment_type':'blazer','vision_status':'non_target_candidate'}]
        with tempfile.TemporaryDirectory() as tmp:
            summary=export_results(products,rows,Path(tmp))
            self.assertEqual(summary['pending_images'],0)
            self.assertEqual(len(pd.read_parquet(Path(tmp)/'tshirt_candidates.parquet')),2)
            self.assertEqual(len(pd.read_parquet(Path(tmp)/'non_tshirt_candidates.parquet')),1)
            self.assertEqual(len(pd.read_parquet(Path(tmp)/'uncertain.parquet')),1)
            self.assertEqual(len(pd.read_parquet(Path(tmp)/'tshirt_attributes.parquet')),4)
    def test_checkpoint_rejects_config_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            with Checkpoint(Path(tmp),{'version':2}) as state:state.put([{'image_key':'x','vision_status':'supported_candidate'}])
            with Checkpoint(Path(tmp),{'version':2}) as state:self.assertEqual(state.keys(),{'x'})
            with self.assertRaises(ValueError):Checkpoint(Path(tmp),{'version':1})
    def test_cached_embeddings_require_correct_encoder_and_checksum(self):
        from verification_core import MODEL,REVISION
        from verify_tshirts import load_cached
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'cache.npz'
            np.savez(path,keys=np.asarray(['x']),full=np.asarray([[1.,0.]]))
            meta={'model':MODEL,'revision':REVISION,'max_side':640,'kind':'full_original_image','sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
            path.with_suffix('.json').write_text(json.dumps(meta))
            self.assertEqual(set(load_cached(path,640)),{'x'})
            with self.assertRaises(ValueError):load_cached(path,512)
            meta['sha256']='wrong';path.with_suffix('.json').write_text(json.dumps(meta))
            with self.assertRaises(ValueError):load_cached(path,640)

class BrandWordTests(unittest.TestCase):
    def test_polo_brand_is_not_a_polo_claim(self):
        self.assertEqual(listing_decision("U.S. Polo Assn. Men's Short Sleeve T-Shirt",'tshirt','supported_candidate')[0],'supported_candidate')
        self.assertEqual(listing_decision("Polo Ralph Lauren Men's Crew Neck Tee",'tshirt','supported_candidate')[0],'supported_candidate')
    def test_real_garment_words_still_conflict(self):
        self.assertEqual(listing_decision("U.S. Polo Assn. Men's Classic Polo Shirt",'tshirt','supported_candidate')[0],'uncertain_type')
        self.assertEqual(listing_decision("Men's Pullover Hoodie T-Shirt",'tshirt','supported_candidate')[0],'uncertain_type')
        self.assertEqual(listing_decision("Basic Tee",'tshirt','uncertain_type')[0],'uncertain_type')

class SleeveTests(unittest.TestCase):
    def test_title_sleeve_parsing(self):
        cases={'Gildan Mens Long Sleeve T-Shirt':'full_sleeve','Full-Sleeve Cotton Tee':'full_sleeve',
          'Hanes Short Sleeve Tee':'half_sleeve','Half sleeves round neck tshirt':'half_sleeve',
          'Raglan 3/4 Sleeve Baseball Tee':'three_quarter_sleeve','Three Quarter Sleeve tee':'three_quarter_sleeve',
          'Basic crew neck T-Shirt':None,'Tee Shirts Short & Long Sleeve':'mixed','Sleeveless tee':'sleeveless',
          'Short Sleeve and Long Sleeve Shirts':'mixed'}
        for title,expected in cases.items():self.assertEqual(title_sleeve(title),expected,title)
    def test_image_sleeve_needs_agreement_and_margin(self):
        clear={'half_sleeve':.6,'full_sleeve':.4,'three_quarter_sleeve':.3,'sleeveless':.2}
        self.assertEqual(decide_sleeve(clear,clear,.01)['image_sleeve'],'half_sleeve')
        other={'half_sleeve':.4,'full_sleeve':.6,'three_quarter_sleeve':.3,'sleeveless':.2}
        self.assertEqual(decide_sleeve(clear,other,.01)['image_sleeve'],'unknown')
        close={'half_sleeve':.5,'full_sleeve':.495,'three_quarter_sleeve':.3,'sleeveless':.2}
        self.assertEqual(decide_sleeve(close,close,.01)['image_sleeve'],'unknown')
    def test_resolve_sleeve_never_guesses_conflicts(self):
        ok='supported_candidate'
        self.assertEqual(resolve_sleeve(ok,'half_sleeve','Plain tee'),(ok,'half_sleeve','image_only'))
        self.assertEqual(resolve_sleeve(ok,'full_sleeve','Long Sleeve Tee'),(ok,'full_sleeve','image_and_title_agree'))
        self.assertEqual(resolve_sleeve(ok,'half_sleeve','Long Sleeve Tee')[1:],('unknown','image_title_conflict'))
        self.assertEqual(resolve_sleeve(ok,'unknown','Long Sleeve Tee')[1:],('full_sleeve','title_only'))
        self.assertEqual(resolve_sleeve(ok,'unknown','Plain tee')[1],'unknown')
        self.assertEqual(resolve_sleeve(ok,'sleeveless','Plain tee')[0],'uncertain_type')
        self.assertEqual(resolve_sleeve('non_target_candidate','half_sleeve','Polo')[1],'not_applicable')
    def test_export_splits_tshirts_by_sleeve(self):
        frame=pd.DataFrame({'parent_asin':['a','b','c','d'],'title':['tee','Long Sleeve tee','tee','tee'],
            'image_url':['https://e.org/1','https://e.org/2','https://e.org/3','https://e.org/4']})
        products,images=prepare_input(frame)
        vals=['half_sleeve','unknown','sleeveless','full_sleeve']
        rows=[{**img,'garment_type':'tshirt','vision_status':'supported_candidate','image_sleeve':v} for img,v in zip(images,vals)]
        with tempfile.TemporaryDirectory() as tmp:
            summary=export_results(products,rows,Path(tmp))
            self.assertEqual(summary['tshirt_sleeve_counts'],{'half_sleeve':1,'full_sleeve':2})
            self.assertEqual(list(pd.read_parquet(Path(tmp)/'tshirts_half_sleeve.parquet').parent_asin),['a'])
            self.assertEqual(sorted(pd.read_parquet(Path(tmp)/'tshirts_full_sleeve.parquet').parent_asin),['b','d'])
            self.assertEqual(list(pd.read_parquet(Path(tmp)/'uncertain.parquet').parent_asin),['c'])

if __name__=='__main__':unittest.main()
