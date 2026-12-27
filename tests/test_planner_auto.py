"""Molnplaneringen på från början (Emil 2026-12-26): automatisk anonym
påkoppling utan e-post, skuggläge tills ägaren godkänner skarpt, tydlig
avstängning, aldrig fake-success.

Bevisar: skip-fallen (token finns, uttrycklig miljö, EW_PLANNER_AUTO=0,
opt-out, tidigare nej), lyckad anonym registrering sparar "waiting"
(aldrig "active" innan en plan räknats), fel sparar ingenting,
opt-out rensar nyckeln, opt-in kopplar på igen, och att husets
skugg-/skarpläge aldrig rörs av den här vägen."""
import os
import sys

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import ew_settings  # noqa: E402
import planner_auto as pa  # noqa: E402
import planner_status  # noqa: E402
import portal_signup as ps  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})
    for var in ("EW_PLANNER_MODE", "EW_PLANNER_AUTO", "EW_PLANNER_ENDPOINT"):
        monkeypatch.delenv(var, raising=False)


class _Resp:
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self._payload = payload or {}

    def json(self):
        return self._payload


def _ok_post(seen):
    def post(url, json=None, timeout=None):
        seen.update(url=url, json=json)
        return _Resp(200, {"ok": True, "plan": "beta_free",
                           "api_key": "hemlig-nyckel"})
    return post


def _never_post(url, json=None, timeout=None):
    raise AssertionError("ska inte anropas")


def _ensure(post=_never_post, environ=None, logs=None):
    return pa.ensure_connected(
        environ={} if environ is None else environ, post=post,
        house_hash=lambda: "abc123abc123abcd",
        echo=(logs.append if logs is not None else lambda *a: None))


# ---- skip-fall: ägarens nej och uttrycklig miljö respekteras alltid ----

def test_skip_nar_token_redan_finns():
    ew_settings.update(planner_token="finns-redan", planner_mode="remote")
    r = _ensure()
    assert r["reason"] == "already_connected" and r["connected"] is True


@pytest.mark.parametrize("mode", ["local", "shadow", "remote"])
def test_skip_nar_env_mode_ar_uttrycklig(mode):
    r = _ensure(environ={"EW_PLANNER_MODE": mode})
    assert r["reason"] == "env_mode" and r["connected"] is False
    assert ew_settings.get("planner_token") is None


def test_skip_nar_auto_ar_avstangd_i_env():
    r = _ensure(environ={"EW_PLANNER_AUTO": "0"})
    assert r["reason"] == "auto_off"
    assert ew_settings.get("planner_token") is None


def test_skip_vid_opt_out():
    ew_settings.update(planner_opt_out=True)
    r = _ensure()
    assert r["reason"] == "opt_out"
    assert ew_settings.get("planner_token") is None


def test_skip_vid_tidigare_nej_i_skugglage():
    # Bortklickat mejlkort respekteras i skuggläge.
    ew_settings.update(portal_signup={"dismissed": True}, shadow_mode=True)
    r = _ensure()
    assert r["reason"] == "dismissed"
    assert ew_settings.get("planner_token") is None


def test_skarpt_hus_kopplas_trots_bortklickat_mejlkort():
    # Emil 2026-12-27: alla skarpa hus ska ha molnstyrningen på.
    # Det gamla mejlkortet var ett nej till mejl, inte till molnet.
    ew_settings.update(portal_signup={"dismissed": True}, shadow_mode=None)
    seen = {}
    r = _ensure(post=_ok_post(seen))
    assert r["connected"] is True
    assert ew_settings.get("planner_token")


def test_opt_out_stoppar_aven_skarpt_hus():
    # Uttrycklig avstängning vinner alltid, skarpt eller inte.
    ew_settings.update(planner_opt_out=True, shadow_mode=None)
    r = _ensure()
    assert r["reason"] == "opt_out"
    assert ew_settings.get("planner_token") is None


