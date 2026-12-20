#!/usr/bin/env python3
"""
Maintainer: audit the silhouettes the library already ships (double-click audit.bat). The review queue (review.bat) only sees
new pictures; this looks again at the ones already in bridge/silhouettes, in case one was named wrong.

    python tools/audit_silhouettes.py [--no-open] [--no-push] [--port N]

Every picture is matched against every other one, the way the console matches a spot. A picture that looks more like another
Pokemon's pictures than its own species' others, or that makes other pictures look like its species, comes first. Each card shows
the picture, the Pokemon it is named as, the closest other Pokemon's picture, and the commit that added it. Pick Remove or type
another name, then "Apply": removed pictures are deleted from the library and their sha1 is listed in bridge/silhouettes/
rejected.json (so a player's own copy is never matched with or uploaded again); renamed ones move to the other species. Then
"Commit & push" sends it to main, as review.bat does. "Looks right" marks a picture you checked and found right: it is listed by
sha1 in bridge/silhouettes/reviewed.json (committed, so it holds on every PC and stays with the picture through a rename) and
"to check" no longer shows it.

The scores are cached in local/audit_cache.npz (keyed by each picture's sha1), so only new or changed pictures are matched again.
"""
import argparse
import datetime
import json
import os
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIL = os.path.join(ROOT, 'bridge', 'silhouettes')
CACHE = os.path.join(ROOT, 'local', 'audit_cache.npz')
METHOD = 'label-anchored outlines 2'     # how the cached scores were made: a cache made another way is scored again
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'v2'))
sys.path.insert(0, os.path.join(ROOT, 'bridge'))
import exporter  # noqa: E402
import spots  # noqa: E402
import sil_picker  # noqa: E402

PY = sys.executable
A = None
LOCK = threading.Lock()



def run(args):
    p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace')
    return p.returncode == 0, '$ ' + ' '.join(os.path.basename(a) if i < 2 and a.endswith('.py') or a == PY else a
                                               for i, a in enumerate(args)) + '\n' + (p.stdout + p.stderr).strip()


# ---------------------------------------------------------------- the analysis

def pictures():
    """[{rel, sp, sha, crop}] of every named library picture (no views)."""
    out = []
    for sp, rel in exporter.library_files(SIL, views=False):
        p = os.path.join(SIL, rel)
        g = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
        if g is None or g.shape != (spots.SIZE, spots.SIZE):
            continue
        out.append(dict(rel=rel, sp=sp, sha=exporter.sha1(p), crop=spots._from_png(g), png=p))
    return out


def read_labels(items, log=print):
    """Each picture's spot type, read off its label (cached in local/label_cache.json)."""
    new = [it for it in items if exporter.sha1(it['png']) not in sil_picker._cache()]
    if len(new) > 20:
        log('reading the type label on %d pictures (only the first time: cached)...' % len(new))
    for it in items:
        b = open(it['png'], 'rb').read()
        it['label'] = sil_picker.label_of(b)
        it['unread'] = sil_picker.unreadable(b)
    sil_picker.save_cache()


def matrix(items, log=print):
    """M[i, j]: how well picture j (as a library picture) matches picture i (as a spot): spots.compare, as Library.scores does."""
    shas = [it['sha'] for it in items]
    n = len(items)
    M = np.full((n, n), np.nan, np.float32)
    try:
        c = np.load(CACHE)
        if str(c['method']) != METHOD:
            raise ValueError('scored the old way')
        old = {s: k for k, s in enumerate(c['sha'].tolist())}
        idx = [old.get(s, -1) for s in shas]
        have = np.array([k >= 0 for k in idx])
        src = np.array([max(k, 0) for k in idx])
        M[np.ix_(have, have)] = c['m'][np.ix_(src[have], src[have])]
    except Exception:
        pass
    todo = [(i, j) for i in range(n) for j in range(n) if i != j and np.isnan(M[i, j])]
    if todo:
        log('matching %d picture pairs (only the first time: the scores are cached)...' % len(todo))
    pt = {}
    for k, (i, j) in enumerate(todo):
        for x in (i, j):
            if x not in pt:
                pt[x] = spots.parts(items[x]['crop'])
        M[i, j] = spots.compare(pt[i], pt[j])
        if k and k % 20000 == 0:
            log('  %d of %d' % (k, len(todo)))
    np.fill_diagonal(M, -1.0)
    if todo:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        np.savez_compressed(CACHE, sha=np.array(shas), m=M, method=np.array(METHOD))
    return M


