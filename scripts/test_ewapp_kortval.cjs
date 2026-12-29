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
  const handlers = {};
  const ctx = vm.createContext({ console, _handlers: handlers, _app: app,
    sessionStorage: { _m: {}, getItem(k) { return k in this._m ? this._m[k] : null; },
      setItem(k, v) { this._m[k] = String(v); } },
    document: { documentElement: element(), body: element(), hidden: false,
      querySelector: s => s === '#app' ? app : s === '#tabs' ? tabs : s === '#sheet' ? sheet : null,
      querySelectorAll: () => [],
      getElementById: () => null,
      addEventListener: (t, fn) => { (handlers[t] = handlers[t] || []).push(fn); },
      createElement: () => element() },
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
// Plan-flikarna: Planen och Laddschema ska visa OLIKA innehåll
// (Emil 2026-12-29: knapparna såg identiska ut).
run(ctx, 'ROLE = "owner"; VIEWAS = ""; ME = "owner"; page = "plan"; saveCardPrefs({})');
run(ctx, `PL = { headline: "Just nu: Värmen sänks", items: [], note: "", planner_cloud: null };
  SCH = { nissan: Array.from({length: 7}, () => ({ enabled: true, time: "07:00", soc: 80 })) };
  CLIM = {}; schCar = "nissan"; planView = "plan"`);
let planHtml = run(ctx, 'pagePlan()');
assert.ok(planHtml.includes('seg planseg'), 'Plan-flikarna har sticky-klass');
assert.ok(planHtml.includes('Just nu: Värmen sänks'), 'Planen visar plankorten');
assert.ok(!planHtml.includes('Klar till vald tid'), 'Planen visar inte laddschemat');
run(ctx, 'planView = "schema"');
let schemaHtml = run(ctx, 'pagePlan()');
assert.ok(schemaHtml.includes('Klar till vald tid'), 'Laddschema visar schemat');
assert.ok(schemaHtml.includes('Mån') && schemaHtml.includes('07:00'), 'Laddschema visar dagar och tider');
assert.ok(!schemaHtml.includes('Just nu: Värmen sänks'), 'Laddschema visar inte plankorten');
assert.ok(!schemaHtml.includes('Ändra kort'), 'ingen kortredigering i Laddschema-fliken');
// Dolt/flyttat gammalt plan-schema-kort får inte bryta fliken
run(ctx, 'saveCardPrefs({"plan-schema": {hidden: true, screen: "bil"}})');
assert.ok(run(ctx, 'pagePlan()').includes('Klar till vald tid'), 'Laddschema syns trots gammalt kortval');

// Premium-toppbanner (Emil 2026-12-29): hus utan e-post nås aldrig av
// mejlet och premiumkortet går att gömma -- i varningsfönstret ligger
// bannern överst på Hem oavsett kortval, med e-postfält + betalknappar.
run(ctx, 'ROLE = "owner"; VIEWAS = ""; ME = "owner"; page = "hem"; saveCardPrefs({"hem-premium": {hidden: true}})');
run(ctx, `PL = { headline: "Plan", items: [], note: "", planner_cloud: {
  state: "working", trial_state: "warn", trial_days_left: 1,
  trial_until: "2026-12-30T15:18:00", email: null, entitled: false,
  opt_out: false, house_hash: "aabbccdd11223344" } }`);
hem = run(ctx, 'pageHem()');
assert.ok(hem.includes('data-premium-top'), 'toppbanner i varningsfönstret');
assert.ok(hem.indexOf('data-premium-top') < hem.indexOf('Spotpris'), 'bannern överst på Hem');
assert.ok(hem.includes('Premium upphör snart'), 'bannern säger vad som händer');
assert.ok(hem.includes('data-premium-email-input'), 'e-postfält direkt i bannern utan e-post');
assert.ok(hem.includes('client_reference_id=aabbccdd11223344'), 'betalknapparna bär hus-id');
assert.equal((hem.match(/Vänlig påminnelse/g) || []).length, 0, 'ingen dubbel daglig påminnelse på Hem');
// Stängd för dagen -> borta; aktiv gratisperiod -> ingen banner alls
run(ctx, `localStorage.setItem("ew_premium_remind_dismissed", new Date().toISOString().slice(0, 10))`);
assert.ok(!run(ctx, 'pageHem()').includes('data-premium-top'), 'stängd för dagen visas inte');
run(ctx, 'localStorage.removeItem("ew_premium_remind_dismissed")');
run(ctx, 'PL.planner_cloud.trial_state = "active"; PL.planner_cloud.trial_days_left = 20');
assert.ok(!run(ctx, 'pageHem()').includes('data-premium-top'), 'ingen banner under hela gratisperioden');
// Slut -> skuggläge-banner; entitled/opt-out -> aldrig
run(ctx, 'PL.planner_cloud.trial_state = "ended"; PL.planner_cloud.trial_days_left = 0; PL.planner_cloud.state = "payment_required"');
assert.ok(run(ctx, 'pageHem()').includes('Huset är i skuggläge'), 'banner när perioden är slut');
run(ctx, 'PL.planner_cloud.entitled = true');
assert.ok(!run(ctx, 'pageHem()').includes('data-premium-top'), 'entitled ser aldrig bannern');
run(ctx, 'PL.planner_cloud.entitled = false; PL.planner_cloud.opt_out = true');
assert.ok(!run(ctx, 'pageHem()').includes('data-premium-top'), 'opt-out ser aldrig bannern');
run(ctx, 'PL = null; saveCardPrefs({})');

// Plan-knapparna via riktigt klick (Emils video 2026-12-29 18:08):
// tryck på Laddschema ska byta innehållet direkt, inte bara markeringen.
run(ctx, 'ROLE = "owner"; VIEWAS = ""; ME = "owner"; page = "plan"; saveCardPrefs({})');
run(ctx, `PL = { headline: "Just nu: Värmen sänks", items: [], note: "", planner_cloud: null };
  SCH = { nissan: Array.from({length: 7}, () => ({ enabled: true, time: "07:00", soc: 80 })) };
  CLIM = {}; schCar = "nissan"; planView = "plan"`);
run(ctx, 'load = async () => {}; render()');
assert.ok(ctx._app.innerHTML.includes('Just nu: Värmen sänks'), 'Planen visas före tryck');
const clickBtn = (a, v) => {
  const btn = { dataset: { a, v }, disabled: false };
  const ev = { target: { closest: sel => sel === '[data-a]' ? btn : null } };
  for (const fn of (ctx._handlers.click || [])) fn(ev);
};
clickBtn('planview', 'schema');
assert.equal(run(ctx, 'planView'), 'schema', 'tryck sätter planView=schema');
assert.ok(ctx._app.innerHTML.includes('Klar till vald tid'), 'tryck på Laddschema visar schemat direkt');
assert.ok(!ctx._app.innerHTML.includes('Just nu: Värmen sänks'), 'plankorten borta efter tryck på Laddschema');
clickBtn('planview', 'plan');
assert.ok(ctx._app.innerHTML.includes('Just nu: Värmen sänks'), 'tryck på Planen visar plankorten igen');
assert.ok(!ctx._app.innerHTML.includes('Klar till vald tid'), 'schemat borta efter tryck på Planen');

// Gammal cachad kod ska upptäckas: körande version (?v= på app.js) jämförs
// med serverns, inte bara med förra serverversionen (video 2026-12-29).
assert.equal(run(ctx, 'ewRunningVersion()'), null, 'utan ?v= är körande version okänd');
run(ctx, `document.querySelector = s => s.includes('app.js?v=')
  ? { getAttribute: () => 'app.js?v=abc123' } : null`);
assert.equal(run(ctx, 'ewRunningVersion()'), 'abc123', 'körande version läses ur app.js-URL:en');
console.log('kortval ok');
