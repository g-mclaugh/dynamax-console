// node --test core/tests   Training mode: stays on the best route when it already teaches the most, and never leaves the slack band.
import test from 'node:test'; import assert from 'node:assert/strict'; import fs from 'node:fs'; import vm from 'node:vm';
const rd = (p) => fs.readFileSync(new URL(p, import.meta.url), 'utf8');
function load(slackFrom) {
  const c = { console }; c.window = c; vm.createContext(c); c.module = { exports: {} };
  vm.runInContext(rd('../dist/advisor.js') + '\nthis.DMX = DMX;', c);
  let src = rd('../logic.js'); if (slackFrom) src = src.replace('const TRAIN_SLACK = 0.10', 'const TRAIN_SLACK = ' + slackFrom);
  vm.runInContext(src, c); return c.module.exports.compute;
}
const data = JSON.parse(rd('../data.json')), L = JSON.parse(rd('./lair.fixture.json'))[0].input;
const rows = L.types.slice(0, 3).map((r) => r.map((t, i) => ({ type: t, x: 100 + i * 200 }))); rows.push([{ type: 'x', x: 0 }]);
function run(compute, training, ctlX = {}, lairX = {}) {
  const spots = rows.slice(0, 3).map((r, f) => r.map((cl, k) => { const m = data.rentals.find((x) => x.types.map((t) => t.toLowerCase()).includes(cl.type)); return m ? [{ name: m.name, score: (f + k) % 2 ? 0.95 : 0.65 }, { name: 'zzz', score: 0.2 }] : []; }));
  const cover = {}; L.types.slice(0, 3).flat().forEach((t) => (cover[t] = true));
  const s = { screen: 'route', fight_no: 0, map: { rows }, lair: { links: L.links.slice(0, 3), spots, cover, ...lairX }, route: { hearts: 4, labels: [] }, bosses: [data.bosses[0].id], pick: { players: ['me'], picks: {} }, party: [] };
  return compute(s, { me: data.rentals[0].id, boss: data.bosses[0].id, humans: 1, real: {}, allies: [null, null, null], types: {}, chosen: [], training, ...ctlX }, data, {});
}
test('training off: no training info; the best route is unchanged', () => { const r = run(load(), false); assert.equal(r.training, undefined); assert.ok(r.predicted.total > 0); });
test('training on: the route teaches at least as much as the strongest one', () => { const r = run(load(), true); assert.ok(r.training.learn >= r.training.topLearn); });
test('training on, wide slack: picks a route that teaches more and says so', () => {
  const r = run(load('1'), true); assert.ok(r.training.changed && r.training.learn > r.training.topLearn); assert.match(r.routeWhy.join(' '), /training pick/);
});
test('a Pokémon you name for a spot counts as known, and shows as its suspect', () => {
  const compute = load(), base = run(compute, true);
  const f = base.stages[0].findIndex((o) => o.type), type = base.stages[0][f].type;
  const m = data.rentals.find((x) => x.types.map((t) => t.toLowerCase()).includes(type));
  const name = ((m.form || '') + ' ' + m.name).trim().toLowerCase();
  const named = run(compute, true, { guessFix: { ['0,' + f]: m.id } }, { depth: { [name]: 3 } });
  assert.equal(named.stages[0][f].suspect.by, 'you'); assert.equal(named.stages[0][f].learn, 0);
  const thin = run(compute, true, { guessFix: { ['0,' + f]: m.id } }, { depth: {} });
  assert.equal(thin.stages[0][f].learn, 1);
});
test('a named Pokémon that cannot have the spot\'s type is ignored', () => {
  const compute = load(), base = run(compute, true);
  const f = base.stages[0].findIndex((o) => o.type), type = base.stages[0][f].type;
  const wrong = data.rentals.find((x) => !x.types.map((t) => t.toLowerCase()).includes(type));
  const r = run(compute, true, { guessFix: { ['0,' + f]: wrong.id } });
  assert.notEqual((r.stages[0][f].suspect || {}).by, 'you');
});
