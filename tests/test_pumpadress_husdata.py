"""Pumpadress (Stockholm c8d9a0ed, EW-P6GUF, 2026-12-27).

HA-skanningen sparade Thermia som drivrutinen thermia_husdata utan
Modbus-IP. Motorn kunde varken läsa eller styra pumpen, verifieringen
kunde aldrig bli grön och huset fastnade i skuggläge i sju dygn —
men onboarding sa "slå på skarp styrning", verifieringen bad om
gatewayens registerlista och entitetshälsan sa "kontrollera
gatewayen". Ingen yta sa det enda sanna: adressen saknas.

Här bevisas Stockholm-formen exakt: thermia_husdata utan host ger
pumpadress i missing, next_step=connect_pump före turn_sharp,
verifieringstext som nämner adressen (ingen registerliste-begäran),
entitetshälsa "saknar adress", och godkänn utan IP sparar aldrig
pumpen som styrbar. Med adress (config eller PUMP_IP) försvinner
allt av sig självt (autoheal), och andra drivrutiner/hus rörs inte.
"""
import importlib.util
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))

import entity_health  # noqa: E402
import onboarding_reminder  # noqa: E402
import onboarding_status  # noqa: E402
import verification  # noqa: E402

# Stockholm-formen: allt annat på plats, bara pumpadressen saknas.
STOCKHOLM = {
    "heat_pump": {"enabled": True, "driver": "thermia_husdata"},
    "power_meter": {"driver": "tibber_pulse"},
    "fuse": {"main_fuse_a": 25},
    "_fuse_in_file": True,
    "solar": {"enabled": False},
    "spa": {"enabled": False},
}


@pytest.fixture(autouse=True)
def _no_pump_ip_env(monkeypatch):
    monkeypatch.delenv("PUMP_IP", raising=False)
    monkeypatch.delenv("PUMP_IP_FALLBACK", raising=False)


def test_missing_sager_pumpadress_blockerande():
    rows = onboarding_status.missing(STOCKHOLM, {}, has_indoor=True)
    assert rows == [{"id": "pumpadress", "blocking": True}]


def test_next_step_connect_pump_fore_turn_sharp():
    step = onboarding_status.next_step(
        STOCKHOLM, {"shadow_mode": True})
    assert step == {"id": "connect_pump"}


def test_reminder_namnger_pumpadress():
    st = onboarding_reminder.decide(
        {}, onboarding_status.missing(STOCKHOLM, {}, has_indoor=True),
        sharp=False, installed_at=1.0, now=1.0 + 25 * 3600)
    assert st["due"] and st["missing"] == ["pumpadress"]
    assert st["next_step"] == "sok_husdata"


def test_verifiering_namner_adress_ingen_registerlista():
    items = verification.build_items(
        STOCKHOLM, {}, indoor_labels=["Hall"], facts={})
    card = {i["id"]: i for i in items}["husdata_karta"]
    assert card["blocking"]
    assert "saknar adress" in card["title"]
    assert "adress" in card["desc"]
    assert "registerlista" not in card["desc"]
    assert "Sök Husdata på nätverket" in card["desc"]
    pump = {i["id"]: i for i in items}["varmepump"]
    assert "saknar adress" in pump["desc"]
    # Blockerande: verifieringen kan aldrig bli grön utan adress.
    assert verification.validate_answers(
        items, [i["id"] for i in items]) is not None


def test_entitetshalsa_saknar_adress_inte_gatewayfel():
    rows = entity_health.collect(STOCKHOLM, {})
    varme = [r for r in rows if r["type"] == "varme"]
    assert len(varme) == 1
    assert varme[0]["value_text"] == "saknar adress"
    assert "ingen adress" in varme[0]["messages"][0]
    assert "kontrollera gatewayen" not in varme[0]["messages"][0]


def test_adress_i_config_rensar_allt():
    cfg = {**STOCKHOLM,
           "heat_pump": {"enabled": True, "driver": "thermia_husdata",
                         "connection": {"modbus_host": "192.168.1.50"}}}
    assert onboarding_status.missing(cfg, {}, has_indoor=True) == []
    assert onboarding_status.next_step(
        cfg, {"shadow_mode": True}) == {"id": "turn_sharp"}
    rows = entity_health.collect(cfg, {})
    varme = [r for r in rows if r["type"] == "varme"][0]
    assert "svarar inte via Husdata" in varme["messages"][0]


