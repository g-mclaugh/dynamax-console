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


UNCONFIRMED = '_unconfirmed'


def arc(rel):
    """Where a file goes in the zip, under silhouettes/: an unconfirmed picture (_unconfirmed/<Guess>/guess_*.png) goes in as
    <Guess>/guess_*.png, the one shape the queue accepts besides <Species>/NN.png and <Species>/_views/*.png."""
    return rel[len(UNCONFIRMED) + 1:] if rel.startswith(UNCONFIRMED + '/') else rel


def is_unconfirmed(rel):
    return os.path.basename(rel).startswith('guess_')


def library_files(sil_dir, views=True):
    """(species, relative path) of every silhouette png: <Species>/NN.png and, with views, <Species>/_views/*.png and the pictures
    of spots nobody fought, _unconfirmed/<guess or Unknown>/guess_*.png (review only: never matched with)."""
    out = []
    ud = os.path.join(sil_dir, UNCONFIRMED)
    if views and os.path.isdir(ud):
        for sp in sorted(os.listdir(ud)):
            d = os.path.join(ud, sp)
            if os.path.isdir(d):
                for f in sorted(os.listdir(d)):
                    if f.endswith('.png'):
                        out.append((sp, '%s/%s/%s' % (UNCONFIRMED, sp, f)))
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
    shipped |= set(_load(os.path.join(shipped_dir or sil_dir, 'rejected.json'), {}).get('sha1', []))    # taken out as wrong: never again
    sent = set(_load(os.path.join(exports_dir, 'exported.json'), []))
    out = []
    if not os.path.isdir(sil_dir):
        return out
    for sp, rel in library_files(sil_dir):
        h = sha1(os.path.join(sil_dir, rel))
        if h not in shipped and h not in sent:
            out.append((sp, rel, h))
    return out


def _counts(new):
    views = [x for x in new if '/_views/' in x[1]]
    unconf = [x for x in new if is_unconfirmed(x[1])]
    named = [x for x in new if x not in views and x not in unconf]
    return dict(silhouettes=len(named), views=len(views), unconfirmed=len(unconf), species=len({x[0] for x in named + views}))


def count(sil_dir, exports_dir, shipped_dir=None):
    return _counts(pending(sil_dir, exports_dir, shipped_dir))


def export(sil_dir, exports_dir, version='', shipped_dir=None, mark=True, new=None, suffix=''):
    """Write exports/silhouettes_<time><suffix>.zip with every pending silhouette (or only `new`, a part of pending()) and the
    species' type labels. Returns its path and the counts, or None when there is nothing new."""
    if new is None:
        new = pending(sil_dir, exports_dir, shipped_dir)
    if not new:
        return None
    os.makedirs(exports_dir, exist_ok=True)
    name = 'silhouettes_%s%s.zip' % (time.strftime('%Y%m%d_%H%M%S'), suffix)
    path = os.path.join(exports_dir, name)
    meta = _load(os.path.join(sil_dir, 'types.json'), {})
    species = sorted({sp for sp, rel, _ in new if not is_unconfirmed(rel)})
    info = dict(made=time.strftime('%Y-%m-%d %H:%M'), console=version, python=platform.python_version(),
                counts=_counts(new), species=species)
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for sp, rel, _ in new:
            z.write(os.path.join(sil_dir, rel), 'silhouettes/' + arc(rel))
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


BATCH_BYTES = 2 * 1024 * 1024    # per upload: a 15 MB backlog in one request was refused (502) in front of the server


def batches(sil_dir, new, max_bytes=BATCH_BYTES):
    """Split pending() into parts of at most max_bytes of png (pngs barely compress, so the zip is about that size). Species stay
    whole where they fit, so a reviewer sees each one in a single zip; one bigger than max_bytes alone is cut into pieces."""
    by_sp = {}
    for x in new:
        by_sp.setdefault(x[0], []).append((x, os.path.getsize(os.path.join(sil_dir, x[1]))))
    out, cur, size = [], [], 0
    for sp in sorted(by_sp):
        files = by_sp[sp]
        total = sum(s for _, s in files)
        if total > max_bytes:
            for x, s in files:
                if cur and size + s > max_bytes:
                    out.append(cur)
                    cur, size = [], 0
                cur.append(x)
                size += s
            continue
        if cur and size + total > max_bytes:
            out.append(cur)
            cur, size = [], 0
        cur.extend(x for x, _ in files)
        size += total
    if cur:
        out.append(cur)
    return out


def drop_views(sil_dir, items):
    """Delete the views among `items` (pending() entries) once the review queue has them: they are training material for the
    maintainer, never used for matching on this PC, so after an accepted upload the local copy only takes space. Named
    silhouettes stay (the console matches with them; spots.prune_local drops them once an update ships them)."""
    gone = 0
    for _, rel, _ in items:
        if '/_views/' not in rel and not is_unconfirmed(rel):
            continue
        try:
            os.remove(os.path.join(sil_dir, rel))
            gone += 1
        except OSError:
            pass
    for sp in {x[0] for x in items}:
        for d in (os.path.join(sil_dir, sp, '_views'), os.path.join(sil_dir, UNCONFIRMED, sp)):
            try:
                os.rmdir(d)     # only if now empty
            except OSError:
                pass
    return gone


def upload(sil_dir, exports_dir, version='', shipped_dir=None, url=UPLOAD_URL, min_new=1, max_bytes=BATCH_BYTES):
    """Send everything pending to the maintainer's review queue (nothing goes into the library until it is reviewed there), in
    zips of about max_bytes each. Each zip is an "Export new silhouettes" zip of its part; exported.json is updated after each
    one the server accepted, so after a failure (offline, server down) only the rest is tried again next time; the views in an
    accepted part are then deleted here (drop_views). Returns the counts
    sent (with 'error' when a later part failed), None when there was too little new, or raises when no part got through."""
    new = pending(sil_dir, exports_dir, shipped_dir)
    if len(new) < min_new:
        return None
    parts = batches(sil_dir, new, max_bytes)
    sent = []
    for i, part in enumerate(parts, 1):
        try:
            r = export(sil_dir, exports_dir, version, shipped_dir, mark=False, new=part,
                       suffix='_part%02d' % i if len(parts) > 1 else '')
            try:
                with open(r['path'], 'rb') as fh:
                    data = fh.read()
                req = urllib.request.Request(url, data=data, method='POST', headers={'Content-Type': 'application/zip', 'User-Agent': 'dynamax-console/' + (version or '?')})
                with urllib.request.urlopen(req, timeout=60) as resp:
                    if resp.status != 200:
                        raise RuntimeError('server answered %s' % resp.status)
                mark_exported(exports_dir, r['hashes'])
                sent.extend(part)
                drop_views(sil_dir, part)
            finally:
                try:
                    os.remove(r['path'])      # the zip was only a carrier; the manual export keeps its own
                except OSError:
                    pass
        except Exception as e:
            if not sent:
                raise
            return dict(_counts(sent), error='sent %d of %d parts, then: %s' % (i - 1, len(parts), e))
    return _counts(sent)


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
