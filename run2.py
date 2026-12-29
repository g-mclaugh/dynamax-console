#!/usr/bin/env python3
"""
Dynamax Adventures console (Pokemon Sword/Shield): a live advisor that watches your game and tells you what to pick, where to go
and what to use.

Watches the Switch through the OBS Virtual Camera at full frame rate, tells every screen apart from fixed spots of its layout
(about a millisecond a frame), reads only the small parts that changed (move names, PP, foe, your Pokemon, the draft cards...)
and pushes every change to the console page at once. The map (stitching the opening scroll, lines, labels) comes from bridge/,
which is fed only the frames it needs.

    python run2.py                 # OBS: Controls > Start Virtual Camera first
    python run2.py --cam 2         # pick the camera index if the first one found is not OBS
    python run2.py --record        # also save frames of the run to recordings/ (to report a problem)
    python run2.py --replay recordings\\20261210_140652 --fps 5     # play a recording instead of the camera

    Console:  http://localhost:8766/          (phone on the same Wi-Fi: http://<this PC>:8766/)
"""
import argparse, difflib, glob, json, mimetypes, os, queue, re, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
mimetypes.add_type('image/webp', '.webp')
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, 'web')
CORE = os.path.join(HERE, 'core')   # the advice logic and data (shared with the site): logic.js, data.json, dist/advisor.js
CONTROL = os.path.join(HERE, 'control.json')
RUNFILE = os.path.join(HERE, 'run_state.json')   # the run so far, so a restart (capture card crash) carries on where it was
sys.path.insert(0, os.path.join(HERE, 'v2'))
import screens as S  # noqa: E402
import reading as R  # noqa: E402
import glow as G  # noqa: E402
import exporter  # noqa: E402
import progress as progress_mod  # noqa: E402
import labels as labels_mod  # noqa: E402
import caught as caught_mod  # noqa: E402
import gender as gender_mod  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument('--bridge-dir', default=os.path.join(HERE, 'bridge') if os.path.isdir(os.path.join(HERE, 'bridge')) else os.path.join(HERE, '..', 'screen_bridge'))
ap.add_argument('--web-port', type=int, default=8766)
ap.add_argument('--web-host', default='0.0.0.0', help='0.0.0.0 lets your phone open the control page; 127.0.0.1 keeps it on this PC')
ap.add_argument('--cam', type=int, help='camera index of the OBS Virtual Camera (found by itself if left out)')
ap.add_argument('--obs-shots', action='store_true', help='use OBS screenshots over obs-websocket instead of the Virtual Camera')
ap.add_argument('--obs', default='ws://127.0.0.1:4455')
ap.add_argument('--source', default='Switch Capture Card')
ap.add_argument('--replay', help='folder of frames (record.py) to play instead of the camera')
ap.add_argument('--fps', type=float, default=2.0, help='replay speed in frames a second (record.py keeps one frame every 0.5 s)')
ap.add_argument('--record', action='store_true', help='also save a frame when the screen changed, every 0.2 s in fights and 0.5 s elsewhere (recordings/<time>/)')
ap.add_argument('--resume', nargs='?', const=True, help='with --record: carry on in an earlier recording folder (the newest if no name is given)')
ap.add_argument('--room', help='share this console\'s reads with a Dynamax room: the console code (ABCDE-WXYZ2345) from the console that started it, or --room-new')
ap.add_argument('--room-new', action='store_true', help='start a new room and print its code')
ap.add_argument('--room-slot', type=int, default=0, choices=range(4), help='which player you are in the room, 0-3 (each player of the party uses their own)')
ap.add_argument('--room-url', default='https://pokeutilities.com', help='where the rooms service is')
ap.add_argument('--no-bridge', action='store_true', help='do not start the map reader (screen bridge)')
ap.add_argument('--log', default=os.path.join(HERE, 'diag'), help='folder for the event log and saved frames (empty = off)')
A = ap.parse_args()

BRIDGE_DIR = os.path.abspath(A.bridge_dir)
sys.path.insert(0, BRIDGE_DIR)
import bridge  # noqa: E402
import spots  # noqa: E402
SHIPPED_SIL = os.path.join(BRIDGE_DIR, 'silhouettes')    # the library the repo ships (read only)
LOCAL_SIL = spots.LOCAL_SIL                                # what this PC learns (local/, never committed)
try:
    spots.migrate(SHIPPED_SIL)
    spots.prune_local(SHIPPED_SIL)
except Exception as _e:
    print('moving learnt silhouettes:', _e)

DATA = os.path.join(CORE, 'data.json')
VERSION = '1.0'
# where players send their silhouettes (Export new silhouettes on the console): a new issue with the zip attached
REPO_URL = 'https://github.com/g-mclaugh/dynamax-console'
ISSUE_URL = REPO_URL + '/issues/new?template=silhouettes.yml'
DEX = bridge.Dex(DATA)
GENDERS = gender_mod.Genders(WEB)
FORM_STEM = {'026-a': '0026-1', '028-a': '0028-1', '051-a': '0051-1', '053-a': '0053-1', '105-a': '0105-1', '110-g': '0110-1', '122-g': '0122-1', '264-g': '0264-1', '618-g': '0618-1', '745-m': '0745-1', '550-b': '0550-1', '423-e': '0423-1'}   # sprite sheet names of regional forms (same table as control.html FORM_SPRITE)
NAME_OF = {m['id']: m['name'] for m in DEX.rentals + DEX.bosses}
# names as the silhouette library stores them: the form in front ("Galarian Stunfisk"), so forms are told apart
FULL_NAME = {m['id']: ((m.get('form') or '') + ' ' + m['name']).strip() for m in DEX.rentals + DEX.bosses}


NAME_TYPES = {}
for _m in DEX.rentals + DEX.bosses:
    for _n in (FULL_NAME[_m['id']], _m['name']):
        NAME_TYPES.setdefault(_n.lower(), set()).update(t.lower() for t in _m.get('types') or [])


def type_fit(g, typ):
    """A spot's guesses without the Pokemon that cannot stand there: the spot's type (read off the map) must be one of theirs.
    Names the dex does not know are kept."""
    if not typ:
        return list(g or [])
    typ = str(typ).lower()
    return [x for x in (g or []) if not NAME_TYPES.get(str(x.get('name', '')).lower()) or typ in NAME_TYPES[str(x.get('name', '')).lower()]]


_COVER = dict(key=None, val={})


def library_cover():
    """{type: True} for every type whose rentals all have at least one silhouette in the library."""
    st = BSTATE['state']
    lib = getattr(st, 'lib', None)
    if lib is None:
        return {}
    key = (len(lib.items), sum(len(v) for v in lib.items.values()))
    if _COVER['key'] != key:
        have = {k.lower() for k in lib.items}
        miss = {}
        for m in DEX.rentals:
            ok = FULL_NAME[m['id']].lower() in have or m['name'].lower() in have
            for t in m.get('types') or []:
                miss.setdefault(t.lower(), False)
                if not ok:
                    miss[t.lower()] = True
        _COVER.update(key=key, val={t: not bad for t, bad in miss.items()})
    return _COVER['val']


def library_depth():
    """{species name, lower case: how many silhouettes the library holds of it} (training mode: 3 are enough)."""
    lib = getattr(BSTATE['state'], 'lib', None)
    return {k.lower(): len(v) for k, v in lib.items.items()} if lib is not None else {}


def _type_lists():
    """Datalists of rental names by type, and a script that gives each silhouette's box the list of its spot's type."""
    import html
    by = {}
    for m in DEX.rentals:
        for t in m.get('types') or []:
            by.setdefault(t.lower(), set()).add(FULL_NAME[m['id']])
    dl = ''.join('<datalist id="sp_%s">%s</datalist>' % (t, ''.join('<option value="%s">' % html.escape(n) for n in sorted(v))) for t, v in by.items())
    js = ('<script>for(const i of document.querySelectorAll("input[data-f]")){const t=i.dataset.f.replace(/\\.png$/,"").split("_").pop().toLowerCase();'
          'if(document.getElementById("sp_"+t)){i.setAttribute("list","sp_"+t);i.placeholder=t+" Pokémon"}}</script>')
    return dl + js


TYPE_LISTS = _type_lists()
KIND_TO_SCREEN = dict(move_menu='battle', cmd_menu='battle', battle='battle', pick='pick', map='route', catch='catch', swap='swap', items='items',
                      caught='caught', boss_list='boss_pick', other='other')
FIGHTISH = ('move_menu', 'cmd_menu', 'battle')


def resume_dir(arg):
    """`--resume` alone = the newest folder in recordings/; `--resume NAME` = that folder. Returns (folder, last frame number)."""
    import glob
    base = os.path.join(HERE, 'recordings')
    if arg is True or arg == '':
        ds = sorted(d for d in glob.glob(os.path.join(base, '*')) if os.path.isdir(d))
        if not ds:
            return None, 0
        d = ds[-1]
    else:
        d = arg if os.path.isabs(arg) else os.path.join(base, arg)
    os.makedirs(d, exist_ok=True)
    nums = [int(os.path.basename(f)[:-4]) for f in glob.glob(os.path.join(d, '*.jpg')) if os.path.basename(f)[:-4].isdigit()]
    return d, max(nums, default=0)


# ---- frames ----------------------------------------------------------------------------------------------------------------
class Frames:
    """The newest frame from the camera (or OBS, or a recording), grabbed on its own thread; readers take the latest one."""

    def __init__(self):
        self.cv = threading.Condition()
        self.img, self.n, self.t, self.fps, self.src = None, 0, 0.0, 0.0, ''
        threading.Thread(target=self.loop, daemon=True).start()

    def put(self, img):
        with self.cv:
            self.img, self.n, self.t = img, self.n + 1, time.time()
            self.cv.notify_all()

    def get(self, after, timeout=1.0):
        with self.cv:
            if self.n <= after:
                self.cv.wait(timeout)
            return self.img, self.n

    def loop(self):
        if A.replay:
            fs = sorted(glob.glob(os.path.join(A.replay, '*.jpg')))
            self.src = 'replay %d frames' % len(fs)
            for f in fs:
                img = cv2.imread(f)
                if img is not None:
                    self.put(S.norm(img))
                time.sleep(1.0 / A.fps)
            print('replay finished')
            return
        while True:
            try:
                if A.obs_shots:
                    obs = bridge.Obs(A.obs, A.source)
                    self.src = 'OBS screenshots'
                    grab = obs.frame
                else:
                    cap = open_cam(A.cam)
                    if cap is None:
                        self.src = 'no camera'
                        print('No OBS camera found. In OBS click Start Virtual Camera (Controls, bottom right) and close other apps using it. Trying again in 5 s.')
                        time.sleep(5)
                        continue
                    self.src = 'virtual camera'

                    def grab(cap=cap):
                        ok, f = cap.read()
                        if not ok:
                            raise IOError('camera read failed')
                        return f
                n0, t0 = 0, time.time()
                while True:
                    self.put(S.norm(grab()))
                    n0 += 1
                    if time.time() - t0 >= 2:
                        self.fps, n0, t0 = n0 / (time.time() - t0), 0, time.time()
            except Exception as e:
                print('capture:', e, '- retrying')
                time.sleep(2)


CAM_NOTE = ['']
try:
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_SILENT)  # trying absent cameras floods the terminal
except Exception:
    pass


def open_cam(index):
    """Find the OBS Virtual Camera: the first camera giving a 16:9 picture at least 960 wide that is not black.
    Each camera gets ~1.5 s to show a picture (the first frames can be black). A black but otherwise fitting camera
    is used if nothing better turns up (the game may just be on a black screen). Prints what every camera gave."""
    idx = [index] if index is not None else range(0, 10)
    apis = [('DirectShow', cv2.CAP_DSHOW), ('Media Foundation', cv2.CAP_MSMF)] if os.name == 'nt' else [('default', cv2.CAP_ANY)]
    seen, black = [], None
    for api_name, api in apis:
        for i in idx:
            cap = cv2.VideoCapture(i, api)
            if not cap.isOpened():
                cap.release()
                continue
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
            cap.set(cv2.CAP_PROP_FPS, 60)
            f, t0 = None, time.time()
            while time.time() - t0 < 1.5:
                ok, g = cap.read()
                if ok and g is not None:
                    f = g
                    if float(g.mean()) > 3:
                        break
                else:
                    time.sleep(0.05)
            if f is None:
                seen.append('camera %d (%s): no picture' % (i, api_name))
                cap.release()
                continue
            w, h = f.shape[1], f.shape[0]
            if w < 960 or abs(w / h - 16 / 9) > 0.05:
                seen.append('camera %d (%s): %dx%d, not the OBS camera (a webcam?)' % (i, api_name, w, h))
                cap.release()
                continue
            if float(f.mean()) <= 3:
                seen.append('camera %d (%s): %dx%d but the picture is black' % (i, api_name, w, h))
                if black is None:
                    black = (i, api_name, w, h, cap)
                else:
                    cap.release()
                continue
            if black:
                black[4].release()
            print('camera %d (%s): %dx%d' % (i, api_name, w, h))
            if w != 1920:
                print('  note: OBS sends %dx%d. Text reads best at 1920x1080 (OBS Settings > Video, both resolutions).' % (w, h))
            return cap
        if black:
            break
    if black:
        i, api_name, w, h, cap = black
        print('camera %d (%s): %dx%d, picture is black for now. If it stays black, check that OBS shows the game.' % (i, api_name, w, h))
        return cap
    note = '; '.join(seen) or 'no cameras at all'
    if note != CAM_NOTE[0]:
        CAM_NOTE[0] = note
        print('Cameras tried: ' + note)
    return None


# ---- reading jobs (OCR of small parts, only when they changed) ---------------------------------------------------------------
def lines(box_list):
    return box_list


def move_lines():
    out = []
    for y in S.MOVE_ROWS:
        out += [(1375, y - 38, 1720, y), (1735, y - 30, 1885, y + 22), (1375, y + 2, 1720, y + 38)]
    return out


FOE_LINE = (700, 35, 1220, 125)
ME_LINES = [(115, 932, 420, 982), (115, 990, 330, 1048)]
MSG_LINES = [(160, 885, 1760, 950), (160, 950, 1760, 1020)]
# text on the map: the dark bar (x 538) and the scientist's / backpacker's white bubble (x 407), two lines each
MAP_MSG = [(400, 885, 1700, 958), (400, 958, 1700, 1032)]
BOSS_LINES = [(1272, y - 30, 1700, y + 30) for y in S.BOSS_ROWS]
SWAP_MSG = [(520, 880, 1120, 940), (520, 945, 1120, 1000)]
# draft (one card every 280 px): name line and the four move lines; left panel: player name and what they took; top right: who decides
PICK_NAME = [(925, 312 + 280 * k, 1110, 356 + 280 * k) for k in range(3)]
PICK_MOVES = [(1355, 167 + 280 * k + d, 1700, 215 + 280 * k + d) for k in range(3) for d in (0, 66, 128, 194)]
PICK_ROWS = (395, 490, 586, 683)
PICK_PLAYERS = [(95, y - 26, 330, y + 26) for y in PICK_ROWS] + [(420, y - 26, 900, y + 26) for y in PICK_ROWS]
PICK_DECIDER = [(1400, 5, 1905, 68)]
# swap screen: your card, then the NEW one
SWAP_NAME = [(925, 370, 1110, 415), (925, 646, 1110, 692)]
SWAP_MOVES = [(1355, y - 24, 1700, y + 24) for y in (247, 314, 376, 441, 528, 594, 656, 724)]
ITEM_LINES = [(1045, y - 30, 1700, y + 30) for y in S.ITEM_ROWS]


def sig(img, box, edges=False):
    x0, y0, x1, y1 = box
    g = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    if edges:   # outlines only: the cursor's highlight (dark card, light text) leaves them about the same
        return cv2.resize(cv2.Canny(g, 60, 160), (96, 84), interpolation=cv2.INTER_AREA).astype(np.int16)
    return cv2.resize(g, (48, 16), interpolation=cv2.INTER_AREA).astype(np.int16)


def bar_crisp(img):
    """How sharply the foe's HP bar row stands out from the rows just above and below it: a real bar (full, partly or wholly
    empty) gives 9-60, the smooth background where it was during an animation gives 0.5-4.3 (recording 20261211_133455)."""
    s = img.shape[1] / 1920.0
    x0, x1 = int(686 * s), int(1234 * s)
    g = cv2.cvtColor(img[int(115 * s):int(145 * s), x0:x1], cv2.COLOR_BGR2GRAY).astype(np.int16)
    o = int(115 * s)
    bar = g[int(127 * s) - o:int(132 * s) - o].mean(0)
    up = g[int(117 * s) - o:int(120 * s) - o].mean(0)
    dn = g[int(140 * s) - o:int(143 * s) - o].mean(0)
    return float(np.median(np.minimum(np.abs(bar - up), np.abs(bar - dn))))


def changed(a, b, cut=6.0):
    return a is None or b is None or float(np.abs(a - b).mean()) > cut


class Ocr:
    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR
        self.eng = RapidOCR()
        self.det = R.Ocr.__new__(R.Ocr)
        self.det.eng = self.eng

    def rec_tight(self, img, boxes):
        """rec() on each line cut down to its white letters (battle text): a third of the time of the full 1600 px line, and an
        empty second line costs nothing."""
        out, keep = [], []
        for x0, y0, x1, y1 in boxes:
            g = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
            cols = np.nonzero((g > 200).sum(0) >= 2)[0]
            if len(cols) < 5:
                out.append(None)
                continue
            out.append(len(keep))
            keep.append((x0 + max(0, int(cols[0]) - 12), y0, x0 + min(x1 - x0, int(cols[-1]) + 12), y1))
        got = self.rec(img, keep) if keep else []
        return [got[i] if i is not None else '' for i in out]

    def rec(self, img, boxes):
        """Recognition only (no text search) on fixed one-line boxes: ~10 ms a line."""
        crops = [img[y0:y1, x0:x1] for x0, y0, x1, y1 in boxes]
        rec = getattr(self.eng, 'text_recognizer', None) or getattr(self.eng, 'text_rec', None)   # 1.2.x / 1.4.x names
        if rec is not None:
            try:
                res, _ = rec(crops)
            except TypeError:
                res, _ = rec(crops, False)
            return [(str(r[0]).strip() if float(r[1]) >= 0.5 else '') for r in res]
        out = []   # another rapidocr version: search each crop for text (slower, same result)
        for c in crops:
            r, _ = self.eng(c)
            out.append(' '.join(t for _, t, sc in sorted(r or [], key=lambda b: b[0][0][0]) if float(sc) >= 0.5).strip())
        return out


# ---- what the reader knows about the run -----------------------------------------------------------------------------------
BOSS_TYPES = ['normal', 'fire', 'water', 'grass', 'electric', 'ice', 'fighting', 'poison', 'ground', 'flying', 'psychic', 'bug', 'rock',
              'ghost', 'dragon', 'dark', 'steel', 'fairy']
# Max Lair legendaries found in one version only (the host's game decides the den). Paired: Ho-Oh/Lugia, Latios/Latias, Groudon/
# Kyogre, Dialga/Palkia, Xerneas/Yveltal, Tornadus/Thundurus, Reshiram/Zekrom, Solgaleo/Lunala. Ultra Beasts are left in both.
GAME_ONLY = {'sword': {'Ho-Oh', 'Latios', 'Groudon', 'Dialga', 'Xerneas', 'Tornadus', 'Reshiram', 'Solgaleo'},
             'shield': {'Lugia', 'Latias', 'Kyogre', 'Palkia', 'Yveltal', 'Thundurus', 'Zekrom', 'Lunala'}}
DEFAULT = dict(me=None, boss=None, boss_unknown=False, boss_type=None, game=None, humans=1, real={}, allies=[None, None, None], types={}, chosen=[], row=None, training=False, guessFix={})


