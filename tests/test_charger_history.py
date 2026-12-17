"""Laddboxens månadshistorik ur Home Assistant (#988). Inget test öppnar en socket."""
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))
import charger_history as ch  # noqa: E402

TODAY = date(2026, 12, 17)
ROOT = Path(__file__).resolve().parents[1]

EASEE_ROWS = [
    {"e": "sensor.easee_status", "n": "Status", "d": "dev_easee"},
    {"e": "sensor.easee_session_energy", "n": "Session energy", "d": "dev_easee",
     "u": "kWh", "sc": "total_increasing", "dc": "energy"},
    {"e": "sensor.easee_energy_today", "n": "Energi idag", "d": "dev_easee",
     "u": "kWh", "sc": "total_increasing", "dc": "energy"},
    {"e": "sensor.easee_lifetime_energy", "n": "Lifetime energy", "d": "dev_easee",
     "u": "kWh", "sc": "total_increasing", "dc": "energy"},
]
ZAPTEC_ROWS = [
    {"e": "sensor.zaptec_status", "n": "Status", "d": "dev_zaptec"},
    {"e": "sensor.zaptec_session", "n": "Session", "d": "dev_zaptec",
     "u": "kWh", "sc": "total_increasing"},
    {"e": "sensor.zaptec_energy", "n": "Total energy", "d": "dev_zaptec",
     "u": "Wh", "sc": "total_increasing", "dc": "energy"},
]
ROWS = EASEE_ROWS + ZAPTEC_ROWS


def _house():
    return {"evs": [
        {"id": "leaf", "name": "Leaf", "charger": {
            "driver": "easee", "id": "EH123456",
            "entities": {"status": "sensor.easee_status",
                         "lifetime_kwh": "sensor.easee_lifetime_energy"},
        }},
        {"id": "zoe", "name": "Zoe", "charger": {
            "driver": "generic", "id": "zaptec-1",
            "entities": {"status": "sensor.zaptec_status", "switch": "switch.zaptec"},
        }},
    ]}


def _fetch(ids, today):
    assert today == TODAY
    assert "sensor.easee_session_energy" not in ids
    assert "sensor.easee_energy_today" not in ids
    assert "sensor.zaptec_session" not in ids
    assert ids == ["sensor.easee_lifetime_energy", "sensor.zaptec_energy"]
    return {
        "sensor.easee_lifetime_energy": [
            {"start": "2026-12-01T00:00:00+01:00", "change": 40},
            {"start": "2026-11-01T00:00:00+01:00", "change": 90},
            {"start": "2025-12-01T00:00:00+01:00", "change": 10},
            {"start": "2025-11-01T00:00:00+01:00", "change": 80},
            {"start": "2026-10-01T00:00:00+01:00", "change": None},
            {"start": "2026-09-01T00:00:00+01:00", "change": -1},
            {"start": "2027-01-01T00:00:00+01:00", "change": 5},
        ],
        "sensor.zaptec_energy": [
            {"start": "2026-12-01T00:00:00+01:00", "change": 1.5},
        ],
    }, {
        "sensor.easee_lifetime_energy": "kWh",
        # Sensorn visar Wh, statistiken är redan kWh. 1,5 ska inte bli 0,0015.
        "sensor.zaptec_energy": "kWh",
    }


def test_easee_och_zaptec_far_manader_utan_losenord():
    view = ch.collect(_house(), TODAY, rows=ROWS, fetch=_fetch)
    assert view["show"] and view["adds"] and view["offer_vendor"] is False
    assert view["note"] is None
    dumped = json.dumps(view)
    assert "password" not in dumped and "token" not in dumped
    easee, zaptec = view["chargers"]
    assert easee["name"] == "Leaf" and easee["car"] == "leaf"
    assert [m["month"] for m in easee["months"]] == ["2026-12", "2026-11", "2025-12", "2025-11"]
    assert easee["months"][0]["kwh"] == 40
    assert easee["compare"]["this_kwh"] == 130
    assert easee["compare"]["last_kwh"] == 90
    assert zaptec["name"] == "Zoe" and zaptec["months"] == [{"month": "2026-12", "kwh": 1.5, "cost": None, "currency": ""}]
    assert zaptec["compare"] is None


def test_wh_raknas_om_nar_statistiken_sager_wh():
    rows = ch.months_from_change(
        [{"start": "2026-12-01T00:00:00+01:00", "change": 1500},
         {"start": "2026-11-01T00:00:00+01:00", "change": True}],
        "Wh")
    assert rows == [{"month": "2026-12", "kwh": 1.5}]
    assert ch.months_from_change([{"start": "2026-12-01T00:00:00Z", "change": 2}], "steg") == []


def test_session_och_idag_valjs_inte():
    assert ch.pick_energy_sensor(EASEE_ROWS)["entity"] == "sensor.easee_lifetime_energy"
    assert ch.pick_energy_sensor(ZAPTEC_ROWS)["entity"] == "sensor.zaptec_energy"
    assert ch.pick_energy_sensor([
        {"e": "sensor.only_session", "n": "Session", "u": "kWh", "sc": "total_increasing"},
    ]) is None


