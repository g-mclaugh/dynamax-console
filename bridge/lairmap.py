"""Read the lair map (which path leads to which, crossroads, encounters on the lines) from the opening scroll.

The game scrolls the map from the start up to the boss and back. Frames only ever move vertically, so each is registered
to the previous one with ORB matches and pasted into one tall picture. In that picture the corridors are the light floor
between the dark rocks: a thinned copy of the floor is walked upwards from every fight (stopping at the next fight) to see which
fights it reaches. Encounters are the NPC / berry sprites standing on the floor; each is given to the line it stands on.
"""
import os
from collections import deque

import cv2
import numpy as np
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SC = 0.5            # frames are kept at half the 1920 capture
EVENTS = ('berries', 'scientist', 'backpacker')


def _prep(img):
    return cv2.resize(img, (960, 540), interpolation=cv2.INTER_AREA)


class Odometer:
    """Follows the opening scroll frame by frame, cheaply (a phase correlation of a 480x270 grey copy, ~5-10 ms, any capture speed).

    The scroll is a pure vertical move. The expensive part of reading the map (ORB matching + pasting) is only needed once per ~100 px of
    scroll: the odometer says when, and gives the position, so a slow PC that sees only a few frames a second still places every
    keyframe (a friend's map, Dec 15: the live stitch skipped frames and left holes). y follows Stitcher's convention (up = smaller)."""
    W, H = 480, 270

    def __init__(self):
        self.win = cv2.createHanningWindow((self.W, self.H), cv2.CV_32F)
        self.reset()

    def reset(self):
        self.prev = None
        self.y = 0.0
        self.top = 0.0
        self.epoch = 0           # +1 whenever a frame could not be followed: positions across it are not comparable
        self.dy = 0.0
        self.move_t = None       # last time the picture moved
        self.still_t = None      # since when it stands still

    def _small(self, img):
        g = cv2.cvtColor(cv2.resize(img, (self.W, self.H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
        m = float(g.mean())
        g[:, :65] = m; g[:30] = m; g[215:] = m          # party panel, hearts, the message box stay put on screen
        return g

    def update(self, img, now=None):
        """Feeds one frame; returns True while the scroll is followed (False: this frame could not be matched to the last one)."""
        now = time.time() if now is None else now
        g = self._small(img)
        ok = True
        if self.prev is not None:
            (dx, dy), r = cv2.phaseCorrelate(self.prev, g, self.win)
            if r >= 0.15 and abs(dx) <= 2.5:
                self.dy = dy * 2.0
                self.y -= self.dy
            else:
                self.epoch += 1; self.dy = 0.0; ok = False
            if ok and abs(self.dy) >= 1.5:
                self.move_t, self.still_t = now, None
            elif ok and self.still_t is None:
                self.still_t = now
        self.prev = g
        self.top = min(self.top, self.y)
        return ok

    def moving(self, now=None):
        now = time.time() if now is None else now
        return self.move_t is not None and now - self.move_t < 0.5

    def finished(self, now=None):
        """The camera has climbed to the boss and rests there, or has turned round: nothing more to learn from the scroll."""
        now = time.time() if now is None else now
        if self.top > -600:
            return False            # still climbing (or only a glitch): the boss is far away
        return self.y > self.top + 120 or (self.still_t is not None and now - self.still_t > 0.6)


class Stitcher:
    """Pastes the frames of the opening scroll (start -> boss) into one tall picture."""

    def __init__(self):
        self.orb = cv2.ORB_create(2500)
        self.bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        self.mask = np.full((540, 960), 255, np.uint8)
        self.mask[:, :130] = 0; self.mask[:70] = 0; self.mask[515:] = 0   # party panel, hearts, the black bar below
        self.reset()

    def reset(self):
        self.prev = None       # (keypoints, descriptors) of the last frame
        self.y = 0.0           # world y of the last frame's top (up = smaller)
        self.top = 0.0         # smallest y seen
        self.kept = []         # (world y, frame)
        self.last_kept = None
        self.maxup = 0.0
        self.done = False
        self.breaks = 0
        self.seen = []         # (kind, x, world y, score)
        self.still_t, self.still_y = None, 0.0
        self.last_spr = None   # world y of the last sprite search (it costs ~0.08 s: every 80 px of scroll is enough)
        self.fed, self.t_first, self.t_last = 0, None, None   # frames fed and when (to log how fast the scroll was seen)
        self.spot_crops = {}   # (row, path) -> silhouette, set by a successful read; never the last run's (they were saved under
                               # this run's foes when this run's map was not read: Togedemaru's picture as Basculin, Dec 15)
        self.view_crops = {}   # (row, path) -> the spot's clear views combined (spots.combine), set by the console as views come in
        self._placed = False
        self.key_odo, self.key_epoch = None, None     # odometer position / epoch of the last keyframe (add_key)
        self.odo_only, self.t_done = 0, None
        self.vel, self.t = None, None   # scroll speed (px/s) and time of the last placed frame, to bridge a frame that cannot be matched

    def _feat(self, img):
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        return self.orb.detectAndCompute(g, self.mask)

    def _shift(self, a, b):
        ka, da = a; kb, db = b
        if da is None or db is None or len(ka) < 30 or len(kb) < 30:
            return None
        ms = self.bf.match(da, db)
        if len(ms) < 25:
            return None
        d = np.array([(kb[m.trainIdx].pt[1] - ka[m.queryIdx].pt[1], kb[m.trainIdx].pt[0] - ka[m.queryIdx].pt[0]) for m in ms])
        med = np.median(d[:, 0]); ok = np.abs(d[:, 0] - med) < 3
        if ok.sum() < 25 or abs(np.median(d[ok, 1])) > 3:
            return None
        return float(med)

    def add(self, frame):
        """Returns True while frames are still being collected."""
        if self.done:
            return False
        self._placed = False
        img = _prep(frame)
        f = self._feat(img)
        now = time.time()
        self.fed += 1
        self.t_first = self.t_first or now
        self.t_last = now
        if self.prev is None:
            self.y = 0.0
        else:
            dy = self._shift(self.prev, f)
            if dy is None:
                self.breaks += 1
                # too far from the last frame to match (the reader was busy): place it by the scroll speed so far, but keep it out of
                # the picture; the next frames match against it
                if self.vel is not None and self.t is not None and now - self.t < 1.0:
                    self.y -= self.vel * (now - self.t); self.t = now
                self.prev = f
                return True
            if self.t is not None and now > self.t:
                v = dy / (now - self.t)
                self.vel = v if self.vel is None else 0.5 * self.vel + 0.5 * v
            self.y -= dy              # picture moves down by dy when the camera goes up
        self._commit(img, f, now)
        return not self.done

    def _commit(self, img, f, now):
        """The frame has its place (self.y): remember it, look for sprites, keep it for the picture, see whether the scroll is over."""
        self._placed = True
        self.t = now
        self.prev = f
        if not self.done and self.y <= self.top + 1 + 40 and (self.last_spr is None or abs(self.y - self.last_spr) >= 80):
            self.last_spr = self.y
            for k, x, yy, sc in sprites(img):
                self.seen.append((k, x, yy + self.y, sc))
        if self.last_kept is None or abs(self.y - self.last_kept) >= 20:
            self.kept.append((self.y, img)); self.last_kept = self.y
        self.top = min(self.top, self.y)
        # the scroll turns round at the boss: from then on nothing new is learnt
        if self.y < self.top + 1:
            self.maxup = self.y
        if self.y > self.top + 120 and len(self.kept) > 8:
            self.done = True
        # the camera rests on the boss for a few seconds before it turns round: once it has climbed far and stood still for 0.8 s, it is done
        now = time.time()
        if self.top < -600 and self.still_t is not None and abs(self.y - self.still_y) < 3:
            if now - self.still_t > 0.8 and len(self.kept) > 8:
                self.done = True
        else:
            self.still_t, self.still_y = now, self.y


    def add_key(self, frame, y_est, epoch):
        """A keyframe from the odometer (y_est = its position, epoch = its run of followed frames). The odometer's position makes the match
        a check, not a search: ORB refines it when both agree, otherwise the odometer's position stands. y_est None: no odometer, as add()."""
        if self.done:
            return False
        if self.prev is None or y_est is None or self.key_odo is None or epoch != self.key_epoch:
            r = self.add(frame)
            self.key_odo, self.key_epoch = (y_est, epoch) if y_est is not None and self._placed else (None, None)
            return r
        img = _prep(frame)
        f = self._feat(img)
        now = time.time()
        self.fed += 1
        self.t_first = self.t_first or now
        self.t_last = now
        dy_est = self.key_odo - y_est             # how far the picture moved down since the last keyframe
        dy = self._shift(self.prev, f)
        if dy is None:
            dy = dy_est; self.odo_only += 1
        elif abs(dy - dy_est) > 15:
            dy = dy_est; self.breaks += 1            # the two disagree: the odometer is the steadier one, but a reread should check
        if self.t is not None and now > self.t:
            v = dy / (now - self.t)
            self.vel = v if self.vel is None else 0.5 * self.vel + 0.5 * v
        self.y -= dy
        self.key_odo = y_est
        self._commit(img, f, now)
        return not self.done

    def leave(self):
        """The map went off screen: the opening scroll is over (or it never was one)."""
        if not self.done:
            if len(self.kept) >= 8:
                self.done = True
            else:
                self.reset()

    def picture(self):
        """The stitched map (960 wide, BGR) or None."""
        if len(self.kept) < 6:
            return None
        ys = [y for y, _ in self.kept]
        mn = min(ys); self.mn = mn; H = int(round(max(ys) - mn)) + 541
        M = np.zeros((H, 960, 3), np.uint8)
        # every row of the picture from the frame that had it nearest its middle: frame edges (the hearts bar on top, the dimmed rows
        # above the black bar below) never land in the picture, so no seams cut the corridors (run_105128 lost a path to one)
        fr = sorted(((int(round(y - mn)), im) for y, im in self.kept), key=lambda t: t[0])
        lo_r, hi_r = 75, 505                        # usable rows of a frame (below the hearts, above the bar)
        mid = (lo_r + hi_r) // 2
        for i, (y0, im) in enumerate(fr):
            a = y0 + lo_r if i == 0 else (fr[i - 1][0] + y0) // 2 + mid
            b = y0 + hi_r if i == len(fr) - 1 else (y0 + fr[i + 1][0]) // 2 + mid
            a, b = max(a, y0 + lo_r, 0), min(b, y0 + hi_r, H)
            if b > a:
                M[a:b, 130:] = im[a - y0:b - y0, 130:]
        if fr:   # the very top of the scroll (the boss's cloud): the top frame's own top rows
            y0, im = fr[0]
            M[y0:y0 + lo_r, 130:] = im[:lo_r, 130:]
        return M


def stitch_frames(frames):
    """A finished Stitcher from saved frames (full-size BGR images in scroll order), by the same odometer + keyframes as the live read:
    the saved frames of a slow PC are far apart, which the odometer follows. Time is the frame number here, not the clock."""
    st, od, key = Stitcher(), Odometer(), None
    for i, im in enumerate(frames):
        if im is None:
            continue
        now = i * 0.07
        ok = od.update(im, now)
        fin = od.finished(now)
        if key is None or abs(od.y - key) >= 100 or not ok or (fin and abs(od.y - key) >= 20):
            st.add_key(cv2.resize(im, (960, 540), interpolation=cv2.INTER_AREA), od.y if ok else None, od.epoch); key = od.y
        if fin or st.done:
            break
    st.leave()
    return st


def floor_masks(m):
    hsv = cv2.cvtColor(m, cv2.COLOR_BGR2HSV)
    S = hsv[..., 1].astype(int); V = hsv[..., 2].astype(int)
    floor = ((V >= 115) & (S < 165)).astype(np.uint8) * 255
    blob = ((S > 185) & (V > 140)).astype(np.uint8) * 255
    floor = cv2.morphologyEx(floor, cv2.MORPH_OPEN, np.ones((4, 4), np.uint8))
    return floor, blob


def _thin_luts():
    """Zhang-Suen deletion tables for both sub-steps, indexed by the 8 neighbours as bits (P2=1, P3=2, ... P9=128)."""
    luts = []
    for step in (0, 1):
        lut = np.zeros(256, np.uint8)
        for v in range(256):
            P = [(v >> i) & 1 for i in range(8)]
            B = sum(P); A = sum(1 for i in range(8) if P[i] == 0 and P[(i + 1) % 8] == 1)
            P2, P4, P6, P8 = P[0], P[2], P[4], P[6]
            c = (P2 * P4 * P6 == 0 and P4 * P6 * P8 == 0) if step == 0 else (P2 * P4 * P8 == 0 and P2 * P6 * P8 == 0)
            lut[v] = 1 if (2 <= B <= 6 and A == 1 and c) else 0
        luts.append(lut)
    return luts


_LUTS = _thin_luts()
_NB = np.array([[128, 1, 2], [64, 0, 4], [32, 16, 8]], np.float32)


def thin(img):
    """Zhang-Suen thinning of a 0/1 image (table lookup: same result as the plain version, ~7x faster)."""
    im = img.astype(np.uint8).copy()
    while True:
        ch = False
        for step in (0, 1):
            code = cv2.filter2D(im, cv2.CV_32F, _NB, borderType=cv2.BORDER_CONSTANT).astype(np.uint8)
            d = (im == 1) & (_LUTS[step][code] == 1)
            if d.any():
                im[d] = 0; ch = True
        if not ch:
            return im


def _nodes(blob, scale_min=2000):
    """Fight spots = the big pink blobs; pieces of one blob (a label or a Pokemon cuts it up) are merged."""
    dil = cv2.dilate(blob, np.ones((15, 15), np.uint8))
    n, lab, st, cen = cv2.connectedComponentsWithStats((dil > 0).astype(np.uint8))
    comps = [dict(lab=i, cx=float(cen[i][0]), cy=float(cen[i][1]), area=int(st[i, 4]), labs=[i]) for i in range(1, n) if st[i, 4] > 150]
    merged = []
    for c in sorted(comps, key=lambda c: -c['area']):
        for m in merged:
            if abs(m['cx'] - c['cx']) < 70 and abs(m['cy'] - c['cy']) < 60:
                m['labs'].append(c['lab']); m['area'] += c['area']; break
        else:
            merged.append(c)
    return lab, [m for m in merged if m['area'] >= scale_min]


_LABEL_CACHE = {}


def _label_boxes(pic):
    """Centres (x, y) in picture pixels of the white one-line words the size of a type label (no OCR: the badge text only)."""
    hsv = cv2.cvtColor(pic, cv2.COLOR_BGR2HSV)
    white = ((hsv[..., 2] >= 185) & (hsv[..., 1] < 70)).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(white, np.ones((3, 11), np.uint8)))
    out = []
    for i in range(1, n):
        x, y, w, h, area = st[i]
        if 10 <= h <= 26 and 30 <= w <= 150 and area >= 0.25 * w * h:
            out.append((x + w / 2.0, y + h / 2.0))
    return out


def _has_label(nd, boxes):
    """A fight cloud has its type label below it (normally ~45 px right, ~50 px down; picture pixels = 1.5 x the 640 scale)."""
    cx, cy = nd['cx'] * 1.5, nd['cy'] * 1.5
    return any(cy - 30 <= ly <= cy + 220 and abs(lx - (cx + 45)) <= 230 for lx, ly in boxes)


def _build_rows(nodes, lab, sizes, split=True):
    """Fight spots grouped into rows (bottom row first, the boss last) or (None, why). With split=False a row that is short of a spot
    fails instead of cutting one of its clouds in two."""
    nodes.sort(key=lambda c: c['cy'])
    # rows by y gap, top row (boss) first
    rows, cur = [], []
    for nd in nodes:
        if cur and nd['cy'] - cur[-1]['cy'] > 80:
            rows.append(cur); cur = []
        cur.append(nd)
    if cur:
        rows.append(cur)
    # two neighbouring fight spots can be one pink cloud (run_172527: the two Water spots): split such a blob along x into as many as the row lacks
    want = [1] + list(sizes[::-1])
    if len(rows) == len(want):
        for ri, r in enumerate(rows):
            # a row with one blob too many: a berries sprite (pink/red) near a row of clouds (run_220336: 3500 px vs ~9000), drop the small one
            while len(r) > want[ri]:
                small = min(r, key=lambda c: c['area'])
                if small['area'] >= 0.6 * float(np.median([c['area'] for c in r if c is not small])):
                    break
                r.remove(small)
            if len(r) < want[ri] and not split:
                return None, 'short'
            if len(r) < want[ri]:
                # share the row's spots out by area: run_121837 had 3A+3B as one blob and 3C+3D as another (splitting only the
                # biggest into three put a made-up spot in the haze and read 3B's type as Poison)
                tot = float(sum(c['area'] for c in r))
                raw = [want[ri] * c['area'] / tot for c in r]
                cnt = [max(1, int(x)) for x in raw]
                while sum(cnt) < want[ri]:
                    i = max(range(len(r)), key=lambda i: raw[i] - cnt[i])
                    cnt[i] += 1
                while sum(cnt) > want[ri]:
                    i = max((i for i in range(len(r)) if cnt[i] > 1), key=lambda i: cnt[i] - raw[i])
                    cnt[i] -= 1
                for big, k in [(c, n) for c, n in zip(list(r), cnt) if n > 1]:
                    m = np.isin(lab, big['labs'])
                    yy, xx = np.nonzero(m)
                    if len(xx) < 400:
                        continue
                    k = min(k, 4)
                    crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5)
                    _, lbl, cen = cv2.kmeans(xx.astype(np.float32).reshape(-1, 1), k, None, crit, 5, cv2.KMEANS_PP_CENTERS)
                    nxt = int(lab.max()) + 1
                    r.remove(big)
                    for q in range(k):
                        sel = lbl.ravel() == q
                        lab[yy[sel], xx[sel]] = nxt + q
                        r.append(dict(lab=nxt + q, cx=float(xx[sel].mean()), cy=float(yy[sel].mean()), area=int(sel.sum()), labs=[nxt + q]))
    rows = [sorted(r, key=lambda c: c['cx']) for r in rows]
    rows = rows[::-1]                           # bottom row first, the boss last
    if rows and len(rows[-1]) == 1 and len(rows) == len(sizes) + 1:
        pass
    if [len(r) for r in rows[:len(sizes)]] != list(sizes) or len(rows) != len(sizes) + 1:
        return None, 'rows %s' % [len(r) for r in rows]
    return rows, ''


def analyse(pic, sizes=(2, 4, 4), tol=12, zone=22, fill=()):
    """links[f][k] = sorted next-row indexes reachable from fight k of row f; cross = junction (x, y) where two fights' lines meet;
    events = sprites on the lines. Returns None when the picture does not show a lair of the expected shape."""
    s = 2 / 3                                  # 960-wide picture -> 640 wide
    ms = cv2.resize(pic, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    floor, blob = floor_masks(ms)
    F = cv2.morphologyEx(cv2.bitwise_or(floor, blob), cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    F[:, :90] = 0
    # a sprite stands ON a line, but its colours are no floor: the line broke at run_121837's berries (1A->2A lost). Floor under each.
    for e in fill:
        cv2.circle(F, (int(e[1]), int(e[2])), 18, 255, -1)
    sk = thin(F > 0)
    lab, nodes = _nodes(blob)
    # berries are pink too: a blob far smaller than the fight clouds is no fight (run_224912: 2000 px vs ~8000)
    if len(nodes) > 4:
        med = float(np.median([c['area'] for c in nodes]))
        nodes = [c for c in nodes if c['area'] >= 0.35 * med]
    # a pink-purple boss area (Fairy, Psychic) gives floor patches that look like small fight clouds: a row too many (friend's map,
    # Dec 15: rows [2, 4, 3, 2, 1]). Retry without the nodes that have no type label below them, then without the smallest nodes.
    boxes = _label_boxes(pic)
    sup = [c for c in nodes if _has_label(c, boxes)]
    # a dim cloud (a Dragon or Fairy spot in the haze, run_154723: its pink broke into 3 pieces of ~1900 px together) falls under the
    # size cut and the row is one spot short; cutting another cloud in two to fill the row put a made-up spot in the Dragon cloud (the
    # real one had no lines, so the route could never go through it). A smaller piece that has its own type label is a cloud too.
    lo = [c for c in _nodes(blob, 1500)[1] if _has_label(c, boxes)]
    # ...but when one blob is far bigger than the rest of its rows, two clouds ran together (run_193509: a berries-sized piece with a
    # label nearby would pass for the missing spot), and cutting that blob is the right way to fill the row
    rest = sorted(nodes, key=lambda c: c['cy'])[1:]
    big = bool(rest) and max(c['area'] for c in rest) > 1.7 * float(np.median([c['area'] for c in rest]))
    tries = [(nodes, False)]
    if len(sup) != len(nodes):
        tries.append((sup, False))
    if len(lo) > len(sup) and not big:
        tries.append((lo, False))
    tries.append((nodes, True))
    if len(sup) != len(nodes):
        tries.append((sup, True))
    by_area = sorted(nodes, key=lambda c: c['area'])
    for n_drop in (1, 2, 3, 4, 5, 6):
        tries.append(([c for c in nodes if c not in by_area[:n_drop]], True))
    rows = None; lab0 = lab; why0 = 'rows'
    for cand, split in tries:
        lab = lab0.copy()
        rows, why = _build_rows([dict(c, labs=list(c['labs'])) for c in cand], lab, sizes, split)
        if rows is not None:
            break
        if cand is nodes and split:
            why0 = why
    if rows is None:
        return dict(ok=False, why=why0)
    for i, r in enumerate(rows):
        for k, nd in enumerate(r):
            nd['id'] = (i, k)
    ids = {nd['id']: nd for r in rows for nd in r}
    h, w = sk.shape
    zmask = np.full((h, w), -1, np.int32); order = []
    for nd in ids.values():
        m = np.zeros((h, w), np.uint8)
        for l in nd['labs']:
            m[lab == l] = 1
        zm = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (zone * 2 + 1, zone * 2 + 1)))
        zmask[(zm > 0) & (zmask < 0)] = len(order); order.append(nd['id'])
    ys, xs = np.nonzero(sk)
    pix = set(zip(ys.tolist(), xs.tolist()))

    def nbrs(p):
        y, x = p
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if (dy or dx) and (y + dy, x + dx) in pix:
                    yield (y + dy, x + dx)
    links = [[[] for _ in range(sz)] for sz in sizes]
    reach_up, targets = {}, set()
    for zi, sid in enumerate(order):
        if sid[0] >= len(sizes):
            continue
        seeds = [p for p in pix if zmask[p] == zi]
        best, par = {}, {}
        dq = deque()
        for p in seeds:
            best[p] = p[0]; par[p] = None; dq.append(p)
        hit = {}
        while dq:
            q = dq.popleft(); mq = best[q]
            for p in nbrs(q):
                z = zmask[p]
                if z >= 0 and z != zi:
                    tid = order[z]
                    if tid[0] == sid[0] + 1 and tid not in hit:
                        hit[tid] = q
                    continue
                if z == zi or p[0] > mq + tol:
                    continue
                nm = min(mq, p[0])
                if p not in best or nm < best[p]:
                    best[p] = nm; par[p] = q; dq.append(p)
        reach_up[sid] = set(best)
        for tid in hit:
            links[sid[0]][sid[1]].append(tid[1])
            targets.add((sid, tid))
    # the pixels of each line: reachable going up from the source AND going down from the target
    reach_down = {}
    for zi, tid in enumerate(order):
        if tid[0] == 0:
            continue
        best = {}; dq = deque()
        for p in pix:
            if zmask[p] == zi:
                best[p] = p[0]; dq.append(p)
        while dq:
            q = dq.popleft(); mq = best[q]
            for p in nbrs(q):
                if zmask[p] >= 0 or p[0] < mq - tol:
                    continue
                nm = max(mq, p[0])
                if p not in best or nm > best[p]:
                    best[p] = nm; dq.append(p)
        reach_down[tid] = set(best)
    paths = {(s_, t): reach_up[s_] & reach_down[t] for s_, t in targets}
    # the last row of fights always leads to the boss
    for k in range(len(links[-1])):
        links[-1][k] = [0]
    out_links = [[sorted(l) for l in r] for r in links]
    # crossroads: a junction of the thinned floor, away from any fight, shared by the lines of two fights of one row
    on_path = {}
    for (sid, tid), px in paths.items():
        for p in px:
            if zmask[p] < 0:
                on_path.setdefault(p, set()).add((sid, tid))
    cross = []
    for p in sorted(on_path):
        srcs = {x[0] for x in on_path[p]}; tgts = {x[1] for x in on_path[p]}
        # lines of several fights come in AND several paths go out; a point where two lines only meet at one fight is no crossroads
        if len(srcs) >= 2 and len(tgts) >= 2 and sum(1 for _ in nbrs(p)) >= 3:
            for c in cross:
                if abs(c['y'] - p[0]) < 45 and abs(c['x'] - p[1]) < 45:
                    c['sources'] |= srcs; break
            else:
                cross.append(dict(x=int(p[1]), y=int(p[0]), sources=set(srcs)))
    cross = [c for c in cross if len({s_[0] for s_ in c['sources']}) == 1]
    # one crossroads is a wide open spot: junctions of the thinned floor close together are the same one
    merged = []
    for c in sorted(cross, key=lambda c: -c['y']):
        for m in merged:
            same_row = {x[0] for x in m['sources']} == {x[0] for x in c['sources']}
            near = abs(m['y'] - c['y']) < 200 and abs(m['x'] - c['x']) < 130 and (m['sources'] == c['sources'] or abs(m['y'] - c['y']) < 130)
            # one wide crossroads can thin into several junctions further apart (run_163706: the lines of 2B, 2C and 2D meet at three
            # points of one open X): junctions fed by the same fights, or one's fights all among the other's, are one crossroads
            nested = len(c['sources']) >= 2 and len(m['sources']) >= 2 and (c['sources'] <= m['sources'] or m['sources'] <= c['sources']) and \
                abs(m['y'] - c['y']) < 260 and abs(m['x'] - c['x']) < 260
            if same_row and (near or nested):
                if len(c['sources']) > len(m['sources']):
                    m['x'], m['y'] = c['x'], c['y']
                m['sources'] |= c['sources']; break
        else:
            merged.append(dict(c, sources=set(c['sources'])))
    cross = [dict(x=c['x'], y=c['y'], sources=sorted(c['sources'])) for c in merged if len(c['sources']) >= 2]
    # a crossroads fed by ONE fight (run_113852 2A, run_105128 2D): its lines to two or more next-row fights run together for a long
    # stretch out of the fight before they split (a plain fork splits right at the fight's cloud: no shared stretch at all)
    fed = {s_ for c in cross for s_ in c['sources']}
    by_src = {}
    for (sid, tid), px in paths.items():
        by_src.setdefault(sid, {})[tid] = px
    for sid, d in sorted(by_src.items()):
        if sid in fed or len(d) < 2:
            continue
        nd = rows[sid[0]][sid[1]]
        ts = sorted(d); tops = []
        for i in range(len(ts)):
            for j in range(i + 1, len(ts)):
                sh = [p for p in d[ts[i]] & d[ts[j]] if zmask[p] < 0]
                if len(sh) >= 60:
                    top = min(sh)
                    if nd['cy'] - top[0] >= 80:
                        tops.append(top)
        if tops:
            y, x = max(tops)          # the first split going up from the fight
            cross.append(dict(x=int(x), y=int(y), sources=[sid]))
    centers = {(f, k): (nd['cx'] * 1.5, nd['cy'] * 1.5) for f, r in enumerate(rows[:len(sizes)]) for k, nd in enumerate(r)}
    snapped = None
    if tuple(sizes) == (2, 4, 4):
        snapped = snap_layout(out_links, cross, centers)
        if snapped is None:
            return dict(ok=False, why='layout %s' % out_links[:2])
        out_links, cross, snapped = snapped
    return dict(ok=True, links=out_links, cross=cross, rows=rows, paths=paths, pix=pix, ms=ms, sk=sk, centers=centers, snapped=snapped)

# Every lair seen so far (54 saved maps, Dec 12-19) is one of these three shapes: which fights of the next row each fight of rows 1 and 2
# leads to, and which fights of row 2 share a crossroads. Anything else is a misread (a missed line, a cloud cut in two), so a read
# close to one of them is put right, and one far from all of them is not trusted at all.
LAYOUTS = {
    'A': dict(links=[[[0, 1], [1, 2, 3]], [[0, 1, 2], [0, 1, 2], [2, 3], [2, 3]]], cross=[[2, 3], [0, 1]]),
    'B': dict(links=[[[0, 1], [2, 3]], [[0, 1], [1, 2, 3], [1, 2, 3], [1, 2, 3]]], cross=[[1, 2, 3], [0]]),
    'C': dict(links=[[[0, 1, 2], [2, 3]], [[0, 1], [0, 1], [0, 1], [1, 2, 3]]], cross=[[0, 1, 2], [3]]),
}
SNAP_MAX, SNAP_MARGIN = 6, 2


def layout_dist(links, name):
    """How many lines (fight -> next-row fight) differ between a read and one layout."""
    return sum(len(set(a) ^ set(b)) for ra, rb in zip(links[:2], LAYOUTS[name]['links']) for a, b in zip(ra, rb))


def snap_layout(links, cross, centers):
    """(links, cross, info) with the read put right by the nearest known layout, or None when it is near none of them.
    info = None when the read already was one (nothing changed), else dict(layout, was, off)."""
    d = sorted((layout_dist(links, n), n) for n in LAYOUTS)
    (d0, n0), (d1, _) = d[0], d[1]
    if d0 > SNAP_MAX or d1 - d0 < SNAP_MARGIN:
        return None
    tpl = LAYOUTS[n0]
    got = {tuple(sorted(tuple(x) for x in c['sources'])): c for c in cross}
    cx = []
    for ks in tpl['cross']:
        srcs = [(1, k) for k in ks]
        c = got.get(tuple(srcs))
        if c is None:      # the nearest read crossroads sharing a fight, else between the fights' own clouds
            c = next((c for c in cross if set(map(tuple, c['sources'])) & set(srcs)), None)
        if c is not None:
            cx.append(dict(x=c['x'], y=c['y'], sources=srcs))
        else:
            pts = [centers[s_] for s_ in srcs if s_ in centers]
            top = [centers[(2, k)] for k in range(4) if (2, k) in centers]
            if not pts or not top:
                return None
            cx.append(dict(x=int(sum(p[0] for p in pts) / len(pts) / 1.5), y=int((sum(p[1] for p in pts) / len(pts) + sum(p[1] for p in top) / len(top)) / 3.0), sources=srcs))
    new = [[list(l) for l in r] for r in tpl['links']] + [[[0]] * 4]
    cx.sort(key=lambda c: -c['y'])
    info = None if (d0 == 0 and len(cross) == 2 and sorted(map(lambda c: [tuple(x) for x in c['sources']], cross)) == sorted(c['sources'] for c in cx)) else dict(layout=n0, was=links[:2], off=d0)
    return (new if info else links), (cx if info else cross), info


def place(res, evs):
    """Give every sprite to the line it stands on: [dict(kind, f, k, j)] with j = the path of the next row it leads to
    (0 for the boss), or j = None for the line from a fight into its crossroads."""
    rows, paths, pix, cross = res['rows'], res['paths'], res['pix'], res['cross']
    out = []
    pts = np.array(sorted(pix)) if pix else np.zeros((0, 2))
    last = len(rows) - 2           # the last row of fights
    for kind, x, y, sc in evs:
        if y > rows[0][0]['cy'] + 30:
            continue                # behind the first fights: the guide at the start
        if y < min(n['cy'] for n in rows[last]) - 10:
            # above the last fights the lines all run to the boss: the one whose straight line passes nearest (the lines converge, so the
            # nearest spot by x alone picks the wrong one: run_105128 put the 3A and 3D berries on 3B and 3C)
            bs = rows[-1][0]

            def seg(n):
                ax, ay, bx, by = n['cx'], n['cy'], bs['cx'], bs['cy']
                t = max(0.0, min(1.0, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / max(1e-6, (bx - ax) ** 2 + (by - ay) ** 2)))
                return np.hypot(x - (ax + t * (bx - ax)), y - (ay + t * (by - ay)))
            k = min(range(len(rows[last])), key=lambda i: seg(rows[last][i]))
            out.append(dict(kind=kind, f=last, k=k, j=0)); continue
        if not len(pts):
            continue
        d = np.hypot(pts[:, 0] - y, pts[:, 1] - x); i = int(d.argmin())
        if d[i] > 60:
            continue
        near = np.array(pts[i], float)
        # the line(s) whose floor passes closest to the sprite; lines that only share the spot (a stretch both use) all count
        dist = {}
        for (sid, tid), px in paths.items():
            if px:
                arr = np.array(list(px), float)
                dist[(sid, tid)] = float(np.hypot(arr[:, 0] - near[0], arr[:, 1] - near[1]).min())
        if not dist:
            continue
        lo = min(dist.values())
        if lo > 30:
            continue
        hits = [l for l, dd in dist.items() if dd <= lo + 2]
        # past a crossroads (above it): the lines of all its fights share this stretch, so it is ONE sprite on the crossroads'
        # line to the next row, not one per fight
        srcs = {tuple(sid) for sid, _ in hits}

        def past(c):
            cs = {tuple(s_) for s_ in c['sources']}
            if not srcs <= cs:
                return False
            if len(cs) >= 2:
                # a stretch only ONE of its fights uses is that fight's own line into the crossroads, wherever the thinned floor put
                # the junction (run_163706: the scientist on 2C's line counted as past the crossroads, so it showed on 3 lines out)
                if len(srcs) >= 2 and srcs < cs and y > c['y'] + 5:
                    return False      # below the crossroads, shared by only some of its fights: a line in (see below)
                return len(srcs) >= 2
            return y <= c['y'] + 5
        ci = next((i for i, c in enumerate(cross) if past(c)), None)
        if ci is not None:
            tids = sorted({tid for _, tid in hits})
            if len(tids) > 1 and 'centers' in res:
                # past the crossroads the lines out run side by side for a stretch, so the floor's pixels can sit within reach of two
                # of them (run_134755: one backpacker on 3D's line showed on 3C's too). A sprite stands on one line: the one whose
                # straight line from the crossroads to its fight passes nearest.
                c = cross[ci]

                def outd(tid):
                    tx, ty = res['centers'][tuple(tid)]
                    ax, ay, bx, by = c['x'], c['y'], tx / 1.5, ty / 1.5
                    t = max(0.0, min(1.0, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / max(1e-6, (bx - ax) ** 2 + (by - ay) ** 2)))
                    return np.hypot(x - (ax + t * (bx - ax)), y - (ay + t * (by - ay)))
                tids = [min(tids, key=outd)]
            for tid in tids:
                ks = sorted({sid[1] for sid, t in hits if t == tid})
                e = dict(kind=kind, f=hits[0][0][0], k=ks[0], j=tid[1], cross=ci, ks=ks)
                if e not in out:
                    out.append(e)
            continue
        # below a crossroads, on a stretch the thinned floor gave to two of its fights (run_165057: berries on 2C's line in, the
        # skeleton ran 2B's line through it too, so they showed past the crossroads on 3A and 3B): the fight whose straight line
        # to the crossroads passes nearest owns it
        into = next((c for c in cross if len(srcs) >= 2 and srcs < {tuple(s_) for s_ in c['sources']} and y > c['y'] + 5), None)
        if into is not None and 'centers' in res:
            def segd(sid):
                cx, cy = res['centers'][tuple(sid)]
                ax, ay, bx, by = cx / 1.5, cy / 1.5, into['x'], into['y']
                t = max(0.0, min(1.0, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / max(1e-6, (bx - ax) ** 2 + (by - ay) ** 2)))
                return np.hypot(x - (ax + t * (bx - ax)), y - (ay + t * (by - ay)))
            own = min(srcs, key=segd)
            e = dict(kind=kind, f=own[0], k=own[1], j=None)
            if e not in out:
                out.append(e)
            continue
        for sid, tid in hits:
            pre = any(tuple(sid) in {tuple(s_) for s_ in c['sources']} and (len(c['sources']) >= 2 and len(srcs) == 1 and y > c['y'] - 150 or y > c['y'] + 5)
                      for c in cross)
            e = dict(kind=kind, f=sid[0], k=sid[1], j=None if pre else tid[1])
            if e not in out:
                out.append(e)
    return out


def cross_ok(res):
    """A full read has exactly two crossroads after fight 2 (row 1) that between them take all four of its paths
    (checked on 28 real maps: 26 read so)."""
    try:
        cs = res['cross']
        if len(cs) != 2:
            return False
        got = [sorted(s[1] for s in c['sources'] if s[0] == 1) for c in cs]
        if any(len({s[0] for s in c['sources']}) != 1 or c['sources'][0][0] != 1 for c in cs):
            return False
        return sorted(got[0] + got[1]) == [0, 1, 2, 3]
    except Exception:
        return False


def read(st, lib=None):
    """Everything readable from a finished Stitcher: dict(ok, links, cross, events) or dict(ok=False, why)."""
    pic = st.picture()
    if pic is None:
        return dict(ok=False, why='too few frames')
    evs = events(st.seen, st.mn)
    # a live backpacker hit on bare rock or a HUD speck (run_210126, 221726, 180958, 184834: 4 of 69) does not look like a
    # backpacker in the picture (.37-.5; real ones .6-.9, the .6 one sits on a seam)
    evs = [e for e in evs if e[0] != 'backpacker' or _bp_score(pic, e[1], e[2]) >= 0.55]
    # sprites the moving frames missed (near the boss the light is different and the camera passes quickly): searched once more
    # on the whole picture, the scientist by its own pixels only, berries by their colours (run_113852: both missed)
    for e in pic_events(pic):
        if not any(e[0] == k and abs(e[1] - x) < 20 and abs(e[2] - y) < 20 for k, x, y, _ in evs):
            evs.append(e)
    evs = clean_events(pic, evs)
    res = analyse(pic, fill=evs)
    if not res['ok']:
        return res
    bs = res['rows'][-1][0]
    out = dict(ok=True, links=res['links'], cross=res['cross'], snapped=res.get('snapped'), events=place(res, evs), raw_events=[(k, int(x), int(y)) for k, x, y, _ in evs],
               # where each spot's cloud is in the stitched picture (960 wide): [row, path, x, y], the boss as row 3 (to read the type labels)
               spots_xy=[[f, k, round(x), round(y)] for (f, k), (x, y) in sorted(res['centers'].items())] + [[3, 0, round(bs['cx'] * 1.5), round(bs['cy'] * 1.5)]])
    from spots import crops
    st.spot_crops = crops(st.kept, st.mn, res['centers'])
    out['scores'] = {}
    if lib is not None:
        for (f, k), c in st.spot_crops.items():
            out['scores'][(f, k)] = lib.scores(c)
    return out

def _coat(pic, x, y):
    """Near-white pixels around (x, y) (picture scaled 2/3): a scientist's lab coat has ~90-210 of them, a backpacker 0-15."""
    hsv = cv2.cvtColor(pic[max(0, int(y * 1.5) - 31):int(y * 1.5) + 31, max(0, int(x * 1.5) - 20):int(x * 1.5) + 20], cv2.COLOR_BGR2HSV)
    return int(((hsv[..., 1] < 60) & (hsv[..., 2] > 170)).sum())


def clean_events(pic, evs):
    """Drop sightings that are not the sprite they say (run_143653: a scientist 'seen' on a type label's white letters, which then
    showed with the backpacker on one line; a scientist and a backpacker found on one sprite): a scientist needs its white coat, one
    sitting on a type label is no sprite, and where both kinds claim one place the backpacker template's score decides."""
    boxes = _label_boxes(pic)
    out = []
    for e in evs:
        k, x, y = e[0], e[1], e[2]
        if k in ('scientist', 'backpacker') and any(abs(lx - x * 1.5) <= 66 and abs(ly - y * 1.5) <= 16 for lx, ly in boxes):
            continue
        if k == 'scientist' and _coat(pic, x, y) < 40:
            continue
        out.append(e)
    keep = []
    for e in out:
        twin = next((o for o in out if o is not e and {o[0], e[0]} == {'scientist', 'backpacker'} and abs(o[1] - e[1]) < 25 and abs(o[2] - e[2]) < 25), None)
        if twin is not None:
            bp = e if e[0] == 'backpacker' else twin
            if (_bp_score(pic, bp[1], bp[2]) >= 0.55) != (e[0] == 'backpacker'):
                continue
        keep.append(e)
    return keep


_TPL = {}


def _templates():
    if not _TPL:
        for f in sorted(os.listdir(os.path.join(HERE, 'templates'))):
            k = f[:-4].split('_')[0]
            if f.endswith('.png') and k in EVENTS:
                t = cv2.imread(os.path.join(HERE, 'templates', f))
                _TPL[f[:-4]] = (k, cv2.resize(t, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA))   # templates are 1920 wide
    return _TPL


TH = {'berries': 0.64, 'scientist': 0.68, 'backpacker': 0.66}


def sprites(img):
    """Event sprites in one 960x540 frame: [(kind, x, y, score)] (frame coordinates)."""
    out = []
    for name, (k, t) in _templates().items():
        res = cv2.matchTemplate(img, t, cv2.TM_CCOEFF_NORMED)
        res[:, :130] = 0
        ys, xs = np.where(res > TH[k])
        for y, x in zip(ys.tolist(), xs.tolist()):
            out.append((k, x + t.shape[1] / 2, y + t.shape[0] / 2, float(res[y, x])))
    return out


_MASK = {}


def _mask(name, t):
    """The template's own pixels (not its background floor), for a masked match."""
    if name not in _MASK:
        b = np.concatenate([t[0], t[-1], t[:, 0], t[:, -1]]).astype(int)
        m = (np.abs(t.astype(int) - np.median(b, 0)).sum(2) > 45).astype(np.uint8)
        m = cv2.dilate(m, np.ones((3, 3), np.uint8))
        _MASK[name] = cv2.merge([m, m, m]) * 255
    return _MASK[name]


_PBP = []


def _pic_backpacker():
    if not _PBP:
        t = cv2.imread(os.path.join(HERE, 'templates', 'pic-backpacker.png'))
        if t is None:
            _PBP.append(None)
        else:
            b = np.concatenate([t[0], t[-1], t[:, 0], t[:, -1]]).astype(int)
            m = cv2.dilate((np.abs(t.astype(int) - np.median(b, 0)).sum(2) > 60).astype(np.uint8), np.ones((3, 3), np.uint8))
            _PBP.append((t, cv2.merge([m, m, m]) * 255))
    return _PBP[0]


def _bp_score(pic, x, y):
    """How much the picture around (x, y) (scaled 2/3) looks like a backpacker, 0..1; 1 when there is no template to ask."""
    bt = _pic_backpacker()
    if bt is None:
        return 1.0
    t, m = bt
    x0, y0 = int(x * 1.5 - t.shape[1] / 2) - 10, int(y * 1.5 - t.shape[0] / 2) - 10
    x0, y0 = max(0, x0), max(0, y0)
    sub = pic[y0:y0 + t.shape[0] + 20, x0:x0 + t.shape[1] + 20]
    if sub.shape[0] < t.shape[0] or sub.shape[1] < t.shape[1]:
        return 1.0
    r = np.nan_to_num(cv2.matchTemplate(sub, t, cv2.TM_CCOEFF_NORMED, mask=m), nan=0, posinf=0, neginf=0)
    return float(r.max())


def pic_events(pic):
    """Scientists, backpackers and berries on the stitched picture: [(kind, x, y, score)] scaled by 2/3 like events()."""
    out = []
    hsv = cv2.cvtColor(pic, cv2.COLOR_BGR2HSV)
    for name, (k, t) in _templates().items():
        if k != 'scientist':
            continue
        r = cv2.matchTemplate(pic, t, cv2.TM_CCOEFF_NORMED, mask=_mask(name, t))
        r = np.nan_to_num(r, nan=0, posinf=0, neginf=0); r[:, :130] = 0
        # the stitched picture is blurrier and pinker than the template: a real scientist scored .64-.68 there (run_165057,
        # run_175058, run_100846: missed), as did floor texture. Its white lab coat tells them apart (90-120 near-white pixels
        # in the box vs 0 on every false peak of 12 saved maps)
        for _ in range(12):
            y, x = np.unravel_index(int(r.argmax()), r.shape); sc = float(r[y, x])
            if sc < 0.58:
                break
            box = hsv[y:y + t.shape[0], x:x + t.shape[1]]
            coat = int(((box[..., 1] < 60) & (box[..., 2] > 170)).sum())
            if sc >= 0.72 or coat >= 50:
                out.append((k, (x + t.shape[1] / 2) * 2 / 3, (y + t.shape[0] / 2) * 2 / 3, sc))
            r[max(0, y - 20):y + 20, max(0, x - 20):x + 20] = 0
    # backpackers: the 960x540 frame templates fail on the picture (a different size and blur, noise scores up to .72), so one
    # template cut from 69 backpackers of saved pictures (median, masked) is used. Real ones score .68-.9, floor never over .56 on
    # 41 maps, except three backpackers standing just below the boss that the live frames missed (.77-.79: run_121837, 170915, 211656)
    bt = _pic_backpacker()
    if bt is not None:
        t, m = bt
        r = cv2.matchTemplate(pic, t, cv2.TM_CCOEFF_NORMED, mask=m)
        r = np.nan_to_num(r, nan=0, posinf=0, neginf=0); r[:, :130] = 0
        for _ in range(6):
            y, x = np.unravel_index(int(r.argmax()), r.shape); sc = float(r[y, x])
            if sc < 0.66:
                break
            out.append(('backpacker', (x + t.shape[1] / 2) * 2 / 3, (y + t.shape[0] / 2) * 2 / 3, sc))
            r[max(0, y - 25):y + 25, max(0, x - 25):x + 25] = 0
    # berries: a small cluster with yellow, green AND blue berries in it (nothing else on the map has all three)
    H = hsv[..., 0].astype(int); S = hsv[..., 1].astype(int); V = hsv[..., 2].astype(int)
    ok = (S > 70) & (V > 110)
    ms = [cv2.morphologyEx((ok & (H >= a) & (H < b)).astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)) for a, b in ((18, 35), (35, 85), (90, 125))]
    ms[0][:, :130] = 0
    n, lab, st, cen = cv2.connectedComponentsWithStats(cv2.dilate(ms[0] | ms[1] | ms[2], np.ones((9, 9), np.uint8)))
    for i in range(1, n):
        x, y, w, h, _ = st[i]
        if 14 <= w <= 50 and 10 <= h <= 40 and x >= 130:
            sl = (slice(y, y + h), slice(x, x + w))
            if all(int(m[sl][lab[sl] == i].sum()) >= 6 for m in ms):
                out.append(('berries', cen[i][0] * 2 / 3, cen[i][1] * 2 / 3, 0.7))
    return out


def events(seen, mn, d=22, min_hits=2):
    """Cluster sprite sightings: [(kind, x, y)] in the picture's coordinates (960 wide), then scaled by 2/3 like analyse()."""
    out = []
    for k, x, y, sc in sorted(seen, key=lambda s: -s[3]):
        y -= mn
        for c in out:
            if c['k'] == k and abs(c['x'] - x) < d and abs(c['y'] - y) < d:
                c['n'] += 1; break
        else:
            out.append(dict(k=k, x=x, y=y, n=1, sc=sc))
    return [(c['k'], c['x'] * 2 / 3, c['y'] * 2 / 3, c['sc']) for c in out if c['n'] >= min_hits]
