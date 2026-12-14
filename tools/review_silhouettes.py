#!/usr/bin/env python3
"""
Maintainer: look through the silhouettes players shared before they join the library (a second set of eyes on the names).

    python tools/review_silhouettes.py silhouettes_....zip [more.zip ...]     # writes exports/review/index.html and opens it
    python tools/import_silhouettes.py --decisions <downloaded decisions.json> silhouettes_....zip

Each new silhouette is shown with the Pokemon the player named it, a library picture of that Pokemon, and (when opencv is installed)
what the library itself would guess. Disagreements come first. Click a picture to reject it, or type another name under it if the
player named it wrong. "Download decisions" saves decisions.json; the import then adds only what you confirmed.
"""
import argparse
import base64
import hashlib
import html
import json
import os
import sys
import webbrowser
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIL = os.path.join(ROOT, 'bridge', 'silhouettes')
sys.path.insert(0, os.path.join(ROOT, 'v2'))
sys.path.insert(0, os.path.join(ROOT, 'bridge'))
import exporter  # noqa: E402
from import_silhouettes import known_species  # noqa: E402


def collect(zips):
    have = {exporter.sha1(os.path.join(SIL, rel)) for _, rel in exporter.library_files(SIL)}
    names = known_species()
    items, seen = [], set()
    for zp in zips:
        with zipfile.ZipFile(zp) as z:
            for n in sorted(z.namelist()):
                parts = n.split('/')
                if not n.startswith('silhouettes/') or not n.endswith('.png') or len(parts) != 3 or parts[1] == '_views':
                    continue
                data = z.read(n)
                h = hashlib.sha1(data).hexdigest()
                if h in have or h in seen:
                    continue
                seen.add(h)
                items.append({'key': os.path.basename(zp) + '/' + n, 'species': parts[1], 'png': data, 'known': parts[1] in names})
    return items


def guesses(items):
    try:
        import cv2
        import numpy as np
        import spots
    except Exception:
        return
    lib = spots.Library(SIL)
    for it in items:
        p = cv2.imdecode(np.frombuffer(it['png'], np.uint8), cv2.IMREAD_GRAYSCALE)
        if p is None or p.shape != (spots.SIZE, spots.SIZE) or not lib.items:
            continue
        sc = lib.scores(spots._from_png(p))
        it['guess'] = sc[:2]


def b64(data):
    return 'data:image/png;base64,' + base64.b64encode(data).decode()


def reference(species):
    d = os.path.join(SIL, species)
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            if f.endswith('.png'):
                return b64(open(os.path.join(d, f), 'rb').read())
    return ''


def page(items):
    def disagrees(it):
        g = it.get('guess')
        return (not it['known']) or (g is not None and g[0][0] != it['species'])
    items.sort(key=lambda i: (not disagrees(i), i['species']))
    names = sorted(known_species())
    cards = []
    for i, it in enumerate(items):
        g = it.get('guess')
        gtxt = '' if not g else 'library guess: %s %.2f' % (g[0][0], g[0][1])
        ref = reference(it['species'])
        flag = ' flag' if disagrees(it) else ''
        warn = '' if it['known'] else '<div class="w">not a rental/boss name we know</div>'
        cards.append(
            '<div class="c%s" data-key="%s" data-sp="%s"><div class="t">%s</div>%s'
            '<div class="p"><img src="%s" title="shared">%s</div><div class="g">%s</div>'
            '<input list="sp" placeholder="actually..." class="re"><div class="s">keep</div></div>' % (
                flag, html.escape(it['key'], True), html.escape(it['species'], True), html.escape(it['species']), warn, b64(it['png']),
                ('<img src="%s" title="library picture of %s" class="ref">' % (ref, html.escape(it['species'], True))) if ref else '',
                html.escape(gtxt), ))
    opts = ''.join('<option value="%s">' % html.escape(n, True) for n in names)
    return PAGE.replace('@@CARDS@@', '\n'.join(cards)).replace('@@OPTS@@', opts).replace('@@N@@', str(len(items)))


PAGE = '''<!doctype html><meta charset="utf-8"><title>Review silhouettes</title>
<style>body{font:14px system-ui;background:#1b1b22;color:#eee;margin:16px}.grid{display:flex;flex-wrap:wrap;gap:10px}
.c{background:#2a2a34;border:2px solid #3a3a48;border-radius:8px;padding:8px;width:340px;cursor:pointer}.c.flag{border-color:#e8a33d}
.c.rej{opacity:.45;border-color:#c0392b}.t{font-weight:700;font-size:16px}.w{color:#e8a33d}.p{display:flex;gap:6px;margin:6px 0}
.p img{width:150px;height:150px;background:#000;image-rendering:auto}.p img.ref{opacity:.8}.g{color:#aaa;min-height:18px}
.s{font-weight:700;color:#5fd38d}.c.rej .s{color:#e5604f}.re{width:95%;margin:4px 0;background:#15151b;color:#eee;border:1px solid #555}
#bar{position:sticky;top:0;background:#1b1b22;padding:8px 0;z-index:5}button{font-size:15px;padding:6px 12px}</style>
<div id="bar"><b>@@N@@ new silhouettes.</b> Left = shared, right = a library picture of that Pokemon. Orange = the library disagrees.
Click a card to reject it. <button onclick="dl()">Download decisions</button> <span id="n"></span></div>
<datalist id="sp">@@OPTS@@</datalist><div class="grid">@@CARDS@@</div>
<script>
const cs=[...document.querySelectorAll('.c')];
function upd(){const r=cs.filter(c=>c.classList.contains('rej')).length;document.getElementById('n').textContent=(cs.length-r)+' kept, '+r+' rejected';
cs.forEach(c=>c.querySelector('.s').textContent=c.classList.contains('rej')?'reject':(c.querySelector('.re').value?'keep as '+c.querySelector('.re').value:'keep'))}
cs.forEach(c=>{c.addEventListener('click',e=>{if(e.target.tagName!=='INPUT'){c.classList.toggle('rej');upd()}});c.querySelector('.re').addEventListener('input',upd)});
function dl(){const d={};cs.forEach(c=>{d[c.dataset.key]=c.classList.contains('rej')?null:(c.querySelector('.re').value.trim()||c.dataset.sp)});
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(d,null,1)],{type:'application/json'}));a.download='decisions.json';a.click()}
upd();
</script>'''

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('zips', nargs='+')
    ap.add_argument('--no-open', action='store_true')
    a = ap.parse_args()
    items = collect(a.zips)
    if not items:
        print('nothing new in these zips')
        sys.exit(0)
    guesses(items)
    out = os.path.join(ROOT, 'exports', 'review')
    os.makedirs(out, exist_ok=True)
    f = os.path.join(out, 'index.html')
    open(f, 'w', encoding='utf-8').write(page(items))
    print('%d new silhouettes -> %s' % (len(items), f))
    if not a.no_open:
        webbrowser.open('file://' + os.path.abspath(f))
