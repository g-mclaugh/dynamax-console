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
# Pokemon the library knew under another name: folders and labels made before a rename (the shipped library, a player's local/, an
# older console's exported zip) are read under the new name. Basculin's red-striped form had no form name until 2026-12-16.
RENAMED = {'Basculin': 'Red-Striped Basculin'}


def canon(name):
    """The library's current name for a species folder or label key (see RENAMED)."""
    return RENAMED.get(name, name)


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


# Where the Pokemon stands, from its type label. A crop is centred on the pink cloud's centroid, which the label and the Pokemon
# itself cut up, so the label lands anywhere from row ~106 to ~130 of a crop. The Pokemon does not move like that: measured on the
# library (2026-12-16), its feet are ~18 px above the label's top and it stands ~15 px right of the label's left edge. Aligned on
# the label, two crops of one Pokemon from different sightings sit within 3 px of each other 3 times in 4 (centroid: under 3 in 5).
# So when both crops show their label, only the area above it is compared and the library picture is only allowed a small shift.
# What is compared is the outline, not the brightness: the x and y gradients of the crop (_edges). A silhouette has a sharp edge
# and a bright inside; the fog around it is soft shading that differs every sighting and, compared as brightness, outweighed a
# small Pokemon (two Eldegoss pictures scored .14 against each other). The gradients' signs keep which side is the bright inside.
# Leave-one-out on the library (tools/bench_silhouettes.py, 300 pictures, 2026-12-16): right first guess 54% (centroid, brightness)
# -> 66% (label, brightness) -> 89% (label, outline); top 3: 74% -> 81% -> 98%. The window must stop short of the label (its own
# outline then swamps the Pokemon's: 80%), and a wider slide was worse every time.
LABEL_TPL = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'label_template.png')   # 22 x 78, label top-left at (8, 6)
_LT = {}
UP, DOWN, LEFT, RIGHT = 80, 10, 30, 60   # the compared area: rows label_top-UP .. label_top-DOWN, cols label_left-LEFT .. +RIGHT
SHIFT_Y, SHIFT_X = 2, 4                 # how far the library picture may slide from where the labels put it
_PAD = 60
# The console's bars are set on the scores (run2.py "sure": >= .78 and .06 ahead; core/logic.js puts a species on the route at
# >= .95). Outline correlations run lower than brightness ones, so they are mapped to CAL_A + CAL_B * r: on the leave-one-out run,
# >= .78 is then right 98% of the time (139 of 142; brightness matching: 73 of 75) and >= .95 33 of 33.
CAL_A, CAL_B = 0.406, 0.68
FALLBACK = 0.17     # no label: the old centroid matching, its .95 (100% right on the same run) brought down to the .78 bar


def label_anchor(crop):
    """(x, y) of the type label's top-left in a crop, or None when no label shows (cut off, under the text box...)."""
    if 'tpl' not in _LT:
        t = cv2.imread(LABEL_TPL, cv2.IMREAD_GRAYSCALE)
        _LT['tpl'] = None if t is None else t.astype(np.float32)
    tpl = _LT['tpl']
    if tpl is None:
        return None
    p = _to_png(crop).astype(np.float32)
    q = cv2.copyMakeBorder(p, 0, 16, 0, 40, cv2.BORDER_CONSTANT, value=float(np.median(p)))   # a label partly off the crop
    r = cv2.matchTemplate(q, tpl, cv2.TM_CCOEFF_NORMED)
    m = np.full_like(r, -1.0)
    m[80:140, 12:100] = r[80:140, 12:100]           # labels sit low in the crop
    def icon(x, y):        # the type icon is black; a false hit on fog has no black in it
        ic = p[y + 8:y + 24, x + 8:x + 28]
        return ic.size and float((ic < 45).mean()) >= 0.10

    for _ in range(12):     # a pale label box scores below a few fog spots (Drakloak 02: .48): those fail the icon test
        _, s, _, (x, y) = cv2.minMaxLoc(m)
        if s < 0.45:
            return None
        if icon(x, y):
            # the "/" after the icon can pass for the box's left edge (~30 px right of it): the leftmost good fit on this row wins
            while True:
                left = m[max(0, y - 3):y + 4, max(0, x - 45):max(0, x - 15)]
                if not left.size:
                    break
                _, s2, _, (x2, y2) = cv2.minMaxLoc(left)
                x2, y2 = x2 + max(0, x - 45), y2 + max(0, y - 3)
                if s2 < max(0.45, s - 0.2) or not icon(x2, y2):
                    break
                x, y = x2, y2
            return x + 8, y + 6
        m[max(0, y - 6):y + 7, max(0, x - 6):x + 7] = -1
    return None


