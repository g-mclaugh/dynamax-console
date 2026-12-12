"""
Builds the lair map while you scroll through it: follows the vertical scroll between frames, pins every type label and encounter
(scientist, backpacker, berries) to a fixed world position, then reads the rows (bottom to top = fork 1, fork 2, fork 3, boss).
"""
import os
import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
EVENTS = {'scientist': 'scientist', 'backpacker': 'backpacker', 'berries': 'berries'}
ROW_SIZES = [2, 4, 4, 1]


class MapTracker:
    def __init__(self):
        self.templates = {}
        for k in EVENTS:
            f = os.path.join(HERE, 'templates', k + '.png')
            if os.path.exists(f):
                self.templates[k] = cv2.imread(f)
        self.win = cv2.createHanningWindow((960, 540), cv2.CV_32F)
        self.reset()

    def reset(self):
        self.prev, self.oy, self.epoch = None, 0.0, 0
        self.labels = []   # (epoch, type, x, world_y)
        self.events = []   # (epoch, kind, x, world_y)
        self.frames = 0
        self.groups = []   # (frame number, [(x, type), ...] left to right): the labels of one row as seen in one frame

    @staticmethod
    def _gray(img):
        s = cv2.resize(img, (960, 540))
        g = cv2.cvtColor(s, cv2.COLOR_BGR2GRAY).astype(np.float32)
        m = g.mean()
        g[:, :130] = m; g[430:, :] = m; g[:60, :] = m   # party panel, dialog box, top bar stay still on screen
        return g

    def track(self, img):
        """Move the world offset by this frame's scroll. A cut (no match) starts a new coordinate system."""
        g = self._gray(img)
        if self.prev is not None:
            (dx, dy), r = cv2.phaseCorrelate(self.prev, g, self.win)
            if r > 0.3 and abs(dx) < 3:
                self.oy += dy * 2
            else:
                self.epoch += 1
                self.oy = 0.0
        self.prev = g
        self.frames += 1
        return self.oy, self.epoch

    def lost(self):
        """Called when the map is not on screen: the next map screen starts a fresh coordinate system."""
        if self.prev is not None:
            self.prev = None
            self.epoch += 1
            self.oy = 0.0

    def add_group_labels(self, labels):
        """Remember which labels showed together on one row in this frame. Needs no scroll tracking, so a fast scroll that breaks
        the tracker still gives the rows: a row is the labels sharing a height (within 90 px), and rows are ordered by when they first appear."""
        self.frames += 1
        ls = sorted(labels, key=lambda l: l['y'])
        cur = []
        for l in ls:
            if cur and l['y'] - cur[-1]['y'] > 90:
                self.groups.append((self.frames, sorted((c['x'], c['type']) for c in cur))); cur = []
            cur.append(l)
        if cur:
            self.groups.append((self.frames, sorted((c['x'], c['type']) for c in cur)))

    def rows_by_groups(self, sizes=ROW_SIZES, tol=70):
        """The rows of the lair, bottom to top, from the row-groups seen so far: a row counts once seen complete (2 - 4 - 4 - 1) and the
        rows come in the order they first showed up in the opening scroll (the start is at the bottom, the boss at the top)."""
        def same(a, b):
            return abs(a[0] - b[0]) <= tol and a[1] == b[1]
        def inside(small, big):
            return all(any(same(x, y) for y in big) for x in small)
        full = [(f, g) for f, g in self.groups if len(g) in sizes]
        rows = []
        for f, g in full:
            for r in rows:
                if inside(g, r['g']) and inside(r['g'], g):
                    r['n'] += 1; break
            else:
                rows.append(dict(f=f, g=g, n=1))
        # a one-off misread (a wrong type) shows once; a real row shows in several frames
        rows = [r for r in rows if r['n'] >= 2 or len(r['g']) == 1]
        out = []
        for size in sizes:
            cand = sorted([r for r in rows if len(r['g']) == size and r not in [o for o in out]], key=lambda r: r['f'])
            out.append(cand[0] if cand else None)
        # rows of the same size keep first-seen order; row 2 is seen before row 3 on the way up
        return [[dict(type=t, x=int(x), y=0, hits=r['n']) for x, t in r['g']] if r else [] for r in out]

    def add_labels(self, labels, oy=None, epoch=None):
        oy = self.oy if oy is None else oy
        epoch = self.epoch if epoch is None else epoch
        for l in labels:
            self.labels.append((epoch, l['type'], l['x'], l['y'] - oy))

    def add_events(self, img, oy=None, epoch=None, thresholds=(0.75, 0.75, 0.7)):
        oy = self.oy if oy is None else oy
        epoch = self.epoch if epoch is None else epoch
        for (k, t), th in zip(self.templates.items(), thresholds):
            res = cv2.matchTemplate(img, t, cv2.TM_CCOEFF_NORMED)
            ys, xs = np.where(res > th)
            for y, x in zip(ys[::4], xs[::4]):
                self.events.append((epoch, k, int(x + t.shape[1] // 2), float(y + t.shape[0] // 2 - oy)))

    # ---- assembling -------------------------------------------------------------------------------------
    @staticmethod
    def _cluster(items, key_x, key_y, d=70):
        out = []
        for it in items:
            for c in out:
                if abs(c['x'] - key_x(it)) < d and abs(c['y'] - key_y(it)) < d and c['k'] == it[1]:
                    c['n'] += 1; c['ys'].append(key_y(it)); c['y'] = float(np.median(c['ys'])); break
            else:
                out.append(dict(k=it[1], x=key_x(it), y=key_y(it), ys=[key_y(it)], n=1))
        return out

    def snapshot(self, min_hits=3):
        snap = self._snapshot(min_hits)
        rows = self.rows_by_groups()
        if all(len(r) == n for r, n in zip(rows, ROW_SIZES)):
            have = [[c['type'] for c in r] for r in snap['rows']]
            if have != [[c['type'] for c in r] for r in rows]:
                snap['rows'] = rows  # the scroll tracker lost its place; the row groups did not
                snap['events'] = [e for e in snap['events'] if False]  # event heights belong to the tracker's rows: not usable then
        return snap

    def _snapshot(self, min_hits=3):
        """The map read so far: rows of types left to right (bottom row = the first fork, the boss last) and the encounters between them."""
        by_ep = {}
        for e, t, x, y in self.labels:
            by_ep.setdefault(e, []).append((e, t, x, y))
        # the opening scroll is one long coordinate system: use the one that saw the most distinct labels
        if by_ep:
            keep = max(by_ep, key=lambda e: len({(t, round(x / 70)) for _, t, x, _ in by_ep[e]}))
            by_ep = {keep: by_ep[keep]}
        best = {}
        for e, v in by_ep.items():
            for c in self._cluster(v, lambda it: it[2], lambda it: it[3]):
                if c['n'] < min_hits:
                    continue
                key = (c['k'], round(c['x'] / 70))
                # the same label seen again after a tracking slip lands at a shifted height: the best-supported sighting wins
                if key not in best or c['n'] > best[key]['n']:
                    best[key] = c
        pts = sorted(best.values(), key=lambda c: -c['y'])
        rows, cur = [], []
        for c in pts:
            if cur and cur[-1]['y'] - c['y'] > 200:
                rows.append(cur); cur = []
            cur.append(c)
        if cur:
            rows.append(cur)
        rows = [sorted(r, key=lambda c: c['x']) for r in rows]
        rowy = [float(np.mean([c['y'] for c in r])) for r in rows]
        ev_best = {}
        for e in self.event_list(6):
            if by_ep and e['epoch'] not in by_ep:
                continue
            key = (e['kind'], round(e['x'] / 60))
            if key not in ev_best or e['hits'] > ev_best[key]['hits']:
                ev_best[key] = e
        events = []
        for e in sorted(ev_best.values(), key=lambda e: -e['y']):
            # which gap between rows it sits in: after row r (bottom = 0) on the way to row r + 1
            r = max([i for i, y in enumerate(rowy) if y >= e['y']], default=-1)
            events.append(dict(e, after_row=r))
        return dict(rows=[[dict(type=c['k'], x=int(c['x']), y=int(c['y']), hits=c['n']) for c in r] for r in rows], events=events)

    def event_list(self, min_hits=6):
        by_ep = {}
        for e, k, x, y in self.events:
            by_ep.setdefault(e, []).append((e, k, x, y))
        out = []
        for e, v in by_ep.items():
            for c in self._cluster(v, lambda it: it[2], lambda it: it[3], d=60):
                if c['n'] >= min_hits:
                    out.append(dict(kind=c['k'], x=int(c['x']), y=int(c['y']), hits=c['n'], epoch=e))
        return out
