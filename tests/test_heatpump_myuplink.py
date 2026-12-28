"""MyUplinkHeatPumpDriver: mockar alla HTTP-anrop helt - rör ALDRIG ett riktigt
myUplink-konto (inget finns i det här projektet). Bevisar bara att koden pratar
med API:et SOM DET ÄR DOKUMENTERAT (myUplinks egen swagger-spec + två oberoende,
community-rapporterade PATCH-anrop) - se modulens egen docstring för källorna och
den ärliga avgränsningen kring PATCH-kroppens form."""
import time
from unittest.mock import MagicMock, patch

import pytest
import requests

import drivers.heatpump_myuplink as myuplink


@pytest.fixture(autouse=True)
def _configured(monkeypatch):
    monkeypatch.setattr(myuplink, "_CLIENT_ID", "client")
    monkeypatch.setattr(myuplink, "_CLIENT_SECRET", "secret")
    monkeypatch.setattr(myuplink, "_REFRESH_TOKEN", "refresh-abc")
    monkeypatch.setattr(myuplink, "_DEVICE_ID", "device-123")


def _resp(status_code=200, json_data=None):
    r = MagicMock()
    r.status_code = status_code
    r.json.return_value = json_data if json_data is not None else {}
    r.raise_for_status = MagicMock()
    if status_code >= 400:
        r.raise_for_status.side_effect = Exception(f"HTTP {status_code}")
    return r


def test_refresh_access_token_anropar_ratt_endpoint_med_ratt_falt():
    driver = myuplink.MyUplinkHeatPumpDriver()
    token_resp = _resp(json_data={"access_token": "tok-1", "expires_in": 3600})
    with patch.object(myuplink.requests, "post", return_value=token_resp) as mock_post:
        token = driver._refresh_access_token()
    assert token == "tok-1"
    mock_post.assert_called_once_with(
        "https://api.myuplink.com/oauth/token",
        data={"grant_type": "refresh_token", "refresh_token": "refresh-abc",
              "client_id": "client", "client_secret": "secret"},
        timeout=10,
    )


def test_refresh_access_token_utan_konfiguration_ger_none(monkeypatch):
    monkeypatch.setattr(myuplink, "_CLIENT_ID", "")
    driver = myuplink.MyUplinkHeatPumpDriver()
    assert driver._refresh_access_token() is None


def _http_error(status):
    return requests.HTTPError(f"HTTP {status}", response=MagicMock(status_code=status))


def test_refresh_access_token_natverksfel_ger_none_inte_krasch(capsys):
    driver = myuplink.MyUplinkHeatPumpDriver()
    with patch.object(myuplink.requests, "post", side_effect=requests.ConnectionError("timeout")):
        assert driver._refresh_access_token() is None
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out


@pytest.mark.parametrize("exc, mark", [
    (requests.Timeout("read timed out"), "⚠️"),
    (ConnectionResetError("reset"), "⚠️"),
    (_http_error(503), "⚠️"),
    (_http_error(401), "❌"),
    (RuntimeError("trasig json"), "❌"),
])
def test_myuplink_avbrott_ar_varning_ovantat_ar_fel(exc, mark, capsys):
    driver = myuplink.MyUplinkHeatPumpDriver()
    with patch.object(myuplink.requests, "post", side_effect=exc):
        assert driver._refresh_access_token() is None
    out = capsys.readouterr().out
    assert mark in out
    assert ("❌" if mark == "⚠️" else "⚠️") not in out


def test_lasning_vid_avbrott_ar_varning_och_tom(capsys):
    driver = myuplink.MyUplinkHeatPumpDriver(entities={"indoor_temp": "40033"})
    driver._access_token = "tok-1"
    driver._token_expiry = time.time() + 3600
    with patch.object(myuplink.requests, "get", side_effect=requests.ConnectionError("reset")):
        assert driver.read_sensors()["indoor_temp"] is None
    out = capsys.readouterr().out
    assert "⚠️" in out and "kunde inte läsa points" in out and "❌" not in out


def test_skrivning_vid_avbrott_ar_varning(capsys):
    driver = myuplink.MyUplinkHeatPumpDriver(entities={"room_target": "47398"})
    driver._access_token = "tok-1"
    driver._token_expiry = time.time() + 3600
    driver._writable["room_target"] = True
    with patch.object(myuplink.requests, "patch", side_effect=requests.Timeout("write")):
        assert driver.set_room_temp(21.0) is False
    out = capsys.readouterr().out
    assert "⚠️" in out and "kunde inte skriva" in out and "❌" not in out


