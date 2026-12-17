"""v2/room.py against the rooms service (needs node and ../poke-utilities/server/rooms, or ROOMS_SERVER=path to its server.mjs):
python tests/test_room.py"""
import json, os, subprocess, sys, time, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'v2'))
import room  # noqa: E402

srv = os.environ.get('ROOMS_SERVER') or os.path.join(HERE, '..', '..', 'poke-utilities', 'server', 'rooms', 'server.mjs')
p = subprocess.Popen(['node', srv], env=dict(os.environ, PORT='8792'))
time.sleep(1)
base = 'http://127.0.0.1:8792'
try:
    lair = dict(links=[[[0]]], spots=[[[dict(name='Pikachu', score=0.97), dict(name='Raichu', score=0.5), dict(name='a', score=0.1), dict(name='b', score=0.1)]]], cover={'electric': True})
    pay = lambda name: dict(state=dict(run_no=1, pick=dict(players=[name, 'Kit'], picks={name: '025'}), battle=dict(me='025'), map=dict(rows=[[{'type': 'Electric'}]], lair=lair),
                                       shown_route=dict(row=0, path=[0, 1, 2])), control=dict(me='025'), foes={}, memo={})
    a = room.RoomShare(base, None, 0, lambda: pay('Ridley'))
    a.create(); a.claim(); a.step()
    b = room.RoomShare(base, a.code, 0, lambda: pay('Kit'), key=a.key)
    try:
        b.claim()
        raise AssertionError('a second console took player 1')
    except room.SlotTaken as e:
        assert 'player 1' in str(e), e
    b.slot = 1; b.claim(); b.step()
    snap = json.load(urllib.request.urlopen('%s/api/rooms/%s' % (base, a.code)))
    assert [s['console'] for s in snap['seats']] == [True, True, False, False], snap['seats']
    v = snap['players']['0']
    assert v['name'] == 'Ridley' and v['names'] == ['Ridley', 'Kit'] and v['picks'] == {'Ridley': '025'}
    st = v['view']['state']
    assert st['shown_route']['path'] == [0, 1, 2]
    assert st['lair']['cover'] == {'electric': True} and len(st['lair']['spots'][0][0]) == 3     # silhouette guesses go to the site (top 3)
    b.stop()      # leaving drops player 2 at once
    snap = json.load(urllib.request.urlopen('%s/api/rooms/%s' % (base, a.code)))
    assert '1' not in snap['players'] and not snap['seats'][1]['console']
    print('room: ok')
finally:
    p.terminate()
