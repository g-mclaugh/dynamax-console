#!/usr/bin/env python3
"""
Screen bridge for the Dynamax Adventures helper.

Reads the Switch capture card through OBS (obs-websocket, no extra setup on the Switch),
OCRs the screen, works out which Dynamax Adventure screen it is, and serves what it read
at http://localhost:8765/state so the web app's "Import from screen" button can fill itself in.

Nothing leaves your PC: frames are read from OBS, OCR runs locally, and the server only
answers requests from this machine unless you pass --host 0.0.0.0.

    pip install websocket-client opencv-python-headless numpy rapidocr-onnxruntime
    python bridge.py                 # OBS on 127.0.0.1:4455, scene source "Switch Capture Card"
    python bridge.py --frames DIR    # test on saved screenshots instead of OBS
"""
import argparse, base64, difflib, glob, json, os, queue, re, sys, threading, time, unicodedata, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, 'dynamax_adventures.json')
if not os.path.exists(DATA):
    DATA = os.path.join(HERE, '..', 'core', 'data.json')     # the console's copy (the same file)
TYPES = ['NORMAL', 'FIRE', 'WATER', 'ELECTRIC', 'GRASS', 'ICE', 'FIGHTING', 'POISON', 'GROUND', 'FLYING', 'PSYCHIC',
         'BUG', 'ROCK', 'GHOST', 'DRAGON', 'DARK', 'STEEL', 'FAIRY']


# held items a Backpacker can offer (the 23-item pool plus a few others the helper knows)
ITEM_NAMES = ['Leftovers', 'Shell Bell', 'Sitrus Berry', 'Lum Berry', 'Leppa Berry', 'Life Orb', 'Expert Belt', 'Muscle Band', 'Wise Glasses',
              'Wide Lens', 'Normal Gem', 'Weakness Policy', 'Blunder Policy', 'Quick Claw', 'Focus Sash', 'Focus Band', 'Bright Powder',
              'Eviolite', 'White Herb', 'Electric Seed', 'Grassy Seed', 'Misty Seed', 'Psychic Seed', 'Choice Band', 'Choice Specs',
              'Choice Scarf', 'Assault Vest', 'Scope Lens', 'Rocky Helmet', 'Air Balloon', 'Black Sludge']


def type_of(text):
    """A type label's name: the icon beside it is sometimes read as a stray letter ('O NORMAL'), so one short junk token in front is ignored."""
    t = text.upper().strip()
    if t in TYPES:
        return t
    m = re.fullmatch(r'\S{1,2}\s+([A-Z]+)', t)
    return m.group(1) if m and m.group(1) in TYPES else None


def norm(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]', '', s)


def close(a, b, cut=0.8):
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio() >= cut


SCROLL = {'moving': False}   # the opening scroll of the lair map is being followed: the console reads nothing else meanwhile


class Dex:
    def __init__(self, path):
        d = json.load(open(path, encoding='utf-8'))
        self.rentals, self.bosses, self.moves = d['rentals'], d['bosses'], d['moves']
        self.mon_names = sorted({norm(m['name']) for m in self.rentals + self.bosses})
        self.move_names = {norm(k): k for k in self.moves}

    def move(self, text):
        n = norm(text)
        if n in self.move_names:
            return self.move_names[n]
        hit = difflib.get_close_matches(n, list(self.move_names), 1, 0.8)
        return self.move_names[hit[0]] if hit else None

    def species(self, text, pool=None, types=None, moves=None):
        """Best Mon for the OCR'd name. Types and moves, when known, pick between forms (Dugtrio / Alolan Dugtrio)."""
        pool = pool or self.rentals
        n = norm(text)
        if not n:
            return None
        names = {norm(m['name']) for m in pool}
        if n not in names:
            hit = difflib.get_close_matches(n, list(names), 1, 0.78)
            if not hit:
                return None
            n = hit[0]
        cands = [m for m in pool if norm(m['name']) == n]
        def score(m):
            s = 0
            if types:
                s += 3 * (set(t.upper() for t in m['types']) == set(types))
            if moves:
                s += len(set(moves) & set(m['moves']))
            return s
        return max(cands, key=score)


