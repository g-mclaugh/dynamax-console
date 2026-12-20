"""How complete the silhouette library is: pictures per Pokemon of the lair roster (the rentals in core/data.json).

Used by tools/silhouette_progress.py (README table) and the console's /api/progress (the Silhouettes progress panel).
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bridge'))
from spots import canon  # noqa: E402  (a folder made before a rename counts under today's name)

TIERS = [('none', 0, 0), ('few', 1, 2), ('some', 3, 5), ('plenty', 6, 10 ** 9)]


def roster(data_json):
    """{folder name: {'types': [...], 'boss': False}} - the folder name is what the library calls the Pokemon (form + name).
    Only rentals: the boss is never at a map spot, so it never has a silhouette."""
    d = json.load(open(data_json, encoding='utf-8'))
    out = {}
    for key, boss in (('rentals', False),):
        for m in d[key]:
            name = ((m.get('form') or '') + ' ' + m['name']).strip()
            e = out.setdefault(name, {'types': m.get('types', []), 'boss': boss})
            e['boss'] = e['boss'] or boss
    return out


def count_dir(folder):
    out = {}
    if os.path.isdir(folder):
        for sp in os.listdir(folder):
            d = os.path.join(folder, sp)
            if sp.startswith('_') or not os.path.isdir(d):
                continue
            out[canon(sp)] = out.get(canon(sp), 0) + len([f for f in os.listdir(d) if f.endswith('.png')])
    return out


def tier(n):
    for name, lo, hi in TIERS:
        if lo <= n <= hi:
            return name


def progress(data_json, *folders):
    """Per Pokemon of the roster the number of silhouettes over all folders, sorted fewest first, plus a summary."""
    ros = roster(data_json)
    per = [count_dir(f) for f in folders]       # folders: the shipped library first, then (console only) what this PC learnt
    tot = {}
    for c in per:
        for sp, n in c.items():
            tot[sp] = tot.get(sp, 0) + n
    rows = [{'name': sp, 'n': tot.get(sp, 0), 'tier': tier(tot.get(sp, 0)), 'types': e['types'], 'boss': e['boss'],
             'shipped': per[0].get(sp, 0) if per else 0, 'local': per[1].get(sp, 0) if len(per) > 1 else 0} for sp, e in ros.items()]
    rows.sort(key=lambda r: (r['n'], r['name']))
    summ = {t[0]: sum(1 for r in rows if r['tier'] == t[0]) for t in TIERS}
    summ['total'] = len(rows)
    summ['pictures'] = sum(r['n'] for r in rows)
    summ['covered'] = len(rows) - summ['none']
    # Per type: the lair only names a predicted Pokemon once every rental of that type has a silhouette.
    types = {}
    for r in rows:
        for t in r['types']:
            e = types.setdefault(t, {'type': t, 'total': 0, 'covered': 0, 'missing': []})
            e['total'] += 1
            if r['n']:
                e['covered'] += 1
            else:
                e['missing'].append(r['name'])
    tl = sorted(types.values(), key=lambda e: (len(e['missing']), e['type']))
    for e in tl:
        e['complete'] = not e['missing']
    return {'rows': rows, 'summary': summ, 'types': tl}