class Run:
    def __init__(self):
        self.lock = threading.Lock()
        self.ctl = dict(DEFAULT)
        try:
            self.ctl.update(json.load(open(CONTROL)))
        except Exception:
            pass
        self.seq = 0
        self.view = dict(kind='other', cursor=None, maxed=False, dmax=False, t=0.0)
        self.new_run()
        self.load()
        self.dmg_obs = []       # measured hits, across runs (diag/damage_obs.jsonl): the page compares them with the calc
        try:
            with open(os.path.join(A.log, 'damage_obs.jsonl'), encoding='utf-8') as fh:
                self.dmg_obs = [json.loads(x) for x in fh.readlines()[-400:] if x.strip()]
        except Exception:
            pass

    KEEP = ('fight_no', 'turn', 'foes', 'bosses', 'boss_rows', 'boss_unknown', 'boss_type', 'pick', 'cards', 'me', 'me_name', 'moves', 'base_moves', 'foe', 'items', 'swap', 'dyn',
            'chosen', 'glow', 'sil_checks', 'my_name', 'lobby', 'phase', 'results', 'map_rows',
            'faints', 'storm', 'storm_free', 'faint_pend', 'map_hearts', 'down', 'mates_hp', 'used', 'team_pp')

    def save(self):
        try:
            d = {k: getattr(self, k) for k in self.KEEP}
            d.update(t=time.time(), kind=self.view['kind'], fresh=self.fresh)
            json.dump(d, open(RUNFILE + '.tmp', 'w'))
            os.replace(RUNFILE + '.tmp', RUNFILE)
        except Exception as e:
            print('could not save the run:', e)

    def load(self):
        try:
            d = json.load(open(RUNFILE))
        except Exception:
            return
        if time.time() - d.get('t', 0) > 45 * 60:
            return          # an old run: start clean
        for k in self.KEEP:
            if k in d:
                setattr(self, k, d[k])
        # stopped in the middle of a fight: the next command menu is the same fight, not a new one
        self.fresh = d.get('fresh', True) and d.get('kind') not in FIGHTISH
        print('carrying on the run from %s: fight %d' % (time.strftime('%H:%M', time.localtime(d['t'])), self.fight_no))

    def save_stats(self):
        """One line per run in diag/lair_stats.jsonl: the lair (types, lines, crossroads, encounters), the boss, the path taken and
        each fight's foe and result, to look for patterns across runs later."""
        try:
            if not getattr(self, 'map_rows', None):
                return
            lf = newest_lair()
            lair = json.load(open(os.path.join(os.path.dirname(lf), 'lair.json'))) if lf else {}
            rec = dict(t=time.strftime('%Y-%m-%d %H:%M'), map=os.path.basename(os.path.dirname(lf)) if lf else None,
                       types=[[c.get('type') for c in r] for r in self.map_rows], links=lair.get('links'), cross=lair.get('cross'),
                       events=lair.get('events'), boss=self.ctl.get('boss') or (self.bosses[0] if len(self.bosses) == 1 else None),
                       boss_type=self.ctl.get('boss_type') or getattr(self, 'boss_type', None), path=[self.chosen.get(str(f)) for f in range(3)],
                       foes=dict(self.foes), results={k: v.get('state') for k, v in (self.results or {}).items()},
                       hearts_lost=getattr(self, 'faints', None), players=(self.pick or {}).get('players'), picks=(self.pick or {}).get('picks'))
            with open(os.path.join(HERE, 'diag', 'lair_stats.jsonl'), 'a') as fh:
                fh.write(json.dumps(rec) + '\n')
        except Exception as e:
            print('stats:', e)

    def new_run(self):
        if hasattr(self, 'fight_no'):       # not at start-up: the map reader's lair and the read status belong to the last run
            queue_unfought(dict(self.chosen or {}), self.fight_no)
            views_reset()
            LAIR.update(ok=None, why='', final=False, busy=False, t=0.0)
            nr = getattr(BSTATE.get('state'), 'new_run', None)
            if nr:
                try:
                    nr()
                except Exception as e:
                    print('map reader reset:', e)
        if getattr(self, 'map_rows', None) and getattr(self, 'fight_no', 0):
            self.save_stats()
        self.new_run_t = time.time()
        self.run_no = getattr(self, 'run_no', 0) + 1      # the room clears what it holds when this changes
        self.fight_no, self.fresh, self.turn, self.in_cmd = 0, True, 0, False
        self.foes, self.bosses, self.boss_rows = {}, [], []
        self.mon_gender = {}    # Pokemon id -> 'f' / 'm' read off draft and swap cards (only species whose female looks different)
        self.genders = {}       # fight number -> 'f' / 'm', from the end screen's symbols (female models and shinies can differ)
        self.boss_type = None
        if isinstance(getattr(self, 'ctl', None), dict):
            self.ctl['boss_type'] = None     # a type set by hand is for one den only
        self.boss_unknown = False   # "Anything is fine" or a friend's lobby: the boss is a mystery until the map shows its type
        self.map_rows = None    # the lair's types, latched from the first full read (snapshot)
        self.lair_types = {}    # (row, path) -> type, read off the stitched map (lair_types)
        self.pick = dict(players=[], picks={}, offer=[], decider=None)
        self.cards = {}
        self.me = None          # your Pokemon (dex id) as told by the move names
        self.me_name, self.hp, self.hpmax = None, None, None
        self.moves = []         # last move menu read: name, shown, pp, max, eff, y
        self.base_moves = []    # the last non-Dynamax move names (the Max menu shows Max Moves in the same order)
        self.foe = self.next_foe = self.foe_status = None
        self.terrain = self.weather = None
        self.msg, self.log = '', []
        self.swap = None
        self.items = None       # Backpacker offer: names top to bottom
        self.item_visits = 0    # Backpacker offers seen this run (each visit lists 5 new items): 0 before the first = no item held yet
        self.my_name = getattr(self, 'my_name', None)   # your name in the game (kept across runs)
        self.twice = False
        self.lobby = getattr(self, 'lobby', None) or dict(mode=None, names=[], reads=0)   # reset when the boss list shows (the lobby follows it)
        self.chosen = {}        # map row -> path taken (worked out from each fight's foe)
        self.glow = {}          # map row -> path the group decided on (the ring of light round its cloud): beats the foe's type
        self.glow_t = 0.0
        self.sil_checks = []    # what the silhouette library guessed at each spot taken, against the foe actually met
        self.dyn = dict(ready=None, me_active=False, used=False)
        self.battle_t = 0.0
        # where in the run we are; animations (screen 'other') never change it, so the pages keep showing the fight
        self.phase = 'start'
        self.results = {}       # fight number -> won / caught / lost (blown out of the den)
        self.team_pp = {}       # player (lower-case) -> {mon: id, spent: {move: PP used}}, counted from the battle text (everyone, all fights)
        self.foe_hps = []       # the last few foe HP bar readings (median: one bad frame must not empty the bar)
        self.foe_hp = None
        self.map_msg = ''
        self.scientist_t = 0.0
        self.faints = 0         # faints this run: each costs one of the 4 hearts (counted from "X's Y fainted!")
        self.storm_free = [0, 0.0]   # faints a storm message counted that were not seen yet, and when (a late empty bar claims one)
        self.faint_pend = 0     # faints counted since the last storm message
        self.storm = 4          # hearts left as the storm messages tell it (3: "raging above you", 2: "even stronger", 1: "too strong")
        self.map_hearts = None  # hearts read off the map (the bridge), the last time the map was up
        self.turn_hp = {}
        self.used = []          # moves used this fight: {who, move, turn} (a screen still up, a Future Sight on its way)
        self.dmg_pend = None    # a hit being measured: the foe's HP bar before it, until the next move or turn
        self.down = {}          # player name -> when their Pokemon fainted, until "X's Pokemon recovered from fainting!"
        self.mates_hp = [None, None, None]   # teammates' HP bars (the panels top left on the command/move menu), draft order
        self.mates_hps = [[], [], []]

    def bump(self):
        self.seq += 1

    def save_ctl(self):
        try:
            json.dump(self.ctl, open(CONTROL, 'w'))
        except Exception:
            pass

    def patch(self, p):
        with self.lock:
            if p.get('new_run'):
                self.ctl.update(types={}, chosen=[], row=None, boss_type=None, guessFix={})
                self.new_run()
            for k in DEFAULT:
                if k in p:
                    self.ctl[k] = p[k]
            if p.get('boss') or p.get('boss_unknown') is False:
                self.boss_pin_cursor = None
                self.boss_manual_t = time.time()      # named by hand: automatic resets leave it alone until a new run starts
                self.boss_unknown = False     # you named the boss (or said it is known): the screen's "mystery" is off
            if 'shown' in p:
                self.shown = p['shown']      # the route the console page shows (its 90 s lock included): the room's site shows the same
            if 'cal' in p:
                self.cal = p['cal']          # the damage log's factors, worked out by the page
            if set(p) <= {'shown', 'cal'}:
                self.bump()
                return
            if p.get('foe_form'):
                self.set_foe_form(str(p['foe_form']), int(p.get('fight') or self.fight_no or 0))
            self.save_ctl()
            self.bump()

    # screens -----------------------------------------------------------------------------------------------------------
    def enter(self, kind, prev, det):
        """A new screen is on (stable for two frames)."""
        if kind == 'map' or prev == 'map':
            self.map_t = time.time()
        if kind == 'boss_list':
            if prev != 'boss_list':
                self.boss_pin_cursor = None     # a boss named by hand holds until the cursor moves off the row it first rests on
            if prev != 'boss_list' and time.time() - getattr(self, 'boss_list_t', 0) > 10 \
                    and not (self.fight_no == 0 and time.time() - getattr(self, 'boss_manual_t', 0) < 900):
                self.lobby = dict(mode=None, names=[], reads=0)
                # choosing a boss: unknown ("?") until the cursor rests on one (a flicker of the list is not a new choice)
                self.ctl.update(boss=None, boss_unknown=True)
                self.bosses, self.boss_unknown = [], True
                self.save_ctl()
            if self.fight_no > 0:
                self.new_run()
                self.ctl.update(types={}, chosen=[], row=None, boss=None, guessFix={})
                self.bosses, self.boss_unknown = [], True
                self.save_ctl()
        # Leaving the swap screen with the cursor on "I want to swap" is NOT taken as taking it (Garrett, Dec 23: when the time runs out
        # the game keeps your Pokemon, and a timeout looks the same as pressing A). It counts as taken only when the game says so
        # ("X decided to take the newly caught Y", got_swap) or sends your new Pokemon out ("Go! Y!" corrects self.me).
        if kind == 'swap':
            self.take_pend = None
        if prev == 'boss_list' and kind != 'boss_list':
            self.boss_list_t = time.time()
            self.set_boss_from_list(self.view.get('last_boss_cursor'))
        if kind == 'pick':
            self.pick_since = time.time()
        self.kind_since = time.time()
        ph = {'move_menu': 'battle', 'cmd_menu': 'battle', 'battle': 'battle', 'map': 'route', 'pick': 'pick', 'swap': 'swap',
              'catch': 'catch', 'caught': 'end', 'items': 'items', 'boss_list': 'boss_pick'}.get(kind)
        fighting = (self.results.get(str(self.fight_no)) or {}).get('state') == 'fighting'
        if fighting and kind in ('catch', 'swap', 'items'):
            self.results[str(self.fight_no)]['state'] = fighting = 'won'   # the catch prompt after a fight: it was won
            self.revive_all()
            fighting = False
        if fighting and kind == 'map':
            # the map mid-fight is a Dynamax animation for a frame or two (Dec 12, fight 1: the console jumped to the route as
            # if Machoke were beaten): it only ends the fight once it has stayed up (frame())
            ph = None
        if kind == 'caught' and fighting and self.fight_no < 4 and self.phase != 'lost':
            # the end screen comes after the boss or once blown out: in the middle of fight 3 it is an animation (Dec 12: it ended
            # Toxtricity's fight early, so the rest of it counted as the boss fight and its swap got no advice)
            event('caught_ignored', fight=self.fight_no)
            kind, ph = 'other', None
        # a text box alone (kind 'battle') is a fight only while one is under way: text boxes also show between screens
        # a Dynamax animation can look like the draft for a frame or two: no draft while a fight is on
        if ph and not (ph == 'battle' and (self.phase == 'lost' or (kind == 'battle' and not fighting))) and not (ph == 'pick' and (fighting or (self.fight_no and not getattr(self, 'draft_real', False)))):
            self.phase = ph
        if kind in ('swap', 'caught', 'boss_list', 'catch'):
            self.fresh = True     # these only come between fights; the map and the draft count once they have stayed up (frame())
        if kind in ('map', 'pick'):
            self.seen_map = True
        if kind in ('cmd_menu', 'move_menu') and self.fresh and self.fight_no and not self.next_foe and not getattr(self, 'seen_map', False):
            # Dec 18 run: a menu-like flash straight after catching Crawdaunt (no map, no foe intro in between) started a phantom
            # fight 2, so every later fight was one too high (Linoone = 3, Coalossal = 4 = "boss"). The next fight needs the map first.
            event('fight_ignored', fight=self.fight_no, why='menu before the map or a foe intro')
        elif kind in ('cmd_menu', 'move_menu') and self.fresh:
            self.fresh = False
            self.seen_map = False
            self.fight_no = min(4, self.fight_no + 1)
            self.turn, self.in_cmd, self.foe, self.log = 0, False, self.next_foe, []
            self.revive_all()       # everyone starts a fight on their feet, a fainted Pokemon at full HP
            if self.foe and any(b['id'] == self.foe for b in DEX.bosses) and self.fight_no < 4:
                event('fight_fix', was=self.fight_no, why='the legendary is always the 4th fight')
                self.fight_no = 4
            if self.foe:
                self.foes[str(self.fight_no)] = self.foe
                threading.Thread(target=teach, args=(self.fight_no, self.foe), daemon=True).start()
                if self.fight_no == 4 and any(b['id'] == self.foe for b in DEX.bosses):
                    self.ctl['boss'], self.bosses = self.foe, [self.foe]
                    self.boss_unknown = False
                    self.ctl['boss_unknown'] = False
            self.next_foe = self.foe_status = None
            self.foe_miss = 0
            self.terrain = self.weather = None
            self.foe_hps, self.foe_hp = [], None
            self.turn_hp = {}
            self.close_hit()
            self.used, self.fight_mods = [], self.new_mods()
            self.results[str(self.fight_no)] = dict(state='fighting')
            self.swap = None
            self.twice = False
            event('fight', n=self.fight_no, foe=self.foe)
            self.dyn = dict(ready=None, me_active=False, used=False)

        # a new turn = back on the menus after the turn played out. The move menu counts too: run 9's fight 3 never had its
        # command menu recognised (turn stayed 0, the page said "starting" all fight)
        # Only once the turn has played out (a text box since the menus): idling on the action camera hides the menu now and
        # then, and run 13 counted up to turn 13 that way.
        if kind == 'battle' and not self.in_cmd:
            self.played = True
        if kind in ('cmd_menu', 'move_menu') and not self.in_cmd:
            if self.turn == 0 or (getattr(self, 'played', False) and time.time() - getattr(self, 'off_menu_t', 0) > 1.5):
                self.turn_up()
                self.played = False
            self.in_cmd = True
            self.own_use = 0.0
            self.bump()
        if kind not in ('cmd_menu', 'move_menu') and self.in_cmd and kind != 'pick':
            # off the menus: the turn's choices are in and it is being played out (a Dynamax animation can look like 'pick')
            self.in_cmd = False
            self.off_menu_t = time.time()
            self.bump()

    def panel_order(self, img):
        """Panel -> teammate (draft order without you), from the panels' icons. On a console that is not the lobby leader the
        panels can be in another order than the draft list (Dec 13: a friend's console put a hurt CPU's bar on Garrett). Read
        about once a second until three reads agree, then kept while the team stays the same."""
        pl = self.pick.get('players') or []
        picks = self.pick.get('picks') or {}
        mates = [picks.get(n) for n in pl[1:4]]
        if len(mates) != 3 or not all(mates):
            return None
        key = tuple(mates)
        po = self.__dict__.setdefault('po', dict(key=None, votes={}, order=None, t=0.0))
        if po['key'] != key:
            po.update(key=key, votes={}, order=None)
        if po['order'] is not None or time.time() - po['t'] < 1.0:
            return po['order']
        po['t'] = time.time()
        mons = {m['id']: m for m in DEX.rentals + DEX.bosses}
        stems = []
        for mid in mates:
            m = mons.get(mid)
            if not m:
                return None
            st = FORM_STEM.get(mid, '%04d' % m['dex'])
            stems.append([st, st + '-f'])
        try:
            o = GENDERS.panel_order(img, MATE_BAR_Y, stems)
        except Exception:
            o = None
        if o is None:
            return None
        k = tuple(o)
        po['votes'][k] = po['votes'].get(k, 0) + 1
        if po['votes'][k] >= 3:
            po['order'] = list(o)
            event('panel_order', order=po['order'], mates=list(mates), votes=po['votes'] and {str(a): b for a, b in po['votes'].items()})
        return po['order']

    def turn_up(self):
        self.turn += 1
        if getattr(self, 'foe_hp', None) is not None:
            self.turn_hp[str(self.turn)] = round(self.foe_hp, 3)   # the foe's HP as each turn starts: the pace for the 10-turn limit
        self.turn_t = time.time()
        if self.dyn.get('mate') and self.dyn.get('mate_start') is not None and self.turn - self.dyn['mate_start'] >= 3:
            self.dyn['mate_over'] = self.dyn.pop('mate')      # their 3 turns are over; nobody else Dynamaxes this fight
        st = self.dyn.get('start')
        if self.dyn.get('me_active') and st is not None and self.turn - st >= 3:
            self.dyn['me_active'] = False      # three turns Dynamaxed are over (the cheer turns had no move menu to show it)
            event('dynamax_end', turn=self.turn, why='3 turns')

    def frame(self, kind, det, img):
        """Every stable frame: the details read off pixels (cursor, Dynamax button, Max menu)."""
        if kind == 'swap' and det.get('cursor') is not None:
            self.view['last_swap_cursor'] = det['cursor']
        if kind == 'boss_list' and det.get('cursor') is not None:
            self.view['last_boss_cursor'] = det['cursor']
            self.boss_list_t = time.time()
            self.set_boss_from_list(det['cursor'])     # follows the cursor: what you hover is what the advice plans for
        # a draft in the middle of a run is a new run, but only once it has stayed up 3 s (the real draft lasts half a minute;
        # a stray frame that looks like it, in a fight or on a "Communicating..." screen, must not wipe the run)
        # a "fight" whose foe was never read was no fight (lobby menus can look like the command menu): the draft resets at once
        tp = getattr(self, 'take_pend', None)
        if tp and kind != 'swap' and time.time() - tp[0] > 1.5:
            self.take_pend = None
            if not getattr(self, 'swap_keep', False):
                self.set_me(tp[1], 'swap screen: you took it', fresh=True)
                pl0 = self.pick.get('players') or []
                self.swap_taken = self.my_name or (pl0[0] if pl0 else 'You')      # the choice stays made after your Pokemon changes
                if self.swap:
                    self.swap = dict(self.swap, taken_by=self.swap_taken)
        phantom = self.fight_no > 0 and not self.foes.get(str(self.fight_no)) and not self.foe
        # some captures flicker between the draft and 'other' (Dec 12: a friend's draft did, and a second of fake "draft" follows
        # "Communicating..." and the catch in fights): a draft is real once it is most of the frames over the last 3 s
        now = time.time()
        pf = self.__dict__.setdefault('pick_frames', [])
        pf.append((now, kind == 'pick'))
        while pf and now - pf[0][0] > 3.0:
            pf.pop(0)
        span = now - pf[0][0] if pf else 0.0
        self.draft_real = span >= 2.5 and sum(1 for _, p in pf if p) >= 0.6 * len(pf)
        if kind == 'pick' and self.fight_no > 0 and (phantom or self.draft_real):
            manual_t = getattr(self, 'boss_manual_t', 0)
            manual_new = manual_t > getattr(self, 'new_run_t', 0)      # named by hand since the last run began
            event('new_run', why='draft after fight %d' % self.fight_no)
            self.new_run()
            self.ctl.update(types={}, chosen=[], row=None, guessFix={})
            if time.time() - getattr(self, 'boss_list_t', 0) > 180 and not (manual_new and time.time() - manual_t < 900):
                # no boss list this run (a friend's lobby): last run's boss means nothing now
                self.ctl['boss'], self.bosses, self.boss_unknown = None, [], True
                event('boss', boss=None, bosses=[], unknown=True, why='no boss list before this draft')
            self.save_ctl()
        if kind == 'cmd_menu' and self.foe and getattr(self, 'render_fight', None) != self.fight_no:
            self.render_fight = self.fight_no
            cur = next((x for x in DEX.rentals + DEX.bosses if x['id'] == self.foe), None)
            forms = self.forms_of(cur)
            if len(forms) > 1:
                try:
                    stems = {m['id']: FORM_STEM.get(m['id'], '%04d' % m['dex']) for m in forms}
                    sc = gender_mod.render_scores(GENDERS, img, list(stems.values()))
                    event('form_render', fight=self.fight_no, foe=self.foe, scores={i: sc.get(st) for i, st in stems.items()})
                    if A.log:
                        save_frame(img, 'form')
                except Exception as e:
                    report('form_render', e)
        if kind in ('map', 'pick') and time.time() - getattr(self, 'kind_since', 0) > (0.3 if A.replay else 1.5):
            self.fresh = True
            res = self.results.get(str(self.fight_no)) or {}
            if kind == 'map' and res.get('state') == 'fighting':
                res['state'] = 'won'       # the map has stayed up: the fight is over
                self.revive_all()
                self.phase = 'route'
                event('fight_over', fight=self.fight_no, why='map stayed up')
        if kind in FIGHTISH and time.time() - getattr(self, 'hp_t', 0) > 0.25:
            self.hp_t = time.time()
            try:
                v = bridge.Reader.foe_bar(None, img)
                if v is not None and bar_crisp(img) < 6:
                    v = None      # no bar, just a blurred grey background where it was (run 10: Giratina "at 0-2%" in animations)
            except Exception:
                v = None
            if v is not None:   # the bar is hidden in animations: keep the last reading; a median drops single bad frames
                self.foe_hps = (self.foe_hps + [v])[-3:]
                self.foe_hp = sorted(self.foe_hps)[len(self.foe_hps) // 2]
        if kind in FIGHTISH:
            self.battle_t = time.time()
        if kind in ('cmd_menu', 'move_menu') and time.time() - getattr(self, 'mates_t', 0) > 0.25:
            self.mates_t = time.time()
            self.panel_order(img)     # logged only: the icon colours got Porygon and Seismitoad the wrong way round (Dec 13)
            bars = mate_bars(img)
            for i, v in enumerate(bars):
                if v is not None:
                    self.mates_hps[i] = (self.mates_hps[i] + [v])[-3:]
                    nv = sorted(self.mates_hps[i])[len(self.mates_hps[i]) // 2]
                    if self.mates_hp[i] is None or abs(nv - self.mates_hp[i]) > 0.01:
                        self.bump()           # the pages only redraw on a change: tell them
                    # an empty bar is a faint (the "X's Y fainted!" text is often missed): one heart, at once
                    pl = self.pick.get('players') or []
                    who = pl[i + 1] if i + 1 < len(pl) else None
                    if who and nv <= 0.01 and (self.mates_hp[i] or 0) > 0.03 and who not in self.down:
                        self.down[who] = time.time()
                        self.add_faint(who, 'hp bar empty')
                    # back up only on two fresh reads (Dec 12: the median still held the full bar from before the faint, so the
                    # faint was dropped, the next read of the empty bar counted it again and the hearts were one short)
                    if who and nv > 0.03 and who in self.down and time.time() - self.down[who] > 3 \
                            and len(self.mates_hps[i]) >= 2 and min(self.mates_hps[i][-2:]) > 0.03:
                        self.down.pop(who, None)
                        self.up_t = dict(getattr(self, 'up_t', {}), **{who: time.time()})
                    self.mates_hp[i] = nv
        if kind == 'move_menu':
            # the DYNAMAX button beside the move list is lit only when you may Dynamax this turn
            self.dyn['ready'] = bool(S.dmax_button(img)) and not det.get('maxed')
            self.dyn['me_active'] = bool(det.get('maxed'))
            if det.get('maxed'):
                self.dyn['used'] = True
                if self.dyn.get('start') is None:
                    self.dyn['start'] = self.turn      # Dynamax turn 1 (3 in all)

    # readings ------------------------------------------------------------------------------------------------------------
    def got_moves(self, t, maxed):
        rows = []
        for i, y in enumerate(S.MOVE_ROWS):
            name_t, pp_t, eff_t = t[3 * i:3 * i + 3]
            m = re.search(r'(\d+)\s*/\s*(\d+)', pp_t)
            name = DEX.move(name_t) if name_t and not maxed else None
            rows.append(dict(name=name, shown=name_t, pp=int(m.group(1)) if m else None, max=int(m.group(2)) if m else None,
                             eff=R.eff_of(eff_t) if eff_t else None, y=y))
        # PP digits misread now and then (the cursor's icon beside the chosen move: "X-Scissor 5/15" between two 13/15 reads,
        # "Max Quake 0/10" then 9/10, Dec 12): a new PP count is taken once it is read twice in a row, else the last one stands
        okd = self.__dict__.setdefault('pp_ok', {})
        for i, r in enumerate(rows):
            if r['pp'] is None:
                continue
            key = (self.me, i, r['max'])
            acc, cand, n = okd.get(key, (None, None, 0))
            if acc is None or r['pp'] == acc or 1 <= acc - r['pp'] <= 4:     # a turn or two of use: plausible at once
                okd[key] = (r['pp'], None, 0)
            elif r['pp'] == cand:
                okd[key] = (r['pp'], None, 0)
            else:
                okd[key] = (acc, r['pp'], 1)
                r['pp'] = acc
        if maxed and len(self.base_moves) == 4:
            for r, b in zip(rows, self.base_moves):
                r['base'] = b      # a Max Move spends the PP of the move it replaces
        if not maxed and sum(1 for r in rows if r['name']) >= 3:
            self.base_moves = [r['name'] for r in rows]
            if self.me_name:
                mon = DEX.species(self.me_name, DEX.rentals, moves=[r['name'] for r in rows if r['name']])
                if mon:
                    self.me = mon['id']
        if rows != self.moves:
            self.moves = rows
            return True
        return False

    def got_me(self, t):
        name = re.sub(r"[^A-Za-z'.: -]", '', t[0]).strip()
        m = re.search(r'(\d+)\s*/\s*(\d+)', t[1])
        ch = False
        if len(name) >= 3:
            mon = DEX.species(name, DEX.rentals, moves=[b for b in self.base_moves if b])
            if mon:
                # the panel only shows "Persian": keep the form already known (the swap card, the scientist's) over the first match
                forms = self.forms_of(mon)
                mine = ((self.pick or {}).get('picks') or {}).get(self.my_name) if self.my_name else None
                # the form you drafted / took (the picks table follows swaps) is known before any move menu is read: it beats the
                # first form in the dex (Alolan Dugtrio read as Dugtrio once the fight starts)
                known = [x for x in forms if x['id'] in (self.me, (self.swap or {}).get('new'), mine)]
                if mine:
                    known.sort(key=lambda x: x['id'] != mine)
                if len(forms) > 1 and known:
                    mon = next((x for x in known if x['id'] == (self.swap or {}).get('new') and self.me_name != mon['name']), known[0])
            if mon and self.me_name != mon['name']:
                # a new name on the panel: your Pokemon changed (or is first read); the move menu settles the form later
                self.me_name, self.me, ch = mon['name'], mon['id'], True
        if m:
            hp, mx = int(m.group(1)), int(m.group(2))
            if mx >= hp and (hp, mx) != (self.hp, self.hpmax):
                if hp == 0 and self.hp and self.my_name and not any(n.lower() == self.my_name.lower() for n in self.down):
                    self.down[self.my_name] = time.time()       # the faint message can be missed: an empty HP bar is a faint too
                    self.add_faint(self.my_name, 'hp 0')
                if hp > 0 and self.my_name:
                    self.down = {n: t for n, t in self.down.items() if n.lower() != self.my_name.lower()}
                self.hp, self.hpmax, ch = hp, mx, True
        return ch

    def set_genders(self, gs):
        for i, g in gs.items():
            if self.mon_gender.get(i) != g:
                self.mon_gender[i] = g
                event('gender', mon=i, gender=g, why='card icon')
                self.bump()

    def got_caught(self, names, genders):
        """The end screen: each capsule's name and gender symbol. Match the names to this run's foes (by fight)."""
        ch = False
        for name, g in zip(names, genders):
            name = (name or '').strip()
            if len(name) < 3 or g is None:
                continue
            cand = {n: NAME_OF.get(i, '') for n, i in self.foes.items()}
            hit = difflib.get_close_matches(name, [v for v in cand.values() if v], 1, 0.7)
            if not hit:
                continue
            for n, v in cand.items():
                if v == hit[0] and self.genders.get(n) != g:
                    self.genders[n] = g
                    event('gender', fight=n, mon=v, gender=g)
                    ch = True
        return ch

    def got_foe(self, t):
        txt = t[0]
        st = re.search(r'(BURN|PARALY|POISON|SLEEP|ASLEEP|FROZEN)', txt.upper())
        status = {'BURN': 'brn', 'PARALY': 'par', 'POISON': 'psn', 'SLEEP': 'slp', 'ASLEEP': 'slp', 'FROZEN': 'frz'}[st.group(1)] if st else None
        sch = False
        if not self.fresh:
            # the label by the foe's name. One read without it (an animation passing over it) does not clear the status: run of Dec 17
            # showed Nidoking's burn late, as a missed read cleared it and nothing read the spot again until it changed. Two in a row do
            # (it was cured), and the battle text sets and clears it at once (track_mods).
            miss = getattr(self, 'foe_miss', 0)
            if status:
                self.foe_miss = 0
                if status != self.foe_status:
                    self.foe_status, sch = status, True
            elif self.foe_status:
                self.foe_miss = miss + 1
                if self.foe_miss >= 2:
                    self.foe_status, self.foe_miss, sch = None, 0, True
        txt = re.sub(r'(?i)\W*(burned|paralyzed|poisoned|badly poisoned|asleep|frozen)\b.*$', '', txt).strip()
        if bridge.type_of(txt) or len(txt) < 3:
            return sch
        mon = DEX.species(txt, DEX.rentals + DEX.bosses) or next((m for m in (DEX.species(w, DEX.rentals + DEX.bosses) for w in txt.split() if len(w) >= 4) if m), None)
        mon = self.pick_form(mon, self.fight_no if self.fresh else self.fight_no - 1)
        if mon and self.foe and mon['id'] != self.foe and any(x['id'] == self.foe for x in self.forms_of(mon)):
            mon = next(x for x in self.forms_of(mon) if x['id'] == self.foe)    # same name: the form already settled stays
        if mon and self.fresh:
            self.next_foe = mon['id']     # the foe's intro before the first command menu: it belongs to the fight about to start
            return False
        if mon and mon['id'] != self.foe:
            self.foe = mon['id']
            if mon.get('boss') and 0 < self.fight_no < 4:
                event('fight_fix', was=self.fight_no, why='the legendary is always the 4th fight')
                self.foes.pop(str(self.fight_no), None)
                self.fight_no = 4
            if self.fight_no == 4 and mon.get('boss') and self.ctl.get('boss') != mon['id']:
                self.ctl['boss'], self.bosses = mon['id'], [mon['id']]   # the legendary itself: plan against it from now on
                self.boss_unknown = False
                self.ctl['boss_unknown'] = False
            if self.fight_no:
                self.foes[str(self.fight_no)] = mon['id']
                threading.Thread(target=teach, args=(self.fight_no, mon['id']), daemon=True).start()
            event('foe', fight=self.fight_no, foe=mon['id'], name=mon['name'])
            return True
        return sch

    def got_msg(self, t):
        msg = ' '.join(x for x in t if x).strip()
        if not msg or msg == self.msg:
            return False
        prev = self.msg
        self.msg = msg
        # the text box types itself out: "Throw a Poke Ball n" then "...now!" is one line, so a longer read of the same line replaces it
        sq = lambda x: re.sub(r'[^a-z0-9]', '', x.lower())
        if self.log and prev and sq(msg).startswith(sq(self.log[-1])[:max(6, len(sq(self.log[-1])) - 2)]) and len(sq(msg)) >= len(sq(self.log[-1])):
            self.log[-1] = msg
        elif self.log and sq(self.log[-1]).startswith(sq(msg)):
            pass                      # a shorter (still typing) read of the line already logged
        else:
            self.log = (self.log + [msg])[-40:]
        self.got_faint(msg)
        if re.search(r'desperate', msg, re.I):
            self.twice = True     # "<boss> is getting desperate": it attacks twice a turn from now on
        # terrain (Max Lightning / Overgrowth / Starfall / Mindstorm set it for 5 turns): Steel Roller fails without one
        for pat, ter in ((r'electric current ran', 'electric'), (r'grass grew', 'grassy'), (r'mist swirled', 'misty'), (r'battlefield got weird', 'psychic')):
            if re.search(pat, msg, re.I) and self.terrain != ter:
                self.terrain = ter
                event('terrain', terrain=ter)
        # weather (Drought/Drizzle on entry, Max Flare/Geyser/Rockfall/Hailstorm, the boss's moves): fire/water 1.5x or 0.5x
        for pat, w in ((r'sunlight turned harsh|sunlight is strong', 'sun'), (r'started to rain|rain continues', 'rain'),
                       (r'sandstorm kicked up', 'sand'), (r'started to hail', 'hail'),
                       (r'sunlight faded|rain stopped|sandstorm subsided|hail stopped', None)):
            if re.search(pat, msg, re.I) and getattr(self, 'weather', None) != w:
                self.weather = w
                event('weather', weather=w)
                break
        if self.terrain and re.search(r'(electricity|grass|mist|weirdness) disappeared from the battlefield', msg, re.I):
            self.terrain = None
            event('terrain', terrain=None)
        self.owner_from(msg)
        self.track_moves(msg)
        gm = re.match(r"Go! (.+?)!$", msg.strip())
        if gm and self.me:
            # "Go! Exploud!" sends out YOUR Pokemon: it corrects a wrong "you took it" (Dec 13: a friend's flickering swap screen)
            sp = DEX.species(gm.group(1).strip(), DEX.rentals + DEX.bosses)
            cur = next((x for x in DEX.rentals + DEX.bosses if x['id'] == self.me), None)
            if sp and cur and sp['dex'] != cur['dex']:
                prev = getattr(self, 'me_prev', None)
                pm = next((x for x in DEX.rentals + DEX.bosses if x['id'] == prev), None)
                self.set_me(prev if pm and pm['dex'] == sp['dex'] else sp['id'], 'Go! text')
        mm = re.match(r"([A-Za-z0-9_\-]{2,12})'s .+? used (?:Max|G-Max) ", msg)
        if mm and self.fight_no and not self.dyn.get('mate') and (not self.my_name or mm.group(1).lower() != self.my_name.lower()):
            # a teammate Dynamaxed (only one Dynamax per fight): their advice switches to Max Moves for 3 turns
            self.dyn['mate'], self.dyn['mate_start'] = mm.group(1), self.turn
            event('mate_dynamax', who=mm.group(1), turn=self.turn)
        if self.my_name and re.match(r"%s's .+? used .+!" % re.escape(self.my_name), msg, re.I):
            # your move again with no menu in between: a locked-in turn (Outrage, Thrash, a charge move's second turn)
            if getattr(self, 'own_use', 0.0) and time.time() - self.own_use > 4 and self.fight_no:
                self.turn_up()
                event('turn_locked', turn=self.turn, msg=msg)
            self.own_use = time.time()
        if re.match(r'you cheered for your side', msg, re.I) and self.fight_no and time.time() - getattr(self, 'turn_t', 0) > 6:
            # fainted, you can only cheer: that menu is not the command menu, so each cheer of yours is a turn (Dec 12: the turn
            # stood still while fainted)
            self.turn_up()
            event('turn_cheer', turn=self.turn)
        self.spend_pp(msg)
        self.form_from_log(msg)
        r = self.results.setdefault(str(self.fight_no), dict(state='fighting')) if self.fight_no else None
        if r is not None:
            if re.search(r'was caught', msg, re.I):
                r.update(state='won', caught=True)
            elif re.search(r'blown out of the den', msg, re.I):
                r['state'] = 'lost'
                self.phase = 'lost'
                event('lost', fight=self.fight_no, msg=msg)
        # the battle log: every text-box line with the foe's HP bar and yours at that moment (to check damage estimates later)
        event('msg', fight=self.fight_no, turn=self.turn, text=msg, foe=self.foe, foe_hp=getattr(self, 'foe_hp', None),
              me=self.me, hp=self.hp, hpmax=self.hpmax, maxed=bool(self.dyn.get('me_active')))
        return True

    def revive_all(self):
        pl = self.pick.get('players') or []
        for who in list(self.down):
            if self.my_name and who.lower() == self.my_name.lower():
                if self.hpmax:
                    self.hp = self.hpmax
            else:
                self.fresh_mon(who)
        for i, v in enumerate(self.mates_hp):
            if v is not None and v <= 0.01:
                self.mates_hp[i], self.mates_hps[i] = 1.0, []
        if self.hp == 0 and self.hpmax:
            self.hp = self.hpmax
        self.down = {}

    def fresh_mon(self, who):
        """A teammate took a new Pokemon (caught one, scientist): it comes at full HP."""
        pl = self.pick.get('players') or []
        if who in pl and pl.index(who) > 0:
            i = pl.index(who) - 1
            self.mates_hp[i], self.mates_hps[i] = 1.0, []

    def add_faint(self, who, why=''):
        """One faint = one heart, at once. A storm message that came first already counted it (run 8: Kit's empty bar was read
        17 s after the storm message for the same faint, and the heart was taken twice)."""
        if self.my_name and who and who.lower() == self.my_name.lower() and self.dyn.get('me_active'):
            self.dyn['me_active'] = False          # a fainted Pokemon's Dynamax is over
            event('dynamax_end', turn=self.turn, why='fainted')
        n, t = self.storm_free
        if n > 0 and time.time() - t < 60:
            self.storm_free = [n - 1, t]
            event('faint', who=who, faints=self.faints, why=(why + ', ' if why else '') + 'already counted by the storm message')
            return
        self.faints = min(4, self.faints + 1)
        self.faint_pend += 1
        event('faint', who=who, faints=self.faints, why=why)

    def got_faint(self, msg):
        """Hearts: every faint costs one, at once (the map shows the count only between fights). The storm messages say how many are left."""
        lvl = 3 if re.search(r'raging above you', msg, re.I) else 2 if re.search(r'even stronger', msg, re.I) else 1 if re.search(r'too strong to withstand', msg, re.I) else None
        if lvl is not None and lvl < self.storm:
            # the storm says exactly how many hearts are gone: that wins. The faints seen since its last message are the ones it
            # speaks of; any it counts beyond them were not seen yet (their empty bar may still be read: storm_free claims those)
            lost = 4 - lvl
            step = lost - (4 - self.storm)
            self.storm_free = [max(0, step - self.faint_pend), time.time()]
            self.faint_pend = 0
            self.storm = lvl
            self.faints = lost
            event('hearts', left=lvl, why=msg, unseen=self.storm_free[0])
        pl = self.pick.get('players') or []
        def who_of(name):
            hit = difflib.get_close_matches(name, pl, 1, 0.7) if pl else []
            return hit[0] if hit else name
        m = re.match(r"(.+?)'s .+? fainted", msg)
        if m and not re.search(r'recovered', msg, re.I):
            who = who_of(m.group(1).strip())
            if who not in self.down:
                self.down[who] = time.time()
                self.add_faint(who, 'text')
                if who in pl and pl.index(who) > 0:
                    self.mates_hps[pl.index(who) - 1] = []     # bar reads from before the faint say nothing now
        m = re.match(r"(.+?)'s Pok.{1,3}mon recovered from fainting", msg)
        if m:
            who = who_of(m.group(1).strip())
            if who not in self.down and time.time() - getattr(self, 'up_t', {}).get(who, 0) > 60:
                # back from a faint we never saw (text missed, no bar read): it still cost a heart
                self.add_faint(who, 'recovered (faint not seen)')
            self.down.pop(who, None)
            self.up_t = dict(getattr(self, 'up_t', {}), **{who: time.time()})

    def hearts(self):
        h = min(4 - self.faints, self.storm)
        if self.map_hearts is not None:
            h = min(h, self.map_hearts)
        return max(0, h)

    def me_down(self):
        """Your Pokemon has fainted (its name's faint message, or your HP read as 0) and is not back yet."""
        mine = self.my_name and any(n.lower() == self.my_name.lower() for n in self.down)
        return bool(mine or (self.hp == 0 and self.hpmax))

    def owner_from(self, msg):
        """'Kit's Wigglytuff used Sweet Kiss!' / '...super effective on Arthur's Relicanth!': that player has that Pokémon.
        Checks every player's Pokémon all run long (CPU picks after yours, scientist trades and missed swaps)."""
        pl = self.pick.get('players') or []
        for m in re.finditer(r"([A-Za-z0-9_\-]{2,12})'s ([A-Z][A-Za-z.\- ]{2,24}?)(?='s|\s+(?:used|fainted|became|is|was|had|put|can|avoided|protected|restored|ate|got|cheered|returned|regained|rose|fell|flinched|must|kept|hurt|woke|cut)\b|[!.])", msg):
            who, sp = m.group(1), m.group(2).strip()
            hit = next((p for p in pl if p.lower() == who.lower()), None)
            if not hit:
                continue
            mon = DEX.species(sp, DEX.rentals + DEX.bosses)
            if not mon or bridge.norm(mon['name']) != bridge.norm(sp.replace('Galarian ', '').replace('Alolan ', '')):
                continue
            cur = self.pick['picks'].get(hit)
            dex_of = lambda i: next((x['dex'] for x in DEX.rentals + DEX.bosses if x['id'] == i), None)
            if cur and (NAME_OF.get(cur) == mon['name'] or dex_of(cur) == mon['dex']):
                continue      # same species already known (keeps the form read off its card: Dec 13, "Sean's Lycanroc" turned Midnight into Midday)
            if hit == self.my_name:
                continue      # yours is read off the battle panel
            self.pick['picks'][hit] = mon['id']
            event('owner', who=hit, mon=mon['id'], msg=msg)

    def got_map_msg(self, t):
        """Text on the map: the scientist ('In that case... Kit! I guess I'll let you borrow my Wigglytuff this time!')."""
        msg = ' '.join(x for x in t if x).strip()
        if not msg or msg == self.map_msg:
            return False
        self.map_msg = msg
        event('map_msg', msg=msg)
        m = re.search(r'strong (\w+)-type reaction', msg, re.I)
        if m:
            # the den's boss: the only hint with "Anything is fine" or a friend's lobby. OCR drops letters ("Electic", Dec 13), which
            # matched no legendary at all: snap it to the nearest real type, else leave it to the map's boss label
            hit = difflib.get_close_matches(m.group(1).lower(), BOSS_TYPES, 1, 0.6)
            if hit:
                self.boss_type = hit[0]
                event('boss_type', type=self.boss_type, why='map message', read=m.group(1))
        if re.search(r'scientist|swapping your current|rental Pok', msg, re.I):
            self.scientist_t = time.time()
        m = re.search(r"case\W+([A-Za-z0-9_\-]{2,12})\W+I guess I'?ll let\s*you borrow my (.+?) this", msg, re.I)
        if m:
            pl = self.pick.get('players') or []
            w = m.group(1).lower()
            # OCR can drop a letter ("sabella" for Isabella, a player's name)
            who = next((p for p in pl if p.lower() == w), None) or next((p for p in pl if p.lower().endswith(w) or w.endswith(p.lower())), None) \
                or (difflib.get_close_matches(m.group(1), pl, 1, 0.7) or [m.group(1)])[0]
            mon = DEX.species(m.group(2), DEX.rentals)
            if mon:
                self.pick.setdefault('picks', {})[who] = mon['id']
                event('scientist_trade', who=who, mon=mon['id']); self.fresh_mon(who)
                if who == self.my_name:
                    self.set_me(mon['id'], 'scientist trade', fresh=True)
            self.scientist_t = 0.0
        return True

    def set_boss_from_list(self, c):
        """The boss list's row under the cursor: a legendary, or "Anything is fine" (None) = unknown until the map shows its type
        (it can be a legendary that is not on the list)."""
        if c is None or not self.boss_rows or c >= len(self.boss_rows):
            return
        b = self.boss_rows[c]
        if b == '?':
            return
        # A boss chosen by hand before the run (Garrett, Dec 27: it was cleared on the lobby's way and had to be set twice) is kept
        # while the cursor rests where it first showed on this visit to the list; moving the cursor is a new choice and is followed.
        manual_t = getattr(self, 'boss_manual_t', 0)
        if self.fight_no == 0 and manual_t > getattr(self, 'new_run_t', 0) and time.time() - manual_t < 900 \
                and (self.ctl.get('boss') or self.ctl.get('boss_unknown') is False):
            pin = getattr(self, 'boss_pin_cursor', None)
            if pin is None:
                self.boss_pin_cursor = c
                return
            if c == pin:
                return
            self.boss_manual_t = 0      # the cursor moved: the list is the choice again
        if b == self.ctl.get('boss') and self.boss_unknown == (not b):
            return
        self.ctl['boss'] = b
        self.ctl['boss_unknown'] = not b
        self.bosses = [b] if b else []
        self.boss_unknown = not b
        self.save_ctl()
        event('boss', boss=b, bosses=self.bosses, unknown=self.boss_unknown)
        self.bump()

    def forms_of(self, mon):
        return [m for m in DEX.rentals + DEX.bosses if m['name'] == mon['name']] if mon else []

    def set_foe_form(self, new, n):
        """You said which form the foe of fight n is (the console's form button): it stays, and its silhouette moves with it."""
        old = self.foes.get(str(n)) or (self.foe if n == self.fight_no else None)
        if not n or not old or old == new or NAME_OF.get(old) != NAME_OF.get(new):
            return
        self.foes[str(n)] = new
        if n == self.fight_no and self.foe == old:
            self.foe = new
        self.form_locked = (n, new)
        event('foe_form', fight=n, was=old, now=new, why='you')
        threading.Thread(target=relabel, args=(n, old, new), daemon=True).start()

    def pick_form(self, mon, f):
        """The foe's name can't tell Persian from Alolan Persian: take the form whose type matches the path taken on the map (the
        glow's spot, else any path of that row). Its moves in the battle log check it again later (form_from_log)."""
        forms = self.forms_of(mon)
        if len(forms) < 2 or not 0 <= f <= 2:
            return mon
        lk = getattr(self, 'form_locked', None)
        if lk and lk[0] == self.fight_no and NAME_OF.get(lk[1]) == mon['name']:
            return next(m for m in forms if m['id'] == lk[1])     # you set it with the form button
        rows = self.map_rows or []
        if len(rows) <= f or not rows[f]:
            return mon
        k = self.chosen.get(str(f))
        if k is None:
            k = self.glow.get(str(f))      # the fight's intro comes before teach() sets chosen: the map's glow already says it
        hint = {str(rows[f][k].get('type', '')).lower()} if k is not None and k < len(rows[f]) else {str(c.get('type', '')).lower() for c in rows[f]}
        fit = [m for m in forms if {t.lower() for t in m['types']} & hint]
        why = 'map type'
        if len(fit) > 1 and k is not None:
            # both forms fit the type (Mr. Mime / Galarian Mr. Mime on a Psychic spot): the spot's silhouette, when it is sure
            sil = self.form_by_silhouette(fit, f, k) or self.form_by_silhouette(fit, f, k, GUESS_MIN, GUESS_LEAD)
            if sil:
                fit, why = [sil], 'silhouette'
        if len(fit) == 1 and fit[0]['id'] != mon['id']:
            if getattr(self, 'form_logged', None) != (f, fit[0]['id']):
                self.form_logged = (f, fit[0]['id'])
                event('foe_form', name=mon['name'], was=mon['id'], now=fit[0]['id'], why=why)
            return fit[0]
        return mon

    def form_by_silhouette(self, forms, f, k, bar=0.78, lead=0.06):
        """The form whose name the library gave spot (f, k) with a sure score (>= 0.78, 0.06 ahead of the other forms), else None.
        pick_form falls back to the looser guess bar (GUESS_MIN, GUESS_LEAD) when the forms share a type: the alternative is the
        first form in the dex (Dec 22: Blue-Striped Basculin, read at 70%, was saved as Red-Striped)."""
        try:
            lair = ((bridge_snapshot() or {}).get('map') or {}).get('lair') or {}
            g = (lair.get('spots') or [])[f][k] or []
            rows = RUN.map_rows       # a plain read: the caller may hold RUN.lock
            if rows and len(rows) > f and rows[f] and k < len(rows[f]):
                g = type_fit(g, rows[f][k].get('type'))
        except (IndexError, TypeError):
            return None
        best = {}
        for x in g:
            for m in forms:
                if str(x.get('name', '')).lower() == FULL_NAME[m['id']].lower():
                    best[m['id']] = max(best.get(m['id'], 0), float(x.get('score') or 0))
        if not best:
            return None
        top = max(best, key=best.get)
        rest = max([v for i, v in best.items() if i != top], default=0)
        if best[top] >= bar and best[top] - rest >= lead:
            return next(m for m in forms if m['id'] == top)
        return None

    def form_from_log(self, msg):
        """'The opposing Persian used Dark Pulse!': a move only one form knows settles which form the foe is."""
        if not self.foe or "'s " in msg:
            return
        lk = getattr(self, 'form_locked', None)
        if lk and lk[0] == self.fight_no:
            return
        m = re.match(r"(?:The opposing )?(.+?) used (.+?)!", msg, re.I)
        cur = next((x for x in DEX.rentals + DEX.bosses if x['id'] == self.foe), None)
        if not m or not cur or m.group(1).strip().lower() != cur['name'].lower():
            return
        forms = self.forms_of(cur)
        if len(forms) < 2:
            return
        mv = re.sub(r'[^a-z]', '', m.group(2).lower())
        has = [x for x in forms if any(re.sub(r'[^a-z]', '', n.lower()) == mv for n in x['moves'])]
        if len(has) == 1 and has[0]['id'] != self.foe:
            event('foe_form', name=cur['name'], was=self.foe, now=has[0]['id'], why='used ' + m.group(2))
            old, self.foe = self.foe, has[0]['id']
            if self.fight_no:
                self.foes[str(self.fight_no)] = self.foe
                # the silhouette saved under the first-guess form moves to the right one
                threading.Thread(target=relabel, args=(self.fight_no, old, self.foe), daemon=True).start()

    def see_glow(self, img):
        """Once everyone has voted, the game rings the chosen fight's cloud with light for a moment (it pulses during
        "Communicating..."). Its x names the spot in the row about to be fought: the only way to tell two paths of one type apart."""
        try:
            sp = lair_spots()
            if not sp:
                return
            row = self.fight_no
            k = G.spot(img, sp, row)
            if k is None or self.glow.get(str(row)) == k:
                return
            with self.lock:
                self.glow[str(row)] = k
                self.chosen[str(row)] = k
                self.bump()
            event('path_glow', row=row, spot='%d%s' % (row + 1, 'ABCD'[k]))
        except Exception as e:
            print('glow:', e)

    def who_mon(self, who):
        """The Pokemon a player has now: yours, else theirs from the draft (updated by swaps and trades)."""
        if self.my_name and who.lower() == self.my_name.lower():
            return self.me
        picks = self.pick.get('picks') or {}
        return next((v for k, v in picks.items() if k.lower() == who.lower()), None)

    def track_moves(self, msg):
        """'Poppy's Glalie used Crunch!': remember the move for this fight (screens, Future Sight), and measure what each hit took off
        the foe's HP bar against what the calc expected (the page compares them: the damage log)."""
        if not self.fight_no:
            return
        m0 = msg.strip()
        mods = self.__dict__.get('fight_mods')
        if not isinstance(mods, dict) or 'stages' not in mods:
            mods = self.fight_mods = self.new_mods()
        self.track_mods(m0, mods)
        p = self.dmg_pend
        if p:
            if re.search(r'critical hit', m0, re.I):
                p['crit'] = True
            if re.search(r'missed|avoided|unaffected|doesn.t affect|protected itself|but it failed', m0, re.I):
                p['miss'] = True
        um = re.match(r"([A-Za-z0-9_\-]{2,12})'s (.+?) used (.+?)!$", m0)
        # the text box types itself out and is read several times: one use per player, move and turn (a repeat read must not end the hit)
        if um and any(u['who'].lower() == um.group(1).lower() and u['move'] == um.group(3).strip() and u['turn'] == self.turn for u in self.used):
            return
        foe_used = not um and re.match(r"(?:The opposing )?[A-Z].+? used .+?!$", m0)
        if um or foe_used or re.search(r'fainted|is weak|was caught|turn ended|cheered', m0, re.I):
            self.close_hit()
        if not um:
            return
        who, mon_text, move = um.group(1), um.group(2), um.group(3).strip()
        self.used = (self.used + [dict(who=who, move=move, turn=self.turn)])[-40:]
        self.count_pp(who, move)
        mon = self.who_mon(who)
        if mon and self.foe and self.foe_hp is not None:
            self.dmg_pend = dict(t=round(time.time(), 1), fight=self.fight_no, turn=self.turn, who=who, me=bool(self.my_name and who.lower() == self.my_name.lower()),
                                 mon=mon, mon_text=mon_text, move=move, foe=self.foe, hp0=round(self.foe_hp, 3), weather=getattr(self, 'weather', None),
                                 terrain=getattr(self, 'terrain', None), crit=False, miss=False,
                                 # what changes the damage, all read off the battle log: the page's calc applies them (damageCheck)
                                 atk_st={k: v for k, v in mods['stages'].get(who.lower(), {}).items() if k in ('atk', 'spa') and v},
                                 foe_st={k: v for k, v in mods['stages'].get('foe', {}).items() if k in ('def', 'spd') and v},
                                 burned=who.lower() in mods['burned'],
                                 helped=self.turn in mods['helped'].get(who.lower(), []), help_unsure=self.turn in mods['helped'].get('?', []),
                                 screens=[k for k, t in mods['screens'].items() if self.turn - t < 5])

    @staticmethod
    def new_mods():
        """What this fight's battle log says changes damage: stat stages per player ('foe' for the foe), burns, Helping Hand
        (player -> turns it boosted them), and the foe's own screens (kind -> turn put up)."""
        return dict(stages={}, burned=set(), para=set(), helped={}, screens={}, seen=[], nullified=False, abil_back=set(), item_gone=set(),
                    status={}, confused=set())

    STAT_KEY = {'attack': 'atk', 'defense': 'def', 'sp.atk': 'spa', 'spatk': 'spa', 'sp.def': 'spd', 'spdef': 'spd', 'speed': 'spe'}

    TEAM_WORDS = r"(?:team|teammates?|allies|allied|ally)"

    def team_keys(self):
        """Lower-cased names of everyone on our side (the keys fight stages use), you included."""
        names = {n.lower() for n in (self.pick.get('players') or []) if n}
        if self.my_name:
            names.add(self.my_name.lower())
        return sorted(names) or ['?team']

    def team_stat_line(self, m0):
        """[(stat, stages)] for a log line that changes the stats of the whole team, else None. The wording is not confirmed, so this
        accepts a team word (team, allies, allied Pokemon) next to a stat name and a rose/fell verb, or 'stats' for all of them."""
        if re.search(r"opposing|\bfoe\b", m0, re.I) or not re.search(self.TEAM_WORDS, m0, re.I):
            return None
        vm = re.search(r"\b(rose|raised|boosted|increased|fell|lowered|dropped|reduced|harshly|severely)\b", m0, re.I)
        if not vm:
            return None
        up = vm.group(1).lower() in ('rose', 'raised', 'boosted', 'increased')
        adv = re.search(r"\b(sharply|drastically|harshly|severely)\b", m0, re.I)
        n = (3 if adv and adv.group(1).lower() in ('drastically', 'severely') else 2 if adv else 1) * (1 if up else -1)
        stats = [self.STAT_KEY[k.lower().replace(' ', '')] for k in re.findall(r"Attack|Defense|Sp\. ?Atk|Sp\. ?Def|Speed", m0, re.I) if k.lower().replace(' ', '') in self.STAT_KEY]
        if not stats and re.search(r"\bstats\b", m0, re.I):
            stats = ['atk', 'def', 'spa', 'spd', 'spe']
        return [(x, n) for x in dict.fromkeys(stats)] or None

    def track_mods(self, m0, mods):
        # one line can be read twice (it types itself out, and comes back after other reads): count each line once per turn
        key = (m0, self.turn)
        if key in mods['seen']:
            return
        if re.search(r'stat changes|shockwave|nullif', m0, re.I):
            # the foe's shockwave wipes OUR side's stat changes (you and your allies), never the foe's own
            mods['stages'] = {k: v for k, v in mods['stages'].items() if k == 'foe'}
            if re.search(r'abilit', m0, re.I):
                mods['nullified'], mods['abil_back'] = True, set()    # and switches our abilities off until that Pokemon faints
            mods['seen'].append(key)
            return
        # a team-wide change ("Max Airstream raised your team's Speed!", "The Attack of your allies fell!"): every player on our side
        tm = self.team_stat_line(m0)
        if tm:
            mods['seen'].append(key)
            keys = self.team_keys()
            for stat, n in tm:
                for who in keys:
                    st = mods['stages'].setdefault(who, {})
                    st[stat] = max(-6, min(6, st.get(stat, 0) + n))
            return
        sm = re.match(r"^(?:([A-Za-z0-9_\-]{2,12})'s .+?|(?:The opposing )?(.+?))'s (Attack|Defense|Sp\. ?Atk|Sp\. ?Def|Speed)"
                      r"(?: (harshly|severely))? (rose|fel{1,2})(?: (sharply|drastically))?!", m0, re.I)
        bd = re.match(r"^([A-Za-z0-9_\-]{2,12})'s .+? cut its own HP and maximi[sz]ed its Attack", m0, re.I)
        if sm or bd:
            mods['seen'].append(key)
            who = (bd.group(1) if bd else sm.group(1) or 'foe').lower()
            if bd:
                stat, n = 'atk', 12
            else:
                stat = self.STAT_KEY.get(sm.group(3).lower().replace(' ', ''), None)
                adv = (sm.group(4) or sm.group(6) or '').lower()
                n = (3 if adv in ('drastically', 'severely') else 2 if adv in ('sharply', 'harshly') else 1) * (1 if sm.group(5).lower() == "rose" else -1)
            if stat:
                st = mods['stages'].setdefault(who, {})
                st[stat] = max(-6, min(6, st.get(stat, 0) + n))
            return
        # a status from the battle text, the foe's too (its label is read as well, but this comes first): "Nidoking was burned!",
        # "Ridley's Slowbro fell asleep!". A player's line starts "<name>'s <Pokemon>"; the foe's has no owner.
        sm2 = re.match(r"^(?:The opposing )?(.+?) (was burned|(?:is|was) paralyzed|was badly poisoned|was poisoned|fell asleep|is fast asleep|slept and became healthy"
                       r"|(?:was|is) frozen solid|woke up|thawed out|was cured|cured its|.*status returned to normal|.*burn was healed|became confused|is confused"
                       r"|snapped out of (?:its|her|his) confusion)", m0, re.I)
        if sm2:
            head, what = sm2.group(1), sm2.group(2).lower()
            # whose: a player's name before "'s" (the lobby's names); else the foe ("Uxie's burn was healed!" is the foe's)
            pm_ = re.match(r"^([A-Za-z0-9_\-]{2,12})'s\b", head)
            names = {n.lower() for n in (self.pick.get('players') or [])} | ({self.my_name.lower()} if self.my_name else set())
            who = pm_.group(1).lower() if pm_ and (pm_.group(1).lower() in names or (not names and ' ' in head)) else 'foe'
            stt = mods.setdefault('status', {})
            conf = mods.setdefault('confused', set())
            new = ('brn' if 'burned' in what else 'par' if 'paralyzed' in what else 'tox' if 'badly' in what else 'psn' if 'poisoned' in what
                   else 'slp' if re.search(r'asleep|slept', what) else 'frz' if 'frozen' in what else None)
            if 'confus' in what:
                (conf.discard if 'snapped' in what else conf.add)(who)
            elif new:
                stt[who] = new
            else:
                stt.pop(who, None)        # woke up, thawed out, cured
            if who == 'foe':
                if 'confus' not in what:
                    self.foe_status, self.foe_miss = ({'tox': 'psn'}.get(new, new) if new else None), 0
            else:
                (mods['burned'].add if stt.get(who) == 'brn' else mods['burned'].discard)(who)
                (mods.setdefault('para', set()).add if stt.get(who) == 'par' else mods.setdefault('para', set()).discard)(who)
        # a faint ends it all for that player (the Pokemon comes back at full HP, no status, no stat changes); a cure ends the burn
        pm = re.match(r"^([A-Za-z0-9_\-]{2,12})'s .+? is paralyzed", m0, re.I)
        if pm:
            mods.setdefault('para', set()).add(pm.group(1).lower())
        fm = re.match(r"^([A-Za-z0-9_\-]{2,12})'s .+? (fainted|was cured|.*cured its burn)", m0, re.I)
        if fm:
            mods['burned'].discard(fm.group(1).lower())
            mods.setdefault('status', {}).pop(fm.group(1).lower(), None)
            if fm.group(2).lower() == 'fainted':
                mods.setdefault('confused', set()).discard(fm.group(1).lower())
            mods.setdefault('para', set()).discard(fm.group(1).lower())
            if fm.group(2).lower() == 'fainted':
                mods['stages'].pop(fm.group(1).lower(), None)
                mods.setdefault('abil_back', set()).add(fm.group(1).lower())
        # a held item used up (Unburden): "Ridley's Araquanid restored its health using its Sitrus Berry!", "...ate its ... Berry!"
        im = re.match(r"^([A-Za-z0-9_\-]{2,12})'s .+? (?:ate its|used its|using its|consumed its) ", m0, re.I) or \
            re.search(r"Gem strengthened ([A-Za-z0-9_\-]{2,12})'s", m0, re.I)
        if im:
            mods.setdefault('item_gone', set()).add(im.group(1).lower())
        # "Sophie's Bellossom is ready to help Dedenne!": the game names the Pokemon helped, so find whose it is
        hm = re.search(r"ready to help (?:([A-Za-z0-9_\-]{2,12})'s )?(.+?)!?$", m0, re.I)
        if hm:
            mods['seen'].append(key)
            who = hm.group(1)
            if not who:
                sp = re.sub(r'[^a-z]', '', hm.group(2).lower())
                mine = {k: v for k, v in (self.pick.get('picks') or {}).items()}
                if self.my_name and self.me:
                    mine[self.my_name] = self.me
                who = next((k for k, v in mine.items() if re.sub(r'[^a-z]', '', (NAME_OF.get(v) or '').lower()) == sp), None)
            mods['helped'].setdefault((who or '?').lower(), []).append(self.turn)
        sc = re.match(r"^(Reflect|Light Screen|Aurora Veil) made the opposing", m0, re.I)
        if sc:
            mods['screens'][{'reflect': 'reflect', 'light screen': 'light', 'aurora veil': 'veil'}[sc.group(1).lower()]] = self.turn

    def mods_view(self):
        """This fight's stat stages, burns, paralysis, Helping Hand this turn and the foe's screens (turns left), for the page."""
        m = self.__dict__.get('fight_mods')
        if not isinstance(m, dict) or 'stages' not in m or not self.fight_no:
            return None
        return dict(stages={k: {s: v for s, v in st.items() if v} for k, st in m['stages'].items() if any(st.values())},
                    burned=sorted(m['burned']), para=sorted(m.get('para', ())),
                    helped=sorted(k for k, t in m['helped'].items() if self.turn in t and k != '?'),
                    screens={k: 5 - (self.turn - t) for k, t in m['screens'].items() if self.turn - t < 5},
                    nullified=bool(m.get('nullified')), abil_back=sorted(m.get('abil_back', ())), item_gone=sorted(m.get('item_gone', ())),
                    status={k: v for k, v in m.get('status', {}).items() if k != 'foe'}, confused=sorted(m.get('confused', ())))

    def close_hit(self):
        """The hit being measured is over (the next move, a faint, the catch): what the foe's HP bar lost is its damage."""
        p, self.dmg_pend = getattr(self, 'dmg_pend', None), None
        if not p or self.foe_hp is None or self.foe != p['foe']:
            return
        p['hp1'] = round(self.foe_hp, 3)
        p['ko'] = p['hp1'] <= 0.01      # the bar emptied: the hit may have been bigger than what was left
        self.dmg_obs = (getattr(self, 'dmg_obs', []) + [p])[-400:]
        self.dmg_count = getattr(self, 'dmg_count', 0) + 1
        event('hit', who=p['who'], move=p['move'], hp0=p['hp0'], hp1=p['hp1'])
        if A.log:
            try:
                os.makedirs(A.log, exist_ok=True)
                with open(os.path.join(A.log, 'damage_obs.jsonl'), 'a', encoding='utf-8') as fh:
                    fh.write(json.dumps(p) + '\n')
            except Exception:
                pass

    def spend_pp(self, msg):
        """'Ash's Clefable used Dazzling Gleam!': take its PP off at once (2 against the boss's Pressure), so the advice
        moves on to another move the turn a move runs dry (run 10: the menu read alone came too late, or not at all)."""
        if not self.my_name or not self.moves:
            return
        m = re.match(r"%s's .+? used (.+?)!" % re.escape(self.my_name), msg, re.I)
        if not m:
            return
        used = re.sub(r'[^a-z]', '', m.group(1).lower())
        key = (self.fight_no, self.turn)
        if getattr(self, 'pp_spent', None) == key:
            return                     # the same line read twice (it types itself out)
        best, bs = None, 0.0
        for r in self.moves:
            for n in (r.get('name'), r.get('shown'), r.get('base')):
                if n:
                    sc = difflib.SequenceMatcher(None, used, re.sub(r'[^a-z]', '', n.lower())).ratio()
                    if sc > bs:
                        best, bs = r, sc
        if best is None or bs < 0.8 or best.get('pp') is None:
            return
        self.pp_spent = key
        best['pp'] = max(0, best['pp'] - (2 if self.fight_no >= 4 else 1))
        i = self.moves.index(best)
        okd = self.__dict__.setdefault('pp_ok', {})
        okd[(self.me, i, best.get('max'))] = (best['pp'], None, 0)
        event('pp_spent', move=m.group(1), left=best['pp'])
        self.bump()

    MAX_TYPE = dict(Flare='fire', Geyser='water', Overgrowth='grass', Lightning='electric', Darkness='dark', Wyrmwind='dragon', Quake='ground',
                    Flutterby='bug', Mindstorm='psychic', Knuckle='fighting', Phantasm='ghost', Hailstorm='ice', Rockfall='rock',
                    Airstream='flying', Ooze='poison', Steelspike='steel', Starfall='fairy', Strike='normal', Guard=None)
    SELF_TARGETS = ('user', 'users-field', 'user-and-allies', 'ally', 'user-or-ally', 'entire-field')

    def count_pp(self, who, move):
        """'Kit's Wigglytuff used Sweet Kiss!': count its PP for everyone, not only you (Pressure: 2 PP for a move aimed at the foe).
        A Max Move spends the PP of the Pokemon's move of that type (a guess when it has two). Shown in the Team panel."""
        mid = self.who_mon(who)
        mon = next((x for x in DEX.rentals + DEX.bosses if x['id'] == mid), None)
        if not mon:
            return
        mx = re.match(r'(?:G-)?Max (.+)', move)
        if mx:
            t = self.MAX_TYPE.get(mx.group(1).strip(), 'x')
            if t == 'x':
                return
            cand = [n for n in mon['moves'] if n in DEX.moves and ((t is None and DEX.moves[n]['cat'] == 'status') or (t and DEX.moves[n]['type'] == t and DEX.moves[n]['cat'] != 'status'))]
            name = cand[0] if cand else None
            selfish = t is None
        else:
            name = DEX.move(move)
            selfish = bool(name) and DEX.moves[name].get('target') in self.SELF_TARGETS and name not in ('Imprison', 'Snatch')
        if not name or name not in mon['moves']:
            return
        foe = next((x for x in DEX.rentals + DEX.bosses if x['id'] == self.foe), None)
        cost = 2 if foe and foe.get('ability') == 'Pressure' and not selfish else 1
        e = self.team_pp.get(who.lower())
        if not e or e['mon'] != mid:
            e = self.team_pp[who.lower()] = dict(mon=mid, spent={})
        e['spent'][name] = e['spent'].get(name, 0) + cost
        event('pp_count', who=who, move=name, cost=cost, spent=e['spent'][name])
        self.bump()

    def auto_boss_type(self):
        """The boss's type as read: the map's "strong X-type reaction", else the boss label at the top of the map."""
        lab = difflib.get_close_matches((self.lair_types.get((3, 0)) or '').lower(), BOSS_TYPES, 1, 0.6)
        return getattr(self, 'boss_type', None) or (lab[0] if lab else None)

    def boss_cands(self, b):
        """The legendaries this den can hold. Known outright when you picked one on the boss list (or once it appears). With
        "Anything is fine" or a friend's lobby only its type is known (the map's top label, "strong X-type reaction"): every
        legendary of that type, the ones the boss list offered first."""
        bt = self.ctl.get('boss_type') or self.auto_boss_type()   # set by hand wins
        mons = {m['id']: m for m in DEX.bosses}
        cb = self.ctl.get('boss')
        unknown = self.boss_unknown or bool(self.ctl.get('boss_unknown'))
        if self.fight_no >= 4 and self.foe in mons:
            return [self.foe]         # it is on screen
        if unknown:
            cb = None                 # set "unknown" (or "Anything is fine"): nothing picked before counts
        if cb and (not bt or cb not in mons or bt in mons[cb]['types']):
            return [cb]               # (a boss left over from an earlier run, in a friend's lobby, fails the type check)
        known = [] if unknown else (self.bosses or b.get('bosses', []) or [])
        # the host's game (set on the console page): the other version's legendaries can't be in this den
        game = self.ctl.get('game')
        other = set().union(*(v for k, v in GAME_ONLY.items() if k != game)) if game in GAME_ONLY else set()
        inGame = lambda ids: [x for x in ids if not (x in mons and mons[x]['name'] in other)]
        if not bt:
            return known if len(known) <= 1 else (inGame(known) or known)
        fit = [x for x in known if x in mons and bt in mons[x]['types']]
        if len(fit) == 1 and len(known) == 1:
            return fit
        if fit:
            return fit if len(fit) == 1 else (inGame(fit) or fit)
        allT = [m['id'] for m in DEX.bosses if bt in m['types']]
        return inGame(allT) or allT

    def got_boss_rows(self, t):
        rows = []
        for x in t:
            if 'anything' in x.lower():
                rows.append(None)
            else:
                m = DEX.species(x, DEX.bosses) if x else None
                rows.append(m['id'] if m else '?')
        if rows != self.boss_rows:
            self.boss_rows = rows
            return True
        return False

    def got_pick(self, r, slots):
        p = self.pick
        pl = list(r['players'] or p.get('players') or [])
        me = next((x for x in pl if self.my_name and x.lower() == self.my_name.lower()), None)
        if me:
            # you first, then the others in the order the game's fight panels show them: the draft order starting after you
            # (Dec 13: on a friend's console Ridley, Catherine, Nicki drafted as 1, 3, 4 showed as Catherine, Nicki, Ridley)
            i = pl.index(me)
            pl = pl[i:] + pl[:i]
        p['players'] = pl
        # the left panel names only the species: use the form of the card it came from (Alolan Dugtrio, not Dugtrio)
        seen = list(self.cards.values()) + [o['id'] for o in r['options']] + [o['id'] for o in p['offer']]
        for who, mid in r['picks'].items():
            nm = NAME_OF.get(mid)
            p['picks'][who] = next((c for c in seen if NAME_OF.get(c) == nm), mid)
        if r['decider'] and p.get('decider') and r['decider'] != p['decider'] and p.get('offer') and r['options']:
            # the decider moved on: the card that left the offer is what the previous decider took (CPUs pick fast,
            # often before the left panel is read)
            gone = [o['id'] for o in p['offer'] if o['id'] not in [x['id'] for x in r['options']]]
            prev = next((x for x in p.get('players') or [] if x.lower() == p['decider'].lower()), p['decider'])
            if len(gone) == 1 and prev not in p['picks']:
                p['picks'][prev] = gone[0]
                event('pick_inferred', who=prev, mon=gone[0])
        p['decider'] = r['decider']
        if r['options']:
            p['offer'] = r['options']
        for o in r['options']:
            if o.get('slot') is not None:
                self.cards[str(o['slot'])] = o['id']
        taken = {NAME_OF.get(x) for x in p['picks'].values()}
        self.cards = {k: v for k, v in self.cards.items() if NAME_OF.get(v) not in taken}
        return True

    LOBBY_UI = re.compile(r'invite|waiting|ready|link|code|search|player|cancel|start|adventure|dynamax|communicat|please|stand|pok.mon|'
                          r'others|would|like|join|back|ok\b|yes|no\b|members?|max lair|\d', re.I)

    def got_lobby(self, words):
        """A lobby frame. With "Waiting..." or "Ready to go" on it, people are being invited: the short single words around them
        are candidate player names (only those that show up on the draft count as real players)."""
        lb = self.lobby
        lb['reads'] = lb.get('reads', 0) + 1
        txt = ' '.join(words).lower()
        if re.search(r'waiting|ready to go', txt):
            lb['mode'] = 'invite'
            for w in words:
                w = w.strip(' .')
                if 2 <= len(w) <= 12 and ' ' not in w and not self.LOBBY_UI.search(w) and w not in lb['names']:
                    lb['names'].append(w)
            return True
        if lb['mode'] is None and re.search(r"don.?t invite", txt):
            lb['mode'] = 'menu'      # the invite menu was on; which choice was made shows only if the waiting list follows
            return True
        return False

    def got_items(self, t):
        import difflib
        names = [bridge.norm(n) for n in bridge.ITEM_NAMES]
        out = []
        for x in t:
            hit = difflib.get_close_matches(bridge.norm(x), names, 1, 0.75) if x else None
            out.append(next(n for n in bridge.ITEM_NAMES if bridge.norm(n) == hit[0]) if hit else None)
        if any(out) and out != self.items:
            self.items = out
            self.item_visits = getattr(self, 'item_visits', 0) + 1
            return True
        return False

    def set_me(self, mid, why, fresh=False):
        """`fresh`: a Pokemon you just took (the catch, the scientist) comes at full HP and PP. Its HP is unknown until its first
        menu, not the last Pokemon's (Dec 16: after taking Bouffalant, the old Pokemon's 40/166 made the scientist say trade)."""
        mon = next((x for x in DEX.rentals + DEX.bosses if x['id'] == mid), None)
        if not mon or mid == self.me:
            return
        self.me_prev = self.me
        self.me, self.me_name = mid, mon['name']
        self.moves, self.base_moves = [], []
        if fresh:
            self.hp = self.hpmax = None
        if self.my_name:
            self.pick.setdefault('picks', {})[self.my_name] = mid
        event('me_set', mon=mid, why=why)

    def got_swap(self, cards, msg):
        s = dict(mine=cards[0], new=cards[1], msg=msg)
        if (self.swap or {}).get('new') != cards[1]:
            self.swap_keep, self.swap_taken = False, None          # a new catch: nobody has said anything about it yet
        if re.search(r'decided to keep', msg or '', re.I):
            self.swap_keep, self.take_pend = True, None     # "You all decided to keep pressing forward with your current Pokemon!"
        if cards[0] and cards[0] != self.me:
            self.set_me(cards[0], 'swap screen: your card')     # the top card is the Pokemon you have now
        if self.fight_no:
            self.results.setdefault(str(self.fight_no), {}).update(state='won', caught=True)
        # "Kit decided to take the newly caught Whimsicott with them!": that player now has it (forms come from the card)
        m = re.search(r'(.+?) decided to take the newly caught (.+?) with', msg or '')
        if m and msg != (self.swap or {}).get('msg'):
            who, got = m.group(1).strip(), cards[1]
            if not got:
                sp = DEX.species(m.group(2))
                got = sp and sp['id']
            pl = self.pick.get('players') or []
            hit = difflib.get_close_matches(who, pl, 1, 0.7) if pl else []
            who = hit[0] if hit else who
            if got and who and self.my_name and who == self.my_name:
                self.set_me(got, 'swap text: you took it', fresh=True)
                self.take_pend = None
            elif got and who:
                self.take_pend = None       # someone else took it
            if got and who:
                self.pick.setdefault('picks', {})[who] = got
                event('team_swap', who=who, mon=got); self.fresh_mon(who)
                self.swap_taken = who       # the choice is made: the page says who took it instead of advising again
        if cards[1] and self.fight_no:
            n = str(self.fight_no)
            old = self.foes.get(n)
            if old and old != cards[1] and NAME_OF.get(old) == NAME_OF.get(cards[1]):
                # the swap card's moves tell the form (Dec 13: the fight read Mr. Mime, the card showed Galarian Mr. Mime): the card wins,
                # and the silhouette saved under the wrong form moves to the right one
                self.foes[n] = cards[1]
                if self.foe == old:
                    self.foe = cards[1]
                event('foe_form', fight=self.fight_no, was=old, now=cards[1], why='swap card')
                threading.Thread(target=relabel, args=(self.fight_no, old, cards[1]), daemon=True).start()
            self.foes.setdefault(n, cards[1])
        s['taken_by'] = getattr(self, 'swap_taken', None)
        if s != self.swap:
            self.swap = s
            return True
        return False

    def swap_view(self):
        """The swap state for the page. Once you have chosen "I want to swap" (the take is pending for 1.5 s, then your
        Pokemon becomes the new one) the choice is made: say so at once, so the card never compares the new Pokemon with itself."""
        sw = self.swap
        if not sw or sw.get('taken_by') or getattr(self, 'swap_keep', False):
            return sw
        if getattr(self, 'take_pend', None) and self.take_pend[1] == sw.get('new'):
            pl = self.pick.get('players') or []
            return dict(sw, taken_by=self.my_name or (pl[0] if pl else 'You'))
        return sw

    # the state the pages read (same shape as run.py's, so core/logic.js works unchanged) ------------------------------------
    def snapshot(self, bstate):
        v = self.view
        screen = KIND_TO_SCREEN.get(v['kind'], 'other')
        if screen == 'pick' and self.fight_no and not getattr(self, 'draft_real', False):
            screen = 'battle' if self.phase == 'battle' else 'other'     # a flash of "draft" in a run (after "Communicating...", the catch)
        if screen == 'caught' and self.fight_no < 4 and (self.results.get(str(self.fight_no)) or {}).get('state') == 'fighting' and self.phase != 'lost':
            screen = 'battle'      # the end screen mid-fight is an animation (enter() ignores it too)
        b = bstate or {}
        if screen == 'other' and b.get('screen') in ('scientist', 'lost', 'end') and time.time() - b.get('updated', 0) < 3:
            screen = b['screen']
        if screen == 'route' and time.time() - self.scientist_t < 20:
            screen = 'scientist'
        moves = [dict(m) for m in self.moves]
        battle = None
        nxt = self.next_foe if self.fresh and self.next_foe else None    # the next foe's intro, before its first menu
        if self.fight_no or nxt:
            battle = dict(foe=nxt or self.foe, foe_hp=None if nxt else getattr(self, 'foe_hp', None), me=self.me, hp=self.hp, hpmax=self.hpmax, moves=moves, move_menu=v['kind'] == 'move_menu',
                          cmd_menu=v['kind'] == 'cmd_menu', max_moves=bool(v.get('maxed')) and v['kind'] == 'move_menu',
                          dynamax_pos=dict(x=S.DMAX_BTN[0], y=S.DMAX_BTN[1]), msg=self.msg, t=self.battle_t)
        st = dict(screen=screen, updated=v['t'], seq=self.seq, run_no=getattr(self, 'run_no', 0), fight_no=self.fight_no, bosses=self.boss_cands(b), boss_type_auto=self.auto_boss_type(),
                  pick=self.pick, battle=battle,
                  fight=dict(turn=self.turn, turn_hp=getattr(self, 'turn_hp', {}), choosing=bool(self.in_cmd), dynamax=dict(ready=self.dyn['ready'], me_active=self.dyn['me_active'], mate=self.dyn.get('mate'), turn=(self.turn - self.dyn['start'] + 1) if self.dyn.get('start') is not None else None), foe_status=self.foe_status, terrain=getattr(self, 'terrain', None), weather=getattr(self, 'weather', None), weak=bool(getattr(self, 'twice', False)), log=self.log[-8:], used=getattr(self, 'used', []), mods=self.mods_view(),
                             me_down=self.me_down(), down=sorted(self.down)),
                  route=dict(b.get('route') or dict(labels=[]), hearts=self.hearts()), map=b.get('map'), party=self.party(b),
                  encounter=dict(kind='backpacker', offer=self.items, cursor=v.get('cursor'), visit=getattr(self, 'item_visits', 1)) if screen == 'items' and self.items else b.get('encounter'),
                  swap=self.swap_view(), catch=None, sil_checks=self.sil_checks, genders=self.genders, mon_gender=self.mon_gender, lobby=self.lobby, results=self.results,
                  phase='scientist' if screen == 'scientist' else self.phase,
                  taken=[self.chosen.get(str(f)) for f in range(3)], glow=[self.glow.get(str(f)) for f in range(3)])   # (screen was already turned into 'scientist' above: run 10 showed nothing)
        st['team_pp'] = self.team_pp
        rh = (b.get('route') or {}).get('hearts')
        if v['kind'] == 'map' and isinstance(rh, int) and 0 < rh <= 4:
            self.map_hearts = rh
            st['route']['hearts'] = self.hearts()
        if isinstance(st['map'], dict) and isinstance(st['map'].get('lair'), dict):
            # which types the silhouette library covers completely (a silhouette of every rental of that type): only then may a guess be
            # trusted enough to put a Pokemon on the route (logic.js)
            st['map'] = dict(st['map'], lair=dict(st['map']['lair'], cover=library_cover(), depth=library_depth()))
        if isinstance(st['map'], dict):
            # the map reader keeps re-reading the rows each time the map shows, and a later, zoomed view can shift them (fight 1's
            # Normal path once showed as Fire): keep the first full read of this run (taken while the map is on screen)
            rows = st['map'].get('rows') or []
            full = len(rows) >= 3 and [len(r) for r in rows[:3]] == [2, 4, 4] and all(c.get('type') for r in rows[:3] for c in r)
            lt = self.lair_types
            shape = [(f, k) for f, n in enumerate((2, 4, 4, 1)) for k in range(n)]
            settled = lair_final()
            if self.map_rows is None and settled and all(fk in lt for fk in shape):
                # the stitched map's labels (the live reader misreads more and can shift rows)
                self.map_rows = [[{'type': lt[(f, k)]} for k in range(n)] for f, n in enumerate((2, 4, 4, 1))]
                event('map_rows', rows=[[c.get('type') for c in r] for r in self.map_rows], src='stitched map')
            if self.map_rows is None and settled and full and sum(fk in lt for fk in shape) >= 8:
                # a label the stitched map lost (run 9: 3C cut by a seam): that one from the live reader
                self.map_rows = [[{'type': lt.get((f, k)) or (rows[f][k].get('type') if f < len(rows) and k < len(rows[f]) else None)} for k in range(n)]
                                 for f, n in enumerate((2, 4, 4, 1))]
                if all(c['type'] for r in self.map_rows for c in r):
                    event('map_rows', rows=[[c.get('type') for c in r] for r in self.map_rows], src='stitched map + live labels')
                else:
                    self.map_rows = None
            fights = [fk for fk in shape if fk[0] < 3]
            if self.map_rows is None and settled and sum(fk in lt for fk in fights) >= 8:
                # a label or two the OCR could not read (a friend's capture, Dec 12: 3B missed in every run, so no map at all): show the
                # map anyway, the live reader's type where it has one, else unknown ("?"); the route advice rates an unknown fight as average
                def live(f, k):
                    return rows[f][k].get('type') if f < len(rows) and k < len(rows[f]) and len(rows[f]) == (2, 4, 4, 1)[f] else None
                self.map_rows = [[{'type': lt.get((f, k)) or live(f, k)} for k in range(n)] for f, n in enumerate((2, 4, 4, 1))]
                miss = ['%d%s' % (f + 1, 'ABCD'[k]) for f, n in enumerate((2, 4, 4, 1)) for k in range(n) if not self.map_rows[f][k]['type']]
                event('map_rows', rows=[[c.get('type') for c in r] for r in self.map_rows], src='stitched map, some labels unread', missing=miss)
            if self.map_rows is None and settled and full and not lt and (v['kind'] == 'map' or time.time() - getattr(self, 'map_t', 0) < 15):
                self.map_rows = [[dict(c) for c in r] for r in rows]
                event('map_rows', rows=[[c.get('type') for c in r] for r in rows])
            if self.map_rows is None:
                st['map'] = dict(st['map'], rows=[])    # a part-read map puts types in the wrong rows (the boss's at 2B): none until whole
            if self.map_rows is not None:
                st['map'] = dict(st['map'], rows=self.map_rows)
            st['lair'] = st['map'].get('lair')
        st['age'] = round(time.time() - v['t'], 2) if v['t'] else None
        return st

    def party(self, b):
        """Each player's HP (draft order, you first): in a fight from your own HP and the teammates' panels, else the map's party panel."""
        out = [dict(p) if isinstance(p, dict) else {} for p in (b.get('party') or [])]    # an unread panel is None (Dec 12 crash)
        while len(out) < 4:
            out.append({})
        # HP carries from fight to fight, so the fight menus' readings stay good on the map; the map's own panel only fills gaps
        # ...except once the map has been up since the last fight: its panel then shows berries and fainted Pokemon healed
        on_map = getattr(self, 'map_t', 0) > self.battle_t + 2 and any(p.get('hp') is not None for p in out[:4])
        if self.fight_no and on_map:
            if out[0].get('hp') is not None and self.hpmax:
                self.hp = int(round(out[0]['hp'] * self.hpmax))      # carried into the next fight until its menu is read
            for i in range(3):
                if out[i + 1].get('hp') is not None and i < len(self.mates_hp):
                    self.mates_hp[i] = out[i + 1]['hp']
        if self.fight_no and not on_map:
            if self.hpmax and self.hp is not None:
                out[0]['hp'] = self.hp / self.hpmax
            for i, v in enumerate(self.mates_hp):
                if v is not None:
                    out[i + 1]['hp'] = v
        names = self.pick.get('players') or []
        for i, p in enumerate(out[:4]):
            n = names[i] if i < len(names) else None
            if n and n in self.down:
                p['hp'], p['down'] = 0.0, True
        return out[:4]

    def memo(self):
        mv = [m for m in self.moves if m.get('name')] or []
        return dict(moves=mv, cards=dict(self.cards), me=self.me, cal=getattr(self, 'cal', None))


RUN = Run()
LOG_F = None


_REPORTED = {}


def report(where, e):
    """Print an error with its traceback to the terminal (the same error once a minute at most), so nothing fails silently."""
    import traceback
    key = (where, repr(e)[:200])
    if time.time() - _REPORTED.get(key, 0) < 60:
        return
    _REPORTED[key] = time.time()
    print('ERROR in %s: %r' % (where, e))
    traceback.print_exc()
    event('error', where=where, error=repr(e)[:300], trace=traceback.format_exc()[-1500:])


def watchdog():
    """If the console's state stays locked for 15 s, something is stuck: print where every thread is (and save it to diag/hang.txt)."""
    import faulthandler
    last = 0.0
    while True:
        time.sleep(5)
        if RUN.lock.acquire(timeout=15):
            RUN.lock.release()
            continue
        if time.time() - last < 300:
            continue
        last = time.time()
        print('The console looks stuck (its state has been locked for 15 s). Where each part is now:')
        faulthandler.dump_traceback(all_threads=True)
        try:
            if A.log:
                os.makedirs(A.log, exist_ok=True)
                with open(os.path.join(A.log, 'hang.txt'), 'a', encoding='utf-8') as fh:
                    fh.write('\n==== %s\n' % time.strftime('%Y-%m-%d %H:%M:%S'))
                    faulthandler.dump_traceback(fh, all_threads=True)
        except Exception:
            pass


def event(_kind, **kw):
    if not A.log:
        return
    global LOG_F
    try:
        if LOG_F is None:
            os.makedirs(A.log, exist_ok=True)
            LOG_F = open(os.path.join(A.log, 'reader2_log.jsonl'), 'a', encoding='utf-8')
        LOG_F.write(json.dumps(dict(t=time.strftime('%H:%M:%S'), k=_kind, **kw), ensure_ascii=False) + '\n')
        LOG_F.flush()
    except Exception:
        pass


# ---- the reading loop --------------------------------------------------------------------------------------------------------
class Reader2:
    """Classifies every frame; a second thread reads text on the parts that changed, newest job first."""

    def __init__(self, frames):
        self.frames = frames
        self.ocr = Ocr()
        self.jobs = {}
        self.jcv = threading.Condition()
        self.sigs, self.qt, self.settled, self.pend = {}, {}, {}, {}
        self.cand = (None, 0)
        self.last_fightish = 0.0
        self.bridge_img = None
        self.kind_now, self.kind_t, self.other_t, self.last_known = None, 0.0, 0.0, None
        threading.Thread(target=self.classify_loop, daemon=True).start()
        threading.Thread(target=self.ocr_loop, daemon=True).start()
        threading.Thread(target=self.ocr_loop, args=(True,), daemon=True).start()
        self.pick_reader = None
        self.lobby_t = 0.0

    def want(self, key, img, box, prio, edges=False, cut=6.0):
        """Queue a read of `key` when its area changed since it was last read."""
        s = sig(img, box, edges)
        now = time.time()
        if key in self.MSG_KEYS:
            # battle text types itself out: read it once, when it has stopped changing for 80 ms (reading every half-typed line
            # kept the reader busy while whole lines went by: run 13 logged 11 of ~30 lines in fight 1). The count of white
            # letter pixels per line grows with every letter typed.
            g = cv2.cvtColor(img[MSG_LINES[0][1]:MSG_LINES[1][3], MSG_LINES[0][0]:MSG_LINES[0][2]], cv2.COLOR_BGR2GRAY) > 200
            h = MSG_LINES[0][3] - MSG_LINES[0][1]
            s = np.array([int(g[:h].sum()), int(g[h:].sum())])
            if s.sum() < 60:
                self.sigs[key] = self.pend[key] = None     # an empty box: the next line is new even if it looks the same
                return
            moved = lambda a, b: a is None or b is None or int(np.abs(a - b).max()) > 25
            ps = self.pend.get(key)
            if ps is None or moved(ps[0], s):
                self.pend[key] = (s, now)
                return
            if now - ps[1] < 0.08 or not moved(self.sigs.get(key), s):
                return
            self.sigs[key], self.qt[key] = s, now
            with self.jcv:
                self.jobs[key] = (prio, img, s, dict(RUN.view))
                self.jcv.notify_all()
            return
        if not changed(self.sigs.get(key), s, cut):
            # unchanged: read it once more when it has held still for 0.4 s (the first read may have caught it mid-animation)
            if self.settled.get(key) or now - self.qt.get(key, now) < 0.4:
                return
            self.settled[key] = True
        else:
            self.settled[key] = False
        self.sigs[key], self.qt[key] = s, now   # compared against what was last queued, so an unchanged area costs nothing
        with self.jcv:
            self.jobs[key] = (prio, img, s, dict(RUN.view))   # the screen state when this frame was taken
            self.jcv.notify_all()

    def classify_loop(self):
        n = 0
        diag_t = {}
        while True:
            img, n2 = self.frames.get(n)
            if img is None or n2 == n:
                continue
            n = n2
            try:
                self.step(img, diag_t)
            except Exception:
                import traceback
                traceback.print_exc()

    rec = dict(dir=None, t=0.0, sm=None, n=0)

    def record(self, img):
        r, now = self.rec, time.time()
        # 5 frames a second in fights (battle text can be on screen for under a second), 2 elsewhere
        fighting = RUN.fight_no and now - getattr(self, 'last_fightish', 0) < 6
        if now - r['t'] < (0.2 if fighting else 0.5):
            return
        sm = cv2.resize(img, (128, 72), interpolation=cv2.INTER_AREA).astype(np.int16)
        if r['sm'] is not None and float(np.abs(sm - r['sm']).mean()) < 1.0:
            return
        if r['dir'] is None and A.resume:
            r['dir'], r['n'] = resume_dir(A.resume)
        if r['dir'] is None:
            r['dir'] = os.path.join(HERE, 'recordings', time.strftime('%Y%m%d_%H%M%S'))
            os.makedirs(r['dir'], exist_ok=True)
            print('recording to', r['dir'], 'from frame', r['n'] + 1)
        r['t'], r['sm'], r['n'] = now, sm, r['n'] + 1
        cv2.imwrite(os.path.join(r['dir'], '%05d.jpg' % r['n']), img, [cv2.IMWRITE_JPEG_QUALITY, 88])

    def step(self, img, diag_t):
        if A.record and not A.replay:
            self.record(img)
        if True:
            kind, det = S.classify(img)
            c, k = self.cand
            self.cand = (kind, k + 1 if c == kind else 1)
            if self.cand[1] < (1 if A.replay else 2) and kind != 'move_menu':
                return       # one odd frame (a flash, a fade) never changes the screen
            with RUN.lock:
                v = RUN.view
                prev = v['kind']
                ch = False
                if kind != prev:
                    RUN.enter(kind, prev, det)
                    event('screen', kind=kind, prev=prev)
                    ch = True
                cur = det.get('cursor')
                if kind != prev or cur != v.get('cursor') or bool(det.get('maxed')) != v.get('maxed'):
                    ch = True
                v.update(kind=kind, cursor=cur, maxed=bool(det.get('maxed')), t=time.time())
                RUN.frame(kind, det, img)
                if kind == 'move_menu' and v.get('dmax') != RUN.dyn['ready']:
                    v['dmax'], ch = RUN.dyn['ready'], True
                if ch:
                    RUN.bump()
            if kind in FIGHTISH:
                self.last_fightish = time.time()
            # what to read on this screen
            if kind == 'move_menu':
                self.want('moves', img, (1375, 650, 1720, 1060), 0)
                self.want('me', img, (115, 932, 420, 1048), 2)
                self.want('foe', img, FOE_LINE, 3)
            elif kind == 'cmd_menu':
                self.want('me', img, (115, 932, 420, 1048), 1)
                self.want('foe', img, FOE_LINE, 1)
            elif kind == 'battle':
                self.want('msg', img, (160, 885, 1760, 1020), 4)
                self.want('foe', img, FOE_LINE, 5)
            elif kind == 'other' and RUN.fight_no and time.time() - self.last_fightish < 6:
                # mid-fight frames the classifier can't name (stat-change and weather animations over the text box) still carry
                # battle text: read the box too, keeping only whole sentences (run 10 missed lines like these)
                self.want('msg2', img, (160, 885, 1760, 1020), 4)
            elif kind == 'boss_list':
                self.want('boss', img, (1272, 580, 1700, 830), 1)
            elif kind == 'pick' and (not RUN.fight_no or getattr(RUN, 'draft_real', False)):
                self.want('pick', img, (918, 150, 1884, 990), 2, edges=True, cut=2.0)
                self.want('pickp', img, (95, 360, 900, 720), 3)
            elif kind == 'caught':
                self.want('caught', img, (1150, 330, 1730, 930), 2)
            elif kind == 'swap':
                self.want('swap', img, (920, 210, 1870, 760), 1, edges=True, cut=2.0)
                self.want('swapmsg', img, (520, 880, 1120, 1000), 2)
            elif kind == 'items':
                self.want('items', img, (1045, 110, 1300, 530), 1, edges=True, cut=2.0)
            if kind == 'map':
                scrolling = bridge.SCROLL.get('moving')       # the lair's opening scroll is being followed: nothing else is read (a slow PC)
                if not scrolling:
                    self.want('mapmsg', img, (400, 885, 1700, 1030), 4)
                if RUN.fight_no <= 2 and not scrolling and time.time() - RUN.glow_t > 0.08:
                    RUN.glow_t = time.time()
                    RUN.see_glow(img)
                if VIEWS['pic'] is not None and not VIEWS['busy'] and time.time() - VIEWS['t'] > 1.0 and LAIR.get('ok') and not LAIR.get('busy'):
                    VIEWS['busy'], VIEWS['t'] = True, time.time()
                    threading.Thread(target=views_route, args=(img.copy(),), daemon=True).start()
            elif kind == 'other' and self.last_known == 'boss_list' and not RUN.pick.get('players') and time.time() - self.lobby_t > 2.5:
                # between the boss list and the draft: the lobby (Invite Others / Waiting... / Ready to go). Read every word on it
                # now and then; real players are the names seen here that later show up on the draft.
                self.lobby_t = time.time()
                with self.jcv:
                    self.jobs['lobby'] = (6, img, None)
                    self.jcv.notify_all()
            # the map reader (screen bridge) gets the map, the draft and unknown screens away from fights; other frames are blacked out
            if kind != self.kind_now:
                self.kind_now, self.kind_t = kind, time.time()
            # the draft only tells the map reader that a new run starts: its first second is enough
            if kind != 'other':
                self.last_known = kind
            feed = kind == 'map' or (kind == 'pick' and time.time() - self.kind_t < 1.0) or (kind == 'other' and self.last_known == 'map')
            if kind == 'other' and feed:
                # unknown screens (Backpacker, scientist...) are read by the map reader's full-frame OCR: once a second is plenty
                if time.time() - self.other_t < 1.0:
                    feed = None
                else:
                    self.other_t = time.time()
            if feed is not None:
                BRIDGE_FEED.put(img if feed else None)
            if A.log and kind in ('move_menu', 'cmd_menu', 'pick', 'swap', 'catch', 'boss_list', 'caught', 'items') and time.time() - diag_t.get(kind, 0) > 4:
                diag_t[kind] = time.time()
                save_frame(img, kind)

    MSG_KEYS = ('msg', 'msg2')

    def ocr_loop(self, msgs=False):
        """One reader takes the battle text (msgs=True, its own OCR engine), the other everything else: a 1 s move-menu read
        no longer holds up a message that is only on screen for a second (run 10 missed log lines)."""
        ocr = self.ocr if not msgs else Ocr()
        mine = (lambda k: k in self.MSG_KEYS) if msgs else (lambda k: k not in self.MSG_KEYS)
        while True:
            with self.jcv:
                while not any(mine(k) for k in self.jobs):
                    self.jcv.wait()
                key = min((k for k in self.jobs if mine(k)), key=lambda k: self.jobs[k][0])
                _, img, s, *meta = self.jobs.pop(key)
                if not msgs:
                    self.job_view = meta[0] if meta else dict(RUN.view)
            t0 = time.time()
            try:
                ch = self.read(key, img, ocr)
                if ch:
                    with RUN.lock:
                        RUN.bump()
            except Exception as e:
                import traceback
                traceback.print_exc()
                print('read %s: %s' % (key, e))
                self.sigs.pop(key, None)
            dt = time.time() - t0
            if os.environ.get('R2DEBUG'):
                print('read', key, round(dt, 2), FRAMES.n, flush=True)
            if dt > 0.6:
                event('slow', key=key, s=round(dt, 2))

    def read(self, key, img, ocr=None):
        o = ocr or self.ocr
        if key == 'moves':
            t = o.rec(img, move_lines())
            maxed = any(x.lower().startswith('max') for x in t[0::3] if x) or RUN.view.get('maxed')
            with RUN.lock:
                ch = RUN.got_moves(t, bool(maxed))
            if ch:
                event('moves', me=RUN.me, maxed=bool(maxed), rows=[(m['shown'], m['pp'], m['max'], m['eff']) for m in RUN.moves])
            return ch
        if key == 'me':
            t = o.rec(img, ME_LINES)
            with RUN.lock:
                return RUN.got_me(t)
        if key == 'foe':
            t = o.rec(img, [FOE_LINE])
            with RUN.lock:
                return RUN.got_foe(t)
        if key == 'mapmsg':
            t = o.rec(img, MAP_MSG)
            with RUN.lock:
                return RUN.got_map_msg(t)
        if key == 'msg':
            t = o.rec_tight(img, MSG_LINES)
            with RUN.lock:
                return RUN.got_msg(t)
        if key == 'msg2':
            t = o.rec_tight(img, MSG_LINES)
            line = ' '.join(x for x in t if x).strip()
            # short lines are mostly noise, but "A critical hit!" is short and the damage log needs it
            if (len(re.findall(r'[A-Za-z]{2,}', line)) < 3 and not re.search(r'critical hit', line, re.I)) or not re.search(r"[A-Za-z]'s |used |fell|rose|[!.]$", line):
                return False
            with RUN.lock:
                return RUN.got_msg(t)
        if key == 'boss':
            t = o.rec(img, BOSS_LINES)
            with RUN.lock:
                ch = RUN.got_boss_rows(t)
            if ch:
                event('boss_list', rows=RUN.boss_rows)
            return ch
        if key == 'pick':
            t = o.rec(img, PICK_NAME + PICK_MOVES + PICK_DECIDER)
            opts = []
            gs = {}
            for k in range(3):
                mon = card_mon(t[k], t[3 + 4 * k:7 + 4 * k])
                if mon:
                    opts.append(dict(id=mon['id'], name=mon['name'], slot=k))
                    g = GENDERS.guess(img, gender_mod.icon_box(PICK_NAME[k]), mon['dex']) if GENDERS.has_female(mon['dex']) else None
                    if g:
                        gs[mon['id']] = g
            m = re.search(r"(.+?)\s*is deciding", t[-1])
            r = dict(options=opts, decider=m.group(1).strip() if m else None, players=[], picks={})
            with RUN.lock:
                jv = getattr(self, 'job_view', None) or RUN.view   # the cursor on THIS frame, not on the screen now
                if r['decider'] and jv.get('kind') == 'pick' and jv.get('cursor') is not None and RUN.my_name != r['decider']:
                    RUN.my_name = r['decider']     # a cursor on the cards means it is your turn: the one deciding is you
                    event('my_name', name=RUN.my_name)
                RUN.got_pick(r, None)
                RUN.set_genders(gs)
            event('pick', decider=r['decider'], offer=[(x['id'], x['slot']) for x in opts])
            return True
        if key == 'pickp':
            t = o.rec(img, PICK_PLAYERS)
            players, picks = [], {}
            for name, took in zip(t[:4], t[4:]):
                name = name.strip()
                if not re.fullmatch(r"[A-Za-z0-9_ .\-]{2,14}", name):
                    continue
                players.append(name)
                mon = DEX.species(took) if took and 'select' not in took.lower() else None
                if mon:
                    picks[name] = mon['id']
            with RUN.lock:
                RUN.got_pick(dict(options=[], decider=RUN.pick.get('decider'), players=players, picks=picks), None)
            event('pick_players', players=players, picks=picks)
            return True
        if key == 'swap':
            t = o.rec(img, SWAP_NAME + SWAP_MOVES)
            mons = [card_mon(t[k], t[2 + 4 * k:6 + 4 * k], DEX.rentals + DEX.bosses) for k in range(2)]
            cards = [m['id'] if m else None for m in mons]
            gs = {}
            for k, m in enumerate(mons):
                g = GENDERS.guess(img, gender_mod.icon_box(SWAP_NAME[k]), m['dex']) if m and GENDERS.has_female(m['dex']) else None
                if g:
                    gs[m['id']] = g
            with RUN.lock:
                RUN.set_genders(gs)
                ch = RUN.got_swap(cards, (RUN.swap or {}).get('msg', ''))
            if ch:
                event('swap', cards=cards)
            return ch
        if key == 'swapmsg':
            msg = ' '.join(o.rec(img, SWAP_MSG)).strip()
            with RUN.lock:
                cur = RUN.swap or dict(mine=None, new=None)
                ch = RUN.got_swap([cur.get('mine'), cur.get('new')], msg)
            if ch and msg:
                event('swap_msg', msg=msg)
            return ch
        if key == 'caught':
            caps = caught_mod.rows(img)
            gs = [caught_mod.gender(img, *c) for c in caps]
            t = o.rec(img, caught_mod.name_boxes(img, caps)) if caps else []
            with RUN.lock:
                return RUN.got_caught(t, gs)
        if key == 'lobby':
            words = [w['t'] for w in o.det.words(img, (0, 0, img.shape[1], img.shape[0]), 0.5)]
            with RUN.lock:
                ch = RUN.got_lobby(words)
            event('lobby', words=words, mode=RUN.lobby['mode'], names=RUN.lobby['names'])
            if A.log:
                save_frame(img, 'lobby')
            return ch
        if key == 'items':
            t = o.rec(img, ITEM_LINES)
            with RUN.lock:
                ch = RUN.got_items(t)
            if ch:
                event('items', offer=RUN.items)
            return ch
        return False


GUESS_MIN, GUESS_LEAD = 0.60, 0.06     # the battle log names the silhouette's best match only above these (see teach)


def teach(n, foe, attempt=0):
    """After fight n starts, the foe tells which spot of map row n-1 was taken (its type, reachable from the last spot). That spot's
    silhouette is then saved under the foe's name (the library learns from every run on its own), and if the library had guessed another
    Pokemon there, the miss is recorded for the control page."""
    try:
        f = n - 1
        if not 0 <= f <= 2:
            return
        b = bridge_snapshot() or {}
        mp = b.get('map') or {}
        rows, lair = mp.get('rows') or [], mp.get('lair') or {}
        with RUN.lock:
            if RUN.map_rows:
                rows = RUN.map_rows       # the run's latched types (the live reader's rows can be part-read or shifted)
        if len(rows) <= f or not rows[f] or not all(c.get('type') for c in rows[f]):
            if attempt < 4:    # the map's types are not read yet: try again in a little while
                threading.Timer(15.0, teach, args=(n, foe, attempt + 1)).start()
            return
        mon = next((m for m in DEX.rentals + DEX.bosses if m['id'] == foe), None)
        if not mon:
            return
        types = {t.lower() for t in mon['types']}
        cands = [k for k, c in enumerate(rows[f]) if str(c.get('type', '')).lower() in types]
        with RUN.lock:
            gk = RUN.glow.get(str(f))
        if gk is not None:
            if gk in cands or not cands:
                cands = [gk]           # the group's choice, seen on the map
            else:
                event('glow_mismatch', fight=n, glow=gk, cands=cands)
        with RUN.lock:
            prev = RUN.chosen.get(str(f - 1))
        links = lair.get('links') or []
        if prev is not None and f >= 1 and len(links) > f - 1 and links[f - 1] and prev < len(links[f - 1]):
            reach = [k for k in cands if k in (links[f - 1][prev] or [])]
            cands = reach or cands
        if len(cands) != 1:
            if not cands and attempt < 4:
                threading.Timer(15.0, teach, args=(n, foe, attempt + 1)).start()
                return
            event('teach', fight=n, foe=foe, why='path not certain', cands=cands)
            return
        k = cands[0]
        spots = lair.get('spots') or []
        g = spots[f][k] if len(spots) > f and spots[f] and k < len(spots[f]) and spots[f][k] else []
        g = type_fit(g, rows[f][k].get('type'))
        top = g[0] if g else None
        name = FULL_NAME[foe]
        sure = bool(top and top['score'] >= 0.78 and (len(g) < 2 or top['score'] - g[1]['score'] >= 0.06))
        lead = top['score'] - g[1]['score'] if top and len(g) >= 2 else 1.0
        # a Pokemon the library has no silhouette of still gets a best match: a lukewarm one with no clear winner (leave-one-species-
        # out, 2026-12-16: median .57, .03 ahead; a right guess .80, .21 ahead). Below the bar it is "no guess", not a wrong name:
        # 86% of missing Pokemon fall below it, 92% of right guesses stay above.
        guessed = bool(top and top['score'] >= GUESS_MIN and lead >= GUESS_LEAD)
        ok = None
        if guessed:
            gn = str(top['name']).lower()
            ok = gn in (name.lower(), mon['name'].lower())
        chk = dict(fight=n, spot='%d%s' % (n, 'ABCD'[k]), foe=name, guess=top['name'] if guessed else None,
                   score=top['score'] if guessed else None, sure=sure, ok=ok, saved=False)
        if top and not guessed:
            chk['best'], chk['best_score'] = top['name'], top['score']     # for the log: what it would have said
        st = BSTATE['state']
        if st is not None and getattr(st, 'label', None):
            chk['saved'] = bool(st.label(f, k, name))
            views_named(f, k, name)
            if chk['saved']:
                # the silhouette just added to the library, for the control page (to see what it learnt)
                sp = ''.join(ch for ch in name.strip() if ch.isalnum() or ch in " -'.").strip()
                d = os.path.join(LOCAL_SIL, sp)
                pngs = sorted(x for x in os.listdir(d) if x.endswith('.png')) if os.path.isdir(d) else []
                if pngs:
                    chk['img'], chk['lib_n'] = sp + '/' + pngs[-1], len(pngs)
                lf = newest_lair()
                tag = os.path.basename(os.path.dirname(lf)) if lf else None
                for pf in glob.glob(os.path.join(LOCAL_SIL, '_pending', '%s_%d%s_*.png' % (tag, n, 'ABCD'[k]))) if tag else []:
                    os.remove(pf)     # named by the fight itself: no need to ask
        with RUN.lock:
            RUN.chosen[str(f)] = k
            RUN.sil_checks = [c for c in RUN.sil_checks if c['fight'] != n] + [chk]
            RUN.bump()
        event('teach', **chk)
    except Exception as e:
        print('teach:', e)


def relabel(n, old, new):
    """Fight n's silhouette (and this run's views of that spot) were saved under the wrong form: move them to the right one."""
    try:
        with RUN.lock:
            chk = next((c for c in RUN.sil_checks if c['fight'] == n), None)
        if not chk or not chk.get('img'):
            return
        clean = lambda nm: ''.join(ch for ch in nm.strip() if ch.isalnum() or ch in " -'.").strip()
        src_sp, dst_sp = clean(FULL_NAME[old]), clean(FULL_NAME[new])
        root = LOCAL_SIL
        src = os.path.join(root, chk['img'])
        if not chk['img'].startswith(src_sp + '/') or not os.path.exists(src):
            return
        d = os.path.join(root, dst_sp)
        os.makedirs(d, exist_ok=True)
        k = len([x for x in os.listdir(d) if x.endswith('.png')]) + 1
        while os.path.exists(os.path.join(d, '%02d.png' % k)):
            k += 1
        os.replace(src, os.path.join(d, '%02d.png' % k))
        tag = view_tag()
        moved = 0
        for p in glob.glob(os.path.join(root, src_sp, '_views', '%s_%s_*.png' % (tag, chk['spot']))):
            os.makedirs(os.path.join(d, '_views'), exist_ok=True)
            os.replace(p, os.path.join(d, '_views', os.path.basename(p)))
            moved += 1
        st = BSTATE['state']
        if st is not None and getattr(st, 'lib', None):
            st.lib.load()
        with RUN.lock:
            chk.update(foe=FULL_NAME[new], img='%s/%02d.png' % (dst_sp, k), lib_n=k)
            RUN.bump()
        event('relabel', fight=n, was=src_sp, now=dst_sp, views=moved)
    except Exception as e:
        print('relabel:', e)


def card_mon(name, move_lines, pool=None):
    """A Pokemon card (draft or swap): its name, with the moves telling forms apart (Dugtrio / Alolan Dugtrio); the moves alone when the
    name is hidden or misread."""
    pool = pool or DEX.rentals
    moves = [m for m in (DEX.move(x) for x in move_lines if x) if m]
    name = re.sub(r"[^A-Za-z'.: -]", '', name or '').strip()
    mon = DEX.species(name, pool, moves=moves) if len(name) >= 3 else None
    if not mon and len(moves) >= 3:
        best = sorted(((len(set(moves) & set(m['moves'])), i, m) for i, m in enumerate(pool)), key=lambda x: (-x[0], x[1]))
        if best and best[0][0] >= 3 and (len(best) == 1 or best[1][0] < best[0][0]):
            mon = best[0][2]
    return mon


def save_frame(img, kind):
    try:
        d = os.path.join(A.log, 'frames2')
        os.makedirs(d, exist_ok=True)
        cv2.imwrite(os.path.join(d, time.strftime('%H%M%S_') + kind + '.jpg'), cv2.resize(img, (960, 540)), [cv2.IMWRITE_JPEG_QUALITY, 70])
        fs = sorted(glob.glob(os.path.join(d, '*.jpg')), key=os.path.getmtime)   # by time saved: names sort a morning before last night
        for f in fs[:-300]:
            os.remove(f)
    except Exception:
        pass


# ---- the map reader (screen bridge), fed from here ------------------------------------------------------------------------------
class BridgeFeed:
    """Stands in for the bridge's OBS connection: hands it the newest frame it should see (black when it should not)."""

    def __init__(self):
        self.cv = threading.Condition()
        self.img, self.n = None, 0
        self.black = np.zeros((1080, 1920, 3), np.uint8)

    def put(self, img):
        with self.cv:
            self.img = img if img is not None else self.black
            self.n += 1
            self.cv.notify_all()

    def get(self, after):
        with self.cv:
            while self.n <= after:
                self.cv.wait(1.0)
                if self.img is None:
                    continue
            return self.img, self.n


BRIDGE_FEED = BridgeFeed()
BSTATE = {'state': None}
LAIR = dict(busy=False, ok=None, why='', t=0.0, final=False)


VIEWS = dict(pic=None, spots=[], tag=None, n={}, clear={}, dirty=set(), t=0.0, busy=False)
VIEWS_LOCK = threading.Lock()
VIEWS_AT = (3, 5, 8, 12, 20, 40)    # a spot is matched again when its clear views (label found) reach one of these counts


def views_reset():
    """A new run: nothing of the last run's lair may be cropped, filed or named under this run's fights (a run whose map was not
    read kept the last one's spots and run tag, and its fights then filed that run's views of unfought spots under their foes:
    Basculin views as Golduck, Crustle's as Galarian Mr. Mime)."""
    with VIEWS_LOCK:
        VIEWS.update(pic=None, spots=[], tag=None, n={}, clear={}, dirty=set(), t=0.0)


def views_push():
    """Combine the clear views of every spot that got new ones and let the map reader match those spots again (route and guesses
    follow). A spot needs spots.COMBINE_MIN clear views that show their type label."""
    st = BSTATE.get('state')
    if st is None or not getattr(st, 'set_views', None):
        return
    with VIEWS_LOCK:
        keys, VIEWS['dirty'] = VIEWS['dirty'], set()
        todo = {key: list(VIEWS['clear'].get(key) or []) for key in keys}
        sp = [list(x) for x in VIEWS['spots']]
    out = {}
    for key, cs in todo.items():
        c = spots.combine([x[0] for x in cs], anchors=[x[1] for x in cs])
        if c is not None:
            out[key] = c
    if out:
        st.set_views(out, sp)


def views_start(st, res):
    """A new lair read: remember its picture and spots, and keep every scroll frame's view of each spot for the training pool."""
    try:
        pic = st.picture()
        if pic is None:
            return
        with VIEWS_LOCK:
            VIEWS.update(pic=cv2.cvtColor(pic, cv2.COLOR_BGR2GRAY), spots=[s_ for s_ in res.get('spots_xy') or [] if s_[0] < 3],
                         tag=None, n={}, clear={}, dirty=set(), t=0.0)
        for y, img in list(getattr(st, 'kept', []))[::2]:
            view_crops(img, y - st.mn, src='scroll')
        views_push()
    except Exception as e:
        print('silhouette views:', e)


def view_tag():
    if VIEWS['tag'] is None:
        lf = newest_lair()
        VIEWS['tag'] = os.path.basename(os.path.dirname(lf)) if lf else time.strftime('run_%H%M%S')
    return VIEWS['tag']


def view_crops(img960, top, src='route'):
    """Every fight spot inside this 960-wide map frame (its top at picture row `top`): its silhouette crop, saved to
    silhouettes/_views/<run>/ as clear (nothing over it) or part (the text box, the party panel or the screen edge covers some)."""
    import spots as SP
    h = SP.SIZE // 2
    g = SP._signal(img960)
    med = float(np.median(g[70:515, 130:]))
    hsv = cv2.cvtColor(img960[435:505, 240:720], cv2.COLOR_BGR2HSV)
    box = float(hsv[..., 1].mean()) < 25 and float(hsv[..., 2].mean()) < 100      # the grey text box is up (the floor is pink)
    g[:, :130] = med; g[515:, :] = med; g[:70, :] = med
    if box:
        g[425:, 200:760] = med
    gp = cv2.copyMakeBorder(g, h, h, h, h, cv2.BORDER_CONSTANT, value=med)
    d = os.path.join(LOCAL_SIL, '_views', view_tag())
    for f, k, cx, cy in VIEWS['spots']:
        if src == 'route' and f < RUN.fight_no:
            continue                 # a row already fought: its clouds are gone
        rel = cy - top
        if rel < 60 or rel > 480 or cx < 140:
            continue
        c = gp[int(round(rel)):int(round(rel)) + SP.SIZE, int(round(cx)):int(round(cx)) + SP.SIZE]
        if c.shape != (SP.SIZE, SP.SIZE):
            continue
        c = (c - c.mean()) / (c.std() + 1e-6)
        clear = 70 <= rel - h and rel + h <= (425 if box else 515) and cx - h >= 130 and cx + h <= 960
        key = (f, k)
        n = VIEWS['n'].get(key, 0)
        if n >= 40:
            continue
        VIEWS['n'][key] = n + 1
        os.makedirs(d, exist_ok=True)
        cv2.imwrite(os.path.join(d, '%d%s_%s_%03d_%s.png' % (f + 1, 'ABCD'[k], src, n + 1, 'clear' if clear else 'part')), SP._to_png(c))
        if clear:
            c32 = c.astype(np.float32)
            a = spots.label_anchor(c32)
            if a is not None:
                with VIEWS_LOCK:
                    lst = VIEWS['clear'].setdefault(key, [])
                    lst.append((c32, a))
                    if len(lst) in VIEWS_AT:
                        VIEWS['dirty'].add(key)


def views_route(img):
    """A map frame after the opening scroll (choosing a path, the scientist, berries...): find where it sits in the stitched
    picture and keep the spots it shows. Runs in its own thread, at most once a second."""
    try:
        import lairmap as LM
        im = LM._prep(img)
        gray = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        strip = gray[120:400, 200:900]
        r = cv2.matchTemplate(VIEWS['pic'][:, 200:900], strip, cv2.TM_CCOEFF_NORMED)
        _, sc, _, loc = cv2.minMaxLoc(r)
        if sc >= 0.55:
            view_crops(im, loc[1] - 120)
            views_push()      # a clearer look at a spot mid-run: match it again
    except Exception as e:
        print('route views:', e)
    finally:
        VIEWS['busy'] = False


UNCONFIRMED = os.path.join(LOCAL_SIL, '_unconfirmed')     # spots nobody fought: sent for review, never matched with here


def queue_unfought(chosen, fights):
    """The run is over: every fight spot it did not fight still had a Pokemon on it. Keep its clearest picture for the review queue
    under the library's guess (silhouettes/_unconfirmed/<guess or Unknown>/guess_<run>_<spot>.png): the maintainer confirms or
    renames it in review.bat, and only then does it join the library. Only with this run's own map read, and never a spot whose
    fight was met (its picture is already saved under the foe) or a row whose fight could not be placed on a path."""
    try:
        if getattr(A, 'replay', None) or not fights:
            return
        st = BSTATE.get('state')
        pics = st.spot_pictures() if st is not None and getattr(st, 'spot_pictures', None) else {}
        if not pics:
            return
        tag = VIEWS.get('tag') or view_tag()
        n = 0
        for (f, k), d in sorted(pics.items()):
            if f < fights and str(f) not in chosen:
                continue          # fought, but which spot is not known: any of that row's pictures may be the foe's
            if chosen.get(str(f)) == k or d.get('pic') is None:
                continue
            g = type_fit(d.get('guesses') or [], d.get('type'))
            top = g[0] if g else None
            lead = top['score'] - g[1]['score'] if top and len(g) >= 2 else 1.0
            name = top['name'] if top and top['score'] >= GUESS_MIN and lead >= GUESS_LEAD else 'Unknown'
            name = ''.join(ch for ch in name if ch.isalnum() or ch in " -'.").strip() or 'Unknown'    # as the library names folders
            out = os.path.join(UNCONFIRMED, name)
            os.makedirs(out, exist_ok=True)
            cv2.imwrite(os.path.join(out, 'guess_%s_%d%s_%s.png' % (tag, f + 1, 'ABCD'[k], (d.get('type') or 'x').lower())),
                        spots._to_png(d['pic']))
            n += 1
        if n:
            print('silhouettes of %d spots not fought kept for review (under the library\'s guess)' % n)
            event('unfought_queued', n=n, tag=tag)
    except Exception as e:
        print('unfought spots:', e)


def views_named(f, k, species, tag=None):
    """A spot was named (by its fight or by hand): its saved views go with the species, under silhouettes/<species>/_views/."""
    try:
        sp = ''.join(ch for ch in species.strip() if ch.isalnum() or ch in " -'.").strip()
        tag = tag or view_tag()
        src = os.path.join(LOCAL_SIL, '_views', tag)
        dst = os.path.join(LOCAL_SIL, sp, '_views')
        for p in glob.glob(os.path.join(src, '%d%s_*.png' % (f + 1, 'ABCD'[k]))):
            os.makedirs(dst, exist_ok=True)
            os.replace(p, os.path.join(dst, tag + '_' + os.path.basename(p)))
    except Exception as e:
        print('moving views:', e)


def lair_final():
    """The map read is settled: the bridge has read it again from all the saved frames, or that never came (12 s)."""
    return bool(LAIR.get('final')) or (LAIR.get('ok') is not None and not LAIR.get('busy') and time.time() - LAIR.get('t', 0) > 12)


def start_bridge():
    class FakeObs:
        def __init__(self, url, source):
            self.n = 0

        def frame(self):
            img, self.n = BRIDGE_FEED.get(self.n)
            return img
    bridge.Obs = FakeObs
    import lairmap
    orig_read = lairmap.read

    def read_with_status(*a, **k):
        again = bool(a and getattr(a[0], 'reread', False))    # the bridge's second read, from all the saved frames
        if not again:
            LAIR.update(final=False)
        LAIR.update(busy=True)
        try:
            res = orig_read(*a, **k)
            if again and not res.get('ok') and LAIR.get('ok'):
                pass                                             # the live read stands
            else:
                LAIR.update(ok=bool(res.get('ok')), why='' if res.get('ok') else str(res.get('why') or 'unknown'), t=time.time())
            event('lair', ok=bool(res.get('ok')), why='' if res.get('ok') else str(res.get('why') or 'unknown'), again=again,
                  breaks=getattr(a[0], 'breaks', None) if a else None, links=res.get('links'), snapped=res.get('snapped'),
                  fed=getattr(a[0], 'fed', None), kept=len(getattr(a[0], 'kept', []) or []), odo_only=getattr(a[0], 'odo_only', None),
                  # stage times (s after the map first showed): the scroll's last keyframe, the end of this read
                  scroll_s=round(a[0].t_last - a[0].t_first, 1) if a and getattr(a[0], 't_first', None) else None,
                  since_map=round(time.time() - a[0].t_first, 1) if a and getattr(a[0], 't_first', None) else None)
            pic = a[0].picture() if res.get('ok') and a else None
            if pic is not None:
                threading.Thread(target=views_start, args=(a[0], res), daemon=True).start()
                # every line between the fights read (gaps in the stitch alone no longer hold the route back: run 12's second read took
                # 53 s on a busy PC, so the route only showed 11 s into the 15 s choice; the second read still replaces it when done)
                clean = not again and all(all(l for l in row) for row in res.get('links') or [[]]) and lairmap.cross_ok(res)
                threading.Thread(target=lair_types, args=(pic, res, again, clean), daemon=True).start()
            elif again:
                LAIR.update(final=True, t=time.time())
            return res
        except Exception as e:
            LAIR.update(ok=False, why='error: %s' % e, t=time.time())
            raise
        finally:
            LAIR['busy'] = False
    lairmap.read = read_with_status

    def preload():      # the label reader's models load now, not in the 15 s the map gives you
        try:
            tocr['r'] = Ocr(); tocr['e'] = tocr['r'].eng
        except Exception as e:
            print('label reader:', e)
    threading.Thread(target=preload, daemon=True).start()

    TYPES18 = ['NORMAL', 'FIRE', 'WATER', 'GRASS', 'ELECTRIC', 'ICE', 'FIGHTING', 'POISON', 'GROUND', 'FLYING', 'PSYCHIC', 'BUG', 'ROCK',
               'GHOST', 'DRAGON', 'DARK', 'STEEL', 'FAIRY']
    tocr = {}

    def fix_pending_types(got):
        """The silhouettes saved for naming carry the live label reader's type in their file name, which can be wrong
        (run_113852 2A saved as dragon, it was Fighting): rename this scroll's files to the stitched map's types."""
        pend = os.path.join(LOCAL_SIL, '_pending')
        for _ in range(20):                  # the bridge saves them just after its read: wait for them
            time.sleep(1)
            fs = [p for p in glob.glob(os.path.join(pend, '*.png')) if time.time() - os.path.getmtime(p) < 120]
            if fs:
                break
        time.sleep(1)
        for p in glob.glob(os.path.join(pend, '*.png')):
            if time.time() - os.path.getmtime(p) > 150:
                continue
            m = re.match(r'(.+)_(\d)([ABCD])_([a-z]+)\.png$', os.path.basename(p))
            if not m:
                continue
            t = got.get((int(m.group(2)) - 1, 'ABCD'.index(m.group(3))))
            if t and t.lower() != m.group(4):
                q = os.path.join(pend, '%s_%s%s_%s.png' % (m.group(1), m.group(2), m.group(3), t.lower()))
                try:
                    os.replace(p, q)
                    event('pending_type', file=os.path.basename(p), now=os.path.basename(q))
                except OSError as e:
                    print('rename silhouette:', e)

    def lair_types(pic, res, again=False, clean=False):
        """The type under each fight's cloud, read off the stitched map at once (the live label reader can take minutes on a busy PC)."""
        got = {}
        try:
            if 'e' not in tocr:
                tocr['r'] = Ocr()
                tocr['e'] = tocr['r'].eng
            got = {}
            t0 = time.time()
            # every label in the picture, each matched to the nearest spot above it (a cloud centre can sit far above its label)
            try:
                got = labels_mod.assign(res.get('spots_xy') or [], labels_mod.read_labels(pic, tocr['r'].rec))
            except Exception as e:
                report('reading the map labels', e)
            # then for any spot still without one: find each label's white letters near the spot and read just that line (~0.05 s for all 11, no text search)
            hsv = cv2.cvtColor(pic, cv2.COLOR_BGR2HSV)
            white = ((hsv[..., 2] >= 185) & (hsv[..., 1] < 70)).astype(np.uint8)
            boxes, keys = [], []
            for f, k, cx, cy in res.get('spots_xy') or []:
                if (f, k) in got:
                    continue
                x0, y0 = max(0, cx - 80), max(0, cy - 10)
                x1, y1 = min(pic.shape[1], cx + 200), min(pic.shape[0], cy + 110)
                n, _, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(white[y0:y1, x0:x1], np.ones((3, 11), np.uint8)))
                best, bd = None, 1e9
                for i in range(1, n):
                    x, y, w, h, _ = st[i]
                    if 10 <= h <= 26 and 30 <= w <= 150:
                        d = abs(x0 + x + w / 2 - (cx + 45)) + 2 * abs(y0 + y + h / 2 - (cy + 50))
                        if d < bd:
                            best, bd = (max(0, x0 + x - 5), max(0, y0 + y - 5), x0 + x + w + 5, y0 + y + h + 5), d
                if best:
                    boxes.append(best); keys.append((f, k))
            try:
                for key, txt in zip(keys, tocr['r'].rec(pic, boxes) if 'r' in tocr else []):
                    m = difflib.get_close_matches(re.sub(r'[^A-Z]', '', str(txt).upper()), TYPES18, 1, 0.75)
                    if m:
                        got[key] = m[0]
            except Exception as e:
                print('label read:', e)
            fast = len(got)
            for f, k, cx, cy in res.get('spots_xy') or []:
                if (f, k) in got:
                    continue
                # the label sits ~45 px right of and ~50 px below the cloud's centre; a neighbour's label can be in the crop too,
                # so the type word nearest that spot wins
                x0, y0 = max(0, int(cx - 60)), max(0, int(cy + 5))
                crop = pic[y0:int(cy + 100), x0:int(cx + 170)]
                if crop.size == 0:
                    continue
                r, _ = tocr['e'](cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC))
                best, bd = None, 1e9
                for b, t, c in r or []:
                    if float(c) < 0.5:
                        continue
                    m = difflib.get_close_matches(re.sub(r'[^A-Z]', '', str(t).upper()), TYPES18, 1, 0.75)
                    if not m:
                        continue
                    wx = x0 + (b[0][0] + b[2][0]) / 4; wy = y0 + (b[0][1] + b[2][1]) / 4
                    d = abs(wx - (cx + 45)) + 2 * abs(wy - (cy + 50))
                    if d < bd:
                        best, bd = m[0], d
                if best:
                    got[(f, k)] = best
            with RUN.lock:
                RUN.lair_types = {**(RUN.lair_types or {}), **got}     # the second read keeps a label only the first one saw
                RUN.bump()
            threading.Thread(target=fix_pending_types, args=(dict(got),), daemon=True).start()
            event('lair_types', n=len(got), fast=fast, s=round(time.time() - t0, 2), types={'%d%s' % (f + 1, 'ABCD'[k]): t for (f, k), t in sorted(got.items())})
        except Exception as e:
            event('lair_types', error=str(e))
            report('reading the map types', e)
        finally:
            # settled: after the second read, or at once when the live read had no gaps and found every label (saves ~5-10 s)
            if again or (clean and len(got) >= 11):
                LAIR.update(final=True, t=time.time())     # the map read is settled: route advice may show now
                with RUN.lock:
                    RUN.bump()
    orig_route = bridge.Reader.route

    def route_with_nodes(self, w, img, text):
        out = orig_route(self, w, img, text)
        try:
            for l in out.get('labels', []):
                c = cloud_center(img, l['x'], l['y'])
                if c:
                    l['nx'], l['ny'] = c
        except Exception as e:
            print('cloud centres:', e)
        return out
    bridge.Reader.route = route_with_nodes

    orig_serve = bridge.serve

    def serve(state, host, port):
        BSTATE['state'] = state
        state.names = sorted(set(FULL_NAME.values()))    # the naming page's suggestions, forms included
        try:
            orig_serve(state, host, port)   # its own page at :8765 (/pending: name the silhouettes saved from the map scroll)
        except OSError as e:
            print('map reader page not started (%s): is run.py or bridge.py still running?' % e)
    bridge.serve = serve
    sys.argv = [sys.argv[0], '--data', DATA]
    threading.Thread(target=bridge.main, daemon=True).start()


