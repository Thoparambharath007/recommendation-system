"""Second-pass colour/design rules on saved model scores (no GPU). Fixes two problems seen in the audit:
1) tone-on-tone prints called 'plain'; 2) prints on a solid shirt called stripes/camo/colour-block ('multicolor')."""
import json, re
import numpy as np, pandas as pd

KW = {'striped': r'stripe', 'tie_dye': r'tie[\s-]?dye', 'camouflage': r'\bcamo', 'color_block': r'colou?r[\s-]?block|two[\s-]?tone|contrast',
      'raglan_contrast': r'raglan|baseball (?:tee|t-shirt|shirt)|3/4', 'ringer': r'ringer',
      'all_over_print': r'all[\s-]?over|allover|\b3d\b|sublimat|full print|print all over'}
PLAIN_TITLE = r'\bplain\b|\bblank\b|\bbasic\b|\bsolid\b|essential|undershirt|\bpack\b|multipack|\bheavyweight\b|\bpocket tee\b'
PRINT_TITLE = r'graphic|print|logo|funny|vintage|shirt for|gift|tee for|saying|quote|band|movie|novelty|design'


def _load(s):
    try: return json.loads(s) if isinstance(s, str) else {}
    except Exception: return {}


def refine(df):
    df = df.copy()
    dp = df.design_probs.map(_load)
    get = lambda k: dp.map(lambda d: d.get(k, 0.0))
    printp = get('graphic_print') + get('text_print') + get('small_logo')
    plainp = get('plain') + get('heather')
    tl = df.title.fillna('').str.lower()
    main_share = df.color_candidates.map(lambda s: (_load(s) or [{}])[0].get('share', np.nan) if _load(s) else np.nan)
    others = df.other_colors.fillna('')
    design = df.design.fillna('unknown').copy()

    # 1) fabric-pattern designs need confirmation, otherwise they are prints on a solid shirt
    ok = pd.Series(False, index=df.index)
    for d, rx in KW.items():
        m = design.eq(d)
        kw = tl.str.contains(rx, regex=True)
        conf = df.design_conf.fillna(0)
        if d == 'tie_dye': strong = conf >= .75
        elif d == 'raglan_contrast': strong = conf >= .85
        elif d == 'all_over_print': strong = (conf >= .6) & (main_share < .55)
        elif d == 'camouflage': strong = (conf >= .9) & (main_share < .6) & (printp < .1)
        else: strong = (conf >= .8) & (printp < .15)
        ok |= m & (kw | strong)
    demote = design.isin(list(KW)) & ~ok
    design[demote] = np.where(get('text_print')[demote] > get('graphic_print')[demote], 'text_print', 'graphic_print')

    # 2) 'plain' needs real plain evidence
    plain_ok = (plainp >= .6) | ((plainp >= .4) & tl.str.contains(PLAIN_TITLE, regex=True) & ~tl.str.contains(PRINT_TITLE, regex=True))
    was_plain = df.color_type.eq('plain')
    design[was_plain & ~plain_ok & design.isin(['plain', 'heather', 'unknown'])] = 'tone_on_tone_print'

    # rebuild colour type / label
    main = df.color_main.fillna('')
    ctype = df.color_type.copy(); label = df.color_label.copy()
    fab_multi = design.isin(list(KW))
    pack = df.color_type.eq('assorted_pack')
    oth_txt = others.str.replace('|', ', ', regex=False).str.split(', ').map(lambda x: ', '.join([y for y in x if y][:4]))
    for i in df.index[~pack & df.color_type.ne('unknown')]:
        d = design[i]
        if fab_multi[i]:
            if others[i]: ctype[i] = 'multicolor'; label[i] = f"multicolor ({d.replace('_', ' ')}): " + ', '.join([main[i]] + [o for o in others[i].split('|') if o][:4])
            else: ctype[i] = 'solid_with_pattern'; label[i] = f"{main[i]} {d.replace('_', ' ')} (tones of one colour)"
        elif d == 'tone_on_tone_print':
            ctype[i] = 'solid_with_print'; label[i] = f"{main[i]} with tone-on-tone print"
        elif d in ('graphic_print', 'text_print', 'small_logo') or ctype[i] in ('multicolor', 'solid_with_pattern'):
            ctype[i] = 'solid_with_print'
            kind = 'small logo' if d == 'small_logo' else 'print'
            label[i] = f"{main[i]} with {oth_txt[i]} {kind}" if others[i] else f"{main[i]} with {kind}"
    df['design'] = design; df['color_type'] = ctype; df['color_label'] = label
    df['print_prob'] = printp.round(3); df['plain_prob'] = plainp.round(3)
    df['is_plain'] = df.color_type.eq('plain')
    return df
