"""spots.label_anchor / compare on the shipped library: python tests/test_spots.py
(how well the library names itself, old vs anchored matching: tools/bench_silhouettes.py)"""
import glob
import os
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'bridge'))
import spots  # noqa: E402

pics = [spots._from_png(g) for f in sorted(glob.glob(os.path.join(ROOT, 'bridge', 'silhouettes', '*', '*.png')))
        if (g := cv2.imread(f, cv2.IMREAD_GRAYSCALE)) is not None and g.shape == (spots.SIZE, spots.SIZE)]
assert len(pics) > 100, 'library missing'

# the type label is found on (nearly) every library picture
found = [spots.label_anchor(c) for c in pics]
rate = sum(a is not None for a in found) / len(pics)
assert rate >= 0.95, 'label found on only %.0f%% of the library' % (100 * rate)

# the same spot framed a few px differently (the cloud's centroid moved): the anchor moves with it and the pictures still match
ok = n = 0
for c, a in list(zip(pics, found))[::7]:
    if a is None:
        continue
    for dx, dy in ((6, -5), (-7, 4)):
        moved = cv2.warpAffine(c, np.float32([[1, 0, dx], [0, 1, dy]]), (spots.SIZE, spots.SIZE), borderMode=cv2.BORDER_REPLICATE)
        b = spots.label_anchor(moved)
        n += 1
        if b is not None and abs(b[0] - a[0] - dx) <= 1 and abs(b[1] - a[1] - dy) <= 1 and spots.compare(spots.parts(moved), spots.parts(c)) >= 0.9:
            ok += 1
assert ok >= 0.9 * n, 'shifted pictures re-anchored right only %d of %d times' % (ok, n)

# a library that is told not to anchor gives the old scores (what tools/bench_silhouettes.py compares against)
lib = spots.Library(os.path.join(ROOT, 'bridge', 'silhouettes'), local=None)
sp = next(iter(lib.items))
q = lib.items[sp][0]
assert lib.scores(q)[0][0] == sp
lib.anchored = False
assert lib.scores(q)[0] == (sp, 1.0)
# the two Basculin forms share one silhouette: their fins' rise tells them apart (spots.FORMS)
for form, red in ((spots.FORMS[0], True), (spots.FORMS[1], False)):
    for f in sorted(glob.glob(os.path.join(ROOT, 'bridge', 'silhouettes', form, '*.png'))):
        r = spots.fin_rise(spots._from_png(cv2.imread(f, cv2.IMREAD_GRAYSCALE)))
        assert r is not None and (r <= spots.FORM_RED if red else r >= spots.FORM_BLUE), '%s reads %s' % (f, r)
print('ok: label on %.0f%% of %d pictures, %d of %d shifted pictures re-anchored' % (100 * rate, len(pics), ok, n))
