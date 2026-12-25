"""Punkt 2 (2026-12-25): skannat men inget sparat fastnade fortfarande.

Hus: Jönköping 639d0a4b (bara elmätare), Tumba c01fceaf (pump+sol+
batteri+mätare, inget sparat), Karmėlava 19cbe914, Pucioasa 0df79a13,
Bocholtz 1730fe83 (delvis sparat, mätare kvar).

Rotorsaker som bevisas här:
1. Osäker-enda (generisk elmätare utan värde/profil): godkänn-planen
   har 0 rekommenderade, och Översikt/ewapp-kortet hade INGEN
   sparknapp — bara pekare till Inställningar. I Inställningar föll
   samma mätare i ihopfällda "okända" (isNoise: ingen profil + kan
   inte styra), trots Bocholtz-fixens osäker-med-knapp i planen.
2. Delvis sparat (bil+laddbox, elmätare osparad): kortets grind
   krävde "utrustning" saknas, så elmätaren blev osynlig vid
   återöppning. Nu räcker "lastmatare" + osparad rad i senaste
   sökningen, utan omskanning.
3. Mätare-enda sparad: "utrustning" saknas för evigt (mätare styr
   inget), så samma elmätare erbjöds att spara om och om igen.
   Nu märks redan sparat live (already_saved) och erbjuds aldrig
   igen; spar-tryck på redan sparad enhet är idempotent utan
   omskrivning.
4. HA-påminnelsen delade sent_at med webbkortet: notisen släckte
   kortet för alltid. Nu separat notified_at; kortet lever tills
   svar/avstående.
"""
import asyncio
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))

import home_search as hs  # noqa: E402
import onboarding_reminder as orem  # noqa: E402

METER_GENERIC = {
    "power_meter": {"driver": "generic", "name": "P1", "maker": None,
                    "power_w": None,
                    "entities": {"power_w": "sensor.p1_effekt"}},
    "cars": [], "chargers": []}
METER_OK = {
    "power_meter": {"driver": "tibber_pulse", "name": "Tibber Pulse",
                    "maker": "Tibber", "power_w": 900,
                    "entities": {"power_w": "sensor.pulse_effekt"}},
    "cars": [], "chargers": []}
CAR_CHARGER_METER = {
    "power_meter": dict(METER_GENERIC["power_meter"]),
    "cars": [{"name": "BYD Atto 2", "maker": "BYD", "soc_state": 60,
              "entities": {"soc": "sensor.byd_soc"}}],
    "chargers": [{"name": "NexBlue", "maker": "NexBlue", "power_w": 0,
                  "entities": {"power": "sensor.nexblue_effekt"}}]}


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
            "webdashboard_app_fastnat", ROOT / "webdashboard" / "app.py")
        wd = importlib.util.module_from_spec(spec)
        sys.modules["webdashboard_app_fastnat"] = wd
        spec.loader.exec_module(wd)
    finally:
        os.chdir(cwd)
    hc = tmp_path / "house_config.yaml"
    hc.write_text('house_id: "jonkoping"\n', encoding="utf-8")
    monkeypatch.setattr(wd, "HOUSE_CONFIG_FILE", str(hc))
    monkeypatch.setenv("HOUSE_CONFIG_WRITABLE", "1")
    import time as _t
    cookie = {"ew_web": wd.AUTH.sign(int(_t.time()) + 3600, "owner", "owner")}
    yield wd, ew_settings, hc, cookie


def _scan(wd, discovery):
    result = hs.search_home(ha_devices=hs.ha_candidates(discovery))
    wd._cache_home_search(result, discovery)
    return result


def _last(wd, cookie):
    return asyncio.run(wd.api_home_search_last(_Req(cookies=cookie)))


def test_osaker_enda_matare_har_sparvag_och_sparas(env):
    """Jönköping-formen: generisk mätare utan värde = 0 rekommenderade,
    1 osäker. Owner-trycket (knappen som nu finns på Översikt/ewapp)
    sparar den i skuggläge; efteråt märks den already_saved."""
    import yaml
    wd, ew_settings, hc, cookie = env
    result = _scan(wd, METER_GENERIC)
    plan = result["approval"]
    assert not plan["recommended"] and len(plan["uncertain"]) == 1
    row = plan["uncertain"][0]
    assert row["kind"] == "meter"
    r = asyncio.run(wd.api_home_search_owner_choice(_Req(
        {"device_id": row["id"], "owner": "ha", "sources": ["ha"],
         "kind": "meter", "name": row["name"]}, cookie)))
    assert r["ok"] is True and r["shadow"] is True
    cfg = yaml.safe_load(hc.read_text(encoding="utf-8"))
    assert cfg["power_meter"]["entities"]["power_w"] == "sensor.p1_effekt"
    # Mätare styr inget: utrustning saknas ärligt kvar, men mätaren
    # erbjuds aldrig igen vid återöppning (ingen loop).
    assert "utrustning" in [m["id"] for m in r["onboarding_missing"]]
    assert "lastmatare" not in [m["id"] for m in r["onboarding_missing"]]
    last = _last(wd, cookie)
    assert last["approval"]["remaining"] == 0
    assert last["approval"]["uncertain"][0]["already_saved"] is True
    assert last["approval"]["already_saved"][0]["kind"] == "meter"


