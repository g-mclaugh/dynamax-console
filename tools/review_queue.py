#!/usr/bin/env python3
"""
Maintainer: the whole silhouette review in one page (double-click review.bat).

    python tools/review_queue.py

Opens a page on this PC that:
  1. downloads the review queue from pokeutilities.com (with the DYNAMAX_ADMIN_TOKEN environment variable; without one it
     asks once for the admin token and keeps it in local/admin-token),
  2. shows the review cards (Keep / Reject / rename each one),
  3. "Finish review": imports what you kept, takes the reviewed zips off the server queue, refreshes the README progress table
     and runs the library self-check,
  4. "Commit & push": commits bridge/silhouettes and README.md and pushes them to main.

Each step is the same as running fetch_silhouettes.py, review_silhouettes.py, import_silhouettes.py --decisions,
fetch_silhouettes.py --done and silhouette_progress.py by hand; their output is shown on the page.
"""
import argparse
import glob
import zipfile
import html
import json
import os
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import review_silhouettes  # noqa: E402

INBOX = os.path.join(ROOT, 'exports', 'inbox')
TOKEN_F = os.path.join(ROOT, 'local', 'admin-token')
PY = sys.executable
A = None
LOCK = threading.Lock()

STYLE = '''<style>body{font:15px system-ui;background:#1b1b22;color:#eee;margin:24px;max-width:1100px}
pre{background:#111118;border:1px solid #333;padding:10px;white-space:pre-wrap;font-size:13px;max-height:420px;overflow:auto}
button{font-size:15px;padding:6px 14px;cursor:pointer}input{font-size:15px;padding:5px;width:420px}.ok{color:#5fd38d}.bad{color:#e5604f}
h2{margin-top:0}</style>'''


def env_token():
    """DYNAMAX_ADMIN_TOKEN from this process, or else as stored for the Windows user (setx / System Properties), which a
    window opened before it was set does not see."""
    t = os.environ.get('DYNAMAX_ADMIN_TOKEN', '').strip()
    if t or os.name != 'nt':
        return t
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as k:
            return str(winreg.QueryValueEx(k, 'DYNAMAX_ADMIN_TOKEN')[0]).strip()
    except OSError:
        return ''


def token():
    """The admin token: the DYNAMAX_ADMIN_TOKEN environment variable when set, else the one pasted on the page (local/admin-token)."""
    t = env_token()
    if t:
        return t
    try:
        return open(TOKEN_F, encoding='utf-8').read().strip()
    except OSError:
        return ''


def run(args, env_token=False):
    """Run one of the tools (or git) in the repo; returns (ok, output)."""
    env = dict(os.environ)
    if env_token:
        env['DYNAMAX_ADMIN_TOKEN'] = token()
    p = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace')
    return p.returncode == 0, ('$ ' + ' '.join(os.path.basename(a) if i < 2 else a for i, a in enumerate(args)) + '\n' +
                               (p.stdout + p.stderr).strip())


def tool(name, *args, env_token=False):
    return run([PY, os.path.join(HERE, name)] + list(args), env_token)


def fetch_args():
    return ['--base', A.base] if A.base else []


def inbox():
    return sorted(glob.glob(os.path.join(INBOX, '*.zip')))


def library_changes():
    ok, out = run(['git', 'status', '--porcelain', '--', 'bridge/silhouettes', 'README.md'])
    return [l for l in out.splitlines()[1:] if l.strip()] if ok else []


def page(title, body):
    return '<!doctype html><meta charset="utf-8"><title>%s</title>%s%s' % (html.escape(title), STYLE, body)


def token_page(msg=''):
    return page('Review queue: admin token', '''<h2>Silhouette review</h2>%s
<p>Paste the admin token once (the contents of <code>/opt/poke-utilities/silhouettes/admin-token</code> on the server).
It is kept in <code>local\\admin-token</code> on this PC, which git never commits.</p>
<form method="post" action="/token"><input name="t" type="password" autofocus> <button>Save and continue</button></form>''' % msg)


COMMIT_UI = '''<p><button id="cm" onclick="commit()">Commit &amp; push to main</button> <span id="cs"></span></p><pre id="clog" hidden></pre>
<script>
async function commit(){const b=document.getElementById('cm');b.disabled=true;document.getElementById('cs').textContent='working...';
 const r=await (await fetch('/commit',{method:'POST'})).json();const l=document.getElementById('clog');l.hidden=false;l.textContent=r.log;
 document.getElementById('cs').innerHTML=r.ok?(r.pushed?'<b class="ok">Pushed.</b> Players get these with their next update.':'<b class="ok">Committed</b> (not pushed: --no-push).'):'<b class="bad">Did not go through, see below.</b>';b.disabled=r.ok}
</script>'''


