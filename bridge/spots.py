"""Which Pokemon stands at a fight spot: a library of silhouettes learnt from the game itself.

The game draws the same dark silhouette in the pink fog for a given Pokemon, so once a spot has been confirmed as, say, Vespiquen,
its crop is kept and later spots are compared against it. A crop is the "dark and saturated" signal (saturation - brightness) around
the spot, averaged over every frame of the scroll that shows the spot, then z-scored.
"""
import json
import os

import cv2
import numpy as np

SIZE = 150          # crop size in 960-wide frame pixels
CORE = 100          # the part of a library crop that is slid over a new crop


def _signal(img):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
    return cv2.GaussianBlur(hsv[..., 1] - hsv[..., 2], (5, 5), 0)


def crops(kept, mn, centers):
    """centers: {(f, k): (cx, cy)} in the stitched picture's 960-wide coordinates. Returns {(f, k): z-scored SIZE x SIZE crop}."""
    h = SIZE // 2
    sigs = []
    for y, img in kept:
        g = _signal(img)
        med = float(np.median(g[70:515, 130:]))
        g[:, :130] = med; g[515:, :] = med; g[:70, :] = med       # party panel, the bars: no signal
        sigs.append((y, cv2.copyMakeBorder(g, h, h, h, h, cv2.BORDER_CONSTANT, value=med)))
    out = {}
    for key, (cx, cy) in centers.items():
        acc, n = None, 0
        for y, g in sigs:
            rel = cy - (y - mn)
            if rel < 90 or rel > 470 or cx < 150:
                continue
            x0, y0 = int(round(cx)), int(round(rel))      # padded coordinates: the crop starts at (cx - h) + h
            c = g[y0:y0 + SIZE, x0:x0 + SIZE]
            if c.shape != (SIZE, SIZE):
                continue
            c = (c - c.mean()) / (c.std() + 1e-6)
            acc = c if acc is None else acc + c
            n += 1
        if n:
            m = acc / n
            out[key] = ((m - m.mean()) / (m.std() + 1e-6)).astype(np.float32)
    return out


def _to_png(c):
    return np.clip((c + 3) * 42.5, 0, 255).astype(np.uint8)


def _from_png(p):
    return (p.astype(np.float32) / 42.5 - 3)


class Library:
    def __init__(self, folder):
        self.dir = folder
        self.items = {}      # species -> [crop]
        self.meta = {}       # species -> [type labels the spot had when it was named]
        f = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'species_types.json')
        self.types = json.load(open(f)) if os.path.exists(f) else {}
        self.load()

    def load(self):
        self.items = {}
        if not os.path.isdir(self.dir):
            return
        mf = os.path.join(self.dir, 'types.json')
        self.meta = json.load(open(mf)) if os.path.exists(mf) else {}
        for sp in sorted(os.listdir(self.dir)):
            d = os.path.join(self.dir, sp)
            if os.path.isdir(d) and not sp.startswith('_'):
                for f in sorted(os.listdir(d)):
                    if f.endswith('.png'):
                        p = cv2.imread(os.path.join(d, f), cv2.IMREAD_GRAYSCALE)
                        if p is not None and p.shape == (SIZE, SIZE):
                            self.items.setdefault(sp, []).append(_from_png(p))

    def add(self, species, crop, label=None):
        species = ''.join(ch for ch in species.strip() if ch.isalnum() or ch in " -'.").strip()
        if not species:
            return False
        d = os.path.join(self.dir, species)
        os.makedirs(d, exist_ok=True)
        n = len([f for f in os.listdir(d) if f.endswith('.png')]) + 1
        cv2.imwrite(os.path.join(d, '%02d.png' % n), _to_png(crop))
        self.items.setdefault(species, []).append(crop)
        if label:
            labs = self.meta.setdefault(species, [])
            if label.lower() not in labs:
                labs.append(label.lower())
            json.dump(self.meta, open(os.path.join(self.dir, 'types.json'), 'w'))
        return True

    def has_type(self, species, label):
        """Can this species stand at a spot labelled `label`? Known from the type table, else from the labels it was named at; unknown = yes."""
        if not label:
            return True
        t = self.types.get(species.lower())
        if t:
            return label.lower() in t
        m = self.meta.get(species)
        return label.lower() in m if m else True

    def scores(self, crop):
        """[(species, score)] for every species in the library, best first: the best normalised correlation of a library crop's core
        inside the new crop."""
        o = (SIZE - CORE) // 2
        res = []
        for sp, lst in self.items.items():
            best = -1.0
            for t in lst:
                core = t[o:o + CORE, o:o + CORE]
                r = cv2.matchTemplate(crop, np.ascontiguousarray(core), cv2.TM_CCOEFF_NORMED)
                best = max(best, float(r.max()))
            res.append((sp, round(best, 3)))
        return sorted(res, key=lambda x: -x[1])

    def match(self, scores, label=None, top=3):
        """The best few of `scores` that can have the spot's type."""
        return [(sp, s) for sp, s in scores if self.has_type(sp, label)][:top]