MATE_BAR_Y = (105, 209, 313)      # teammates' HP bars, top left on the command and move menus (1920x1080), x 136-245


def mate_bars(img):
    """The three teammates' HP (0-1) from their panels, or None where no panel shows."""
    out = []
    for y in MATE_BAR_Y:
        hsv = cv2.cvtColor(img[y - 2:y + 3, 136:246], cv2.COLOR_BGR2HSV)
        S_, V_ = np.median(hsv[..., 1], axis=0), np.median(hsv[..., 2], axis=0)
        fill = (S_ > 120) & (V_ > 120)
        empty = (S_ < 50) & (V_ > 60) & (V_ < 170)
        top = cv2.cvtColor(img[y - 26:y - 23, 136:246], cv2.COLOR_BGR2HSV)
        white = ((top[..., 2] > 225) & (top[..., 1] < 30)).mean()
        if white < 0.4 or (fill | empty).mean() < 0.85:
            out.append(None)
            continue
        out.append(round(float(fill.sum()) / len(fill), 3))
    return out


def cloud_center(img, x, y):
    """Centre of the hot-pink cloud above a map type label at (x, y), or None."""
    x0, x1 = max(0, int(x - 280)), min(1920, int(x + 280))
    y0, y1 = max(0, int(y - 330)), min(1080, int(y + 40))
    roi = img[y0:y1, x0:x1]
    if roi.size == 0:
        return None
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 0] >= 150) & (hsv[..., 0] <= 175) & (hsv[..., 1] > 130) & (hsv[..., 2] > 170)).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    n, lab, st, cen = cv2.connectedComponentsWithStats(m)
    best, bs = None, 0
    for i in range(1, n):
        a = st[i, cv2.CC_STAT_AREA]
        if a < 2500:
            continue
        d = np.hypot(cen[i][0] - (x - x0), cen[i][1] - (y - y0))
        sc = a / (1 + d / 150.0)
        if sc > bs:
            best, bs = i, sc
    return None if best is None else (int(cen[best][0] + x0), int(cen[best][1] + y0))


