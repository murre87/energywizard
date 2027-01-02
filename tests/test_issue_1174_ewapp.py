"""Dolda laster i ewapp (#1174): samma kort som webben, ärlig tomvy, bara ägaren namnger."""
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_ewapp_har_samma_hidden_loads_api_som_webben():
    app = (ROOT / "ewapp/app.py").read_text(encoding="utf-8")
    js = (ROOT / "ewapp/static/app.js").read_text(encoding="utf-8")
    assert '@app.get("/api/hidden-loads")' in app
    assert '@app.post("/api/hidden-loads/marks")' in app
    assert "hidden_loads.payload" in app
    assert "hidden_loads.write_marks" in app
    assert 'if _role(request) != "owner"' in app
    assert '["hist-dolda", "Dolda laster"' in js
    assert 'api("hidden-loads")' in js
    assert 'api("hidden-loads/marks"' in js
    assert "EnergyWizard stänger aldrig av den här lasten" in js


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required")
def test_ewapp_hidden_loads_card():
    script = r'''
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const source = fs.readFileSync('ewapp/static/app.js', 'utf8');
const start = source.indexOf('function hiddenLoadsHtml(');
assert(start >= 0);
const end = source.indexOf('async function saveHiddenLoadMarks', start);
assert(end > start);
const context = {
  window: {},
  moneyUnit: () => 'kr',
  ER: () => 'owner',
  esc: v => String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
    .replaceAll('"','&quot;'),
};
vm.createContext(context);
vm.runInContext(source.slice(start, end), context);
const data = {state:'ok', coverage:{days:240, span_days:240},
  step:{threshold_c:-1, step_w:1100, uncertainty_w:90, est_kwh_per_year:3600,
        est_money_per_year:4000, name:'<script>x</script>', dismissed:false},
  always_on:{w:300, kwh_per_year:2628, money_per_year:2900, nights:30,
             rising:true, earlier_w:250, recent_w:430, name:'', dismissed:false}};
for (const lang of ['en','cs','de']) {
  const dict = JSON.parse(fs.readFileSync('smartbox/i18n/'+lang+'.json', 'utf8'));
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
  assert(html.includes(dict['EnergyWizard stänger aldrig av den här lasten. Är det frostskydd, till exempel en värmekabel på ett vattenrör, ska den inte pausas utan en lokal fallback som fungerar även om EnergyWizard stannar - rör kan frysa.'].slice(0, 40)));
  assert(html.includes('data-a="hlsave"'));
  const empty = context.hiddenLoadsHtml({state:'no_data', coverage:{days:3}, step:null, always_on:null});
  assert(empty.includes('3'));
  const dismissed = context.hiddenLoadsHtml({...data,
    step:{...data.step, dismissed:true}, always_on:null});
  assert(dismissed.includes(dict['Visa igen']));
  const unavailable = context.hiddenLoadsHtml({state:'unavailable', coverage:{}, step:null, always_on:null});
  assert(!unavailable.includes('1100'));
}
context.ER = () => 'guest';
context.I18N = context.window.I18N = {lang:'sv', tr: t => t};
const guest = context.hiddenLoadsHtml(data);
assert(!guest.includes('data-a="hlsave"'), 'gäst namnger inte');
assert(guest.includes('1100'));
'''
    result = subprocess.run(
        ["node", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
