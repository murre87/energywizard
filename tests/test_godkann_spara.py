"""Emil 2026-12-24 punkterna 1,2,3,5,6: godkänn/spara på riktigt.

Rotorsak: approve-all skrev bara home_search_owners som ingen läste —
fake-success, equipment_saved blev aldrig sant (Tumba c01fceaf
skannade värmepump+sol+batteri+mätare och sparade inget). Här bevisas:
ett tryck sparar i house_config + equipment_saved + skuggläge +
onboarding-raden försvinner, osäker enhet har alltid spara-knapp,
telemetri approve_shown/clicked/uncertain_shown, ångra fungerar.
"""
import asyncio
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))

import funnel  # noqa: E402
import home_search as hs  # noqa: E402

DISCOVERY = {
    "heat_pump": {"driver": "generic_climate", "name": "Nibe värmepump",
                  "maker": "Nibe", "power_w": 1200,
                  "entities": {"climate": "climate.nibe",
                               "indoor_temp": "sensor.inne",
                               "outdoor_temp": "sensor.ute"}},
    "solar": {"driver": "generic_number", "name": "Growatt solceller",
              "maker": "Growatt", "power_w": 2400,
              "entities": {"pv_power_w": "sensor.sol_effekt"}},
    "battery": {"driver": "generic", "name": "Growatt batteri",
                "maker": "Growatt", "soc_state": 55,
                "entities": {"soc": "sensor.batteri_soc",
                             "power": "sensor.batteri_effekt"}},
    "power_meter": {"driver": "tibber_pulse", "name": "Tibber Pulse",
                    "maker": "Tibber", "power_w": 1840,
                    "entities": {"power_w": "sensor.pulse_effekt"}},
    "cars": [], "chargers": [],
}


class _Req:
    def __init__(self, body=None, cookies=None):
        self._body = body or {}
        self.cookies = cookies or {}
        self.headers = {}
        self.client = type("c", (), {"host": "10.0.0.5"})()

    async def json(self):
        return self._body


@pytest.fixture()
def env(tmp_path, monkeypatch):
    import ew_settings
    import webauth
    monkeypatch.setattr(ew_settings, "PATH",
                        str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})
    monkeypatch.setattr(webauth, "PASSWORD", "hemligt123")
    cwd = Path.cwd()
    os.chdir(ROOT / "webdashboard")
    try:
        spec = importlib.util.spec_from_file_location(
            "webdashboard_app_godkann", ROOT / "webdashboard" / "app.py")
        wd = importlib.util.module_from_spec(spec)
        sys.modules["webdashboard_app_godkann"] = wd
        spec.loader.exec_module(wd)
    finally:
        os.chdir(cwd)
    hc = tmp_path / "house_config.yaml"
    hc.write_text('house_id: "tumba"\n', encoding="utf-8")
    monkeypatch.setattr(wd, "HOUSE_CONFIG_FILE", str(hc))
    monkeypatch.setenv("HOUSE_CONFIG_WRITABLE", "1")
    cookie = {wd.AUTH.cookie: wd.AUTH.sign(int(time.time()) + 3600,
                                           "owner", "owner")}
    yield wd, ew_settings, hc, cookie, tmp_path


def _scan(wd, discovery=None):
    discovery = discovery or DISCOVERY
    result = hs.search_home(ha_devices=hs.ha_candidates(discovery))
    wd._cache_home_search(result, discovery)
    return result


def _rows(plan_rows):
    return [{"id": r["id"], "owner": r["owner"], "sources": r["sources"],
             "kind": r["kind"], "name": r["name"]} for r in plan_rows]


def test_godkann_allt_sparar_i_house_config_inte_fake_success(env):
    """Fake-success-regressionen: godkänn-allt => house_config har
    utrustningen, equipment_saved sant, skuggläge på, onboarding
    utrustning-raden borta."""
    import yaml
    wd, ew_settings, hc, cookie, tmp_path = env
    result = _scan(wd)
    plan = result["approval"]
    assert len(plan["recommended"]) == 4 and not plan["uncertain"]
    r = asyncio.run(wd.api_home_search_approve_all(
        _Req({"devices": _rows(plan["recommended"])}, cookie)))
    assert r["ok"] is True and r["approved"] == 4
    assert r["equipment_saved"] is True and r["shadow"] is True
    cfg = yaml.safe_load(hc.read_text(encoding="utf-8"))
    assert cfg["heat_pump"]["enabled"] is True
    assert cfg["heat_pump"]["entities"]["climate"] == "climate.nibe"
    assert cfg["solar"]["enabled"] is True
    assert cfg["battery"]["enabled"] is True
    assert cfg["battery"]["control"] == "samarbete"   # läs/skugga först
    assert cfg["power_meter"]["entities"]["power_w"] == "sensor.pulse_effekt"
    assert funnel.has_equipment(cfg) and funnel.has_controllable(cfg)
    assert "utrustning" not in [m["id"] for m in r["onboarding_missing"]]
    assert ew_settings.get("shadow_mode") is True
    # Funnel: equipment_saved + meter_selected + shadow, approve-klick.
    payload = funnel.payload(cfg, ew_settings.load())
    assert "equipment_saved" in payload["steps"]
    assert "meter_selected" in payload["steps"]
    assert payload["mode"] == "shadow"
    assert payload["approve"]["approve_clicked"] == 1
    assert payload["approve"]["recommended"] == 4


