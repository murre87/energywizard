// Batch 3 punkt 3/12/16/17: beteende för esc, setup-skydd, toggle-
// återställning och mätareditorns fail-closed, kört utan webbläsare.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('webdashboard/static/app.js', 'utf8');
function slice(from, to) {
  const a = source.indexOf(from), b = source.indexOf(to, a);
  assert.ok(a >= 0 && b > a, from);
  return source.slice(a, b);
}

let setupDisplay = '';
const context = vm.createContext({
  document: {
    addEventListener() {},
    getElementById: (id) => (id === 'setupform' ? { style: { display: setupDisplay } } : null),
  },
  window: {},
  console,
});
vm.runInContext(
  slice('function esc(s)', 'let _toastT') +
  slice('function setupVisible()', 'function showLogin()') +
  slice('function toggleAction', 'async function postAction') +
  'var _meter = { entities: [], entitiesError: "", originalMain: "sensor.main" };\n' +
  slice('function meterVerdict', 'function paintMeterWarning'),
  context);

// Punkt 12: esc neutraliserar markup och attribututbrott.
assert.equal(context.esc('<img src=x onerror="1">'),
  '&lt;img src=x onerror=&quot;1&quot;&gt;');
assert.equal(context.esc("a'b&c"), 'a&#39;b&amp;c');

// Punkt 3: setupformuläret synligt => 401 får inte kasta till login.
setupDisplay = '';
assert.equal(context.setupVisible(), true);
setupDisplay = 'none';
assert.equal(context.setupVisible(), false);

// Punkt 17: avvisad toggle återställs, godkänd står kvar.
(async () => {
  const el = { checked: true };
  await context.toggleAction(el, () => Promise.reject(new Error('nej')));
  assert.equal(el.checked, false);
  const el2 = { checked: true };
  await context.toggleAction(el2, () => Promise.resolve());
  assert.equal(el2.checked, true);

  // Punkt 16: API-fel + ny huvudmätare stoppas; oförändrad går.
  context._meter.entitiesError = 'HA nere';
  const changed = { main: { entities: ['sensor.annan'] }, pump: { entities: [] } };
  assert.match(context.meterChoiceProblem(changed), /Stopp/);
  const same = { main: { entities: ['sensor.main'] }, pump: { entities: [] } };
  assert.equal(context.meterChoiceProblem(same), '');
  const pumpSame = { main: { entities: ['sensor.main'] }, pump: { entities: ['sensor.main'] } };
  assert.match(context.meterChoiceProblem(pumpSame), /Stopp/);
  console.log('batch3 cjs ok');
})().catch((e) => { console.error(e); process.exit(1); });
