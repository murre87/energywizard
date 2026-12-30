// Tester för EnergyWizard Premium-kort (ewapp + webdashboard):
// 1. Tre tillstånd renderas rätt (provperiod, betalande, stoppad/betalkrav)
// 2. Betalande ser inga köpknappar (ingen dubbel prenumeration)
// 3. Felväg på checkout/portal ger ärligt fel + fallback-länk (aldrig fake-success)
// 4. VIP/owner, opt-out och hus utan molnkoppling ser inget kort
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

function makeDomEnv(fetchImpl) {
  const opened = [];
  const handlers = {};
  const makeEl = () => ({
    innerHTML: '',
    textContent: '',
    disabled: false,
    hidden: false,
    style: { setProperty() {} },
    classList: { add() {}, remove() {}, toggle() {} },
    dataset: {},
    setAttribute() {},
    removeAttribute() {},
    addEventListener() {},
    querySelectorAll: () => [],
    querySelector: () => null,
    remove() {},
  });
  const ctx = vm.createContext({
    console,
    Date,
    Intl,
    Math,
    JSON,
    URLSearchParams,
    encodeURIComponent,
    opened,
    _handlers: handlers,
    fetch: fetchImpl,
    window: null,
    location: { href: 'https://ew.local/home', search: '', assign(u) { opened.push(u); } },
    open(u) { opened.push(u); return {}; },
    localStorage: { _m: {}, getItem(k) { return k in this._m ? this._m[k] : null; }, setItem(k, v) { this._m[k] = String(v); }, removeItem(k) { delete this._m[k]; } },
    sessionStorage: { _m: {}, getItem(k) { return k in this._m ? this._m[k] : null; }, setItem(k, v) { this._m[k] = String(v); } },
    navigator: { userAgent: 'Mozilla/5.0 Chrome/131 Mobile' },
    innerWidth: 390,
    innerHeight: 844,
    history: { replaceState() {} },
    addEventListener() {},
    matchMedia: () => ({ matches: false }),
    setTimeout: () => 0,
    clearTimeout() {},
    setInterval: () => 0,
    clearInterval() {},
    document: {
      documentElement: makeEl(),
      body: makeEl(),
      hidden: false,
      querySelector: () => makeEl(),
      querySelectorAll: () => [],
      getElementById: () => makeEl(),
      addEventListener: (t, fn) => { (handlers[t] = handlers[t] || []).push(fn); },
      createElement: () => makeEl(),
    },
  });
  ctx.window = ctx;
  return ctx;
}

function loadApp(relPath, fetchImpl) {
  const ctx = makeDomEnv(fetchImpl);
  let src = fs.readFileSync(relPath, 'utf8');
  src = src.replace(/\nstart\(\);\s*$/, '');
  vm.runInContext(src, ctx);
  return ctx;
}

