"""Aktiv/skarp som standard, skuggläge som uttryckligt val
(Emil 2026-12-27, samordnat med Homey 0.7.14).

Godkänn-kortets standardknapp sparar, provskriver (befintlig
verifieringsväg: skriv, läs tillbaka, återställ) och slår på skarp
styrning automatiskt först vid grön bakgrundsverifiering + grönt
prov. Skugglägesknappen sparar uttryckligt val med provenance.
Befintliga hus rörs inte: skuggläge förblir skuggläge utan eget
aktiv-tryck, skarpt hus förblir skarpt oavsett knapp, gammal klient
utan mode får skuggläge som dess knapp lovade.
"""
import asyncio
import importlib.util
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))

import home_search as hs  # noqa: E402
import verification  # noqa: E402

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
            "webdashboard_app_aktiv", ROOT / "webdashboard" / "app.py")
        wd = importlib.util.module_from_spec(spec)
        sys.modules["webdashboard_app_aktiv"] = wd
        spec.loader.exec_module(wd)
    finally:
        os.chdir(cwd)
    hc = tmp_path / "house_config.yaml"
    hc.write_text('house_id: "nyinstallation"\n', encoding="utf-8")
    monkeypatch.setattr(wd, "HOUSE_CONFIG_FILE", str(hc))
    monkeypatch.setenv("HOUSE_CONFIG_WRITABLE", "1")
    cookie = {wd.AUTH.cookie: wd.AUTH.sign(int(time.time()) + 3600,
                                           "owner", "owner")}
    monkeypatch.delenv("SHADOW_MODE", raising=False)
    monkeypatch.setattr(verification, "collect_facts",
                        lambda cfg=None: {"fuse_chosen_a": 20})
    # Bevakningstråden avstängd i testerna: domen stäms av manuellt
    # via _reconcile_sharp_probe, annars kan en tråd från förra
    # testet skriva kvitto i nästa tests inställningsfil (CI-race).
    monkeypatch.setattr(wd, "_watch_sharp_probe", lambda: None)
    yield wd, ew_settings, hc, cookie, monkeypatch


def _approve(wd, cookie, mode="active"):
    result = hs.search_home(ha_devices=hs.ha_candidates(DISCOVERY))
    wd._cache_home_search(result, DISCOVERY)
    rows = [{"id": r["id"], "owner": r["owner"], "sources": r["sources"],
             "kind": r["kind"], "name": r["name"]}
            for r in result["approval"]["recommended"]]
    body = {"devices": rows}
    if mode is not None:
        body["mode"] = mode
    return asyncio.run(wd.api_home_search_approve_all(_Req(body, cookie)))


def test_aktiv_standard_gron_verifiering_utan_prov_blir_skarpt(env):
    """Ny godkänn med aktiv-standard + grön bakgrundsverifiering +
    ingen provskrivning för utrustningen: skarp styrning på direkt,
    kvitto sparat, provenance aktiv. Aldrig lås/larm/garage i
    sparad config."""
    wd, ew_settings, hc, cookie, monkeypatch = env
    monkeypatch.setattr(wd, "_system_test_tests", lambda: [])
    r = _approve(wd, cookie, "active")
    assert r["ok"] is True and r["equipment_saved"] is True
    assert r["activation"]["state"] == "sharp"
    assert r["shadow"] is False
    assert not ew_settings.get("shadow_mode")
    assert ew_settings.get("sharp_verification")
    assert ew_settings.get("shadow_choice")["mode"] == "active"
    assert ew_settings.get("shadow_choice")["explicit"] is True
    assert "aktiv styrning är på" in r["why"]
    text = hc.read_text(encoding="utf-8")
    for forbidden in ("lock.", "alarm_control_panel", "garage"):
        assert forbidden not in text


