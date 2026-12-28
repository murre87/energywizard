// Kortval (Emil 2026-12-28): dölj/visa, ordning, flytta till annan skärm,
// sparas per roll+användare, återställ, gäst kan inte ändra, varningar
// kan flyttas men aldrig döljas, standard = dagens ordning.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');

function makeCtx(store) {
  const element = () => ({ innerHTML: '', hidden: true, style: { setProperty() {} },
    classList: { add() {}, remove() {}, toggle() {} }, dataset: {},
    setAttribute() {}, removeAttribute() {}, addEventListener() {},
    querySelectorAll: () => [], querySelector: () => null, remove() {} });
  const app = element(), tabs = element(), sheet = element();
  const ctx = vm.createContext({ console,
    document: { documentElement: element(), body: element(), hidden: false,
      querySelector: s => s === '#app' ? app : s === '#tabs' ? tabs : s === '#sheet' ? sheet : null,
      getElementById: () => null, addEventListener() {}, createElement: () => element() },
    localStorage: { getItem: k => (k in store ? store[k] : null),
      setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; } },
    navigator: { userAgent: 'Mozilla/5.0 Chrome/131 Mobile' }, location: { search: '' },
    URLSearchParams, innerWidth: 390, innerHeight: 844,
    history: { replaceState() {} }, addEventListener() {},
    matchMedia: () => ({ matches: false }), setTimeout: () => 0, clearTimeout() {},
    setInterval: () => 0, clearInterval() {},
    fetch: async () => ({ status: 200, ok: true, json: async () => ({}) }) });
  ctx.window = ctx;
  vm.runInContext(fs.readFileSync('ewapp/static/app.js', 'utf8').replace(/\nstart\(\);\s*$/, ''), ctx);
  vm.runInContext(`
    ROLE = "owner"; VIEWAS = ""; ME = "owner"; page = "hem";
    S = { ok: true, health: [], currency_symbol: "kr", cars: [
      { key: "nissan", name: "Nissan", soc: 99, home: true, plugged: true, charging: false, power_kw: 0 },
      { key: "tesla", name: "Tesla", soc: 83, home: true, plugged: true, charging: false, power_kw: 0 }] };
    EN = { solar: { w: 76 }, grid: { net_w: 3500, spot_price: 0.31, total_purchase_price: 0.93 },
      house: { inside: 21, target: 21, water: 60 }, alerts: [{ level: "warn", device: "Spabad", title: "Fel", text: "Text", hint: "Hint" }] };
    FL = null; PL = null; SV = null; NEWS = { status: "confirmed" }; GR = { weather: "Molnigt 4°", line: "" };
  `, ctx);
  return ctx;
}
const run = (ctx, code) => vm.runInContext(code, ctx);

const store = {};
let ctx = makeCtx(store);
// Standard: pris före mer just nu före varningar; Ändra kort-knapp finns
let hem = run(ctx, 'pageHem()');
assert.ok(hem.indexOf('Spotpris') < hem.indexOf('Mer just nu'), 'standardordning pris<mer');
assert.ok(hem.indexOf('Mer just nu') < hem.indexOf('Spabad'), 'standardordning mer<varning');
assert.match(hem, /Ändra kort/, 'Ändra kort-knapp på Hem');
// Dölj priskortet -> borta, och valet ligger i localStorage per roll+användare
run(ctx, 'saveCardPrefs({"hem-pris": {hidden: true}})');
hem = run(ctx, 'pageHem()');
assert.ok(!hem.includes('Spotpris'), 'dolt kort visas inte');
assert.ok(store['ew_cards_owner_owner'].includes('hem-pris'), 'valet sparat beständigt');
// Ladda om (ny kontext, samma storage): valet kvar
ctx = makeCtx(store);
assert.ok(!run(ctx, 'pageHem()').includes('Spotpris'), 'valet kvar efter omladdning');
// Flytta priskortet till Plan + visa igen: syns på Plan, inte på Hem
run(ctx, 'saveCardPrefs({"hem-pris": {screen: "plan", order: 0}})');
assert.ok(!run(ctx, 'pageHem()').includes('Spotpris'), 'flyttat kort borta från Hem');
run(ctx, 'PL = { headline: "Plan", items: [], note: "" }; page = "plan"');
assert.ok(run(ctx, 'pagePlan()').includes('Spotpris'), 'flyttat kort syns på Plan');
// Ordning: mer just nu först på Hem
run(ctx, 'page = "hem"; saveCardPrefs({"hem-mer": {order: -1}})');
hem = run(ctx, 'pageHem()');
assert.ok(hem.indexOf('Mer just nu') < hem.indexOf('Spotpris'), 'ordning flyttad');
// Varningar kan aldrig döljas
run(ctx, 'saveCardPrefs({"hem-varningar": {hidden: true}})');
assert.ok(run(ctx, 'pageHem()').includes('Spabad'), 'varning döljs aldrig');
// Återställ
run(ctx, 'saveCardPrefs({})');
hem = run(ctx, 'pageHem()');
assert.ok(hem.indexOf('Spotpris') < hem.indexOf('Mer just nu'), 'återställd standardordning');
// Familj har egen nyckel och rör inte ägarens; gäst kan inte ändra
run(ctx, 'saveCardPrefs({"hem-pris": {hidden: true}})');
run(ctx, 'ROLE = "family"; ME = "elin"');
assert.ok(run(ctx, 'pageHem()').includes('Spotpris'), 'familj ser sin egen layout, inte ägarens');
assert.equal(run(ctx, 'canCards()'), true, 'familj kan ändra sina egna kort');
run(ctx, 'ROLE = "guest"; ME = "guest"');
assert.equal(run(ctx, 'canCards()'), false, 'gäst kan inte ändra kort');
assert.ok(!run(ctx, 'pageHem()').includes('Ändra kort'), 'ingen Ändra kort-knapp för gäst');
// Ägarens förhandsvisning ändrar inget
run(ctx, 'ROLE = "owner"; VIEWAS = "family"; ME = "owner"');
assert.equal(run(ctx, 'canCards()'), false, 'förhandsvisning ändrar inga kort');
console.log('kortval ok');
