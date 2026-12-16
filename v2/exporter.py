"""
Sharing silhouettes. The library in bridge/silhouettes/ ships with the repo; every player's console adds what it learns to local/silhouettes/ (not committed) as they play
(each fight saves the silhouette of the spot it was fought at under the foe's name). "Export new silhouettes" on the console packs
every silhouette that is not in the shipped library and was not exported before into one zip in exports/, to attach to a GitHub
issue. The maintainer merges zips with tools/import_silhouettes.py.

The shipped library is listed in bridge/silhouettes/manifest.json (sha1 of each png), so files the repo already has never go out.
"""
import hashlib
import json
import os
import platform
import time
import urllib.request
import zipfile


def sha1(path):
    with open(path, 'rb') as fh:
        return hashlib.sha1(fh.read()).hexdigest()


def library_files(sil_dir, views=True):
    """(species, relative path) of every silhouette png: <Species>/NN.png and, with views, <Species>/_views/*.png."""
    out = []
    for sp in sorted(os.listdir(sil_dir)):
        d = os.path.join(sil_dir, sp)
        if sp.startswith('_') or not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            if f.endswith('.png'):
                out.append((sp, sp + '/' + f))
        vd = os.path.join(d, '_views')
        if views and os.path.isdir(vd):
            for f in sorted(os.listdir(vd)):
                if f.endswith('.png'):
                    out.append((sp, sp + '/_views/' + f))
    return out


def _load(path, default):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:
        return default


def pending(sil_dir, exports_dir, shipped_dir=None):
    """The silhouettes an export would send: not shipped with the repo, not exported before."""
    shipped = set(_load(os.path.join(shipped_dir or sil_dir, 'manifest.json'), {}).get('sha1', []))
    sent = set(_load(os.path.join(exports_dir, 'exported.json'), []))
    out = []
    if not os.path.isdir(sil_dir):
        return out
    for sp, rel in library_files(sil_dir):
        h = sha1(os.path.join(sil_dir, rel))
        if h not in shipped and h not in sent:
            out.append((sp, rel, h))
    return out


def count(sil_dir, exports_dir, shipped_dir=None):
    new = pending(sil_dir, exports_dir, shipped_dir)
    named = [x for x in new if '/_views/' not in x[1]]
    return dict(silhouettes=len(named), views=len(new) - len(named), species=len({x[0] for x in new}))


def export(sil_dir, exports_dir, version='', shipped_dir=None, mark=True):
    """Write exports/silhouettes_<time>.zip with every pending silhouette (and the species' type labels). Returns its path and
    the counts, or None when there is nothing new."""
    new = pending(sil_dir, exports_dir, shipped_dir)
    if not new:
        return None
    os.makedirs(exports_dir, exist_ok=True)
    name = 'silhouettes_%s.zip' % time.strftime('%Y%m%d_%H%M%S')
    path = os.path.join(exports_dir, name)
    meta = _load(os.path.join(sil_dir, 'types.json'), {})
    species = sorted({sp for sp, _, _ in new})
    info = dict(made=time.strftime('%Y-%m-%d %H:%M'), console=version, python=platform.python_version(),
                counts=count(sil_dir, exports_dir, shipped_dir), species=species)
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for sp, rel, _ in new:
            z.write(os.path.join(sil_dir, rel), 'silhouettes/' + rel)
        z.writestr('silhouettes/types.json', json.dumps({sp: meta[sp] for sp in species if sp in meta}, indent=1))
        z.writestr('info.json', json.dumps(info, indent=1))
    hashes = [h for _, _, h in new]
    if mark:
        mark_exported(exports_dir, hashes)
    return dict(path=path, name=name, hashes=hashes, **info['counts'])


def mark_exported(exports_dir, hashes):
    os.makedirs(exports_dir, exist_ok=True)
    sent = _load(os.path.join(exports_dir, 'exported.json'), [])
    with open(os.path.join(exports_dir, 'exported.json'), 'w', encoding='utf-8') as fh:
        json.dump(sorted(set(sent) | set(hashes)), fh)


UPLOAD_URL = 'https://pokeutilities.com/api/silhouettes/upload'