def empty_page(log):
    ch = library_changes()
    extra = ('<p>The library has changes that are not committed yet (%d files).</p>' % len(ch) + COMMIT_UI) if ch else \
        '<p class="ok">Nothing waiting and nothing to commit. You can close this tab and the black window.</p>'
    return page('Review queue', '<h2>The review queue is empty</h2>%s<details><summary>details</summary><pre>%s</pre></details>' % (
        extra, html.escape(log)))


FINISH_UI = '''<style>#fin{background:#3fa66b;color:#fff;border:0;border-radius:4px;font-weight:700}#fin:disabled{background:#555;color:#bbb;cursor:not-allowed}</style>
<button id="fin" onclick="finish()" disabled>Finish review</button>'''
FINISH_JS = '''<div id="res" hidden style="position:fixed;inset:0;background:#1b1b22;overflow:auto;padding:24px;z-index:10"></div>
<script>
const _u=upd;upd=function(){_u();const open=cs.filter(c=>!c.dataset.d).length,b=document.getElementById('fin');
 b.disabled=open>0;b.textContent=open?'Finish review ('+open+' to decide)':'Finish review';b.title=open?'decide every card first':'import what you kept'};upd();
async function finish(){const b=document.getElementById('fin');b.disabled=true;b.textContent='importing, this takes up to a minute...';
 const r=await (await fetch('/finish',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(decisions())})).json();
 if(r.ok)cs.forEach(c=>localStorage.removeItem(K(c)));
 const res=document.getElementById('res');res.hidden=false;res.innerHTML=r.html;window.scrollTo(0,0);
 res.querySelectorAll('script').forEach(s=>{const n=document.createElement('script');n.textContent=s.textContent;s.replaceWith(n)})}
</script>'''


def review_page():
    if not token():
        return token_page()
    ok, log = tool('fetch_silhouettes.py', *fetch_args(), env_token=True)
    if not ok:
        bad = '401' in log or '403' in log
        if bad and env_token():
            return page('Review queue', '<h2 class="bad">The server refused the admin token</h2><p>It comes from the '
                        '<code>DYNAMAX_ADMIN_TOKEN</code> environment variable (%s). Update the variable with the token in '
                        '<code>/opt/poke-utilities/silhouettes/admin-token</code> on the server, then close the black window and '
                        'start review.bat again.</p>' % html.escape(log.splitlines()[-1]))
        if bad:
            return token_page('<p class="bad">The server refused the saved token (%s). Paste it again.</p>' % html.escape(log.splitlines()[-1]))
        return page('Review queue', '<h2 class="bad">Could not download the queue</h2><pre>%s</pre><p>Reload this page to try again.</p>' %
                    html.escape(log))
    zips = inbox()
    broken = [z for z in zips if not zipfile.is_zipfile(z)]
    for z in broken:      # a download that is not a zip (cut short, an error page): park it so the page still opens; fetch again on reload
        try:
            os.replace(z, z + '.bad')
        except OSError:
            pass
    zips = [z for z in zips if z not in broken]
    if broken:
        log += '\n\nNot zips, set aside as .bad in exports/inbox: ' + ', '.join(os.path.basename(z) for z in broken)
    items = review_silhouettes.collect(zips) if zips else []
    if not items:
        if zips:      # only pictures the library already has: nothing to decide, take them off the queue
            log += '\n\n' + tool('fetch_silhouettes.py', '--done', *fetch_args(), env_token=True)[1]
        return empty_page(log)
    review_silhouettes.guesses(items)
    p = review_silhouettes.page(items, sprites=True)
    p = p.replace('<button onclick="dl()">Download decisions</button>', FINISH_UI +
                  ' <button onclick="dl()" title="save decisions.json instead (not needed)" style="font-size:12px">download</button>')
    # after the page's own script (the last one): the name picker's scripts come first, and FINISH_JS needs upd() and cs to exist
    return p + FINISH_JS


def finish(decisions):
    zips = inbox()
    if not zips:
        return dict(ok=False, html='<h2 class="bad">The inbox is empty</h2><p>Reload the page.</p>')
    os.makedirs(INBOX, exist_ok=True)
    df = os.path.join(INBOX, 'decisions_%s.json' % time.strftime('%Y%m%d_%H%M%S'))
    with open(df, 'w', encoding='utf-8') as fh:
        json.dump(decisions, fh, indent=1)
    ok, out = tool('import_silhouettes.py', '--decisions', df, *zips)
    logs = [out]
    if ok:
        s_ok, out = tool('fetch_silhouettes.py', '--done', *fetch_args(), env_token=True)
        logs.append(out if s_ok else out + '\n(the import worked; the queue on the server still lists these. Run review.bat again later.)')
        logs.append(tool('silhouette_progress.py')[1])
        # (no leave-one-out --check here: it names every picture against the rest, so it got slower with each import, ~2 minutes;
        #  run  python tools/import_silhouettes.py --check  by hand when you want that number)
    kept = sum(1 for v in decisions.values() if v)
    head = ('<h2 class="ok">Imported</h2><p>%d kept, %d rejected. The reviewed zips are off the server queue and the README progress '
            'table is refreshed.</p>' % (kept, len(decisions) - kept)) if ok else \
        '<h2 class="bad">The import failed</h2><p>Nothing was taken off the queue. Your choices are still saved; reload to try again.</p>'
    ch = library_changes()
    body = head + (COMMIT_UI if ok and ch else '') + '<pre>%s</pre>' % html.escape('\n\n'.join(logs))
    return dict(ok=ok, html=body)


