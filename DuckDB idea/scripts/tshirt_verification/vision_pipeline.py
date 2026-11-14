"""Batched FashionSigLIP and SegFormer inference, without remote Python code."""
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import numpy as np
from PIL import Image
from tshirt_core import PROMPTS, choose_attribute, assess_mask
from color_core import extract_colors

class VisionPipeline:
    def __init__(self,snapshots,device,output,options):
        import torch
        import open_clip
        from transformers import SegformerForSemanticSegmentation, SegformerImageProcessor
        self.torch=torch;self.device=device;self.output=Path(output);self.options=options
        fashion=Path(snapshots['fashion'])
        cfg=json.loads((fashion/'open_clip_config.json').read_text())
        cfg['model_cfg']['text_cfg']['hf_tokenizer_name']=str(fashion)
        registry=self.output/('model_config_'+device.replace(':','_'));registry.mkdir(exist_ok=True)
        (registry/'TshirtFashion.json').write_text(json.dumps(cfg['model_cfg']))
        open_clip.add_model_config(str(registry))
        pp=cfg['preprocess_cfg']
        self.model,_,self.processor=open_clip.create_model_and_transforms('TshirtFashion',
            pretrained=str(fashion/'open_clip_model.safetensors'),device=device,
            image_mean=pp['mean'],image_std=pp['std'],image_interpolation=pp['interpolation'],image_resize_mode=pp['resize_mode'])
        self.model.eval()
        self.tokenizer=open_clip.get_tokenizer('TshirtFashion')
        self.text={}
        for group,values in PROMPTS.items():
            features=[]
            for texts in values.values():
                tokens=self.tokenizer(['a product photo of '+t for t in texts]).to(device)
                with torch.inference_mode():
                    f=self.model.encode_text(tokens,normalize=True).float().mean(0)
                features.append(f/f.norm())
            self.text[group]=torch.stack(features)
        self.seg_processor=SegformerImageProcessor.from_pretrained(snapshots['segmenter'],local_files_only=True)
        self.seg=SegformerForSemanticSegmentation.from_pretrained(snapshots['segmenter'],
            local_files_only=True,use_safetensors=True).to(device).eval()
        ids=[int(k) for k,v in self.seg.config.id2label.items() if v.lower().replace('_','-')=='upper-clothes']
        if len(ids)!=1:raise ValueError('Unexpected segmenter label schema')
        self.upper=ids[0]

    def amp(self):
        return self.torch.autocast('cuda',dtype=self.torch.float16) if self.device.startswith('cuda') else nullcontext()

    def encode(self,images):
        torch=self.torch
        inputs=torch.stack([self.processor(im) for im in images]).to(self.device)
        with torch.inference_mode(),self.amp():features=self.model.encode_image(inputs,normalize=True).float()
        return features

    def predict_group(self,features,group):
        scores=(features@self.text[group].T).detach().cpu().numpy()
        return [choose_attribute(list(PROMPTS[group]),row,self.options['type_margin'] if group=='garment_type' else self.options['attribute_margin']) for row in scores]

    def process(self,items):
        torch=self.torch
        records,images=zip(*items)
        full=self.encode(images)
        decisions=self.predict_group(full,'garment_type')
        output=[]; eligible=[]
        for i,(record,decision) in enumerate(zip(records,decisions)):
            result={**record,'garment_type':decision['value'],'garment_candidate':decision['candidate'],
               'garment_evidence':decision,'score_kind':'relative_similarity_not_calibrated_accuracy',
               'color':'','color_status':'not_attempted','pattern':'unknown','sleeve_length':'unknown','neckline':'unknown',
               'graphic_present':'unknown','attribute_status':'not_attempted'}
            if decision['value']=='tshirt':
                result['vision_status']='supported_candidate';eligible.append(i)
            elif decision['value']=='unknown':result['vision_status']='uncertain_type'
            else:result['vision_status']='non_target_candidate'
            output.append(result)
        crops=[];crop_indices=[]; crop_features=None
        if eligible:
            inputs=self.seg_processor(images=[images[i] for i in eligible],return_tensors='pt').to(self.device)
            with torch.inference_mode(),self.amp(): logits=self.seg(**inputs).logits
            for pos,index in enumerate(eligible):
                im=images[index]; rgb=np.asarray(im)
                resized=torch.nn.functional.interpolate(logits[pos:pos+1].float(),size=im.size[::-1],mode='bilinear',align_corners=False)[0]
                probability=resized.softmax(0)[self.upper].detach().cpu().numpy()
                mask=(resized.argmax(0).detach().cpu().numpy()==self.upper)&(probability>=.5)
                check=assess_mask(mask,probability)
                result=output[index];result['mask_diagnostics']=check
                # Do not fill holes or add skin/background pixels to rescue a bad mask.
                if not check['accepted']:
                    # Disconnected mask regions alone do not establish multiple garments.
                    result['vision_status']='mask_failed'
                    result['color_status']='mask_failed'
                    if record_preview(result,self.options):self.preview(im,mask,result)
                    continue
                key=result['image_key']
                Image.fromarray(mask.astype('uint8')*255).save(self.output/'masks'/(key+'.png'))
                colors=extract_colors(rgb,mask,min_share=self.options['min_color_share'],bin_size=8)
                result.update(colors)
                yy,xx=np.nonzero(mask)
                masked=np.full_like(rgb,128);masked[mask]=rgb[mask]
                crop=Image.fromarray(masked).crop((int(xx.min()),int(yy.min()),int(xx.max())+1,int(yy.max())+1))
                result['crop_box']=[int(xx.min()),int(yy.min()),int(xx.max())+1,int(yy.max())+1]
                crops.append(crop);crop_indices.append(index)
                if record_preview(result,self.options):self.preview(im,mask,result)
            del logits,inputs
        if crops:
            crop_features=self.encode(crops)
            for group in ('pattern','graphic_present','sleeve_length','neckline'):
                for index,decision in zip(crop_indices,self.predict_group(crop_features,group)):
                    output[index][group]=decision['value'];output[index][group+'_evidence']=decision
            for index in crop_indices:
                output[index]['attribute_status']='candidate' if all(output[index][g]!='unknown' for g in ('pattern','graphic_present','sleeve_length','neckline')) else 'uncertain'
            for crop in crops:crop.close()
        # One compact embedding archive per inference batch, including URL keys.
        keys=[r['image_key'] for r in records]
        batch_id=hashlib.sha256('|'.join(keys).encode()).hexdigest()
        path=self.output/'embeddings'/(batch_id+'.npz')
        crop_array=np.zeros(tuple(full.shape),dtype=np.float16)
        if crop_features is not None:crop_array[crop_indices]=crop_features.detach().cpu().numpy().astype(np.float16)
        np.savez_compressed(path,keys=np.asarray(keys),full=full.detach().cpu().numpy().astype(np.float16),
             crop=crop_array,crop_valid=np.asarray([i in crop_indices for i in range(len(keys))]))
        for result in output:result['embedding_archive']='embeddings/'+path.name
        return output

    def preview(self,im,mask,result):
        rgb=np.asarray(im);overlay=rgb.copy();overlay[mask]=(rgb[mask]*.6+np.array([0,255,70])*.4).astype('uint8')
        selected=np.full_like(rgb,128);selected[mask]=rgb[mask]
        panels=[im,Image.fromarray(overlay),Image.fromarray(selected)]
        board=Image.new('RGB',(im.width*3,im.height),'white')
        for n,panel in enumerate(panels):board.paste(panel,(n*im.width,0))
        board.thumbnail((1500,650));board.save(self.output/'previews'/(result['image_key']+'.jpg'),quality=85)
        board.close()

def record_preview(result,options):return result['image_key'] in options['preview_keys']
