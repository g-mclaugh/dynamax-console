// Regenerates lair.fixture.json from the current layout code. Only run it on purpose: the fixture is the contract the console and the site
// both test against (the site keeps a synced copy), so a changed layout must be a decision.
import fs from 'node:fs'; import vm from 'node:vm';
const c = { window: {}, self: {} }; vm.createContext(c);
vm.runInContext(fs.readFileSync(new URL('../dist/advisor.js', import.meta.url), 'utf8') + '\nthis.DMX = DMX;', c);
const input = {
  types: [['fire', 'water'], ['grass', 'ice', 'fighting', 'rock'], ['dark', 'steel', 'fairy', 'dragon'], []],
  links: [[[0, 1, 2], [2, 3]], [[0, 1], [0, 1], [0, 1], [1, 2, 3]], [[0], [0], [0], [0]]],
  cross: [{ sources: [[1, 0], [1, 1], [1, 2]] }],
  events: [{ kind: 'backpacker', f: 1, k: 3, j: 1 }, { kind: 'berries', f: 0, k: 0, j: 1 }, { kind: 'scientist', f: 1, k: 0, j: null }, { kind: 'backpacker', f: 0, k: 0, j: 2 }, { kind: 'berries', f: 2, k: 2, j: 0 }],
  best: [1, 0, 2, 0], chosen: [1, 0, null, null], cur: 2
};
const cases = [{ name: 'real lair, console size', input, opts: { W: 700 }, }, { name: 'same lair, narrow with edit slots', input, opts: { W: 400, H: 560, pad: 30, slots: true } }]
  .map((k) => ({ ...k, expected: c.DMX.layoutLair(k.input, k.opts) }));
fs.writeFileSync(new URL('./lair.fixture.json', import.meta.url), JSON.stringify(cases, null, 1));
console.log('wrote', cases.length, 'cases');