def rebase_readme_only():
    ok, out = run(['git', 'diff', '--name-only', '--diff-filter=U'])
    return ok and out.split() and all(l.strip() in ('README.md',) for l in out.splitlines() if l.strip() and not l.startswith('$'))


def fix_readme_conflict():
    logs = []
    for cmd in (['git', 'checkout', '--ours', 'README.md'], [sys.executable, os.path.join(HERE, 'silhouette_progress.py')],
                ['git', 'add', 'README.md'], ['git', '-c', 'core.editor=true', 'rebase', '--continue']):
        ok, out = run(cmd)
        logs.append(out)
        if not ok:
            return False, '\n'.join(logs)
    return True, '\n'.join(logs)


def commit():
    ch = library_changes()
    if not ch:
        return dict(ok=True, log='nothing to commit')
    logs = []
    steps = [['git', 'add', '--', 'bridge/silhouettes', 'README.md'],
             ['git', 'commit', '-m', 'Library: add reviewed silhouettes from the queue (%s)' % time.strftime('%Y-%m-%d')]]
    if not A.no_push:
        steps.append(['git', 'pull', '--rebase', '--autostash', 'origin', 'main'])   # main may have moved since the last update
        steps.append(['git', 'push', 'origin', 'HEAD:main'])
    for s in steps:
        ok, out = run(s)
        logs.append(out)
        if not ok and s[1] == 'pull' and rebase_readme_only():
            # only the README's progress table differs (main's was refreshed too): it is generated, so rebuild it on the new base
            ok, out = fix_readme_conflict()
            logs.append(out)
        if not ok:
            if s[1] in ('push', 'pull'):
                logs.append('(committed here, but it did not reach GitHub: if the pull hit a conflict, run "git rebase --abort" or fix it, or run update.bat, then review.bat again)')
            return dict(ok=False, log='\n\n'.join(logs))
    return dict(ok=True, log='\n\n'.join(logs), pushed=not A.no_push)


class H(BaseHTTPRequestHandler):
    def send(self, code, body, ctype='text/html; charset=utf-8'):
        b = body if isinstance(body, bytes) else body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        return self.rfile.read(int(self.headers.get('Content-Length') or 0))

    def do_GET(self):
        if self.path.startswith('/sprite?'):
            from urllib.parse import parse_qs, urlparse
            b = review_silhouettes.sil_picker.sprite_png((parse_qs(urlparse(self.path).query).get('sp') or [''])[0])
            return self.send(200, b, 'image/png') if b else self.send(404, 'no sprite', 'text/plain')
        if self.path != '/':
            return self.send(404, 'not found', 'text/plain')
        with LOCK:
            self.send(200, review_page())

    def do_POST(self):
        if self.headers.get('Origin') not in (None, 'http://%s' % self.headers.get('Host')):
            return self.send(403, 'bad origin', 'text/plain')     # only this page may drive the import
        with LOCK:
            if self.path == '/token':
                from urllib.parse import parse_qs
                t = (parse_qs(self.body().decode('utf-8')).get('t') or [''])[0].strip()
                if t:
                    os.makedirs(os.path.dirname(TOKEN_F), exist_ok=True)
                    with open(TOKEN_F, 'w', encoding='utf-8') as fh:
                        fh.write(t)
                self.send_response(303)
                self.send_header('Location', '/')
                self.end_headers()
            elif self.path == '/finish':
                self.send(200, json.dumps(finish(json.loads(self.body()))), 'application/json')
            elif self.path == '/commit':
                self.send(200, json.dumps(commit()), 'application/json')
            else:
                self.send(404, 'not found', 'text/plain')

    def log_message(self, *a):
        pass


def main():
    global A
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=0)
    ap.add_argument('--no-open', action='store_true')
    ap.add_argument('--base', help='queue URL (default: the one in fetch_silhouettes.py)')
    ap.add_argument('--no-push', action='store_true', help='commit but do not push (testing)')
    A = ap.parse_args()
    srv = ThreadingHTTPServer(('127.0.0.1', A.port), H)
    url = 'http://127.0.0.1:%d/' % srv.server_port
    print('Silhouette review: %s' % url)
    print('Leave this window open while you review; close it when you are done.')
    if not A.no_open:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
