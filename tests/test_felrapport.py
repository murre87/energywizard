"""Skicka felrapport (Emil 2026-12-21): frivilligt meddelande + kontakt,
logg bara med samtycke, felkontext automatiskt, EW-kod som kvitto,
aldrig token/hemligheter/personnummer. Samma flöde i WD, appen, Homey."""
import os
import sys
from pathlib import Path

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import log_scrub
import telemetry

ROOT = Path(__file__).resolve().parents[1]


class _Resp:
    def __init__(self, data, status=200):
        self._d, self.status_code = data, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._d


def _capture(monkeypatch):
    sent = {}
    monkeypatch.setattr(telemetry, "house_hash", lambda cfg=None, create=True: "abcd" * 4)
    monkeypatch.setattr(telemetry, "_software_version", lambda: "1.2.test")
    monkeypatch.setattr(telemetry.requests, "post",
                        lambda url, json=None, timeout=None: sent.update(url=url, json=json) or _Resp({"ok": True, "ref": "EW-7K3F2"}))
    return sent


def test_meddelande_kontakt_kontext_saneras_och_skickas(monkeypatch):
    sent = _capture(monkeypatch)
    ref = telemetry.send_support_bundle(
        "❌ HA 400 Bad Request mot 192.168.1.50", {},
        message="Stannade i natt, personnummer 19900101-1234, token: abc123secret",
        contact="anna@example.se", context="oversikt: HA 400 Bad Request", source="wd")
    assert ref == "EW-7K3F2"
    j = sent["json"]
    assert j["source"] == "wd" and j["contact"] == "anna@example.se"
    assert "400 Bad Request" in j["context"] and "Stannade i natt" in j["message"]
    for secret in ("19900101", "abc123secret", "192.168.1.50"):
        assert secret not in j["message"] and secret not in j["text"]


def test_utan_logg_samtycke_skickas_bara_falten(monkeypatch):
    sent = _capture(monkeypatch)
    telemetry.send_support_bundle("", {}, message="Bara meddelande", source="app")
    assert sent["json"]["text"] == "" and sent["json"]["message"] == "Bara meddelande"
    # Helt tom rapport är fortfarande ett ärligt fel, aldrig fake-success.
    import pytest
    with pytest.raises(ValueError):
        telemetry.send_support_bundle("", {})


def test_personnummer_och_kontakt_skrubbning():
    assert "19900101" not in log_scrub.scrub("nr 19900101-1234 slut")
    assert "900101" not in log_scrub.scrub_homey_log("nr 900101-1234 slut")
    # Kontakt behålls (användaren vill bli nådd) men utan personnummer/nycklar.
    assert log_scrub.scrub_contact("anna@example.se") == "anna@example.se"
    assert "19900101" not in log_scrub.scrub_contact("anna@example.se 19900101-1234")
    assert "hunter2" not in log_scrub.scrub_contact("password=<redacted>")


def test_formular_vid_felstallen_wd_och_app():
    wd = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert "Skicka felrapport" in wd and "data-fr-message" in wd and "data-fr-contact" in wd
    assert "data-fr-log" in wd and "Kopiera logg" in wd
    assert "Felrapporten kunde inte skickas. Ingenting har lagrats." in wd
    assert 'postJSON("api/support/send", payload)' in wd
    app = (ROOT / "ewapp/static/app.js").read_text(encoding="utf-8")
    assert "Skicka felrapport" in app and "frmessage" in app and "frcontact" in app
    assert "Kopiera logg" in app and 'api("support/send", payload)' in app
    # Bara ägaren på båda vägarna, gäst/family spärras av befintliga guard.
    assert "Bara ägaren kan skicka loggen" in (ROOT / "webdashboard/app.py").read_text(encoding="utf-8")
    assert "Bara ägaren kan skicka loggen" in (ROOT / "ewapp/app.py").read_text(encoding="utf-8")
