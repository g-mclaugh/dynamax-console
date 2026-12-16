#!/usr/bin/env python3
"""
Maintainer: look through the silhouettes players shared before they join the library (a second set of eyes on the names).

    python tools/review_silhouettes.py silhouettes_....zip [more.zip ...]     # writes exports/review/index.html and opens it
    python tools/import_silhouettes.py --decisions <downloaded decisions.json> silhouettes_....zip

Each new silhouette is shown with the Pokemon the player named it, a library picture of that Pokemon, and (when opencv is installed)
what the library itself would guess. Disagreements come first. Every card starts undecided: press Keep or Reject (type the right
name first if the player named it wrong). Choices are kept in the browser across reloads. "Download decisions" saves decisions.json;
the import then adds only what you kept (undecided cards are left out).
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
UNKNOWN = 'Unknown'     # the name a console gives a spot nobody fought when the library had no confident guess
sys.path.insert(0, os.path.join(ROOT, 'v2'))
sys.path.insert(0, os.path.join(ROOT, 'bridge'))
import exporter  # noqa: E402
from import_silhouettes import known_species, rejected_sha1  # noqa: E402
import sil_picker  # noqa: E402


def collect(zips):
    have = {exporter.sha1(os.path.join(SIL, rel)) for _, rel in exporter.library_files(SIL)} | rejected_sha1()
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
                items.append({'key': os.path.basename(zp) + '/' + n, 'species': parts[1], 'png': data, 'known': parts[1] in names,
                              'label': sil_picker.label_of(data),
                              # a spot nobody fought: the name is the console's best guess (Unknown: none), not a fight's foe
                              'unconfirmed': exporter.is_unconfirmed(n)})
                items[-1]['unread'] = sil_picker.unreadable(data)
    sil_picker.save_cache()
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
        it['guess'] = lib.match(sc, it.get('label'), top=2) or None      # like the console: only species that can have the spot's type


def b64(data):
    return 'data:image/png;base64,' + base64.b64encode(data).decode()


def reference(species):
    d = os.path.join(SIL, species)
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            if f.endswith('.png'):
                return b64(open(os.path.join(d, f), 'rb').read())
    return ''


def page(items, sprites=False):
    """sprites: the page is served by review_queue.py, which answers /sprite?sp= (a file:// page has no sprites in the picker)."""
    types = sil_picker.types_of()

    def wrong_type(it):
        return bool(it.get('label')) and it['species'] in types and it['label'] not in types[it['species']]

    def disagrees(it):
        g = it.get('guess')
        return (not it['known'] and not it.get('unconfirmed')) or it.get('unread') or wrong_type(it) or \
            (g is not None and g[0][0] != it['species'] and it['species'] != UNKNOWN)
    items.sort(key=lambda i: (bool(i.get('unconfirmed')), not disagrees(i), i['species']))
    cards = []
    for i, it in enumerate(items):
        g = it.get('guess')
        gtxt = '' if not g else 'library guess%s: %s %.2f' % (' (%s-type only)' % it['label'].upper() if it.get('label') else '', g[0][0], g[0][1])
        ref = reference(it['species'])
        flag = ' flag' if disagrees(it) else ''
        warn = '' if it['known'] or it.get('unconfirmed') else '<div class="w">not a rental/boss name we know</div>'
        if it.get('unconfirmed'):
            warn += ('<div class="w">nobody fought this spot and the library had no confident guess: pick the name, or Reject</div>'
                     if it['species'] == UNKNOWN else
                     '<div class="w">nobody fought this spot: the name is the console\'s silhouette guess, not a foe that was met</div>')
        if wrong_type(it):
            warn += '<div class="w">the spot is %s-type, but %s is %s</div>' % (it['label'].upper(), html.escape(it['species']),
                                                                               '/'.join(types[it['species']]))
        lab = ('<div class="lb">spot type <b>%s</b></div>' % it['label'].upper()) if it.get('label') else ''
        if it.get('unread'):     # its type cannot be checked: bad data, tossed
            warn += '<div class="w">the type label cannot be read (cut off at the edge?): rejected, it cannot be checked</div>'
        badge = '<span class="b">library disagrees</span>' if disagrees(it) else ''
        if it.get('unconfirmed'):
            badge += '<span class="b nf">not fought</span>'
        old = ('<figure><img src="%s" class="ref"><figcaption>EXISTING &middot; library picture of %s</figcaption></figure>' % (
            ref, html.escape(it['species']))) if ref else \
            ('<figure><div class="none">no name yet: compare with the library guess below</div><figcaption>EXISTING</figcaption></figure>'
             if it['species'] == UNKNOWN else
             '<figure><div class="none">no library picture of %s yet</div><figcaption>EXISTING</figcaption></figure>' % html.escape(it['species']))
        cards.append(
            '<div class="c%s" data-key="%s" data-sp="%s"><div class="t">%s %s</div>%s'
            '<div class="p"><figure><img src="%s"><figcaption class="nw">NEW &middot; shared by a console</figcaption></figure>%s</div>'
            '<div class="g">%s%s</div><div class="pkw"><div class="pk" data-type="%s"></div><input type="hidden" class="re"></div>'
            '<div class="btns"><button class="k">Keep</button><button class="r" title="leave it out of the library">Reject (wrong or too blurry)</button>'
            '<span class="s"></span></div></div>' % (
                (' unread' if it.get('unread') else '') + (' unconf' if it.get('unconfirmed') else ''), html.escape(it['key'], True),
                html.escape(it['species'], True),
                html.escape(it['species']), badge, warn, b64(it['png']),
                old, lab, html.escape(gtxt), html.escape(it.get('label') or '', True)))
    spr = '<script>window.PK_SPRITE=n=>"/sprite?sp="+encodeURIComponent(n)</script>' if sprites else ''
    return (PAGE.replace('@@CARDS@@', '\n'.join(cards)).replace('@@PICKER@@', sil_picker.picker_assets() + spr)
            .replace('@@N@@', str(len(items))))


PAGE = '''<!doctype html><meta charset="utf-8"><title>Review silhouettes</title>
<style>body{font:14px system-ui;background:#1b1b22;color:#eee;margin:16px}.grid{display:flex;flex-wrap:wrap;gap:10px}
.c{background:#2a2a34;border:3px solid #3a3a48;border-radius:8px;padding:8px;width:340px}
.c.keep{border-color:#3fa66b}.c.rej{border-color:#c0392b}.c.rej .p{opacity:.4}
.t{font-weight:700;font-size:16px}.b{font-size:12px;font-weight:600;color:#1b1b22;background:#e8a33d;border-radius:4px;padding:1px 6px;margin-left:6px}
.w{color:#e8a33d}.b.nf{background:#7fc4ff}.c.unread .btns button:disabled{opacity:.5;cursor:not-allowed}.p{display:flex;gap:6px;margin:6px 0}figure{margin:0;width:150px}
.p img,.none{width:150px;height:150px;background:#000;display:block}.none{display:flex;align-items:center;justify-content:center;text-align:center;color:#888;font-size:12px}
figcaption{font-size:11px;color:#aaa;margin-top:3px}figcaption.nw{color:#7fc4ff;font-weight:700}.p figure:first-child img{outline:2px solid #7fc4ff}
.g{color:#aaa;min-height:18px}.lb{font-size:12px;color:#ccc}.pkw{margin:4px 0}
.btns{display:flex;gap:6px;align-items:center;margin-top:4px}.btns button{font-size:14px;padding:4px 14px;background:#3a3a48;color:#eee;border:1px solid #555;border-radius:4px;cursor:pointer}
.c.keep .k{background:#3fa66b;border-color:#3fa66b}.c.rej .r{background:#c0392b;border-color:#c0392b}
.s{font-weight:700;color:#e8a33d}.c.keep .s{color:#5fd38d}.c.rej .s{color:#e5604f}
#bar{position:sticky;top:0;background:#1b1b22;padding:8px 0;z-index:5}#bar button{font-size:15px;padding:6px 12px}</style>
<div id="bar"><b>@@N@@ new silhouettes.</b> <span style="color:#7fc4ff">NEW</span> (left) = what a console shared under that name;
EXISTING (right) = a picture of that Pokemon already in the library. Pick <b>Keep</b> or <b>Reject</b> on every card
(if it is misnamed, pick the right name first: the list starts with the Pokemon of the type printed on the picture, type to narrow it;
<b>Reject</b> one that is too blurry to tell). Your choices are remembered if you reload.
<button onclick="dl()">Download decisions</button> <span id="n"></span></div>
@@PICKER@@<div class="grid">@@CARDS@@</div>
<script>
const cs=[...document.querySelectorAll('.c')], K=c=>'silrev:'+c.dataset.key;
function save(c){localStorage.setItem(K(c),JSON.stringify({d:c.dataset.d||'',re:c.querySelector('.re').value}))}
function show(c){const d=c.dataset.d||'',re=c.querySelector('.re').value.trim();c.classList.toggle('keep',d==='keep');c.classList.toggle('rej',d==='rej');
 c.querySelector('.s').textContent=d==='rej'?'reject':d==='keep'?(re?'keep as '+re:'keep'):'to decide'}
function upd(){let k=0,r=0;cs.forEach(c=>{show(c);if(c.dataset.d==='keep')k++;if(c.dataset.d==='rej')r++});
 document.getElementById('n').textContent=k+' kept, '+r+' rejected, '+(cs.length-k-r)+' to decide'}
cs.forEach(c=>{try{const v=JSON.parse(localStorage.getItem(K(c))||'{}');c.dataset.d=v.d||'';c.querySelector('.re').value=v.re||''}catch(e){}
 if(c.classList.contains('unread')){c.dataset.d='rej';c.querySelector('.re').value='';c.querySelector('.k').disabled=true;c.querySelector('.r').disabled=true;
  c.querySelector('.k').title='its type label cannot be read, so it cannot be checked';c.querySelector('.pkw').hidden=true;return}
 c.querySelector('.k').onclick=()=>{
  if(c.dataset.d!=='keep'&&c.dataset.sp==='Unknown'&&!c.querySelector('.re').value.trim()){c.querySelector('.s').textContent='pick the name first';return}
  c.dataset.d=c.dataset.d==='keep'?'':'keep';save(c);upd()};
 c.querySelector('.r').onclick=()=>{c.dataset.d=c.dataset.d==='rej'?'':'rej';save(c);upd()};
 c.querySelector('.re').addEventListener('input',e=>{if(e.target.value)c.dataset.d='keep';save(c);upd()})});   // picking a name keeps it under that name
function decisions(){const d={};cs.forEach(c=>{if(c.dataset.d==='rej')d[c.dataset.key]=null;else if(c.dataset.d==='keep')d[c.dataset.key]=c.querySelector('.re').value.trim()||c.dataset.sp});return d}
function dl(){const open=cs.filter(c=>!c.dataset.d).length;
 if(open&&!confirm(open+' card(s) are not decided yet; they will be left out of the import. Download anyway?'))return;
 const d=decisions();
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(d,null,1)],{type:'application/json'}));a.download='decisions.json';a.click()}
upd();pkInit(document,window.PK_SPRITE||null);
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
