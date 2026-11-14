"""Turn MiroFish shopper output into independently checkable evaluation cases.

The live shoppers were asked to state their own CHECK line, but several added
requirements that were not in the query. Constraints here are re-derived from
the query text only; the shopper CHECK is kept as provenance, not ground truth.
"""
import json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SIMULATION_ID = 'sim_6a77a8cf8e56'

COLORS = ['beige', 'black', 'blue', 'brown', 'burgundy', 'charcoal', 'coral', 'cream',
          'dark green', 'denim', 'gold', 'green', 'grey', 'hot pink', 'indigo', 'khaki',
          'lavender', 'light blue', 'lime', 'maroon', 'mint', 'mustard', 'navy', 'olive',
          'orange', 'peach', 'pink', 'plum', 'purple', 'red', 'rust', 'sage', 'silver',
          'tan', 'teal', 'turquoise', 'white', 'yellow']
COLOR_ALIASES = {c: c for c in COLORS}
COLOR_ALIASES.update({'navy blue': 'navy', 'dark blue': 'navy', 'deep blue': 'navy',
                      'gray': 'grey', 'charcoal grey': 'charcoal', 'charcoal gray': 'charcoal',
                      'light-blue': 'light blue', 'dark-green': 'dark green'})
STRIPES = ['horizontal_stripes', 'vertical_stripes', 'diagonal_stripes']
PATTERN_ALIASES = [
    ('checked', 'checked_plaid'), ('checkered', 'checked_plaid'), ('plaid', 'checked_plaid'),
    ('striped', STRIPES), ('stripes', STRIPES), ('floral', 'floral'),
    ('polka dot', 'polka_dot'), ('polka-dot', 'polka_dot'),
    ('graphic print', 'graphic_print'), ('graphic', 'graphic_print'),
    ('camouflage', 'camouflage'), ('camo', 'camouflage'),
    ('color block', 'color_block'), ('colour block', 'color_block'),
    ('solid color', 'plain'), ('solid colour', 'plain'), ('solid fabric', 'plain'),
    ('plain', 'plain'),
]
FABRICS = ['bamboo', 'canvas', 'cashmere', 'chambray', 'corduroy', 'cotton', 'denim',
           'elastane', 'flannel', 'fleece', 'jersey', 'lace', 'linen', 'lycra', 'lyocell',
           'modal', 'nylon', 'oxford', 'polyester', 'poplin', 'rayon', 'satin',
           'seersucker', 'silk', 'spandex', 'twill', 'velvet', 'viscose', 'wool']
SIZE_RE = re.compile(r'\bsize\s+(XXS|XS|S|M|L|XL|XXL|3XL|4XL|5XL|6XL|7XL|8XL)\b', re.I)
NUMERIC_SIZE_RE = re.compile(r'\bsize\s+(\d{2})\b', re.I)

def _mentions(query, word):
    return re.search(r'\b' + re.escape(word) + r'\b', query, re.I) is not None

def colors_in(query):
    found, masked = [], query
    for alias in sorted(COLOR_ALIASES, key=len, reverse=True):
        pattern = re.compile(r'\b' + re.escape(alias) + r'\b', re.I)
        if pattern.search(masked):
            found.append(COLOR_ALIASES[alias])
            masked = pattern.sub(' ', masked)
    return list(dict.fromkeys(found))

def pattern_in(query):
    for phrase, value in PATTERN_ALIASES:
        if re.search(r'\b' + re.escape(phrase) + r'\b', query, re.I):
            return value
    return None