def bridge_snapshot():
    st = BSTATE['state']
    if st is None:
        return None
    try:
        return st.snapshot()
    except Exception:
        return None


_SPOTS = dict(f=None, t=0.0, sp=[])


def lair_spots():
    """This run's spot centres [[f, k, x, y]] (960 scale): from the lair read, else the newest lair.json (run2 restarted mid-run)."""
    if VIEWS.get('spots'):
        return VIEWS['spots']
    if time.time() - _SPOTS['t'] < 10:
        return _SPOTS['sp']
    _SPOTS['t'] = time.time()
    try:
        lf = newest_lair()
        if lf and time.time() - os.path.getmtime(lf) < 3600:
            _SPOTS['sp'] = [x for x in json.load(open(os.path.join(os.path.dirname(lf), 'lair.json'))).get('spots_xy') or [] if x[0] < 3]
    except Exception:
        _SPOTS['sp'] = []
    return _SPOTS['sp']


def newest_lair():
    fs = glob.glob(os.path.join(BRIDGE_DIR, 'map_frames', 'run_*', 'lair_map.jpg'))
    return max(fs, key=os.path.getmtime) if fs else None


# ---- room sharing (v2/room.py); started from the page's Room panel or the --room flags ------------------------------------------
SHARE = None


def room_set(action, code=None, slot=0, url=None):
    global SHARE
    import room as room_mod
    if SHARE:
        SHARE.stop()
        SHARE = None
    if action in ('new', 'join'):
        key = None
        if action == 'join':
            code, key = room_mod.split_code(code)
        share = room_mod.RoomShare(url or A.room_url, code, int(slot), payload, log=lambda m: print(m, flush=True), key=key)
        if action == 'new':
            share.create()
            print('Viewer code (site): %s   Console code (other consoles): %s-%s' % (share.code, share.code, share.key), flush=True)
        try:
            share.claim()       # one console per player: a slot another console shares is refused here (SlotTaken), before anything is sent
        except room_mod.SlotTaken:
            raise
        except OSError as e:
            print('room %s: cannot claim the slot yet (%s); will keep trying' % (share.code, e), flush=True)
        share.start()
        SHARE = share


