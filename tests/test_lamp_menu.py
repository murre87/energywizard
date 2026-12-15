"""Lampmeny med grupper och scheman (#889): premium kopplad till registreringen, scheman
exekveras lokalt, handredigerad lights-konfig läses in utan att skrivas över blint."""
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import ew_settings  # noqa: E402
import lamp_menu as lm  # noqa: E402

TZ = ZoneInfo("Europe/Stockholm")
LAT, LON = 57.78, 14.16          # Jönköping


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})


def _cfg():
    return {"groups": [
        {"id": "windows", "name": "Fönsterlampor", "entities": ["light.fonsterlampor", "switch.shelly"],
         "schedules": [{"id": "kvall", "action": "on", "trigger": "sunset", "offset_min": -15},
                       {"id": "natt", "action": "off", "trigger": "time", "time": "23:00"}]},
        {"id": "up", "name": "Uppe", "entities": ["light.trapp"], "schedules": []}],
        "night_skip": {"entity": "light.charlie", "from": 18, "to": 8},
        "skip": ["light.gammal"]}


def test_premiumgrind():
    assert lm.authorize("owner", True) is None
    assert lm.authorize("owner", False)[0] == 403
    assert lm.authorize("family", True)[0] == 403
    assert lm.authorize("guest", True)[0] == 403


def test_handredigerad_konfig_lases_in():
    ew_settings.update(lights={"windows_group": ["light.fonsterlampor", "switch.shelly"],
                               "up": ["light.trapp"],
                               "night_skip": {"entity": "light.charlie", "from": 18, "to": 8},
                               "skip": ["light.gammal"]})
    cfg = lm.load()
    assert [g["id"] for g in cfg["groups"]] == ["windows", "up"]
    assert cfg["groups"][0]["entities"] == ["light.fonsterlampor", "switch.shelly"]
    assert cfg["night_skip"]["entity"] == "light.charlie"
    assert cfg["skip"] == ["light.gammal"]
    # inläsning skriver ingenting
    assert ew_settings.get(lm.KEY) is None


def test_spara_speglar_legacy_och_bevarar_ovrigt():
    ew_settings.update(lights={"windows_group": "light.gammal_grupp", "away_note": "behåll mig"})
    saved = lm.save(_cfg())
    assert lm.load() == saved
    lights = ew_settings.get("lights")
    assert lights["windows_group"] == ["light.fonsterlampor", "switch.shelly"]
    assert lights["up"] == ["light.trapp"]
    assert lights["night_skip"]["entity"] == "light.charlie"
    assert lights["away_note"] == "behåll mig"


def test_ogiltiga_varden_avvisas():
    with pytest.raises(lm.LampError):
        lm.normalize({"groups": [{"id": "x", "entities": [], "schedules": [
            {"trigger": "time", "time": "25:99"}]}]})
    cfg = lm.normalize({"groups": [{"id": "x", "entities": ["sensor.temp", "light.ok", "light.ok"]}]})
    assert cfg["groups"][0]["entities"] == ["light.ok"]


def test_soltider_jonkoping_december():
    sunrise, sunset = lm.sun_times(datetime(2026, 12, 15, tzinfo=TZ).date(), LAT, LON, TZ)
    assert 8 <= sunrise.hour <= 9
    assert sunset.hour == 15


def test_schema_fast_tid_och_sol():
    cfg = lm.normalize(_cfg())
    sunset = lm.sun_times(datetime(2026, 12, 15, tzinfo=TZ).date(), LAT, LON, TZ)[1]
    due_sun = lm.due(cfg, sunset.replace(second=0) , LAT, LON, {})
    assert [k for k, _, _ in due_sun] == ["windows:kvall"]
    due_night = lm.due(cfg, datetime(2026, 12, 15, 23, 0, tzinfo=TZ), LAT, LON, {})
    assert [k for k, _, _ in due_night] == ["windows:natt"]
    # samma dag igen: körs inte två gånger
    assert lm.due(cfg, datetime(2026, 12, 15, 23, 5, tzinfo=TZ), LAT, LON,
                  {"windows:natt": "2026-12-15"}) == []
    # omstart 10 min efter: fångas upp
    assert [k for k, _, _ in lm.due(cfg, datetime(2026, 12, 15, 23, 10, tzinfo=TZ), LAT, LON, {})] == ["windows:natt"]