def added_by():
    """rel -> 'date: commit subject' of the commit that added each picture (one git log for the whole library)."""
    ok, out = run(['git', 'log', '--no-renames', '--diff-filter=A', '--name-only', '--date=short', '--format=@@%ad: %s', '--',
                   'bridge/silhouettes'])
    res, cur = {}, ''
    for line in out.splitlines()[1:] if ok else []:
        if line.startswith('@@'):
            cur = line[2:]
        elif line.startswith('bridge/silhouettes/') and line.endswith('.png'):
            res.setdefault(line[len('bridge/silhouettes/'):], cur)        # newest first: keep the newest add
    return res


def analyse(log=print):
    items = pictures()
    read_labels(items, log)
    types = sil_picker.types_of()
    M = matrix(items, log)
    sps = np.array([it['sp'] for it in items])
    src = added_by()
    rev = reviewed()
    n = len(items)
    # as in the console (spots.Library.match): a spot is only compared with species that can have its type. Without a label, all.
    ttab = spots.load_types()
    species = sorted(set(sps.tolist()))
    fits = {}
    for it in items:
        lab = it['label']
        if lab not in fits:
            ok = {sp for sp in species if spots.can_have_type(ttab, sp, lab)}
            fits[lab] = np.array([sp in ok for sp in sps])
    S = np.where(np.array([fits[it['label']] for it in items]), M, -9.0)     # scores the console could actually give
    np.fill_diagonal(S, -9.0)
    best = S.argmax(axis=1)                      # each picture's best match in the rest of the library
    steals = [[] for _ in range(n)]              # pictures whose best match is this one, though of another species
    for i in range(n):
        if S[i, best[i]] > -9 and sps[best[i]] != sps[i]:
            steals[best[i]].append(i)
    out = []
    for i, it in enumerate(items):
        own = (sps == it['sp'])
        own[i] = False
        oth = ~(sps == it['sp']) & fits[it['label']]
        j_own = int(np.argmax(np.where(own, M[i], -9))) if own.any() else None
        j_oth = int(np.argmax(np.where(oth, M[i], -9))) if oth.any() else None
        s_own = float(M[i, j_own]) if j_own is not None else None
        s_oth = float(M[i, j_oth]) if j_oth is not None else None
        if s_own is None:
            tier, why = 1, 'the only %s picture: nothing to compare it with' % it['sp']
        elif s_oth is not None and s_oth > s_own:
            tier, why = 2, 'looks more like %s than the other %s pictures' % (sps[j_oth], it['sp'])
        else:
            tier, why = 0, ''
        lab, its = it['label'], types.get(it['sp'], [])
        if lab and its and lab not in its:
            tier, why = 2, 'the spot is %s-type, but %s is %s' % (lab.upper(), it['sp'], '/'.join(its)) + ('; ' + why if why else '')
        if it['unread']:
            tier, why = 2, 'the type label cannot be read (cut off at the edge?), so its type cannot be checked: remove it' + ('; ' + why if why else '')
        if steals[i] and tier < 2:
            tier = max(tier, 1)
            why = (why + '; ' if why else '') + 'makes %d other picture(s) look like %s' % (len(steals[i]), it['sp'])
        gap = (s_oth - s_own) if s_oth is not None and s_own is not None else 0.0
        out.append(dict(rel=it['rel'], sp=it['sp'], sha=it['sha'], label=lab, unread=it['unread'], rev=it['sha'] in rev, src=src.get(it['rel'], 'not committed yet'),
                        own=None if s_own is None else round(s_own, 3), ownRel=None if j_own is None else items[j_own]['rel'],
                        oth=None if s_oth is None else round(s_oth, 3), othSp=None if j_oth is None else str(sps[j_oth]),
                        othRel=None if j_oth is None else items[j_oth]['rel'],
                        steals=[dict(rel=items[k]['rel'], sp=items[k]['sp'], s=round(float(M[k, i]), 3)) for k in steals[i]],
                        tier=tier, why=why, gap=round(gap, 3) + 0.02 * len(steals[i]) + (1 if lab and its and lab not in its else 0) + (2 if it['unread'] else 0)))
    out.sort(key=lambda x: (-x['tier'], -x['gap'], x['rel']))
    right = sum(1 for x in out if x['own'] is not None and (x['oth'] is None or x['own'] >= x['oth']))
    tot = sum(1 for x in out if x['own'] is not None)
    return dict(items=out, right=right, tot=tot, species=sorted(set(sps.tolist())), dirty=bool(library_changes()))


