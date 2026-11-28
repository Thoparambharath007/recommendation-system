"""Generate systematic query coverage from the catalog's recorded vocabulary.

Constraints are authored independently of the production query parser. The
vocabulary is read from /api/filters and /api/health so every recorded value is exercised.
"""
import argparse, json
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
PATTERN_PHRASES = {
    'plain': 'plain', 'horizontal_stripes': 'horizontal striped', 'vertical_stripes': 'vertical striped',
    'diagonal_stripes': 'diagonal striped', 'checked_plaid': 'checked', 'polka_dot': 'polka dot',
    'floral': 'floral', 'graphic_print': 'graphic print', 'camouflage': 'camouflage',
    'color_block': 'color block', 'other': 'other pattern',
}
STRIPES = ['horizontal_stripes', 'vertical_stripes', 'diagonal_stripes']
TRICKY_BRANDS = ['Buttoned Down', 'Goodthreads', 'Amazon Essentials', 'COOFANDY', 'Van Heusen',
                 'Calvin Klein', '28 Palms', 'IZOD', 'Tommy Hilfiger', 'Nautica', 'Haggar',
                 'Geoffrey Beene', 'TAM WARE', 'Paul Fredrick', 'Dickies', 'adidas', 'Aiyino',
                 'Alberto Danelli', 'AKADEMIKS', 'A&E Designs']

def fetch(url):
    with urlopen(url, timeout=30) as r:
        return json.load(r)

