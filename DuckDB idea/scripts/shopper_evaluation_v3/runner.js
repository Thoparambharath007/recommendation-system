// SmartShirts v3 evaluation runner + independent checker (runs in the browser page at 127.0.0.1:8010).
(function(){
const NON_SHIRT=['pants','trousers','jeans','shorts','socks','shoes','sneakers','jacket','blazer','coat','sweater','hoodie','sweatshirt','vest','leggings','dress','skirt','hat','cap','mug','poster','sticker','bag'];
const NON_TEE=['polo','tank top','tank','hoodie','sweatshirt','henley','jersey dress','button down','button-down','button up','flannel shirt','dress shirt','romper','onesie','bodysuit'];
const rx=w=>new RegExp('\\b'+w.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'s?\\b','i');
const toks=(v,sep)=>new Set(String(v||'').split(sep).map(x=>x.trim().toLowerCase()).filter(Boolean));
const arr=w=>Array.isArray(w)?w:[w];
function nonGarment(p){
  const t=String(p.title||'').toLowerCase();
  if(p.category==='tshirt'){ for(const w of NON_TEE) if(rx(w).test(t)) return w; }
  const hasShirt=/\b(?:t-?)?shirts?\b|\btees?\b/.test(t);
  for(const w of NON_SHIRT){ if(rx(w).test(t)){ if(hasShirt && !['jacket','coat','blazer','vest','hoodie','sweatshirt'].includes(w)) continue; return w; } }
  return null;
}
function check(c,res){
  const issues=[]; const P=res.products||[]; const k=c.constraints||{};
  P.forEach((p,i)=>{
    const bad=(f,exp,got)=>issues.push(`p${i}.${f}: want ${JSON.stringify(exp)} got ${JSON.stringify(got)}`);
    if(k.category && p.category!==k.category) bad('category',k.category,p.category);
    if(k.color){ const t=toks(p.color,'|'); if(!arr(k.color).some(x=>t.has(x))) bad('color',k.color,p.color); }
    if(k.color && !Array.isArray(k.color) && !k.pattern && !('pattern_excludes' in k)){ const s=p.dominant_color_share; if(s!=null && (p.dominant_color!==k.color || !(s>=0.5))) bad('dominant_color',k.color,[p.dominant_color,s]); }
    if(k.color_excludes){ const t=toks(p.color,'|'); if(k.color_excludes.some(x=>t.has(x))) bad('color_excludes',k.color_excludes,p.color); }
    if(k.pattern && !arr(k.pattern).includes(p.pattern)) bad('pattern',k.pattern,p.pattern);
    if(k.pattern_excludes && k.pattern_excludes.includes(p.pattern)) bad('pattern_excludes',k.pattern_excludes,p.pattern);
    if(k.neckline && p.neckline!==k.neckline) bad('neckline',k.neckline,p.neckline);
    if(k.neckline_excludes && k.neckline_excludes.includes(p.neckline)) bad('neckline_excludes',k.neckline_excludes,p.neckline);
    if(k.sleeve && p.sleeve!==k.sleeve) bad('sleeve',k.sleeve,p.sleeve);
    if(k.size){ const t=toks(p.sizes,'|'); if(!arr(k.size).some(x=>t.has(String(x).toLowerCase()))) bad('size',k.size,p.sizes); }
    if(k.fabric){ const t=toks(p.fabric,';'); if(!arr(k.fabric).some(x=>t.has(x))) bad('fabric',k.fabric,p.fabric); }
    if(k.fabric_excludes){ const t=toks(p.fabric,';'); if(k.fabric_excludes.some(x=>t.has(x))) bad('fabric_excludes',k.fabric_excludes,p.fabric); }
    if(k.pocket && !arr(k.pocket).includes(p.pocket)) bad('pocket',k.pocket,p.pocket);
    const pr=p.price_inr_est;
    if(k.max_price!=null){ const ok=typeof pr==='number' && (k.max_price_strict? pr<k.max_price : pr<=k.max_price); if(!ok) bad('max_price',k.max_price,pr); }
    if(k.min_price!=null && !(typeof pr==='number' && pr>=k.min_price)) bad('min_price',k.min_price,pr);
    if(k.min_rating!=null && !(typeof p.average_rating==='number' && p.average_rating>=k.min_rating)) bad('min_rating',k.min_rating,p.average_rating);
    if(k.brand_any){ const b=String(p.brand||'').toLowerCase(), s=String(p.store||'').toLowerCase(); if(!k.brand_any.some(x=>b.includes(x)||s.includes(x))) bad('brand',k.brand_any,p.brand); }
    if(k.fit){ const f=String(p.fit_type||'').toLowerCase(); if(!f.includes(k.fit.replace(' fit',''))) bad('fit',k.fit,p.fit_type); }
    const ng=nonGarment(p); if(ng) bad('non_garment_title',ng,p.title);
    if(i>0){ const q=P[i-1];
      if(k.sort==='lowest_price' && typeof pr==='number' && typeof q.price_inr_est==='number' && pr<q.price_inr_est) bad('sort_price','ascending',[q.price_inr_est,pr]);
      if(k.sort==='highest_rating' && typeof p.average_rating==='number' && typeof q.average_rating==='number' && p.average_rating>q.average_rating) bad('sort_rating','descending',[q.average_rating,p.average_rating]);
      if(k.sort==='most_reviewed' && p.rating_number>q.rating_number) bad('sort_reviews','descending',[q.rating_number,p.rating_number]);
    }
  });
  return issues;
}
function outcome(c,status,res){
  if(status!==200) return 'http_error';
  const mode=res.mode, n=(res.products||[]).length;
  const unsup=(c.notes||[]).some(x=>x.startsWith('unsupported'));
  if(mode==='unsupported') return unsup||c.expectation==='unsupported' ? 'correct_refusal' : 'refusal_of_search';
  if(mode==='clarification') return (unsup||c.expectation!=='search'||(c.review||[]).length) ? 'clarification' : 'clarification_of_search';
  if(unsup && n) return 'ignored_unsupported';
  if(!n) return 'empty';
  const iss=check(c,res); res._issues=iss;
  if(iss.length) return 'constraint_violation';
  return (c.review||[]).length ? 'pass_partial_review' : 'pass';
}
async function runOne(c,limit){
  const t=performance.now(); let status=null,res={},err=null;
  for(let a=1;a<=3;a++){
    try{ const r=await fetch('/api/search',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({query:c.query.slice(0,1000),limit,include_uncertain:true})});
      status=r.status; res=await r.json().catch(()=>({})); if(![502,503,504].includes(status)) break; }
    catch(e){ err=String(e); }
    await new Promise(r=>setTimeout(r,2000*a));
  }
  const oc=outcome(c,status,res);
  const P=res.products||[];
  return {id:c.id, shopper:c.shopper, source:c.source, query:c.query, expectation:c.expectation, constraints:c.constraints, notes:c.notes, review:c.review,
    status, err, mode:res.mode, plan_source:res.plan_source, sql:res.sql, explanation:res.explanation, unsupported:res.unsupported, detail:res.detail,
    total:res.total_matches, n:P.length, outcome:oc, issues:(res._issues||[]).slice(0,12), n_issue_products:new Set((res._issues||[]).map(s=>s.split('.')[0])).size,
    top:P.slice(0,5).map(p=>({id:p.parent_asin,cat:p.category,t:String(p.title||'').slice(0,90),c:p.color,dc:p.dominant_color,ds:p.dominant_color_share,pat:p.pattern,nk:p.neckline,sl:p.sleeve,sz:p.sizes,fb:p.fabric,pk:p.pocket,pr:p.price_inr_est,r:p.average_rating})),
    secs:Math.round(performance.now()-t)/1000};
}
window.EV={check,outcome,runOne,results:window.EV&&window.EV.results||{},running:false,
  async run(cases,workers=3,limit=50){ this.running=true; const todo=cases.filter(c=>!this.results[c.id]); let i=0;
    const w=async()=>{ while(this.running && i<todo.length){ const c=todo[i++]; this.results[c.id]=await runOne(c,limit);} };
    await Promise.all(Array.from({length:workers},w)); this.running=false; },
  summary(){ const R=Object.values(this.results); const by={}; R.forEach(r=>by[r.outcome]=(by[r.outcome]||0)+1); return {done:R.length,by}; }};
})();
