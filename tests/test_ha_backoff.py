"""2026-11-06: när HA är nere ska inte varje avläsning försöka igen (dussintals försök/min).
Avbrott utan HTTP-svar förblir varning (#228). HTTP-fel och oväntade fel skrivs som ❌."""
from unittest.mock import patch

import requests
import pytest

import homeassistant as ha


def test_paus_efter_misslyckande_och_lugnare_logg(monkeypatch, capsys):
    monkeypatch.setattr(ha, "_states_cache", {})
    monkeypatch.setattr(ha, "_ha_fail", {"n": 0})
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise requests.exceptions.ConnectionError("SSL handshake timed out")
    clock = [1000.0]
    monkeypatch.setattr(ha.time, "time", lambda: clock[0])
    with patch.object(ha.requests, "get", side_effect=boom):
        assert ha._get_raw_state("sensor.a") is None
        for _ in range(20):                                   # samma minut: inga nya försök
            ha._get_raw_state("sensor.b")
        assert len(calls) == 1
        clock[0] += 31
        ha._get_raw_state("sensor.c")
        assert len(calls) == 2
        for _ in range(8):                                    # direkta anrop (huvudloopen)
            clock[0] += 901                                   # förbi läs-backoffen: ett prov per varv
            ha.update_states()
    out = capsys.readouterr().out
    # 2026-11-08: avbrott räknas som en omstart av HA de första 30 försöken (~5 min) - väntan, inga felrader
    assert out.count("❌") == 0 and "väntar, troligen en omstart" in out
    assert "Traceback" not in out
    with patch.object(ha.requests, "get", side_effect=boom):
        for _ in range(55):
            clock[0] += 901
            ha.update_states()
    out = capsys.readouterr().out
    assert "❌" not in out and "fortsätter försöka" in out                   # avbrott är drift, inte programfel (#228)


def test_httpfel_och_ovantat_fel_ar_kvar(monkeypatch, capsys):
    monkeypatch.setattr(ha, "_states_cache", {})
    monkeypatch.setattr(ha, "_ha_fail", {"n": 0})
    resp = requests.Response()
    resp.status_code = 500
    err = requests.HTTPError("500")
    err.response = resp
    with patch.object(ha.requests, "get", side_effect=err):
        for _ in range(3):
            ha.update_states()
    assert "❌ HA: Fel vid update_states" in capsys.readouterr().out
    monkeypatch.setattr(ha, "_ha_fail", {"n": 0})
    with patch.object(ha.requests, "get", side_effect=ValueError("trasig")):
        ha.update_states()
    assert capsys.readouterr().out.count("❌ HA: Fel vid update_states") == 1


@pytest.mark.parametrize("status", [502, 503, 504])
def test_prolonged_gateway_outage_warns_and_recovers(monkeypatch, capsys, status):
    """#228: Supervisor gateway errors must not escalate after 30 failures."""
    monkeypatch.setattr(ha, "_states_cache", {"sensor.old": {"state": "12"}})
    monkeypatch.setattr(ha, "_ha_fail", {"n": 0})
    monkeypatch.setattr(ha, "last_update_ok", True)
    response = requests.Response()
    response.status_code = status
    error = requests.HTTPError(str(status), response=response)
    clock = [1000.0]
    monkeypatch.setattr(ha.time, "time", lambda: clock[0])
    with patch.object(ha.requests, "get", side_effect=error) as get:
        for _ in range(40):
            clock[0] += 901   # förbi läs-backoffen: varje varv är ett prov
            assert ha.update_states() is False
        assert get.call_count == 40
    assert ha._states_cache == {} and ha.last_update_ok is False
    assert ha._ha_fail["n"] == 40
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out and "Traceback" not in out

    response = requests.Response()
    response.status_code = 200
    response._content = b'[{"entity_id":"sensor.fresh","state":"21"}]'
    clock[0] += 901
    with patch.object(ha.requests, "get", return_value=response):
        assert ha.update_states() is True
    assert ha.last_update_ok is True and ha._ha_fail["n"] == 0
    assert ha._get_raw_state("sensor.fresh") == "21"
    assert "sensor.old" not in ha._states_cache


def test_unauthorized_ha_still_requires_action(monkeypatch, capsys):
    monkeypatch.setattr(ha, "_states_cache", {})
    monkeypatch.setattr(ha, "_ha_fail", {"n": 0})
    monkeypatch.setattr(ha, "last_update_ok", True)
    response = requests.Response()
    response.status_code = 401
    with patch.object(ha.requests, "get", side_effect=requests.HTTPError(response=response)):
        assert ha.update_states() is False
    assert "❌ HA: token" in capsys.readouterr().out
    assert ha.last_update_ok is False