def room_status():
    return SHARE.status() if SHARE else None


# ---- web ----------------------------------------------------------------------------------------------------------------------
def payload():
    b = bridge_snapshot()
    with RUN.lock:
        s = RUN.snapshot(b)
        ctl = dict(RUN.ctl)
        if RUN.boss_unknown or ctl.get('boss_unknown') or not (ctl.get('boss') or s.get('bosses')):
            ctl['boss'] = None     # the page plans against the candidates (s.bosses), or general strength while none is known
            ctl['boss_unknown'] = True
        if RUN.me:
            ctl['me'] = RUN.me     # read off the screen (name + moves): it follows swaps, so it wins over the control page
        foes = dict(RUN.foes)
        memo = RUN.memo()
        v = dict(RUN.view)
        seq = RUN.seq
    s['lair_status'] = dict(LAIR, final=lair_final())
    s['shown_route'] = getattr(RUN, 'shown', None)
    lf = newest_lair()
    return dict(state=s, control=ctl, foes=foes, memo=memo, items={}, now=time.time(), seq=seq, dmg_n=getattr(RUN, 'dmg_count', 0) + len(getattr(RUN, 'dmg_obs', [])),
                v2=dict(kind=v['kind'], cursor=v.get('cursor'), maxed=v.get('maxed'), dmax=v.get('dmax'), fps=round(FRAMES.fps, 1), src=FRAMES.src, n=FRAMES.n),
                lair_img=int(os.path.getmtime(lf)) if lf else None, room=room_status())


