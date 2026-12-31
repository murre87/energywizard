// Batch 1 snabba vinster (ewapp): Hem scrollar i stället för att krympa flödet/gömma
// beslutstext, och i native-läge (Android-appen) visas varken versionstext eller
// nyhetsbrevsbanner på Hem. Uppdateringsknappen står kvar även i native.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');

function makeCtx(ua) {
  const classes = new Set();
  const pg = { innerHTML: '', dataset: {}, scrollTop: 0, scrollHeight: 1200, clientHeight: 700,
    classList: { add: (...c) => c.forEach(x => classes.add(x)),
                 remove: (...c) => c.forEach(x => classes.delete(x)),
                 toggle() {}, contains: c => classes.has(c) },
    style: { setProperty() {} }, children: [], querySelectorAll: () => [],
    getBoundingClientRect: () => ({ bottom: 700 }) };
  const element = () => ({ innerHTML: '', hidden: true, style: { setProperty() {} },
    classList: { add() {}, remove() {}, toggle() {} }, dataset: {},
    setAttribute() {}, removeAttribute() {}, addEventListener() {},
    querySelectorAll: () => [], querySelector: () => null, remove() {} });
  const app = element(), tabs = element(), sheet = element();
  const ctx = vm.createContext({ console,
    document: { documentElement: element(), body: element(), hidden: false,
      querySelector: s => s === '#app' ? app : s === '#tabs' ? tabs : s === '#sheet' ? sheet
        : s === '.page' ? pg : null,
      getElementById: () => null, addEventListener() {}, createElement: () => element() },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    navigator: { userAgent: ua }, location: { search: '' }, URLSearchParams,
    innerWidth: 400, innerHeight: 800, history: { replaceState() {} }, addEventListener() {},
    matchMedia: () => ({ matches: false }), setTimeout: () => 0, clearTimeout() {},
    setInterval: () => 0, clearInterval() {}, fetch: async () => ({ status: 200, ok: true, json: async () => ({}) }) });
  ctx.window = ctx;
  vm.runInContext(fs.readFileSync('ewapp/static/app.js', 'utf8').replace(/\nstart\(\);\s*$/, ''), ctx);
  return { ctx, classes, pg };
}
const BROWSER_UA = 'Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/131 Mobile Safari/537.36';
const NATIVE_UA = BROWSER_UA + ' EnergyWizardAndroid/0.2.0';

// --- native: versionsrad alltid synlig (Emil 2026-12-31), ingen nyhetsbanner, data-native satt ---
let { ctx } = makeCtx(NATIVE_UA);
assert.equal(vm.runInContext('document.documentElement.dataset.native', ctx), '1');
vm.runInContext('S = { version: "1.2.3" }; UPD = null; NEWS = { status: "none" }; ROLE = "owner"; VIEWAS = "";', ctx);
assert.match(vm.runInContext('verBadge()', ctx), /Du kör<\/span> v1\.2\.3/, 'native: versionsraden syns alltid');
assert.equal(vm.runInContext('newsLine()', ctx), '', 'native: ingen nyhetsbrevsbanner på Hem');
vm.runInContext('UPD = { status: { outdated: true, latest: "1.2.4", running: "1.2.3" } };', ctx);
assert.match(vm.runInContext('verBadge()', ctx), /senaste<\/span> v1\.2\.4/, 'native: kör + senaste i raden');
assert.match(vm.runInContext('verBadge()', ctx), /tryck för att uppdatera/, 'native: raden är tryckbar');
assert.equal(vm.runInContext('typeof window.__ewOpenHouseSettings', ctx), 'function',
  'native-menyn kan öppna husinställningarna');

// --- webbläsare: oförändrat ---
({ ctx } = makeCtx(BROWSER_UA));
assert.equal(vm.runInContext('document.documentElement.dataset.native', ctx), undefined);
vm.runInContext('S = { version: "1.2.3" }; UPD = null; NEWS = { status: "none" }; ROLE = "owner"; VIEWAS = "";', ctx);
assert.match(vm.runInContext('verBadge()', ctx), /Du kör<\/span> v1\.2\.3/, 'webbläsare: versionsraden syns på Hem');
assert.match(vm.runInContext('versionFooter()', ctx), /Du kör<\/span> v1\.2\.3/, 'versionsraden står i Inställningar');
assert.match(vm.runInContext('newsLine()', ctx), /Anmäl/);