def test_redan_sparad_enhet_idempotent_utan_omskrivning(env):
    wd, ew_settings, hc, cookie = env
    result = _scan(wd, METER_OK)
    row = result["approval"]["recommended"][0]
    body = {"devices": [{"id": row["id"], "owner": "ha",
                         "sources": ["ha"], "kind": "meter",
                         "name": row["name"]}]}
    r1 = asyncio.run(wd.api_home_search_approve_all(_Req(body, cookie)))
    assert r1["ok"] is True and r1["approved"] == 1
    text1 = hc.read_text(encoding="utf-8")
    snap1 = ew_settings.get("home_search_snapshot")
    r2 = asyncio.run(wd.api_home_search_approve_all(_Req(body, cookie)))
    assert r2["ok"] is True and r2["approved"] == 0
    assert r2["already_saved"] and r2["already_saved"][0]["kind"] == "meter"
    assert hc.read_text(encoding="utf-8") == text1      # ingen omskrivning
    assert ew_settings.get("home_search_snapshot") == snap1  # ångra orörd


def test_delvis_sparat_matare_kvar_syns_vid_ateroppning(env):
    """Bocholtz-formen: bil+laddbox sparade, generisk elmätare osäker
    kvar. Senaste sökningen (utan omskanning) visar mätaren som
    osparad och onboarding säger lastmatare — kortets grind."""
    wd, ew_settings, hc, cookie = env
    result = _scan(wd, CAR_CHARGER_METER)
    plan = result["approval"]
    rec_kinds = {r["kind"] for r in plan["recommended"]}
    assert {"car", "charger"} <= rec_kinds
    rows = [{"id": r["id"], "owner": r["owner"], "sources": r["sources"],
             "kind": r["kind"], "name": r["name"]}
            for r in plan["recommended"]]
    r = asyncio.run(wd.api_home_search_approve_all(
        _Req({"devices": rows}, cookie)))
    assert r["ok"] is True
    missing = [m["id"] for m in r["onboarding_missing"]]
    assert "utrustning" not in missing and "lastmatare" in missing
    last = _last(wd, cookie)
    remaining = [x for key in ("recommended", "uncertain")
                 for x in last["approval"][key] if not x["already_saved"]]
    assert [x["kind"] for x in remaining] == ["meter"]
    # Och mätaren går att spara därifrån med ett tryck.
    m = remaining[0]
    r2 = asyncio.run(wd.api_home_search_owner_choice(_Req(
        {"device_id": m["id"], "owner": "ha", "sources": ["ha"],
         "kind": "meter", "name": m["name"]}, cookie)))
    assert r2["ok"] is True
    assert "lastmatare" not in [x["id"] for x in r2["onboarding_missing"]]


def test_ha_notis_slacker_inte_webbkortet(env, monkeypatch):
    """Pucioasa-formen: HA-notisen skickad ≠ kortet stängt. Kortet
    (decide due) lever tills svar/avstående; notisen går en gång."""
    wd, ew_settings, hc, cookie = env
    import time
    sent = []
    # Installerad för 2 dygn sedan, inget sparat.
    import funnel
    funnel.record_step("installed", now=time.time() - 2 * 86400)
    st = orem.status({})
    assert st["due"] is True and st["reason"] == "utrustning"
    noon = time.time()
    # maybe_notify kräver dagtid; injicera send_fn och tvinga timme.
    monkeypatch.setattr(orem.time, "localtime",
                        lambda ts=None: type("t", (), {"tm_hour": 12})())
    assert orem.maybe_notify({}, now=noon,
                             send_fn=lambda: sent.append(1) or True) is True
    assert sent == [1]
    assert orem.status({})["due"] is True        # kortet lever kvar
    assert orem.maybe_notify({}, now=noon,
                             send_fn=lambda: sent.append(1) or True) is False
    assert sent == [1]                           # notisen en gång
    orem.dismiss()
    assert orem.status({})["due"] is False       # avstående stänger


def test_ui_knapp_har_osakra_och_grind_lastmatare():
    """UI-bevis (samma form som test_godkann_spara): Översikt + ewapp
    har Spara ändå-knapp per osäker enhet, grinden släpper igenom
    lastmatare, redan sparat filtreras, Inställningar gömmer inte
    känd sort som brus och delar inte auto-skanningsflagga."""
    js = (ROOT / "webdashboard" / "static" / "app.js").read_text(
        encoding="utf-8")
    assert "approve-save-anyway" in js
    assert 'api/home-search/owner' in js
    assert 'm.id === "lastmatare"' in js
    assert "already_saved" in js
    assert "_ewSettingsScanDone" in js
    assert "KNOWN_KINDS" in js
    ew = (ROOT / "ewapp" / "static" / "app.js").read_text(encoding="utf-8")
    assert "approve-save-anyway" in ew
    assert "approve-owner" in ew
    assert '"lastmatare"' in ew
    assert "already_saved" in ew
    # Ingen återvändsgränd kvar: osäkra pekas inte längre bort.
    assert "knapp under Inställningar" not in js.split("mountApproveCard")[1].split("mountOnboardingReminder")[0]
    assert "Spara ändå i skuggläge-knapp där" not in ew
