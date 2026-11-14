"""One image encoder; garment-type and sleeve prompt banks; no segmentation model."""
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import numpy as np
from verification_core import PROMPT_BANKS,SLEEVE_BANKS,decide_type,decide_sleeve

class GarmentVerifier:
    def __init__(self,snapshot,device,output,options):
        import torch
        import open_clip
        self.torch=torch;self.device=device;self.output=Path(output);self.options=options
        snapshot=Path(snapshot)
        config=json.loads((snapshot/'open_clip_config.json').read_text())
        config['model_cfg']['text_cfg']['hf_tokenizer_name']=str(snapshot)
        registry=self.output/('model_config_'+device.replace(':','_'));registry.mkdir(exist_ok=True)
        (registry/'TshirtVerification.json').write_text(json.dumps(config['model_cfg']))
        open_clip.add_model_config(str(registry)); pp=config['preprocess_cfg']
        self.model,_,self.processor=open_clip.create_model_and_transforms('TshirtVerification',
          pretrained=str(snapshot/'open_clip_model.safetensors'),device=device,image_mean=pp['mean'],
          image_std=pp['std'],image_interpolation=pp['interpolation'],image_resize_mode=pp['resize_mode'])
        self.model.eval();tokenizer=open_clip.get_tokenizer('TshirtVerification')
        def encode(banks):
            out={}
            for bank,prompts in banks.items():
                groups=[]
                for descriptions in prompts.values():
                    tokens=tokenizer(['a product photo of '+s for s in descriptions]).to(device)
                    with torch.inference_mode():features=self.model.encode_text(tokens,normalize=True).float().mean(0)
                    groups.append(features/features.norm())
                out[bank]=torch.stack(groups)
            return out
        self.text=encode(PROMPT_BANKS);self.sleeve_text=encode(SLEEVE_BANKS)

    def classify(self,features):
        torch=self.torch
        features=torch.as_tensor(features,device=self.device,dtype=torch.float32)
        if features.ndim!=2 or features.shape[1]!=self.text['a'].shape[1]:raise ValueError('Embedding shape mismatch')
        if not torch.isfinite(features).all() or (features.norm(dim=1)<.5).any():raise ValueError('Invalid embedding values')
        features=torch.nn.functional.normalize(features,dim=-1)
        scores={k:(features@v.T).detach().cpu().numpy() for k,v in self.text.items()}
        sleeves={k:(features@v.T).detach().cpu().numpy() for k,v in self.sleeve_text.items()}
        labels=list(SLEEVE_BANKS['a'])
        return [{**decide_type(dict(zip(PROMPT_BANKS['a'],map(float,a))),dict(zip(PROMPT_BANKS['b'],map(float,b))),
                self.options['type_margin'],self.options['knit_margin']),
                 **decide_sleeve(dict(zip(labels,map(float,sa))),dict(zip(labels,map(float,sb))),self.options['sleeve_margin'])}
                for a,b,sa,sb in zip(scores['a'],scores['b'],sleeves['a'],sleeves['b'])]

    def process(self,items,cached):
        torch=self.torch;records=[];arrays=[]
        if items:
            records=[r for r,_ in items]
            inputs=torch.stack([self.processor(im) for _,im in items]).to(self.device)
            context=torch.autocast('cuda',dtype=torch.float16) if self.device.startswith('cuda') else nullcontext()
            with torch.inference_mode(),context:features=self.model.encode_image(inputs,normalize=True).float()
            arrays.append(features.detach().cpu().numpy())
            for record,image in items:
                if record['image_key'] in self.options['preview_keys']:
                    image.save(self.output/'previews'/(record['image_key']+'.jpg'),quality=85)
        if cached:
            records.extend(r for r,_ in cached);arrays.append(np.stack([f for _,f in cached]))
        if not records:return []
        features=np.concatenate(arrays)
        results=[{**record,**decision} for record,decision in zip(records,self.classify(features))]
        keys=[r['image_key'] for r in records]
        batch_id=hashlib.sha256('|'.join(keys).encode()).hexdigest()
        path=self.output/'embeddings'/(batch_id+'.npz')
        np.savez_compressed(path,keys=np.asarray(keys),full=features.astype(np.float16))
        for r in results:r['embedding_archive']='embeddings/'+path.name
        return results
