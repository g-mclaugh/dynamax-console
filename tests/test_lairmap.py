"""Lair map reader: the three known layouts, snapping a misread to them, and the saved pictures that once read wrong."""
import json
import os
import sys

import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'bridge'))
import lairmap  # noqa: E402

A = lairmap.LAYOUTS['A']['links']
CENTERS = {(f, k): (100.0 * k, 100.0 * f) for f in range(3) for k in range(4)}


def test_exact_layout_is_left_alone():
    cross = [dict(x=1, y=2, sources=[(1, 2), (1, 3)]), dict(x=3, y=4, sources=[(1, 0), (1, 1)])]
    links = [[list(l) for l in r] for r in A] + [[[0]] * 4]
    out = lairmap.snap_layout(links, cross, CENTERS)
    assert out[2] is None and out[0] is links and out[1] is cross


def test_lost_lines_are_put_back():
    # run_154723: the Dragon cloud had no lines; run_151910: 2A and 2B lost their line to 3C
    for bad in ([[[0, 1], [1, 3]], [[0, 1, 2], [0, 1, 2], [], [2, 3]]], [[[0, 1], [1, 2, 3]], [[0, 1], [0, 1], [2, 3], [2, 3]]]):
        out = lairmap.snap_layout(bad + [[[0]] * 4], [], CENTERS)
        assert out and out[0][:2] == A and out[2]['layout'] == 'A'
        assert sorted(c['sources'] for c in out[1]) == [[(1, 0), (1, 1)], [(1, 2), (1, 3)]]


def test_nonsense_is_not_trusted():
    assert lairmap.snap_layout([[[1], [2]], [[], [], [], []], [[0]] * 4], [], CENTERS) is None


def test_saved_pictures_read_as_expected():
    exp = json.load(open(os.path.join(ROOT, 'tests', 'lair_pics', 'expected.json')))
    for name, links in exp.items():
        r = lairmap.analyse(cv2.imread(os.path.join(ROOT, 'tests', 'lair_pics', name)))
        assert r['ok'] and r['links'] == links, name


def test_scientist_on_a_type_label_is_no_sprite():
    # run_143653: white letters of the GHOST label read as a scientist and showed beside the backpacker on one line
    pic = cv2.imread(os.path.join(ROOT, 'tests', 'lair_pics', 'dim_dragon_cloud_run_154723.jpg'))
    lab = lairmap._label_boxes(pic)[0]
    ev = [('scientist', lab[0] / 1.5, lab[1] / 1.5, 0.9)]
    assert lairmap.clean_events(pic, ev) == []
