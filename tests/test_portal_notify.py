"""Engångsnotisen om frivillig registrering (smartbox/portal_notify.py):
bara oregistrerade, dagtid, ett dygns respit, aldrig två gånger."""
import os
import sys

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import ew_settings  # noqa: E402
import portal_notify as pn  # noqa: E402
import portal_signup as ps  # noqa: E402

T0 = 1_800_000_000.0


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})


def test_skickas_en_gang_efter_ett_dygn_dagtid():
    sent = []
    send = lambda t, m: sent.append((t, m)) or True
    # Första körningen: sätter bara starttiden
    assert pn.maybe_notify(now_ts=T0, local_hour=14, send_fn=send) is False
    # Samma dag: respit
    assert pn.maybe_notify(now_ts=T0 + 3600, local_hour=14, send_fn=send) is False
    # Efter ett dygn men natt: vänta
    assert pn.maybe_notify(now_ts=T0 + 86400, local_hour=3, send_fn=send) is False
    assert sent == []
    # Efter ett dygn, dagtid: skickas
    assert pn.maybe_notify(now_ts=T0 + 86400, local_hour=14, send_fn=send) is True
    assert len(sent) == 1
    assert "smarta planeringen" in sent[0][0]
    assert "MPC" not in sent[0][1]
    # Aldrig igen
    assert pn.maybe_notify(now_ts=T0 + 30 * 86400, local_hour=14, send_fn=send) is False
    assert len(sent) == 1


def test_registrerad_eller_bortklickad_far_ingen_notis():
    sent = []
    send = lambda t, m: sent.append((t, m)) or True
    ew_settings.update(portal_notify_since=int(T0))
    ps.dismiss()
    assert pn.maybe_notify(now_ts=T0 + 2 * 86400, local_hour=14, send_fn=send) is False
    ew_settings.update(**{ps.KEY: {"email": "a@b.se", "plan": "beta_free",
                                    "api_key": "x", "dismissed": True}})
    assert pn.maybe_notify(now_ts=T0 + 2 * 86400, local_hour=14, send_fn=send) is False
    assert sent == []


def test_misslyckat_forsok_provas_igen_nasta_dygn_inte_varje_minut():
    attempts = []
    ew_settings.update(portal_notify_since=int(T0))
    fail = lambda t, m: attempts.append(t) or False
    assert pn.maybe_notify(now_ts=T0 + 86400, local_hour=14, send_fn=fail) is False
    assert pn.maybe_notify(now_ts=T0 + 86400 + 600, local_hour=14, send_fn=fail) is False
    assert len(attempts) == 1
    sent = []
    assert pn.maybe_notify(now_ts=T0 + 2 * 86400, local_hour=14,
                           send_fn=lambda t, m: sent.append(t) or True) is True
    assert len(sent) == 1