// --- fit(): nya stilen (mock exakt) scrollar på alla skärmar; klassisk Plan scrollar också (planklockan kollapsade i t5) ---
let r = makeCtx(BROWSER_UA);
vm.runInContext('page = "hem"; fit();', r.ctx);
assert.ok(r.classes.has('tscroll'), 'Hem: scrollar vid overflow');
for (const t of ['t1', 't2', 't3', 't4', 't5']) assert.ok(!r.classes.has(t), `Hem: ingen ${t} (flöde/beslut krymps inte)`);
for (const name of ['bil', 'hus']) {
  r = makeCtx(BROWSER_UA);
  vm.runInContext(`page = "${name}"; fit();`, r.ctx);
  assert.ok(r.classes.has('tscroll'), `${name}: scrollar vid overflow`);
  for (const t of ['t1', 't2', 't3', 't4', 't5']) assert.ok(!r.classes.has(t), `${name}: ingen ${t} (#774)`);
}
r = makeCtx(BROWSER_UA);
vm.runInContext('page = "plan"; fit();', r.ctx);
assert.ok(r.classes.has('tscroll') && !r.classes.has('t1'), 'Plan (ny stil): scrollar, gömmer inget');
r = makeCtx(BROWSER_UA);
vm.runInContext('LS.get = (k, d) => k === "ew_style" ? "classic" : d; page = "plan"; fit();', r.ctx);
assert.ok(r.classes.has('tscroll') && !r.classes.has('t1'), 'Plan (klassisk): scrollar, planklockan krymps inte');

// --- Planlistan: "imorgon" sägs en gång (rubriken), inte på varje rad ---
r = makeCtx(BROWSER_UA);
vm.runInContext(`PL = { headline: "Härnäst imorgon 02:00–05:00: Tesla laddar.", headline_parts: ["Härnäst ", "imorgon 02:00–05:00", ": ", "Tesla laddar", "."],
  note: "", items: [
    { active: false, when: "imorgon 02:00–05:00", title: "Tesla laddar", detail: "" },
    { active: false, when: "imorgon 05:00–07:00", title: "Varmvatten", detail: "" }] };`, r.ctx);
const planHtml = vm.runInContext('planListCard()', r.ctx);
assert.equal((planHtml.match(/imorgon/g) || []).length, 1, 'imorgon står bara i rubriken, inte dubbelt på raderna');
assert.match(planHtml, /02:00–05:00/, 'tiderna står kvar utan upprepad dag');

// En ensam bil ska rita Bil-fliken. compact(undefined) kastade och lämnade fliken tom.
r = makeCtx(BROWSER_UA);
vm.runInContext(`ROLE = "owner"; VIEWAS = ""; EC = null; LS.set("ew_primary", "bilen");
  S = { ok: true, health: [], currency_symbol: "kr", price: { now: 1.2, level: "dyrt", hours: [] },
    cars: [{ key: "bilen", name: "Bil", soc: 42, home: true, plugged: true, charging: false,
      mode: "manual", amps: 10, phases: 1, default_phases: 1, access: { locked: false },
      climate_on: false, solar: {}, facts: [] }] };`, r.ctx);
const one = vm.runInContext('pageBil()', r.ctx);
assert.match(one, /Resplan/, 'en bil: Resplan finns');
assert.match(one, /data-a="auto"/, 'en bil: Auto finns');
assert.match(one, /data-a="access"/, 'en bil: Lås finns');
vm.runInContext(`S.cars.push({ key: "tva", name: "Andra", soc: 10, home: true, plugged: false, charging: false,
  mode: "auto", amps: 6, phases: 1, default_phases: 1, climate_on: false, solar: {}, facts: [] });`, r.ctx);
const two = vm.runInContext('pageBil()', r.ctx);
assert.match(two, /Andra/, 'två bilar: den andra ritas');

console.log('ewapp batch 1 passed');

// --- Bilvalet i sidhuvudet bredvid "Bil" (Emil 2026-12-29, gul markering) ---
const _css = fs.readFileSync('ewapp/static/style.css', 'utf8');
assert.match(_css, /\.top > \.carseg \{ flex:1 1 auto;/,
  'bilval: carseg i sidhuvudet bredvid titeln');
assert.match(_css, /\.page > \.carseg \{ position:sticky; top:0; z-index:6;/,
  'bilval: klassisk stil behåller sticky i sidan');
assert.match(_css, /\.page > \.planseg \{ position:sticky; top:0; z-index:6;/,
  'plan: flikarna fast överst');
const _app = fs.readFileSync('ewapp/static/app.js', 'utf8');
assert.match(_app, /const topSeg = page === "bil" && !CL\(\) \? carSegHtml\(\) : "";/,
  'bilval: render lägger carseg i sidhuvudet på Bil-sidan');
assert.ok(!two.includes('class="seg carseg"'),
  'bilval: ingen dubbel väljare i sidkroppen (mjuk/platt)');
assert.match(vm.runInContext('carSegHtml()', r.ctx), /data-a="swap"/,
  'bilval: carSegHtml ger byt-knappar');
