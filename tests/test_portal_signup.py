"""Kundportal-registreringen (smartbox/portal_signup.py): frivillig, nyckeln lämnas aldrig ut,
kortet döljs för registrerade/bortklickade. Grunden fungerar utan registrering."""
import os
import sys

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import ew_settings  # noqa: E402
import portal_signup as ps  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})
    monkeypatch.setattr(ps.telemetry, "house_hash", lambda: "abc123abc123abcd")


class _Resp:
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self.ok = status < 400
        self._payload = payload or {}

    def json(self):
        return self._payload


def test_state_utan_registrering():
    assert ps.state() == {"registered": False, "admin": False, "entitled": False,
                          "email": None, "plan": None, "dismissed": False,
                          "email_dismissed": False, "opt_out": False}


def test_register_sparar_nyckel_men_visar_den_aldrig(monkeypatch):
    seen = {}

    def fake_post(url, json=None, timeout=None):
        seen.update(url=url, json=json)
        return _Resp(200, {"ok": True, "plan": "beta_free", "api_key": "hemlig-nyckel"})

    monkeypatch.setattr(ps.requests, "post", fake_post)
    st = ps.register("  Test@Example.SE ")
    assert seen["url"].endswith("/register")
    assert seen["json"] == {"house_hash": "abc123abc123abcd", "email": "test@example.se"}
    assert st == {"registered": True, "admin": False, "entitled": True,
                  "email": "test@example.se", "plan": "beta_free", "dismissed": True,
                  "email_dismissed": False, "opt_out": False}
    assert "hemlig-nyckel" not in str(st)
    assert ew_settings.get(ps.KEY)["api_key"] == "hemlig-nyckel"


def test_register_ogiltig_epost_utan_anrop(monkeypatch):
    monkeypatch.setattr(ps.requests, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("ska inte anropas")))
    with pytest.raises(ps.PortalError):
        ps.register("inte-en-epost")
    assert ps.state()["registered"] is False


def test_register_serverfel(monkeypatch):
    monkeypatch.setattr(ps.requests, "post", lambda *a, **k: _Resp(503, {}))
    with pytest.raises(ps.PortalError):
        ps.register("test@example.se")
    assert ps.state()["registered"] is False


def test_dismiss_doljer_kortet():
    assert ps.dismiss()["dismissed"] is True
    assert ps.state()["registered"] is False


def test_register_synkar_nyckeln_till_bryggan(monkeypatch):
    # /register roterar nyckeln: bryggan läser planner_token, så den måste
    # uppdateras i samma skrivning annars blir huset tyst i planeraren.
    ew_settings.update(planner_token="gammal-nyckel", planner_mode="remote")
    monkeypatch.setattr(ps.requests, "post",
                        lambda *a, **k: _Resp(200, {"ok": True, "plan": "pro",
                                                    "api_key": "ny-nyckel"}))
    ps.register("test@example.se")
    assert ew_settings.get("planner_token") == "ny-nyckel"
    assert ew_settings.get("planner_mode") == "remote"
    assert ew_settings.get(ps.KEY)["api_key"] == "ny-nyckel"
