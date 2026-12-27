"""Funnel + kommandokvitto (variant A, 2026-12-17): steg ur fast lista,
härledning ur config, kvitto per typ/utfall, läge alltid angivet, version
aldrig okänd, uppdateringsnudge efter 14 dygn. Ingen entitetsdata i payloaden."""
import json

import pytest


@pytest.fixture()
def funnel(tmp_path, monkeypatch):
    monkeypatch.setenv("EW_SETTINGS_PATH", str(tmp_path / "energywizard.json"))
    monkeypatch.delenv("SHADOW_MODE", raising=False)
    import ew_settings
    import funnel as funnel_mod
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    return funnel_mod


def test_steg_markeras_en_gang_och_okanda_ignoreras(funnel):
    funnel.record_step("scan_done", now=1000.0)
    funnel.record_step("scan_done", now=2000.0)
    funnel.record_step("sensor.vardagsrum", now=2000.0)   # inte i fasta listan
    p = funnel.payload({}, {}, now=3000.0)
    assert p["steps"]["installed"] == 0
    assert p["steps"]["scan_done"] == 0        # första tiden gäller (mätstart = första steget)
    assert "sensor.vardagsrum" not in p["steps"]


def test_harledda_steg_ur_config_och_kvitto(funnel):
    cfg = {"heat_pump": {"enabled": True, "driver": "husdata"},
           "power_meter": {"entities": {"power": "sensor.matare"}},
           "indoor": [{"entity": "sensor.inne", "label": "Vardagsrum"}]}
    p = funnel.payload(cfg, {"shadow_mode": True}, now=1000.0)
    assert {"installed", "equipment_saved", "meter_selected", "indoor_selected", "shadow"} <= set(p["steps"])
    assert "sharp" not in p["steps"] and p["mode"] == "shadow"
    # Skuggläge av + styrbar utrustning ÄR skarpt, kvitto eller inte
    # (Skurup 2026-12-27): verifieringen är en egen milstolpe.
    p = funnel.payload(cfg, {}, now=2000.0)
    assert "sharp" in p["steps"] and "verification_approved" not in p["steps"]
    assert p["mode"] == "sharp"
    p = funnel.payload(cfg, {"sharp_verification": {"at": 1}}, now=3000.0)
    assert {"verification_approved", "sharp"} <= set(p["steps"])


def test_kommandokvitto_och_forsta_kommandot(funnel):
    funnel.record_command("climate/set_temperature", "confirmed", now=1000.0)
    funnel.record_command("climate/set_temperature", "timeout", now=1100.0)
    funnel.record_command("switch/turn_on", "rejected", now=1200.0)
    funnel.record_command("nagon/okand_tjanst", "confirmed", now=1300.0)
    funnel.record_command("switch/turn_on", "sensor.hemlig", now=1400.0)  # okänt utfall ignoreras
    p = funnel.payload({}, {}, now=2000.0)
    assert p["commands"]["climate_set_temperature"] == {"confirmed": 1, "timeout": 1}
    assert p["commands"]["switch_on"] == {"rejected": 1}
    assert p["commands"]["other"] == {"confirmed": 1}
    assert "first_command_ok" in p["steps"]
    # Payloaden bär aldrig entiteter/värden: bara fasta namn och heltal
    assert "sensor" not in json.dumps(p)


def test_aktiv_efter_7_dygn(funnel):
    funnel.record_step("installed", now=0.0)
    assert "active_7d" not in funnel.payload({}, {}, now=6 * 86400.0)["steps"]
    # Stegtiden är när det först observerades (dygn 8 här), inte exakt dygn 7
    assert funnel.payload({}, {}, now=8 * 86400.0)["steps"]["active_7d"] == 8 * 86400


def test_lage_alltid_angivet_i_telemetrin(funnel, monkeypatch):
    import ew_settings
    import telemetry
    monkeypatch.setattr(ew_settings, "load", lambda: {})
    # Utan utrustning styrs ingenting: mode:shadow, aldrig sharp (EW-NSW4R).
    assert "mode:shadow" in telemetry._setup_summary({})
    cfg = {"heat_pump": {"enabled": True}}
    assert "mode:sharp" in telemetry._setup_summary(cfg)
    monkeypatch.setattr(ew_settings, "load", lambda: {"shadow_mode": True})
    assert "mode:shadow" in telemetry._setup_summary(cfg)


