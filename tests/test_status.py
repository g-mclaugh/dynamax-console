"""Statuses and confusion from the battle text, for the players and the foe (Dec 17: the foe's burn showed late, only its label
was read). Run: python tests/test_status.py"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
sys.argv = ['run2.py', '--log', '', '--no-bridge']
import run2  # noqa: E402

r = run2.Run.__new__(run2.Run)
r.pick, r.my_name, r.turn, r.foe_status, r.fresh = {'players': ['Ridley', 'william']}, 'Ridley', 1, None, False
r.fight_no, r.foe, r.foes = 4, '480', {'4': '480'}
m = run2.Run.new_mods()


def say(t):
    r.turn += 1
    r.track_mods(t, m)


say('Nidoking was burned!'); assert r.foe_status == 'brn'
say("Ridley's Slowbro fell asleep!"); assert m['status']['ridley'] == 'slp'
say("william's Ditto became confused!"); assert 'william' in m['confused']
say('Uxie is confused!'); assert 'foe' in m['confused']
say("Ridley's Slowbro woke up!"); assert 'ridley' not in m['status']
say("Ridley's Slowbro was burned!"); assert 'ridley' in m['burned']
say("Ridley's Slowbro's burn was healed."); assert 'ridley' not in m['burned'] and r.foe_status == 'brn'
say("Uxie's burn was healed!"); assert r.foe_status is None
# the label by the foe's name: one read without it keeps the status, two in a row clear it
r.got_foe(['Uxie  BURNED']); assert r.foe_status == 'brn'
r.got_foe(['Uxie']); assert r.foe_status == 'brn'
r.got_foe(['Uxie']); assert r.foe_status is None
print('status: ok')