def test_aktiv_standard_provskrivning_gron_slar_pa_skarpt(env):
    """Provskrivning finns: huset stannar i skuggläge under provet
    och slås på skarpt först när domen är grön (befintlig
    _reconcile_sharp_probe-väg, ingen ny skrivväg)."""
    wd, ew_settings, _hc, cookie, monkeypatch = env
    monkeypatch.setattr(wd, "_system_test_tests",
                        lambda: [{"id": "heatpump", "eligible": True}])
    monkeypatch.setattr(wd, "_request_system_test",
                        lambda picked: (True, "", 200))
    r = _approve(wd, cookie, "active")
    assert r["activation"]["state"] == "probing"
    assert r["shadow"] is True
    assert ew_settings.get("shadow_mode") is True
    assert not ew_settings.get("sharp_verification")
    monkeypatch.setattr(wd, "_system_test_snapshot", lambda: (
        {"state": "done", "summary": "ok", "reads": [],
         "steps": [{"id": "heatpump", "name": "Värmepump",
                    "ok": True, "note": "ok"}]}, False))
    result = wd._reconcile_sharp_probe()
    assert result["state"] == "passed"
    assert not ew_settings.get("shadow_mode")
    assert ew_settings.get("sharp_verification")


def test_aktiv_standard_rod_provskrivning_ej_skarpt_arligt(env):
    """Rött prov: aldrig skarpt, skuggläget kvar, felet synligt."""
    wd, ew_settings, _hc, cookie, monkeypatch = env
    monkeypatch.setattr(wd, "_system_test_tests",
                        lambda: [{"id": "heatpump", "eligible": True}])
    monkeypatch.setattr(wd, "_request_system_test",
                        lambda picked: (True, "", 200))
    r = _approve(wd, cookie, "active")
    assert r["activation"]["state"] == "probing"
    monkeypatch.setattr(wd, "_system_test_snapshot", lambda: (
        {"state": "done", "summary": "fel", "reads": [],
         "steps": [{"id": "heatpump", "name": "Värmepump",
                    "ok": False, "note": "svarar inte"}]}, False))
    result = wd._reconcile_sharp_probe()
    assert result["state"] == "failed" and result["error"]
    assert ew_settings.get("shadow_mode") is True
    assert not ew_settings.get("sharp_verification")


def test_aktiv_standard_blockerad_verifiering_stannar_i_skugglage(env):
    """Blockerande post (ovald säkring): aktiv-trycket sparar men
    startar inte skarpt, och säger vad som saknas."""
    wd, ew_settings, _hc, cookie, monkeypatch = env
    monkeypatch.setattr(verification, "collect_facts",
                        lambda cfg=None: {})
    monkeypatch.setattr(wd, "_system_test_tests", lambda: [])
    r = _approve(wd, cookie, "active")
    assert r["ok"] is True and r["equipment_saved"] is True
    assert r["activation"]["state"] == "blocked"
    assert r["activation"]["blocked"]
    assert r["shadow"] is True
    assert ew_settings.get("shadow_mode") is True
    assert not ew_settings.get("sharp_verification")
    assert "kunde inte startas än" in r["why"]


def test_skugglagesval_ingen_auto_skarp_provenance(env):
    """Uttryckligt skugglägesval: shadow på, ingen provskrivning,
    inget kvitto, provenance explicit shadow."""
    wd, ew_settings, _hc, cookie, monkeypatch = env
    called = []
    monkeypatch.setattr(wd, "_system_test_tests",
                        lambda: called.append(1) or [])
    r = _approve(wd, cookie, "shadow")
    assert r["ok"] is True and r["shadow"] is True
    assert r["activation"] is None
    assert ew_settings.get("shadow_mode") is True
    assert not ew_settings.get("sharp_verification")
    choice = ew_settings.get("shadow_choice")
    assert choice["mode"] == "shadow" and choice["explicit"] is True
    assert "som du valde" in r["why"]
    assert not called          # ingen auto-provskrivning


def test_gammal_klient_utan_mode_far_skugglage_som_lovat(env):
    """Utan mode (gammal knapp lovade skuggläge): aldrig aktivt
    bakom ryggen på texten, ingen provenance påhittad."""
    wd, ew_settings, _hc, cookie, monkeypatch = env
    monkeypatch.setattr(wd, "_system_test_tests", lambda: [])
    r = _approve(wd, cookie, None)
    assert r["shadow"] is True
    assert ew_settings.get("shadow_mode") is True
    assert not ew_settings.get("sharp_verification")
    assert not ew_settings.get("shadow_choice")