COMBINE_MIN = 3     # clear views a spot needs before their combined picture is trusted


def combine(views, min_n=COMBINE_MIN, anchors=None):
    """One picture of a spot from several clear views of it (scroll and later map frames): each is lined up on its type label, then
    they are averaged, which keeps the outline and evens out the fog that differs every frame. None with fewer than min_n views that
    show their label. On 73 spots of encountered Pokemon (2026-12-16) the right species came first 82% of the time against 71% for the
    scroll picture alone; taking the better score of both per species, 81%, with 42 'sure' calls (3 wrong) against 29 (2 wrong)."""
    an = list(zip(views, anchors)) if anchors is not None else [(c, label_anchor(c)) for c in views]   # anchors: found already
    an = [(c, a) for c, a in an if a is not None]
    if len(an) < min_n:
        return None
    mx = int(np.median([a[0] for _, a in an]))
    my = int(np.median([a[1] for _, a in an]))
    acc = None
    for c, (x, y) in an:
        w = cv2.warpAffine(c, np.float32([[1, 0, mx - x], [0, 1, my - y]]), (SIZE, SIZE), borderMode=cv2.BORDER_REPLICATE)
        acc = w if acc is None else acc + w
    m = acc / len(an)
    return ((m - m.mean()) / (m.std() + 1e-6)).astype(np.float32)


def merge_scores(*lists):
    """[(species, score)] lists of one spot from different pictures of it: each species keeps its best score, best first."""
    best = {}
    for lst in lists:
        for sp, s in lst or []:
            if sp not in best or s > best[sp]:
                best[sp] = s
    return sorted(best.items(), key=lambda x: -x[1])


def _window(crop, anchor, sy=0, sx=0):
    lx, ly = anchor
    g = cv2.copyMakeBorder(crop, _PAD, _PAD, _PAD, _PAD, cv2.BORDER_REPLICATE)
    y0, x0 = ly - UP - sy + _PAD, lx - LEFT - sx + _PAD
    return np.ascontiguousarray(g[y0:y0 + UP - DOWN + 2 * sy, x0:x0 + LEFT + RIGHT + 2 * sx])


def _edges(crop):
    """The crop's outlines: its x and y gradients (2 channels), lightly smoothed first."""
    g = cv2.GaussianBlur(crop, (3, 3), 0)
    return cv2.merge([cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)])


def parts(crop):
    """(crop, the outlines above its label slid SHIFT px each way or None, the same unslid or None): what compare() takes, made
    once a picture."""
    a = label_anchor(crop)
    if a is None:
        return crop, None, None
    e = _edges(crop)
    return crop, _window(e, a, SHIFT_Y, SHIFT_X), _window(e, a)


def compare(spot, lib_pic):
    """How well library picture lib_pic matches spot (both as parts() gives them). Both show their type label: the outlines above
    their labels, slid a few px. Otherwise the library picture's core slid anywhere in the spot's crop, less FALLBACK."""
    crop, win, _ = spot
    t, _, tw = lib_pic
    if win is not None and tw is not None:
        return min(1.0, CAL_A + CAL_B * float(cv2.matchTemplate(win, tw, cv2.TM_CCOEFF_NORMED).max()))
    o = (SIZE - CORE) // 2
    return float(cv2.matchTemplate(crop, np.ascontiguousarray(t[o:o + CORE, o:o + CORE]), cv2.TM_CCOEFF_NORMED).max()) - FALLBACK


# Two forms with one silhouette: Red-Striped and Blue-Striped Basculin have the same body; only the fins differ. The red
# one's side fins stick out nearly flat (spiky), the blue one's sweep up in a V (pointy). Outline matching cannot see that (2 of 6
# right when the forms were compared with each other), but the fins' rise can: rise = how far the fin tips sit above where the fins
# leave the body, per px out. Library, 2026-12-16: red .46/.48/.54, blue .68/.76/.91. Only 6 pictures, so it decides only when the
# reading is clearly on one side (FORM_RED / FORM_BLUE), and only between these two.
FORMS = ('Red-Striped Basculin', 'Blue-Striped Basculin')
FORM_RED, FORM_BLUE = 0.58, 0.64


