"""
Fast screen detection for Dynamax Adventures from fixed spots in each screen's layout (measured on a 1920x1080 recording of a
full run). classify() reads a few small patches of the frame (about a millisecond) and never runs OCR. Every number here is a
1920x1080 coordinate; frames of another size are resized first.
"""
import cv2
import numpy as np

# ---- layout (1920x1080) ----------------------------------------------------------------------------------------------------
MOVE_ROWS = (703, 806, 911, 1015)          # move menu: row centres; name x 1383..1600, effect line below it, PP x 1745..1868
MOVE_X = (1300, 1900)
CMD_ROWS = (781, 895, 1012)                # Fight / Pokémon / Run, text x 1585..1762
CATCH_ROWS = (940, 1025)                   # Catch / Don't Catch, buttons x ~1520..1880
CARD_ROWS = ((156, 420), (441, 696), (726, 975))   # draft cards, x 918..1884
CARD_X = (918, 1884)
SWAP_CARDS = ((215, 475), (492, 756))      # swap screen: your Pokémon, then the NEW one
SWAP_BTN = (855, 943)                      # "I want to swap Pokémon!" / "Go without it"
CAUGHT_ROWS = (413, 558, 702, 846)         # "Pokémon Caught" list, x 1275..1860
BOSS_ROWS = (612, 669, 732, 794)           # "Which Pokémon would you like to set out to find today?" list, x 1270..1560
ITEM_ROWS = (150, 235, 323, 407, 494)      # Backpacker's five items (blue screen), names x 1055..1300, cursor = black bar
DMAX_BTN = (1141, 948)                     # the DYNAMAX button (centre)
FOE_NAME = (700, 30, 1220, 125)            # x0, y0, x1, y1
MY_PANEL = (110, 930, 560, 1045)
PROMPT = (400, 870, 1500, 1040)            # dialogue / battle text box


def patch(img, x, y, w=16, h=8):
    """Mean (hue, saturation, value) of a small patch."""
    r = img[max(0, y - h):y + h, max(0, x - w):x + w]
    return cv2.cvtColor(r, cv2.COLOR_BGR2HSV).reshape(-1, 3).mean(0)


def dark(img, x, y, **k):
    return patch(img, x, y, **k)[2] < 70


def light(img, x, y, **k):
    p = patch(img, x, y, **k)
    return p[2] > 200 and p[1] < 70


def norm(img):
    return img if img.shape[1] == 1920 else cv2.resize(img, (1920, 1080), interpolation=cv2.INTER_AREA)


def _bwc(img, x, y):
    return 'b' if dark(img, x, y) else 'w' if light(img, x, y) else ''


def _is_pink(img, x, y):
    p = patch(img, x, y)
    return 148 <= p[0] <= 172 and p[1] > 120


def _pink_left(img):
    p = patch(img, 220, 950, w=160, h=40)
    return 150 <= p[0] <= 172 and p[1] > 60


def hearts(img):
    n = 0
    for x in (54, 114, 174, 234):
        r = cv2.cvtColor(img[40:70, x - 16:x + 16], cv2.COLOR_BGR2HSV).reshape(-1, 3)
        red = ((r[:, 0] < 8) | (r[:, 0] > 172)) & (r[:, 1] > 150) & (r[:, 2] > 150)
        n += red.mean() > 0.35
    return int(n)


def party_panels(img):
    """The four white player panels on the left of the map."""
    return sum(light(img, 40, 340 + 176 * i, w=30, h=5) for i in range(4))


def textbar(img):
    r = cv2.cvtColor(img[900:1020:4, 140:1780:4], cv2.COLOR_BGR2HSV).reshape(-1, 3)
    return float(((r[:, 2] < 95) & (r[:, 1] < 70)).mean())


