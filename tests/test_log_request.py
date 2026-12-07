"""#559: fullständig logg på begäran. Utan godkännandekrav skickas den. Med kravet väntar den på ägaren."""
import os
import sys
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import support_bundle
import telemetry


class _Resp:
    def __init__(self, data, status=200):
        self._d, self.status_code = data, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._d


def _store():
    return {"pending": None, "set": 0}


def _wire(monkeypatch, store, approval, get_data, posts):
    monkeypatch.setattr(telemetry, "house_hash", lambda cfg=None, create=True: "ab" * 8)
    monkeypatch.setattr(telemetry, "_full_log_text", lambda: "fel mot 192.168.1.50 och sensor.hemlig")
    monkeypatch.setattr(support_bundle, "approval_required", lambda: approval)
    monkeypatch.setattr(support_bundle, "pending", lambda: store["pending"])

    def set_pending(i, at):
        store["set"] += 1
        store["pending"] = {"id": i, "at": at}

    monkeypatch.setattr(support_bundle, "set_pending", set_pending)
    monkeypatch.setattr(support_bundle, "clear_pending", lambda: store.update(pending=None))
    monkeypatch.setattr(telemetry.requests, "get", lambda url, params=None, timeout=None: _Resp(get_data))

    def post(url, json=None, timeout=None):
        posts.append({"url": url, "json": json})
        return _Resp({"ok": True, "ref": "EW-ABCDE"})

    monkeypatch.setattr(telemetry.requests, "post", post)


def test_godkannande_ar_av_som_standard():
    import ew_settings
    with mock.patch.object(ew_settings, "get", return_value=None):
        assert support_bundle.approval_required() is False
    with mock.patch.object(ew_settings, "get", return_value=True):
        assert support_bundle.approval_required() is True


def test_utan_godkannande_skickas_den_sanerade_loggen(monkeypatch):
    store, posts = _store(), []
    _wire(monkeypatch, store, False, {"id": 7, "created_at": "2026-12-03T00:00:00+00:00"}, posts)
    telemetry._poll_log_request({})
    assert posts[0]["url"].endswith("/ingest/support-bundle")
    assert posts[0]["json"]["request_id"] == 7
    assert "192.168.1.50" not in posts[0]["json"]["text"] and "sensor.hemlig" not in posts[0]["json"]["text"]
    assert store["pending"] is None


def test_med_godkannande_skickas_inget_och_samma_begaran_fragas_inte_igen(monkeypatch):
    store, posts = _store(), []
    _wire(monkeypatch, store, True, {"id": 7, "created_at": "2026-12-03T00:00:00+00:00"}, posts)
    telemetry._poll_log_request({})
    telemetry._poll_log_request({})
    assert posts == [] and store["pending"]["id"] == 7 and store["set"] == 1


def test_avslutad_begaran_gloms(monkeypatch):
    store, posts = _store(), []
    store["pending"] = {"id": 3, "at": "då"}
    _wire(monkeypatch, store, True, {"id": None}, posts)
    telemetry._poll_log_request({})
    assert posts == [] and store["pending"] is None


def test_agaren_kan_avvisa_utan_att_text_skickas(monkeypatch):
    store, posts = _store(), []
    store["pending"] = {"id": 4, "at": "då"}
    _wire(monkeypatch, store, True, {"id": 4}, posts)
    assert telemetry.answer_log_request({}, "deny")["decision"] == "deny"
    assert posts[0]["url"].endswith("/api/log-request/answer")
    assert posts[0]["json"] == {"house": "ab" * 8, "id": 4, "decision": "deny"}
    assert "text" not in posts[0]["json"] and store["pending"] is None


def test_agaren_kan_skicka(monkeypatch):
    store, posts = _store(), []
    store["pending"] = {"id": 9, "at": "då"}
    _wire(monkeypatch, store, True, {"id": 9}, posts)
    out = telemetry.answer_log_request({}, "send")
    assert out["ref"] == "EW-ABCDE" and posts[0]["json"]["request_id"] == 9
    assert "192.168.1.50" not in posts[0]["json"]["text"] and store["pending"] is None


def test_utan_begaran_gar_inte_att_svara(monkeypatch):
    store, posts = _store(), []
    _wire(monkeypatch, store, True, {"id": None}, posts)
    try:
        telemetry.answer_log_request({}, "send")
    except ValueError as e:
        assert "Ingen begäran" in str(e)
    else:
        raise AssertionError("väntade ett fel")
    assert posts == []


def test_hamtningen_gor_inget_om_samlaren_inte_svarar(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("nere")

    monkeypatch.setattr(telemetry, "house_hash", lambda cfg=None, create=True: "ab" * 8)
    monkeypatch.setattr(telemetry.requests, "get", boom)
    telemetry._poll_log_request({})


def test_loopen_fragar_hogst_var_femtonde_minut(monkeypatch):
    import threading
    telemetry._last_log_poll = None
    started = []

    class T:
        def __init__(self, *a, **k):
            started.append(k.get("target"))

        def start(self):
            pass

    monkeypatch.setattr(threading, "Thread", T)
    t0 = datetime(2026, 12, 3, tzinfo=timezone.utc)
    telemetry.maybe_poll_log_request({}, now=t0)
    telemetry.maybe_poll_log_request({}, now=t0 + timedelta(minutes=10))
    telemetry.maybe_poll_log_request({}, now=t0 + timedelta(minutes=16))
    assert len(started) == 2 and started[0] == telemetry._poll_log_request
    telemetry._last_log_poll = None


def test_felen_ar_egna_typer_med_fasta_texter(monkeypatch):
    # kodskanning #39: webbappen svarar med fasta texter per feltyp, aldrig str(e)
    assert issubclass(telemetry.NoPendingLogRequest, ValueError)
    assert issubclass(telemetry.InvalidLogDecision, ValueError)
    store, posts = _store(), []
    store["pending"] = {"id": 4, "at": "då"}
    _wire(monkeypatch, store, True, {"id": 4}, posts)
    try:
        telemetry.answer_log_request({}, "kanske")
    except telemetry.InvalidLogDecision:
        pass
    else:
        raise AssertionError("väntade InvalidLogDecision")
    assert posts == []