def derive(query):
    q = query.lower()
    constraints, notes = {}, []
    found_colors = colors_in(q)
    if found_colors:
        constraints['color'] = found_colors[0] if len(found_colors) == 1 else found_colors
    pattern = pattern_in(q)
    if pattern:
        constraints['pattern'] = pattern
    elif found_colors and len(found_colors) == 1:
        constraints['dominant_color'] = found_colors[0]

    size = NUMERIC_SIZE_RE.search(q)
    if size:
        constraints['size'] = size.group(1)
        notes.append(f'unsupported_numeric_size:{size.group(1)} (catalog has letter sizes only)')
    else:
        size = SIZE_RE.search(q)
        if size:
            constraints['size'] = size.group(1).upper()

    sleeve = None
    if re.search(r'\bsleeveless\b', q):
        notes.append('unsupported_attribute:sleeveless (catalog records full/half only)')
    elif re.search(r'\b(?:long|full)[- ]sleeves?\b', q):
        sleeve = 'full'
    elif re.search(r'\b(?:short|half)[- ]sleeves?\b', q):
        sleeve = 'half'
    if sleeve:
        constraints['sleeve'] = sleeve

    pocket = None
    if re.search(r'\b(?:no|without)\s+pockets?\b', q):
        pocket = 'no'
    elif re.search(r'\b(?:one|single)\s+pocket\b', q):
        pocket = 'single'
    elif re.search(r'\b(?:two|double)\s+pockets?\b', q):
        pocket = 'double'
    if pocket:
        constraints['pocket'] = pocket

    for fabric in FABRICS:
        if _mentions(q, fabric):
            if re.search(r'\b(?:preferably|prefer|ideally|would like)\b[^.]{0,20}\b' + re.escape(fabric) + r'\b', q):
                notes.append(f'soft_preference:{fabric} (not enforced)')
            else:
                constraints['fabric'] = fabric
            break

    price = re.search(
        r'\b(?:under|below|less than|within|up to|max(?:imum)?|no more than|budget(?: of| is)?|around|about)\s*'
        r'(?:rs\.?|inr|\u20b9)?\s*([0-9][0-9,]*)\b', q, re.I)
    if not price:
        price = re.search(r'\b([0-9][0-9,]*)\s*(?:rupees|rs\.?|inr)\b', q, re.I)
    if price:
        constraints['max_price'] = float(price.group(1).replace(',', ''))
        if re.search(r'\b(?:around|about)\b', price.group(0), re.I):
            notes.append('approximate_budget')

    rating = re.search(r'\b(?:at least|minimum|min\.?|over|above)\s*([0-9.]+)\s*(?:stars?|rating)', q)
    if not rating:
        rating = re.search(r'\b([0-9.]+)\s*\+?\s*stars?\b', q)
    if rating:
        constraints['min_rating'] = float(rating.group(1))
    elif re.search(r'\b(?:good|great|positive)\s+reviews?\b', q):
        notes.append('soft_preference:good reviews (not enforced)')

    sort = None
    if re.search(r'\b(?:cheapest|lowest price|least expensive|most affordable)\b', q):
        sort = 'lowest_price'
    elif re.search(r'\b(?:highest rated|best rated|top rated)\b', q):
        sort = 'highest_rating'
    elif re.search(r'\b(?:most reviewed|most popular)\b', q):
        sort = 'most_reviewed'

    for soft in ('office', 'formal', 'business', 'casual', 'party', 'brunch', 'comfortable',
                 'versatile', 'stylish', 'professional', 'good quality', 'simple',
                 'spread collar', 'button down', 'daily wear', 'affordable', 'within budget'):
        if _mentions(q, soft) or soft in q:
            notes.append(f'soft_preference:{soft}')
    return constraints, sort, list(dict.fromkeys(notes))

INITIAL_POSTS = [
    ('mf-post-01', "I'm looking for a cotton shirt, mainly blue, size M, with a budget under 1500 rupees.",
     {'color': 'blue', 'dominant_color': 'blue', 'fabric': 'cotton', 'size': 'M', 'max_price': 1500}, None),
    ('mf-post-02', "I need a grey casual shirt, size XL, budget within 900 rupees.",
     {'color': 'grey', 'dominant_color': 'grey', 'size': 'XL', 'max_price': 900}, None),
    ('mf-post-03', "I need a pink formal shirt, size S, with no pockets, budget up to 1800 rupees.",
     {'color': 'pink', 'dominant_color': 'pink', 'size': 'S', 'pocket': 'no', 'max_price': 1800}, None),
    ('mf-post-04', "I'm buying a gift: a dark blue full-sleeve formal shirt, size L.",
     {'color': ['navy', 'blue'], 'dominant_color': ['navy', 'blue'], 'sleeve': 'full', 'size': 'L'}, None),
    ('mf-post-05', "I like a versatile pure black formal shirt, cotton, size M, budget no more than 1200 rupees.",
     {'color': 'black', 'dominant_color': 'black', 'fabric': 'cotton', 'size': 'M', 'max_price': 1200}, None),
    ('mf-post-06', "I need a pure white formal shirt, size L, for the office. Keep the design simple with no decorations.",
     {'color': 'white', 'dominant_color': 'white', 'size': 'L'}, None),
    ('mf-post-07', "I like a light blue striped formal shirt, size M, budget around 2500 rupees.",
     {'color': 'light blue', 'pattern': STRIPES, 'size': 'M', 'max_price': 2500}, None),
    ('mf-post-08', "I'm looking for a floral half-sleeve shirt, size M, for a weekend brunch, budget within 2200 rupees.",
     {'pattern': 'floral', 'sleeve': 'half', 'size': 'M', 'max_price': 2200}, None),
    ('mf-post-09', "I need a maroon long-sleeve shirt, size S, for a party.",
     {'color': 'maroon', 'dominant_color': 'maroon', 'sleeve': 'full', 'size': 'S'}, None),
    ('mf-post-10', "I'm a budget buyer looking for the cheapest blue shirt, size XL, for casual wear, budget within 800 rupees.",
     {'color': 'blue', 'dominant_color': 'blue', 'size': 'XL', 'max_price': 800}, 'lowest_price'),
    ('mf-post-11', "I need a checked shirt, size S, with a single pocket, for casual wear, budget within 1600 rupees.",
     {'pattern': 'checked_plaid', 'size': 'S', 'pocket': 'single', 'max_price': 1600}, None),
]
POST_ZH = [
    '我正在寻找一件棉质衬衫，主要颜色是蓝色，尺码是 M，预算在 1500 元人民币以下。',
    '我需要一件灰色的休闲衬衫，XL 码，最好是棉质的。我预算在 900 元以内。',
    '我需要一件粉色的正装衬衫，尺码 S，没有口袋。预算最高可达 1800 元。',
    '我需要一件深蓝色的全袖正装衬衫，尺码 L。面料最好是棉质的。',
    '我喜欢百搭的纯黑色正装衬衫，棉质面料，尺码 M。预算不超过 1200 元。',
    '我需要一件洁白的正装衬衫，尺码 L，用于办公场合。设计要简洁，没有任何装饰。',
    '我喜欢浅蓝色的条纹正装衬衫，尺码 M，正式风格。预算在 2500 元左右。',
    '我正在寻找一件带有花卉图案的半袖衬衫，尺码 M，适合周末早午餐。预算在 2200 元以内。',
    '我需要一件深红色的长袖衬衫，尺码 S，用于参加聚会。面料和舒适度是首要考虑因素。',
    '我是预算有限的买家，我需要寻找最便宜的蓝色衬衫，尺码 XL，用于休闲场合。预算在 800 元以内。',
    '我需要一件格子花纹衬衫，尺码 S，单口袋，用于休闲场合。预算在 1600 元以内。',
]

