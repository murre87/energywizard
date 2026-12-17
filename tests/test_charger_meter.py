"""Laddboxens månader ur Home Assistants statistik (#988). Inget test pratar med Home Assistant."""
import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

import charger_meter as cm

TZ = ZoneInfo("Europe/Stockholm")
NOW = datetime(2026, 12, 17, 8, 0, tzinfo=timezone.utc)

CFG = {
    "evs": [
        {"id": "leaf", "name": "Nissan Leaf", "charger": {
            "driver": "easee", "id": "EHLS9NVL",
            "entities": {"lifetime_kwh": "sensor.easee_livstid", "session_kwh": "sensor.easee_session",
                         "power_kw": "sensor.easee_effekt"}}},
        {"id": "goe", "name": "go-e", "charger": {
            "driver": "generic", "id": "goe1",
            "entities": {"session_kwh": "sensor.goe_session", "lifetime_kwh": "inte en entitet"}}},
    ]
}


def test_livstid_fore_session_och_ogiltig_entitet_hoppas_over():
    targets = cm.list_targets(CFG)
    assert [t["entity"] for t in targets] == ["sensor.easee_livstid", "sensor.goe_session"]
    assert targets[0]["kind"] == "lifetime_kwh" and targets[0]["car_name"] == "Nissan Leaf"
    assert targets[1]["kind"] == "session_kwh"
    nameless = cm.list_targets({"evs": [{"id": "x", "name": "A", "charger": {"entities": {"lifetime_kwh": "sensor.a"}}},
                                       {"id": "y", "charger": {"entities": {"lifetime_kwh": "sensor.a"}}}]})
    assert nameless[0]["id"] == "sensor.a" and nameless[0]["car_name"] == "A"


def test_samma_sensor_raknas_en_gang():
    cfg = {"evs": [{"id": "a", "charger": {"id": "1", "entities": {"lifetime_kwh": "sensor.a"}}},
                   {"id": "b", "charger": {"id": "2", "entities": {"lifetime_kwh": "sensor.a"}}}]}
    assert len(cm.list_targets(cfg)) == 1


def test_manader_nyast_forst_wh_och_hoppar_over_negativt():
    rows = [
        {"start": "2026-11-01T00:00:00+01:00", "change": 10},
        {"start": "2026-12-01T00:00:00+01:00", "change": 4},
        {"start": "2026-10-01T00:00:00+02:00", "change": -3},
        {"start": "2026-12-01T00:00:00+01:00", "change": 2},
        {"change": 9},
        "skräp",
    ]
    months = cm.months_from_statistics(rows, "Wh", TZ)
    assert [m["month"] for m in months] == ["2026-12", "2026-11"]
    assert months[0]["kwh"] == 0.004
    assert months[1]["kwh"] == 0.01
    assert cm.months_from_statistics([{"start": "2026-12-01T00:00:00+01:00", "change": 5}], "W", TZ) == []


def test_manadsgrans_i_installationens_tidszon():
    """2025-12-31 23:00 UTC är 2026-01-01 00:00 i Stockholm, inte december."""
    start = datetime(2025, 12, 31, 23, 0, tzinfo=timezone.utc).timestamp() * 1000
    months = cm.months_from_statistics([{"start": start, "change": 1.5}], "kWh", TZ)
    assert months == [{"month": "2026-01", "kwh": 1.5}]


def test_uppslag_valjer_livstid_fore_session_och_effekt():
    ents = [
        {"e": "sensor.zaptec_power", "n": "Power", "dc": "power", "u": "kW", "sc": "measurement"},
        {"e": "sensor.zaptec_session", "n": "Session energy", "dc": "energy", "u": "kWh", "sc": "total_increasing"},
        {"e": "sensor.zaptec_total", "n": "Total energy", "dc": "energy", "u": "kWh", "sc": "total_increasing"},
        {"e": "sensor.zaptec_today", "n": "Energy today", "dc": "energy", "u": "kWh", "sc": "total_increasing"},
    ]
    assert cm.pick_energy_entity(ents) == ("sensor.zaptec_total", "lifetime_kwh")
    assert cm.pick_energy_entity(ents[1:2]) == ("sensor.zaptec_session", "session_kwh")
    assert cm.pick_energy_entity([ents[0]]) is None


