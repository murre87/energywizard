"""#888: aggregerad effektsensor får inte tyst skriva över Pulse-fasdata."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from discovery import discover_house

ROOT = Path(__file__).resolve().parents[1]


def _pulse(with_phases):
    ents = [
        {"e": "sensor.tibber_pulse_hemma_power", "n": "Power", "a": None, "d": "dev_pulse",
         "dn": "Tibber Pulse", "m": "Tibber", "dc": "power", "u": "W", "st": "1200"},
        {"e": "sensor.tibber_pulse_hemma_power_production", "n": "Power production", "a": None,
         "d": "dev_pulse", "dn": "Tibber Pulse", "m": "Tibber", "dc": "power", "u": "W", "st": "0"},
    ]
    if with_phases:
        for ph in (1, 2, 3):
            ents.append({"e": f"sensor.tibber_pulse_hemma_spanning_fas{ph}", "n": f"Spänning fas{ph}",
                         "a": None, "d": "dev_pulse", "dn": "Tibber Pulse", "m": "Tibber",
                         "dc": "voltage", "u": "V", "st": "230"})
            ents.append({"e": f"sensor.tibber_pulse_hemma_strom_fas{ph}", "n": f"Ström fas{ph}",
                         "a": None, "d": "dev_pulse", "dn": "Tibber Pulse", "m": "Tibber",
                         "dc": "current", "u": "A", "st": "5"})
    return ents


def test_pulse_utan_fasentiteter_rapporteras_som_saknad_fasdata():
    result = discover_house(_pulse(False))
    assert result["power_meter"]["driver"] == "tibber_pulse"
    assert result["meter_phase_status"] == {
        "pulse_detected": True,
        "phase_data_found": False,
        "current_entities": [],
        "missing_current_phases": [1, 2, 3],
    }


def test_pulse_med_fasentiteter_rapporteras_som_hittad_fasdata():
    result = discover_house(_pulse(True))
    assert result["meter_phase_status"]["pulse_detected"] is True
    assert result["meter_phase_status"]["phase_data_found"] is True
    assert result["meter_phase_status"]["current_entities"] == [
        f"sensor.tibber_pulse_hemma_strom_fas{ph}" for ph in (1, 2, 3)]
    assert result["meter_phase_status"]["missing_current_phases"] == []


def test_ui_visar_status_vagledning_och_blockerar_overwrite():
    app = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert 'id="pm_phase_status"' in app
    assert "Fasdata hittades: ström per fas (L1, L2 och L3)" in app
    assert "Fasdata saknas: säkringsskyddet får ingen ström per fas" in app
    assert 'id="pm_pulse_guidance"' in app
    assert "Inställningar → Enheter och tjänster → Tibber" in app
    assert "aktivera entiteterna för spänning och ström fas 1–3" in app
    assert 'id="pm_phase_warning"' in app
    assert 'addEventListener("change", paintMeterPhaseWarning)' in app
    # generateConfig stoppar före överskrivningen, för både spara och nedladdning.
    block = app.index("if (paintMeterPhaseWarning())")
    overwrite = app.index("if (pmMain) sel.power_meter")
    assert block < overwrite
    for lang in ("en", "cs"):
        dictionary = json.loads((ROOT / f"smartbox/i18n/{lang}.json").read_text(encoding="utf-8"))
        assert any(key.startswith("Fasdata hittades:") for key in dictionary)
        assert any(key.startswith("Tibber Pulse hittades, men spänning/ström") for key in dictionary)
        assert any(key.startswith("Stopp: den valda effektsensorn") for key in dictionary)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required")
def test_konfliktlogiken_kraver_ikryssad_matare_aggregerat_val_och_komplett_fasdata():
    js = r'''
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const app = fs.readFileSync("webdashboard/static/app.js", "utf8");
const start = app.indexOf("function meterPhaseStatus");
const end = app.indexOf("async function runDiscovery");
assert.ok(start >= 0 && end > start);
const ctx = vm.createContext({console, document:{getElementById:() => null, querySelector:() => null}});
vm.runInContext(app.slice(start, end) + "\nthis.meterPhaseStatus = meterPhaseStatus; this.meterOverrideConflict = meterOverrideConflict;", ctx);
const complete = {power_meter:{driver:"tibber_pulse", entities:{
  import_w:"sensor.import", export_w:"sensor.export",
  current_l1:"sensor.l1", current_l2:"sensor.l2", current_l3:"sensor.l3"}}};
assert.equal(ctx.meterOverrideConflict(complete, true, "sensor.aggregate"), true);
assert.equal(ctx.meterOverrideConflict(complete, false, "sensor.aggregate"), false);
assert.equal(ctx.meterOverrideConflict(complete, true, ""), false);
const missing = {power_meter:{driver:"tibber_pulse", entities:{import_w:"sensor.import", export_w:"sensor.export"}},
  meter_phase_status:{pulse_detected:true, phase_data_found:false, current_entities:[], missing_current_phases:[1,2,3]}};
assert.equal(ctx.meterOverrideConflict(missing, true, "sensor.aggregate"), false);
assert.deepEqual({...ctx.meterPhaseStatus(missing)}, {
  pulseDetected:true, phaseDataFound:false, currentEntities:[], missingCurrentPhases:[1,2,3]});
'''
    result = subprocess.run(["node", "-e", js], cwd=ROOT, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr + result.stdout
