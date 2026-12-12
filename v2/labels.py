"""The type labels on the stitched lair map: every label in the picture is read, then each fight takes the nearest one below it.

A spot's cloud centre can sit well above its label (a friend's map, Dec 12: 3B's cloud read 137 px above its "DARK" label, outside
the old per-spot window), so labels are not searched in a small box per spot any more but matched to spots once all are read."""
import difflib
import re

import cv2
import numpy as np

TYPES18 = ['NORMAL', 'FIRE', 'WATER', 'GRASS', 'ELECTRIC', 'ICE', 'FIGHTING', 'POISON', 'GROUND', 'FLYING', 'PSYCHIC', 'BUG', 'ROCK',
           'GHOST', 'DRAGON', 'DARK', 'STEEL', 'FAIRY']


def candidates(pic):
    """Boxes (x0, y0, x1, y1) of white one-line words the size of a type label."""
    hsv = cv2.cvtColor(pic, cv2.COLOR_BGR2HSV)
    white = ((hsv[..., 2] >= 185) & (hsv[..., 1] < 70)).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(white, np.ones((3, 11), np.uint8)))
    out = []
    for i in range(1, n):
        x, y, w, h, area = st[i]
        if 10 <= h <= 26 and 30 <= w <= 150 and area >= 0.25 * w * h:
            out.append((max(0, x - 5), max(0, y - 5), min(pic.shape[1], x + w + 5), min(pic.shape[0], y + h + 5)))
    return out


def read_labels(pic, rec):
    """[(type, x, y)] for every type label in the picture; rec(img, boxes) -> texts (recognition only)."""
    boxes = candidates(pic)
    out = []
    for b, txt in zip(boxes, rec(pic, boxes) if boxes else []):
        m = difflib.get_close_matches(re.sub(r'[^A-Z]', '', str(txt).upper()), TYPES18, 1, 0.75)
        if m:
            out.append((m[0], (b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
    return out


def assign(spots, labels):
    """{(f, k): type}: each spot gets the nearest label that sits below it (normally ~45 px right, ~50 px down), each label once."""
    pairs = []
    for f, k, cx, cy in spots:
        for i, (t, lx, ly) in enumerate(labels):
            if not (cy - 30 <= ly <= cy + 220 and abs(lx - (cx + 45)) <= 230):
                continue
            pairs.append((abs(lx - (cx + 45)) + 1.5 * abs(ly - (cy + 50)), (f, k), i))
    got, used = {}, set()
    for d, key, i in sorted(pairs):
        if key in got or i in used:
            continue
        got[key] = labels[i][0]
        used.add(i)
    return got