def start_web():
    class H(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def _send(self, code, body, ctype='application/json'):
            b = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            p = self.path.split('?')[0]
            if p == '/api/damage':
                with RUN.lock:
                    obs = list(RUN.dmg_obs)
                return self._send(200, obs)
            if p == '/api/state':
                self._send(200, payload())
                return
            if p == '/events':
                # pushes the whole state each time anything changes (screen, cursor, a new reading), at most 30 times a second
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Connection', 'keep-alive')
                self.end_headers()
                last, beat = -1, 0.0
                self.close_connection = True       # when this stream ends the page must reconnect, not wait on a silent connection
                while True:
                    if RUN.seq != last or time.time() - beat > 2:
                        last, beat = RUN.seq, time.time()
                        try:
                            data = json.dumps(payload(), default=str).encode()
                        except Exception as e:
                            report('building the page update', e)   # was swallowed: the page then just stayed empty
                            time.sleep(1)
                            continue
                        try:
                            self.wfile.write(b'data: ' + data + b'\n\n')
                            self.wfile.flush()
                        except Exception:
                            return                         # the page was closed
                    time.sleep(1 / 30)
            if p == '/pskip':
                # "Not sure": the silhouette leaves the list (kept in silhouettes/_skipped, in case you want it back)
                from urllib.parse import urlparse, parse_qs
                fn = os.path.basename(parse_qs(urlparse(self.path).query).get('f', [''])[0])
                src = os.path.join(LOCAL_SIL, '_pending', fn)
                ok = False
                if fn.endswith('.png') and os.path.isfile(src):
                    dst = os.path.join(LOCAL_SIL, '_skipped')
                    os.makedirs(dst, exist_ok=True)
                    os.replace(src, os.path.join(dst, fn))
                    ok = True
                self._send(200, {'ok': ok})
                return
            if p in ('/pending', '/pname', '/label'):
                import urllib.request
                try:
                    r = urllib.request.urlopen('http://127.0.0.1:8765' + self.path, timeout=10)
                    body = r.read()
                    if p == '/pending':
                        body = body.decode('utf-8').replace(
                            '<button onclick="go(this.previousSibling)">Save</button>',
                            '<button onclick="go(this.previousSibling)">Save</button> <button onclick="skip(this)">Not sure</button>').replace(
                            '</script>', 'async function skip(b){const i=b.parentNode.querySelector("input");'
                            'const r=await (await fetch("/pskip?f="+encodeURIComponent(i.dataset.f))).json();if(r.ok)b.parentNode.remove()}</script>')
                        # each spot's suggestions: only the rentals of its type (the type is the end of the file name)
                        body = body.replace('</body>', '') + TYPE_LISTS
                        body = body.encode('utf-8')
                    self._send(200, body, r.headers.get('Content-Type', 'text/html'))
                    if p == '/pname' and b'true' in body:
                        # named by hand: that spot's saved views (scroll and later map frames) go with the species too
                        from urllib.parse import urlparse, parse_qs
                        q = parse_qs(urlparse(self.path).query)
                        m = re.match(r'(.+)_(\d)([ABCD])_[a-z]+\.png$', os.path.basename(q.get('f', [''])[0]))
                        if m and q.get('name'):
                            views_named(int(m.group(2)) - 1, 'ABCD'.index(m.group(3)), q['name'][0], m.group(1))
                except Exception as e:
                    self._send(502, {'error': 'map reader not reachable: %s' % e})
                return
            if p == '/api/export':
                try:
                    c = exporter.count(LOCAL_SIL, os.path.join(HERE, 'exports'), SHIPPED_SIL)
                except Exception as e:
                    c = {'error': str(e)}
                self._send(200, dict(c, issue=ISSUE_URL, upload=UPLOAD))
                return
            if p == '/api/progress':
                try:
                    dirs = [SHIPPED_SIL] + ([LOCAL_SIL] if os.path.normpath(LOCAL_SIL) != os.path.normpath(SHIPPED_SIL) else [])
                    self._send(200, progress_mod.progress(DATA, *dirs))
                except Exception as e:
                    self._send(500, {'error': str(e)})
                return
            if p == '/api/sil':
                from urllib.parse import urlparse, parse_qs
                rel = parse_qs(urlparse(self.path).query).get('p', [''])[0]
                f = None
                for root in (os.path.normpath(LOCAL_SIL), os.path.normpath(SHIPPED_SIL)):
                    c = os.path.normpath(os.path.join(root, rel))
                    if c.startswith(root + os.sep) and c.endswith('.png') and os.path.isfile(c):
                        f = c
                        break
                if f is None:
                    self._send(404, {'error': 'not found'})
                    return
                self._send(200, open(f, 'rb').read(), 'image/png')
                return
            if p == '/api/lair.jpg':
                lf = newest_lair()
                if not lf:
                    self._send(404, {'error': 'no stitched map saved yet'})
                    return
                self._send(200, open(lf, 'rb').read(), 'image/jpeg')
                return
            name = {'/': 'control.html', '/overlay': 'overlay2.html', '/control': 'control.html'}.get(p, p.lstrip('/'))
            # the page's own files are in web/; the shared advice logic is served from core/ under the same short names
            f = os.path.normpath(os.path.join(WEB, name))
            if not f.startswith(WEB) or not os.path.isfile(f):
                f = {'advisor.js': os.path.join(CORE, 'dist', 'advisor.js'), 'logic.js': os.path.join(CORE, 'logic.js'),
                     'data.json': os.path.join(CORE, 'data.json')}.get(name)
            if not f or not os.path.isfile(f):
                self._send(404, {'error': 'not found'})
                return
            self._send(200, open(f, 'rb').read(), mimetypes.guess_type(f)[0] or 'application/octet-stream')

        def do_POST(self):
            p = self.path.split('?')[0]
            n = int(self.headers.get('Content-Length') or 0)
            body = self.rfile.read(n) or b'{}'
            if p == '/api/diag':
                try:
                    if A.log:
                        os.makedirs(A.log, exist_ok=True)
                        with open(os.path.join(A.log, 'overlay_log.jsonl'), 'a', encoding='utf-8') as fh:
                            fh.write(json.dumps(dict(t=time.strftime('%H:%M:%S'), **json.loads(body)), ensure_ascii=False) + '\n')
                except Exception:
                    pass
                self._send(200, {'ok': True})
            elif p == '/api/export':
                # "Export new silhouettes": a zip in exports/ to attach to a GitHub issue (see the README)
                try:
                    r = exporter.export(LOCAL_SIL, os.path.join(HERE, 'exports'), VERSION, SHIPPED_SIL)
                    if r and os.name == 'nt':
                        try:
                            import subprocess
                            subprocess.Popen(['explorer', '/select,', r['path']])     # show the file, ready to drag into the issue
                        except Exception:
                            pass
                    self._send(200, dict(ok=True, made=r, issue=ISSUE_URL))
                except Exception as e:
                    self._send(500, {'error': str(e)})
            elif p == '/api/upload':
                # "Send silhouettes & views": everything new goes to the maintainer's review queue now (only when the player asks)
                if A.replay:
                    self._send(400, {'error': 'not in a replay'})
                    return
                r, code = send_silhouettes()
                self._send(code, r)
            elif p == '/api/diagnostics':
                # "Save diagnostics": a zip under 10 MB (log + the newest map's frames) to send when something went wrong
                try:
                    r = exporter.diagnostics(BRIDGE_DIR, os.path.join(HERE, 'diag'), os.path.join(HERE, 'exports'))
                    if os.name == 'nt':
                        try:
                            import subprocess
                            subprocess.Popen(['explorer', '/select,', r['path']])
                        except Exception:
                            pass
                    self._send(200, dict(ok=True, made=r))
                except Exception as e:
                    self._send(500, {'error': str(e)})
            elif p == '/api/room':
                try:
                    b = json.loads(body)
                    room_set(b.get('action'), b.get('code'), b.get('slot', 0))
                except Exception as e:
                    self._send(400, {'error': str(e)})
                    return
                self._send(200, room_status() or {'code': None})
            elif p == '/api/control':
                try:
                    RUN.patch(json.loads(body))
                except Exception as e:
                    self._send(400, {'error': str(e)})
                    return
                self._send(200, {'ok': True})
            else:
                self._send(404, {'error': 'not found'})

        def log_message(self, *a):
            pass

    class Server(ThreadingHTTPServer):
        def handle_error(self, request, client_address):
            # a page closed or reloaded mid-request (OBS does this on start): harmless, so no traceback
            if isinstance(sys.exc_info()[1], (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
                return
            super().handle_error(request, client_address)
    srv = Server((A.web_host, A.web_port), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print('')
    print('=' * 60)
    print(f'  Console is ready. Open it in your browser:  http://localhost:{A.web_port}/')
    print(f'  (phone on the same Wi-Fi: http://<this PC>:{A.web_port}/)')
    print('=' * 60)
    print('')


FRAMES = None


def _quit(*_):
    print('stopped')
    try:
        if not A.replay:
            RUN.save()
    except Exception:
        pass
    os._exit(0)     # the camera, OCR and server threads can hold the process open on Windows; leave at once


UPLOAD = dict(last=None, error=None, sent=0, busy=False)
UPLOAD_LOCK = threading.Lock()


def send_silhouettes():
    """The control page's "Send silhouettes & views" button: every silhouette and view not sent before goes to the maintainer's
    review queue (they join the library only after review). Nothing leaves the PC unless the player presses it. Returns
    (answer, HTTP status)."""
    if not UPLOAD_LOCK.acquire(blocking=False):
        return {'error': 'already sending'}, 409
    UPLOAD['busy'] = True
    try:
        r = exporter.upload(LOCAL_SIL, os.path.join(HERE, 'exports'), VERSION, SHIPPED_SIL)
        if not r:
            return {'ok': True, 'sent': None}, 200
        UPLOAD.update(last=time.strftime('%H:%M'), error=r.get('error'), sent=UPLOAD['sent'] + r['silhouettes'] + r['views'] + r.get('unconfirmed', 0))
        print('silhouettes sent for review: %d (%d views, %d of spots not fought)' % (r['silhouettes'], r['views'], r.get('unconfirmed', 0)))
        return {'ok': True, 'sent': r}, 200
    except Exception as e:
        UPLOAD['error'] = str(e)[:120]      # offline or server down: the player can press it again
        return {'error': UPLOAD['error']}, 502
    finally:
        UPLOAD['busy'] = False
        UPLOAD_LOCK.release()


if __name__ == '__main__':
    import signal
    signal.signal(signal.SIGINT, _quit)
    if hasattr(signal, 'SIGBREAK'):
        signal.signal(signal.SIGBREAK, _quit)
    FRAMES = Frames()
    READER = Reader2(FRAMES)
    if not A.no_bridge:
        start_bridge()
    start_web()
    if A.room or A.room_new:
        try:
            room_set('new' if A.room_new else 'join', A.room, A.room_slot, A.room_url)
        except Exception as e:
            report('starting the room share', e)
    threading.Thread(target=watchdog, daemon=True).start()
    last, saved = None, -1
    try:
        while True:
            time.sleep(1)
            if RUN.seq != saved and not A.replay:
                with RUN.lock:
                    RUN.save()
                saved = RUN.seq
            k = (RUN.view['kind'], RUN.fight_no)
            if k != last:
                print(time.strftime('%H:%M:%S'), 'screen %s, fight %d, %s %.0f fps' % (k[0], k[1], FRAMES.src, FRAMES.fps))
                last = k
    except KeyboardInterrupt:
        _quit()
