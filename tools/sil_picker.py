"""Shared by the silhouette review page (review.bat) and the library audit page (audit.bat): the Pokemon picker used to rename a
silhouette, and the type label read off each picture.

The picker only offers the 226 rental Pokemon, starts filtered to the type printed on the picture (the spot's type label, read with
the console's OCR), narrows as you type, and only takes a name picked from its list: typed text alone never becomes a name.

    from sil_picker import rentals, label_of, sprite_png, PICKER_CSS, PICKER_JS

A card holds <div class="pk" data-type="ground"></div> next to <input type="hidden" class="re">: picking a name writes it into the
hidden input and fires its "input" event, so a page's own save/redraw code sees it like typing. pkInit(root, spriteUrl) sets up
every .pk under root (spriteUrl(name) -> image URL, or null for no pictures).
"""
import difflib
import hashlib
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LABELS = os.path.join(ROOT, 'local', 'label_cache.json')
TYPES18 = ['normal', 'fire', 'water', 'grass', 'electric', 'ice', 'fighting', 'poison', 'ground', 'flying', 'psychic', 'bug', 'rock',
           'ghost', 'dragon', 'dark', 'steel', 'fairy']
# species -> sprite stem in web/sprites-regular.webp when it is not the plain dex number (same table as web/control.html)
FORM_SPRITE = {'026-a': '0026-1', '028-a': '0028-1', '051-a': '0051-1', '053-a': '0053-1', '105-a': '0105-1', '110-g': '0110-1',
               '122-g': '0122-1', '264-g': '0264-1', '618-g': '0618-1', '745-m': '0745-1', '550-b': '0550-1', '423-e': '0423-1'}


def _data():
    return json.load(open(os.path.join(ROOT, 'core', 'data.json'), encoding='utf-8'))


def full_name(m):
    return ((m.get('form') or '') + ' ' + m['name']).strip()


def rentals():
    """[{n: 'Alolan Raichu', t: ['electric', 'psychic']}] of every rental Pokemon, by name."""
    return sorted(({'n': full_name(m), 't': m['types']} for m in _data()['rentals']), key=lambda x: x['n'])


def types_of():
    return {r['n']: r['t'] for r in rentals()}


# ---------------------------------------------------------------- the type label printed under the silhouette

_OCR = None
_CACHE = None


def _cache():
    global _CACHE
    if _CACHE is None:
        try:
            _CACHE = json.load(open(LABELS, encoding='utf-8'))
        except (OSError, ValueError):
            _CACHE = {}
    return _CACHE


def save_cache():
    if _CACHE is not None:
        os.makedirs(os.path.dirname(LABELS), exist_ok=True)
        with open(LABELS, 'w', encoding='utf-8') as fh:
            json.dump(_CACHE, fh)


UNREADABLE = '-'      # cached: both reads tried, no type found (an old '' entry is read again)


def _ocr_words(img):
    import cv2
    res, _ = _OCR(cv2.cvtColor(cv2.resize(img, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC), cv2.COLOR_GRAY2BGR))
    return [re.sub(r'[^a-z]', '', t.lower()) for _, t, _ in res or []]


