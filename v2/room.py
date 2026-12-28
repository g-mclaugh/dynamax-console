"""Share this console's reads with a Dynamax room (the rooms service at pokeutilities.com, or any server running server/rooms).

Off unless run2.py is started with --room CODE or --room-new. Only plain-HTTP POSTs go out, from a background thread, and only
what changed: the shared facts of the run (map, bosses, fight number, results, path taken, hearts) and this player's own slice
(their Pokemon, HP, moves, party). The room code is the only key, so anyone with it can read and write that room.
"""
import json, secrets, threading, time, urllib.error, urllib.request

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
    pk = p['state'].get('pick') or {}
    names = pk.get('players') or []
    return {'me': b.get('me') or (p.get('control') or {}).get('me'), 'hp': b.get('hp'), 'hpmax': b.get('hpmax'), 'moves': b.get('moves'), 'party': p['state'].get('party'),
            'dyn': (p['state'].get('fight') or {}).get('dynamax'),   # this player's own Dynamax state (ready / active)
            # who this console is and the party as it sees it (itself first, then the draft order after it): the site lines the slots up from these
            'name': names[0] if names else None, 'names': names, 'picks': pk.get('picks') or {},
            'view': player_view(p)}


# What the console page's own advice code reads (core/logic.js): sending it lets the site run that same code for this player.
VIEW_KEYS = ('screen', 'phase', 'fight_no', 'bosses', 'pick', 'battle', 'fight', 'party', 'swap', 'encounter', 'results', 'taken', 'lobby', 'route', 'team_pp')
CTL_KEYS = ('me', 'boss', 'boss_unknown', 'humans', 'allies', 'chosen', 'types', 'real', 'row')


def player_view(p):
    s = p['state']
    st = {k: s.get(k) for k in VIEW_KEYS if k in s}
    b = dict(st.get('battle') or {})
    for k in ('t', 'msg'):
        b.pop(k, None)            # change every frame and are not advice inputs
    st['battle'] = b
    f = dict(st.get('fight') or {})
    f.pop('log', None)
    st['fight'] = f
    m = s.get('map') if isinstance(s.get('map'), dict) else {}
    st['map'] = {'rows': m.get('rows')}
    lair = m.get('lair') or {}
    st['lair'] = {k: lair[k] for k in ('links', 'cross', 'events', 'cover') if k in lair}
    # the silhouette guesses steer the route (a sure species beats a bare type): without them the site planned another route
    if lair.get('spots'):
        st['lair']['spots'] = [[[{'name': g.get('name'), 'score': round(g.get('score') or 0, 3)} for g in (c or [])[:3]] for c in (row or [])] for row in lair['spots']]
    if s.get('shown_route'):
        st['shown_route'] = s['shown_route']
    ls = s.get('lair_status') or {}
    st['lair_status'] = {k: ls.get(k) for k in ('ok', 'final', 'why', 'busy')}
    c = p.get('control') or {}
    return {'state': st, 'ctl': {k: c.get(k) for k in CTL_KEYS if k in c}, 'foes': p.get('foes'), 'memo': p.get('memo')}


def split_code(text):
    """'ABCDE-WXYZ2345' (the console code) -> ('ABCDE', 'WXYZ2345'). The 5-letter viewer code alone cannot write, so it is refused here."""
    t = (text or '').strip().upper().replace(' ', '')
    code, _, key = t.partition('-')
    if len(code) != 5 or len(key) != 8:
        raise ValueError('paste the console code (like ABCDE-WXYZ2345) from the console that started the room; the 5-letter code is only for viewing on the site')
    return code, key


class SlotTaken(Exception):
    pass


class RoomShare:
    CLAIM_EVERY = 15.0      # the server frees a console's slot when it has not heard from it for 45 s

    def __init__(self, base, code, slot, get_payload, log=print, interval=1.0, key=None):
        self.key = key
        self.cid = secrets.token_hex(8)    # this console, so the room can keep one console per player slot
        self.claim_t = 0.0
        self.base, self.code, self.slot, self.get_payload, self.log, self.interval = base.rstrip('/'), code, slot, get_payload, log, interval
        self.sent = {}
        self.run_seen = None
        self.me_t = 0.0
        self.ok = None
        self.stopped = False
        self.error = None

    def post(self, path, body):
        req = urllib.request.Request(self.base + '/api/rooms' + path, data=json.dumps(body, default=str).encode(), method='POST')
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 409:
                try:
                    msg = json.load(e).get('error')
                except Exception:
                    msg = None
                raise SlotTaken(msg or 'player %d is already sharing from another console in this room' % (self.slot + 1))
            raise

    def claim(self):
        """Take this player slot (and keep it: called every CLAIM_EVERY s). Raises SlotTaken when another console has it."""
        self.post('/%s/claim' % self.code, {'key': self.key, 'slot': self.slot, 'id': self.cid})
        self.claim_t = time.time()

    def create(self):
        r = self.post('', {})
        self.code, self.key = r['code'], r['key']
        return self.code

    def step(self, now=None):
        """One round: send whatever changed since the last one. Returns the keys sent."""
        p = self.get_payload()
        t = int((now or time.time()) * 1000)
        patch = {}
        # a new run on this console: what the room holds belongs to the last one (an empty read never wipes by itself, so say so)
        rn = p['state'].get('run_no')
        clear = rn is not None and self.run_seen is not None and rn != self.run_seen
        if rn is not None:
            self.run_seen = rn
        if clear:
            self.sent.clear()
        for k, f in SHARED.items():
            try:
                v = f(p)
            except Exception:
                v = None
            if v is None or v == [] or v == {} or v == 0 or (isinstance(v, list) and all(x is None for x in v)):
                if clear and k != 'names':
                    patch[k] = None     # ...except at the start of a new run
                continue        # an unread (empty) value never wipes what someone else has read
            s = json.dumps(v, sort_keys=True, default=str)
            if self.sent.get(k) != s:
                patch[k] = v
                self.sent[k] = s
        sent = list(patch)
        if time.time() - self.claim_t >= self.CLAIM_EVERY:
            self.claim()
        if patch:
            self.post('/%s/shared' % self.code, {'key': self.key, 'src': 'slot%d' % self.slot, 't': t, 'patch': patch})
        mine = player_slice(p)
        s = json.dumps(mine, sort_keys=True, default=str)
        if self.sent.get('_me') != s and time.time() - self.me_t >= 2.0:     # at most every 2 s: four consoles in one room share a write budget
            self.me_t = time.time()
            self.post('/%s/player/%d' % (self.code, self.slot), {'key': self.key, 't': t, 'value': mine, 'id': self.cid})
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
            except SlotTaken as e:
                # another console took this slot while we were away (the server freed ours): stop rather than fight over it
                self.error = str(e)
                self.ok = False
                self.log('room %s: %s; stopped sharing' % (self.code, e))
                self.stopped = True
                break
            except Exception as e:
                self.error = str(e)
                if self.ok is not False:
                    self.log('room %s: cannot reach the server (%s); will keep trying' % (self.code, e))
                self.ok = False
                self.sent.clear()       # resend everything once it is back
            time.sleep(self.interval)

    def stop(self):
        """Leave the room: the site stops counting this console as the player's data source at once (not only after 45 s)."""
        self.stopped = True
        try:
            self.post('/%s/leave' % self.code, {'key': self.key, 'id': self.cid})
        except Exception:
            pass

    def status(self):
        return {'code': self.code, 'console_code': '%s-%s' % (self.code, self.key), 'slot': self.slot, 'ok': self.ok, 'error': self.error, 'url': self.base,
                'stopped': self.stopped}

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()
