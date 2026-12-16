"""Which Pokemon stands at a fight spot: a library of silhouettes learnt from the game itself.

The game draws the same dark silhouette in the pink fog for a given Pokemon, so once a spot has been confirmed as, say, Vespiquen,
its crop is kept and later spots are compared against it. A crop is the "dark and saturated" signal (saturation - brightness) around
the spot, averaged over every frame of the scroll that shows the spot, then z-scored.
"""
import hashlib
import json
import os
import shutil

import cv2
import numpy as np

SIZE = 150          # crop size in 960-wide frame pixels
CORE = 100          # the part of a library crop that is slid over a new crop


def _signal(img):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
    return cv2.GaussianBlur(hsv[..., 1] - hsv[..., 2], (5, 5), 0)


# What the console learns while you play goes to local/silhouettes (never committed: .gitignore), NOT into bridge/silhouettes, which
# is the library the repo ships. Keeping them apart means an update (git pull or a new ZIP) can never clash with your own files.
LOCAL_SIL = os.path.abspath(os.environ.get('DYNAMAX_LOCAL') or os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'local', 'silhouettes'))
_DEFAULT = object()


def _sha1(path):
    with open(path, 'rb') as fh:
        return hashlib.sha1(fh.read()).hexdigest()


def _merge_meta(a, b):
    for sp, labs in (b or {}).items():
        cur = a.setdefault(sp, [])
        cur.extend(l for l in labs if l not in cur)
    return a


def _load_json(path, default):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:
        return default


REJECTED = 'rejected.json'


def rejected(shipped=None):
    """sha1 of the silhouettes the maintainer took out of the library as wrong (tools/audit_silhouettes.py, bridge/silhouettes/
    rejected.json). A copy a player learnt keeps that sha1, so it is never matched with, kept in local/ or uploaded again."""
    shipped = shipped or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'silhouettes')
    return set(_load_json(os.path.join(shipped, REJECTED), {}).get('sha1', []))


def _next_free(d, ext='.png'):
    k = len([f for f in os.listdir(d) if f.endswith(ext)]) + 1 if os.path.isdir(d) else 1
    while os.path.exists(os.path.join(d, '%02d%s' % (k, ext))):
        k += 1
    return k


def migrate(shipped=None, local=None):
    """Older versions saved what you learnt inside bridge/silhouettes (tracked by git), which made updates fail with "would be
    overwritten". Move anything there that the repo did not ship (not in manifest.json) to local/silhouettes. Safe to run every
    start. Returns the number of files moved."""
    shipped = shipped or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'silhouettes')
    local = local or LOCAL_SIL
    if not os.path.isdir(shipped):
        return 0
    man = _load_json(os.path.join(shipped, 'manifest.json'), None)
    if man is None:
        return 0                      # no manifest: cannot tell shipped from learnt, touch nothing
    have = set(man.get('sha1', []))
    moved = 0
    for sp in sorted(os.listdir(shipped)):
        d = os.path.join(shipped, sp)
        if not os.path.isdir(d):
            continue
        if sp.startswith('_'):                          # _pending, _skipped, _views: only ever player data
            dst = os.path.join(local, sp)
            for root, _, files in os.walk(d):
                for f in files:
                    out = os.path.join(dst, os.path.relpath(root, d))
                    os.makedirs(out, exist_ok=True)
                    t = os.path.join(out, f)
                    if os.path.exists(t):
                        continue
                    shutil.move(os.path.join(root, f), t)
                    moved += 1
            shutil.rmtree(d, ignore_errors=True)
            continue
        for sub_dir, views in ((d, False), (os.path.join(d, '_views'), True)):
            if not os.path.isdir(sub_dir):
                continue
            for f in sorted(os.listdir(sub_dir)):
                p = os.path.join(sub_dir, f)
                if not f.endswith('.png') or not os.path.isfile(p) or _sha1(p) in have:
                    continue
                dd = os.path.join(local, sp, '_views') if views else os.path.join(local, sp)
                os.makedirs(dd, exist_ok=True)
                t = os.path.join(dd, f) if views else os.path.join(dd, '%02d.png' % _next_free(dd))
                if views and os.path.exists(t):
                    continue
                shutil.move(p, t)
                moved += 1
        for x in (os.path.join(d, '_views'), d):
            try:
                os.rmdir(x)                              # only if now empty
            except OSError:
                pass
    # type labels you added: keep them in local; the shipped file goes back to what the repo has (git checkout in update.bat)
    sm = _load_json(os.path.join(shipped, 'types.json'), {})
    if sm:
        lm = _merge_meta(_load_json(os.path.join(local, 'types.json'), {}), sm)
        os.makedirs(local, exist_ok=True)
        with open(os.path.join(local, 'types.json'), 'w', encoding='utf-8') as fh:
            json.dump(lm, fh)
    return moved


def prune_local(shipped=None, local=None):
    """Delete a learnt silhouette (local/silhouettes/<Species>/NN.png) whose bytes are identical to a shipped one: after you
    share and the maintainer imports, the next update ships the same picture, and the local copy is only a duplicate. Also one the
    maintainer rejected as wrong (rejected.json). Views are never touched (they are not shipped). Safe to run every start. Returns
    the number of files deleted."""
    shipped = shipped or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'silhouettes')
    local = local or LOCAL_SIL
    if not os.path.isdir(shipped) or not os.path.isdir(local):
        return 0
    have = rejected(shipped)
    for sp in os.listdir(shipped):
        d = os.path.join(shipped, sp)
        if os.path.isdir(d) and not sp.startswith('_'):
            have.update(_sha1(os.path.join(d, f)) for f in os.listdir(d) if f.endswith('.png'))
    gone = 0
    for sp in os.listdir(local):
        d = os.path.join(local, sp)
        if sp.startswith('_') or not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            p = os.path.join(d, f)
            if f.endswith('.png') and os.path.isfile(p) and _sha1(p) in have:
                try:
                    os.remove(p)
                    gone += 1
                except OSError:
                    pass
        try:
            os.rmdir(d)                      # only if nothing else is in it (no _views)
        except OSError:
            pass
    return gone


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


