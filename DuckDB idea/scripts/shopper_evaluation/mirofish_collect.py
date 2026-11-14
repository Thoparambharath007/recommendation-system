"""Collect shopper-authored queries from a prepared MiroFish simulation.

The simulated shopper states the requirement set for each query. Those
requirements are parsed independently from the production query parser.
"""
import argparse, json, re, time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
SHOPPERS = ['Aarav', 'Meera', 'Rohan', 'Sneha', 'Kabir', 'Ananya', 'Vikram', 'Priya',
            'Arjun', 'Nisha', 'Dev', 'Tara']
PROMPT = """You are taking part in a SmartShirts shopping study. Answer in English only.

Your fixed profile is below. Do not change your budget, size or preferences.
{profile}

Write exactly three natural-language search requests that you would type into the SmartShirts search box. Every request must be consistent with your fixed profile. State the requirements you care about in the request itself.

Use this exact format, one request per line:
QUERY: <request> || CHECK: key=value; key=value

Allowed CHECK keys: color, size, fabric, pattern, sleeve, pocket, brand, max_price, min_rating, sort.
Only include requirements actually stated in that request. Use plain INR numbers for max_price.
For patterns use: plain, checked, striped, floral, polka dot, graphic print, camouflage, color block.
For sleeve use: full or half. For pocket use: no, one or two. For sort use: cheapest, highest rated or most reviewed.
Do not invent brands or fields. Do not ask for delivery, live stock, button colors or body measurements.
Example: QUERY: black cotton shirt size M under 1200 rupees || CHECK: color=black; fabric=cotton; size=M; max_price=1200

Output only the three QUERY lines. No commentary, numbering, hashtags or blank lines."""

def call(base, path, payload=None, timeout=300):
    data = json.dumps(payload).encode('utf-8') if payload is not None else None
    req = Request(base + path, data=data, headers={'Content-Type': 'application/json'},
                  method='POST' if payload is not None else 'GET')
    with urlopen(req, timeout=timeout) as response:
        return json.load(response)

def profiles(base, simulation_id):
    data = call(base, f'/api/simulation/{simulation_id}/profiles?platform=reddit')
    return data['data']['profiles']

def pick_shoppers(profiles, names):
    chosen = []
    for name in names:
        match = next((p for p in profiles if name.lower() in str(p.get('name') or p.get('user_name') or '').lower()), None)
        if match:
            chosen.append((name, match))
    return chosen

def parse_checks(raw):
    constraints, notes = {}, []
    for part in re.split(r'[;,]', raw or ''):
        if '=' not in part:
            continue
        key, value = (x.strip() for x in part.split('=', 1))
        key = key.lower().strip()
        value = value.strip().strip('"\'')
        if key == 'color':
            constraints['color'] = value.lower()
            constraints['dominant_color'] = value.lower()
        elif key == 'size':
            constraints['size'] = value.upper()
        elif key == 'fabric':
            constraints['fabric'] = value.lower()
        elif key == 'pattern':
            pattern = {'checked': 'checked_plaid', 'checkered': 'checked_plaid', 'plaid': 'checked_plaid',
                       'striped': ['horizontal_stripes', 'vertical_stripes', 'diagonal_stripes'],
                       'polka dot': 'polka_dot', 'graphic print': 'graphic_print',
                       'color block': 'color_block'}.get(value.lower(), value.lower().replace(' ', '_'))
            constraints['pattern'] = pattern
        elif key == 'sleeve':
            constraints['sleeve'] = {'long': 'full', 'short': 'half'}.get(value.lower(), value.lower())
        elif key == 'pocket':
            constraints['pocket'] = {'none': 'no', 'one': 'single', 'single': 'single',
                                     'two': 'double', 'double': 'double'}.get(value.lower(), value.lower())
        elif key == 'brand':
            constraints['brand'] = value
        elif key == 'max_price':
            number = re.sub(r'[^0-9.]', '', value)
            if number:
                constraints['max_price'] = float(number)
            else:
                notes.append(f'unparsed max_price: {value}')
        elif key == 'min_rating':
            number = re.sub(r'[^0-9.]', '', value)
            if number:
                constraints['min_rating'] = float(number)
            else:
                notes.append(f'unparsed min_rating: {value}')
        elif key == 'sort':
            sort = value.lower().replace(' ', '_')
            constraints['sort'] = {'cheapest': 'lowest_price', 'highest_rated': 'highest_rating',
                                   'most_reviewed': 'most_reviewed'}.get(sort, sort)
        else:
            notes.append(f'unknown check key: {key}')
    return constraints, notes

