"""Share this console's reads with a Dynamax room (the rooms service at pokeutilities.com, or any server running server/rooms).

Off unless run2.py is started with --room CODE or --room-new. Only plain-HTTP POSTs go out, from a background thread, and only
what changed: the shared facts of the run (map, bosses, fight number, results, path taken, hearts) and this player's own slice
(their Pokemon, HP, moves, party). The room code is the only key, so anyone with it can read and write that room.
"""
import json, threading, time, urllib.request

SHARED = {  # room key -> how to pull it out of run2's payload()
    'map': lambda p: (p['state'].get('map') or {}).get('rows') if isinstance(p['state'].get('map'), dict) else None,
    'bosses': lambda p: p['state'].get('bosses'),
    'fightNo': lambda p: p['state'].get('fight_no'),
    'results': lambda p: p['state'].get('results'),
    'taken': lambda p: p['state'].get('taken'),
    'hearts': lambda p: (p['state'].get('route') or {}).get('hearts'),
    # the map's paths and crossroads, and the party's names (draft order: the first player's side of the table)
    'lair': lambda p: {k: v for k, v in ((p['state'].get('map') or {}).get('lair') or {}).items() if k in ('links', 'cross', 'events')} or None,
    'names': lambda p: (p['state'].get('pick') or {}).get('players'),
    # the fight in progress
    'foe': lambda p: (p['state'].get('battle') or {}).get('foe'),
    'foeHp': lambda p: (p['state'].get('battle') or {}).get('foe_hp'),
    'turn': lambda p: (p['state'].get('fight') or {}).get('turn'),
    'weather': lambda p: (p['state'].get('fight') or {}).get('weather'),
    'terrain': lambda p: (p['state'].get('fight') or {}).get('terrain'),
    'foeStatus': lambda p: (p['state'].get('fight') or {}).get('foe_status'),
    'phase': lambda p: p['state'].get('phase'),
}


def player_slice(p):
    b = p['state'].get('battle') or {}
    return {'me': b.get('me'), 'hp': b.get('hp'), 'hpmax': b.get('hpmax'), 'moves': b.get('moves'), 'party': p['state'].get('party'),
            'dyn': (p['state'].get('fight') or {}).get('dynamax')}   # this player's own Dynamax state (ready / active)


def split_code(text):
    """'ABCDE-WXYZ2345' (the console code) -> ('ABCDE', 'WXYZ2345'). The 5-letter viewer code alone cannot write, so it is refused here."""
    t = (text or '').strip().upper().replace(' ', '')
    code, _, key = t.partition('-')
    if len(code) != 5 or len(key) != 8:
        raise ValueError('paste the console code (like ABCDE-WXYZ2345) from the console that started the room; the 5-letter code is only for viewing on the site')
    return code, key


class RoomShare:
    def __init__(self, base, code, slot, get_payload, log=print, interval=1.0, key=None):
        self.key = key
        self.base, self.code, self.slot, self.get_payload, self.log, self.interval = base.rstrip('/'), code, slot, get_payload, log, interval
        self.sent = {}
        self.ok = None
        self.stopped = False
        self.error = None

    def post(self, path, body):
        req = urllib.request.Request(self.base + '/api/rooms' + path, data=json.dumps(body, default=str).encode(), method='POST')
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.load(r)

    def create(self):
        r = self.post('', {})
        self.code, self.key = r['code'], r['key']
        return self.code

    def step(self, now=None):
        """One round: send whatever changed since the last one. Returns the keys sent."""
        p = self.get_payload()
        t = int((now or time.time()) * 1000)
        patch = {}
        for k, f in SHARED.items():
            try:
                v = f(p)
            except Exception:
                v = None
            if v is None or v == [] or v == {} or v == 0 or (isinstance(v, list) and all(x is None for x in v)):
                continue        # an unread (empty) value never wipes what someone else has read
            s = json.dumps(v, sort_keys=True, default=str)
            if self.sent.get(k) != s:
                patch[k] = v
                self.sent[k] = s
        sent = list(patch)
        if patch:
            self.post('/%s/shared' % self.code, {'key': self.key, 'src': 'slot%d' % self.slot, 't': t, 'patch': patch})
        mine = player_slice(p)
        s = json.dumps(mine, sort_keys=True, default=str)
        if self.sent.get('_me') != s:
            self.post('/%s/player/%d' % (self.code, self.slot), {'key': self.key, 't': t, 'value': mine})
            self.sent['_me'] = s
            sent.append('player')
        return sent

    def run(self):
        while not self.stopped:
            try:
                self.step()
                if self.ok is not True:
                    self.log('room %s: sharing' % self.code)
                self.ok = True
                self.error = None
            except Exception as e:
                self.error = str(e)
                if self.ok is not False:
                    self.log('room %s: cannot reach the server (%s); will keep trying' % (self.code, e))
                self.ok = False
                self.sent.clear()       # resend everything once it is back
            time.sleep(self.interval)

    def stop(self):
        self.stopped = True

    def status(self):
        return {'code': self.code, 'console_code': '%s-%s' % (self.code, self.key), 'slot': self.slot, 'ok': self.ok, 'error': self.error, 'url': self.base}

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()