def classify(img):
    """The screen on show: move_menu, cmd_menu, catch, pick, swap, caught, boss_list, map, battle or other, plus details."""
    img = norm(img)
    info = light(img, 1745, 556) and light(img, 1890, 556, w=8)
    if info and sum(dark(img, 1725, y) for y in (698, 801, 905, 1009)) == 4:
        return 'move_menu', dict(cursor=menu_cursor(img), maxed=_maxed(img))
    if info:
        d = [dark(img, 1560, y) for y in CMD_ROWS]
        l = [light(img, 1560, y) for y in CMD_ROWS]
        if sum(d) == 1 and sum(l) == 2:
            return 'cmd_menu', dict(cursor=arrow_row(img, 1545, CMD_ROWS))
        # the left edge (x 1560) is see-through and the moving camera behind it can hide the menu (run 13: the turn counter
        # climbed while idle). Right of the words: two white buttons and the selected one's red icon.
        r = [patch(img, 1772, y, w=5, h=5) for y in CMD_ROWS]
        wt = [p[1] < 40 and p[2] > 220 for p in r]
        rd = [p[1] > 150 and 90 < p[2] < 230 for p in r]
        if sum(wt) == 2 and sum(rd) == 1:
            return 'cmd_menu', dict(cursor=rd.index(True))
    c = [(dark(img, x, y), light(img, x, y)) for y in CATCH_ROWS for x in (1560, 1860)]
    if (c[0][0] and c[1][0] and c[2][1] and c[3][1]) or (c[0][1] and c[1][1] and c[2][0] and c[3][0]):
        return 'catch', dict(cursor=0 if c[0][0] else 1)
    pink = _pink_left(img)
    if pink:
        top = patch(img, 1540, 28, w=300, h=16)
        if top[1] > 120 and top[2] < 200 and sum(light(img, 1700, a + 40, w=60) for a, b in CARD_ROWS) >= 2:
            return 'pick', dict(cursor=_card_cursor(img))
        r1 = [_bwc(img, 1150, 855), _bwc(img, 1650, 855)]
        r2 = [_bwc(img, 1250, 943), _bwc(img, 1650, 943)]
        if r1[0] == r1[1] and r2[0] == r2[1] and {r1[0], r2[0]} == {'b', 'w'} and light(img, 1700, 300):
            return 'swap', dict(cursor=0 if r1[0] == 'b' else 1)
    if all(95 <= p[0] <= 106 and p[1] > 200 and p[2] > 200 for p in (patch(img, 1750, 700), patch(img, 1800, 560), patch(img, 1880, 640))):
        dk = [patch(img, 1500, y)[2] < 60 for y in ITEM_ROWS]
        return 'items', dict(cursor=dk.index(True) if sum(dk) == 1 else None)
    cap = patch(img, 1300, 128)
    hdr = patch(img, 1700, 62)    # the grey "Pokemon Caught" header (a pink-red Dynamax animation once passed the rest, Dec 12)
    if cap[1] < 15 and 60 < cap[2] < 150 and _is_pink(img, 1700, 300) and _is_pink(img, 1760, 413) and hdr[1] < 100 and 60 < hdr[2] < 160:
        return 'caught', {}
    if hearts(img) >= 1 and party_panels(img) >= 3:
        return 'map', dict(hearts=hearts(img))
    if textbar(img) > 0.8:
        return 'battle', {}
    # boss list: a white box whose right end (past the names) is white on every row but the one under the cursor (dark grey).
    # Sampling at x 1500 hit the letters, so the list dropped out whenever the cursor moved off Zygarde (run 13: the boss flickered)
    br = [patch(img, 1560, y, w=6, h=6) for y in BOSS_ROWS]
    wh = [p[1] < 25 and p[2] > 230 for p in br]
    dk = [p[1] < 25 and p[2] < 110 for p in br]
    if sum(wh) == 3 and sum(dk) == 1 and light(img, 900, 990, w=200, h=10) and not pink:
        return 'boss_list', dict(cursor=dk.index(True))
    a, b, bg = patch(img, 1500, 640), patch(img, 1500, 790), patch(img, 300, 300)
    if (a[1] < 25 and b[1] < 25 and 120 < a[2] < 225 and 120 < b[2] < 225 and bg[2] < 200
            and light(img, 900, 990, w=200, h=10) and not pink):
        cur = arrow_row(img, 1245, BOSS_ROWS)
        if cur is not None:
            return 'boss_list', dict(cursor=cur)
    return 'other', {}


def arrow_row(img, x, rows, half=25):
    """Which row the white-edged black cursor arrow points at (it sits just left of the selected row)."""
    g = cv2.cvtColor(img[min(rows) - half:max(rows) + half, x - 22:x + 22], cv2.COLOR_BGR2GRAY)
    y0 = min(rows) - half
    sc = []
    for y in rows:
        w = g[y - half - y0:y + half - y0]
        sc.append(float((w < 50).mean() * (w > 200).mean()))
    return int(np.argmax(sc)) if max(sc) > 0.02 else None


def menu_cursor(img):
    return arrow_row(img, 1278, MOVE_ROWS)


def _maxed(img):
    """Max Moves: every row is the same Dynamax red."""
    hs = [patch(img, 1650, y)[0] for y in MOVE_ROWS]
    return all(h > 160 or h < 5 for h in hs) and all(patch(img, 1650, y)[1] > 150 for y in MOVE_ROWS)


def _card_cursor(img):
    return arrow_row(img, 900, [(a + b) // 2 for a, b in CARD_ROWS])


def dmax_button(img):
    """The DYNAMAX button left of the move menu is lit (red) when you may Dynamax this turn, grey or missing otherwise."""
    a, b = patch(img, 1100, 900, w=8, h=8), patch(img, 1141, 1020, w=8, h=8)
    return a[1] > 180 and a[2] > 110 and b[1] > 180 and b[2] > 120 and (a[0] > 155 or a[0] < 8)