EXTRA_POST_NOTES = {
    'mf-post-02': ['soft_preference:cotton (preferably, not enforced)'],
    'mf-post-04': ['soft_preference:cotton (preferably, not enforced)'],
    'mf-post-06': ['soft_preference:no decorations (not enforced)'],
    'mf-post-07': ['approximate_budget'],
    'mf-post-09': ['soft_preference:fabric and comfort (not enforced)'],
    'mf-post-10': ['soft_preference:casual (not enforced)'],
}

def initial_cases():
    rows = []
    for (cid, query, constraints, sort), zh in zip(INITIAL_POSTS, POST_ZH):
        rows.append({'id': cid, 'query': query, 'constraints': constraints, 'expect': 'search',
                     'category': 'mirofish_initial_post', 'sort': sort, 'shopper': 'MiroFish initial event',
                     'provenance': {'source': 'mirofish_initial_post', 'simulation_id': SIMULATION_ID,
                                    'post_index': int(cid[-2:]) - 1, 'original_zh': zh,
                                    'translation_note': 'Translated to English; 元 amounts normalized to INR because the scenario and catalog use INR.'},
                     'notes': ['translated_from_zh', 'currency_normalized_yuan_to_inr'] + EXTRA_POST_NOTES.get(cid, [])})
    return rows

def main():
    source = ROOT / 'evaluation' / 'mirofish_e2e' / 'mirofish_queries.json'
    out = ROOT / 'evaluation' / 'mirofish_cases.json'
    rows = []
    for raw in json.loads(source.read_text(encoding='utf-8')):
        constraints, sort, notes = derive(raw['query'])
        given = raw.get('constraints', {})
        dropped = {k: v for k, v in given.items() if k not in constraints}
        if dropped:
            notes.append('dropped_unstated_checks:' + ','.join(sorted(dropped)))
        rows.append({'id': 'mf-int-' + raw['id'].removeprefix('mf-'), 'query': raw['query'],
                     'constraints': constraints, 'expect': 'search', 'category': 'mirofish_interview',
                     'sort': sort, 'shopper': raw.get('shopper'),
                     'provenance': {'source': 'mirofish_interview', 'simulation_id': SIMULATION_ID,
                                    'agent_id': raw.get('agent_id'), 'shopper': raw.get('shopper'),
                                    'profile_name': raw.get('shopper'), 'shopper_check': given,
                                    'shopper_sort': raw.get('sort')},
                     'notes': notes})
    rows += initial_cases()
    out.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding='utf-8')
    changed = sum(1 for r in rows if any(n.startswith('dropped_unstated_checks') for n in r['notes']))
    print(json.dumps({'cases': len(rows), 'interview': len(rows) - len(INITIAL_POSTS),
                      'initial_posts': len(INITIAL_POSTS), 'queries_with_dropped_checks': changed,
                      'out': str(out)}, indent=2))

if __name__ == '__main__':
    main()