async function runSuite(relPath) {
  let lastFetch = null;
  let fetchMode = 'ok';
  const fetchMock = async (url, opts) => {
    if (String(url).includes('api/planner/')) {
      lastFetch = { url, opts };
    }
    if (fetchMode === 'fail') {
      return { ok: false, status: 502, json: async () => ({ error: 'Stripe nere' }) };
    }
    if (String(url).includes('checkout')) {
      return { ok: true, status: 200, json: async () => ({ ok: true, url: 'https://checkout.stripe.com/c/pay/cs_test_123' }) };
    }
    if (String(url).includes('portal')) {
      return { ok: true, status: 200, json: async () => ({ url: 'https://billing.stripe.com/p/session/bps_test_123' }) };
    }
    return { ok: true, status: 200, json: async () => ({}) };
  };

  const ctx = loadApp(relPath, fetchMock);
  const render = (p) => vm.runInContext(`premiumSalesHtml(${JSON.stringify(p)}, 450, {days: 45, steering_monthly_estimated_kr: 180})`, ctx);
  const renderTop = (p) => vm.runInContext(`premiumTopReminderHtml(${JSON.stringify(p)})`, ctx);

  // 1. Provperiod
  const trialHtml = render({
    state: 'working',
    trial_state: 'active',
    trial_days_left: 14,
    trial_until: '2027-01-13T12:00:00Z',
    paying: false,
    entitled: false,
    opt_out: false,
    house_hash: 'aabbccdd11223344',
    email: 'test@example.com',
  });
  assert.ok(trialHtml.includes('data-premium-state="trial"'), `${relPath}: trial state attr`);
  assert.ok(trialHtml.includes('14') && trialHtml.includes('dagar kvar'), `${relPath}: trial days left`);
  assert.ok(trialHtml.includes('49 kr/mån') && trialHtml.includes('399 kr/år'), `${relPath}: trial buy buttons`);
  assert.ok(trialHtml.includes('data-premium-buy="monthly"') && trialHtml.includes('data-premium-buy="yearly"'), `${relPath}: buy attrs`);
  assert.ok(!trialHtml.includes('data-premium-portal-btn'), `${relPath}: trial has no portal btn`);

  // 2. Betalande: plan + periodslut + Hantera prenumeration, INGA köpknappar
  const payingHtml = render({
    state: 'working',
    paying: true,
    billing_plan: 'yearly',
    current_period_end: '2027-12-30T00:00:00Z',
    trial_state: null,
    trial_until: null,
    entitled: false,
    opt_out: false,
    house_hash: 'aabbccdd11223344',
    email: 'test@example.com',
  });
  assert.ok(payingHtml.includes('data-premium-state="paying"'), `${relPath}: paying state attr`);
  assert.ok(payingHtml.includes('Aktivt') && payingHtml.includes('399 kr/år'), `${relPath}: yearly plan label`);
  assert.ok(payingHtml.includes('Nästa betalning') && payingHtml.includes('2027'), `${relPath}: period end shown`);
  assert.ok(payingHtml.includes('Hantera prenumeration') && payingHtml.includes('data-premium-portal-btn'), `${relPath}: manage button`);
  assert.ok(!payingHtml.includes('data-premium-buy'), `${relPath}: paying has NO buy buttons`);
  assert.ok(!payingHtml.includes('buy.stripe.com'), `${relPath}: paying has NO payment links`);
  assert.equal(renderTop({
    state: 'working', paying: true, billing_plan: 'monthly', trial_state: 'warn', entitled: false, opt_out: false,
  }), '', `${relPath}: paying sees NO top reminder`);

  // 3. Stoppad / betalkrav
  const pausedHtml = render({
    state: 'payment_required',
    trial_state: 'ended',
    trial_days_left: 0,
    trial_until: '2026-12-28T00:00:00Z',
    paying: false,
    entitled: false,
    opt_out: false,
    house_hash: 'aabbccdd11223344',
  });
  assert.ok(pausedHtml.includes('data-premium-state="paused"'), `${relPath}: paused state attr`);
  assert.ok(pausedHtml.includes('Molnstyrningen är pausad till skuggläge'), `${relPath}: paused shadow text`);
  assert.ok(pausedHtml.includes('49 kr/mån') && pausedHtml.includes('399 kr/år'), `${relPath}: paused buy buttons`);

  // 4. VIP / owner / opt-out / hus utan molnkoppling ser inget kort
  assert.equal(render({ state: 'working', trial_state: 'active', trial_days_left: 5, entitled: true, opt_out: false }), '', `${relPath}: entitled sees nothing`);
  assert.equal(render({ state: 'working', trial_state: 'active', trial_days_left: 5, entitled: false, opt_out: true }), '', `${relPath}: opt_out sees nothing`);
  assert.equal(render({ state: 'inactive', registered: false, paying: false, trial_state: null, entitled: false, opt_out: false }), '', `${relPath}: no cloud connection sees nothing`);
  assert.equal(render(null), '', `${relPath}: null planner sees nothing`);

  // 5. Klick på köpknapp -> POST api/planner/checkout -> öppnar Stripe Checkout; fel -> fallback
  const dispatchClick = async (ev) => {
    for (const fn of (ctx._handlers.click || [])) {
      await fn(ev);
    }
  };
  const makeMsgEl = () => ({ innerHTML: '', textContent: '' });
  const checkoutMsg = makeMsgEl();
  const portalMsg = makeMsgEl();
  const fakeCard = {
    querySelector: (sel) => sel === '[data-premium-checkout-msg]' ? checkoutMsg : sel === '[data-premium-portal-msg]' ? portalMsg : null,
  };
  const buyTarget = {
    dataset: {},
    style: {},
    getAttribute: (k) => k === 'data-premium-buy' ? 'yearly' : k === 'href' ? 'https://buy.stripe.com/6oU8wP85N2su25jb3t5c401?client_reference_id=aabbccdd11223344' : null,
    closest: (sel) => sel === '[data-premium-buy]' ? buyTarget : sel === '[data-premium-card]' ? fakeCard : null,
  };
  fetchMode = 'ok';
  await dispatchClick({ target: buyTarget, preventDefault() {} });
  assert.equal(lastFetch.url, 'api/planner/checkout');
  assert.equal(JSON.parse(lastFetch.opts.body).interval, 'yearly');
  assert.equal(ctx.opened.pop(), 'https://checkout.stripe.com/c/pay/cs_test_123');

  fetchMode = 'fail';
  await dispatchClick({ target: buyTarget, preventDefault() {} });
  assert.ok(checkoutMsg.innerHTML.includes('Kunde inte starta snabbkassa'), `${relPath}: checkout error shown`);
  assert.ok(checkoutMsg.innerHTML.includes('client_reference_id=aabbccdd11223344'), `${relPath}: checkout fallback keeps house_hash`);

  // 6. Klick på Hantera prenumeration -> POST api/planner/portal -> öppnar portal; fel -> fallback
  const portalTarget = {
    disabled: false,
    closest: (sel) => sel === '[data-premium-portal-btn]' ? portalTarget : sel === '[data-premium-card]' ? fakeCard : null,
  };
  fetchMode = 'ok';
  await dispatchClick({ target: portalTarget, preventDefault() {} });
  assert.equal(lastFetch.url, 'api/planner/portal');
  assert.equal(ctx.opened.pop(), 'https://billing.stripe.com/p/session/bps_test_123');

  fetchMode = 'fail';
  await dispatchClick({ target: portalTarget, preventDefault() {} });
  assert.ok(portalMsg.innerHTML.includes('Kunde inte öppna kundportalen direkt'), `${relPath}: portal error shown`);
  assert.ok(portalMsg.innerHTML.includes('https://billing.stripe.com/p/login'), `${relPath}: portal fallback shown`);
}

(async () => {
  await runSuite('ewapp/static/app.js');
  await runSuite('webdashboard/static/app.js');
  console.log('premium_stripe_sessions ok');
})();