def test_telemetritagg_molnlage():
    assert pa.telemetry_tag(environ={}) == "planner:waiting"
    ew_settings.update(planner_token="x")
    assert pa.telemetry_tag(environ={}) == "planner:connected"
    ew_settings.update(planner_token=None, planner_opt_out=True)
    assert pa.telemetry_tag(environ={}) == "planner:opt_out"


def test_email_dismiss_blockerar_inte_molnet():
    # "Inte nu" på e-postkortet är ett nej till e-post, inte till molnet.
    ew_settings.update(portal_signup={"email_dismissed": True})
    seen = {}
    r = _ensure(post=_ok_post(seen))
    assert r["connected"] is True


def test_registrerad_med_epost_kopplas_pa():
    # E-postregistrering sätter dismissed=True men med nyckel: ett ja.
    ew_settings.update(portal_signup={
        "api_key": "gammal-nyckel", "plan": "beta_free",
        "email": "test@example.se", "dismissed": True})
    seen = {}
    r = _ensure(post=_ok_post(seen))
    assert r["connected"] is True
    assert ew_settings.get("portal_signup")["email"] == "test@example.se"


# ---- lyckad anonym påkoppling: waiting, aldrig active ----

def test_anonym_registrering_sparar_waiting_inte_active():
    seen, logs = {}, []
    ew_settings.update(shadow_mode=True)
    r = _ensure(post=_ok_post(seen), logs=logs)
    assert seen["url"] == \
        "https://energywizzard.profitalgos.com/planner/register"
    assert seen["json"] == {"house_hash": "abc123abc123abcd"}  # ingen e-post
    assert r == {"ok": True, "connected": True, "status": "waiting",
                 "plan": "beta_free"}
    assert ew_settings.get("planner_token") == "hemlig-nyckel"
    assert ew_settings.get("planner_mode") == "remote"
    assert ew_settings.get("planner_url") == \
        "https://energywizzard.profitalgos.com/planner"
    assert ew_settings.get("planner_status") == "waiting"
    assert ew_settings.get("planner_auto") is True
    assert ew_settings.get("portal_signup") == {
        "api_key": "hemlig-nyckel", "plan": "beta_free", "email": None,
        "dismissed": True, "anonymous": True}
    # Skuggläget orört, nyckeln varken i svar eller logg.
    assert ew_settings.get("shadow_mode") is True
    assert "hemlig-nyckel" not in str(r)
    assert "hemlig-nyckel" not in " ".join(logs)
    # Rättighet/status stämmer: påslagen men ingen plan räknad än.
    assert ps.entitled() is True
    st = planner_status.cloud_status(ew_settings.get, environ={},
                                     shadow_house=True)
    assert st["state"] == "waiting" and st["opt_out"] is False
    assert st["auto"] is True and st["entitled"] is True
    assert st["auto_pending"] is False


def test_endpoint_ur_env():
    seen = {}
    _ensure(post=_ok_post(seen),
            environ={"EW_PLANNER_ENDPOINT": "https://exempel.se/planner/"})
    assert seen["url"] == "https://exempel.se/planner/register"
    assert ew_settings.get("planner_url") == "https://exempel.se/planner"


# ---- fel: ingenting sparas, ärlig status ----

@pytest.mark.parametrize("post", [
    lambda url, json=None, timeout=None: _Resp(500, {}),
    lambda url, json=None, timeout=None: _Resp(200, {"ok": True}),
    lambda url, json=None, timeout=None: (_ for _ in ()).throw(
        ConnectionError("nere")),
])
def test_fel_sparar_ingenting(post):
    ew_settings.update(shadow_mode=True)
    r = _ensure(post=post)
    assert r["ok"] is False and r["connected"] is False
    assert r["status"] == "error"
    assert ew_settings.get("planner_token") is None
    assert ew_settings.get("planner_status") is None
    assert ew_settings.get("portal_signup") is None
    assert ew_settings.get("shadow_mode") is True