def build(options):
    rows = []
    def add(query, constraints=None, expect='search', category='single', sort=None, shopper=None):
        rows.append({'id': f'cov-{len(rows)+1:03d}', 'query': query, 'constraints': constraints or {},
                     'expect': expect, 'category': category, 'sort': sort, 'shopper': shopper})
    for q in ['Show me shirts', 'shirts', "men's shirts", 'I need a shirt', 'Show me some options']:
        add(q, category='general')
    for c in options['colors']:
        add(f'Show me {c} shirts', {'color': c, 'dominant_color': c}, category='color')
    for p in options['patterns']:
        phrase = PATTERN_PHRASES.get(p, p.replace('_', ' '))
        want = STRIPES if p in STRIPES else p
        add(f'Show me {phrase} shirts', {'pattern': want}, category='pattern')
    for s in options['sizes']:
        add(f'Show me shirts in size {s}', {'size': s}, category='size')
    for label, s in [('full sleeve', 'full'), ('long sleeve', 'full'), ('half sleeve', 'half'), ('short sleeve', 'half')]:
        add(f'Show me {label} shirts', {'sleeve': s}, category='sleeve')
    for f in options['fabrics']:
        add(f'Show me {f} shirts', {'fabric': f}, category='fabric')
    for f in options['fits']:
        add(f'Show me {f} shirts', {'fit_type': f}, category='fit')
    for label, p in [('no pockets', 'no'), ('one pocket', 'single'), ('two pockets', 'double')]:
        add(f'Show me shirts with {label}', {'pocket': p}, category='pocket')
    for price in [500, 800, 1000, 1200, 1500, 2000, 3000, 5000]:
        add(f'Show me shirts under {price} rupees', {'max_price': price}, category='price')
    for rating in [4.0, 4.5]:
        add(f'Show me shirts rated at least {rating} stars', {'min_rating': rating}, category='rating')
    add('Show me the cheapest cotton shirts', {'fabric': 'cotton'}, category='sort', sort='lowest_price')
    add('Show me the highest rated black shirts', {'color': 'black', 'dominant_color': 'black'}, category='sort', sort='highest_rating')
    add('Show me the most reviewed white shirts', {'color': 'white', 'dominant_color': 'white'}, category='sort', sort='most_reviewed')
    for b in TRICKY_BRANDS:
        add(f'Show me {b} shirts', {'brand': b}, category='brand')
    combined = [
        ('Blue cotton shirt size M under 1500 INR', {'color': 'blue', 'dominant_color': 'blue', 'fabric': 'cotton', 'size': 'M', 'max_price': 1500}),
        ('Plain black office shirt size M under 1200', {'color': 'black', 'dominant_color': 'black', 'pattern': 'plain', 'size': 'M', 'max_price': 1200}),
        ('White formal shirt size L under 2000', {'color': 'white', 'dominant_color': 'white', 'size': 'L', 'max_price': 2000}),
        ('Maroon full sleeve shirt size S under 1500', {'color': 'maroon', 'dominant_color': 'maroon', 'sleeve': 'full', 'size': 'S', 'max_price': 1500}),
        ('Light blue striped formal shirt size M under 2500', {'color': 'light blue', 'pattern': STRIPES, 'size': 'M', 'max_price': 2500}),
        ('Green half sleeve casual shirt size L under 3000', {'color': 'green', 'dominant_color': 'green', 'sleeve': 'half', 'size': 'L', 'max_price': 3000}),
        ('Pink office shirt with no pockets size S under 1800', {'color': 'pink', 'dominant_color': 'pink', 'pocket': 'no', 'size': 'S', 'max_price': 1800}),
        ('Grey comfortable casual shirt size XL under 900', {'color': 'grey', 'dominant_color': 'grey', 'size': 'XL', 'max_price': 900}),
        ('Navy full sleeve office shirt size L under 1300', {'color': 'navy', 'dominant_color': 'navy', 'sleeve': 'full', 'size': 'L', 'max_price': 1300}),
        ('Floral half sleeve shirt size M under 2200', {'pattern': 'floral', 'sleeve': 'half', 'size': 'M', 'max_price': 2200}),
        ('Checked single pocket shirt size S under 1600', {'pattern': 'checked_plaid', 'pocket': 'single', 'size': 'S', 'max_price': 1600}),
        ('Plain white cotton shirt size M under 1000', {'color': 'white', 'dominant_color': 'white', 'pattern': 'plain', 'fabric': 'cotton', 'size': 'M', 'max_price': 1000}),
        ('Black shirt with two pockets under 1500', {'color': 'black', 'dominant_color': 'black', 'pocket': 'double', 'max_price': 1500}),
        ('Blue denim shirt size XL under 2000', {'color': 'denim', 'dominant_color': 'denim', 'fabric': 'denim', 'size': 'XL', 'max_price': 2000}),
        ('Brown linen shirt half sleeve size L under 2500', {'color': 'brown', 'dominant_color': 'brown', 'fabric': 'linen', 'sleeve': 'half', 'size': 'L', 'max_price': 2500}),
        ('Olive green shirt size M under 1400', {'color': 'olive', 'dominant_color': 'olive', 'size': 'M', 'max_price': 1400}),
        ('Beige regular fit shirt size XL under 1700', {'color': 'beige', 'dominant_color': 'beige', 'fit_type': 'regular fit', 'size': 'XL', 'max_price': 1700}),
        ('Charcoal slim fit shirt size M under 2000', {'color': 'charcoal', 'dominant_color': 'charcoal', 'fit_type': 'slim fit', 'size': 'M', 'max_price': 2000}),
        ('Red checkered shirt size L under 1300', {'color': 'red', 'pattern': 'checked_plaid', 'size': 'L', 'max_price': 1300}),
        ('Turquoise shirt for the beach size M under 1200', {'color': 'turquoise', 'dominant_color': 'turquoise', 'size': 'M', 'max_price': 1200}),
        ('White shirt with vertical stripes size M under 1500', {'color': 'white', 'pattern': 'vertical_stripes', 'size': 'M', 'max_price': 1500}),
        ('Black graphic print shirt size L under 1800', {'color': 'black', 'pattern': 'graphic_print', 'size': 'L', 'max_price': 1800}),
    ]
    for q, c in combined:
        add(q, c, category='combined')
    typos = [
        ('a white shrt for officie work', {'color': 'white', 'dominant_color': 'white'}),
        ('blak shirt under 1200', {'color': 'black', 'dominant_color': 'black', 'max_price': 1200}),
        ('cottn shirt size m', {'fabric': 'cotton', 'size': 'M'}),
        ('navy blue shrit full sleve', {'color': 'navy', 'dominant_color': 'navy', 'sleeve': 'full'}),
        ('shws me florl shirts', {'pattern': 'floral'}),
        ('chekered shirt under 1500', {'pattern': 'checked_plaid', 'max_price': 1500}),
    ]
    for q, c in typos:
        add(q, c, category='typo')
    unsupported = ['Shirt delivered tomorrow', 'Black shirt with red buttons', 'What size fits my chest?',
                   'In-stock black shirts only', 'Shirts with free returns', 'Certified organic cotton shirts']
    for q in unsupported:
        add(q, expect='unsupported', category='unsupported')
    for q in ['pizza near me', 'best laptop under 50000', 'weather in Mumbai today', 'tell me a joke']:
        add(q, expect='clarification', category='irrelevant')
    add('Show me shirts without pockets', {'pocket': 'no'}, category='negation')
    add('Show me shirts that are not black', {'color_excludes': ['black']}, category='negation')
    add('Show me shirts with no polyester', {'fabric_excludes': ['polyester']}, category='negation')
    add('Show me black or navy shirts under 1500', {'color': ['black', 'navy'], 'max_price': 1500}, category='alternative')
    add('Show me blue and white striped shirts under 2000', {'color': ['blue', 'white'], 'pattern': STRIPES, 'max_price': 2000}, category='alternative')
    add('Show me cotton or linen shirts under 2000', {'fabric': ['cotton', 'linen'], 'max_price': 2000}, category='alternative')
    add('Show me shirts under 1 rupee', {'max_price': 1}, category='boundary')
    add('Show me shirts under 1000000 rupees', {'max_price': 1000000}, category='boundary')
    add('Show me shirts rated at least 5 stars', {'min_rating': 5}, category='boundary')
    return rows

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--api', default='http://127.0.0.1:8010')
    parser.add_argument('--out', default=str(ROOT / 'evaluation' / 'coverage_cases.json'))
    args = parser.parse_args()
    api = args.api.rstrip('/')
    options = fetch(api + '/api/filters')
    # Colour, pattern and size are no longer UI filters; their catalog words come from /api/health.
    vocabulary = fetch(api + '/api/health')['vocabulary']
    options['colors'] = vocabulary.get('color', [])
    options['patterns'] = [p for p in vocabulary.get('pattern', []) if p != 'unknown']
    options['sizes'] = vocabulary.get('sizes', [])
    rows = build(options)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(rows, indent=2), encoding='utf-8')
    counts = {}
    for r in rows:
        counts[r['category']] = counts.get(r['category'], 0) + 1
    print(json.dumps({'cases': len(rows), 'by_category': counts}, indent=2))

if __name__ == '__main__':
    main()
