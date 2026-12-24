"""#629: värden som HA ändå avvisar med 400 skickas inte, och ändras aldrig (ingen klampning)."""
import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import homeassistant as ha  # noqa: E402
import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_cache():
    saved = dict(ha._states_cache)
    yield
    ha._states_cache.clear()
    ha._states_cache.update(saved)


def _readback(state="1", **attrs):
    """Återläsningssvar: entiteten står på värdet efter skrivningen
    (planner-lärdom 2: bara återläst värde räknas som lyckat)."""
    from unittest.mock import MagicMock
    r = MagicMock()
    r.status_code = 200
    r.json.return_value = {"entity_id": "x.y", "state": state, "attributes": attrs}
    return r


def _with_state(entity_id, **attrs):
    ha._states_cache[entity_id] = {"entity_id": entity_id, "state": "1", "attributes": attrs}


def test_number_outside_min_max_is_not_sent(capsys):
    _with_state("number.charge_current", min=6, max=16)
    with patch.object(ha.requests, "post") as post:
        assert ha.set_number("number.charge_current", 3, force=True) is False
        assert ha.set_number("number.charge_current", 32, force=True) is False
    post.assert_not_called()
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out
    assert any(r["service"] == "number/set_value" for r in ha.rejected_commands())


def test_number_inside_range_and_unknown_bounds_are_sent():
    _with_state("number.charge_current", min=6, max=16)
    _with_state("number.no_bounds")
    gets = [_readback(state="16"), _readback(state="999")]
    with patch.object(ha.requests, "post") as post, \
         patch.object(ha.requests, "get", side_effect=gets):
        post.return_value.raise_for_status.return_value = None
        assert ha.set_number("number.charge_current", 16, force=True) is True
        assert ha.set_number("number.no_bounds", 999, force=True) is True
        sent = [c.kwargs["json"]["value"] for c in post.call_args_list]
    assert sent == ["16", "999"]


def test_select_option_that_does_not_exist_is_not_sent(capsys):
    _with_state("select.battery_mode", options=["Auto", "Charge"])
    with patch.object(ha.requests, "post") as post, \
         patch.object(ha.requests, "get", return_value=_readback(state="Charge")):
        post.return_value.raise_for_status.return_value = None
        assert ha.set_select("select.battery_mode", "Discharge", force=True) is False
        assert ha.set_select("select.battery_mode", "Charge", force=True) is True
    assert post.call_count == 1
    assert "finns inte" in capsys.readouterr().out


def test_climate_is_never_clamped_or_blocked_here():
    """Spa-incidenten: att höja 10 °C till Balboas 26,5 °C skulle värma badet. Climate rörs inte."""
    assert ha._invalid_for_entity("climate.spa", "climate/set_temperature", {"temperature": 10}) is None


def test_climate_outside_min_max_temp_is_refused_not_clamped(capsys):
    """Telemetri 16-17 dec: Balboa fick 10,0 när HA bara tar 26,5-40 (42 ❌-rader). Skickas inte, höjs aldrig."""
    _with_state("climate.spa", min_temp=26.5, max_temp=40)
    with patch.object(ha.requests, "post") as post:
        assert ha.set_climate_temperature("climate.spa", 10) is False
    post.assert_not_called()
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out and "min_temp 26.5" in out
    assert ha._invalid_for_entity("climate.spa", "climate/set_temperature", {"temperature": 38}) is None
    assert ha._invalid_for_entity("climate.spa", "climate/set_temperature", {"hvac_mode": "heat"}) is None
    _with_state("water_heater.vv", min_temp=40, max_temp=65)
    assert ha._invalid_for_entity("water_heater.vv", "water_heater/set_temperature", {"temperature": 70})


class _Resp:
    def __init__(self, status, text="", payload=None):
        self.status_code, self.text, self._payload = status, text, payload

    def json(self):
        return self._payload


def _http_error(status, text):
    return ha.requests.HTTPError(f"{status} Client Error", response=_Resp(status, text))


@pytest.fixture
def _ha_fail_clean():
    saved = dict(ha._ha_fail)
    ha._ha_fail.clear()
    ha._ha_fail["n"] = 0
    yield
    ha._ha_fail.clear()
    ha._ha_fail.update(saved)


def test_tom_400_under_ha_omstart_ar_drift(capsys, _ha_fail_clean):
    """Varje tom "400: Bad Request" hos 2a8a (9, 12, 13, 18 dec) kom när HA startade om: tjänsten fanns inte än."""
    with patch.object(ha.requests, "get", return_value=_Resp(200, payload={"state": "STARTING"})):
        ha._fail("Fel vid switch/turn_off på switch.spa", _http_error(400, "400: Bad Request"))
    out = capsys.readouterr().out
    assert out.startswith("⚠️") and "❌" not in out