# ---------------------------------------------------------------- "looks right" marks

REVIEWED = os.path.join(SIL, 'reviewed.json')


def reviewed():
    try:
        return set(json.load(open(REVIEWED, encoding='utf-8')).get('sha1', []))
    except (OSError, ValueError):
        return set()


def save_reviewed(shas):
    with open(REVIEWED, 'w', encoding='utf-8') as fh:
        json.dump(dict(note='sha1 of library silhouettes the maintainer checked and found right (tools/audit_silhouettes.py, '
                            '"Looks right"): the audit no longer lists them to check', sha1=sorted(shas)), fh, indent=0)


def mark(sha, on):
    """Mark (or unmark) one library picture as looks right; saved at once (committed with the next Commit & push)."""
    have = {exporter.sha1(os.path.join(SIL, rel)) for _, rel in exporter.library_files(SIL, views=False)}
    cur = reviewed()
    if on and sha in have:
        cur.add(sha)
    else:
        cur.discard(sha)
    save_reviewed(cur)
    return sha in cur


def reviewed_change():
    """(marked, unmarked) since the last commit, for the commit message."""
    ok, out = run(['git', 'show', 'HEAD:bridge/silhouettes/reviewed.json'])
    try:
        old = set(json.loads(out.split('\n', 1)[1]).get('sha1', [])) if ok else set()
    except (ValueError, IndexError):
        old = set()
    cur = reviewed()
    return len(cur - old), len(old - cur)


# ---------------------------------------------------------------- applying decisions

def _inside(rel):
    p = os.path.realpath(os.path.join(SIL, rel))
    return p if p.startswith(os.path.realpath(SIL) + os.sep) and p.endswith('.png') and os.path.isfile(p) else None