def test_befintligt_skugglage_flippas_inte_utan_aktivtryck(env):
    """Hus med shadow_mode=True idag (gammal standard eller val):
    skuggläges-/legacy-tryck lämnar det i skuggläge; bara eget
    aktiv-tryck kan lämna det."""
    wd, ew_settings, _hc, cookie, monkeypatch = env
    ew_settings.update(shadow_mode=True)
    monkeypatch.setattr(wd, "_system_test_tests", lambda: [])
    r = _approve(wd, cookie, None)
    assert r["shadow"] is True
    assert ew_settings.get("shadow_mode") is True
    assert not ew_settings.get("sharp_verification")


def test_befintligt_skarpt_hus_rors_inte_av_knapparna(env):
    """Skarpt hus med kvitto: varken aktiv- eller skugglägesknappen
    i godkänn-kortet ändrar läget (avstängda enheter slås inte på,
    skarpt stängs inte av av ett godkänn-tryck)."""
    wd, ew_settings, _hc, cookie, monkeypatch = env
    ew_settings.update(sharp_verification={"fingerprint": "x",
                                           "user": "owner", "ts": 1})
    monkeypatch.setattr(wd, "_system_test_tests", lambda: [])
    r = _approve(wd, cookie, "shadow")
    assert r["shadow"] is False
    assert not ew_settings.get("shadow_mode")
    assert "redan på och är oförändrad" in r["why"]


def test_angra_aterstaller_lage_och_provenance(env):
    wd, ew_settings, hc, cookie, monkeypatch = env
    before = hc.read_text(encoding="utf-8")
    monkeypatch.setattr(wd, "_system_test_tests", lambda: [])
    _approve(wd, cookie, "shadow")
    assert ew_settings.get("shadow_choice")
    r = asyncio.run(wd.api_home_search_restore(_Req({}, cookie)))
    assert r["ok"] is True
    assert hc.read_text(encoding="utf-8") == before
    assert not ew_settings.get("shadow_mode")
    assert not ew_settings.get("shadow_choice")


def test_angra_efter_aktiv_aktivering_tar_bort_kvitto(env):
    wd, ew_settings, hc, cookie, monkeypatch = env
    monkeypatch.setattr(wd, "_system_test_tests", lambda: [])
    r = _approve(wd, cookie, "active")
    assert r["activation"]["state"] == "sharp"
    assert ew_settings.get("sharp_verification")
    asyncio.run(wd.api_home_search_restore(_Req({}, cookie)))
    assert not ew_settings.get("sharp_verification")
    assert not ew_settings.get("shadow_mode")


def test_ui_aktiv_standard_skugglage_val_wd_och_ewapp():
    wd_js = (ROOT / "webdashboard" / "static" / "app.js").read_text(
        encoding="utf-8")
    ew_js = (ROOT / "ewapp" / "static" / "app.js").read_text(
        encoding="utf-8")
    for js in (wd_js, ew_js):
        assert "Ett tryck sparar allt och startar aktiv styrning" in js
        assert "Spara och starta i skuggläge i stället" in js
        assert "Aktiv styrning är standard" in js
        assert "startar i skuggläge" not in js.replace(
            "Spara och starta i skuggläge i stället", "")
    # Aktiv-knappen före skugglägesvalet i båda korten.
    assert wd_js.index("approveallbtn") < wd_js.index("approveshadowbtn")
    assert ew_js.index('id="approveall"') < ew_js.index('id="approveshadow"')


def test_allowlist_las_larm_garage_orord():
    """Befintlig allowlist/blocklist rörs inte av aktiv-standard:
    adaptermotorn filtrerar fortfarande lock/alarm/garage."""
    src = (ROOT / "smartbox" / "adapter_engine.py").read_text(
        encoding="utf-8")
    assert "_FORBIDDEN" in src and "lock|alarm|garage" in src