def fin_rise(crop):
    """The side fins' rise (see FORMS) of the silhouette above the crop's label, or None (no label, no clear shape)."""
    try:
        a = label_anchor(crop)
        if a is None:
            return None
        w = cv2.GaussianBlur(_window(crop, a), (3, 3), 0)
        lo, hi = float(np.median(w)), float(np.percentile(w, 99))
        m = (w > lo + 0.45 * (hi - lo)).astype(np.uint8)
        n, lab, st, cen = cv2.connectedComponentsWithStats(m)
        if n < 2:
            return None
        mid = LEFT + 15                     # where a Pokemon stands: ~15 px right of the label's left edge
        i = max(range(1, n), key=lambda i: st[i, 4] - 3 * abs(cen[i][0] - mid))
        mk = lab == i
        ys, xs = np.nonzero(mk)
        if len(ys) < 60:
            return None
        width = mk.sum(1)
        h = ys.max() - ys.min() + 1
        tips_y = (ys[xs.argmin()] + ys[xs.argmax()]) / 2.0
        span = xs.max() - xs.min()
        body_w = float(np.median(width[width > 0][-max(3, h // 3):]))     # the body: the lower third
        fins = np.nonzero(width > body_w * 1.6)[0]
        if not len(fins):
            return None
        return float((fins.max() - tips_y) / max(1.0, span / 2.0 - body_w / 2.0))
    except Exception:
        return None


def _forms_by_fins(crop, res):
    """res ([(species, score)], best first) with the two Basculin forms put in the order their fins say, when both are near the top
    and the fins are clear: the fins' form takes the higher of the two scores, the other drops 0.1 below it."""
    d = dict(res)
    if not all(f in d for f in FORMS) or {f for f, _ in res[:3]}.isdisjoint(FORMS) or abs(d[FORMS[0]] - d[FORMS[1]]) > 0.15:
        return res
    r = fin_rise(crop)
    if r is None or FORM_RED < r < FORM_BLUE:
        return res
    win, lose = FORMS if r <= FORM_RED else FORMS[::-1]
    hi = max(d[win], d[lose])
    d[win], d[lose] = hi, round(min(d[lose], d[win], hi - 0.1), 3)
    return sorted(d.items(), key=lambda x: -x[1])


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
        self.anchored = True # compare by the type label when both crops show it (False: the centroid-only matching, for comparisons)
        self._anch = {}      # id(library picture) -> its parts()
        self.load()

    def load(self):
        self.items = {}
        self._anch = {}
        self.meta = {}
        have = set(_load_json(os.path.join(self.dir, 'manifest.json'), {}).get('sha1', [])) if self.local else set()
        bad = rejected(self.dir)
        for root, skip in ((self.dir, False), (self.local, True)):
            if not root or not os.path.isdir(root):
                continue
            _merge_meta(self.meta, {canon(k): v for k, v in _load_json(os.path.join(root, 'types.json'), {}).items()})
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
                                self.items.setdefault(canon(sp), []).append(_from_png(p))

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
        species = canon(species)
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
        """[(species, score)] for every species in the library, best first: the best compare() of its pictures with the new crop
        (self.anchored False: the centroid-only matching from before, for comparisons)."""
        o = (SIZE - CORE) // 2
        q = parts(crop) if self.anchored else None
        res = []
        for sp, lst in self.items.items():
            best = -1.0
            for t in lst:
                if q is not None:
                    v = compare(q, self._parts(t))
                else:
                    v = float(cv2.matchTemplate(crop, np.ascontiguousarray(t[o:o + CORE, o:o + CORE]), cv2.TM_CCOEFF_NORMED).max())
                best = max(best, v)
            res.append((sp, round(best, 3)))
        res = sorted(res, key=lambda x: -x[1])
        return _forms_by_fins(crop, res) if self.anchored else res

    def _parts(self, t):
        """parts() of library picture t, cached by object (so tools that swap lists in self.items still work)."""
        hit = self._anch.get(id(t))
        if hit is None or hit[0] is not t:
            hit = parts(t)
            self._anch[id(t)] = hit
        return hit

    def match(self, scores, label=None, top=3):
        """The best few of `scores` that can have the spot's type."""
        return [(sp, s) for sp, s in scores if self.has_type(sp, label)][:top]