def test_tom_400_nar_ha_inte_svarar_eller_nyss_foll_ar_drift(capsys, _ha_fail_clean):
    with patch.object(ha.requests, "get", side_effect=ha.requests.ConnectionError("nere")):
        ha._fail("Fel vid number/set_value", _http_error(400, "400: Bad Request"))
    ha._ha_fail["at"] = ha.time.time() - 60
    with patch.object(ha.requests, "get") as get:
        ha._fail("Fel vid select/select_option", _http_error(400, "400: Bad Request"))
    get.assert_not_called()
    out = capsys.readouterr().out
    assert "❌" not in out and out.count("⚠️") == 2


def test_tom_400_nar_ha_kor_normalt_ar_fortfarande_fel(capsys, _ha_fail_clean):
    with patch.object(ha.requests, "get", return_value=_Resp(200, payload={"state": "RUNNING"})):
        ha._fail("Fel vid switch/turn_on på switch.x", _http_error(400, "400: Bad Request"))
    assert capsys.readouterr().out.startswith("❌")


def test_400_med_forklaring_fragar_inte_ha(capsys, _ha_fail_clean):
    with patch.object(ha.requests, "get") as get:
        ha._fail("Fel vid select", _http_error(400, '{"message":"Option Low is not valid"}'))
    get.assert_not_called()
    out = capsys.readouterr().out
    assert out.startswith("❌") and "Option Low" in out


def test_select_case_mismatch_is_corrected_to_ha_spelling():
    """Telemetri 16-17 dec 2026: "Low" gav 400, alternativen är low/high.
    Exakt en skiftlägesmatchning skickas med HA:s egen stavning."""
    _with_state("select.range", options=["low", "high"])
    with patch.object(ha.requests, "post") as post, \
         patch.object(ha.requests, "get", return_value=_readback(state="low")):
        post.return_value.raise_for_status.return_value = None
        assert ha.set_select("select.range", "Low", force=True) is True
    assert post.call_args.kwargs["json"]["option"] == "low"


def test_select_ambiguous_or_unknown_case_is_still_refused(capsys):
    _with_state("select.mode", options=["Auto", "auto", "Charge"])
    with patch.object(ha.requests, "post") as post:
        assert ha.set_select("select.mode", "AUTO", force=True) is False
        assert ha.set_select("select.mode", "Discharge", force=True) is False
    post.assert_not_called()


def test_validation_fetches_entity_when_cache_miss(monkeypatch):
    """Bulk-cachen rensad efter HA-avbrott: attributen hämtas för just den
    entiteten före skrivning, så ogiltig climate-temp vägras (⚠️) i stället
    för att skickas och ge 400 (❌)."""
    monkeypatch.setattr(ha, "_BASE", "http://ha.local:8123/api")
    saved = dict(ha._ha_fail)
    ha._ha_fail.clear(); ha._ha_fail["n"] = 0
    try:
        with patch.object(ha.requests, "get",
                          return_value=_Resp(200, payload={
                              "entity_id": "climate.spa", "state": "heat",
                              "attributes": {"min_temp": 26.5, "max_temp": 40}})) as get, \
             patch.object(ha.requests, "post") as post:
            assert ha.set_climate_temperature("climate.spa", 10) is False
        get.assert_called_once()
        post.assert_not_called()
    finally:
        ha._ha_fail.clear(); ha._ha_fail.update(saved)


def test_no_entity_fetch_when_ha_just_failed(monkeypatch):
    """HA svarade inte nyss: ingen extra timeout-hämtning före skrivningen."""
    monkeypatch.setattr(ha, "_BASE", "http://ha.local:8123/api")
    saved = dict(ha._ha_fail)
    ha._ha_fail.clear(); ha._ha_fail["n"] = 5; ha._ha_fail["at"] = ha.time.time()
    try:
            # HA nere (5 fel i rad, färskt): kommandot skickas inte alls
            # (2026-12-24) - ingen hämtning, ingen skrivning, ärligt False.
        with patch.object(ha.requests, "get",
                          return_value=_readback(state="heat", temperature=38)) as get, \
             patch.object(ha.requests, "post") as post:
            post.return_value.raise_for_status.return_value = None
            assert ha.set_climate_temperature("climate.spa", 38) is False
            assert post.call_count == 0
        assert get.call_count == 0
        assert post.call_count == 0
    finally:
        ha._ha_fail.clear(); ha._ha_fail.update(saved)
