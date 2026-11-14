"""Pure image decisions, independent of GPU/model/network code.

Colors are photographic appearance estimates, not physical dye measurements.
No family mapping, top-N color limit, skin-color deletion or whole-crop fallback.
"""
import numpy as np
from scipy import ndimage


# Distinct shade labels: intentionally no gold->yellow or maroon->red mapping.
# Multiple swatches describe each name; these prototypes must be checked on the pilot.
PALETTE = {
    'black': [(0, 0, 0), (18, 18, 18), (32, 32, 36)],
    'charcoal': [(50, 50, 54), (65, 65, 70), (78, 80, 85)],
    'grey': [(105, 105, 108), (128, 128, 130), (150, 150, 152), (168, 168, 170)],
    'silver': [(192, 192, 195), (205, 205, 208)],
    'white': [(255, 255, 255), (246, 246, 246), (238, 239, 242), (228, 229, 232)],
    'cream': [(245, 235, 210), (255, 253, 208), (250, 245, 225), (240, 230, 200)],
    'beige': [(225, 210, 180), (220, 200, 170), (232, 220, 195)],
    'tan': [(210, 180, 140), (200, 170, 130), (190, 160, 120)],
    'khaki': [(195, 180, 125), (185, 175, 120), (170, 160, 110)],
    'brown': [(120, 70, 40), (101, 67, 33), (150, 100, 60), (80, 50, 30)],
    'rust': [(183, 65, 14), (165, 80, 45), (180, 85, 50)],
    'yellow': [(255, 220, 40), (245, 230, 100), (250, 240, 150), (230, 210, 60)],
    'mustard': [(195, 145, 25), (185, 140, 30), (200, 155, 35)],
    'gold': [(212, 175, 55), (222, 185, 75), (205, 170, 70)],
    'orange': [(230, 120, 40), (255, 140, 0), (240, 150, 60)],
    'coral': [(255, 127, 80), (240, 128, 110), (235, 110, 95)],
    'peach': [(255, 218, 185), (250, 200, 160), (245, 205, 175)],
    'red': [(200, 40, 40), (220, 30, 50), (178, 34, 34), (235, 70, 60)],
    'burgundy': [(115, 20, 50), (128, 0, 40), (100, 20, 45), (90, 15, 40)],
    'maroon': [(120, 20, 30), (110, 25, 25), (128, 0, 0), (100, 30, 30)],
    'pink': [(240, 160, 180), (255, 182, 193), (231, 130, 160), (210, 150, 155)],
    'hot pink': [(255, 105, 180), (231, 60, 120), (220, 40, 120)],
    'purple': [(120, 60, 160), (128, 0, 128), (100, 50, 140), (148, 100, 200)],
    'lavender': [(180, 150, 215), (200, 175, 230), (190, 170, 225)],
    'plum': [(110, 40, 100), (142, 69, 133), (100, 30, 90)],
    'blue': [(65, 105, 225), (30, 100, 200), (0, 90, 180), (100, 149, 237)],
    'light blue': [(135, 185, 230), (170, 205, 235), (150, 200, 235), (190, 220, 240), (200, 230, 245)],
    'denim': [(95, 125, 170), (80, 110, 155), (110, 140, 180), (70, 95, 140)],
    'navy': [(0, 0, 128), (20, 35, 85), (30, 45, 70), (25, 40, 100)],
    'indigo': [(75, 0, 130), (60, 50, 125), (55, 45, 110)],
    'teal': [(30, 130, 130), (0, 128, 128), (20, 100, 110), (0, 150, 150)],
    'turquoise': [(64, 224, 208), (56, 190, 190), (70, 200, 200), (0, 191, 191)],
    'green': [(60, 140, 60), (34, 139, 34), (0, 128, 0), (90, 170, 90)],
    'dark green': [(20, 90, 50), (0, 100, 0), (25, 70, 40), (34, 85, 50)],
    'lime': [(155, 205, 50), (180, 220, 70), (140, 200, 40)],
    'mint': [(170, 225, 190), (152, 220, 180), (190, 235, 210)],
    'olive': [(110, 110, 50), (128, 128, 0), (85, 107, 47), (107, 107, 60), (75, 83, 32)],
    'sage': [(150, 160, 120), (165, 175, 140), (140, 155, 125)],
}