def apply(decisions):
    """decisions: {rel: null (remove) | 'Species' (rename to)}. Returns (ok, log)."""
    names = set(sil_picker.types_of())
    logs, removed, moved = [], [], 0
    rej_f = os.path.join(SIL, spots.REJECTED)
    rej = json.load(open(rej_f, encoding='utf-8')) if os.path.exists(rej_f) else {}
    bad = set(rej.get('sha1', []))
    for rel, to in sorted(decisions.items()):
        p = _inside(rel)
        if not p:
            logs.append('skipped %s: not a library picture' % rel)
            continue
        if to is None:
            bad.add(exporter.sha1(p))
            ok, out = run(['git', 'rm', '-q', '--', 'bridge/silhouettes/' + rel])
            if not ok:          # not committed yet: just delete it
                os.remove(p)
            removed.append(rel)
            logs.append('removed %s' % rel)
        else:
            to = to.strip()
            if to not in names:
                logs.append('skipped %s: %r is not a rental Pokemon' % (rel, to))
                continue
            if to == rel.split('/')[0]:
                continue
            d = os.path.join(SIL, to)
            os.makedirs(d, exist_ok=True)
            new = '%s/%02d.png' % (to, spots._next_free(d))
            ok, out = run(['git', 'mv', '--', 'bridge/silhouettes/' + rel, 'bridge/silhouettes/' + new])
            if not ok:
                os.replace(p, os.path.join(SIL, new))
            moved += 1
            logs.append('renamed %s -> %s' % (rel, new))
    if removed:
        rv = reviewed()
        if rv & bad:
            save_reviewed(rv - bad)
        with open(rej_f, 'w', encoding='utf-8') as fh:
            json.dump(dict(note='sha1 of silhouettes taken out of the library as wrong (tools/audit_silhouettes.py): never matched '
                                'with, imported or uploaded again', sha1=sorted(bad)), fh, indent=0)
    for sp in os.listdir(SIL):            # a species left with no picture: drop its empty folder
        d = os.path.join(SIL, sp)
        if os.path.isdir(d) and not sp.startswith('_'):
            try:
                os.rmdir(d)
            except OSError:
                pass
    # the manifest also lists views that only the maintainer's PC has (not in git): edit it, do not rebuild it from this disk
    man_f = os.path.join(SIL, 'manifest.json')
    man = json.load(open(man_f, encoding='utf-8')) if os.path.exists(man_f) else dict(note='', sha1=[])
    man['sha1'] = sorted(set(man.get('sha1', [])) - bad)
    with open(man_f, 'w', encoding='utf-8') as fh:
        json.dump(man, fh, indent=0)
    logs.append('manifest: %d files' % len(man['sha1']))
    logs.append(run([PY, os.path.join(HERE, 'silhouette_progress.py')])[1])
    return True, '%d removed, %d renamed\n\n' % (len(removed), moved) + '\n'.join(logs), len(removed), moved


def library_changes():
    ok, out = run(['git', 'status', '--porcelain', '--', 'bridge/silhouettes', 'README.md'])
    return [l for l in out.splitlines()[1:] if l.strip()] if ok else []


def commit(msg):
    if not library_changes():
        return dict(ok=True, log='nothing to commit')
    logs = []
    steps = [['git', 'add', '-A', '--', 'bridge/silhouettes', 'README.md'], ['git', 'commit', '-m', msg]]
    if not A.no_push:
        steps.append(['git', 'pull', '--rebase', '--autostash', 'origin', 'main'])   # main may have moved since the last update
        steps.append(['git', 'push', 'origin', 'HEAD:main'])
    for s in steps:
        ok, out = run(s)
        logs.append(out)
        if not ok:
            if s[1] in ('push', 'pull'):
                logs.append('(committed here, but it did not reach GitHub: if the pull hit a conflict, run "git rebase --abort" or fix it, or run update.bat, then push)')
            return dict(ok=False, log='\n\n'.join(logs))
    return dict(ok=True, log='\n\n'.join(logs), pushed=not A.no_push)


# ---------------------------------------------------------------- the page