def test_version_aldrig_okand(monkeypatch):
    import telemetry
    monkeypatch.delenv("APP_VERSION", raising=False)
    monkeypatch.setattr(telemetry.subprocess, "run",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("ingen git")))
    assert telemetry._software_version() == "dev"
    monkeypatch.setenv("APP_VERSION", "1.314")
    assert telemetry._software_version() == "1.314"


def test_uppdateringsnudge_efter_14_dygn(funnel):
    status = {"outdated": True, "running": "1.300", "latest": "1.314", "kind": "docker",
              "changelog": "https://example.invalid"}
    assert funnel.update_nudge(status, 0.0, now=14 * 86400.0) is None
    nudge = funnel.update_nudge(status, 0.0, now=15 * 86400.0)
    assert nudge["age_days"] == 15 and "1.314" in nudge["text"] and "rättningar" in nudge["text"]
    assert funnel.update_nudge({**status, "outdated": False}, 0.0, now=99 * 86400.0) is None
    assert funnel.update_nudge(status, None, now=99 * 86400.0) is None


def test_skanningsforslag_roll_antal_och_tom_skanning(funnel):
    # Stockholm 2026-12-20: skanning körd, inget sparat, och ingen kunde
    # svara på vad skanningen föreslog. Tom skanning är ett svar, inte
    # samma sak som "ingen skanning".
    assert "scan" not in funnel.payload({}, {}, now=1000.0)
    funnel.record_scan({}, now=1100.0)
    p = funnel.payload({}, {}, now=1200.0)
    assert p["scan"] == {"roles": {}, "total": 0, "unknown": {}, "complete": True}
    assert "scan_done" in p["steps"]
    assert "ingenting (0 förslag)" in funnel.scan_text()
    # Senaste skanningen vinner, och bara fasta roller/antal följer med.
    funnel.record_scan({"heat_pump": 1, "charger": 2, "sensor.hemlig": 5,
                        "car": "sensor.bil", "meter": True}, now=1300.0)
    p = funnel.payload({}, {}, now=1400.0)
    assert p["scan"] == {"roles": {"heat_pump": 1, "charger": 2}, "total": 3, "unknown": {}, "complete": True}
    assert "sensor" not in json.dumps(p)
    assert funnel.scan_text() == "Senaste skanning föreslog: värmepump×1, laddbox×2."


def test_skanningsroller_ur_discovery_och_home_search(funnel):
    res = {"heat_pump": {"driver": "x", "entities": {"climate": "climate.pump"}},
           "solar": None, "battery": {"soc_entity": "sensor.batteri"},
           "chargers": [{"entity": "sensor.box1"}, {"entity": "sensor.box2"}],
           "cars": [{"soc_entity": "sensor.bil"}], "power_meter": None,
           "grid_meters": [{"power_entity": "sensor.matare"}], "spa": None,
           "radiators": [{"entity": "climate.element"}],
           "power_sensors": [{"entity": "sensor.annat"}]}
    assert funnel.scan_roles_from_discovery(res) == {
        "heat_pump": 1, "battery": 1, "charger": 2, "car": 1,
        "meter": 1, "radiator": 1}
    result = {"devices": [{"kind": "heat_pump", "name": "Hemlig pump"},
                          {"kind": "meter"}, {"kind": "home_assistant"},
                          {"kind": "lock"}, {"kind": "charger"}]}
    # HA självt räknas inte; okänd sort blir "annan enhet", aldrig namnet.
    assert funnel.scan_roles_from_home_search(result) == {
        "heat_pump": 1, "meter": 1, "device": 1, "charger": 1}


def test_ofullstandig_skanning_ljuger_inte_tomt(funnel):
    funnel.record_scan({}, now=1000.0, complete=False)
    p = funnel.payload({}, {}, now=1100.0)
    assert p["scan"] == {"roles": {}, "total": 0, "unknown": {}, "complete": False}
    assert "bevisar inte att inget finns" in funnel.scan_text()