def upload_enabled(local_dir):
    """Automatic upload is on unless the player created local/no_upload (the control page's checkbox does that)."""
    return not os.path.exists(os.path.join(local_dir, 'no_upload'))


def upload(sil_dir, exports_dir, version='', shipped_dir=None, url=UPLOAD_URL, min_new=1):
    """Send everything pending to the maintainer's review queue (nothing goes into the library until it is reviewed there).
    The zip is the same one "Export new silhouettes" makes; exported.json is only updated when the server accepted it, so a
    failed upload (offline, server down) is simply tried again next time. Returns the counts, None when there was too little new,
    or raises."""
    if len(pending(sil_dir, exports_dir, shipped_dir)) < min_new:
        return None
    r = export(sil_dir, exports_dir, version, shipped_dir, mark=False)
    if not r:
        return None
    try:
        with open(r['path'], 'rb') as fh:
            data = fh.read()
        req = urllib.request.Request(url, data=data, method='POST', headers={'Content-Type': 'application/zip', 'User-Agent': 'dynamax-console/' + (version or '?')})
        with urllib.request.urlopen(req, timeout=30) as resp:
            if resp.status != 200:
                raise RuntimeError('server answered %s' % resp.status)
        mark_exported(exports_dir, r['hashes'])
    finally:
        try:
            os.remove(r['path'])      # the zip was only a carrier; the manual export keeps its own
        except OSError:
            pass
    return {k: r[k] for k in ('silhouettes', 'views', 'species')}


def write_manifest(sil_dir):
    """Maintainer: list the shipped library (run before each commit of bridge/silhouettes)."""
    hs = sorted(sha1(os.path.join(sil_dir, rel)) for _, rel in library_files(sil_dir))
    with open(os.path.join(sil_dir, 'manifest.json'), 'w', encoding='utf-8') as fh:
        json.dump(dict(note='sha1 of every silhouette shipped with the repo (tools/import_silhouettes.py keeps it up to date)', sha1=hs), fh, indent=0)
    return len(hs)


def diagnostics(bridge_dir, diag_dir, exports_dir, limit_mb=9.5):
    """exports/diagnostics_<time>.zip, small enough for Discord (under 10 MB): the reader's log (last 6000 lines), the newest
    lair's map frames (re-saved at lower JPEG quality, every 2nd one if still too big) with its lair.json and stitched picture,
    and the run stats. This is what is needed to see why a map did not read or advice went wrong."""
    import glob
    import cv2
    os.makedirs(exports_dir, exist_ok=True)
    runs = sorted(glob.glob(os.path.join(bridge_dir, 'map_frames', 'run_*')), key=os.path.getmtime)[-1:]
    log = os.path.join(diag_dir, 'reader2_log.jsonl')
    lines = []
    if os.path.exists(log):
        with open(log, encoding='utf-8', errors='replace') as fh:
            lines = fh.readlines()[-6000:]
    path = os.path.join(exports_dir, 'diagnostics_%s.zip' % time.strftime('%Y%m%d_%H%M%S'))
    for step, quality in ((1, 60), (2, 55), (3, 45), (4, 40)):
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('reader2_log.jsonl', ''.join(lines))
            for f in ('lair_stats.jsonl',):
                if os.path.exists(os.path.join(diag_dir, f)):
                    z.write(os.path.join(diag_dir, f), f)
            for r in runs:
                name = os.path.basename(r)
                for f in ('lair.json', 'lair_map.jpg'):
                    if os.path.exists(os.path.join(r, f)):
                        z.write(os.path.join(r, f), '%s/%s' % (name, f))
                frames = sorted(glob.glob(os.path.join(r, '[0-9]*.jpg')))
                for f in frames[::step]:
                    im = cv2.imread(f)
                    if im is None:
                        continue
                    ok, buf = cv2.imencode('.jpg', im, [cv2.IMWRITE_JPEG_QUALITY, quality])
                    if ok:
                        z.writestr('%s/%s' % (name, os.path.basename(f)), buf.tobytes())
        if os.path.getsize(path) <= limit_mb * 1024 * 1024:
            break
    return dict(path=path, name=os.path.basename(path), mb=round(os.path.getsize(path) / 1048576, 1), runs=[os.path.basename(r) for r in runs])