PATTERN_PROMPTS = {
    'plain': ['plain solid-colored shirt without a pattern', 'unpatterned shirt with solid fabric'],
    'horizontal_stripes': ['shirt with horizontal stripes running left to right', 'horizontally striped shirt'],
    'vertical_stripes': ['shirt with vertical stripes running top to bottom', 'vertically striped shirt'],
    'diagonal_stripes': ['shirt with diagonal stripes', 'shirt with slanted stripe lines'],
    'checked_plaid': ['checked plaid shirt with intersecting horizontal and vertical lines', 'gingham checkered shirt'],
    'polka_dot': ['shirt covered in polka dots', 'shirt with repeated small dots'],
    'floral': ['shirt with a floral flower print', 'shirt patterned with flowers and leaves'],
    'graphic_print': ['shirt with a printed graphic or logo or text', 'shirt with a geometric or abstract print'],
    'camouflage': ['shirt with a camouflage pattern', 'camo patterned shirt'],
    'color_block': ['color block shirt with large contrasting panels', 'shirt divided into differently colored halves'],
    'other': ['shirt with a complex mixed pattern', 'shirt with a textured or unusual pattern'],
}


def srgb_to_lab(rgb):
    c = np.asarray(rgb, dtype=float) / 255
    linear = np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)
    matrix = np.array([[.4124564, .3575761, .1804375], [.2126729, .7151522, .0721750],
                       [.0193339, .1191920, .9503041]])
    xyz = (linear @ matrix.T) / np.array([.95047, 1, 1.08883])
    f = np.where(xyz > 216 / 24389, np.cbrt(xyz), (24389 / 27 * xyz + 16) / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]),
                     200 * (f[..., 1] - f[..., 2])], axis=-1)


def delta_e_2000(x, y):
    """CIEDE2000 distance, broadcasting over leading dimensions."""
    L1, a1, b1 = np.moveaxis(np.asarray(x, float), -1, 0)
    L2, a2, b2 = np.moveaxis(np.asarray(y, float), -1, 0)
    c1, c2 = np.hypot(a1, b1), np.hypot(a2, b2)
    c7 = ((c1 + c2) / 2) ** 7
    g = .5 * (1 - np.sqrt(c7 / (c7 + 25 ** 7)))
    ap1, ap2 = (1 + g) * a1, (1 + g) * a2
    cp1, cp2 = np.hypot(ap1, b1), np.hypot(ap2, b2)
    h1, h2 = np.degrees(np.arctan2(b1, ap1)) % 360, np.degrees(np.arctan2(b2, ap2)) % 360
    dh = (h2 - h1 + 180) % 360 - 180
    zero = cp1 * cp2 == 0
    dh = np.where(zero, 0, dh)
    dH = 2 * np.sqrt(cp1 * cp2) * np.sin(np.radians(dh) / 2)
    lb, cb = (L1 + L2) / 2, (cp1 + cp2) / 2
    hs = h1 + h2
    hb = np.where(zero, hs, np.where(np.abs(h1 - h2) <= 180, hs / 2,
                                   np.where(hs < 360, (hs + 360) / 2, (hs - 360) / 2)))
    t = (1 - .17 * np.cos(np.radians(hb - 30)) + .24 * np.cos(np.radians(2 * hb))
         + .32 * np.cos(np.radians(3 * hb + 6)) - .20 * np.cos(np.radians(4 * hb - 63)))
    sl = 1 + .015 * (lb - 50) ** 2 / np.sqrt(20 + (lb - 50) ** 2)
    sc, sh = 1 + .045 * cb, 1 + .015 * cb * t
    rt = -2 * np.sqrt(cb ** 7 / (cb ** 7 + 25 ** 7)) * np.sin(
        np.radians(60 * np.exp(-((hb - 275) / 25) ** 2)))
    dl, dc, dh = (L2 - L1) / sl, (cp2 - cp1) / sc, dH / sh
    return np.sqrt(np.maximum(0, dl ** 2 + dc ** 2 + dh ** 2 + rt * dc * dh))


