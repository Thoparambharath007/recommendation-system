"""Independent checks against recorded listing fields, not production SQL logic."""
import re
NON_SHIRT = ('pants', 'trousers', 'jeans', 'shorts', 'socks', 'shoes', 'sneakers',
             'jacket', 'blazer', 'coat', 'sweater', 'hoodie', 'sweatshirt', 'vest')
NON_SHIRT_RE = re.compile(r'\b(?:' + '|'.join(NON_SHIRT) + r')s?\b')
HYBRID_RE = re.compile(r'\b(?:jackets?|coats?|blazers?|vests?)\b')

def _non_shirt_hit(title):
    title = str(title or '').lower()
    if re.search(r'\bshirts?\b', title):
        return HYBRID_RE.search(title)
    return NON_SHIRT_RE.search(title)

def _tokens(value, sep):
    return {v.strip().lower() for v in str(value or '').split(sep) if v.strip()}

def _wanted(ok, want):
    return ok in want if isinstance(want, (list, tuple, set)) else ok == want

def _any_token(value, sep, want):
    tokens = _tokens(value, sep)
    return any(str(w).lower() in tokens for w in want) if isinstance(want, (list, tuple, set)) else str(want).lower() in tokens

def check_results(case, result):
    if case.get('expect') == 'unsupported':
        return [] if result.get('mode') in ('unsupported', 'clarification') and not result.get('products') else ['expected_unsupported']
    if case.get('expect') == 'clarification':
        return [] if result.get('mode') == 'clarification' and not result.get('products') else ['expected_clarification']
    products = result.get('products', [])
    if not products:
        return ['no_results']
    issues = []
    for i, p in enumerate(products):
        for field, want in case.get('constraints', {}).items():
            value = p.get(field)
            if field == 'size':
                ok = _any_token(p.get('sizes'), '|', want)
            elif field == 'fabric':
                ok = _any_token(p.get('fabric'), ';', want)
            elif field == 'color':
                ok = _any_token(p.get('color'), '|', want)
            elif field == 'color_excludes':
                ok = isinstance(want, list) and not any(str(w).lower() in _tokens(p.get('color'), '|') for w in want)
            elif field == 'fabric_excludes':
                ok = isinstance(want, list) and not any(str(w).lower() in _tokens(p.get('fabric'), ';') for w in want)
            elif field == 'max_price':
                v = p.get('price_inr_est')
                ok = isinstance(v, (int, float)) and v <= want
            elif field == 'min_rating':
                v = p.get('average_rating')
                ok = isinstance(v, (int, float)) and v >= want
            elif field == 'dominant_color':
                share = p.get('dominant_color_share')
                ok = _wanted(p.get('dominant_color'), want) and isinstance(share, (int, float)) and share >= 0.5
                if not ok:
                    issues.append(f'product[{i}].dominant_color: expected {want!r} with share>=0.5, '
                                  f'got {p.get("dominant_color")!r} ({share!r})')
                    continue
            elif field == 'brand':
                ok = str(value or '').strip().lower() == str(want).strip().lower()
            elif field == 'title_excludes':
                title = str(p.get('title') or '').lower()
                ok = not any(term in title for term in want)
            else:
                ok = _wanted(value, want)
            if not ok:
                got = p.get('sizes') if field == 'size' else p.get('fabric') if field == 'fabric' else value
                issues.append(f'product[{i}].{field}: expected {want!r}, got {got!r}')
        if case.get('non_shirt_titles', True):
            title = str(p.get('title') or '').lower()
            hit = _non_shirt_hit(title)
            if hit:
                issues.append(f'product[{i}].title: non-shirt term {hit.group()!r} in {title!r}')
        price = p.get('price_inr_est')
        if case.get('sort') == 'lowest_price' and i and isinstance(price, (int, float)):
            previous = products[i - 1].get('price_inr_est')
            if isinstance(previous, (int, float)) and price < previous:
                issues.append(f'product[{i}].price_inr_est: sort order broken ({previous} then {price})')
        rating = p.get('average_rating')
        if case.get('sort') == 'highest_rating' and i and isinstance(rating, (int, float)):
            previous = products[i - 1].get('average_rating')
            if isinstance(previous, (int, float)) and rating > previous:
                issues.append(f'product[{i}].average_rating: sort order broken ({previous} then {rating})')
        count = p.get('rating_number')
        if case.get('sort') == 'most_reviewed' and i and isinstance(count, (int, float)):
            previous = products[i - 1].get('rating_number')
            if isinstance(previous, (int, float)) and count > previous:
                issues.append(f'product[{i}].rating_number: sort order broken ({previous} then {count})')
    return issues