def test_angra_aterstaller_config_och_skugglage(env):
    wd, ew_settings, hc, cookie, _tmp = env
    before = hc.read_text(encoding="utf-8")
    result = _scan(wd)
    asyncio.run(wd.api_home_search_approve_all(
        _Req({"devices": _rows(result["approval"]["recommended"])},
             cookie)))
    assert hc.read_text(encoding="utf-8") != before
    r = asyncio.run(wd.api_home_search_restore(_Req({}, cookie)))
    assert r["ok"] is True
    assert hc.read_text(encoding="utf-8") == before
    assert not ew_settings.get("shadow_mode")
    assert "utrustning" in [m["id"] for m in r["onboarding_missing"]]


def test_utan_skrivbar_config_arligt_fel_ingen_fake_success(env,
                                                            monkeypatch):
    wd, ew_settings, hc, cookie, _tmp = env
    monkeypatch.delenv("HOUSE_CONFIG_WRITABLE", raising=False)
    result = _scan(wd)
    r = asyncio.run(wd.api_home_search_approve_all(
        _Req({"devices": _rows(result["approval"]["recommended"])},
             cookie)))
    assert r.status_code == 409
    body = json.loads(r.body)
    assert body["ok"] is False and "ingenting är sparat" in body["error"]
    assert hc.read_text(encoding="utf-8") == 'house_id: "tumba"\n'
    assert not ew_settings.get("home_search_owners")


def test_utan_sokning_arligt_fel(env):
    wd, _ew, _hc, cookie, _tmp = env
    r = asyncio.run(wd.api_home_search_approve_all(
        _Req({"devices": [{"id": "x", "owner": "ha", "sources": ["ha"],
                           "kind": "solar", "name": "Sol"}]}, cookie)))
    assert r.status_code == 409
    assert json.loads(r.body)["ok"] is False


def test_osaker_enhet_sparas_anda_i_skugglage(env):
    """Punkt 3: osäker enhet (inget aktuellt värde) har alltid en väg:
    owner-trycket sparar den i house_config i skuggläge."""
    import yaml
    wd, ew_settings, hc, cookie, _tmp = env
    discovery = {"heat_pump": dict(DISCOVERY["heat_pump"], power_w=None),
                 "cars": [], "chargers": []}
    result = _scan(wd, discovery)
    plan = result["approval"]
    assert not plan["recommended"] and len(plan["uncertain"]) == 1
    row = plan["uncertain"][0]
    r = asyncio.run(wd.api_home_search_owner_choice(_Req(
        {"device_id": row["id"], "owner": "ha", "sources": ["ha"],
         "kind": row["kind"], "name": row["name"]}, cookie)))
    assert r["ok"] is True and r["equipment_saved"] is True
    cfg = yaml.safe_load(hc.read_text(encoding="utf-8"))
    assert cfg["heat_pump"]["enabled"] is True
    assert ew_settings.get("shadow_mode") is True


def test_flera_matare_troligaste_rekommenderas_ovriga_reserv():
    """Punkt 3: flera av samma sort — troligaste rekommenderas,
    övriga reserv med spara-ändå, aldrig båda i godkänn-allt."""
    def meter(name, maker, entities):
        return {"kind": "meter", "name": name, "maker": maker,
                "paths": [{"source": "ha", "can_read": True,
                           "can_control": False, "local": True,
                           "live_value": 1000, "unit": "W",
                           "entities": entities}]}
    plan = hs.approval_plan(hs.dedupe([
        meter("Tibber Pulse", "Tibber",
              ["sensor.a", "sensor.b", "sensor.c"]),
        meter("Shelly EM", "Shelly", ["sensor.d"])]))
    assert [r["name"] for r in plan["recommended"]] == ["Tibber Pulse"]
    assert len(plan["uncertain"]) == 1
    reserve = plan["uncertain"][0]
    assert reserve["reserve_device"] is True
    assert "Reserv" in reserve["reasons"][0]
    assert "aldrig båda" in reserve["reasons"][0]


