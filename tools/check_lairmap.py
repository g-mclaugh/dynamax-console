"""Reads every stitched lair picture in tests/lair_pics (or the folders / files given) and compares the links with expected.json.

    python tools/check_lairmap.py [picture or folder ...]

Add a picture that read wrongly (the lair_map.jpg inside a map_frames run folder) with its right links to expected.json."""
import glob
import json
import os
import sys

import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'bridge'))
import lairmap  # noqa: E402


def main(args):
    pics = []
    for a in args or [os.path.join(ROOT, 'tests', 'lair_pics')]:
        pics += sorted(glob.glob(os.path.join(a, '*.jpg'))) if os.path.isdir(a) else [a]
    exp_path = os.path.join(ROOT, 'tests', 'lair_pics', 'expected.json')
    exp = json.load(open(exp_path)) if os.path.exists(exp_path) else {}
    bad = 0
    for p in pics:
        r = lairmap.analyse(cv2.imread(p))
        name = os.path.basename(p)
        if not r['ok']:
            print('FAIL  %-32s %s' % (name, r['why'])); bad += 1
        elif name in exp and r['links'] != exp[name]:
            print('DIFF  %-32s %s (expected %s)' % (name, r['links'], exp[name])); bad += 1
        else:
            print('ok    %-32s %s' % (name, r['links']))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
