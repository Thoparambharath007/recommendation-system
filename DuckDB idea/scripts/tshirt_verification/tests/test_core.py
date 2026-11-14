import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempfile
import unittest
import pandas as pd
import numpy as np
from tshirt_core import prepare_input, Checkpoint, export_results, assess_mask, choose_attribute
from color_core import extract_colors

class CoreTests(unittest.TestCase):
    def test_duplicates_and_missing_survive_export(self):
        frame=pd.DataFrame({'parent_asin':['A','B','C','D'], 'image_url':['https://example.org/a',' https://example.org/a ','',None]})
        products,images=prepare_input(frame)
        self.assertEqual(len(images),1)
        with tempfile.TemporaryDirectory() as tmp:
            summary=export_results(products,[],Path(tmp))
            self.assertEqual(summary['pending_images'],1)
            self.assertEqual(summary['missing_image_rows'],2)
            rows=pd.read_parquet(Path(tmp)/'tshirt_attributes.parquet')
            self.assertEqual(list(rows.parent_asin),['A','B','C','D'])
            self.assertEqual(list(rows.vision_status),['pending','pending','missing_image','missing_image'])
    def test_checkpoint_reopens_and_rejects_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            with Checkpoint(Path(tmp),{'version':1}) as state:
                state.put([{'image_key':'a','vision_status':'download_failed'}])
            with Checkpoint(Path(tmp),{'version':1}) as state:
                self.assertEqual(state.keys(),{'a'})
                state.retry_failed()
                self.assertEqual(state.keys(),set())
            with self.assertRaises(ValueError):
                with Checkpoint(Path(tmp),{'version':2}): pass
    def test_partial_and_fragmented_masks_rejected(self):
        mask=np.zeros((100,100),bool);mask[40:43,40:43]=True
        self.assertFalse(assess_mask(mask,np.ones_like(mask,float))['accepted'])
        mask[:]=False;mask[10:80,20:80]=True
        self.assertTrue(assess_mask(mask,np.ones_like(mask,float))['accepted'])
        mask[:]=False;mask[10:40,10:40]=True;mask[60:90,60:90]=True
        self.assertFalse(assess_mask(mask,np.ones_like(mask,float))['accepted'])
    def test_mask_excludes_background_from_colors(self):
        rgb=np.full((30,30,3),255,dtype=np.uint8)
        mask=np.zeros((30,30),bool); mask[5:25,5:25]=True
        rgb[mask]=[128,0,0]
        result=extract_colors(rgb,mask)
        self.assertEqual(result['color_main'],'maroon')
        self.assertNotIn('white',result['color_all'])
    def test_low_margin_is_unknown(self):
        result=choose_attribute(['crew','v_neck'],[.4,.399],.02)
        self.assertEqual(result['value'],'unknown')
        self.assertEqual(result['candidate'],'crew')

if __name__=='__main__': unittest.main()
