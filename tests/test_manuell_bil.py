"""Manuell bil: bil utan HA-integration (Zeekr hos Pavan) läggs till för hand.

Namnet, batteristorleken och laddnivån anges av användaren, laddaren kopplas
från toppnivåns chargers[] och laddningen styrs genom laddaren. En ikryssad
laddare utan bil i skanningen sparas som laddare utan bil i stället för att
tappas.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

import house_config
import manual_car

ROOT = Path(__file__).resolve().parents[1]

FOX = {"id": "fox_laddare", "driver": "generic",
       "entities": {"status": "sensor.fox_status", "current_limit": "number.fox_limit"}}


def test_lagg_till_manuell_bil_med_laddare():
    cfg = {"evs": [], "chargers": [dict(FOX)]}
    car = manual_car.add_manual_car(cfg, name="Zeekr 7X", battery_kwh=100,
                                    manual_soc=50, charger_id="fox_laddare")
    assert car["id"] == "zeekr_7x" and car["driver"] == "manual"
    assert car["battery_kwh"] == 100 and car["manual_soc"] == 50
    assert car["charger"]["id"] == "fox_laddare"
    assert cfg["chargers"] == []                     # flyttad, inte dubbel
    drv = house_config.build_car_drivers(cfg)[0]
    state = drv.read_state()
    assert state["soc"] == 50 and state["manual"] is True
    assert house_config.build_default_car_per_charger(cfg) == {"fox_laddare": "zeekr_7x"}
    assert house_config.car_names(cfg) == {"zeekr_7x": "Zeekr 7X"}


def test_manuell_bil_utan_laddare_och_unikt_id():
    cfg = {"evs": [{"id": "zeekr_7x", "driver": "generic_ev"}]}
    car = manual_car.add_manual_car(cfg, name="Zeekr 7X", battery_kwh="100,5")
    assert car["id"] == "zeekr_7x_2" and car["battery_kwh"] == 100.5
    assert car["manual_soc"] is None and "charger" not in car


def test_ogiltiga_varden_avvisas():
    cfg = {"evs": [], "chargers": [dict(FOX)]}
    for kwargs in ({"name": "", "battery_kwh": 100},
                   {"name": "Bil", "battery_kwh": 0},
                   {"name": "Bil", "battery_kwh": 100, "manual_soc": 101},
                   {"name": "Bil", "battery_kwh": 100, "charger_id": "saknas"}):
        with pytest.raises(ValueError):
            manual_car.add_manual_car(cfg, **kwargs)
    assert cfg["evs"] == [] and len(cfg["chargers"]) == 1   # inget halvt sparat


def test_uppdatera_soc_och_ta_bort():
    cfg = {"evs": [], "chargers": [dict(FOX)]}
    manual_car.add_manual_car(cfg, name="Zeekr 7X", battery_kwh=100,
                              manual_soc=50, charger_id="fox_laddare")
    manual_car.set_manual_soc(cfg, "zeekr_7x", 80)
    assert cfg["evs"][0]["manual_soc"] == 80
    with pytest.raises(ValueError):
        manual_car.set_manual_soc(cfg, "zeekr_7x", -1)
    manual_car.remove_manual_car(cfg, "zeekr_7x")
    assert cfg["evs"] == []
    assert [c["id"] for c in cfg["chargers"]] == ["fox_laddare"]   # laddaren kvar
    with pytest.raises(KeyError):
        manual_car.remove_manual_car(cfg, "zeekr_7x")


def test_bara_manuell_bil_kan_andras():
    cfg = {"evs": [{"id": "tesla", "driver": "tesla"}]}
    with pytest.raises(ValueError):
        manual_car.set_manual_soc(cfg, "tesla", 50)
    with pytest.raises(ValueError):
        manual_car.remove_manual_car(cfg, "tesla")


def test_manuell_bil_overlever_skanningssparning():
    existing = {"evs": [{"id": "zeekr_7x", "name": "Zeekr 7X", "driver": "manual",
                         "battery_kwh": 100, "manual_soc": 50, "entities": {},
                         "charger": dict(FOX)}],
                "chargers": []}
    # Skanningen hittar laddaren men ingen bil: bilen och kopplingen behålls,
    # laddaren skrivs inte dubbelt i toppnivån.
    generated = {"evs": [], "chargers": [dict(FOX)]}
    merged = house_config.merge_setup_config(existing, generated)
    assert [c["id"] for c in merged["evs"]] == ["zeekr_7x"]
    assert merged["evs"][0]["manual_soc"] == 50
    assert merged["chargers"] == []


def test_laddare_utan_bil_sparas_och_tappas_inte():
    generated = {"evs": [], "chargers": [dict(FOX)]}
    merged = house_config.merge_setup_config({"evs": []}, generated)
    assert [c["id"] for c in merged["chargers"]] == ["fox_laddare"]
    # Nästa skanning ser inte laddaren: den behålls ändå.
    merged2 = house_config.merge_setup_config(merged, {"evs": []})
    assert [c["id"] for c in merged2["chargers"]] == ["fox_laddare"]
    assert manual_car.unassigned_chargers(merged2)[0]["id"] == "fox_laddare"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js required")
def test_ui_formular_och_oparad_laddare():
    script = r"""
