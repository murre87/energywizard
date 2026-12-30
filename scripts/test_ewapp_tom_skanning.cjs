// Tom skanning i ewapp (Österåker 2026-12-28): godkänn-kortet
// returnerade "" när inget hittats och inget var sparat, så huset
// såg ingenting alls i appen. Nu samma kort som webdashboarden.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const element = () => ({ innerHTML: '', style: { setProperty() {} }, classList: { add() {}, remove() {} },
  setAttribute() {}, removeAttribute() {}, addEventListener() {}, querySelectorAll: () => [] });
const app = element(), tabs = element();
const ctx = vm.createContext({ console, document: { documentElement: element(), body: element(),
  querySelector: s => s === '#app' ? app : s === '#tabs' ? tabs : null, addEventListener() {} },
  localStorage: { getItem: () => null }, navigator: {}, location: { search: '' }, URLSearchParams,
  innerWidth: 400, innerHeight: 800, history: { replaceState() {} }, addEventListener() {},
  matchMedia: () => ({ matches: false }), setTimeout() {}, clearTimeout() {}, setInterval() {} });
ctx.window = ctx;
vm.runInContext(fs.readFileSync('ewapp/static/app.js', 'utf8').replace(/\nstart\(\);\s*$/, ''), ctx);
const card = (role, approval) => vm.runInContext(
  `page = "hem"; ROLE = ${JSON.stringify(role)}; VIEWAS = ""; APPRSaved = null;` +
  `APPR = {ok: true, approval: ${JSON.stringify(approval)}}; UPD = null; approveCard();`, ctx);

// Helt tom plan: kort, inte tystnad.
const empty = card('owner', { recommended: [], uncertain: [], already_saved: [] });
assert.notEqual(empty, '');
assert.match(empty, /Vi hittade ingen utrustning än/);
assert.match(empty, /Det betyder inte att den saknas/);
assert.match(empty, /Ingen styrbar utrustning är godkänd ännu.*Öppna webdashboarden, sök i ditt hem och godkänn det som hittas\./);
assert.match(empty, /id="approverescan">Sök i mitt hem</);

// Redan sparat: befintlig titel kvar, sök-knapp tillagd som i WD.
const already = card('owner', { recommended: [], uncertain: [],
  already_saved: [{ id: 'x', kind: 'meter', name: 'Pulse' }] });
assert.match(already, /Det vi hittade är redan sparat/);
assert.match(already, /id="approverescan"/);
assert.doesNotMatch(already, /Ingen styrbar utrustning är godkänd/);

// Bara ägare ser kortet; familj/gäst får fortfarande ingenting.
assert.equal(card('family', { recommended: [], uncertain: [], already_saved: [] }), '');
assert.equal(card('guest', { recommended: [], uncertain: [], already_saved: [] }), '');

// Hittad utrustning: oförändrat godkänn-kort (regression).
const found = card('owner', { recommended: [{ id: 'y', kind: 'heat_pump', name: 'Pump' }],
  uncertain: [], already_saved: [] });
assert.match(found, /Vi hittade: värmepump/);
assert.match(found, /id="approveall"/);
assert.doesNotMatch(found, /approverescan/);
console.log('Empty-scan card, already-saved, roles and found-card regression passed');

// Guideknuff (2026-12-30): tom skanning på bevisat gammal version
// säger uppdatera först; aktuell version säger det inte.
const knuffCard = (upd) => vm.runInContext(
  `page = "hem"; ROLE = "owner"; VIEWAS = ""; APPRSaved = null;` +
  `APPR = {ok: true, approval: {recommended: [], uncertain: [], already_saved: []}};` +
  `UPD = ${JSON.stringify(upd)}; approveCard();`, ctx);
assert.match(knuffCard({status: {outdated: true, latest: "abc1234", banner_due: true}}),
  /Uppdatera först — en fix kan redan finnas/);
assert.doesNotMatch(knuffCard({status: {outdated: false, latest: "abc1234", banner_due: false}}),
  /Uppdatera först/);
assert.doesNotMatch(knuffCard(null), /Uppdatera först/);
console.log('Guideknuff vid tom skanning på gammal version passed');
