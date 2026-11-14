"""Exercise real orchestration/export/resume with injected inference, no downloads."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import argparse
import contextlib
import io
import json
import tempfile
import types
import unittest
from unittest.mock import patch
import pandas as pd
from PIL import Image
import verify_tshirts as run_tshirts

class RunnerTests(unittest.TestCase):
    def test_limit_failure_and_resume_preserve_every_id(self):
        class Worker:
            def __init__(self,*args):pass
            def process(self,items,cached):
                items=items+[(r,None) for r,_ in cached]
                return [{**record,'vision_status':'supported_candidate','garment_type':'tshirt',
                         'pattern':'plain','color':'black'} for record,_ in items]
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp); source=base/'input.parquet'; out=base/'results'
            pd.DataFrame({'parent_asin':['A','B','C','D'],
              'image_url':['https://example.org/a','https://example.org/a','https://example.org/c','']}).to_parquet(source,index=False)
            args=argparse.Namespace(input=str(source),output_dir=str(out),devices='cpu',batch_size=1,
                download_workers=1,limit_images=1,preview_count=0,max_side=640,
                type_margin=.01,knit_margin=.025,sleeve_margin=.01,retry_failed=False,cached_features=None)
            calls=[]
            def download(record,max_side):
                calls.append(record['image_url'])
                return record,Image.new('RGB',(20,20),'black')
            with patch.dict(sys.modules,{'torch':types.SimpleNamespace(set_num_threads=lambda n:None)}), \
                 patch('verify_tshirts.resolve_models',return_value={}), \
                 patch('verify_tshirts.download',side_effect=download), \
                 patch('verification_model.GarmentVerifier',Worker), contextlib.redirect_stdout(io.StringIO()):
                run_tshirts.run(args)
                summary=json.loads((out/'summary.json').read_text())
                self.assertEqual(summary['pending_images'],1)
                self.assertFalse(summary['complete'])
                args.limit_images=0
                with patch.object(Worker,'process',side_effect=RuntimeError('simulated inference failure')):
                    with self.assertRaises(RuntimeError):run_tshirts.run(args)
                summary=json.loads((out/'summary.json').read_text())
                self.assertTrue(summary['interrupted_or_failed'])
                self.assertEqual(summary['pending_images'],1)
                run_tshirts.run(args)
                run_tshirts.run(args)  # no remaining work: no image download/inference
            self.assertEqual(calls.count('https://example.org/a'),1)
            self.assertEqual(calls.count('https://example.org/c'),2)  # interrupted work retried
            result=pd.read_parquet(out/'tshirt_attributes.parquet')
            self.assertEqual(list(result.parent_asin),['A','B','C','D'])
            self.assertEqual(list(result.vision_status),['supported_candidate']*3+['missing_image'])
            self.assertTrue(json.loads((out/'summary.json').read_text())['complete'])

if __name__=='__main__':unittest.main()
