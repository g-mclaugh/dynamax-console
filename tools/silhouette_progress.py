#!/usr/bin/env python3
"""
Maintainer: refresh the silhouette progress table in the README (which Pokemon still have no silhouette, which have plenty).

    python tools/silhouette_progress.py            # rewrites the block between the silhouette-progress markers in README.md
    python tools/silhouette_progress.py --print    # only print it
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'v2'))
import progress  # noqa: E402

START, END = '<!-- silhouette-progress:start -->', '<!-- silhouette-progress:end -->'


def block():
    p = progress.progress(os.path.join(ROOT, 'core', 'data.json'), os.path.join(ROOT, 'bridge', 'silhouettes'))
    s, rows = p['summary'], p['rows']

    def names(t):
        return ', '.join('%s (%d)' % (r['name'], r['n']) if r['n'] else r['name'] for r in rows if r['tier'] == t)
    pct = 100.0 * s['covered'] / max(1, s['total'])
    out = [START,
           '**%d of %d Pokémon have at least one silhouette (%.0f%%)**, %d pictures in all. '
           'Without one the console can only guess that Pokémon from its type.' % (s['covered'], s['total'], pct, s['pictures']),
           '',
           '| Pictures | Pokémon | |', '|---|---|---|',
           '| none | %d | needed most |' % s['none'],
           '| 1-2 | %d | one more would help |' % s['few'],
           '| 3-5 | %d | fine |' % s['some'],
           '| 6+ | %d | plenty |' % s['plenty'],
           '']
    out += ['**By type** (the lair only names a predicted Pokémon once every Pokémon of that type has a silhouette):', '',
            '| Type | With silhouette | Still missing |', '|---|---|---|']
    for e in p['types']:
        out.append('| %s | %d / %d %s | %s |' % (e['type'].capitalize(), e['covered'], e['total'], '✅' if e['complete'] else '',
                                                 ', '.join(e['missing']) if e['missing'] else '-'))
    out.append('')
    for t, title in (('none', 'Missing'), ('few', 'Only 1-2 pictures')):
        if s[t]:
            out += ['<details><summary>%s (%d)</summary>' % (title, s[t]), '', names(t), '', '</details>', '']
    out.append(END)
    return '\n'.join(out)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--print', action='store_true')
    a = ap.parse_args()
    b = block()
    if a.print:
        print(b)
        sys.exit(0)
    f = os.path.join(ROOT, 'README.md')
    s = open(f, encoding='utf-8').read()
    if START in s and END in s:
        s = s[:s.index(START)] + b + s[s.index(END) + len(END):]
    else:
        print('README.md has no %s ... %s block yet' % (START, END))
        sys.exit(1)
    open(f, 'w', encoding='utf-8', newline='').write(s)
    print('README.md updated')