def extract_colors(rgb, mask, min_share=.08, max_distance=20., bin_size=4):
    """Count ALL selected pixels using a compact RGB histogram, then name bins.

    No random sampling or k-means cap. All candidate names and shares are retained.
    min_share affects only the convenient `color` field, never `color_all`/evidence.
    Scores below describe palette fit, NOT calibrated prediction confidence.
    """
    if not 0 <= min_share <= 1 or not 1 <= bin_size <= 32:
        raise ValueError('Invalid color thresholds')
    rgb, mask = np.asarray(rgb), np.asarray(mask, dtype=bool)
    if rgb.shape != (*mask.shape, 3):
        raise ValueError('RGB and mask dimensions must match')
    pixels = rgb[mask].astype(np.float64)
    empty = {'color': '', 'color_all': '', 'color_main': '', 'color_candidates': [],
             'color_status': 'unknown', 'palette_ambiguous_share': 0., 'unmatched_share': 0.,
             'omitted_share': 0., 'shirt_pixels': int(len(pixels))}
    if not len(pixels):
        return empty
    codes = (pixels // bin_size).astype(np.int32)
    codes = codes[:, 0] * 65536 + codes[:, 1] * 256 + codes[:, 2]
    _, inverse, counts = np.unique(codes, return_inverse=True, return_counts=True)
    means = np.stack([np.bincount(inverse, weights=pixels[:, c]) / counts for c in range(3)], axis=1)
    names = list(PALETTE)
    swatches = srgb_to_lab([c for sw in PALETTE.values() for c in sw])
    starts = np.cumsum([0] + [len(sw) for sw in PALETTE.values()])
    totals, sums, distances = {}, {}, {}
    ambiguous, unmatched = 0, 0
    # Bounded memory even for a large, richly colored garment.
    for offset in range(0, len(means), 1024):
        values = means[offset:offset + 1024]
        n = counts[offset:offset + 1024]
        d = delta_e_2000(srgb_to_lab(values)[:, None, :], swatches[None, :, :])
        by_name = np.stack([d[:, starts[i]:starts[i + 1]].min(axis=1) for i in range(len(names))], axis=1)
        order = np.argsort(by_name, axis=1)[:, :2]
        best = by_name[np.arange(len(n)), order[:, 0]]
        margin = by_name[np.arange(len(n)), order[:, 1]] - best
        ambiguous += int(n[margin < 1.0].sum())
        unmatched += int(n[best > max_distance].sum())
        for j, name in enumerate(names):
            take = (order[:, 0] == j) & (best <= max_distance)
            if not take.any():
                continue
            totals[name] = totals.get(name, 0) + int(n[take].sum())
            sums[name] = sums.get(name, np.zeros(3)) + (values[take] * n[take, None]).sum(axis=0)
            distances[name] = distances.get(name, 0.) + float((best[take] * n[take]).sum())
    candidates = [dict(name=name, share=count / len(pixels), pixels=count,
                       rgb=np.rint(sums[name] / count).astype(int).tolist(),
                       mean_delta_e=distances[name] / count)
                  for name, count in sorted(totals.items(), key=lambda item: (-item[1], item[0]))]
    selected = [c for c in candidates if c['share'] >= min_share]
    empty.update(color='|'.join(c['name'] for c in selected),
                 color_all='|'.join(c['name'] for c in candidates),
                 color_main=selected[0]['name'] if selected else '', color_candidates=candidates,
                 palette_ambiguous_share=ambiguous / len(pixels), unmatched_share=unmatched / len(pixels),
                 omitted_share=sum(c['share'] for c in candidates if c['share'] < min_share),
                 color_status=('unknown' if not selected else 'needs_review' if
                               ambiguous / len(pixels) > .2 or unmatched / len(pixels) > .05 else 'candidate'))
    return empty