PAGE = r'''<!doctype html><meta charset="utf-8"><title>Audit silhouettes</title>
<style>body{font:14px system-ui;background:#1b1b22;color:#eee;margin:16px}.grid{display:flex;flex-wrap:wrap;gap:10px}
.c{background:#2a2a34;border:3px solid #3a3a48;border-radius:8px;padding:8px;width:496px}.c.rm{border-color:#c0392b}.c.mv{border-color:#e8a33d}
.c.rm .p{opacity:.4}.t{font-weight:700;font-size:16px}.why{color:#e8a33d;font-size:13px;margin:2px 0}.src{color:#888;font-size:12px}
.p{display:flex;gap:6px;margin:6px 0}.none{width:150px;height:150px;background:#15151b;color:#888;font-size:12px;display:flex;align-items:center;justify-content:center;text-align:center;padding:6px;box-sizing:border-box}figure{margin:0;width:150px}.p img{width:150px;height:150px;background:#000;display:block}
img.spr{background:#e9e9ef !important;image-rendering:auto;object-fit:contain}figcaption{font-size:11px;color:#aaa;margin-top:3px}
.me{outline:2px solid #7fc4ff}figcaption.nw{color:#7fc4ff;font-weight:700}.s{color:#ccc;font-size:13px}.bad{color:#e5604f}.ok{color:#5fd38d}
.th{display:flex;flex-wrap:wrap;gap:3px;margin:4px 0}.th img{width:56px;height:56px;background:#000;cursor:zoom-in}.th span{font-size:11px;color:#aaa;width:100%}
.btns{display:flex;gap:6px;align-items:center;margin-top:6px;flex-wrap:wrap}.st{margin-left:auto}
.pkrow{display:flex;gap:6px;align-items:flex-start;margin-top:6px}.pkl{font-size:12px;color:#aaa;padding-top:6px;white-space:nowrap}
.c{box-sizing:border-box}.p figure{flex:0 0 150px}.btns button{font-size:14px;padding:4px 12px;background:#3a3a48;color:#eee;border:1px solid #555;border-radius:4px;cursor:pointer}
.c.rm .r{background:#c0392b;border-color:#c0392b}.re{flex:1;background:#15151b;color:#eee;border:1px solid #555;padding:4px}
.st{font-weight:700;color:#aaa}.c.rm .st{color:#e5604f}.c.mv .st{color:#e8a33d}.c.rv{border-color:#3fa66b}.c.rv .st{color:#5fd38d}
.c.rv .ok2{background:#3fa66b;border-color:#3fa66b}.ok2:disabled{opacity:.45;cursor:not-allowed}.c.rv .p{opacity:.75}#cm{font-size:14px;padding:5px 12px;cursor:pointer}
#bar{position:sticky;top:0;background:#1b1b22;padding:8px 0;z-index:5;border-bottom:1px solid #333;margin-bottom:10px}
#bar input,#bar select{background:#15151b;color:#eee;border:1px solid #555;padding:4px;font-size:14px}
#go{background:#3fa66b;color:#fff;border:0;border-radius:4px;font-weight:700;font-size:15px;padding:6px 14px;cursor:pointer}#go:disabled{background:#555;color:#bbb}
pre{background:#111118;border:1px solid #333;padding:10px;white-space:pre-wrap;font-size:13px;max-height:420px;overflow:auto}
#big{position:fixed;inset:0;background:#000c;display:none;align-items:center;justify-content:center;z-index:20}#big img{width:450px;height:450px}</style>
<div id="bar"><b>@@N@@ pictures in the library.</b> Matched against each other, @@RIGHT@@ of @@TOT@@ look most like their own
species (the rest is not necessarily wrong: some Pokemon just look alike in the fog). As in the console, a picture is only compared
with Pokemon that can have the type printed on it. Scores: 1 = the same picture.
Look at the suspicious ones first, compare with the real Pokemon (light boxes), then <b>Remove</b> a wrong or too blurry picture, or pick the right name
(the list starts with the Pokemon of the type printed on the picture; type to narrow it). <b>Looks right</b> marks one you checked:
it leaves "to check" for good (saved at once; Commit &amp; push shares it).
<br><select id="f"><option value="1">to check (suspicious, not reviewed)</option><option value="2">looks right (reviewed)</option><option value="0">all pictures</option></select>
<input id="q" placeholder="species, e.g. Rhydon"> <span id="cnt"></span>
<button id="go" onclick="go()" disabled>Apply</button> <span id="n"></span>
<button id="cm" onclick="commit('')" disabled title="commit what changed in the library (looks right marks, applied changes) and push it">Commit &amp; push</button> <span id="cs"></span> <span id="prog"></span>
<pre id="clog" hidden></pre></div>
@@PICKER@@<div class="grid" id="g"></div><div id="big" onclick="this.style.display='none'"><img></div>
<div id="res" hidden style="position:fixed;inset:0;background:#1b1b22;overflow:auto;padding:24px;z-index:10"></div>
<script>
const D=@@DATA@@, NAMES=PK_SET;
const img=r=>'/img?p='+encodeURIComponent(r), spr=s=>'/sprite?sp='+encodeURIComponent(s);
const esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const st=JSON.parse(localStorage.getItem('silaudit')||'{}');   // sha -> {d:'rm'|'', re:''}
const save=()=>localStorage.setItem('silaudit',JSON.stringify(st));
const num=r=>r.split('/').pop().replace('.png','');
function card(x){const s=st[x.sha]||{};
 const sib=D.items.filter(y=>y.sp===x.sp&&y.rel!==x.rel);
 return `<div class="c" data-sha="${x.sha}"><div class="t">${esc(x.sp)} #${num(x.rel)}</div>
 ${x.why?`<div class="why">${esc(x.why)}</div>`:''}<div class="src">${x.label?'spot type <b>'+x.label.toUpperCase()+'</b> &middot; ':''}added ${esc(x.src)}</div>
 <div class="p"><figure><img class="me" src="${img(x.rel)}"><figcaption class="nw">THIS PICTURE</figcaption></figure>
 <figure><img class="spr" src="${spr(x.sp)}"><figcaption>${esc(x.sp)}: what it is named as</figcaption></figure>
 ${x.othRel?`<figure><img src="${img(x.othRel)}"><figcaption>closest other${x.label?' '+x.label.toUpperCase()+'-type':''}: ${esc(x.othSp)} #${num(x.othRel)} (${x.oth})</figcaption></figure>`
   :`<figure><div class="none">no other ${x.label?x.label.toUpperCase()+'-type ':''}Pokemon in the library to confuse it with</div></figure>`}</div>
 <div class="s">Best match among its own species: ${x.own==null?'<span class="bad">none (only picture)</span>':(x.oth!=null&&x.own<x.oth?'<span class="bad">':'<span class="ok">')+x.own+' (#'+num(x.ownRel)+')</span>'}
  ${x.othSp?`&middot; best other ${x.label?x.label.toUpperCase()+'-type ':''}Pokemon: ${esc(x.othSp)} ${x.oth} <img class="spr" src="${spr(x.othSp)}" style="width:40px;height:40px;vertical-align:middle;border-radius:4px">`:''}</div>
 ${sib.length?`<div class="th"><span>the other ${esc(x.sp)} pictures:</span>${sib.map(y=>`<img src="${img(y.rel)}" title="#${num(y.rel)}">`).join('')}</div>`:''}
 ${x.steals.length?`<div class="th"><span>pictures of other Pokemon that match this one best (it pulls them to ${esc(x.sp)}):</span>${x.steals.map(y=>`<img src="${img(y.rel)}" title="${esc(y.sp)} #${num(y.rel)} (${y.s})">`).join('')}</div>`:''}
 <div class="btns"><button class="ok2" title="checked: it is right (it leaves the to-check list)">Looks right</button><button class="r" title="take it out of the library">Remove (wrong or too blurry)</button><span class="st"></span></div>
 <div class="pkrow"><span class="pkl">Wrong name?</span><div class="pk" data-type="${x.label||''}"></div><input type="hidden" class="re" value="${esc(s.re||'')}"></div></div>`}
function dec(sha){const s=st[sha]||{};if(s.d==='rm')return null;const re=(s.re||'').trim();return re&&NAMES.has(re)?re:undefined}
function show(c){const x=D.items.find(y=>y.sha===c.dataset.sha),s=st[x.sha]||{},d=dec(x.sha),re=(s.re||'').trim();
 const mv=typeof d==='string'&&d!==x.sp;c.classList.toggle('rm',d===null);c.classList.toggle('mv',mv);c.classList.toggle('rv',x.rev&&d!==null&&!mv);
 c.querySelector('.ok2').textContent=x.rev?'Looks right \u2713':'Looks right';const ok2=c.querySelector('.ok2');
 ok2.disabled=x.unread&&!x.rev;if(x.unread)ok2.title='its type label cannot be read, so it cannot be checked';
 c.querySelector('.st').textContent=d===null?'remove':mv?'rename':x.rev?'looks right':'keep'}
function upd(){let n=0;for(const x of D.items){const d=dec(x.sha);if(d===null||(d&&d!==x.sp))n++}
 document.getElementById('n').textContent=n?n+' change(s) to apply':'';document.getElementById('go').disabled=!n;
 const sus=D.items.filter(x=>x.tier>0),done=sus.filter(x=>x.rev).length;
 document.getElementById('prog').textContent=done+' of '+sus.length+' suspicious pictures reviewed';
 document.getElementById('cm').disabled=!D.dirty}
function draw(){const f=document.getElementById('f').value,q=document.getElementById('q').value.trim().toLowerCase();
 const pend=x=>{const d=dec(x.sha);return d===null||(d&&d!==x.sp)};
 const xs=D.items.filter(x=>q?x.sp.toLowerCase().includes(q)||(x.othSp||'').toLowerCase().includes(q):
  f==='1'?(x.tier>0&&!x.rev)||pend(x):f==='2'?x.rev:true);
 document.getElementById('cnt').textContent=xs.length+' shown';const g=document.getElementById('g');g.innerHTML=xs.slice(0,150).map(card).join('');
 g.querySelectorAll('.c').forEach(c=>{const sha=c.dataset.sha;show(c);
  c.querySelector('.r').onclick=()=>{st[sha]=st[sha]||{};st[sha].d=st[sha].d==='rm'?'':'rm';save();show(c);upd()};
  c.querySelector('.ok2').onclick=async()=>{const x=D.items.find(y=>y.sha===sha);
   const r=await (await fetch('/reviewed',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sha,on:!x.rev})})).json();
   x.rev=r.on;D.dirty=r.dirty;if(x.rev&&st[sha]){delete st[sha];save();c.querySelector('.re').value='';c.querySelector('.re').dispatchEvent(new Event('input'))}
   show(c);upd()};
  c.querySelector('.re').oninput=e=>{st[sha]=st[sha]||{};st[sha].re=e.target.value;save();show(c);upd()}});
 pkInit(g,spr);
 g.querySelectorAll('.p img:not(.spr),.th img').forEach(i=>i.onclick=()=>{const b=document.getElementById('big');b.querySelector('img').src=i.src;b.style.display='flex'})}
document.getElementById('f').onchange=draw;document.getElementById('q').oninput=draw;
async function go(){const d={};for(const x of D.items){const v=dec(x.sha);if(v===null||(v&&v!==x.sp))d[x.rel]=v}
 const n=Object.keys(d).length;if(!confirm('Apply '+n+' change(s) to the library? (Nothing is pushed until you press Commit & push.)'))return;
 const b=document.getElementById('go');b.disabled=true;b.textContent='applying...';
 const r=await (await fetch('/apply',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)})).json();
 if(r.ok)localStorage.removeItem('silaudit');const res=document.getElementById('res');res.hidden=false;res.innerHTML=r.html;window.scrollTo(0,0)}
async function commit(p){const b=document.getElementById(p+'cm');b.disabled=true;document.getElementById(p+'cs').textContent='working...';
 const r=await (await fetch('/commit',{method:'POST'})).json();const l=document.getElementById(p+'clog');l.hidden=false;l.textContent=r.log;
 document.getElementById(p+'cs').innerHTML=r.ok?(r.pushed?'<b class="ok">Pushed.</b> Players get this with their next update.':'<b class="ok">Committed</b> (not pushed: --no-push).'):'<b class="bad">Did not go through, see below.</b>';
 b.disabled=r.ok;if(r.ok)D.dirty=false}
draw();upd();
</script>'''