def label_of(png):
    """The spot's type ('ground') read off a library picture (png bytes; its label sits in the bottom third), or '' when it cannot
    be read. A spot near the screen edge has its label cut off: then a second read pads the edge and takes a cut word whose first
    3+ letters fit exactly one type ('elec' -> electric; 'da' could be dark or dragon, so it stays unreadable).
    Cached by sha1 in local/label_cache.json; call save_cache() after a batch."""
    global _OCR
    h = hashlib.sha1(png).hexdigest()
    c = _cache()
    if c.get(h):
        return '' if c[h] == UNREADABLE else c[h]
    got = ''
    try:
        import cv2
        import numpy as np
        g = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
        if _OCR is None:
            from rapidocr_onnxruntime import RapidOCR
            _OCR = RapidOCR()
        for w in _ocr_words(g[g.shape[0] * 63 // 100:, :]):
            m = difflib.get_close_matches(w, TYPES18, 1, 0.7)
            if m:
                got = m[0]
                break
        if not got:
            band = cv2.copyMakeBorder(g[g.shape[0] * 55 // 100:, :], 12, 12, 12, 40, cv2.BORDER_REPLICATE)
            for w in _ocr_words(band):
                m = difflib.get_close_matches(w, TYPES18, 1, 0.7) or ([t for t in TYPES18 if t.startswith(w)] if len(w) >= 3 else [])
                if len(m) == 1:
                    got = m[0]
                    break
    except Exception:
        return ''          # no OCR here (or a broken picture): not cached, so a later run can still read it
    c[h] = got or UNREADABLE
    return got


def unreadable(png):
    """True when both reads were tried on this picture and found no type (not when there was no OCR to try with)."""
    return _cache().get(hashlib.sha1(png).hexdigest()) == UNREADABLE


# ---------------------------------------------------------------- sprites (what each Pokemon really looks like)

_SHEET = None
_STEM = None


def sprite_png(species):
    """png bytes of the species' sprite from web/sprites-regular.webp, or None."""
    global _SHEET, _STEM
    import cv2
    if _STEM is None:
        _SHEET = cv2.imread(os.path.join(ROOT, 'web', 'sprites-regular.webp'), cv2.IMREAD_UNCHANGED)
        atlas = json.load(open(os.path.join(ROOT, 'web', 'atlas.json'), encoding='utf-8'))
        index = {s: k for k, s in enumerate(atlas['stems'])}
        d = _data()
        _STEM = {}
        for m in d['rentals'] + d['bosses']:
            k = index.get(FORM_SPRITE.get(m['id']) or '%04d' % m['dex'])
            if k is not None:
                _STEM.setdefault(full_name(m), (k, atlas['cols'], atlas['rows']))
    if _SHEET is None or species not in _STEM:
        return None
    k, cols, rows = _STEM[species]
    w, h = _SHEET.shape[1] // cols, _SHEET.shape[0] // rows
    ok, buf = cv2.imencode('.png', _SHEET[(k // cols) * h:(k // cols + 1) * h, (k % cols) * w:(k % cols + 1) * w])
    return buf.tobytes() if ok else None


# ---------------------------------------------------------------- the picker (browser side)

PICKER_CSS = '''<style>
.pk{position:relative;flex:1;min-width:0}.pk-row{display:flex;gap:4px;align-items:center}
.pk select{max-width:118px}.pk select,.pk-q{background:#15151b;color:#eee;border:1px solid #555;padding:4px;font-size:13px;border-radius:3px}.pk-q{flex:1;min-width:0}
.pk-list{position:absolute;left:0;min-width:100%;width:280px;top:100%;max-height:280px;overflow:auto;background:#15151b;border:1px solid #666;border-radius:4px;z-index:30;margin-top:2px}
.pk-it{display:flex;align-items:center;gap:6px;padding:3px 6px;cursor:pointer;font-size:13px}.pk-it:hover,.pk-it.on{background:#3a3a58}
.pk-it img{width:32px;height:32px;background:#e9e9ef;border-radius:3px}.pk-it small{color:#999;margin-left:auto}
.pk-none{padding:6px;color:#999;font-size:12px}.pk-cur{font-size:13px;margin-top:3px;color:#e8a33d;min-height:0}
.pk-cur b{color:#fff}.pk-cur button{font-size:11px;padding:0 6px;margin-left:6px;background:#3a3a48;color:#eee;border:1px solid #555;border-radius:3px;cursor:pointer}
.pk-lab{font-size:11px;color:#aaa;white-space:nowrap}</style>'''

PICKER_JS = r'''<script>
const PK_TYPES=@@TYPES@@, PK_R=@@RENTALS@@, PK_SET=new Set(PK_R.map(r=>r.n));
const pkEsc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function pkInit(root,spriteUrl){root.querySelectorAll('.pk:not([data-on])').forEach(el=>{
 el.dataset.on=1;const hid=el.parentElement.querySelector('input.re'),lab=el.dataset.type||'';
 el.innerHTML=`<div class="pk-row"><select class="pk-t" title="only Pokemon of this type (&#10003; = the label on the picture)"><option value="">any type</option>${PK_TYPES.map(t=>`<option value="${t}"${t===lab?' selected':''}>${t.toUpperCase()}${t===lab?' &#10003;':''}</option>`).join('')}</select>
  <input class="pk-q" placeholder="wrong name? pick the right one..." autocomplete="off"></div><div class="pk-list" hidden></div><div class="pk-cur"></div>`;
 const sel=el.querySelector('.pk-t'),q=el.querySelector('.pk-q'),list=el.querySelector('.pk-list'),cur=el.querySelector('.pk-cur');let hits=[],at=0;
 const set=v=>{hid.value=v;hid.dispatchEvent(new Event('input',{bubbles:true}));show()};
 function show(){const v=hid.value.trim();cur.innerHTML=v&&PK_SET.has(v)?`rename to <b>${pkEsc(v)}</b><button type="button">undo</button>`:'';
  const b=cur.querySelector('button');if(b)b.onclick=()=>set('')}
 function draw(){const t=sel.value,s=q.value.trim().toLowerCase();
  hits=PK_R.filter(r=>(!t||r.t.includes(t))&&(!s||r.n.toLowerCase().includes(s)));
  hits.sort((a,b)=>(s&&b.n.toLowerCase().startsWith(s))-(s&&a.n.toLowerCase().startsWith(s))||a.n.localeCompare(b.n));at=0;
  list.innerHTML=hits.length?hits.map((r,i)=>`<div class="pk-it${i===at?' on':''}" data-n="${pkEsc(r.n)}">${spriteUrl?`<img loading="lazy" src="${spriteUrl(r.n)}">`:''}${pkEsc(r.n)}<small>${r.t.join(' / ')}</small></div>`).join('')
   :`<div class="pk-none">no ${t?t+'-type ':''}rental matches${t?' (try "any type")':''}</div>`;
  list.hidden=false;list.querySelectorAll('.pk-it').forEach(it=>it.onmousedown=e=>{e.preventDefault();pick(it.dataset.n)})}
 function pick(n){set(n);q.value='';list.hidden=true;q.blur()}
 function move(d){const its=list.querySelectorAll('.pk-it');if(!its.length)return;its[at]&&its[at].classList.remove('on');at=(at+d+its.length)%its.length;its[at].classList.add('on');its[at].scrollIntoView({block:'nearest'})}
 q.onfocus=draw;q.oninput=draw;sel.onchange=()=>{draw();q.focus()};
 q.onkeydown=e=>{if(e.key==='ArrowDown'){move(1);e.preventDefault()}else if(e.key==='ArrowUp'){move(-1);e.preventDefault()}
  else if(e.key==='Enter'){if(hits[at])pick(hits[at].n);e.preventDefault()}else if(e.key==='Escape'){list.hidden=true;q.blur()}};
 q.onblur=()=>setTimeout(()=>{list.hidden=true;q.value=''},120);   // typed text alone is never a name: only a pick from the list is
 show()})}
</script>'''


def picker_assets():
    """CSS and JS to put in a page (before the page's own script)."""
    return PICKER_CSS + PICKER_JS.replace('@@TYPES@@', json.dumps(TYPES18)).replace('@@RENTALS@@', json.dumps(rentals()).replace('</', '<\\/'))
