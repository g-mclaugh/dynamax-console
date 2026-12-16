// node --test core/tests   (run `npm run build` first: this tests the built advisor.js the console page loads)
import test from 'node:test'; import assert from 'node:assert/strict'; import fs from 'node:fs'; import vm from 'node:vm';
const c = { window: {}, self: {} }; vm.createContext(c);
vm.runInContext(fs.readFileSync(new URL('../dist/advisor.js', import.meta.url), 'utf8') + '\nthis.DMX = DMX;', c);
const cases = JSON.parse(fs.readFileSync(new URL('./lair.fixture.json', import.meta.url), 'utf8'));
for (const k of cases) test('lair layout: ' + k.name, () => assert.deepEqual(JSON.parse(JSON.stringify(c.DMX.layoutLair(k.input, k.opts))), k.expected));
test('a crossroads is one point shared by its fights', () => {
  const L = c.DMX.layoutLair(cases[0].input, cases[0].opts);
  assert.equal(L.crosses.length, 1); assert.deepEqual(L.crosses[0].ks, [0, 1, 2]);
});