class Reader:
    def __init__(self, dex):
        from rapidocr_onnxruntime import RapidOCR
        self.ocr, self.dex = RapidOCR(), dex

    def read(self, img):
        res, _ = self._ocr(img)
        out = []
        for b, t, c in res or []:
            if float(c) < 0.5:
                continue
            x0, y0, x1, y1 = b[0][0], b[0][1], b[2][0], b[2][1]
            out.append(dict(t=t.strip(), x0=int(x0), y0=int(y0), x1=int(x1), y1=int(y1), cx=int((x0 + x1) / 2), cy=int((y0 + y1) / 2)))
        return out

    _cache = None
    def _ocr(self, img):
        """OCR with an optional on-disk cache (BRIDGE_OCR_CACHE=file), so test runs over saved frames are quick."""
        path = os.environ.get('BRIDGE_OCR_CACHE')
        if not path:
            return self.ocr(img)
        import hashlib, pickle
        if Reader._cache is None:
            Reader._cache = pickle.load(open(path, 'rb')) if os.path.exists(path) else {}
        k = hashlib.md5(img[::7, ::7].tobytes()).hexdigest()
        if k not in Reader._cache:
            Reader._cache[k] = self.ocr(img)
            if len(Reader._cache) % 25 == 0:
                pickle.dump(Reader._cache, open(path, 'wb'))
        return Reader._cache[k]

    # ---- screen classification and parsing -------------------------------------------------
    def parse(self, img):
        W = img.shape[1]
        s = W / 1920.0  # all layout numbers below are for 1920 wide
        w = [dict(b, **{k: int(b[k] / s) for k in ('x0', 'y0', 'x1', 'y1', 'cx', 'cy')}) for b in self.read(img)]
        return self.parse_words(w, img)

    # words that mark the encounter and post-fight screens (matched on the whole screen's text, lower case)
    SCI_RX = re.compile(r'scientist|researcher|research')
    CATCH_RX = re.compile(r'swap|took the|take the|takes the|joined|will join|exchang|chose to|decided to|caught|catch|ran away|fled|let it go')

    _in_battle = 0.0

    def parse_words(self, w, img):
        r = self._parse_words(w, img)
        now = time.time()
        if r['screen'] == 'battle':
            self._in_battle = now
        elif r['screen'] == 'other' and self.message(w) and (now - self._in_battle < 60 or self.battle_box(img)):
            # a fight is on and a battle message fills the screen (attack animations, "It's super effective!"): still the fight
            text = ' | '.join(b['t'] for b in w).lower()
            r = self.battle(w, text, img)
            self._in_battle = now
        elif r['screen'] != 'other':
            self._in_battle = 0.0
        return r

    @staticmethod
    def battle_box(img):
        """The battle text bar: a wide dark-grey strip along the bottom. Dialogue bubbles (scientist, save prompt) are white or narrow, so they don't match."""
        import cv2
        s = img.shape[1] / 1920.0
        strip = img[int(885 * s):int(1035 * s), int(140 * s):int(1780 * s)]
        if strip.size == 0:
            return False
        hsv = cv2.cvtColor(strip, cv2.COLOR_BGR2HSV)
        dark = (hsv[..., 2] < 95) & (hsv[..., 1] < 70)
        return float(dark.mean()) > 0.8

    def _parse_words(self, w, img):
        text = ' | '.join(b['t'] for b in w).lower()
        if 'deciding' in text or 'take turns choosing' in text or 'selecting pok' in text:
            return self.pick(w, text)
        if 'embark upon' in text or 'set out to find' in text:
            return dict(screen='lobby')  # the Lair guide's questions: a new run is starting
        if 'borrow one pok' in text:
            return self.pick(w, text)
        if re.search(r'blown out|blown away|thrown out|out of the den|swept out|forced out', text) and 'which path' not in text and 'move time' not in text:
            return dict(screen='lost')
        if 'sent to a box' in text or ('reward' in text and 'investigated the den' in text) or 'well done facing such' in text:
            return dict(screen='end', text=text[:200])
        if 'hold one item' in text or ('pok' in text and 'one item' in text):
            return self.items(w, img)
        if self.SCI_RX.search(text) and 'which path' not in text and not re.search(r'\bfight\b.*\brun\b', text):
            return dict(screen='scientist', text=self.message(w) or text[:200])
        if 'which path would you like' in text or 'move time' in text or 'movetime' in text or 'reaction' in text:
            return self.route(w, img, text)
        top = [b for b in w if b['cy'] < 150 and 560 < b['cx'] < 1360 and b['y1'] - b['y0'] > 36]
        if top and self.foe_name(top[:2]) and ('deciding' not in text) and self.hearts(img) < 3:   # hearts show on the map only
            return self.battle(w, text, img)
        if self.events(self.message(w)) and not ('deciding' in text or 'which path' in text):
            return self.battle(w, text, img)
        if 'move info' in text or ('fight' in text and 'run' in text and 'info' in text):
            return self.battle(w, text, img)
        if 'anything is fine' in text:
            return dict(screen='boss_pick', bosses=[m['id'] for t in (b['t'] for b in w if 640 < b['x0'] < 1600 and b['y0'] > 560) for m in [self.dex.species(t, self.dex.bosses)] if m])
        if 'invite others' in text:
            return dict(screen='lobby')
        labels = [b for b in w if type_of(b['t']) and b['x0'] > 255]
        if labels and self.hearts(img) > 0:  # map panning between votes: no prompt, but hearts and type labels show
            return self.route(w, img, text)
        # your own Pokémon's panel (name, Lv., HP) shows through the attack animations when no menu or foe name does
        lvs = [b for b in w if re.fullmatch(r'lv\.?\s*\d+', b['t'].lower()) and b['x0'] < 700 and b['y0'] > 800]
        hps = [b for b in w if re.fullmatch(r'\d+\s*/\s*\d+', b['t']) and b['x0'] < 700 and b['y0'] > 800]
        if lvs and hps:
            return self.battle(w, text, img)
        if re.search(r'premier\s*balls?', text) and 'use' in text:
            m = re.search(r'[x×]\s*(\d+)', text)
            return dict(screen='catch', text='premier balls', balls=int(m.group(1)) if m else None)
        if self.CATCH_RX.search(text):
            return dict(screen='catch', text=self.message(w) or text[:240])
        return dict(screen='other', text=text[:400])

    def foe_name(self, boxes):
        for b in boxes:
            if type_of(b['t']):
                continue   # a map's type label ("DRAGON" at the boss spot) is not a Pokemon name (it read as Dragonair)
            m = self.dex.species(b['t'], self.dex.rentals + self.dex.bosses)
            if m:
                return m['id']
        return None

    def pick(self, w, text):
        dx = self.dex
        out = dict(screen='pick', decider=None, players=[], picks={}, options=[])
        m = re.search(r'([\w\' -]+?) is deciding', ' '.join(b['t'] for b in w if b['cy'] < 100))
        if m:
            out['decider'] = m.group(1).strip()
        # left panel: player names, and what each has taken (or "Selecting Pokemon")
        names = sorted([b for b in w if b['x0'] < 300 and 340 < b['y0'] < 760 and re.fullmatch(r"[A-Za-z0-9_ .\-]{2,14}", b['t'])], key=lambda b: b['cy'])
        for b in names:
            out['players'].append(b['t'])
            right = [r for r in w if 340 < r['x0'] < 830 and abs(r['cy'] - b['cy']) < 38 and 'select' not in r['t'].lower()]
            if right:
                mon = dx.species(right[0]['t'])
                if mon:
                    out['picks'][b['t']] = mon['id']
        # candidate cards on the right
        for y0, y1 in ((150, 425), (430, 705), (710, 985)):
            card = [b for b in w if y0 <= b['cy'] <= y1]
            types = [b['t'].upper() for b in card if 1100 < b['x0'] < 1330 and b['t'].upper() in TYPES]
            left = sorted([b for b in card if 920 < b['x0'] < 1110 and b['t'].upper() not in TYPES], key=lambda b: b['y0'])
            movs = [dx.move(b['t']) for b in card if 1340 < b['x0'] < 1700 and b['x1'] < 1750]
            movs = [m for m in movs if m]
            pps = [b['t'] for b in card if b['x0'] > 1700 and re.fullmatch(r'\d+\s*/\s*\d+', b['t'])]
            mon = dx.species(left[0]['t'], types=types, moves=movs) if left else None
            if not mon and types and len(movs) >= 2:
                # the name and the lower moves can be hidden (the text box covers the third card): go by type and the moves that show
                best = sorted(((len(set(movs) & set(m['moves'])), m) for m in dx.rentals if set(t.upper() for t in m['types']) == set(types)), key=lambda x: -x[0])
                if best and best[0][0] >= 2 and (len(best) == 1 or best[1][0] < best[0][0]):
                    mon = best[0][1]
            if mon:
                out['options'].append(dict(id=mon['id'], name=mon['name'], ability=left[1]['t'] if len(left) > 1 else None, types=types, moves=movs, pp=[p.replace(' ', '') for p in pps]))
        return out

    def items(self, w, img):
        """The Backpacker's offer: the item names listed in the blue panel, top to bottom, and the one the cursor is on (its row has a black bar)."""
        import cv2
        s = img.shape[1] / 1920.0
        offered, cursor = [], None
        rows = sorted([b for b in w if b['x0'] > 640 and b['cy'] < 760], key=lambda b: b['cy'])
        for b in rows:
            hit = difflib.get_close_matches(norm(b['t']), [norm(n) for n in ITEM_NAMES], 1, 0.8)
            if not hit:
                continue
            name = next(n for n in ITEM_NAMES if norm(n) == hit[0])
            if name in offered:
                continue
            offered.append(name)
            # a black bar runs right of the highlighted row; the others sit on plain blue
            x0, x1 = int((b['x1'] + 40) * s), int((b['x1'] + 160) * s)
            y0, y1 = int((b['cy'] - 8) * s), int((b['cy'] + 8) * s)
            roi = img[max(0, y0):y1, x0:x1]
            if roi.size and float(cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY).mean()) < 60:
                cursor = name
        return dict(screen='items', offered=offered, cursor=cursor, hearts=self.hearts(img))

    def route(self, w, img, text):
        labels = [dict(type=type_of(b['t']), x=b['cx'], y=b['cy']) for b in w if type_of(b['t']) and b['x0'] > 255]
        labels.sort(key=lambda l: l['x'])
        out = dict(screen='route', labels=labels, hearts=self.hearts(img), party=self.party(img), choosing='which path' in text,
                   reaction=next((m.group(1) for m in [re.search(r'strong (\w+)-type reaction', text)] if m), None))
        t = re.search(r'move\s*time\s*\|?\s*(\d+):(\d+)', text)
        if t:
            out['timer'] = int(t.group(1)) * 60 + int(t.group(2))
        return out

    @staticmethod
    def party(img):
        """The four party panels on the left of the map (verified on 1280x720 map frames): per member the HP bar share (coloured part of the
        bar; the empty part is grey) and a tiny picture of the Pokemon's icon, to notice a swap. None for a panel that is not there."""
        import cv2
        s = img.shape[1] / 1280.0
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        out = []
        for i in range(4):
            top = 218 + 117 * i
            row = img[int((top + 4) * s), :int(200 * s)]
            white = row.min(axis=1) > 232
            if not white[int(2 * s):int(60 * s)].all():
                out.append(None)
                continue
            right = int(np.nonzero(white)[0].max())
            y0, y1 = int((top + 94) * s), int((top + 101) * s)
            band = hsv[y0:y1, int(93 * s):right - int(3 * s)]
            if band.size == 0:
                out.append(None)
                continue
            col = (band[..., 1] > 110) & (band[..., 2] > 110) & ((band[..., 0] < 75) | (band[..., 0] > 165))
            hp = float((col.mean(axis=0) > 0.5).mean())
            icon = img[int((top + 70) * s):int((top + 100) * s), int(24 * s):int(62 * s)]
            sig = cv2.resize(icon, (12, 12), interpolation=cv2.INTER_AREA) if icon.size else None
            out.append(dict(hp=round(hp, 2), sig=sig))
        return out

    @staticmethod
    def hearts(img):
        """Count red hearts in the top-left corner of the map screens."""
        import cv2
        s = img.shape[1] / 1920.0
        roi = img[int(25 * s):int(85 * s), 0:int(300 * s)]
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        m = (((hsv[..., 0] < 8) | (hsv[..., 0] > 172)) & (hsv[..., 1] > 150) & (hsv[..., 2] > 170)).astype(np.uint8)
        n, _, st, _ = cv2.connectedComponentsWithStats(m)
        return sum(1 for i in range(1, n) if st[i, cv2.CC_STAT_AREA] > 400 * s * s)

    MSG = [
        ('used', re.compile(r"^(?:(?P<who>[\w' -]+?)'s )?(?P<mon>[\w.' -]+?) used (?P<move>.+?)!?$")),
        ('status', re.compile(r"^(?P<mon>[\w.' -]+?) (?:was|is) (?P<s>burned|poisoned|badly poisoned|paralyzed|put to sleep|frozen|asleep)")),
        ('cured', re.compile(r"^(?:(?P<who>[\w' -]+?)'s )?(?P<mon>[\w.' -]+?)(?:'s (?:burn|paralysis|poison|freeze) (?:was healed|wore off)| woke up| thawed out| was cured of| snapped out of)")),
        ('canmax', re.compile(r"^(?P<who>[\w' -]+) can Dynamax now")),
        ('energy', re.compile(r"Dynamax Energy gathered around (?P<who>[\w' -]+?)!?$")),
        ('stat', re.compile(r"^(?:(?P<who>[\w' -]+?)'s )?(?P<mon>[\w.' -]+?)'s (?P<stat>Attack|Defense|Sp\. Atk|Sp\. Def|Speed|accuracy|evasiveness) (?P<how>.*?)(?P<dir>rose|fell)"),),
        ('fainted', re.compile(r"^(?P<mon>[\w.'’ -]+?) (?:fain(?:ted)?|was knocked out)\b")),
        ('revived', re.compile(r"^(?P<who>[\w' -]+?)'s Pok.mon recovered from fainting")),
        ('weak', re.compile(r"is weak! Throw a")),
        ('shockwave', re.compile(r"nullif|shockwave|stat changes|abilities (?:were|are)|energy.*(?:burst|surg)", re.I)),
        ('pressure', re.compile(r"exerting its pressure|is exerting")),
        ('storm', re.compile(r"storm is growing")),
    ]

    def message(self, w):
        """The battle text box at the bottom of the screen, as one line."""
        box = sorted([b for b in w if 860 < b['cy'] < 1040 and 150 < b['x0'] < 1500 and b['t'] and b['x1'] > 340
                      and not re.fullmatch(r'(?i)lv\.?\s*\d+|\d+/\d+|fight|run|info|pok.mon|dynamax', b['t'])],
                     key=lambda b: (b['cy'] // 30, b['x0']))
        return ' '.join(b['t'] for b in box).strip()

    def events(self, msg):
        out = []
        for kind, rx in self.MSG:
            m = rx.search(msg.rstrip('.').strip()) if kind not in ('used',) else rx.match(msg.strip())
            if m:
                out.append(dict(kind=kind, text=msg, **{k: v for k, v in m.groupdict().items() if v}))
        return out

    def foe_bar(self, img):
        """The boss's HP bar under its name: the coloured (green/yellow/red) share of the track, 0..1; None when no bar is on screen."""
        import cv2
        s = img.shape[1] / 1920.0
        x0, x1 = int(686 * s), int(1234 * s)
        rows = img[int(128 * s):int(131 * s) + 1, x0:x1].mean(axis=0).astype(np.uint8)
        hsv = cv2.cvtColor(rows.reshape(1, -1, 3), cv2.COLOR_BGR2HSV)[0]
        colour = (hsv[:, 1] > 150) & (hsv[:, 2] > 140) & ((hsv[:, 0] < 75) | (hsv[:, 0] > 170))
        grey = (hsv[:, 1] < 130) & (hsv[:, 2] > 45) & (hsv[:, 2] < 200)
        if colour.sum() + grey.sum() < 0.6 * len(hsv):
            return None  # no bar here (animation or another screen)
        return round(float(colour.sum()) / len(hsv), 3)

    def battle(self, w, text, img=None):
        dx = self.dex
        top = [b for b in w if b['cy'] < 150 and 560 < b['cx'] < 1360]
        msg = self.message(w)
        out = dict(screen='battle', foe=self.foe_name(top), foe_status=None, foe_hp=self.foe_bar(img) if img is not None else None,
                   me=None, level=None, hp=None, hpmax=None, moves=[], dynamax_button=False,
                   move_menu='move info' in text, cmd_menu=bool(re.search(r'\bfight\b', text) and re.search(r'\brun\b', text)),
                   max_moves=False, msg=msg, events=self.events(msg) if msg else [])
        out['dynamax_button'] = any(b['t'].strip().lower() == 'dynamax' and b['x0'] > 900 for b in w)
        st = re.search(r'\b(BURNED|PARALYZED|POISONED|ASLEEP|FROZEN|BADLY POISONED)\b', ' '.join(b['t'] for b in top).upper())
        if st:
            out['foe_status'] = {'BURNED': 'brn', 'PARALYZED': 'par', 'POISONED': 'psn', 'BADLY POISONED': 'psn', 'ASLEEP': 'slp', 'FROZEN': 'frz'}[st.group(1)]
        lv = next((b for b in w if re.fullmatch(r'lv\.?\s*\d+', b['t'].lower()) and b['x0'] < 700), None)
        if lv:
            out['level'] = int(re.sub(r'\D', '', lv['t']))
            nm = next((b for b in w if b['x1'] < lv['x0'] + 5 and abs(b['cy'] - lv['cy']) < 30 and b['x0'] < 400), None)
            if nm:
                mon = dx.species(re.sub(r"[^A-Za-z'.: -]", '', nm['t']), dx.rentals)
                out['me'] = mon['id'] if mon else None
                out['_name'] = nm['t']
        hp = next((b for b in w if re.fullmatch(r'\d+/\d+', b['t']) and b['x0'] < 700), None)
        if hp:
            out['hp'], out['hpmax'] = [int(v) for v in hp['t'].split('/')]
        if out['move_menu']:
            pps = sorted([b for b in w if b['x0'] > 1650 and re.fullmatch(r'\d+/\d+', b['t'])], key=lambda b: b['cy'])
            for p in pps:
                mv = [b for b in w if 1340 < b['x0'] < 1650 and abs(b['cy'] - p['cy']) < 32 and b['t'].lower() != 'move info']
                raw = mv[0]['t'] if mv else ''
                name = dx.move(raw) if mv else None
                cur, mx = (int(v) for v in p['t'].split('/'))
                if raw.lower().startswith('max ') or name is None and raw.lower().startswith('max'):
                    out['max_moves'] = True
                out['moves'].append(dict(name=name, shown=raw, pp=cur, max=mx))
            # the moves tell regional forms apart (Marowak / Alolan Marowak share a name)
            known = [m['name'] for m in out['moves'] if m['name']]
            if out.get('_name') and known:
                mon = dx.species(re.sub(r"[^A-Za-z'.: -]", '', out['_name']), dx.rentals, moves=known)
                out['me'] = mon['id'] if mon else out['me']
        out.pop('_name', None)
        out.pop('_name', None)
        return out


# ---- OBS ---------------------------------------------------------------------------------------
class Obs:
    def __init__(self, url, source):
        import websocket
        self.ws = websocket.create_connection(url, timeout=10)
        self.source = source
        json.loads(self.ws.recv())
        self.ws.send(json.dumps({'op': 1, 'd': {'rpcVersion': 1}}))
        self.ws.recv()

    def frame(self):
        import cv2
        i = str(uuid.uuid4())
        self.ws.send(json.dumps({'op': 6, 'd': {'requestType': 'GetSourceScreenshot', 'requestId': i, 'requestData': {
            'sourceName': self.source, 'imageFormat': 'jpg', 'imageWidth': 1920, 'imageHeight': 1080, 'imageCompressionQuality': 90}}}))
        while True:
            m = json.loads(self.ws.recv())
            if m['op'] == 7 and m['d']['requestId'] == i:
                break
        data = m['d']['responseData']['imageData'].split(',', 1)[1]
        return cv2.imdecode(np.frombuffer(base64.b64decode(data), np.uint8), cv2.IMREAD_COLOR)


# ---- state kept across frames --------------------------------------------------------------------
class State:
    """Merges single-frame readings into what the app wants: the pick-phase draft, the latest path choice and the current battle."""

    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.d = dict(updated=0, screen='other', seq=0, pick=dict(players=[], picks={}, offer=[], decider=None),
                      route=dict(labels=[], hearts=None, history=[]), battle=None, bosses=[], fight=self.new_fight(),
                      fight_no=0, encounter=None, catch=None, lost=False, party=[], swaps=[])
        self._ref, self._chg = [None] * 4, [0] * 4
        self._prev, self._enc, self._ev, self._btn = 'other', 0, getattr(self, '_ev', 0), [0, 0]
        self._npicks, self._decider = 0, None
        self._menu = False
        self._lastmsg = None
        self._fresh = True
        self._cand = (None, 0, 0.0)   # (screen, consecutive reads, time) for the screens that only follow a win
        self._fight_seen = 0.0        # last time a battle frame with a menu or battle text was read

    @staticmethod
    def new_fight():
        return dict(turn=0, log=[], foe_status=None, foe_hp=None, shockwave=False, weak=False, pressure=False,
                    dynamax=dict(can=None, energy=None, active=[], ready=None), faints=0, revives=0)

    def feed(self, r):
        with self.lock:
            d, now = self.d, time.time()
            sc = r['screen']
            entered = sc != self._prev and sc != 'other'  # first frame of a new screen (a missed read in between does not count)
            if sc != 'other':
                self._prev = sc
            # A screen that only follows a win (swap prompt, scientist, Backpacker) must be read twice in a row, and the map without its
            # "which path" prompt is ignored while a fight is on: one misread frame in a fight must never end it in the app.
            if sc in ('items', 'scientist', 'catch'):
                c, n, t = self._cand
                n = n + 1 if c == sc and now - t < 4 else 1
                self._cand = (sc, n, now)
                if n < 2:
                    d['updated'] = now
                    return
            else:
                self._cand = (None, 0, 0.0)
            if sc == 'route' and not r.get('choosing') and not r.get('timer') and now - self._fight_seen < 6:
                d['updated'] = now
                return
            if sc == 'battle' and (r.get('cmd_menu') or r.get('move_menu') or r.get('msg')):
                self._fight_seen = now
            d['screen'], d['updated'] = sc, now
            if sc == 'lost':
                d['lost'] = True
            if sc in ('items', 'scientist', 'catch'):
                self._fresh = True   # these only follow a win: the next battle frame is a new fight
                if entered:
                    self._enc += 1
                if sc == 'catch':
                    d['catch'] = dict(id=self._enc, text=r['text'], who=self.who(r['text']), balls=r.get('balls'), t=now)
                else:
                    prev = d['encounter'] if d['encounter'] and d['encounter']['id'] == self._enc else {}
                    d['encounter'] = dict(id=self._enc, kind='backpacker' if sc == 'items' else 'scientist', t=now,
                                          offer=r.get('offered', prev.get('offer', [])), cursor=r.get('cursor') if sc == 'items' else None, text=r.get('text'))
                d['seq'] += 1
                return
            if sc in ('lobby', 'boss_pick', 'route', 'items', 'scientist', 'catch') or (sc == 'pick' and r['decider']):
                self._fresh = True  # the next fight is a new one
            elif sc == 'battle' and self._fresh and r.get('foe'):
                d['fight'] = self.new_fight()
                d['fight_no'] += 1
                self._menu, self._lastmsg, self._fresh = False, None, False
            if sc in ('lobby', 'boss_pick'):
                if sc == 'boss_pick':
                    d['bosses'] = r['bosses']
                d['fight_no'], d['encounter'], d['catch'], d['lost'] = 0, None, None, False
                d['party'], d['swaps'], self._ref, self._chg = [], [], [None] * 4, [0] * 4
                if d['pick']['picks']:
                    d['pick'] = dict(players=[], picks={}, offer=[], decider=None)
                    d['route'] = dict(labels=[], hearts=None, history=[])
            elif sc == 'pick':
                p = d['pick']
                if r['players']:
                    p['players'] = r['players']
                p['picks'].update(r['picks'])
                p['decider'] = r['decider']
                if r['options']:
                    # a frame that shows fewer cards (a message box covering one) must not shrink the offer, unless somebody just picked
                    if len(r['options']) >= len(p['offer']) or len(p['picks']) != self._npicks or r['decider'] != self._decider:
                        p['offer'] = r['options']
                    self._npicks, self._decider = len(p['picks']), r['decider']
                d['seq'] += 1
            elif sc == 'route':
                rt = d['route']
                if r['hearts']:
                    rt['hearts'] = r['hearts']
                if r['choosing'] and r['labels']:
                    rt['labels'] = r['labels']
                    sig = [l['type'] for l in r['labels']]
                    if not rt['history'] or rt['history'][-1]['types'] != sig:
                        rt['history'].append(dict(types=sig, t=now))
                if r.get('party'):
                    d['party'] = [dict(hp=p['hp']) if p else None for p in r['party']]
                    for i, p in enumerate(r['party']):
                        if not p or p['sig'] is None:
                            continue
                        cur = p['sig'].astype(np.int16)
                        if self._ref[i] is None:
                            self._ref[i] = cur
                        elif float(np.abs(cur - self._ref[i]).mean()) > 18:
                            self._chg[i] += 1
                            if self._chg[i] >= 3:   # a different icon three reads in a row: that member swapped to a new Pokemon
                                self._ev += 1
                                d['swaps'].append(dict(n=self._ev, slot=i, t=now))
                                self._ref[i], self._chg[i] = cur, 0
                        else:
                            self._chg[i] = 0
                if r['reaction']:
                    rt['reaction'] = r['reaction']
                rt['choosing'], rt['t'] = bool(r['choosing'] or r.get('timer')), now
                d['seq'] += 1
            elif sc == 'battle':
                d['battle'] = dict(r, t=now)
                d['seq'] += 1
                self.fight(d['fight'], r, now)

    def fight(self, f, r, now):
        # a new turn starts each time the command menu comes back
        if r['cmd_menu'] and not self._menu:
            f['turn'] += 1
        self._menu = r['cmd_menu'] or (self._menu and not r['msg'] and not r['move_menu'])
        if r['foe_status'] != f['foe_status']:
            f['foe_status'] = r['foe_status']
        if r.get('foe_hp') is not None and not r['msg']:
            f['foe_hp'] = r['foe_hp']
        if r['cmd_menu']:
            # the Dynamax button only shows in the command menu when you may Dynamax: three agreeing frames before it counts
            self._btn = [self._btn[0] + 1, 0] if r.get('dynamax_button') else [0, self._btn[1] + 1]
            if self._btn[0] >= 3:
                f['dynamax']['ready'] = True
            elif self._btn[1] >= 3:
                f['dynamax']['ready'] = False
        if r['max_moves']:
            f['dynamax']['me_active'] = True
        elif r['move_menu']:
            f['dynamax']['me_active'] = False
        msg = r['msg']
        if msg and msg != self._lastmsg and len(msg) > 8:
            self._lastmsg = msg
            for e in r['events']:
                self._ev += 1
                e = dict(e, turn=f['turn'], n=self._ev)
                f['log'].append(e)
                k = e['kind']
                if k == 'shockwave':
                    f['shockwave'] = True
                elif k == 'weak':
                    f['weak'] = True
                elif k == 'pressure':
                    f['pressure'] = True
                elif k == 'canmax':
                    f['dynamax']['can'] = e.get('who')
                elif k == 'energy':
                    f['dynamax']['energy'] = e.get('who')
                elif k == 'fainted':
                    f['faints'] += 1
                elif k == 'revived':
                    f['revives'] += 1
                elif k == 'used' and e.get('move', '').lower().startswith('max ') and e.get('who'):
                    if e['who'] not in f['dynamax']['active']:
                        f['dynamax']['active'].append(e['who'])
            f['log'] = f['log'][-200:]

    def who(self, text):
        """The player named in a post-fight line (from the names read on the draft screen), if any."""
        t = text.lower()
        for p in self.d['pick']['players']:
            if p and p.lower() in t:
                return p
        return None

    extra = None

    def snapshot(self):
        with self.lock:
            d = json.loads(json.dumps(self.d))
        if self.extra:
            d['map'] = self.extra()
        return d


class Unknown:
    """Saves a frame (and what was read on it) whenever a screen the bridge does not recognise shows up, so it can be taught later.
    Keeps the newest `limit` frames (older ones are deleted, so a long session never stops saving), skips frames with no text and the
    Switch home / title screens, which are noise."""
    NOISE = re.compile(r'nintendo|online|options|continue|who.s using|press|capture|\d+:\d+\s*[ap]m')

    def __init__(self, folder, limit=150):
        self.folder, self.limit, self.last = folder, limit, None
        if folder:
            os.makedirs(folder, exist_ok=True)

    def save(self, img, r):
        import cv2, hashlib
        text = r.get('text', '')
        if not self.folder or len(text.strip()) < 3 or self.NOISE.search(text.lower()):
            return
        key = hashlib.md5(re.sub(r'\W+', '', text).encode()).hexdigest()[:10]
        if key == self.last:
            return
        self.last = key
        base = os.path.join(self.folder, time.strftime('%H%M%S') + '_' + key)
        cv2.imwrite(base + '.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        open(base + '.txt', 'w', encoding='utf-8').write(text)
        shots = sorted(f for f in os.listdir(self.folder) if f.endswith('.jpg'))
        for old in shots[:-self.limit]:
            for ext in ('.jpg', '.txt'):
                try:
                    os.remove(os.path.join(self.folder, old[:-4] + ext))
                except OSError:
                    pass


def prune_runs(folder, keep=10, current=None):
    """Delete all but the newest `keep` run_* folders of map frames (about 25 MB each; only the newest is ever read again: by the
    console's map, Save diagnostics and tools/check_lairmap.py). `current` is never deleted. Returns how many went."""
    if not keep or keep < 1 or not folder or not os.path.isdir(folder):
        return 0
    import shutil
    runs = sorted((d for d in glob.glob(os.path.join(folder, 'run_*')) if os.path.isdir(d)), key=os.path.getmtime)
    gone = 0
    for d in runs[:-keep]:
        if current and os.path.normcase(os.path.abspath(d)) == os.path.normcase(os.path.abspath(current)):
            continue
        shutil.rmtree(d, ignore_errors=True)
        gone += not os.path.exists(d)
    return gone


def serve(state, host, port):
    class H(BaseHTTPRequestHandler):
        def _send(self, code, body):
            b = json.dumps(body).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Access-Control-Allow-Private-Network', 'true')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_OPTIONS(self):
            self._send(204, {})

        def do_GET(self):
            if self.path.startswith('/state'):
                self._send(200, state.snapshot())
            elif self.path.startswith('/label'):
                from urllib.parse import urlparse, parse_qs
                q = parse_qs(urlparse(self.path).query)
                try:
                    ok = bool(getattr(state, 'label', None) and state.label(int(q['f'][0]), int(q['k'][0]), q['name'][0]))
                except Exception:
                    ok = False
                self._send(200, {'ok': ok})
            elif self.path.startswith('/pending'):
                self._pending()
            elif self.path.startswith('/pname'):
                from urllib.parse import urlparse, parse_qs
                q = parse_qs(urlparse(self.path).query)
                try:
                    ok = bool(getattr(state, 'name_pending', None) and state.name_pending(q['f'][0], q['name'][0]))
                except Exception:
                    ok = False
                self._send(200, {'ok': ok})
            elif self.path.startswith('/reset'):
                state.reset()
                self._send(200, {'ok': True})
            else:
                self._send(200, {'ok': True, 'bridge': 'dynamax'})

        def _pending(self):
            """A page to name the silhouettes saved from your runs, outside a run: type the species, press Save, and the bridge keeps it."""
            import html
            items = getattr(state, 'pending', lambda: [])()
            names = getattr(state, 'names', [])
            rows = ''.join(
                '<div class=c><img src="data:image/png;base64,%s"><div>%s</div><input list=sp placeholder="species" onkeydown="if(event.key==\'Enter\')go(this)" data-f="%s"><button onclick="go(this.previousSibling)">Save</button></div>'
                % (b64, html.escape(label), html.escape(f)) for f, label, b64 in items)
            page = ('<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>Name silhouettes</title>'
                    '<style>body{font:15px system-ui;background:#111;color:#eee;margin:12px}.c{display:inline-block;margin:6px;padding:8px;background:#222;border-radius:8px;text-align:center}'
                    'img{width:150px;height:150px;image-rendering:pixelated;display:block}input{width:130px}</style>'
                    '<h3>Name the silhouettes (%d waiting)</h3><p>Type the Pokemon you recognise and press Save; leave the ones you cannot tell. The label is the spot\'s type.</p>%s'
                    '<datalist id=sp>%s</datalist><script>async function go(i){const n=i.value.trim();if(!n)return;const r=await (await fetch("/pname?f="+encodeURIComponent(i.dataset.f)+"&name="+encodeURIComponent(n))).json();if(r.ok)i.parentNode.remove();else i.style.outline="2px solid red"}</script>'
                    % (len(items), rows or '<p>Nothing waiting. Play a run (the map scroll saves its spots here).</p>', ''.join('<option value="%s">' % html.escape(n) for n in names)))
            b = page.encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def log_message(self, *a):
            pass
    ThreadingHTTPServer((host, port), H).serve_forever()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--obs', default='ws://127.0.0.1:4455')
    ap.add_argument('--source', default='Switch Capture Card')
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--interval', type=float, default=0.25, help='seconds between screen grabs outside the map (the reader skips frames that look unchanged, so a short gap costs little)')
    ap.add_argument('--frames', help='folder of screenshots to read instead of OBS (for testing)')
    ap.add_argument('--data', default=DATA)
    ap.add_argument('--map-frames', default=os.path.join(HERE, 'map_frames'), help='folder where frames of the map screen are saved, one subfolder per run (as fast as capture allows for the opening scroll, up to 400 a run; empty = off)')
    ap.add_argument('--keep-runs', type=int, default=10, help='map-frame run folders to keep; older ones are deleted when a new run starts (0 = keep all)')
    ap.add_argument('--unknown', default=os.path.join(HERE, 'unknown_frames'), help='folder where frames of unrecognised screens are saved (empty = off)')
    a = ap.parse_args()
    import cv2
    reader, state = Reader(Dex(a.data)), State()
    if a.frames:
        for f in sorted(glob.glob(os.path.join(a.frames, '*.jpg')) + glob.glob(os.path.join(a.frames, '*.png'))):
            r = reader.parse(cv2.imread(f))
            state.feed(r)
            print(os.path.basename(f), json.dumps(r, ensure_ascii=False, default=lambda o: '<img>')[:260])
        if os.environ.get('BRIDGE_OCR_CACHE') and Reader._cache is not None:
            import pickle
            pickle.dump(Reader._cache, open(os.environ['BRIDGE_OCR_CACHE'], 'wb'))
        print(json.dumps(state.snapshot(), indent=1, ensure_ascii=False))
        return
    unknown = Unknown(a.unknown)
    mapsave = {'dir': a.map_frames, 'n': 0, 't': 0.0, 't0': 0.0, 'run': None}
    from maptrack import MapTracker
    import lairmap, spots
    try:
        spots.migrate()
    except Exception as e:
        print('moving learnt silhouettes:', e)
    lib = spots.Library(os.path.join(HERE, 'silhouettes'))
    tracker = MapTracker()
    stitch = lairmap.Stitcher()
    lair = {'res': None, 'busy': False}
    odo = lairmap.Odometer()
    # the opening scroll: every frame is followed cheaply by the odometer (any capture speed); only a keyframe per ~100 px goes to the
    # stitcher, and only frames that moved are saved. While it runs nothing else is read (SCROLL['moving'] tells the console too).
    scr = dict(fast=False, key_y=None, save_y=None, save_t=0.0, post=0, reset_done=True, t0=0.0)
    write_q = queue.Queue()

    def writer():
        while True:
            path, im = write_q.get()
            try:
                cv2.imwrite(path, im, [cv2.IMWRITE_JPEG_QUALITY, 75])
            except Exception as e:
                print('could not save frame:', e)
    threading.Thread(target=writer, daemon=True).start()

    def reread(run_dir):
        """The live stitch failed or missed links (the reader was busy and skipped too much of the scroll): stitch again from the
        frames saved to the run's folder, with no hurry, and keep that read if it is better."""
        try:
            files = sorted(f for f in os.listdir(run_dir) if f[:3].isdigit() and f.endswith('.jpg'))
            # the saved frames go through the same odometer + keyframes as the live read (a slow PC's frames are far apart, which it
            # follows); if that left a gap, the plain frame-by-frame stitch of every saved frame is the second try
            st2 = lairmap.stitch_frames(cv2.imread(os.path.join(run_dir, f)) for f in files)
            if st2.breaks or len(st2.kept) < 8:
                st2 = lairmap.Stitcher()
                for f in files:
                    im = cv2.imread(os.path.join(run_dir, f))
                    if im is not None and not st2.add(im):
                        break
                st2.leave()
            st2.reread = True
            res2 = lairmap.read(st2, lib)
            good = lambda r: bool(r and r.get('ok')) and all(all(l for l in row) for row in r['links']) and lairmap.cross_ok(r)
            if res2.get('ok') and (good(res2) or not (lair['res'] or {}).get('ok')):
                stitch.__dict__.update(st2.__dict__)      # silhouette crops etc. follow the better read
                stitch.__dict__.pop('reread', None)
                try:            # the silhouettes come from the better read too (the live one cut 3C in half in run 9)
                    tag = os.path.basename(run_dir)
                    for fn in os.listdir(pend_dir) if os.path.isdir(pend_dir) else []:
                        if fn.startswith(tag + '_'):
                            os.remove(os.path.join(pend_dir, fn))
                except OSError as e:
                    print('pending silhouettes:', e)
                save_pending(run_dir)
                lair['res'] = res2
                print('lair map (from saved frames):', 'links %s' % res2['links'])
                json.dump({k: v for k, v in res2.items() if k != 'scores'}, open(os.path.join(run_dir, 'lair.json'), 'w'), default=int)
                pic = st2.picture()
                if pic is not None:
                    cv2.imwrite(os.path.join(run_dir, 'lair_map.jpg'), pic, [cv2.IMWRITE_JPEG_QUALITY, 80])
            else:
                print('lair map: saved frames did not read either (%s)' % res2.get('why'))
        except Exception as e:
            print('lair reread error:', e)

    def read_lair(run_dir):
        try:
            res = lairmap.read(stitch, lib)
            lair['res'] = res
            clean = res.get('ok') and getattr(stitch, 'breaks', 1) == 0 and all(all(l for l in row) for row in res['links']) and lairmap.cross_ok(res)
            if run_dir and not clean:
                # read again from every saved frame (it took 55 s on a busy PC in run 10, so only when the live read had gaps): the live stitch skips frames when the PC is busy (run 9 lost 3C
                # to a seam and the 1A->2A line); the console waits for this second read before it advises a path
                threading.Timer(0.3, reread, args=(run_dir,)).start()
            if res.get('ok'):
                save_pending(run_dir)
            print('lair map:', 'links %s, crossroads %d, encounters %d' % (res['links'], len(res['cross']), len(res['events'])) if res.get('ok') else 'not read (%s)' % res.get('why'))
            if run_dir:
                pic = stitch.picture()
                if pic is not None:
                    cv2.imwrite(os.path.join(run_dir, 'lair_map.jpg'), pic, [cv2.IMWRITE_JPEG_QUALITY, 80])
                json.dump({k: v for k, v in res.items() if k != 'scores'}, open(os.path.join(run_dir, 'lair.json'), 'w'), default=int)
        except Exception as e:
            print('lair read error:', e)
        lair['busy'] = False

    pend_dir = os.path.join(spots.LOCAL_SIL, '_pending')

    def save_pending(run_dir):
        """Keep every spot's silhouette from this scroll so it can be named later (the page at /pending), run or no run."""
        try:
            os.makedirs(pend_dir, exist_ok=True)
            tag = os.path.basename(run_dir or time.strftime('run_%H%M%S'))
            types = spot_types()
            for (f, k), c in getattr(stitch, 'spot_crops', {}).items():
                path = os.path.join(pend_dir, '%s_%d%s_%s.png' % (tag, f + 1, 'ABCD'[k], (types.get((f, k)) or 'x').lower()))
                if not os.path.exists(path):
                    cv2.imwrite(path, spots._to_png(c))
        except Exception as e:
            print('could not save silhouettes:', e)

    def pending():
        out = []
        if os.path.isdir(pend_dir):
            for fn in sorted(os.listdir(pend_dir)):
                if fn.endswith('.png'):
                    out.append((fn, fn[:-4], base64.b64encode(open(os.path.join(pend_dir, fn), 'rb').read()).decode()))
        return out

    def name_pending(fn, name):
        fn = os.path.basename(fn)
        path = os.path.join(pend_dir, fn)
        p = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
        if p is None or p.shape != (spots.SIZE, spots.SIZE):
            return False
        label = fn[:-4].rsplit('_', 1)[-1]
        ok = lib.add(name, spots._from_png(p), None if label == 'x' else label)
        if ok:
            os.remove(path)
            print('silhouette saved: %s (from %s)' % (name, fn))
        return ok
    state.pending, state.name_pending = pending, name_pending
    state.names = sorted({m['name'] for m in reader.dex.rentals + reader.dex.bosses}) if hasattr(reader, 'dex') else []

    lair_q = queue.Queue()

    def lair_worker():
        """Stitches the opening scroll frame by frame (about 0.1 s each) away from the capture loop, so no frame is skipped."""
        run_dir, n = None, 0
        while True:
            kind, v = lair_q.get()
            try:
                if kind == 'reset':
                    stitch.reset(); lair['res'] = None; run_dir, n = v, 0   # a new run's scroll: start the picture again
                    scr['reset_done'] = True
                elif kind == 'key' and not stitch.done:
                    stitch.add_key(*v); n += 1
                    if stitch.done:
                        print('lair map: scroll captured (%d keyframes), reading...' % len(stitch.kept))
                        read_lair(run_dir)
                elif kind == 'finish' and not stitch.done:
                    run_dir = run_dir or v
                    stitch.leave()
                    if stitch.done:
                        print('lair map: scroll over, reading %d keyframes...' % len(stitch.kept))
                        read_lair(run_dir)
                    else:
                        print('lair map: too few keyframes (%d), reading the saved frames' % n); n = 0
                        if run_dir:
                            threading.Timer(0.3, reread, args=(run_dir,)).start()
                elif kind == 'frame' and not stitch.done:
                    stitch.add(v); n += 1
                    if stitch.done:
                        print('lair map: scroll captured (%d frames), reading...' % len(stitch.kept))
                        read_lair(run_dir)
                elif kind == 'leave' and not stitch.done:
                    run_dir = run_dir or v
                    stitch.leave()
                    if stitch.done:
                        print('lair map: map left, reading %d frames...' % len(stitch.kept))
                        read_lair(run_dir)
                    elif n:
                        print('lair map: too few frames (%d), will try again' % n); n = 0
            except Exception as e:
                import traceback; traceback.print_exc()
                print('lair error:', e)

    threading.Thread(target=lair_worker, daemon=True).start()

    ev_q = queue.Queue(maxsize=8)

    def event_worker():
        """Looks for scientist / backpacker / berries icons (about 0.25 s a frame) away from the capture loop: done inline it cut the capture
        rate to ~2 frames a second, and the opening scroll then skipped whole rows (the 2026-12-09 17:41 run, rows [2, 2, 1])."""
        while True:
            img, oy, epoch = ev_q.get()
            try:
                tracker.add_events(img, oy, epoch)
            except Exception as e:
                print('event read error:', e)
    threading.Thread(target=event_worker, daemon=True).start()

    def spot_types():
        rows = tracker.snapshot().get('rows', [])
        return {(f, k): c['type'] for f, r in enumerate(rows[:3]) for k, c in enumerate(r)}

    def guesses(res):
        """For every fight spot: the best few library species that have the spot's type (the label read off the map)."""
        types = spot_types()
        out = [[None] * n for n in (2, 4, 4)]
        for (f, k), sc in (res.get('scores') or {}).items():
            out[f][k] = [dict(name=n, score=s_) for n, s_ in lib.match(sc, types.get((f, k)))]
        return out

    def snap():
        d = tracker.snapshot()
        if lair['res'] and lair['res'].get('ok'):
            d['lair'] = {k: lair['res'].get(k) for k in ('links', 'cross', 'events')}
            d['lair']['spots'] = guesses(lair['res'])
        return d
    state.extra = snap

    def label(f, k, name):
        """The page says which Pokemon stands at spot (f, k): keep that spot's silhouette under the name and match again.
        Only with a good read of this run's map: the pictures belong to that read, and without one there is nothing of this run to keep."""
        if not (lair['res'] and lair['res'].get('ok')):
            print('silhouette not saved: %s (spot %d%s): this run\'s map was not read' % (name, f + 1, 'ABCD'[k]))
            return False
        c = getattr(stitch, 'spot_crops', {}).get((f, k))
        if c is None or not lib.add(name, c, spot_types().get((f, k))):
            if lib.refused:
                print('silhouette not saved: %s (spot %d%s): %s' % (name, f + 1, 'ABCD'[k], lib.refused))
            return False
        print('silhouette saved: %s (spot %d%s)' % (name, f + 1, 'ABCD'[k]))
        v = getattr(stitch, 'view_crops', {}).get((f, k))
        n0 = sum(len(x) for x in lib.items.values())
        if v is not None and lib.add(name, v, spot_types().get((f, k))) and sum(len(x) for x in lib.items.values()) > n0:
            # the clearer combined picture too (lib.add skips it when it is a near-copy of one the species has)
            print('silhouette saved: %s (spot %d%s, its clear views combined)' % (name, f + 1, 'ABCD'[k]))
        rescore()
        return True
    state.label = label

    def spot_scores(key):
        """One spot's library scores: its scroll picture and its combined clear views, each species at its better score."""
        c = getattr(stitch, 'spot_crops', {}).get(key)
        v = getattr(stitch, 'view_crops', {}).get(key)
        return spots.merge_scores(lib.scores(c) if c is not None else [], lib.scores(v) if v is not None else [])

    def rescore(keys=None):
        """Match the spots again (the library grew, or a spot has a clearer picture): the route and the guesses follow at once."""
        res = lair['res']
        if not (res and res.get('ok')):
            return
        sc = dict(res.get('scores') or {})
        for key in (keys if keys is not None else getattr(stitch, 'spot_crops', {}).keys()):
            sc[key] = spot_scores(key)
        res['scores'] = sc

    def set_views(views, spots_xy):
        """The console combined each spot's clear views ({(f, k): picture}) for the read whose spots are spots_xy: match those spots
        again with them. Ignored when that read is no longer the current one (a new run, or the second read moved the spots)."""
        res = lair['res']
        if not (res and res.get('ok')) or [list(x) for x in res.get('spots_xy') or [] if x[0] < 3] != [list(x) for x in spots_xy]:
            return False
        types = spot_types()
        top = lambda key: (lib.match((res.get('scores') or {}).get(key) or [], types.get(key), top=1) or [(None, 0)])[0]
        before = {key: top(key) for key in views}
        vc = dict(getattr(stitch, 'view_crops', {}))
        vc.update(views)
        stitch.view_crops = vc
        rescore(list(views))
        for key in sorted(views):
            (n0, s0), (n1, s1) = before[key], top(key)
            if n1 != n0 or abs(s1 - s0) >= 0.05:
                print('spot %d%s, clearer views: %s %.2f (was %s %.2f)' % (key[0] + 1, 'ABCD'[key[1]], n1, s1, n0, s0))
        return True
    state.set_views = set_views

    def spot_pictures():
        """For the run's end: every fight spot of this run's read, {(f, k): dict(pic, type, guesses)} with the clearest picture
        (combined clear views, else the scroll's) and the library's best few that can have the spot's type. {} without a read."""
        res = lair['res']
        if not (res and res.get('ok')):
            return {}
        types = spot_types()
        out = {}
        for key, c in getattr(stitch, 'spot_crops', {}).items():
            v = getattr(stitch, 'view_crops', {}).get(key)
            sc = (res.get('scores') or {}).get(key) or spot_scores(key)
            out[key] = dict(pic=v if v is not None else c, type=types.get(key),
                            guesses=[dict(name=n, score=s_) for n, s_ in lib.match(sc, types.get(key))])
        return out
    state.spot_pictures = spot_pictures
    state.lib = lib     # the console moves a silhouette when a foe's form turns out wrong (it reloads this)

    def new_run():
        """The console saw a new run start (or you pressed New run): forget the last lair; the next map frame starts a new read."""
        tracker.reset()
        lair['res'] = None
        stitch.spot_crops = {}      # the last run's pictures: if this run's scroll is missed they must not be saved under its foes
        stitch.view_crops = {}
        mapsave['run'] = None
    state.new_run = new_run
    threading.Thread(target=serve, args=(state, a.host, a.port), daemon=True).start()
    print(f'Reading {a.source} from OBS; state at http://{a.host}:{a.port}/state  (Ctrl+C to stop)')
    slot = {'job': None}
    cv = threading.Condition()

    def worker():
        """Reads the text on screen (about 0.3 s a frame) while the capture loop keeps up with the map scrolling."""
        last = None
        while True:
            with cv:
                while slot['job'] is None:
                    cv.wait()
                img, oy, epoch = slot['job']
                slot['job'] = None
            try:
                r = reader.parse(img)
                state.feed(r)
                if r['screen'] == 'other':
                    unknown.save(img, r)
                if r['screen'] == 'route' and r['labels']:
                    tracker.add_labels(r['labels'], oy, epoch)
                    tracker.add_group_labels(r['labels'])
                if r['screen'] in ('lobby', 'boss_pick', 'pick'):
                    if r['screen'] != 'pick':
                        tracker.reset()
                    mapsave['run'] = None  # the next map belongs to a new run
                if r['screen'] != last:
                    print(time.strftime('%H:%M:%S'), r['screen'])
                    last = r['screen']
            except Exception as e:
                print('read error:', e)
    threading.Thread(target=worker, daemon=True).start()
    def prune_bg(current=None):
        try:
            gone = prune_runs(mapsave['dir'], a.keep_runs, current=current)
            if gone:
                print('deleted %d old map-frame runs (keeping the newest %d)' % (gone, a.keep_runs))
        except Exception as e:
            print('old map frames:', e)
    if mapsave['dir']:
        prune_bg()      # at start-up, before any capture
    obs, n, on_map_prev = None, 0, False
    sig = {'v': None, 't': 0.0}
    while True:
        try:
            obs = obs or Obs(a.obs, a.source)
            img = obs.frame()
            n += 1
            on_map = Reader.hearts(img) >= 3
            fast = False
            if on_map and mapsave['dir']:
                now = time.time()
                if mapsave['run'] is None:  # first map frame of a new run: its own folder, so runs never mix
                    mapsave['run'] = os.path.join(mapsave['dir'], time.strftime('run_%H%M%S'))
                    os.makedirs(mapsave['run'], exist_ok=True)
                    # old runs go later, off this loop: deleting 21 of them here froze capture for ~2 s at the start of the scroll
                    # (run_154618 lost rows 1-2 and read 'rows [4, 1]'). The scroll is over in at most 14 s.
                    t = threading.Timer(20.0, prune_bg, args=(mapsave['run'],))
                    t.daemon = True
                    t.start()
                    mapsave['n'], mapsave['t0'] = 0, now
                    odo.reset()
                    scr.update(fast=True, key_y=None, save_y=None, save_t=0.0, post=0, reset_done=False, t0=now)
                    lair_q.put(('reset', mapsave['run']))
                # stitch.done is the LAST run's until the worker has handled this run's 'reset': it must not end the scroll before that
                if scr['fast'] and stitch.done and scr['reset_done']:
                    scr['fast'] = False; SCROLL['moving'] = False
                fast = scr['fast'] and (not stitch.done or not scr['reset_done'])
                if fast:
                    # follow the scroll (~5-10 ms a frame), keep a keyframe per ~100 px, save a frame per ~12 px: independent of how many
                    # frames per second this PC manages. The reader, the event worker and the tracker stay idle until the scroll is over.
                    ok = odo.update(img, now)
                    SCROLL['moving'] = odo.moving(now)
                    if mapsave['n'] < 400 and (scr['save_y'] is None or abs(odo.y - scr['save_y']) >= 12 or now - scr['save_t'] >= 1.0 or not ok):
                        scr['save_y'], scr['save_t'] = odo.y, now; mapsave['n'] += 1
                        write_q.put((os.path.join(mapsave['run'], '%03d.jpg' % mapsave['n']), cv2.resize(img, (1280, 720))))
                    fin = odo.finished(now) or now - scr['t0'] > 14.0     # the odometer lost the scroll: read what there is
                    if scr['key_y'] is None or abs(odo.y - scr['key_y']) >= 100 or not ok or (fin and abs(odo.y - scr['key_y']) >= 20):
                        scr['key_y'] = odo.y
                        lair_q.put(('key', (cv2.resize(img, (960, 540), interpolation=cv2.INTER_AREA), odo.y if ok else None, odo.epoch)))
                    if fin:
                        scr['fast'] = False; SCROLL['moving'] = False
                        lair_q.put(('finish', mapsave['run']))
                elif scr['fast'] is False and scr['post'] < 25 and mapsave['n'] < 400 and now - mapsave['t'] >= 1.0:
                    # the scroll is over: the map stands still while you choose, a frame a second is plenty (25 of them: the scroll's own
                    # frames are what a diagnostics zip needs, and what the reread stitches)
                    mapsave['t'] = now; mapsave['n'] += 1; scr['post'] += 1
                    write_q.put((os.path.join(mapsave['run'], '%03d.jpg' % mapsave['n']), cv2.resize(img, (1280, 720))))
            was_map, on_map_prev = on_map_prev, on_map
            if on_map:
                if not mapsave['dir'] and not stitch.done and lair_q.qsize() < 2:   # no odometer without saved frames: as before, skip frames rather than fall behind
                    lair_q.put(('frame', cv2.resize(img, (960, 540), interpolation=cv2.INTER_AREA)))
                if fast:
                    oy, epoch = tracker.oy, tracker.epoch
                else:
                    oy, epoch = tracker.track(img)
                    if n % 2 == 0 and not ev_q.full():
                        ev_q.put_nowait((img, oy, epoch))
            else:
                tracker.lost()
                if was_map and not stitch.done:
                    scr['fast'] = False; SCROLL['moving'] = False
                    lair_q.put(('leave', mapsave['run']))
                oy, epoch = 0.0, -1
            # Frames are grabbed fast but kept only in memory (one waiting slot: the newest). A frame that looks the same as the last one
            # read is skipped unless 1.5 s have passed, so a static menu costs no OCR and a changing battle text box is read as often as the reader can.
            now2 = time.time()
            sm = cv2.resize(img, (128, 72), interpolation=cv2.INTER_AREA).astype(np.int16)
            moved = sig['v'] is None or float(np.abs(sm - sig['v']).mean()) > 1.0 or now2 - sig['t'] > 1.5
            with cv:
                if slot['job'] is None and not fast and (n % 4 == 0 if on_map else moved):
                    slot['job'] = (img, oy, epoch)
                    sig['v'], sig['t'] = sm, now2
                    cv.notify()
            time.sleep(0.004 if fast else 0.02 if on_map else a.interval)
        except KeyboardInterrupt:
            return
        except Exception as e:  # OBS closed or restarted: keep trying
            print('waiting for OBS:', e)
            obs = None
            time.sleep(3)


if __name__ == '__main__':
    main()