def test_kor_schema_lokalt_bara_registrerad():
    lm.save(_cfg())
    sent = []
    states = {"light.fonsterlampor": {"attributes": {"entity_id": ["light.a", "light.charlie", "light.gammal"]}}}
    now = datetime(2026, 12, 15, 23, 0, tzinfo=TZ)
    assert lm.run_due(now, states, lambda e, a: sent.append((e, a)), LAT, LON, is_registered=False) == []
    assert sent == []
    done = lm.run_due(now, states, lambda e, a: sent.append((e, a)), LAT, LON, is_registered=True)
    assert done == ["windows:natt"]
    assert sent == [(["light.a", "light.charlie", "switch.shelly"], "off")]
    # omstart samma kväll: körhistoriken överlever, inget dubbelkommando
    assert lm.run_due(now, states, lambda e, a: sent.append((e, a)), LAT, LON, is_registered=True) == []


def test_night_skip_vid_tandning():
    cfg = _cfg()
    cfg["groups"][0]["schedules"] = [{"id": "kvall", "action": "on", "trigger": "time", "time": "19:00"}]
    lm.save(cfg)
    sent = []
    states = {"light.fonsterlampor": {"attributes": {"entity_id": ["light.a", "light.charlie"]}}}
    lm.run_due(datetime(2026, 12, 15, 19, 0, tzinfo=TZ), states,
               lambda e, a: sent.append((e, a)), LAT, LON, is_registered=True)
    assert sent == [(["light.a", "switch.shelly"], "on")]


def test_adminflagga_laser_upp_utan_registrering():
    import portal_signup
    # oregistrerad utan flagga: låst med förklaring
    assert portal_signup.state()["entitled"] is False
    assert lm.authorize("owner")[0] == 403
    # adminflagga i konfigfilen: upplåst, men family/guest fortsatt utan inställningsrätt
    ew_settings.update(premium_admin=True)
    st = portal_signup.state()
    assert st["admin"] is True and st["registered"] is False and st["entitled"] is True
    assert lm.registered() is True
    assert lm.authorize("owner") is None
    assert lm.authorize("family")[0] == 403
    assert lm.authorize("guest")[0] == 403
    # scheman körs för admin
    lm.save(_cfg())
    sent = []
    states = {"light.fonsterlampor": {"attributes": {"entity_id": ["light.a"]}}}
    done = lm.run_due(datetime(2026, 12, 15, 23, 0, tzinfo=TZ), states,
                      lambda e, a: sent.append((e, a)), LAT, LON)
    assert done == ["windows:natt"] and sent
    # bara exakt true räknas, strängen "true" låser inte upp
    ew_settings.update(premium_admin="true")
    assert portal_signup.entitled() is False
    assert lm.authorize("owner")[0] == 403


def test_registrerad_upplast_utan_adminflagga():
    import portal_signup
    ew_settings.update(portal_signup={"email": "a@b.se", "plan": "beta_free", "api_key": "x"})
    st = portal_signup.state()
    assert st["registered"] is True and st["admin"] is False and st["entitled"] is True
    assert "api_key" not in st
    assert lm.authorize("owner") is None


def test_appknappar_standard_och_val():
    # utan val: gamla beteendet fönster + uppe
    ew_settings.update(lights={"windows_group": ["light.fonsterlampor"], "up": ["light.trapp"]})
    assert lm.load()["app_buttons"] == ["windows", "up"]
    # eget val sparas och läses tillbaka; okända grupper filtreras bort
    cfg = _cfg()
    cfg["groups"].append({"id": "ute", "name": "Ute", "entities": ["light.ute"], "schedules": []})
    cfg["app_buttons"] = ["ute", "windows", "finns_inte"]
    saved = lm.save(cfg)
    assert saved["app_buttons"] == ["ute", "windows"]
    assert lm.load()["app_buttons"] == ["ute", "windows"]
    # tomt val = inga gruppknappar i appen
    cfg["app_buttons"] = []
    assert lm.save(cfg)["app_buttons"] == []


def test_lampor_egen_flik_i_wd():
    app_js = open(os.path.join(ROOT, "webdashboard/static/app.js"), encoding="utf-8").read()
    app_py = open(os.path.join(ROOT, "webdashboard/app.py"), encoding="utf-8").read()
    assert '"id": "lampor", "name": "Lampor"' in app_py
    assert 'id === "lampor"' in app_js and "renderLampor" in app_js
    assert "Knappar i appen" in app_js and "lampappbtn" in app_js
