// Emil 2026-12-04: "Man ska alltid se hur många watt respektive sak drar." Varje ruta har effekten som stor siffra,
// temperatur och laddnivå i hörnet, och text som inte ryms blir mindre i stället för att krocka (förut stod
// "ingen tillsats" som stor text i pumprutan med "vilar" ihopklämt bredvid, och ingen effekt).
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const ctx = vm.createContext({ window: {} });
vm.runInContext(fs.readFileSync('smartbox/static/liveflow.js', 'utf8'), ctx);
const flow = ctx.window.EWLiveFlow;
const card = (html, key) => html.match(new RegExp(`<g data-flow-key="card-${key}"[\\s\\S]*?</g>`))[0];
const texts = (g) => Array.from(g.matchAll(/<text[^>]*font-size="([\d.]+)"[^>]*>([\s\S]*?)<\/text>/g), (m) => ({ fs: +m[1], t: m[2].replace(/<\/?tspan[^>]*>/g, '') }));
const nodes = (pumpW, aux) => [
  { key: 'varmepump', label: 'Värmepump', icon: '🌡️', role: 'load', w: pumpW, active: pumpW > 0,
    detail: `${pumpW > 0 ? 'Går' : 'Vilar'} · inne 22.2 °C · ${aux}` },
  { key: 'varmvatten', label: 'Varmvatten', icon: '💧', role: 'load', w: 0, active: false, detail: '57 °C' },
  { key: 'spabad', label: 'Spabad', icon: '🛁', role: 'load', w: 3012, active: true, detail: '38.5 °C · värms' },
];
for (const compact of [true, false]) for (const icons of [true, false]) {
  const idle = flow.svg({ nodes: nodes(0, 'ingen tillsats') }, { compact, icons });
  const pump = texts(card(idle, 'varmepump'));
  assert.ok(pump.some((x) => x.t === '0 W'), 'pumpen visar watt');
  assert.ok(!pump.some((x) => /°C/.test(x.t)), 'inte inne-temperaturen som stor siffra');
  assert.ok(pump.some((x) => x.t === (compact ? 'vilar' : 'ingen tillsats')));
  const vv = texts(card(idle, 'varmvatten'));
  assert.ok(vv.some((x) => x.t === '0 W') && vv.some((x) => x.t === '57 °C'));
  const spa = texts(card(idle, 'spabad'));
  assert.ok(spa.some((x) => x.t === '3,0 kW') && spa.some((x) => x.t === '38,5 °C') && spa.some((x) => x.t === 'värms'));
  const aux = texts(card(flow.svg({ nodes: nodes(2718, 'tillsats 1 + 2 100 %') }, { compact, icons }), 'varmepump'));
  assert.ok(aux.some((x) => x.t === '2,7 kW'));
  assert.ok(aux.some((x) => x.t === (compact ? 'tills. 1+2' : 'tillsats 1 + 2 100 %')));
  // Lång text krymper (aldrig under 6 px) i stället för att gå utanför rutan
  for (const x of aux) assert.ok(x.fs >= 6);
  assert.doesNotMatch(idle, /NaN|undefined|null|textLength/);
}
console.log('Every load card shows power in W, temperatures in the corner, long text shrinks instead of overlapping');

// Variant A (Emil 2026-12-28): compact = cirkelnoder, inga rektangelkort, linjer kant-till-kant
{
  const html = flow.svg({ nodes: [
    { key: 'sol', label: 'Sol', role: 'source', w: 76, active: true, detail: '' },
    { key: 'nat', label: 'Elnät', role: 'grid', w: 3500, active: true, detail: '' },
    { key: 'hus', label: 'Hemmet', role: 'house', w: 3600, active: true, detail: '' },
    ...nodes(2800, 'ingen tillsats'),
    { key: 'ev_nissan', label: 'Nissan', role: 'load', w: 0, active: false, detail: 'Laddar inte · 99 %' },
    { key: 'ev_tesla', label: 'Tesla', role: 'load', w: 0, active: false, detail: 'Laddar inte · 83 %' },
  ] }, { compact: true, icons: false });
  assert.ok(!html.includes('<rect'), 'A har inga rektangelkort');
  assert.match(html, /data-flow-key="hub"/);
  assert.match(html, />3,6 kW<\/text>/, 'husets effekt i hubben');
  assert.match(html, />Sol<\/text>/); assert.match(html, />Elnät<\/text>/);
  assert.match(html, />99 %<\/text>/); assert.match(html, />83 %<\/text>/);
  // Källtext ovanför cirkeln (y < cirkelns topp 69), förbrukartext under: linjen korsar aldrig text
  const solCard = card(html, 'sol');
  const solYs = Array.from(solCard.matchAll(/<text[^>]* y="([\d.]+)"/g), (m) => +m[1]);
  assert.ok(solYs.length >= 2 && Math.max(...solYs) < 69, 'soltext ovanför cirkeln');
  const pumpYs = Array.from(card(html, 'varmepump').matchAll(/<text[^>]* y="([\d.]+)"/g), (m) => +m[1]);
  assert.ok(Math.min(...pumpYs) > 289, 'pumptext under cirkeln');
  console.log('Variant A circle flow passed');
}