def test_utan_statistik_arlig_text_och_easee_bara_da():
    easee_only = {"evs": [_house()["evs"][0]]}
    empty = ch.collect(easee_only, TODAY, rows=EASEE_ROWS, fetch=lambda ids, today: ({}, {}))
    assert empty["show"] and empty["adds"] is False
    assert empty["note"] == "no_stats" and empty["chargers"] == []
    assert empty["offer_vendor"] is True

    zaptec_only = {"evs": [_house()["evs"][1]]}
    blind = ch.collect(zaptec_only, TODAY, rows=[{"e": "sensor.zaptec_status", "n": "Status", "d": "dev_zaptec"}],
                       fetch=lambda ids, today: (_ for _ in ()).throw(AssertionError("ingen sensor")))
    assert blind["note"] == "no_sensor" and blind["offer_vendor"] is False

    def boom(ids, today):
        raise ch.HistoryError("statistik")

    down = ch.collect(easee_only, TODAY, rows=EASEE_ROWS, fetch=boom)
    assert down["note"] == "unreachable" and down["adds"] is False and down["offer_vendor"] is True
    assert ch.collect({"evs": []}, TODAY, rows=[], fetch=boom)["show"] is False


def test_websocket_skickar_bara_token_i_auth_och_bara_summabar_sensor():
    class Fake:
        def __init__(self):
            self.sent = []
            self.incoming = [
                json.dumps({"type": "auth_required"}),
                json.dumps({"type": "auth_ok"}),
                json.dumps({"id": 1, "type": "result", "success": True, "result": [
                    {"statistic_id": "sensor.easee_lifetime_energy", "unit_of_measurement": "kWh", "has_sum": True},
                    {"statistic_id": "sensor.easee_session_energy", "unit_of_measurement": "kWh", "has_sum": False},
                ]}),
                json.dumps({"id": 2, "type": "result", "success": True, "result": {
                    "sensor.easee_lifetime_energy": [{"start": "2026-12-01T00:00:00+01:00", "change": 4}],
                }}),
            ]
            self.closed = False

        def recv(self):
            return self.incoming.pop(0)

        def send(self, data):
            self.sent.append(json.loads(data))

        def close(self):
            self.closed = True

    fake = Fake()
    stats, units = ch.read_statistics(
        ["sensor.easee_lifetime_energy", "sensor.easee_session_energy"],
        "2024-01-01T00:00:00+00:00", "2026-12-18T00:00:00+00:00",
        url="wss://ha.example/api/websocket", token="hemlig-token", connect=lambda url: fake)
    assert fake.closed
    assert fake.sent[0] == {"type": "auth", "access_token": "hemlig-token"}
    assert fake.sent[1]["type"] == "recorder/list_statistic_ids"
    assert "statistic_ids" not in fake.sent[1]
    assert fake.sent[2]["period"] == "month" and fake.sent[2]["types"] == ["change"]
    assert fake.sent[2]["statistic_ids"] == ["sensor.easee_lifetime_energy"]
    assert "hemlig-token" not in json.dumps(stats) and units == {"sensor.easee_lifetime_energy": "kWh"}
    assert ch.ws_url("https://ha.example:8123/api") == "wss://ha.example:8123/api/websocket"
    assert ch.ws_url("http://supervisor/core/api") == "ws://supervisor/core/api/websocket"
    assert "hemlig-token" not in (ch.ws_url("https://ha.example/api") or "")

    class Denied(Fake):
        def __init__(self):
            super().__init__()
            self.incoming = [
                json.dumps({"type": "auth_required"}),
                json.dumps({"type": "auth_invalid"}),
            ]

    with pytest.raises(ch.HistoryError):
        ch.read_statistics(["sensor.easee_lifetime_energy"], "2024-01-01T00:00:00+00:00",
                           "2026-12-18T00:00:00+00:00", url="wss://ha.example/api/websocket",
                           token="hemlig-token", connect=lambda url: Denied())


def test_hamtningen_cachas_en_kvart(monkeypatch):
    ch._CACHE.clear()
    calls = {"n": 0}

    def live(ids, today):
        calls["n"] += 1
        return ({"sensor.easee_lifetime_energy": [{"start": "2026-12-01T00:00:00+01:00", "change": 4}]},
                {"sensor.easee_lifetime_energy": "kWh"})

    monkeypatch.setattr(ch, "_live_fetch", live)
    cfg = {"evs": [{"id": "leaf", "name": "Leaf", "charger": {
        "driver": "easee", "id": "EH1",
        "entities": {"lifetime_kwh": "sensor.easee_lifetime_energy"},
    }}]}
    try:
        assert ch.collect(cfg, TODAY, rows=[])["chargers"][0]["months"][0]["kwh"] == 4
        assert ch.collect(cfg, TODAY, rows=[])["adds"] is True
        assert calls["n"] == 1
    finally:
        ch._CACHE.clear()


def test_kortet_visar_senaste_manaden_forst_eller_arlig_text():
    src = (ROOT / "webdashboard" / "static" / "app.js").read_text(encoding="utf-8")
    start = src.index("const METER_NOTE")
    end = src.index("async function renderChargerMeter")
    script = src[start:end] + r"""
const EE_KWH = (v) => String(v) + " kWh";
const esc = (s) => String(s ?? "");
const html = chargerMeterHtml({show:true, adds:true, chargers:[{name:"Garage", months:[{month:"2026-12", kwh:40},{month:"2026-11", kwh:90}], compare:{this_kwh:40, last_kwh:10, last_year:"2025"}}]});
if (html.indexOf("2026-12") > html.indexOf("2026-11")) throw new Error("ordning");
if (!html.includes("Ingen inloggning mot laddboxtillverkaren")) throw new Error("intro");
if (!html.includes("Hittills i år")) throw new Error("jamforelse");
const note = chargerMeterHtml({show:true, adds:false, note:"no_stats"});
if (!note.includes("Det som redan syns där räcker")) throw new Error("text");
if (chargerMeterHtml({show:false})) throw new Error("tomt");
const sensor = chargerMeterHtml({show:true, adds:false, note:"no_sensor"});
if (!sensor.includes("ingen energimätare") || sensor.includes("räcker")) throw new Error("sensor");
"""
    subprocess.run(["node", "-e", script], check=True, cwd=ROOT)
