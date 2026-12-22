// Laddtid ewapp (2026-12-22): Hem visas efter state+energy+plan+flow utan att
// vänta på savings/lights/planclock, state hämtas en gång vid kallstart, och
// cachad data visas direkt (markerad) medan färsk hämtas.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');

function makeCtx({ store, fetchImpl }) {
  const element = () => ({ innerHTML: '', hidden: true, style: { setProperty() {} },
    classList: { add() {}, remove() {}, toggle() {} }, dataset: {},
    setAttribute() {}, removeAttribute() {}, addEventListener() {},
    querySelectorAll: () => [], querySelector: () => null, remove() {} });
  const app = element(), tabs = element(), sheet = element(), retry = element();
  const body = element(); body.insertBefore = () => {};
  const ctx = vm.createContext({ console,
    document: { documentElement: element(), body, hidden: false,
      querySelector: s => s === '#app' ? app : s === '#tabs' ? tabs : s === '#sheet' ? sheet
        : s === '#offretry' ? retry : null,
      getElementById: id => app.innerHTML.includes(`id="${id}"`) ? element() : null,
      addEventListener() {}, createElement: () => element() },
    localStorage: { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; } },
    navigator: { userAgent: 'Mozilla/5.0' }, location: { search: '', hash: '' }, URLSearchParams,
    innerWidth: 400, innerHeight: 800, history: { replaceState() {} }, addEventListener() {},
    matchMedia: () => ({ matches: false }), setTimeout: () => 0, clearTimeout() {},
    setInterval: () => 0, clearInterval() {}, fetch: fetchImpl });
  ctx.window = ctx;
  ctx.I18N = { lang: 'sv', tr: s => s };
  vm.runInContext(fs.readFileSync('ewapp/static/app.js', 'utf8').replace(/\nstart\(\);\s*$/, ''), ctx);
  return { ctx, app };
}
const ok = body => ({ status: 200, ok: true, json: async () => body });
const EN = { solar: { w: 0 }, grid: { net_w: 500, price: 1 }, alerts: [], house: { inside: 21 }, today_kwh: 3, now: [] };
const S = { ok: true, role: 'owner', user: 'owner', cars: [], health: [] };
const tick = () => new Promise(r => setImmediate(r));

(async () => {
  // --- Hem blockeras inte av savings; state en gång ---
  const calls = [];
  let resolveSavings;
  const savingsPromise = new Promise(r => { resolveSavings = r; });
  const fetchImpl = async (url) => {
    calls.push(url);
    if (url === 'api/state') return ok(S);
    if (url === 'api/energy') return ok(EN);
    if (url === 'api/plan') return ok({ items: [], headline: 'Plan' });
    if (url === 'api/flow') return ok({ ok: false });
    if (url === 'api/savings') return savingsPromise.then(() => ok({ ok: true, periods: { week: { saved_kr: 10, pct: 5, days: 7 } }, money: {}, benefit: null }));
    if (url === 'api/lights') return ok({ configured: false, buttons: [] });
    if (url === 'api/planclock') return ok({ slots: [] });
    if (url.startsWith('api/greeting')) return ok({ hello: 'Hej!', weather: '', line: '' });
    return ok({});
  };
  let r = makeCtx({ store: { ew_page: 'hem' }, fetchImpl });
  await Promise.race([vm.runInContext('load()', r.ctx),
    new Promise((_, rej) => setTimeout(() => rej(new Error('load väntade på savings')), 2000))]);
  assert.equal(calls.filter(u => u === 'api/state').length, 1, 'state hämtas en gång vid kallstart');
  assert.ok(calls.includes('api/savings'), 'savings hämtas (i bakgrunden)');
  assert.match(r.app.innerHTML, /Inne/, 'Hem renderad innan savings svarat');
  assert.doesNotMatch(r.app.innerHTML, /Sparat mot/, 'besparingskortet ännu tomt');
  resolveSavings();
  await tick(); await tick();
  assert.match(r.app.innerHTML, /Sparat mot/, 'besparingskortet fylls efteråt');

  // --- Cachad kallstart: visas direkt markerad, ersätts av färsk ---
  const cache = JSON.stringify({ t: Date.now() - 3600000, ROLE: 'owner', ME: 'owner', S, EN, GR: null });
  let resolveState;
  const statePromise = new Promise(res => { resolveState = res; });
  const fetch2 = async (url) => {
    if (url === 'api/state') return statePromise.then(() => ok(S));
    if (url === 'api/energy') return ok(EN);
    if (url === 'api/plan') return ok({ items: [], headline: 'Plan' });
    if (url === 'api/flow') return ok({ ok: false });
    if (url.startsWith('api/greeting')) return ok({ hello: 'Hej!', weather: '', line: '' });
    return ok({});
  };
  r = makeCtx({ store: { ew_page: 'hem', ew_last_state: cache }, fetchImpl: fetch2 });
  vm.runInContext('start()', r.ctx);
  assert.match(r.app.innerHTML, /Laddar…/, 'cachad vy markerad som laddande');
  assert.match(r.app.innerHTML, /visar senast kända data/, 'cachad vy ärligt markerad');
  assert.match(r.app.innerHTML, /Inne/, 'cachad Hem-data visas direkt');
  assert.doesNotMatch(r.app.innerHTML, /Ingen kontakt med servern/, 'inte offline-lögn medan färsk hämtas');
  resolveState();
  await tick(); await tick(); await tick();
  assert.equal(vm.runInContext('CACHED', r.ctx), false, 'cache ersatt av färsk data');
  assert.doesNotMatch(r.app.innerHTML, /visar senast kända data/, 'markeringen borta efter färsk data');

  // --- Savings-fel behåller gamla kortet (ingen fake-success) ---
  r = makeCtx({ store: { ew_page: 'hem' }, fetchImpl: async () => ({ status: 500, ok: false, json: async () => ({ detail: 'fel' }) }) });
  vm.runInContext('SV = { ok: true, periods: { week: { saved_kr: 7 } } }; svAt = 0; loadSavings()', r.ctx);
  await tick(); await tick();
  assert.equal(vm.runInContext('SV.periods.week.saved_kr', r.ctx), 7, 'gammalt värde kvar vid fel');

  console.log('ewapp laddtid ok');
})().catch(e => { console.error(e); process.exit(1); });
