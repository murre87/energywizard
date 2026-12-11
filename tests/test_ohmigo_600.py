"""Tester för #600: Ohmigo / falsk utetemperatur i house_config och discovery."""
import discovery
import house_config
from drivers.heatpump_ohmigo import OhmigoHeatPumpDriver


def test_house_config_bygger_ohmigo_drivrutin():
    cfg = {
        "heat_pump": {
            "enabled": True,
            "driver": "ohmigo",
            "neutral_room_temp": 21.0,
            "gain": 2.5,
            "max_boost_c": 4.0,
            "entities": {
                "fake_outdoor_temp": "number.ohmigo_outdoor_temp",
                "outdoor_temp": "sensor.real_outdoor",
            },
        }
    }
    drv = house_config.build_heat_pump_driver(cfg)
    assert isinstance(drv, OhmigoHeatPumpDriver)
    assert drv.compute_fake_outdoor(23.0, 0.0) == -4.0


def test_discovery_hittar_ohmigo_i_home_assistant():
    entities = [
        {"e": "number.ohmigo_outdoor_temp", "n": "Ohmigo Outdoor Temp", "m": "Ohmigo", "dn": "Ohmigo WiFi", "u": "°C"},
        {"e": "sensor.utomhustemperatur", "n": "Utomhustemperatur", "dc": "temperature", "u": "°C"},
    ]
    res = discovery.discover_house(entities)
    hp = res.get("heat_pump")
    assert hp is not None
    assert hp["driver"] == "ohmigo"
    assert hp["driver_known"] is True
    assert hp["entities"]["fake_outdoor_temp"] == "number.ohmigo_outdoor_temp"
    assert hp["entities"]["outdoor_temp"] == "sensor.utomhustemperatur"
