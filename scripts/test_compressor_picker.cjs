const fs = require('fs'), vm = require('vm'), assert = require('assert/strict');
const source = fs.readFileSync('webdashboard/static/app.js', 'utf8');
let roles = [{ dataset: { role: 'compressor' }, value: 'sensor.status_kompressor_43427' },
             { dataset: { role: 'curve_offset' }, value: 'number.heat_offset_s1_47011' }];
const context = { document: { getElementById: () => null, querySelectorAll: () => roles },
  esc: s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;') };
vm.createContext(context);
vm.runInContext(source.slice(source.indexOf('const HP_ROLES'), source.indexOf('async function runDiscovery(')), context);
const pump = { driver: 'ha_entities', entities: { outdoor_temp: 'sensor.bt1' } };
let html = context.compressorPicker({ heat_pump: pump,
  compressor_sensors: [{ entity: 'sensor.status_kompressor_43427', name: '<Status>', state: 'Kör' }],
  heat_pump_candidates: { temperature: [], number: [{ entity: 'number.heat_offset_s1_47011', name: 'Offset', state: '0' }] },
  power_sensors: [] });
assert(html.includes('hp_compressor') && html.includes('Kör') && html.includes('&lt;Status>'));
assert(html.includes('NIBE F-serie-preset') && html.includes('data-role="curve_offset"'));
const selected = context.selectedHeatPump(pump);
assert.equal(selected.entities.compressor, 'sensor.status_kompressor_43427');
assert.equal(selected.entities.curve_offset, 'number.heat_offset_s1_47011');
assert.equal(selected.entities.outdoor_temp, 'sensor.bt1');
assert.equal(pump.entities.compressor, undefined); // preserve the discovery snapshot
html = context.compressorPicker({ heat_pump: selected });
assert(html.includes(' selected')); // configured but currently unavailable sensor survives
roles = [{ dataset: { role: 'compressor' }, value: '' }];
assert.equal(context.selectedHeatPump(selected).entities.compressor, undefined);
assert.equal(context.compressorPicker({ heat_pump: { driver: 'generic_climate' } }), '');
assert(source.includes('sel.heat_pump = selectedHeatPump(_discovered.heat_pump)'));
assert(source.includes('"pm_second", "hp_compressor"'));
console.log('Compressor picker checks passed');