def test_easee_behovs_bara_nar_ha_saknar_manader():
    _stored, view = cm.sync(CFG, NOW, {}, _fetch({
        "sensor.goe_session": [{"start": "2026-11-01T00:00:00+01:00", "change": 3}],
    }), lambda e: "kWh", TZ)
    assert view["note"] == "ha" and view["vendor_needed"] is True
    assert view["chargers"][1]["months"][0] == {"month": "2026-11", "kwh": 3}
    assert "password" not in json.dumps(view)
    full, view = cm.sync(CFG, NOW, {}, _fetch({
        "sensor.easee_livstid": [{"start": "2026-12-01T00:00:00+01:00", "change": 12}],
        "sensor.goe_session": [{"start": "2026-11-01T00:00:00+01:00", "change": 3}],
    }), lambda e: "kWh", TZ)
    assert view["vendor_needed"] is False and view["chargers"][0]["months"][0]["kwh"] == 12
    _again, cached = cm.sync(CFG, NOW, full, _boom, lambda e: "kWh", TZ)
    assert cached["chargers"][0]["months"][0]["kwh"] == 12
    _forced, waiting = cm.sync(CFG, NOW, full, _boom, lambda e: "kWh", TZ, force=True)
    assert "Vänta en stund" in waiting["error"] and waiting["chargers"][0]["months"]


def test_cache_hamtas_inte_om_inom_tjugo_timmar():
    calls = []

    def fetch(ids, start, end):
        calls.append(ids)
        return {}

    stored, view = cm.sync(CFG, NOW, {}, fetch, lambda e: "kWh", TZ)
    assert view["note"] == "no_history" and view["vendor_needed"] is True and len(calls) == 1
    cm.sync(CFG, NOW, stored, fetch, lambda e: "kWh", TZ)
    assert len(calls) == 1


def test_ha_nere_behaller_sparade_manader_utan_att_visa_hemligheter():
    stored = {"fetched_at": "2026-12-01T00:00:00+00:00", "fingerprint": "sensor.easee_livstid,sensor.goe_session",
              "chargers": [{"id": "EHLS9NVL", "months": [{"month": "2026-11", "kwh": 8}],
                            "name": "Nissan Leaf", "car_name": "Nissan Leaf", "entity": "sensor.easee_livstid",
                            "kind": "lifetime_kwh"}]}

    def fetch(ids, start, end):
        raise cm.ChargerMeterError("Fick inget svar från Home Assistant.")

    _kept, view = cm.sync(CFG, NOW, stored, fetch, lambda e: "kWh", TZ, force=True)
    assert view["note"] == "ha" and view["stale"] is True and view["chargers"][0]["months"][0]["kwh"] == 8
    assert "token" not in json.dumps(view)


def test_ingen_sensor_och_inget_konto_behovs_for_annan_box():
    cfg = {"chargers": [{"driver": "generic", "id": "zaptec", "entities": {"power_kw": "sensor.zaptec_effekt"}}]}
    stored, view = cm.sync(cfg, NOW, {}, _boom, lambda e: "kWh", TZ)
    assert stored == {} and view["note"] == "no_sensor" and view["vendor_needed"] is False
    assert cm.public_view({}, [], {}, )["note"] == "no_charger"


def test_websocket_ber_bara_om_manadens_okning_och_lacker_inte_token():
    sent = []

    class WS:
        def __init__(self):
            self.incoming = [
                json.dumps({"type": "auth_required"}),
                json.dumps({"type": "auth_invalid"}),
            ]

        def recv(self):
            return self.incoming.pop(0)

        def send(self, data):
            sent.append(json.loads(data))

    with pytest.raises(cm.ChargerMeterError) as err:
        cm.read_statistics(WS(), "super-hemlig-token", ["sensor.easee_livstid", "inte giltig"], NOW, NOW)
    assert "super-hemlig-token" not in str(err.value)
    assert sent[0]["type"] == "auth" and sent[0]["access_token"] == "super-hemlig-token"

    class OK(WS):
        def __init__(self):
            self.incoming = [
                json.dumps({"type": "auth_required"}),
                json.dumps({"type": "auth_ok"}),
                json.dumps({"id": 1, "type": "result", "success": True,
                            "result": {"sensor.easee_livstid": [{"start": 1, "change": 2}]}}),
            ]

    sent.clear()
    result = cm.read_statistics(OK(), "token", ["sensor.easee_livstid", "droppa mig"], NOW, NOW)
    command = sent[1]
    assert command["period"] == "month" and command["types"] == ["change"]
    assert command["statistic_ids"] == ["sensor.easee_livstid"]
    assert result["sensor.easee_livstid"][0]["change"] == 2
    assert cm.ws_url("https://hem.example:8123/api") == "wss://hem.example:8123/api/websocket"
    assert cm.ws_url("http://supervisor/core/api") == "ws://supervisor/core/api/websocket"


def _fetch(rows):
    def fetch(ids, start, end):
        assert "sensor.easee_effekt" not in ids
        return rows
    return fetch


def _boom(ids, start, end):
    raise AssertionError("skulle inte hämta")
