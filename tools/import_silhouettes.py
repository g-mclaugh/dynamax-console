#!/usr/bin/env python3
"""
Maintainer: merge silhouette zips that players exported from their consoles (attached to GitHub issues) into the library.

    python tools/import_silhouettes.py path\\to\\silhouettes_20261212_141500.zip [more.zip ...]
    python tools/import_silhouettes.py --dry-run some.zip      # only show what it would add
    python tools/import_silhouettes.py --decisions decisions.json some.zip   # only what you confirmed in tools/review_silhouettes.py
    python tools/import_silhouettes.py --check                 # how well the library names its own silhouettes (leave-one-out)

Each named silhouette becomes bridge/silhouettes/<Species>/NN.png (next free number); views go to <Species>/_views/ (kept out of
git by .gitignore: training material, not used for matching yet). A png already in the library (same bytes) is skipped. Species
the game data does not know are reported and skipped. Type labels are merged into types.json, and manifest.json is rewritten so
players' next exports leave these out. Review with --check, then commit bridge/silhouettes.
"""
import argparse
import hashlib
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIL = os.path.join(ROOT, 'bridge', 'silhouettes')
sys.path.insert(0, os.path.join(ROOT, 'v2'))
sys.path.insert(0, os.path.join(ROOT, 'bridge'))
import exporter  # noqa: E402
from spots import canon  # noqa: E402


def known_species():
    d = json.load(open(os.path.join(ROOT, 'core', 'data.json'), encoding='utf-8'))
    out = set()
    for m in d['rentals'] + d['bosses']:
        out.add(((m.get('form') or '') + ' ' + m['name']).strip())
        out.add(m['name'])
    return out


def rejected_sha1():
    """Pictures taken out of the library as wrong (tools/audit_silhouettes.py): never imported again."""
    try:
        return set(json.load(open(os.path.join(SIL, 'rejected.json'), encoding='utf-8')).get('sha1', []))
    except (OSError, ValueError):
        return set()


def merge(zips, dry, decisions=None):
    have = {exporter.sha1(os.path.join(SIL, rel)) for _, rel in exporter.library_files(SIL)} | rejected_sha1()
    names = known_species()
    meta_f = os.path.join(SIL, 'types.json')
    meta = json.load(open(meta_f)) if os.path.exists(meta_f) else {}
    added, skipped, unknown, rejected = {}, 0, set(), 0
    for zp in zips:
        with zipfile.ZipFile(zp) as z:
            info = json.loads(z.read('info.json')) if 'info.json' in z.namelist() else {}
            print('%s: %s' % (os.path.basename(zp), info.get('counts', '')))
            labels = json.loads(z.read('silhouettes/types.json')) if 'silhouettes/types.json' in z.namelist() else {}
            for n in sorted(z.namelist()):
                if not n.endswith('.png') or not n.startswith('silhouettes/'):
                    continue
                parts = n.split('/')[1:]
                sp, view = canon(parts[0]), len(parts) == 3 and parts[1] == '_views'     # an older console's name: today's
                if exporter.is_unconfirmed(n) and decisions is None:
                    rejected += 1     # a spot nobody fought, under a guessed name: only ever imported as confirmed in the review
                    continue
                if decisions is not None:
                    if view:        # views follow their species: kept when one of its silhouettes was confirmed under that name
                        if sp not in {v for v in decisions.values() if v}:
                            continue
                    else:
                        want = decisions.get(os.path.basename(zp) + '/' + n)
                        if not want or (exporter.is_unconfirmed(n) and canon(want) == 'Unknown'):
                            rejected += 1
                            continue
                        sp = canon(want)
                if sp not in names:
                    unknown.add(sp)
                    continue
                data = z.read(n)
                h = hashlib.sha1(data).hexdigest()
                if h in have:
                    skipped += 1
                    continue
                have.add(h)
                d = os.path.join(SIL, sp, '_views') if view else os.path.join(SIL, sp)
                if view:
                    out = os.path.join(d, os.path.basename(zp)[:-4] + '_' + parts[2])
                else:
                    os.makedirs(d, exist_ok=True) if not dry else None
                    k = len([f for f in os.listdir(d) if f.endswith('.png')]) + 1 if os.path.isdir(d) else 1
                    while os.path.exists(os.path.join(d, '%02d.png' % k)):     # numbers can have gaps (a duplicate removed)
                        k += 1
                    out = os.path.join(d, '%02d.png' % k)
                if not dry:
                    os.makedirs(d, exist_ok=True)
                    with open(out, 'wb') as fh:
                        fh.write(data)
                if exporter.is_unconfirmed(n) and not dry:      # its spot's type is in its name: guess_<run>_<spot>_<type>.png
                    lab = os.path.basename(n)[:-4].rsplit('_', 1)[-1].lower()
                    if lab and lab != 'x':
                        cur = meta.setdefault(sp, [])
                        cur.extend([lab] if lab not in cur else [])
                key = sp + (' (views)' if view else '')
                added[key] = added.get(key, 0) + 1
            for sp, labs in ((canon(k), v) for k, v in labels.items()):
                if sp in names and (decisions is None or sp in {v for v in decisions.values() if v}):
                    cur = meta.setdefault(sp, [])
                    cur.extend(l for l in labs if l not in cur)
    for k in sorted(added):
        print('  + %-28s %d' % (k, added[k]))
    print('added %d, already had %d' % (sum(added.values()), skipped))
    if decisions is not None:
        print('left out (rejected or not reviewed): %d' % rejected)
    if unknown:
        print('skipped unknown species (typo? not a rental?): ' + ', '.join(sorted(unknown)))
    if not dry and added:
        json.dump(meta, open(meta_f, 'w'))
        print('manifest: %d files' % exporter.write_manifest(SIL))


def check():
    """Leave-one-out: name each library silhouette with the rest of the library, and count how often the best match is right."""
    import cv2
    import spots
    lib = spots.Library(SIL, local=None)
    try:                # each picture's type label (cached by the review/audit pages): like the console, only species of that type
        import sil_picker
    except ImportError:
        sil_picker = None
    ok = tot = 0
    bad = []
    for sp, crops in sorted(lib.items.items()):
        if len(crops) < 2:
            continue
        files = sorted(f for f in os.listdir(os.path.join(SIL, sp)) if f.endswith('.png'))
        for i, c in enumerate(crops):
            rest = crops[:i] + crops[i + 1:]
            lib.items[sp] = rest
            label = sil_picker.label_of(open(os.path.join(SIL, sp, files[i]), 'rb').read()) if sil_picker and len(files) == len(crops) else None
            sc = lib.match(lib.scores(c), label, top=1)
            lib.items[sp] = crops
            tot += 1
            if sc and sc[0][0] == sp:
                ok += 1
            else:
                bad.append('%s #%d -> %s' % (sp, i + 1, sc[0][0] if sc else '?'))
    print('right first guess: %d of %d (%.0f%%), among Pokemon of the type on each picture' % (ok, tot, 100.0 * ok / max(1, tot)))
    for b in bad[:40]:
        print('  ' + b)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('zips', nargs='*')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--decisions', help='decisions.json from tools/review_silhouettes.py: add only what was confirmed there')
    a = ap.parse_args()
    if a.zips:
        merge(a.zips, a.dry_run, json.load(open(a.decisions, encoding='utf-8')) if a.decisions else None)
    if a.check:
        check()
    if not a.zips and not a.check:
        ap.print_help()
