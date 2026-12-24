#!/usr/bin/env python3
"""
Maintainer: fetch the silhouettes that consoles uploaded by themselves (the review queue on pokeutilities.com).

    set DYNAMAX_ADMIN_TOKEN=...            (the token in /opt/poke-utilities/silhouettes/admin-token on the server)
    python tools/fetch_silhouettes.py                 # downloads every waiting zip to exports/inbox/
    python tools/review_silhouettes.py exports/inbox/*.zip       # look at them, download decisions.json
    python tools/import_silhouettes.py --decisions decisions.json exports/inbox/*.zip
    python tools/fetch_silhouettes.py --done          # reviewed: takes them off the queue on the server and deletes them here

Same review gate as zips attached to issues: nothing joins the library before you confirmed it.
"""
import argparse
import io
import json
import os
import urllib.request
import zipfile

BASE = 'https://pokeutilities.com/api/silhouettes/queue'
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INBOX = os.path.join(ROOT, 'exports', 'inbox')


def call(url, method='GET'):
    req = urllib.request.Request(url, method=method, headers={'Authorization': 'Bearer ' + os.environ['DYNAMAX_ADMIN_TOKEN'], 'User-Agent': 'dynamax-console-maintainer'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--done', action='store_true', help='tell the server the zips in exports/inbox are reviewed and imported (takes them off the queue), then delete them here')
    ap.add_argument('--base', default=BASE)
    a = ap.parse_args()
    if 'DYNAMAX_ADMIN_TOKEN' not in os.environ:
        raise SystemExit('set DYNAMAX_ADMIN_TOKEN first')
    os.makedirs(INBOX, exist_ok=True)
    if a.done:
        for f in sorted(os.listdir(INBOX)):
            if f.endswith('.zip'):
                call('%s/%s' % (a.base, f[:-4]), 'DELETE')
                os.remove(os.path.join(INBOX, f))      # imported into the library: the zip is no longer needed
                print('done:', f)
        for f in os.listdir(INBOX):                    # left by older versions, which renamed instead of deleting
            if f.endswith('.zip.imported'):
                os.remove(os.path.join(INBOX, f))
        return
    ids = json.loads(call(a.base))['queue']
    bad = []
    for i in ids:
        path = os.path.join(INBOX, i + '.zip')
        if os.path.exists(path) and not zipfile.is_zipfile(path):
            os.remove(path)                            # an earlier download that was cut short or was an error page: fetch it again
        if not os.path.exists(path):
            data = call('%s/%s' % (a.base, i))
            if not zipfile.is_zipfile(io.BytesIO(data)):
                bad.append(i)
                print('NOT A ZIP: %s (%d bytes, starts %r): skipped; the server holds it as it is' % (i, len(data), data[:80]))
                continue
            with open(path, 'wb') as fh:
                fh.write(data)
        print('fetched', path)
    print('%d waiting, %d not usable' % (len(ids), len(bad)))


if __name__ == '__main__':
    main()
