"""Small-area text reading for the v2 reader: each screen part is OCR'd on its own (a fraction of a full frame), only when it changed.
All coordinates are the Switch screen at 1920x1080."""
import re
import cv2
import numpy as np
from screens import MOVE_ROWS, CARD_ROWS, norm as _norm_img

MOVE_BOX = (1360, 640, 1895, 1065)
FOE_BOX = (640, 25, 1280, 130)
ME_BOX = (100, 925, 580, 1050)
MSG_BOX = (140, 870, 1780, 1045)
BOSS_BOX = (1250, 570, 1700, 830)
SWAP_BOX = (920, 210, 1870, 760)
PICK_BOX = (0, 0, 1920, 1000)
EFF = {'super effective': 2.0, 'effective': 1.0, 'not very effective': 0.5, 'no effect': 0.0}


class Ocr:
    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR
        self.eng = RapidOCR()

    def words(self, img, box, scale=1.0):
        """OCR one region; boxes come back in full-screen coordinates."""
        x0, y0, x1, y1 = box
        crop = img[y0:y1, x0:x1]
        if scale != 1.0:
            crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        res, _ = self.eng(crop)
        out = []
        for b, t, c in res or []:
            if float(c) < 0.5:
                continue
            bx0, by0, bx1, by1 = b[0][0] / scale + x0, b[0][1] / scale + y0, b[2][0] / scale + x0, b[2][1] / scale + y0
            out.append(dict(t=t.strip(), x0=int(bx0), y0=int(by0), x1=int(bx1), y1=int(by1), cx=int((bx0 + bx1) / 2), cy=int((by0 + by1) / 2)))
        return out


def eff_of(t):
    t = t.lower().strip()
    for k in ('super effective', 'not very effective', 'no effect', 'effective'):
        if k in t:
            return EFF[k]
    return None


def parse_moves(words, dex):
    """Move menu: per row (top to bottom) the move name, PP and the game's own effectiveness text."""
    rows = []
    for y in MOVE_ROWS:
        near = [w for w in words if abs(w['cy'] - y) < 52]
        pp = next((w for w in near if w['x0'] > 1680 and re.fullmatch(r'\d+\s*/\s*\d+', w['t'])), None)
        txt = sorted([w for w in near if w['x0'] < 1700], key=lambda w: w['cy'])
        name_w = next((w for w in txt if eff_of(w['t']) is None or w['t'].lower().startswith('max')), None)
        eff_w = next((w for w in txt if w is not name_w and eff_of(w['t']) is not None), None)
        raw = name_w['t'] if name_w else ''
        cur = mx = None
        if pp:
            cur, mx = (int(v) for v in re.sub(r'\s', '', pp['t']).split('/'))
        rows.append(dict(name=dex.move(raw) if raw else None, shown=raw, pp=cur, max=mx, eff=eff_of(eff_w['t']) if eff_w else None, y=y))
    return rows


def parse_me(words, dex):
    """Your Pokemon's panel (bottom left): name, level, HP."""
    out = dict(name=None, level=None, hp=None, hpmax=None)
    for w in words:
        t = w['t']
        if re.fullmatch(r'(?i)lv\.?\s*\d+', t):
            out['level'] = int(re.sub(r'\D', '', t))
        elif re.fullmatch(r'\d+\s*/\s*\d+', t):
            out['hp'], out['hpmax'] = (int(v) for v in re.sub(r'\s', '', t).split('/'))
        elif w['cy'] < 985 and out['name'] is None and re.search(r'[A-Za-z]{3}', t):
            out['name'] = re.sub(r"[^A-Za-z'.: -]", '', t).strip()
    return out


def parse_boss_list(words, dex):
    """The Lair guide's list of legendaries (plus 'Anything is fine'), top to bottom."""
    rows = []
    for w in sorted(words, key=lambda w: w['cy']):
        if 'anything' in w['t'].lower():
            rows.append(None)
            continue
        m = dex.species(w['t'], dex.bosses)
        if m:
            rows.append(m['id'])
    return rows


def parse_swap(words, dex):
    """The post-fight swap screen: your Pokemon (top card) and the one just caught (NEW card), plus any 'X decided to take' line."""
    names = sorted([w for w in words if 925 < w['x0'] < 1110 and re.search(r'[A-Za-z]{3}', w['t']) and w['t'].upper() != 'NEW'], key=lambda w: w['cy'])
    cards = []
    for y0, y1 in ((215, 475), (492, 756)):
        c = [w for w in names if y0 < w['cy'] < y1]
        types = [w['t'].upper().split()[-1] for w in words if 1060 < w['x0'] < 1300 and y0 < w['cy'] < y1]
        moves = [m for m in (dex.move(w['t']) for w in words if 1340 < w['x0'] < 1700 and y0 < w['cy'] < y1) if m]
        mon = dex.species(c[0]['t'], dex.rentals + dex.bosses, types=types, moves=moves) if c else None
        cards.append(mon['id'] if mon else None)
    return cards