def test_supervisor_400_during_restart_warns_then_escalates_with_body(monkeypatch, capsys):
    """#119: Supervisor-proxyn svarar ibland 400 under HA-omstart. Eskaleringen till ❌ vid 30 försök
    togs bort 2026-12-17: svarskroppen bevisar omstart, och ❌ blev telemetriärenden i 33 hus vid
    långa uppdateringar - samma regel som 502/503/504 (#228)."""
    monkeypatch.setattr(ha, "_states_cache", {})
    monkeypatch.setattr(ha, "_ha_fail", {"n": 0})
    monkeypatch.setattr(ha, "_BASE", "http://supervisor/core/api")
    resp = requests.Response()
    resp.status_code = 400
    resp._content = b'{"result":"error","message":"Home Assistant is not running"}'
    err = requests.HTTPError("400 Client Error: Bad Request", response=resp)
    with patch.object(ha.requests, "get", side_effect=err):
        for _ in range(29):
            assert ha.update_states() is False
        out_warn = capsys.readouterr().out
        assert "⚠️ HA svarar inte än (HTTPError 400: " in out_warn
        assert "Home Assistant is not running" in out_warn
        assert "❌" not in out_warn
        for _ in range(31):                            # förbi gamla 30-gränsen: fortfarande bara ⚠️
            assert ha.update_states() is False
        out_err = capsys.readouterr().out
        assert "❌" not in out_err


def test_non_supervisor_400_is_drift_with_body_not_error(monkeypatch, capsys):
    """Telemetri 16-20 dec 2026: 8 rapporter/7 hus, update_states 400 på gamla
    versioner utan svarskropp i loggen. GET /states har inga parametrar att
    laga - 400 är HA/proxyns tillstånd (drift ⚠️), med svarskroppen i raden så
    nästa förekomst kan läsas i felrapporten. Håller det i sig ~1 timme
    (360 försök à 10 s) sägs det att adressen kan peka fel."""
    monkeypatch.setattr(ha, "_states_cache", {})
    monkeypatch.setattr(ha, "_ha_fail", {"n": 0})
    monkeypatch.setattr(ha, "_BASE", "http://ha.local:8123/api")
    resp = requests.Response()
    resp.status_code = 400
    resp._content = b'{"message":"Bad Request"}'
    err = requests.HTTPError("400 Client Error: Bad Request", response=resp)
    clock = [1000.0]
    monkeypatch.setattr(ha.time, "time", lambda: clock[0])
    with patch.object(ha.requests, "get", side_effect=err):
        for _ in range(360):
            clock[0] += 901   # förbi läs-backoffen: varje varv är ett prov
            assert ha.update_states() is False
    out = capsys.readouterr().out
    assert "❌" not in out
    assert "⚠️ HA svarar inte än (HTTPError 400:" in out and "Bad Request" in out
    assert "kontrollera att HA-adressen" in out
    assert out.count("⚠️") <= 10          # ingen spam: 1/10/20, sedan var 60:e


def test_fetch_services_ger_domän_tjänst_eller_none_1129(monkeypatch):
    # #1129: systemtestet kontrollerar konfigurationens tjänster mot HA:s
    # tjänstelista. Misslyckad hämtning ger None (okänt), aldrig en tom mängd
    # som skulle få varje tjänst att se saknad ut.
    class R:
        def __init__(self, data): self._data = data
        def raise_for_status(self): pass
        def json(self): return self._data
    monkeypatch.setattr(ha, "_BASE", "http://ha/api")
    ok = [{"domain": "huawei_solar", "services": {"forcible_charge_soc": {}, "stop_forcible_charge": {}}},
          {"domain": "switch", "services": {"turn_on": {}}}]
    with patch.object(ha.requests, "get", return_value=R(ok)) as get:
        assert ha.fetch_services() == {"huawei_solar.forcible_charge_soc",
                                       "huawei_solar.stop_forcible_charge", "switch.turn_on"}
        assert get.call_args[0][0] == "http://ha/api/services"
    with patch.object(ha.requests, "get", return_value=R([])):
        assert ha.fetch_services() is None
    with patch.object(ha.requests, "get", side_effect=requests.exceptions.ConnectionError("nere")):
        assert ha.fetch_services() is None
    monkeypatch.setattr(ha, "_BASE", "")
    assert ha.fetch_services() is None


def test_kommandon_skickas_inte_nar_ha_ar_nere(monkeypatch):
    # Emils hus 2026-12-24: hundratals ConnectionError mot HA som inte
    # svarade. Efter 3 misslyckade läsningar avstår kommandon helt.
    import time as _time
    monkeypatch.setattr(ha, "_ha_fail", {"n": 5, "at": _time.time()})
    monkeypatch.setattr(ha, "_BASE", "http://ha/api")
    monkeypatch.setattr(ha, "_states_cache", {})
    with patch.object(ha.requests, "post") as post:
        assert ha.set_switch("switch.spa", True) is False
        assert post.call_count == 0
        try:
            ha.post_service("number/set_value",
                            {"entity_id": "number.limit", "value": "50"})
            assert False, "ska kasta"
        except ConnectionError:
            pass
        assert post.call_count == 0


def test_switch_off_mot_sensor_skickas_aldrig(monkeypatch):
    # Hus 0b961a51: 288 rejected switch_off. Fel domän avvisas av HA
    # varje gång - skicka aldrig.
    monkeypatch.setattr(ha, "_ha_fail", {"n": 0})
    monkeypatch.setattr(ha, "_BASE", "http://ha/api")
    monkeypatch.setattr(ha, "_states_cache", {})
    with patch.object(ha.requests, "post") as post:
        assert ha.set_switch("sensor.laddbox_effekt", False) is False
        assert post.call_count == 0
