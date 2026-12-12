"""The path the group took: once everyone has voted ("Communicating... / Everyone talked it out, and the group decided to take this
path!") the game rings the chosen fight's cloud with a bright yellow-white glow. Two paths of one type (run 11: 1A and 1B both Psychic)
can only be told apart this way. The map only scrolls vertically, so the glow's x is enough to name the spot in the row being chosen."""
import cv2
import numpy as np

_K = np.ones((7, 7), np.uint8)


def find(img):
    """(x, y, n) of the glow's centre in a frame of any size, scaled to 960 px wide (lairmap's spots_xy scale), or None."""
    h, w = img.shape[:2]
    sm = cv2.resize(img, (640, int(h * 640 / w)), interpolation=cv2.INTER_AREA)
    b, g, r = (sm[..., i].astype(np.int16) for i in range(3))
    # warm white (the ring's core is nearly white: b ~190, r-b ~60); the pink floor has g < b, the yellow countdown digits are small
    m = ((r > 205) & (g > 190) & (g - b > 8) & (r - b > 30)).astype(np.uint8)
    m[:, :55] = 0                       # team panels
    m[int(sm.shape[0] * 0.80):, :] = 0  # text box / buttons
    if int(m.sum()) < 250:
        return None
    n, lab, st, cen = cv2.connectedComponentsWithStats(cv2.dilate(m, _K), 8)
    best = None
    for i in range(1, n):
        x, y, bw, bh, _ = st[i]
        px = int(m[lab == i].sum())
        # the ring is ~150 px across at this scale; a countdown digit or a type icon is far smaller
        if bw >= 90 and bh >= 60 and px >= 250 and (best is None or px > best[2]):
            ys, xs = np.nonzero((lab == i) & (m > 0))
            best = ((xs.min() + xs.max()) / 2.0 * 1.5, (ys.min() + ys.max()) / 2.0 * 1.5, px)
    return best


def spot(img, spots_xy, row):
    """The spot k of map row `row` under the glow, or None. spots_xy = lairmap's [[f, k, x, y], ...] (960 scale)."""
    g = find(img)
    if not g:
        return None
    xs = sorted((abs(x - g[0]), k) for f, k, x, y in spots_xy if f == row)
    if not xs or xs[0][0] > 90 or (len(xs) > 1 and xs[1][0] - xs[0][0] < 60):
        return None
    return xs[0][1]
