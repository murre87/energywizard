"""Emils hus 2026-12-25: 65 ConnectionError/dygn i telemetrin
(SolarEdge-limit, spa-plugg, call_service) trots kommandobackoff -
backoffen stoppade kommandona men varje avstått försök loggades ändå,
och läsningar mot den felande HA/integrationen provades om varje varv.

Regeln: samma fel är en episod (en rad + sammanfattning), gate-stopp
loggas inte om av drivrutinen, läsningar backar av med växande
intervall, och när det svarar igen nollställs episoden (auto-heal).
Utfallet ändras aldrig: avstått/misslyckat är fortfarande False."""
from unittest.mock import patch

import requests

import homeassistant as ha


def _clock(monkeypatch, start=10_000.0):
    clock = [start]
    monkeypatch.setattr(ha.time, "time", lambda: clock[0])
    return clock


def test_samma_fel_loggas_en_gang_per_episod_och_sammanfattas(monkeypatch, capsys):
    clock = _clock(monkeypatch)
    for _ in range(30):   # en gång i minuten i en halvtimme
        ha.report_failure("SolarEdge: Fel vid sättning av limit: nere",
                          requests.ConnectionError("nere"))
        clock[0] += 60
    out = capsys.readouterr().out
    # Första raden + en sammanfattning efter 15 min, inte 30 rader.
    assert out.count("SolarEdge") == 2
    assert "samma fel 14 gånger" in out
    assert "❌" not in out   # drift förblir ⚠️, aldrig telemetriärende


def test_olika_fel_ar_olika_episoder(monkeypatch, capsys):
    _clock(monkeypatch)
    ha.report_failure("SolarEdge: Fel vid sättning av limit: nere",
                      requests.ConnectionError("nere"))
    ha.report_failure("Fel vid styrning av spabadets plugg: nere",
                      requests.ConnectionError("nere"))
    out = capsys.readouterr().out
    assert "SolarEdge" in out and "spabadets plugg" in out


def test_gate_stopp_loggas_inte_om_varje_varv(monkeypatch, capsys):
    """post_service avstår (guard-stopp/offline): drivrutinen får
    fortfarande False varje varv, men loggen får högst en rad/timme."""
    clock = _clock(monkeypatch)
    ha._states_cache["switch.spa_plugg"] = {"state": "unavailable", "attributes": {}}
    with patch.object(ha.requests, "post") as post:
        for _ in range(20):
            assert ha.toggle_spa_plug(True, "switch.spa_plugg") is False
            clock[0] += 60
    assert post.call_count == 0   # inget skickades mot offline entitet
    out = capsys.readouterr().out
    assert out.count("offline") == 1
    assert "❌" not in out


def test_guard_stoppad_solaredge_limit_sammanfattas(monkeypatch, capsys):
    clock = _clock(monkeypatch)
    ha._states_cache["number.solaredge_limit"] = {"state": "100", "attributes": {}}
    payload = {"entity_id": "number.solaredge_limit", "value": "100"}
    for _ in range(3):   # slå till guard-stoppet
        ha.command_guard.GUARD.record_failure(
            "number.solaredge_limit", "number/set_value", payload, "timeout", "x")
    capsys.readouterr()
    with patch.object(ha.requests, "post") as post:
        for _ in range(30):
            assert ha.set_solaredge_limit(100, "number.solaredge_limit") is False
            clock[0] += 60
    assert post.call_count == 0
    out = capsys.readouterr().out
    assert out.count("SolarEdge") == 1   # en rad på en halvtimme, inte 30
    assert "❌" not in out


def test_lasningar_backar_av_med_vaxande_intervall_och_helar(monkeypatch, capsys):
    clock = _clock(monkeypatch)
    monkeypatch.setattr(ha, "_states_cache", {})
    monkeypatch.setattr(ha, "_ha_fail", {"n": 0})
    calls = []

    def boom(*a, **k):
        calls.append(clock[0])
        raise requests.ConnectionError("nere")

    with patch.object(ha.requests, "get", side_effect=boom):
        for _ in range(60):   # anroparna frågar varje minut i en timme
            ha.update_states()
            ha._get_raw_state("sensor.sol")
            clock[0] += 60
    # Prov vid 0, +60, +120, +240, +480... växande till 5 min - inte 60 försök.
    assert len(calls) <= 12, calls
    assert ha.last_update_ok is False

    ok = requests.Response()
    ok.status_code = 200
    ok._content = b'[{"entity_id":"sensor.sol","state":"42"}]'
    clock[0] += 901   # nästa prov efter backoffen
    with patch.object(ha.requests, "get", return_value=ok):
        assert ha.update_states() is True   # auto-heal direkt vid provet
    assert ha._ha_fail["n"] == 0 and ha.last_update_ok is True
    assert ha._get_raw_state("sensor.sol") == "42"


def test_las_for_skriv_backar_av_per_entitet(monkeypatch):
    clock = _clock(monkeypatch)
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise requests.ConnectionError("integrationen hänger")

    with patch.object(ha.requests, "get", side_effect=boom):
        for _ in range(10):   # set_number-läsningen varje varv
            assert ha._already("number.solaredge_limit", 100) is False
            clock[0] += 60
    assert len(calls) <= 4   # 60 s -> 5 min -> 15 min, inte 10 timeouts


def test_aterhamtning_sags_en_gang_med_antal(monkeypatch, capsys):
    clock = _clock(monkeypatch)
    err = requests.ConnectionError("nere")
    err.ew_entity = "switch.spa_plugg"
    for _ in range(10):
        ha.report_failure("Fel vid styrning av spabadets plugg: nere", err)
        clock[0] += 60
    capsys.readouterr()
    ha._note_cmd_success("switch.spa_plugg", "switch/turn_on")
    out = capsys.readouterr().out
    assert out.count("svarar igen") == 1 and "9 upprepade" in out
    # Episoden är nollställd: ett nytt fel loggas direkt igen.
    ha.report_failure("Fel vid styrning av spabadets plugg: nere", err)
    assert "spabadets plugg" in capsys.readouterr().out


def test_skugglage_orort(monkeypatch, capsys):
    """I skuggläget registreras det tänkta kommandot som förut - ingen
    gate, ingen episod, inget skickas på riktigt."""
    import shadow
    _clock(monkeypatch)
    ha._states_cache["switch.spa_plugg"] = {"state": "unavailable", "attributes": {}}
    monkeypatch.setattr(shadow, "active", lambda: True)
    with patch.object(ha.requests, "post") as post:
        assert ha.toggle_spa_plug(True, "switch.spa_plugg") is True
    # Skuggan svarar med FakeResponse utan nätverk; post mot HA sker inte
    # genom den riktiga vägen (guarded requests), och ingen felrad skrivs.
    assert "offline" not in capsys.readouterr().out
