"""#1296: på en komfortdag sänks inte värmen bara för att en kvart är relativt dyr."""
from test_heat_feedback import NOW


def _eval(**extra):
    from gpm import GlobalPriorityManager
    base = {"now": NOW, "car_ids": [], "indoor_temp": 20.5, "indoor_min": 19.0,
            "indoor_max": 22.0, "temp_cheap": 22.0, "temp_expensive": 19.0,
            "current_price": 0.004, "dynamic_limit": 0.002, "hysteresis": 0.0,
            "outdoor_avg_5d": 2.0, "heat_stop_outdoor": 17.0, "water_temp": 50.0,
            "water_target_normal": 50.0, "hw_profile": {}}
    return GlobalPriorityManager().evaluate({**base, **extra})


def test_relativt_dyr_kvart_sanker_som_forut_utan_komfortlage():
    a = _eval()
    assert a["pump_mode"] == "EXPENSIVE"
    assert a["pump_target_temp"] == 19.0


def test_komfortdag_behaller_billig_el_och_komforttemperatur():
    a = _eval(price_strategy_mode="comfort")
    assert a["pump_mode"] == "CHEAP"
    assert a["pump_target_temp"] == 22.0
    assert a["space_heat_price_high"] is False
    assert any("Komfortdag" in line for line in a["log"])


def test_optimeringsdag_andras_inte():
    a = _eval(price_strategy_mode="optimize", current_price=1.8, dynamic_limit=1.0, hysteresis=0.1)
    assert a["pump_mode"] == "EXPENSIVE"


def test_main_skickar_strategilaget():
    src = open(__file__.replace("tests/test_issue_1296_komfort.py", "smartbox/main.py"), encoding="utf-8").read()
    assert "price_strategy_mode" in src