# ---- opt-out / opt-in ----

def test_opt_out_rensar_nyckel_och_status():
    seen = {}
    _ensure(post=_ok_post(seen))
    ew_settings.update(shadow_mode=True)
    r = pa.opt_out(echo=lambda *a: None)
    assert r["opt_out"] is True
    assert ew_settings.get("planner_opt_out") is True
    assert ew_settings.get("planner_token") is None
    assert ew_settings.get("planner_mode") == "local"
    assert ew_settings.get("planner_status") == "inactive"
    assert ew_settings.get("shadow_mode") is True  # skuggläget orört
    # Avstängt är avstängt överallt: ingen rättighet, ingen aktiv status.
    assert ps.entitled() is False
    st = planner_status.cloud_status(ew_settings.get, environ={})
    assert st["state"] == "inactive" and st["active"] is False
    assert st["opt_out"] is True and st["entitled"] is False
    assert st["auto_pending"] is False
    # Och automatiken kopplar inte på igen bakom ryggen på ägaren.
    assert _ensure()["reason"] == "opt_out"


def test_opt_in_kopplar_pa_igen():
    ew_settings.update(planner_opt_out=True,
                       portal_signup={"dismissed": True})
    seen = {}
    r = pa.opt_in(environ={}, post=_ok_post(seen),
                  house_hash=lambda: "abc123abc123abcd",
                  echo=lambda *a: None)
    assert r["connected"] is True and r["status"] == "waiting"
    assert ew_settings.get("planner_opt_out") is False
    assert ew_settings.get("planner_token") == "hemlig-nyckel"


def test_opt_in_fel_ar_arligt():
    ew_settings.update(planner_opt_out=True)
    r = pa.opt_in(environ={},
                  post=lambda url, json=None, timeout=None: _Resp(503, {}),
                  house_hash=lambda: "abc123abc123abcd",
                  echo=lambda *a: None)
    assert r["ok"] is False and r["status"] == "error"
    assert ew_settings.get("planner_token") is None


# ---- status: auto_pending bara när den verkligen försöker ----

def test_auto_pending_bara_nar_automatiken_forsoker():
    st = planner_status.cloud_status(ew_settings.get, environ={})
    assert st["state"] == "inactive" and st["auto_pending"] is True
    ew_settings.update(portal_signup={"dismissed": True})
    st = planner_status.cloud_status(ew_settings.get, environ={})
    assert st["auto_pending"] is False
    st = planner_status.cloud_status(
        ew_settings.get, environ={"EW_PLANNER_AUTO": "0"})
    assert st["auto_pending"] is False
    st = planner_status.cloud_status(
        ew_settings.get, environ={"EW_PLANNER_MODE": "local"})
    assert st["auto_pending"] is False and st["env_locked"] is True


# ---- bakgrundstrådens backoff ----

def test_bakgrund_forsoker_igen_med_backoff_tills_kopplad():
    results = iter([
        {"ok": False, "connected": False, "status": "error"},
        {"ok": False, "connected": False, "status": "error"},
        {"ok": False, "connected": False, "status": "error"},
        {"ok": False, "connected": False, "status": "error"},
        {"ok": False, "connected": False, "status": "error"},
        {"ok": True, "connected": True, "status": "waiting"},
    ])
    sleeps = []
    r = pa.run_forever(ensure=lambda echo=None: next(results),
                       sleep=sleeps.append, echo=lambda *a: None)
    assert r["connected"] is True
    assert sleeps == [60, 300, 900, 3600, 3600]


def test_bakgrund_avslutas_vid_opt_out():
    sleeps = []
    r = pa.run_forever(
        ensure=lambda echo=None: {"ok": False, "connected": False,
                                  "status": "skipped", "reason": "opt_out"},
        sleep=sleeps.append, echo=lambda *a: None)
    assert r["reason"] == "opt_out" and sleeps == []
