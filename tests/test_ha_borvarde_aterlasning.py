"""HA-återläsning av börvärden: läsningar vid 0/2/5/10 s, aldrig omskick.

Långsamma integrationer uppdaterar inte attributet inom 2 s; förut gav det
falskt "stämmer inte" fast kommandot landat. Nu läses number/climate/
water_heater fyra gånger (pauserna injiceras/mockas, testerna sover inte),
och set_climate_temperature har samma läs-före-skriv som set_number.
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))
import homeassistant as ha  # noqa: E402


def _get_resp(entity_id, state, attrs=None):
    r = MagicMock()
    r.status_code = 200
    r.json.return_value = {"entity_id": entity_id, "state": state,
                           "attributes": attrs or {}}
    r.raise_for_status.return_value = None
    return r


def _post_resp():
    r = MagicMock()
    r.status_code = 200
    r.raise_for_status.return_value = None
    return r


def _climate(entity_id, temp, state="heat"):
    return _get_resp(entity_id, state,
                     {"temperature": temp, "min_temp": 5, "max_temp": 35})


def test_climate_gammalt_gammalt_nytt_ger_true_och_en_post():
    # Förkontroll (gammalt) + återläsning gammalt, gammalt, nytt vid 5 s.
    gets = [_climate("climate.pump", 20.0), _climate("climate.pump", 20.0),
            _climate("climate.pump", 20.0), _climate("climate.pump", 21.0)]
    sleeps = []
    with patch.object(ha.requests, "get", side_effect=gets) as get,          patch.object(ha.requests, "post", return_value=_post_resp()) as post,          patch.object(ha.time, "sleep", side_effect=sleeps.append):
        assert ha.set_climate_temperature("climate.pump", 21.0) is True
    assert post.call_count == 1            # aldrig omskick, bara läsningar
    assert get.call_count == 4
    assert sleeps == [2, 3]                # läsningar vid 0/2/5 s


def test_number_gammalt_gammalt_nytt_ger_true_och_en_post():
    gets = [_get_resp("number.borvarde", "10", {"min": 0, "max": 100}),
            _get_resp("number.borvarde", "10", {"min": 0, "max": 100}),
            _get_resp("number.borvarde", "10", {"min": 0, "max": 100}),
            _get_resp("number.borvarde", "16", {"min": 0, "max": 100})]
    sleeps = []
    with patch.object(ha.requests, "get", side_effect=gets),          patch.object(ha.requests, "post", return_value=_post_resp()) as post,          patch.object(ha.time, "sleep", side_effect=sleeps.append):
        assert ha.set_number("number.borvarde", 16) is True
    assert post.call_count == 1
    assert sleeps == [2, 3]


def test_water_heater_gammalt_gammalt_nytt_ger_true_och_en_post():
    ent = "water_heater.vvb"
    # Första GET är valideringens cache-hämtning, sedan återläsning
    # gammalt, gammalt, nytt.
    gets = [_get_resp(ent, "heat_pump", {"temperature": 50, "min_temp": 30, "max_temp": 75}),
            _get_resp(ent, "heat_pump", {"temperature": 50, "min_temp": 30, "max_temp": 75}),
            _get_resp(ent, "heat_pump", {"temperature": 50, "min_temp": 30, "max_temp": 75}),
            _get_resp(ent, "heat_pump", {"temperature": 55, "min_temp": 30, "max_temp": 75})]
    sleeps = []
    with patch.object(ha.requests, "get", side_effect=gets),          patch.object(ha.requests, "post", return_value=_post_resp()) as post,          patch.object(ha.time, "sleep", side_effect=sleeps.append):
        r = ha.post_service("water_heater/set_temperature",
                            {"entity_id": ent, "temperature": 55}, 5)
    assert r is not None
    assert post.call_count == 1
    assert sleeps == [2, 3]


def test_aterlasning_ger_upp_forst_efter_10s():
    # Fyra läsningar (0/2/5/10 s) med gammalt värde: False, en enda POST.
    gets = [_climate("climate.pump", 20.0)] * 5   # förkontroll + 4 läsningar
    sleeps = []
    with patch.object(ha.requests, "get", side_effect=gets) as get,          patch.object(ha.requests, "post", return_value=_post_resp()) as post,          patch.object(ha.time, "sleep", side_effect=sleeps.append):
        assert ha.set_climate_temperature("climate.pump", 21.0) is False
    assert post.call_count == 1
    assert get.call_count == 5
    assert sleeps == [2, 3, 5]


def test_climate_redan_ratt_varde_kvitteras_utan_post():
    # Samma förkontroll som number: står börvärdet rätt skickas ingenting.
    with patch.object(ha.requests, "get",
                      return_value=_climate("climate.pump", 21.0)) as get,          patch.object(ha.requests, "post") as post:
        assert ha.set_climate_temperature("climate.pump", 21.0) is True
    assert post.call_count == 0
    assert get.call_count == 1


def test_climate_offline_med_gammalt_attribut_kvitteras_inte():
    # unavailable behåller gamla attribut i HA: det är inget kvitto, och
    # kommandot skickas inte till en offline entitet.
    with patch.object(ha.requests, "get",
                      return_value=_climate("climate.pump", 21.0, state="unavailable")),          patch.object(ha.requests, "post") as post:
        assert ha.set_climate_temperature("climate.pump", 21.0) is False
    assert post.call_count == 0


def test_aterlasning_injicerbar_utan_att_sova():
    gets = [_climate("climate.pump", 20.0), _climate("climate.pump", 21.0)]
    sleeps = []
    with patch.object(ha.requests, "get", side_effect=gets):
        assert ha._readback_matches(
            "climate.pump", "climate/set_temperature",
            {"entity_id": "climate.pump", "temperature": 21.0},
            delays=(7,), sleep=sleeps.append) is True
    assert sleeps == [7]
    # Övriga tjänster behåller det korta schemat 0/2 s.
    assert ha._READBACK_DEFAULT_DELAYS_S == (2,)
    assert ha._READBACK_DELAYS_S["climate/set_temperature"] == (2, 3, 5)


def test_bilklimat_hvac_slapar_faller_inte_kommandot():
    # Emils video 2026-12-29: Leaf/Tesla-entiteten växlar läge först
    # 15-40 s efter trycket. Återläsningen vid 0/2 s ser gammalt läge,
    # men kommandot är skickat (HA 200) och ska inte fällas - appen
    # visade falskt "Bilen svarade inte på klimatkommandot".
    ent = "climate.leaf_climate"
    gets = [_get_resp(ent, "off"), _get_resp(ent, "off"), _get_resp(ent, "off")]
    sleeps = []
    with patch.object(ha.requests, "get", side_effect=gets), \
         patch.object(ha.requests, "post", return_value=_post_resp()) as post, \
         patch.object(ha.time, "sleep", side_effect=sleeps.append):
        r = ha.post_service("climate/set_hvac_mode",
                            {"entity_id": ent, "hvac_mode": "heat_cool"}, 60)
    assert r is not None
    assert post.call_count == 1


def test_bilklimat_hvac_upprepade_tryck_blockeras_inte_av_guarden():
    ent = "climate.tesla_hvac"
    for _ in range(6):
        gets = [_get_resp(ent, "heat_cool")] * 3
        with patch.object(ha.requests, "get", side_effect=gets), \
             patch.object(ha.requests, "post", return_value=_post_resp()) as post, \
             patch.object(ha.time, "sleep", side_effect=lambda s: None):
            r = ha.post_service("climate/set_hvac_mode",
                                {"entity_id": ent, "hvac_mode": "off"}, 60)
        assert r is not None and post.call_count == 1
