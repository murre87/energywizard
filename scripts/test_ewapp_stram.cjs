// Stilen Stram (stram.js): enda stilen (Emil 2027-01-02), ritar egna skärmar, samma kort-id och behörigheter som app.js.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const posted = [];
function makeCtx(store, withStram = true) {
  const element = () => ({ innerHTML: '', hidden: true, style: { setProperty() {} }, classList: { add() {}, remove() {}, toggle() {} }, dataset: {},
    _a: {}, setAttribute(k, v) { this._a[k] = v; }, removeAttribute(k) { delete this._a[k]; }, hasAttribute(k) { return k in this._a; }, addEventListener() {},
    querySelectorAll: () => [], querySelector: () => null, remove() {} });
  const app = element(), tabs = element(), sheet = element();
  const ctx = vm.createContext({ console, sessionStorage: { getItem: () => null, setItem() {} },
    document: { documentElement: element(), body: element(), hidden: false, querySelector: (s) => s === '#app' ? app : s === '#tabs' ? tabs : s === '#sheet' ? sheet : s === '#toast' ? element() : null,
      querySelectorAll: () => [], getElementById: () => null, addEventListener() {}, createElement: () => element() },
    localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
    navigator: { userAgent: 'Mozilla/5.0 Chrome/131 Mobile' }, location: { search: '' }, URLSearchParams, innerWidth: 390, innerHeight: 844,
    history: { replaceState() {}, pushState() {} }, addEventListener() {}, matchMedia: () => ({ matches: false }), setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
    fetch: async (u, o) => { if (o && o.method === 'POST') posted.push(String(u)); return { status: 200, ok: true, json: async () => ({}) }; }, _app: app, _tabs: tabs, _sheet: sheet });
  ctx.window = ctx;
  if (withStram) vm.runInContext(fs.readFileSync('ewapp/static/stram.js', 'utf8'), ctx);
  vm.runInContext(fs.readFileSync('ewapp/static/app.js', 'utf8').replace(/\nstart\(\);\s*$/, ''), ctx);
  vm.runInContext(`
    ROLE = "owner"; VIEWAS = ""; ME = "owner"; page = "hem";
    S = { ok: true, health: [], currency_symbol: "kr", cars: [
      { key: "a", name: "Nissan Leaf", soc: 54, home: true, plugged: true, charging: false, power_kw: 0, mode: "auto", has_climate: true, limit_note: "Laddtaket i bilen är 80 %" },
      { key: "b", name: "Tesla Model Y", soc: 83, home: false, plugged: false, charging: false, power_kw: 0, mode: "auto" }] };
    EN = { now: [{ icon: "🌡️", label: "Värmepumpen", text: "Håller normal värme" }], solar: { w: 76 }, grid: { net_w: 3500, spot_price: 0.31, total_purchase_price: 0.93 }, house: {}, battery: null,
      alerts: [{ level: "warn", device: "Spabad", title: "Fel", text: "Text", hint: "Hint" }] };
    H = { has_spa: false, away: false, heat: { inside: 21, target: 21, outside: 1, mode: "auto" }, water: { temp: 52, mode: "auto" }, spa: {}, power: { total_w: 900 } };
    PL = { items: [{ title: "Sänker värmen", detail: "", when: "imorgon 17:00–20:00" }], planner_cloud: { state: "working", entitled: true, opt_out: false, shadow_house: false } };
    FL = null; SV = null; HX = null; NEWS = { status: "confirmed" }; GR = { hello: "Hej!", weather: "", line: "" };
  `, ctx);
  return ctx;
}
const run = (c, s) => vm.runInContext(s, c);

// Stram gäller för alla oavsett gammalt sparat stilval; utan stram.js faller appen ärligt tillbaka.
assert.equal(run(makeCtx({}), 'STRAM()'), true);
assert.equal(run(makeCtx({ ew_style: 'classic' }), 'STRAM()'), true);
assert.equal(run(makeCtx({}, false), 'STRAM()'), false);

let c = makeCtx({ ew_page: 'hem' });
assert.equal(run(c, 'STRAM()'), true);
run(c, 'page = "hem"; render()');
let html = c._app.innerHTML;
assert.match(html, /Inställningar<\/span>/, 'Inställningar står i klartext');
assert.ok(html.includes('Spabad'), 'varningen syns');
assert.ok(!c._tabs.innerHTML.includes('data-v="nyheter"') && (c._tabs.innerHTML.match(/class="tab/g) || []).length === 5, 'fem flikar');
// Utetemperaturen på statusraden: visas när den finns, även 0°, men aldrig som påhittat eller gammalt värde
for (const [js, want] of [['GR.outdoor = -3', '-3°'], ['GR.outdoor = 0', '0°'], ['GR.outdoor = null', null], ['GR.outdoor = 5; OFFLINE = true', null]]) {
  run(c, js + '; render()'); const m = /class="ute"[^]*?<b>([^<]*)<\/b>/.exec(c._app.innerHTML);
  assert.equal(m && m[1], want, js);
}
run(c, 'OFFLINE = false; delete GR.outdoor; render()');
// Bilens laddplan berättar bara om bilen: värmens besked hör hemma på Plan. Axelsiffrorna får inte trängas när priset är jämnt.
run(c, `page = "bil"; PC = { cars: [], slots: [...Array(8)].map((_, i) => ({ t: new Date(1798880400000 + i * 3600e3).toISOString(), spot: i % 2 ? 1.92 : 1.59, price: 2.3, heat: "EXPENSIVE", ev: i === 0 ? { a: 3.6 } : {} })) };
  S.cars[0].plan_all = { blocks: [{ start: "13:00", end: "13:15" }], kwh: 3 }; render()`);
html = c._app.innerHTML;
assert.ok(html.includes('data-stch="car"') && !html.includes('sänker värmen') && html.includes('<span>laddar</span></small>'), 'bara bilen i laddplanen');
assert.ok(html.includes('>1,92<') && !html.includes('>1,59<'), 'inga trängda axelsiffror');
run(c, 'PC = null; delete S.cars[0].plan_all; page = "hem"; render()');
// Dolt kort följer med och varningar kan inte döljas
run(c, 'saveCardPrefs({ "hem-pris": { hidden: true }, "hem-varningar": { hidden: true }, "hem-korningar": { screen: "plan" } }); render()');
html = c._app.innerHTML;
assert.ok(!html.includes('Totalt pris') && html.includes('Spabad'), 'dolt pris, varning kvar');
assert.ok(html.includes('Härnäst'), 'kort bor kvar på sin skärm');
// Bil: gränstexter syns, inget husbatteri eller spabad utan sådan utrustning
run(c, 'page = "bil"; render()'); assert.ok(c._app.innerHTML.includes('Laddtaket i bilen'));
run(c, 'page = "hus"; render()'); assert.ok(!/Husbatteri|Spabad/.test(c._app.innerHTML));
// Aktiv styrning stängs aldrig av utan bekräftelse
run(c, 'EWStram.click("x-off", null, undefined, "hem")');
assert.match(c._sheet.innerHTML, /data-x="off"/); assert.ok(!posted.some((u) => u.includes('opt-out')));
// Gäst och familj kommer inte åt ägarens knappar
for (const r of ['guest', 'family']) {
  run(c, `ROLE = "${r}"`);
  for (const a of ['x-off', 'x-on', 'x-lshow', 'x-lnew']) assert.equal(run(c, `EWStram.click("${a}")`), true);
}
assert.equal(posted.length, 0, 'inget skickat');
console.log('ok');
