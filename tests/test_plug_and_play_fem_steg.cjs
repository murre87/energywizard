// Plug-and-play fem steg (Emil 2026-12-18): sökresultat utan brus och
// ihopfällbara kort, provat med Anton-liknande data (Tibber/Balboa okända).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('webdashboard/static/app.js', 'utf8');

function slice(from, to) {
  const a = source.indexOf(from), b = source.indexOf(to, a);
  assert.ok(a >= 0 && b > a, from);
  return source.slice(a, b);
}

const box = { innerHTML: '', querySelectorAll: () => [] };
const context = vm.createContext({
  document: { addEventListener() {}, getElementById: () => box, createElement: () => ({}) },
  esc: (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;'),
  I18N: { tr: (s) => s },
  console,
});
vm.runInContext(
  slice('function foldSection', 'async function renderInstallningar') +
  slice('function homeSearchPathRow', '// #163/#168'), context);

const path = (over) => Object.assign({
  source: 'ha', source_name: 'Home Assistant', can_read: true,
  can_control: false, local: true, cloud: false, live_value: null,
  unit: null, missing: [], detail: '', ftw: null,
}, over);
const device = (over) => Object.assign({
  id: Math.random().toString(36).slice(2), kind: 'device', name: 'X',
  maker: null, model: null, area: null, profile: null, guidance: null,
  uncertain: false, paths: [path({})],
  recommendation: { owner: 'ha', why: 'Vi föreslår Home Assistant: den är lokal, komplett och du har redan namngett allt där.' },
}, over);

context.renderHomeSearch({
  sources: {}, known_facts: {}, energy_panel: [], precheck: [],
  devices: [
    // Känd/styrbar: eget kort, en väg -> ingen Bekräfta-knapp, ingen radio.
    device({ name: 'Easee Lite', kind: 'charger',
             profile: { maker: 'Easee', verified_houses: 3 },
             paths: [path({ can_control: true, live_value: 0, unit: 'W' })] }),
    // Okända brus-enheter: samlas i en rad, äkta namn syns i raden.
    device({ name: 'Tibber', maker: 'Tibber' }),
    device({ name: 'Balboa Water Group', maker: 'Balboa', model: 'Water Group' }),
    device({ name: 'Okänd givare' }),
  ],
});
const html = box.innerHTML;
assert.match(html, /3 enheter vi inte känner igen än/);
assert.match(html, /Balboa Water Group/);
assert.doesNotMatch(html, /Bekräfta ägare/);       // en väg = redan ägare
assert.doesNotMatch(html, /type="radio"/);
// Samma motivering sägs en gång, inte per kort.
assert.equal(html.split('Vi föreslår Home Assistant').length - 1, 1);

// Två vägar = verkligt val: radio + Bekräfta-knapp kvar.
context.renderHomeSearch({
  sources: {}, known_facts: {}, energy_panel: [], precheck: [],
  devices: [device({
    name: 'Värmepump', kind: 'heat_pump',
    profile: { maker: 'Thermia', verified_houses: 2 },
    paths: [path({ can_control: true }),
            path({ source: 'modbus', source_name: 'Modbus', can_control: true })],
  })],
});
assert.match(box.innerHTML, /Bekräfta ägare/);
assert.match(box.innerHTML, /type="radio"/);

// foldSection: färdigt val ihopfällt, Ändra öppnar, valet behålls vid omritning.
const body = { hidden: false, dataset: {}, parentNode: null };
const row = {
  className: '', innerHTML: '',
  classList: { contains: (c) => c === 'pp-fold' },
  _summary: { textContent: '' },
  _btn: { textContent: '', onclick: null, setAttribute() {} },
  querySelector(sel) { return sel.includes('summary') ? this._summary : this._btn; },
};
body.previousElementSibling = null;
body.parentNode = { insertBefore(r) { body.previousElementSibling = r; } };
// createElement i kontexten ger tomt objekt; byt mot vår rad.
context.document.createElement = () => row;
context.foldSection(body, 'Inne: Matkällare · Ute: –', false);
assert.equal(body.hidden, true);
assert.equal(row._summary.textContent, 'Inne: Matkällare · Ute: –');
row._btn.onclick();
assert.equal(body.hidden, false);
context.foldSection(body, 'Inne: Matkällare · Ute: –', false);
assert.equal(body.hidden, false);   // användarens öppna val behålls

console.log('plug-and-play fem steg: ok');
