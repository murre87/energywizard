"""#1396: NIBE S1255 via Nibe Heat Pump och Zaptec Go på svenska.

S1255-givarna heter Current outdoor temperature (BT1) men pumpen har också
Average temperature (BT1). Medelvärdet får inte bli UTE. climate Climate
System S1 och water_heater Hot Water ska kopplas, även när bara BT1 är
påslagen bland givarna (nibe_heatpump stänger av de flesta sensorer från
start). Zaptec Go på svenska heter Laddstatus / Laddar / Min laddström /
Max laddström; strömgränsen är max, aldrig min.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

from discovery import _nibe_bt_entities, _zaptec_charger_entities, discover_house


def ent(e, n, d="dev_s1255", dn="NIBE S1255", m="NIBE", mo="S1255",
        dc=None, u=None, st="1"):
    return {"e": e, "n": n, "a": None, "d": d, "dn": dn, "m": m, "mo": mo,
            "dc": dc, "u": u, "st": st}


S1255 = [
    # Medel-BT1 först: utan företräde för aktuell BT1 blev UTE fel givare
    # eller "–" när medelvärdet saknade värde.
    ent("sensor.average_temperature_bt1_30038", "Average temperature (BT1)",
        dc="temperature", u="°C", st="unavailable"),
    ent("sensor.current_outdoor_temperature_bt1_30002",
        "Current outdoor temperature (BT1)", dc="temperature", u="°C", st="3.7"),
    ent("sensor.supply_line_bt2_30006", "Supply line (BT2)",
        dc="temperature", u="°C", st="32"),
    ent("sensor.return_line_bt3_30008", "Return line (BT3)",
        dc="temperature", u="°C", st="28"),
    ent("sensor.hot_water_top_bt7_30009", "Hot water top (BT7)",
        dc="temperature", u="°C", st="51"),
    ent("sensor.roomsensor_1_1_30027", "Roomsensor 1-1",
        dc="temperature", u="°C", st="21.2"),
    ent("climate.climate_system_s1", "Climate System S1", st="heat"),
    ent("water_heater.hot_water", "Hot Water", st="eco"),
    ent("number.heating_offset_climate_system_1_40031",
        "Heating offset climate system 1", st="0"),
    ent("number.start_temperature_hw_normal_temperature_40060",
        "Start temperature HW normal temperature", u="°C", st="48"),
    ent("number.stop_temperature_hw_normal_temperature_40064",
        "Stop temperature HW normal temperature", u="°C", st="51"),
]


def test_s1255_ute_ar_aktuell_bt1_inte_medel():
    got = _nibe_bt_entities(S1255)
    assert got["outdoor_temp"] == "sensor.current_outdoor_temperature_bt1_30002"
    assert got["indoor_temp"] == "sensor.roomsensor_1_1_30027"
    assert got["room_target"] == "climate.climate_system_s1"
    assert got["water_heater"] == "water_heater.hot_water"
    assert got["water_start"] == "number.start_temperature_hw_normal_temperature_40060"
    assert got["water_stop"] == "number.stop_temperature_hw_normal_temperature_40064"
    assert got["curve_offset"] == "number.heating_offset_climate_system_1_40031"


def test_s1255_bara_bt1_plus_climate_och_water_heater_kartlaggs():
    """nibe_heatpump slår bara på climate och water_heater från start.
    En påslagen BT1 ska räcka tillsammans med dem, annars blir UTE ett
    streck och YAML visar platshållare för climate/water_heater."""
    ents = [
        ent("sensor.current_outdoor_temperature_bt1_30002",
            "Current outdoor temperature (BT1)", dc="temperature", u="°C", st="3.7"),
        ent("climate.climate_system_s1", "Climate System S1", st="heat"),
        ent("water_heater.hot_water", "Hot Water", st="eco"),
    ]
    hp = discover_house(ents)["heat_pump"]
    assert hp["driver"] == "ha_entities"
    assert hp["entities"]["outdoor_temp"] == "sensor.current_outdoor_temperature_bt1_30002"
    assert hp["entities"]["room_target"] == "climate.climate_system_s1"
    assert hp["entities"]["water_heater"] == "water_heater.hot_water"


def test_s1255_guiden_laser_aktuell_ute_ur_upptackten():
    hp = discover_house(S1255)["heat_pump"]
    assert hp["driver"] == "ha_entities"
    assert hp["entities"]["outdoor_temp"] == "sensor.current_outdoor_temperature_bt1_30002"
    assert hp["entities"]["room_target"] == "climate.climate_system_s1"
    assert hp["entities"]["water_heater"] == "water_heater.hot_water"


def _zaptec(names):
    dev = {"a": "Garage", "d": "dev_zaptec_go", "dn": "Zaptec Go",
           "m": "Zaptec", "mo": "Go", "dc": None}
    return [
        {**dev, "e": "sensor.zaptec_go_charger_operation_mode", "n": names["status"],
         "u": None, "st": "connected_charging"},
        {**dev, "e": "switch.zaptec_go_charger_operation_mode", "n": names["switch"],
         "u": None, "st": "on"},
        {**dev, "e": "number.zaptec_go_charger_min_current", "n": names["min"],
         "u": "A", "st": "6"},
        {**dev, "e": "number.zaptec_go_charger_max_current", "n": names["max"],
         "u": "A", "st": "16"},
        {**dev, "e": "sensor.zaptec_go_total_charge_power", "n": names["power"],
         "dc": "power", "u": "W", "st": "0"},
    ]


def test_zaptec_go_svenska_namn_valjer_max_inte_min():
    zap = _zaptec({"status": "Laddstatus", "switch": "Laddar",
                   "min": "Min laddström", "max": "Max laddström",
                   "power": "Laddeffekt"})
    preset = _zaptec_charger_entities(zap)
    assert preset["current_limit"] == "number.zaptec_go_charger_max_current"
    charger = discover_house(zap)["chargers"][0]
    ents = charger["generic_suggestion"]["entities"]
    assert ents["current_limit"] == "number.zaptec_go_charger_max_current"
    assert ents["switch"] == "switch.zaptec_go_charger_operation_mode"
    assert ents["status"] == "sensor.zaptec_go_charger_operation_mode"
    assert "min_current" not in ents["current_limit"]


def test_zaptec_go_engelska_namn_behaller_max():
    zap = _zaptec({"status": "Charger mode", "switch": "Charging",
                   "min": "Charger min current", "max": "Charger max current",
                   "power": "Charge power"})
    ents = discover_house(zap)["chargers"][0]["generic_suggestion"]["entities"]
    assert ents["current_limit"] == "number.zaptec_go_charger_max_current"


def test_guiden_visar_climate_och_water_heater():
    js = open(os.path.join(os.path.dirname(__file__), "..", "webdashboard",
                           "static", "app.js"), encoding="utf-8").read()
    assert '["room_target", "Rumsbörvärde (climate eller number)", "setpoint"]' in js
    assert '["water_heater", "Varmvatten (water_heater, bara stopp)", "water_heater"]' in js