const fs = require("fs"), vm = require("vm"), assert = require("assert/strict");
const source = fs.readFileSync("webdashboard/static/app.js", "utf8");
const slice = (from, to) => source.slice(source.indexOf(from), source.indexOf(to));
const panel = {innerHTML: ""};
panel.querySelectorAll = () => [];
panel.querySelector = () => null;
const document = {
  getElementById: (id) => id === "configuredCars" ? panel : null,
  querySelectorAll: (sel) => sel === ".charger-pick:checked" ? [{dataset: {i: "0"}}] : [],
  querySelector: () => null,
  createElement: () => ({click() {}}),
};
const cars = [{id: "zeekr_7x", name: "Zeekr 7X", driver: "manual", battery_kwh: 100,
               manual: true, manual_soc: 50, charger_id: "fox_laddare", phases: "auto"}];
const ctx = {
  document, esc: (s) => String(s), cars, panel,
  _discovered: {cars: [], chargers: [{device_name: "fox_laddare", driver: "generic"}], radiators: []},
  api: async (path) => path.includes("house-config-status") ? {writable: true}
    : {cars, chargers: [{id: "fox_laddare", driver: "generic"}]},
  postJSON: async () => ({message: "Sparat."}),
  fetch: async (url, opts) => { ctx.downloaded = opts.body; return {ok: true, blob: async () => ({}), json: async () => ({})}; },
  wizardForm: () => ({}),
  URL: {createObjectURL: () => "blob:x", revokeObjectURL() {}},
  alert() {}, window: {},
};
vm.createContext(ctx);
vm.runInContext(slice("function carSocChoices(", "async function renderInstallningar(")
  + slice("function meterPhaseStatus(", "async function runDiscovery(")
  + slice("async function generateConfig(", "\nfunction openPage("), ctx);
(async () => {
  await ctx.mountConfiguredCars();
  assert(panel.innerHTML.includes("Lägg till bil manuellt"));
  assert(panel.innerHTML.includes("manual-car-name") && panel.innerHTML.includes("fox_laddare"));
  assert(panel.innerHTML.includes("cfg-manual-soc") && panel.innerHTML.includes("Ta bort bilen"));
  await ctx.generateConfig(false);
  const sel = JSON.parse(ctx.downloaded);
  assert.equal(sel.cars.length, 0);
  assert.equal(sel.chargers.length, 1);          // oparad laddare tappas inte
  assert.equal(sel.chargers[0].device_name, "fox_laddare");
})().catch((error) => { console.error(error); process.exitCode = 1; });
"""
    completed = subprocess.run(["node", "-e", script], cwd=ROOT, check=False,
                               capture_output=True, text=True)
    assert completed.returncode == 0, completed.stdout + completed.stderr