def parse_queries(text, shopper, profile, agent_id, platform):
    rows, notes = [], []
    for line in text.splitlines():
        match = re.match(r'\s*QUERY:\s*(.+?)\s*(?:\|\|\s*CHECK:\s*(.+))?$', line, re.I)
        if not match:
            continue
        query, checks = match.group(1).strip(), match.group(2)
        constraints, check_notes = parse_checks(checks)
        sort = constraints.pop('sort', None)
        rows.append({'id': f'mf-{shopper.lower()}-{len(rows)+1}', 'shopper': shopper, 'query': query,
                     'constraints': constraints, 'expect': 'search', 'category': 'mirofish_generated',
                     'sort': sort, 'check_raw': checks,
                     'check_notes': check_notes, 'agent_id': agent_id, 'platform': platform,
                     'profile': profile})
    if not rows:
        notes.append('no QUERY lines parsed')
    return rows, notes

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--api', default='http://localhost:5001')
    parser.add_argument('--simulation-id', required=True)
    parser.add_argument('--out', default=str(ROOT / 'evaluation' / 'mirofish_e2e' / 'mirofish_queries.json'))
    parser.add_argument('--platform', default='twitter')
    parser.add_argument('--timeout', type=int, default=420)
    parser.add_argument('--limit', type=int, default=12)
    args = parser.parse_args()
    base = args.api.rstrip('/')
    people = pick_shoppers(profiles(base, args.simulation_id), SHOPPERS)[:args.limit]
    print('selected shoppers:', [name for name, _ in people], flush=True)
    interviews, rows, notes = [], [], []
    for start in range(0, len(people), 4):
        batch = people[start:start + 4]
        payload = {'simulation_id': args.simulation_id, 'platform': args.platform,
                   'timeout': args.timeout, 'interviews': [
                       {'agent_id': int(p.get('agent_id') or p.get('user_id') or p.get('id') or 0),
                        'prompt': PROMPT.format(profile=str(p.get('persona') or p.get('bio') or p.get('description') or p.get('name'))[:1200])}
                       for _, p in batch]}
        print('interviewing', [name for name, _ in batch], flush=True)
        try:
            response = call(base, '/api/simulation/interview/batch', payload, timeout=args.timeout + 60)
            result = response.get('data', {}).get('result', {}).get('results', {})
        except HTTPError as exc:
            result = {'error': exc.read().decode('utf-8', 'replace')[:500]}
        except Exception as exc:
            result = {'error': f'{type(exc).__name__}: {exc}'}
        for name, profile in batch:
            agent_id = int(profile.get('agent_id') or profile.get('user_id') or profile.get('id') or 0)
            entry = result.get(str(agent_id)) or next((v for k, v in result.items() if k.endswith(f'_{agent_id}')), None)
            text = (entry or {}).get('response', '') if isinstance(entry, dict) else ''
            interviews.append({'shopper': name, 'agent_id': agent_id, 'response': text,
                               'error': None if text else str(result)[:500]})
            parsed, parse_notes = parse_queries(text, name, profile, agent_id, args.platform)
            rows += parsed
            notes += [{'shopper': name, 'note': str(n)} for n in parse_notes]
            print(name, 'queries:', len(parsed), flush=True)
        time.sleep(2)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding='utf-8')
    (out.parent / 'mirofish_interviews.json').write_text(json.dumps(interviews, indent=2, ensure_ascii=False), encoding='utf-8')
    (out.parent / 'mirofish_parse_notes.json').write_text(json.dumps(notes, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({'queries': len(rows), 'notes': len(notes), 'out': str(out)}, indent=2))

if __name__ == '__main__':
    main()