def page(a):
    return (PAGE.replace('@@DATA@@', json.dumps(a).replace('</', '<\\/')).replace('@@PICKER@@', sil_picker.picker_assets())
            .replace('@@N@@', str(len(a['items']))).replace('@@RIGHT@@', str(a['right'])).replace('@@TOT@@', str(a['tot'])))


LAST = dict(removed=0, moved=0)


def commit_message():
    ok, un = reviewed_change()
    parts = ['%d removed' % LAST['removed'] if LAST['removed'] else '', '%d renamed' % LAST['moved'] if LAST['moved'] else '',
             '%d marked looks right' % ok if ok else '', '%d unmarked' % un if un else '']
    return 'Library audit: %s (%s)' % (', '.join(x for x in parts if x) or 'changes', datetime.date.today().isoformat())


def result_html(ok, log, removed, moved):
    LAST['removed'] += removed
    LAST['moved'] += moved
    head = '<h2 class="ok">Applied</h2>' if ok else '<h2 class="bad">Something went wrong</h2>'
    cm = ('<p><button id="rcm" onclick="commit(\'r\')">Commit &amp; push to main</button> <span id="rcs"></span></p><pre id="rclog" hidden></pre>'
          if library_changes() else '')
    return head + cm + '<p><a href="/" style="color:#7fc4ff">back to the audit</a> (matches again with the changed library)</p><pre>%s</pre>' % (
        log.replace('&', '&amp;').replace('<', '&lt;'))


