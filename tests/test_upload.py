"""exporter.upload against the review-queue service (needs node and ../poke-utilities/server/silhouettes, or SIL_SERVER=path to its server.mjs):
python tests/test_upload.py"""
import os, subprocess, sys, tempfile, time, json
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'v2'))
import exporter  # noqa: E402

srv = os.environ.get('SIL_SERVER') or os.path.join(HERE, '..', '..', 'poke-utilities', 'server', 'silhouettes', 'server.mjs')
tmp = tempfile.mkdtemp()
env = dict(os.environ, PORT='8791', SIL_DIR=os.path.join(tmp, 'q'))
p = subprocess.Popen(['node', srv], env=env)
time.sleep(1)
try:
    sil, ex = os.path.join(tmp, 'sil'), os.path.join(tmp, 'ex')
    os.makedirs(os.path.join(sil, 'Pikachu'))
    open(os.path.join(sil, 'Pikachu', '01.png'), 'wb').write(b'\x89PNG fake')
    url = 'http://127.0.0.1:8791/api/silhouettes/upload'
    assert exporter.upload(sil, ex, 't', None, url=url)['silhouettes'] == 1
    assert exporter.upload(sil, ex, 't', None, url=url) is None            # already sent
    assert len(os.listdir(os.path.join(tmp, 'q', 'inbox'))) == 2           # zip + info
    open(os.path.join(sil, 'Pikachu', '02.png'), 'wb').write(b'\x89PNG other')
    try:
        exporter.upload(sil, ex, 't', None, url='http://127.0.0.1:1/x')    # offline: raises, stays pending
        raise SystemExit('should fail')
    except Exception:
        pass
    assert exporter.count(sil, ex)['silhouettes'] == 1
    assert exporter.upload(sil, ex, 't', None, url=url)['silhouettes'] == 1
    assert not [f for f in os.listdir(ex) if f.endswith('.zip')]
    # spots nobody fought: kept under the library's guess (or Unknown) in _unconfirmed/, sent as <Guess>/guess_*.png (the queue
    # accepts that path), counted apart, and deleted here once the queue has them
    for sp in ('Unknown', 'Galarian Mr. Mime'):
        os.makedirs(os.path.join(sil, '_unconfirmed', sp))
        open(os.path.join(sil, '_unconfirmed', sp, 'guess_run_101010_2B_water.png'), 'wb').write(b'\x89PNG ' + sp.encode())
    assert exporter.count(sil, ex) == dict(silhouettes=0, views=0, unconfirmed=2, species=0)
    r = exporter.export(sil, ex, 't', None, mark=False)
    import zipfile
    names = sorted(zipfile.ZipFile(r['path']).namelist())
    assert 'silhouettes/Unknown/guess_run_101010_2B_water.png' in names and not [n for n in names if '_unconfirmed' in n], names
    os.remove(r['path'])
    assert exporter.upload(sil, ex, 't', None, url=url)['unconfirmed'] == 2
    assert not os.listdir(os.path.join(sil, '_unconfirmed'))
    assert exporter.upload(sil, ex, 't', None, url=url) is None
    print('ok')
finally:
    p.terminate()
