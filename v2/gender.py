"""Female or male from a Pokemon's small model on a card (draft, swap). Only species whose female looks different have a "-f"
sprite in the console's sheet; for those, the card icon's colours are compared with both sprites. Clear cases only (Jellicent:
pink vs blue); a small difference (Abomasnow's beard) gives None and the plain model is shown."""
import json
import os

import cv2
import numpy as np


class Genders:
    def __init__(self, web):
        a = json.load(open(os.path.join(web, 'atlas.json')))
        self.cols, self.idx = a['cols'], {s: i for i, s in enumerate(a['stems'])}
        self.path = os.path.join(web, 'sprites-regular.webp')
        self.sheet, self.refs = None, {}

    def _sprite(self, stem):
        if self.sheet is None:
            self.sheet = cv2.imread(self.path, cv2.IMREAD_UNCHANGED)
        s = self.sheet.shape[1] // self.cols
        y, x = divmod(self.idx[stem], self.cols)
        return self.sheet[y * s:(y + 1) * s, x * s:(x + 1) * s]

    @staticmethod
    def _hist(bgr, mask):
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
        h = cv2.calcHist([hsv], [0, 1], mask, [18, 8], [0, 180, 0, 256])
        cv2.normalize(h, h, 1, 0, cv2.NORM_L1)
        return h

    def _ref(self, stem):
        if stem not in self.refs:
            sp = self._sprite(stem)
            self.refs[stem] = self._hist(sp[..., :3], (sp[..., 3] > 128).astype(np.uint8) * 255)
        return self.refs[stem]

    def has_female(self, dex):
        return '%04d-f' % dex in self.idx

    def guess(self, img, box, dex, margin=0.15):
        """'f', 'm' or None for the icon in `box` (1920x1080 pixels) of species number `dex`."""
        stem = '%04d' % dex
        if stem + '-f' not in self.idx or stem not in self.idx:
            return None
        x0, y0, x1, y1 = box
        c = img[y0:y1, x0:x1]
        hsv = cv2.cvtColor(c, cv2.COLOR_BGR2HSV)
        m = ((hsv[..., 1] > 40) | (hsv[..., 2] < 200)).astype(np.uint8) * 255     # the icon, not the white card behind it
        if m.mean() < 8:
            return None
        h = self._hist(c, m)
        dm = cv2.compareHist(h, self._ref(stem), cv2.HISTCMP_BHATTACHARYYA)
        df = cv2.compareHist(h, self._ref(stem + '-f'), cv2.HISTCMP_BHATTACHARYYA)
        if dm - df > margin:
            return 'f'
        if df - dm > margin:
            return 'm'
        return None


    def panel_order(self, img, ys, stems_by_mate, margin=0.08):
        """Which teammate each top-left fight panel shows, by its small icon: a list of mate indexes per panel, or None when
        unclear. The panels need not follow the draft order (a console that is not the lobby leader). `stems_by_mate`: for
        each teammate the sprite stems it may look like (plain and female)."""
        from itertools import permutations
        cost = []
        for y in ys:
            c = img[y - 55:y + 8, 20:120]
            hsv = cv2.cvtColor(c, cv2.COLOR_BGR2HSV)
            m = ((hsv[..., 1] > 40) | (hsv[..., 2] < 200)).astype(np.uint8) * 255
            if m.mean() < 8:
                return None
            h = self._hist(c, m)
            cost.append([min((cv2.compareHist(h, self._ref(st), cv2.HISTCMP_BHATTACHARYYA) for st in sts if st in self.idx), default=1.0)
                         for sts in stems_by_mate])
        n = len(stems_by_mate)
        if n != len(ys) or n < 2:
            return None
        ranked = sorted((sum(cost[i][p[i]] for i in range(n)), p) for p in permutations(range(n)))
        if ranked[1][0] - ranked[0][0] < margin:
            return None
        return list(ranked[0][1])


def icon_box(name_box):
    """The card's model sits just above its name line."""
    x0, y0, x1, y1 = name_box
    return (940, y0 - 106, 1050, y0 + 4)


def render_scores(gd, img, stems):
    """Trial (logged only, not used yet): how close the colours of the foe's big model are to each form's sprite. Lower = closer.
    The foe stands in the middle of the battle screen, Dynamaxed with a red glow and a storm behind, so this may not tell forms
    apart; the logs will say."""
    h, w = img.shape[:2]
    k = w / 1920.0
    c = img[int(40 * k):int(640 * k), int(760 * k):int(1500 * k)]
    hsv = cv2.cvtColor(c, cv2.COLOR_BGR2HSV)
    sky = ((hsv[..., 0] > 125) & (hsv[..., 0] < 175) & (hsv[..., 1] > 60))      # the storm's purple and pink
    m = (~sky).astype(np.uint8) * 255
    hc = gd._hist(c, m)
    return {st: round(float(cv2.compareHist(hc, gd._ref(st), cv2.HISTCMP_BHATTACHARYYA)), 3) for st in stems if st in gd.idx}
