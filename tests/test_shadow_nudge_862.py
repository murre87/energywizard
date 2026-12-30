"""Tester för #862: skuggläges-nudge, live/skugga-räknare och notis vid skugga -> skarpt läge."""
import asyncio
import datetime
import importlib.util
from pathlib import Path
from unittest.mock import patch

import shadow


def test_shadow_nudge_efter_3_dygn_och_throttlad_7_dygn(monkeypatch):
    store = {"shadow_mode": True}
    import ew_settings
    monkeypatch.setattr(ew_settings, "get", lambda k, d=None: store.get(k, d))
    monkeypatch.setattr(ew_settings, "update", lambda **kw: store.update(kw))
    monkeypatch.delenv("SHADOW_MODE", raising=False)
    monkeypatch.setattr(shadow, "_shadow_action_count_7d", lambda: 42)

    sent = []
    cfg = {"evs": [{"id": "tesla"}], "heat_pump": {"enabled": True}, "battery": {"enabled": True}}
    t0 = 1_800_000_000.0

    # Dag 0: sätter bara shadow_since, skickar inget ännu
    assert shadow.maybe_nudge(cfg, now_ts=t0, local_hour=14, send_fn=lambda t, m: sent.append((t, m)) or True) is False
    assert sent == []
    assert store["shadow_since"] == int(t0)

    # Dag 2: för tidigt (< 3 dygn)
    assert shadow.maybe_nudge(cfg, now_ts=t0 + 2 * 86400, local_hour=14, send_fn=lambda t, m: sent.append((t, m)) or True) is False
    assert sent == []

    # Dag 3 kl 03:00: nattid -> vänta till dagtid
    assert shadow.maybe_nudge(cfg, now_ts=t0 + 3 * 86400, local_hour=3, send_fn=lambda t, m: sent.append((t, m)) or True) is False
    assert sent == []

    # Dag 3 kl 14:00: skickar snitsig notis med uppskattning och vägvisning!
    assert shadow.maybe_nudge(cfg, now_ts=t0 + 3 * 86400, local_hour=14, send_fn=lambda t, m: sent.append((t, m)) or True) is True
    assert len(sent) == 1
    title, msg = sent[0]
    assert "skarp styrning" in msg
    assert "elbil" in msg and "batteri" in msg and "värmepump" in msg
    assert "42 planerade styrbeslut" in msg

    # Dag 5: throttlad (högst 1 gång per 7 dygn)
    assert shadow.maybe_nudge(cfg, now_ts=t0 + 5 * 86400, local_hour=14, send_fn=lambda t, m: sent.append((t, m)) or True) is False
    assert len(sent) == 1

    # Dag 11: skickar igen efter 7 dygn
    assert shadow.maybe_nudge(cfg, now_ts=t0 + 11 * 86400, local_hour=14, send_fn=lambda t, m: sent.append((t, m)) or True) is True
    assert len(sent) == 2


def test_telemetry_collector_notis_och_live_shadow_raknare(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "tc_app_862", Path(__file__).resolve().parent.parent / "telemetry-collector" / "app.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.DB_PATH = str(tmp_path / "t.sqlite3")
    mod.ADMIN_TOKEN = "secret"

    notified = []
    mod._notify_shadow_to_live = lambda h, v, d: notified.append((h, v, d))
    mod._send_new_install_email = lambda h, v: None

    class _PostReq:
        def __init__(self, payload):
            self._p = payload

        async def json(self):
            return self._p

    h1 = "11" * 8
    h2 = "22" * 8
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    old_iso = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=5)).isoformat()

    # Hus 1 börjar i skuggläge, Hus 2 börjar i skuggläge
    asyncio.run(mod.ingest_drivers(_PostReq({"house": h1, "version": "1.719", "drivers": ["price:elprisetjustnu", "charger:easee", "mode:shadow"], "ts": now_iso})))
    asyncio.run(mod.ingest_drivers(_PostReq({"house": h2, "version": "1.719", "drivers": ["price:elprisetjustnu", "mode:shadow"], "ts": now_iso})))
    assert notified == []

    # Hus 1 slår på skarp styrning (mode:shadow försvinner)!
    asyncio.run(mod.ingest_drivers(_PostReq({"house": h1, "version": "1.719", "drivers": ["price:elprisetjustnu", "charger:easee", "mode:sharp"], "ts": now_iso})))
    assert len(notified) == 1
    assert notified[0][0] == h1

    # Nästa snapshot i skarpt läge ska INTE trigga ny notis
    asyncio.run(mod.ingest_drivers(_PostReq({"house": h1, "version": "1.719", "drivers": ["price:elprisetjustnu", "charger:easee", "mode:sharp"], "ts": now_iso})))
    assert len(notified) == 1

    # Justera first_seen så husen inte räknas som trial_runs
    with mod._db() as c:
        c.execute("UPDATE known_houses SET first_seen = ?", (old_iso,))

    class _GetReq:
        headers = {"authorization": "Bearer secret"}
        cookies = {}
        client = type("C", (), {"host": "127.0.0.1"})()

    st = asyncio.run(mod.stats(_GetReq()))
    assert st["live_houses"] == 1
    assert st["shadow_houses"] == 1
    by_shadow = {hh["shadow"]: hh for hh in st["houses"]}
    assert True in by_shadow and False in by_shadow


def test_skarp_notis_klarsprak_utan_raa_taggar():
    spec = importlib.util.spec_from_file_location(
        "tc_app_klarsprak", Path(__file__).resolve().parent.parent / "telemetry-collector" / "app.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    title, body = mod._live_notice_text(
        "8dff3fbc1234", "a9fc477",
        ["car:manual", "price:elprisetjustnu", "country:SE", "area:SE4",
         "city:Helsingborg", "planner:connected", "soc_target:car_floor_50",
         "ready_by:car_guess", "mode:sharp"])
    assert title == "⚡ Helsingborg slog på skarp styrning!"
    assert "Helsingborg (elområde SE4) gick precis från skuggläge till skarp styrning." in body
    assert "Styr skarpt: elbil (manuellt angiven)." in body
    assert "Molnplanering på, elpris via elprisetjustnu.se, bilens laddmål 50 %." in body
    for raw in ("car:manual", "soc_target", "ready_by", "planner:connected", "country:SE"):
        assert raw not in body
    # Utan ort/utrustning: ärligt och kort, inga påhittade detaljer.
    title2, body2 = mod._live_notice_text("abcd1234", "1.0", ["mode:sharp"])
    assert title2 == "⚡ Hushåll slog på skarp styrning!"
    assert body2.startswith("Ett hushåll gick precis")
    assert "Styr skarpt" not in body2