def test_telemetri_shown_clicked_uncertain_med_antal(env):
    """Punkt 5: approve_shown/uncertain_shown en gång per skanning,
    approve_clicked per tryck, antal följer med."""
    wd, ew_settings, _hc, cookie, _tmp = env
    discovery = {"heat_pump": DISCOVERY["heat_pump"],
                 "solar": dict(DISCOVERY["solar"], power_w=None),
                 "cars": [], "chargers": []}
    result = _scan(wd, discovery)
    asyncio.run(wd.api_home_search_last(_Req(cookies=cookie)))
    asyncio.run(wd.api_home_search_last(_Req(cookies=cookie)))
    payload = funnel.payload({}, ew_settings.load())
    assert payload["approve"]["approve_shown"] == 1     # inte per laddning
    assert payload["approve"]["uncertain_shown"] == 1
    assert payload["approve"]["recommended"] == 1
    assert payload["approve"]["uncertain"] == 1
    row = result["approval"]["recommended"][0]
    asyncio.run(wd.api_home_search_approve_all(
        _Req({"devices": _rows([row])}, cookie)))
    payload = funnel.payload({}, ew_settings.load())
    assert payload["approve"]["approve_clicked"] == 1


def test_collector_lagrar_approve_bakatkompatibelt(tmp_path):
    """Punkt 5 collector: approve lagras sanerat, äldre klient utan
    fältet raderar det inte, skräpfält kastas."""
    spec = importlib.util.spec_from_file_location(
        "collector_godkann", ROOT / "telemetry-collector" / "app.py")
    col = importlib.util.module_from_spec(spec)
    sys.modules["collector_godkann"] = col
    spec.loader.exec_module(col)
    import sqlite3
    db = tmp_path / "collector.db"
    col.DB_PATH = str(db) if hasattr(col, "DB_PATH") else None
    # Använd collectorns egen db-init om den finns, annars skapa tabellen
    # med samma form som _store_funnel kräver.
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE funnel_reports (house TEXT PRIMARY KEY, "
                 "received_at TEXT, version TEXT, mode TEXT, steps TEXT, "
                 "commands TEXT, scan TEXT, approve TEXT)")
    raw = {"steps": {"installed": 0}, "commands": {}, "mode": "shadow",
           "approve": {"approve_shown": 2, "approve_clicked": 1,
                       "uncertain_shown": 1, "recommended": 4,
                       "uncertain": 1, "name": "sensor.hemlig"}}
    col._store_funnel(conn, "hus12345", "1.2.3", raw)
    row = conn.execute("SELECT approve FROM funnel_reports").fetchone()
    stored = json.loads(row[0])
    assert stored == {"approve_shown": 2, "approve_clicked": 1,
                      "uncertain_shown": 1, "recommended": 4,
                      "uncertain": 1}
    # Äldre klient utan approve-fält: kända räknare behålls.
    col._store_funnel(conn, "hus12345", "1.2.2",
                      {"steps": {"installed": 0}, "commands": {},
                       "mode": "shadow"})
    row = conn.execute("SELECT approve FROM funnel_reports").fetchone()
    assert json.loads(row[0])["approve_clicked"] == 1


def test_ui_en_vag_oversikt_osaker_knapp_ewapp():
    """Punkterna 2,3,6 i UI:t: auto-skanning + godkänn-kort på
    Översikt, spara-ändå-knapp på osäkra, ewapp-kort utan återvändsgränd."""
    js = (ROOT / "webdashboard" / "static" / "app.js").read_text(
        encoding="utf-8")
    assert "approveslot" in js and "mountApproveCard" in js
    assert "Vi hittade" in js
    assert "Ett tryck sparar allt och startar aktiv styrning" in js
    assert "Spara och starta i skuggläge i stället" in js
    assert "Spara ändå i skuggläge" in js
    assert "hs-save-anyway" in js
    ew = (ROOT / "ewapp" / "static" / "app.js").read_text(encoding="utf-8")
    assert "approve-card" in ew and "Ett tryck sparar allt" in ew
    assert "Sök i mitt hem så letar" not in ew   # ingen återvändsgränd