def test_read_sensors_mappar_bara_konfigurerade_falt():
    driver = myuplink.MyUplinkHeatPumpDriver(entities={"indoor_temp": "40033", "room_target": "47398"})
    driver._access_token = "tok-1"
    driver._token_expiry = time.time() + 3600
    points_resp = _resp(json_data=[
        {"parameterId": "40033", "parameterName": "BT50 Room Temp", "value": 21.5, "writable": False},
        {"parameterId": "47398", "parameterName": "Room setpoint", "value": 21.0, "writable": True},
        {"parameterId": "99999", "parameterName": "Irrelevant", "value": 1, "writable": False},
    ])
    with patch.object(myuplink.requests, "get", return_value=points_resp) as mock_get:
        result = driver.read_sensors()
    assert result["indoor_temp"] == 21.5
    assert result["outdoor_temp"] is None  # inte konfigurerad -> None, ingen gissning
    assert driver._writable["room_target"] is True
    mock_get.assert_called_once()
    assert mock_get.call_args[0][0] == "https://api.myuplink.com/v2/devices/device-123/points"
    assert mock_get.call_args.kwargs["headers"]["Authorization"] == "Bearer tok-1"


def test_read_sensors_utan_konfigurerade_entiteter_ger_alla_none_ingen_api_anrop():
    driver = myuplink.MyUplinkHeatPumpDriver()
    with patch.object(myuplink.requests, "get") as mock_get:
        result = driver.read_sensors()
    assert all(v is None for v in result.values())
    mock_get.assert_not_called()


def test_set_room_temp_skriver_bara_om_punkten_var_markerad_skrivbar():
    driver = myuplink.MyUplinkHeatPumpDriver(entities={"room_target": "47398"})
    driver._access_token = "tok-1"
    driver._token_expiry = time.time() + 3600
    driver._writable["room_target"] = True
    patch_resp = _resp(json_data={"47398": "modified"})
    with patch.object(myuplink.requests, "patch", return_value=patch_resp) as mock_patch:
        ok = driver.set_room_temp(21.0)
    assert ok is True
    mock_patch.assert_called_once()
    assert mock_patch.call_args[0][0] == "https://api.myuplink.com/v2/devices/device-123/points"
    assert mock_patch.call_args.kwargs["json"] == {"47398": "21.0"}


def test_set_room_temp_nekas_om_punkten_inte_var_skrivbar_vid_senaste_lasning():
    driver = myuplink.MyUplinkHeatPumpDriver(entities={"room_target": "47398"})
    driver._writable["room_target"] = False
    with patch.object(myuplink.requests, "patch") as mock_patch:
        assert driver.set_room_temp(21.0) is False
    mock_patch.assert_not_called()


def test_set_room_temp_nekas_utan_konfigurerad_punkt():
    driver = myuplink.MyUplinkHeatPumpDriver()
    assert driver.set_room_temp(21.0) is False


def test_set_operating_mode_ger_alltid_false_inte_gissat_parameterid():
    driver = myuplink.MyUplinkHeatPumpDriver(entities={"room_target": "47398"})
    assert driver.set_operating_mode("heat") is False


def _driver_with_points(entities, points):
    driver = myuplink.MyUplinkHeatPumpDriver(entities=entities)
    driver._access_token = "tok-1"
    driver._token_expiry = time.time() + 3600
    return driver, _resp(json_data=points)


def test_read_sensors_exponerar_rumsborvardet_ur_room_target_punkten():
    driver, resp = _driver_with_points(
        {"indoor_temp": "40033", "room_target": "47398"},
        [{"parameterId": "40033", "value": 21.5, "writable": False},
         {"parameterId": "47398", "value": "21.0", "writable": True}])
    with patch.object(myuplink.requests, "get", return_value=resp):
        result = driver.read_sensors()
    assert result["room_temp_setpoint"] == 21.0         # tal, så fördröjd kontroll kan jämföra


def test_read_water_setpoints_par_och_stoddeklaration():
    driver, resp = _driver_with_points(
        {"water_stop": "47044", "water_start": "47043"},
        [{"parameterId": "47044", "value": 55, "writable": True},
         {"parameterId": "47043", "value": 50.0, "writable": True}])
    assert driver.WATER_STOP_SUPPORTED and driver.WATER_START_SUPPORTED
    with patch.object(myuplink.requests, "get", return_value=resp):
        assert driver.read_water_setpoints() == (55.0, 50.0)
    assert driver._writable["water_stop"] is True


def test_read_water_setpoints_bara_stopp_mappat_och_omappat():
    driver, resp = _driver_with_points(
        {"water_stop": "47044"},
        [{"parameterId": "47044", "value": 40, "writable": True}])
    assert driver.WATER_STOP_SUPPORTED and not driver.WATER_START_SUPPORTED
    with patch.object(myuplink.requests, "get", return_value=resp):
        assert driver.read_water_setpoints() == (40.0, None)
    tom = myuplink.MyUplinkHeatPumpDriver()
    assert not tom.WATER_STOP_SUPPORTED and not tom.WATER_START_SUPPORTED
    with patch.object(myuplink.requests, "get") as mock_get:
        assert tom.read_water_setpoints() is None       # inget mappat: inget API-anrop
    mock_get.assert_not_called()


def test_read_water_setpoints_mappad_punkt_saknas_i_svaret_ger_none():
    driver, resp = _driver_with_points(
        {"water_stop": "47044", "water_start": "47043"},
        [{"parameterId": "47044", "value": 55, "writable": True}])
    with patch.object(myuplink.requests, "get", return_value=resp):
        assert driver.read_water_setpoints() is None    # kan inte kontrolleras just nu