class H(BaseHTTPRequestHandler):
    def send(self, code, body, ctype='text/html; charset=utf-8'):
        b = body if isinstance(body, bytes) else body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == '/':
            with LOCK:
                return self.send(200, page(analyse()))
        if u.path == '/img':
            p = _inside(q.get('p', ''))
            return self.send(200, open(p, 'rb').read(), 'image/png') if p else self.send(404, 'not found', 'text/plain')
        if u.path == '/sprite':
            b = sil_picker.sprite_png(q.get('sp', ''))
            return self.send(200, b, 'image/png') if b else self.send(404, 'no sprite', 'text/plain')
        self.send(404, 'not found', 'text/plain')

    def do_POST(self):
        if self.headers.get('Origin') not in (None, 'http://%s' % self.headers.get('Host')):
            return self.send(403, 'bad origin', 'text/plain')     # only this page may change the library
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        with LOCK:
            if self.path == '/apply':
                ok, log, removed, moved = apply(json.loads(body))
                return self.send(200, json.dumps(dict(ok=ok, html=result_html(ok, log, removed, moved))), 'application/json')
            if self.path == '/commit':
                r = commit(commit_message())
                if r['ok']:
                    LAST.update(removed=0, moved=0)
                return self.send(200, json.dumps(r), 'application/json')
            if self.path == '/reviewed':
                q = json.loads(body)
                on = mark(str(q.get('sha', '')), bool(q.get('on')))
                return self.send(200, json.dumps(dict(on=on, dirty=bool(library_changes()))), 'application/json')
        self.send(404, 'not found', 'text/plain')

    def log_message(self, *a):
        pass


def main():
    global A
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=0)
    ap.add_argument('--no-open', action='store_true')
    ap.add_argument('--no-push', action='store_true', help='commit but do not push (testing)')
    ap.add_argument('--print', action='store_true', help='only print the most suspicious pictures')
    A = ap.parse_args()
    if A.print:
        a = analyse()
        print('%d of %d pictures look most like their own species' % (a['right'], a['tot']))
        for x in a['items'][:40]:
            if x['tier']:
                print('  %-28s own %-5s  %s %s   %s' % (x['rel'], x['own'], x['othSp'], x['oth'], x['why']))
        return
    analyse()                 # fill the cache before the page opens, so the first load is quick
    srv = ThreadingHTTPServer(('127.0.0.1', A.port), H)
    url = 'http://127.0.0.1:%d/' % srv.server_port
    print('Silhouette audit: %s' % url)
    print('Leave this window open while you audit; close it when you are done.')
    if not A.no_open:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
