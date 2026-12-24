"""#217 settings UI: validate and save the smart-plug policy without YAML."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

import smart_plug_policy as P


def device(**changes):
    row = dict(switch="switch.lampa", enabled=True, nonessential=True, always_on=False,
               off_above=2.0, restore_below=1.0, min_on_minutes=15, min_off_minutes=15)
    row.update(changes)
    return row


def test_normalize_accepts_opt_in_plug_and_house_signals():
    policy = P.normalize({
        "enabled": True, "home": "person.home", "away_minutes": 20,
        "vacation": "input_boolean.semester",
        "devices": [device(power="sensor.lampa_effekt", standby_off=True,
                           occupied="binary_sensor.kontor", away=True,
                           vacation=True, presence_off=True)],
    })
    assert policy["enabled"] is True
    assert policy["home"] == "person.home" and policy["away_minutes"] == 20
    assert policy["devices"][0]["switch"] == "switch.lampa"
    assert policy["devices"][0]["standby_off"] is True
    assert policy["devices"][0]["presence_off"] is True


def test_normalize_rejects_locks_alarms_garage_and_missing_consent():
    with pytest.raises(ValueError, match="Lås, larm och garage"):
        P.normalize({"enabled": True, "devices": [device(switch="switch.garage_door")]})
    with pytest.raises(ValueError, match="Lås, larm och garage"):
        P.normalize({"enabled": True, "devices": [device(switch="switch.front_lock")]})
    with pytest.raises(ValueError, match="inte är nödvändig"):
        P.normalize({"enabled": True, "devices": [device(nonessential=False)]})
    with pytest.raises(ValueError, match="alltid ska vara på"):
        P.normalize({"enabled": True, "devices": [device(always_on=True)]})
    with pytest.raises(ValueError, match="lägre än av-priset"):
        P.normalize({"enabled": True, "devices": [device(restore_below=2.0)]})
    with pytest.raises(ValueError, match="effektsensor"):
        P.normalize({"enabled": True, "devices": [device(standby_off=True)]})
    with pytest.raises(ValueError, match="hemma-givare"):
        P.normalize({"enabled": True, "devices": [device(away=True, presence_off=True)]})


def test_disabled_policy_still_stores_devices_and_public_view_drops_unknown_keys():
    policy = P.normalize({"enabled": False, "devices": [device(enabled=False, secret="no")]})
    assert policy["enabled"] is False and policy["devices"][0]["switch"] == "switch.lampa"
    view = P.public_policy({**policy, "token": "secret", "devices": [{**policy["devices"][0], "token": "x"}]})
    assert "token" not in view and "token" not in view["devices"][0]
    assert P.forbidden_switch("switch.lampa") is False
    assert P.public_policy(None)["devices"] == []


def test_dashboard_exposes_owner_policy_routes():
    src = Path(__file__).resolve().parents[1].joinpath("webdashboard/app.py").read_text(encoding="utf-8")
    assert '@app.get("/api/smart-plug-policy")' in src
    assert '@app.post("/api/smart-plug-policy")' in src
    assert "smart_plug_policy.normalize" in src
    js = Path(__file__).resolve().parents[1].joinpath("webdashboard/static/app.js").read_text(encoding="utf-8")
    assert "mountSmartPlugPolicy" in js and "Spara kontakter" in js
    assert "Lås, larm och garage skrivs aldrig in" in js


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required")
def test_policy_card_escapes_entities_and_hides_save_when_readonly():
    script = r'''
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const source = fs.readFileSync('webdashboard/static/app.js', 'utf8');
const start = source.indexOf('function smartPlugPolicyDeviceHtml(');
assert(start >= 0);
const context = {window: {}, moneyUnit: () => 'kr',
  esc: value => String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')};
vm.createContext(context);
vm.runInContext(source.slice(start, source.indexOf('async function mountSmartPlugPolicy(', start)), context);
const html = context.smartPlugPolicyHtml({writable: true, policy: {enabled: true, home: '', away_minutes: 15, vacation: '',
  devices: [{switch: 'switch.lampa', enabled: true, nonessential: true, off_above: 2, restore_below: 1,
    min_on_minutes: 15, min_off_minutes: 15, power: '<script>x</script>'}]}});
assert(html.includes('switch.lampa') && !html.includes('<script>'));
assert(html.includes('Spara kontakter') && html.includes('Lägg till kontakt'));
const locked = context.smartPlugPolicyHtml({writable: false, policy: {enabled: false, devices: []}});
assert(locked.includes('house_config.yaml') && locked.includes('disabled'));
'''
    result = subprocess.run(["node", "-e", script], cwd=Path(__file__).resolve().parents[1],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
