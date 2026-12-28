// Emil 2026-12-28 "Som mock exakt": hela appen = mocken (svart 3D mörkt,
// vit mjuk ljust), samma komponenter, riktig data. Låser tokenvärden,
// kortformer och att flödeslinjerna ritas bakom solida nodkort.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const css = fs.readFileSync('ewapp/static/style.css', 'utf8');
const app = fs.readFileSync('ewapp/static/app.js', 'utf8');
const flow = fs.readFileSync('smartbox/static/liveflow.js', 'utf8');

// Mockens tokenvärden, båda lägena
for (const token of ['--accent:#a78bfa', '--flowline:#8b5cf6', 'rgba(124,58,237,.58)',
  'linear-gradient(145deg,#24242f,#12121a)', '11px 13px 27px rgba(0,0,0,.8)',
  '--accent:#f97316', '--flowline:#f97316', '--bg:#eceef3',
  '10px 12px 25px #c3c7d3,-10px -10px 25px #ffffff',
  'inset 5px 6px 13px #c1c5d1,inset -5px -5px 13px #ffffff']) {
  assert.ok(css.includes(token), `mock-token saknas: ${token}`);
}
// Komponentformerna: kort 28, ratt, toggle, slider, chips, pill-nav
for (const sel of ['.dial .ticks', '.dial .knob::after', '.tgl i::after', '.slider em::after',
  '.seg button.on', '.tabs', '.tab.on', '.aktivpill', '.pricecard', '.mrow', '.kv .cell', '.rbtn']) {
  assert.ok(css.includes(sel), `komponent saknas i CSS: ${sel}`);
}
// Struktur i appen: priskort, mer just nu, ratt, premium eget kort
for (const fn of ['function priceCard()', 'function merJustNu()', 'function dialCard(h)',
  'function premiumCard()', 'mock: !CL()']) {
  assert.ok(app.includes(fn), `struktur saknas: ${fn}`);
}
// Flödet: solida nodkort, linjer före korten (aldrig över text), hubb med accentring
const ctx = vm.createContext({ console, window: {}, matchMedia: () => ({ matches: false }) });
ctx.window = ctx;
vm.runInContext(flow, ctx);
const nodes = [
  { key: 'sol', label: 'Sol', role: 'source', w: 76, active: true, detail: 'producerar · 8 %', icon: 'S' },
  { key: 'nat', label: 'Elnät', role: 'grid', w: 3500, active: true, detail: 'köper', icon: 'N' },
  { key: 'hus', label: 'Hemmet', role: 'hub', w: 3600, active: true, detail: '', icon: 'H' },
  { key: 'varmepump', label: 'Värmepump', role: 'load', w: 2800, active: true, detail: 'går · 62 %', icon: 'V' },
  { key: 'spabad', label: 'Spabad', role: 'load', w: 182, active: false, detail: '38,5 °C · vilar · 18 %', icon: 'B' },
  { key: 'varmvatten', label: 'Varmvatten', role: 'load', w: 0, active: false, detail: '60 °C · vilar', icon: 'W' },
  { key: 'ev_tesla', label: 'Tesla', role: 'load', w: 0, active: false, detail: 'laddar inte · 83 %', icon: 'T' },
];
const svg = vm.runInContext(`EWLiveFlow.svg({nodes: ${JSON.stringify(nodes)}}, {compact: true, mock: true})`, ctx);
assert.match(svg, /Huset/, 'hubben heter Huset som mocken');
assert.match(svg, /3,6 kW/, 'hubbens effekt');
assert.match(svg, /76<tspan[^>]*> W/, 'solens effekt');
assert.ok(!svg.includes('Varmvatten'), 'varmvatten står i Mer just nu, inte i flödet (mocken)');
assert.ok(!svg.includes('Tesla'), 'bilen står i Mer just nu, inte i flödet (mocken)');
assert.ok(svg.indexOf('data-flow-key="path-sol"') < svg.indexOf('data-flow-key="card-sol"'),
  'flödeslinjen ritas före (bakom) det solida nodkortet');
assert.match(svg, /<rect[^>]+rx="24" fill="var\(--card2/, 'solitt nodkort med mockens radie');
assert.match(svg, /stroke="var\(--flowline/, 'pricklinje i accentfärg');
// Webbens mobilvy (utan mock) visar alla förbrukare i samma kortform
const svgAll = vm.runInContext(`EWLiveFlow.svg({nodes: ${JSON.stringify(nodes)}}, {compact: true})`, ctx);
assert.ok(svgAll.includes('Varmvatten') && svgAll.includes('Tesla'), 'WD mobilvy tappar inga noder');
console.log('exakt-mock ok');