def test_adress_i_env_rensar_allt(monkeypatch):
    monkeypatch.setenv("PUMP_IP", "192.168.1.50")
    assert onboarding_status.missing(
        STOCKHOLM, {}, has_indoor=True) == []


def test_platshallare_ar_inte_en_adress():
    cfg = {**STOCKHOLM,
           "heat_pump": {"enabled": True, "driver": "thermia_husdata",
                         "connection": {"modbus_host": "192.168.1.XXX"}}}
    assert onboarding_status.pump_address_missing(cfg)


def test_andra_hus_rors_inte():
    # Annan drivrutin, avstängd pump och hus utan pump: ingen rad.
    for hp in ({"enabled": True, "driver": "shelly"},
               {"enabled": False, "driver": "thermia_husdata"},
               {"enabled": True, "driver": "thermiq"}):
        cfg = {**STOCKHOLM, "heat_pump": hp}
        assert "pumpadress" not in [
            m["id"] for m in onboarding_status.missing(
                cfg, {}, has_indoor=True)], hp
    assert not onboarding_status.pump_address_missing({})


# ---- godkänn-sparandet: aldrig fake-sparad pump utan adress ----

def _wd():
    cwd = Path.cwd()
    os.chdir(ROOT / "webdashboard")
    try:
        spec = importlib.util.spec_from_file_location(
            "webdashboard_app_pumpadress", ROOT / "webdashboard" / "app.py")
        wd = importlib.util.module_from_spec(spec)
        sys.modules["webdashboard_app_pumpadress"] = wd
        spec.loader.exec_module(wd)
        return wd
    finally:
        os.chdir(cwd)


def _cached(discovery_hp, devices):
    return {"result": {"devices": devices},
            "discovery": {"heat_pump": discovery_hp, "cars": [],
                          "chargers": []}}


HA_DEVICE = {"id": "ha-hp", "name": "Thermia", "kind": "heat_pump",
             "paths": [{"source": "ha", "entities": ["sensor.thermia_ute"]}]}
HA_ROW = [("ha-hp", "ha", ["ha"], {"kind": "heat_pump", "name": "Thermia"})]


def test_godkann_ha_thermia_utan_ip_sparar_inte_pumpen():
    wd = _wd()
    cached = _cached(
        {"driver": "thermia_husdata", "name": "Thermia",
         "maker": "Thermia", "entity_count": 3},
        [HA_DEVICE])
    sel, saved, not_saved = wd._approve_sel(HA_ROW, cached, cfg={})
    assert "heat_pump" not in saved
    assert "heat_pump" not in sel
    assert len(not_saved) == 1
    assert "adressen till Husdata-boxen saknas" in not_saved[0]["why"]
    assert "Sök Husdata på nätverket" in not_saved[0]["why"]


def test_godkann_ha_thermia_med_modbusrad_i_samma_tryck_sparar():
    wd = _wd()
    modbus_device = {"id": "mb-hp", "name": "Husdata", "kind": "heat_pump",
                     "ip": "192.168.1.50",
                     "paths": [{"source": "modbus"}]}
    cached = _cached(
        {"driver": "thermia_husdata", "name": "Thermia",
         "maker": "Thermia", "entity_count": 3},
        [HA_DEVICE, modbus_device])
    rows = HA_ROW + [("mb-hp", "modbus", ["modbus"],
                      {"kind": "heat_pump", "name": "Husdata"})]
    sel, saved, not_saved = wd._approve_sel(rows, cached, cfg={})
    assert "heat_pump" in saved and not not_saved
    assert sel.get("_husdata_ip") == "192.168.1.50"


def test_godkann_ha_thermia_med_kand_adress_sparar():
    wd = _wd()
    cached = _cached(
        {"driver": "thermia_husdata", "name": "Thermia",
         "maker": "Thermia", "entity_count": 3},
        [HA_DEVICE])
    cfg = {"heat_pump": {"enabled": True, "driver": "thermia_husdata",
                         "connection": {"modbus_host": "192.168.1.50"}}}
    _sel, saved, not_saved = wd._approve_sel(HA_ROW, cached, cfg=cfg)
    assert "heat_pump" in saved and not not_saved


def test_section_present_utan_adress_ar_inte_sparad():
    wd = _wd()
    assert not wd._section_present(STOCKHOLM, "heat_pump")
    cfg = {**STOCKHOLM,
           "heat_pump": {"enabled": True, "driver": "thermia_husdata",
                         "connection": {"modbus_host": "192.168.1.50"}}}
    assert wd._section_present(cfg, "heat_pump")
