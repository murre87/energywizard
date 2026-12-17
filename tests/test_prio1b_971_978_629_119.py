"""Prio 1 del B: #971 (komfortläge-dropdown), #978 (Thermia-vägran), #629/#119 (HA HTTPError).

#971: dropdownen för "Varmvatten komfortläge (47041)" listade husets alla select-entiteter
(användarens belysningsscener). Bara rimliga komfortkandidater ska listas, och en
sensor/input_select som visar läget ska kunna väljas (läget läses bara).
#978: rumsbörvärde utanför pumpens 10-29 °C klampas på core-sidan (room_setpoint,
där set_room_temp anropas) i stället för att avvisas med ❌ i vendored
thermia_pump._write_value_ok. smartbox/drivers är vendored och rörs inte här;
intervallet hör på sikt hemma som ROOM_TARGET_RANGE i drivers-repot.
#629/#119: Supervisor-omstart (400 "not running") och 429 är drift (⚠️) även i
skrivvägen (_fail) och hur länge omstarten än varar i update_states; övriga 4xx
förblir ❌ med HA:s svar.
"""
import os
import sys
from unittest.mock import patch

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import homeassistant as ha  # noqa: E402
from discovery import _is_comfort_candidate, _nibe_bt_entities, discover_house  # noqa: E402


def _ent(e, n=None, **kw):
    return {"e": e, "n": n or e, "a": None, "d": kw.pop("d", None), "dn": None,
            "m": kw.pop("m", None), "mo": None, "dc": kw.pop("dc", None),
            "u": kw.pop("u", None), "st": kw.pop("st", "1"), **kw}


# --- #971 ---

def test_971_scener_ar_inte_komfortkandidater():
    assert not _is_comfort_candidate(_ent("select.vardagsrum_scen", "Vardagsrum scen",
                                          options=["Mys", "Film", "Städa"]))
    assert not _is_comfort_candidate(_ent("select.tv_kalla", "TV källa", options=["HDMI 1", "HDMI 2"]))
    assert _is_comfort_candidate(_ent("select.hot_water_comfort_mode_47041", "Hot water comfort mode"))
    assert _is_comfort_candidate(_ent("select.varmvatten", "Varmvatten komfortläge"))
    # Namnet säger inget, men alternativen är komfortlägena.
    assert _is_comfort_candidate(_ent("select.nibe_lage", "NIBE läge",
                                      options=["Economy", "Normal", "Luxury"]))
    # Läget läses bara: sensor/input_select som visar det duger också.
    assert _is_comfort_candidate(_ent("sensor.hot_water_comfort_mode", "Hot water comfort mode", st="Normal"))
    assert _is_comfort_candidate(_ent("input_select.komfortlage", "Komfortläge"))
    assert not _is_comfort_candidate(_ent("number.hot_water_comfort_47041", "x"))
    assert not _is_comfort_candidate(_ent("scene.mys", "Mys"))


def test_971_dropdownen_listar_bara_komfortkandidater():
    ents = [_ent("select.vardagsrum_scen", "Vardagsrum scen", options=["Mys", "Film"]),
            _ent("select.kok_scen", "Kök scen", options=["Matlagning"]),
            _ent("sensor.hot_water_comfort_mode", "Hot water comfort mode", st="Normal")]
    with patch("discovery._check_configured_heat_pump", return_value=None):
        cands = discover_house(ents)["heat_pump_candidates"]["select"]
    assert [c["entity"] for c in cands] == ["sensor.hot_water_comfort_mode"]


def test_971_guiden_kopplar_sensor_komfortlage_och_foredrar_select():
    base = [_ent("sensor.bt1_outdoor_40004", "BT1", dc="temperature", u="°C"),
            _ent("sensor.bt7_hw_top_40013", "BT7", dc="temperature", u="°C")]
    sensor_only = base + [_ent("sensor.hot_water_comfort_mode", "Hot water comfort mode", st="Normal"),
                          _ent("select.vardagsrum_scen", "Scen", options=["Mys"])]
    assert _nibe_bt_entities(sensor_only)["water_comfort_mode"] == "sensor.hot_water_comfort_mode"
    both = sensor_only + [_ent("select.hot_water_comfort_mode_47041", "Hot water comfort mode", st="Normal")]
    assert _nibe_bt_entities(both)["water_comfort_mode"] == "select.hot_water_comfort_mode_47041"


# --- #978 ---

def test_978_rumsborvarde_klampas_till_pumpens_10_29():
    import room_setpoint
    from drivers import heatpump_thermia
    d = heatpump_thermia.ThermiaHusdataHeatPumpDriver()
    # Core klampas före anropet: drivrutinen får aldrig ett värde registret avvisar.
    assert room_setpoint.clamp(d, 5.0) == 10.0         # lågt bortamål -> pumpens golv
    assert room_setpoint.clamp(d, 35.0) == 29.0
    assert room_setpoint.clamp(d, 21.5) == 21.5        # inom intervallet: oförändrat
    with patch.object(heatpump_thermia.pump, "set_room_temp", return_value=True) as write:
        assert d.set_room_temp(room_setpoint.clamp(d, 5.0)) is True
        assert write.call_args.args == (100,)          # 10,0 °C i tiondelar, inte avvisat
    # Drivrutin som själv anger intervallet (drivers-repot på sikt) vinner över core-tabellen.
    class Egen:
        ROOM_TARGET_RANGE = (12.0, 28.0)
    assert room_setpoint.clamp(Egen(), 5.0) == 12.0
    # Okänd pump: inget påhittat intervall, målet går igenom som det är.
    class Okand:
        pass
    assert room_setpoint.clamp(Okand(), 5.0) == 5.0
    assert room_setpoint.clamp(None, 35.0) == 35.0


# --- #629/#119 ---

def _http_error(status, body=""):
    r = requests.Response()
    r.status_code = status
    r._content = body.encode()
    r.url = "http://ha.local:8123/api/services/climate/set_temperature"
    return requests.HTTPError(f"{status} Error", response=r)


def test_629_supervisor_omstart_och_429_ar_drift_i_skrivvagen(capsys):
    for status, body in [(400, "Home Assistant is not running"),
                         (400, '{"message": "Home Assistant is not ready"}'),
                         (429, "Too Many Requests")]:
        ha._fail("Fel vid climate.set_temperature", _http_error(status, body))
        out = capsys.readouterr().out
        assert out.startswith("⚠️") and "❌" not in out, (status, body, out)
    # Riktigt anropsfel förblir ❌ med HA:s svar.
    ha._fail("Fel vid climate.set_temperature",
             _http_error(400, '{"message": "Entity climate.x not found"}'))
    out = capsys.readouterr().out
    assert out.startswith("❌") and "climate.x not found" in out


def test_119_supervisor_400_eskalerar_aldrig_till_fel(monkeypatch, capsys):
    monkeypatch.setattr(ha, "_states_cache", {})
    monkeypatch.setattr(ha, "_ha_fail", {"n": 0})
    err = _http_error(400, "Home Assistant is not running")
    with patch.object(ha.requests, "get", side_effect=err):
        for _ in range(60):                            # långt över gamla 30-gränsen (~5 min)
            assert ha.update_states() is False
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out


def test_119_429_ar_drift_i_update_states(monkeypatch, capsys):
    monkeypatch.setattr(ha, "_states_cache", {})
    monkeypatch.setattr(ha, "_ha_fail", {"n": 0})
    with patch.object(ha.requests, "get", side_effect=_http_error(429, "Too Many Requests")):
        for _ in range(40):
            assert ha.update_states() is False
    assert "❌" not in capsys.readouterr().out
