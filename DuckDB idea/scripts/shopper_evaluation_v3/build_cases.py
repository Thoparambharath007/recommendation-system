"""Collect MiroFish interview answers (from the simulation DB) and turn them into evaluation cases."""
import json, re, sqlite3, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from annotate import annotate
ROOT = Path(sys.argv[1]); SIMDIR = Path(sys.argv[2]); OUT = Path(sys.argv[3])
pers = json.loads((ROOT/'evaluation/mirofish_v3/personas_1000.json').read_text(encoding='utf-8'))
key = {f"- {p['name']}, age {p['age']}, from {p['city']}, shopping for {p['occasion']}": p for p in pers}
cfg = json.loads((SIMDIR/'simulation_config.json').read_text(encoding='utf-8'))
names = {a['agent_id']: (a['entity_name'], a['entity_type']) for a in cfg['agent_configs']}
tmp = Path(tempfile.mkdtemp())/'t.db'; shutil.copy(SIMDIR/'twitter_simulation.db', tmp)
con = sqlite3.connect(tmp)
rows = con.execute("select rowid,user_id,info,created_at from trace where action='interview' order by rowid").fetchall()
LINE = re.compile(r'QUERY:\s*(.+?)\s*\|\|?\s*INTENT:\s*(.+?)\s*\|\|?\s*EXPECTATION:\s*([a-zA-Z_]+)', re.I)
cases, seen_persona, raw = [], {}, []
byid = {p['shopper_id']: p for p in pers}
IDLINE = re.compile(r'\[(S\d{4})\]\s*QUERY:\s*(.+?)\s*\|\|?\s*INTENT:\s*(.+?)\s*\|\|?\s*EXPECTATION:\s*([a-zA-Z_]+)', re.I)
def add(sid, persona, uid, lines, src, rowid):
    seen_persona[sid] = True
    for j,(q,intent,exp) in enumerate(lines[:3]):
        q = q.strip().strip('"').strip()
        c, notes, review = annotate(q)
        cases.append({'id': f'{sid}-q{j+1}', 'shopper': sid, 'shopper_name': persona['name'] if persona else names.get(uid,('?',))[0],
                      'agent_id': uid, 'agent_name': names.get(uid,('?',))[0], 'agent_type': names.get(uid,('?','?'))[1],
                      'source': src, 'slot': ['ordinary','hard','unsupported_or_ambiguous'][j],
                      'query': q, 'intent': intent.strip(), 'expectation': exp.strip().lower(),
                      'persona_category': persona['category'] if persona else None,
                      'constraints': c, 'notes': notes, 'review': review, 'trace_rowid': rowid})
for rowid, uid, info, created in rows:
    d = json.loads(info); prompt = d.get('prompt',''); resp = d.get('response') or ''
    if 'Several shoppers on the platform' in prompt:
        grouped = {}
        for sid,q,i,e in IDLINE.findall(resp): grouped.setdefault(sid.upper(), []).append((q,i,e))
        for sid, lines in grouped.items():
            if sid in byid and sid not in seen_persona and len(lines) >= 3 and sid in prompt:
                add(sid, byid[sid], uid, lines, 'scaled_persona', rowid)
        continue
    m = re.search(r'^- .+?, age \d+, from .+?, shopping for .+$', prompt, re.M)
    persona = key.get(m.group(0)) if m else None
    src = 'scaled_persona' if persona else ('mirofish_own_persona' if 'adversarial test of SmartShirts' in prompt else None)
    if not src: continue
    sid = persona['shopper_id'] if persona else f"A{uid:03d}"
    if sid in seen_persona: continue
    lines = LINE.findall(resp)
    if len(lines) < 3: raw.append({'shopper': sid, 'agent': uid, 'response': resp[:500], 'problem': 'fewer_than_3_lines'}); continue
    add(sid, persona, uid, lines, src, rowid)
OUT.mkdir(parents=True, exist_ok=True)
(OUT/'cases.json').write_text(json.dumps(cases, indent=1, ensure_ascii=False), encoding='utf-8')
(OUT/'unparsed_interviews.json').write_text(json.dumps(raw, indent=1, ensure_ascii=False), encoding='utf-8')
from collections import Counter
print(json.dumps({'interview_rows': len(rows), 'shoppers': len(seen_persona), 'cases': len(cases), 'unparsed': len(raw),
  'by_source': Counter(c['source'] for c in cases), 'expectation': Counter(c['expectation'] for c in cases),
  'unique_queries': len({c['query'].lower() for c in cases})}, indent=1, default=dict))
