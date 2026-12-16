#!/usr/bin/env python3
"""
Maintainer: how well does the silhouette matcher name the library's own pictures? Leave-one-out: each picture is taken out and
named with the rest, the way the console names a spot (only Pokemon that can have the type on the picture's label, read by
tools/sil_picker and cached in local/label_cache.json). Runs both matchers on the same pictures:

    old       the library picture's core slid anywhere in the new crop (before 2026-12-16)
    anchored  the outlines above the type label, when both pictures show their label (else as old)

    python tools/bench_silhouettes.py [--local] [--no-labels] [--show N]

--local adds what this PC learnt (local/silhouettes). Only pictures whose species has another picture are counted: a lone picture
cannot be named right. Prints top-1 / top-3 for each matcher and the pictures one gets right and the other wrong.
"""
import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIL = os.path.join(ROOT, 'bridge', 'silhouettes')
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'bridge'))
import cv2  # noqa: E402
import spots  # noqa: E402


def pictures(lib, use_local):
    """[(species, index in lib.items[species], png path)] in the order Library.load reads them."""
    out = []
    bad = spots.rejected(SIL)
    import json
    have = set(json.load(open(os.path.join(SIL, 'manifest.json'))).get('sha1', [])) if use_local else set()
    for sp, lst in lib.items.items():
        files = []
        for root in [SIL] + ([lib.local] if use_local and lib.local else []):
            d = os.path.join(root, sp)
            if os.path.isdir(d):
                fs = [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.endswith('.png')]
                files += [f for f in fs if spots._sha1(f) not in bad and (root == SIL or spots._sha1(f) not in have)]
        # Library.load skips rejected / already-shipped files: keep the paths that still load, in order
        keep = [f for f in files if (g := cv2.imread(f, cv2.IMREAD_GRAYSCALE)) is not None and g.shape == (spots.SIZE, spots.SIZE)]
        for i in range(len(lst)):
            out.append((sp, i, keep[i] if len(keep) == len(lst) else None))
    return out


def rank(scores, sp, lib, label):
    names = [s for s, _ in scores if lib.has_type(s, label)] if label else [s for s, _ in scores]
    return names.index(sp) + 1 if sp in names else 999, (names[0] if names else '?')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--local', action='store_true', help="also what this PC learnt (local/silhouettes)")
    ap.add_argument('--no-labels', action='store_true', help='rank among every species (no type filter)')
    ap.add_argument('--show', type=int, default=25, help='how many changed pictures to list')
    a = ap.parse_args()
    lib = spots.Library(SIL, local=spots.LOCAL_SIL if a.local else None)
    sil_picker = None
    if not a.no_labels:
        try:
            import sil_picker
        except ImportError:
            print('(no sil_picker: ranking among every species)')
    pics = [p for p in pictures(lib, a.local) if len(lib.items[p[0]]) >= 2]
    print('%d pictures of %d species with 2+ pictures' % (len(pics), len({p[0] for p in pics})))
    res = {'old': [], 'anchored': []}
    labelled = anch = 0
    t0 = {'old': 0.0, 'anchored': 0.0}
    for n, (sp, i, path) in enumerate(pics):
        lst = lib.items[sp]
        c = lst[i]
        label = sil_picker.label_of(open(path, 'rb').read()) if sil_picker and path else ''
        labelled += bool(label)
        anch += spots.label_anchor(c) is not None
        lib.items[sp] = lst[:i] + lst[i + 1:]
        for mode in res:
            lib.anchored = mode == 'anchored'
            t = time.time()
            sc = lib.scores(c)
            t0[mode] += time.time() - t
            res[mode].append(rank(sc, sp, lib, label) + (sp, path))
        lib.items[sp] = lst
        if n and n % 100 == 0:
            print('  %d of %d' % (n, len(pics)))
    if sil_picker:
        sil_picker.save_cache()
    N = len(pics)
    print('type label read on %d of %d; label found for anchoring on %d (%.0f%%)' % (labelled, N, anch, 100.0 * anch / max(1, N)))
    for mode, r in res.items():
        t1 = sum(x[0] == 1 for x in r); t3 = sum(x[0] <= 3 for x in r)
        print('%-9s top-1 %3d/%d (%.1f%%)   top-3 %3d/%d (%.1f%%)   %.0f ms a picture'
              % (mode, t1, N, 100.0 * t1 / N, t3, N, 100.0 * t3 / N, 1000 * t0[mode] / N))
    won = [(o, n) for o, n in zip(res['old'], res['anchored']) if o[0] != 1 and n[0] == 1]
    lost = [(o, n) for o, n in zip(res['old'], res['anchored']) if o[0] == 1 and n[0] != 1]
    print('anchored fixes %d, breaks %d' % (len(won), len(lost)))
    for title, lst in (('fixed', won), ('broken', lost)):
        for o, nn in lst[:a.show]:
            print('  %-6s %-22s old: %-20s anchored: %-20s %s' % (title, o[2], o[1], nn[1], os.path.relpath(o[3], ROOT) if o[3] else ''))


if __name__ == '__main__':
    main()