def load_types():
    """species (lower case) -> its types, the table Library.has_type uses: bridge/species_types.json, filled in with every rental
    from core/data.json (the table alone lacked 85 of the library's species, Barbaracle and Slowking among them, so they were
    never ruled out at a spot of another type)."""
    here = os.path.dirname(os.path.abspath(__file__))
    f = os.path.join(here, 'species_types.json')
    out = json.load(open(f)) if os.path.exists(f) else {}
    d = _load_json(os.path.join(here, '..', 'core', 'data.json'), {})
    for m in d.get('rentals', []):
        name = ((m.get('form') or '') + ' ' + m['name']).strip().lower()
        if m.get('types'):
            out.setdefault(name, [t.lower() for t in m['types']])
    return out


def can_have_type(types, species, label):
    """Can this species stand at a spot labelled `label` (types: load_types())? No label or a species the table lacks = yes."""
    if not label:
        return True
    t = types.get(species.lower()) or types.get(species.lower().replace('.', '').replace(' ', '-'))
    if t:
        return label.lower() in t
    # a form the table does not list (Alolan Raichu, Galarian Mr. Mime): the labels it was named at would hide it at its
    # other type (named once at an Electric spot, it would vanish from Psychic ones), so do not filter it
    return True


class Library:
    def __init__(self, folder, local=_DEFAULT):
        self.dir = folder                                # shipped with the repo: read only
        self.local = LOCAL_SIL if local is _DEFAULT else local     # what this PC learnt (None: shipped only, for maintainer tools)
        self.items = {}      # species -> [crop]
        self.refused = ''    # why the last add() kept nothing (for the log)
        self.meta = {}       # species -> [type labels the spot had when it was named]
        self.types = load_types()
        self.load()

    def load(self):
        self.items = {}
        self.meta = {}
        have = set(_load_json(os.path.join(self.dir, 'manifest.json'), {}).get('sha1', [])) if self.local else set()
        bad = rejected(self.dir)
        for root, skip in ((self.dir, False), (self.local, True)):
            if not root or not os.path.isdir(root):
                continue
            _merge_meta(self.meta, _load_json(os.path.join(root, 'types.json'), {}))
            for sp in sorted(os.listdir(root)):
                d = os.path.join(root, sp)
                if os.path.isdir(d) and not sp.startswith('_'):
                    for f in sorted(os.listdir(d)):
                        if f.endswith('.png'):
                            h = _sha1(os.path.join(d, f)) if skip or bad else None
                            if h in bad:
                                continue                  # taken out of the library as wrong
                            if skip and h in have:
                                continue                  # the repo ships this one by now
                            p = cv2.imread(os.path.join(d, f), cv2.IMREAD_GRAYSCALE)
                            if p is not None and p.shape == (SIZE, SIZE):
                                self.items.setdefault(sp, []).append(_from_png(p))

    def _near_duplicate(self, species, crop, cut=0.97):
        """The same spot seen again looks (nearly) the same: a picture this species already has adds nothing but matching time."""
        a = (crop - crop.mean()) / (crop.std() + 1e-6)
        for t in self.items.get(species, []):
            b = (t - t.mean()) / (t.std() + 1e-6)
            if float((a * b).mean()) >= cut:
                return True
        return False

    def saved_as(self, crop, other_than=None):
        """The species that already has this very picture (as saved: same 8-bit pixels, give or take rounding), or None."""
        p = _to_png(crop).astype(np.int16)
        for sp, lst in self.items.items():
            if sp == other_than:
                continue
            for t in lst:
                q = _to_png(t)
                if q.shape == p.shape and int(np.abs(q.astype(np.int16) - p).max()) <= 1:
                    return sp
        return None

    def add(self, species, crop, label=None):
        self.refused = ''
        species = ''.join(ch for ch in species.strip() if ch.isalnum() or ch in " -'.").strip()
        if not species or not self.local:
            return False
        other = self.saved_as(crop, other_than=species)
        if other:      # one picture is one Pokemon: under a second name it is a stale or wrong spot, never a new silhouette
            self.refused = 'the same picture is already saved as %s' % other
            return False
        d = os.path.join(self.local, species)
        os.makedirs(d, exist_ok=True)
        if not self._near_duplicate(species, crop):
            cv2.imwrite(os.path.join(d, '%02d.png' % _next_free(d)), _to_png(crop))
            self.items.setdefault(species, []).append(crop)
        if label:
            labs = self.meta.setdefault(species, [])
            if label.lower() not in labs:
                labs.append(label.lower())
            mf = os.path.join(self.local, 'types.json')
            mine = _merge_meta(_load_json(mf, {}), {species: [label.lower()]})
            with open(mf, 'w', encoding='utf-8') as fh:
                json.dump(mine, fh)
        return True

    def has_type(self, species, label):
        """Can this species stand at a spot labelled `label`? Known from the type table, else from the labels it was named at; unknown = yes."""
        return can_have_type(self.types, species, label)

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
