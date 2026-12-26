"""Dolda laster-kortet (#1174): översättning, escaping, ärlig tomvy, frostvarning."""
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(shutil.which('node') is None, reason='Node.js required')
def test_hidden_loads_card():
    script = r'''
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const source = fs.readFileSync('webdashboard/static/app.js', 'utf8');
const start = source.indexOf('function hiddenLoadsHtml(');
assert(start >= 0);
const context = {window: {}, moneyUnit: () => 'kr',
  esc: v => String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
    .replaceAll('"','&quot;')};
vm.createContext(context);
vm.runInContext(source.slice(start, source.indexOf('let hiddenLoadsCache', start)), context);
const data = {state:'ok', coverage:{days:240, span_days:240},
  step:{threshold_c:-1, step_w:1100, uncertainty_w:90, est_kwh_per_year:3600,
        est_money_per_year:4000, name:'<script>x</script>', dismissed:false},
  always_on:{w:300, kwh_per_year:2628, money_per_year:2900, nights:30,
             rising:true, earlier_w:250, recent_w:430, name:'', dismissed:false}};
for (const lang of ['en','cs','de']) {
  const dict = JSON.parse(fs.readFileSync('smartbox/i18n/'+lang+'.json', 'utf8'));
  // Samma uppslag som i18n.js: siffror i texten blir # i nyckeln.
  context.I18N = context.window.I18N = {lang, tr: text => {
    const nums = text.match(/\d+(?:[.,]\d+)?/g) || [];
    const key = text.replace(/\d+(?:[.,]\d+)?/g, '#');
    assert(Object.hasOwn(dict, key), lang + ': ' + key);
    let i = 0; return dict[key].replace(/#/g, () => nums[i++]);
  }};
  const html = context.hiddenLoadsHtml(data);
  assert(html.includes(dict['Dolda laster']));
  assert(!html.includes('<script>'), 'namn ska escapas');
  assert(!html.includes('undefined'));
  // Frostvarningen och aldrig-avstängning finns på alla språk.
  assert(html.includes(dict['EnergyWizard stänger aldrig av den här lasten. Är det frostskydd, till exempel en värmekabel på ett vattenrör, ska den inte pausas utan en lokal fallback som fungerar även om EnergyWizard stannar - rör kan frysa.'].slice(0, 40)));
  const empty = context.hiddenLoadsHtml({state:'no_data', coverage:{days:3}, step:null, always_on:null});
  assert(empty.includes('3'));
  const dismissed = context.hiddenLoadsHtml({...data,
    step:{...data.step, dismissed:true}, always_on:null});
  assert(dismissed.includes(dict['Visa igen']));
  const unavailable = context.hiddenLoadsHtml({state:'unavailable', coverage:{}, step:null, always_on:null});
  assert(!unavailable.includes('1100'));
  const blocked = context.hiddenLoadsHtml({state:'ok', coverage:{days:30}, step:null,
    always_on:null, always_on_blocked:'heating', night_floor_w:2404});
  assert(blocked.includes(dict['Alltid-på går inte att skilja från värme ännu. Nattminimum innehåller uppvärmning som inte mäts separat, så ingen standby-siffra per år visas.']));
  assert(!blocked.includes('21055'));
  assert(!blocked.includes('2404'));
}
'''
    result = subprocess.run(['node', '-e', script], cwd=Path(__file__).resolve().parents[1],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
