"""#1296: komfort när elen är billig i absoluta tal, även om kvarten är relativt dyr.

Planen visade redan "Jämn komfort hela dygnet" på en billig dag, men gpm sänkte
ändå värmen när priset låg över dygnets billigaste kvart. 10,8 öre och 0,4 öre
blev "Dyr el". Under komfortgränsen (standard samma 0,50 kr som en billig dag)
hålls komfort. 0 stänger av den absoluta gränsen. Ett verkligt högt pris
optimeras som förut. Saknad gräns lämnar facit orört.
"""
import os
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

from gpm import GlobalPriorityManager
import nordpool
from plan_brief import heat_items
import electric_heat_control as electric_heat

NOW = datetime(2026, 12, 27, 10, 20)
DAY = datetime(2026, 12, 27, 0, 0, tzinfo=ZoneInfo("Europe/Stockholm"))


def _heat_state(price, **extra):
    st = {
        "now": NOW, "car_ids": [], "indoor_temp": 20.5, "indoor_min": 19.0, "indoor_max": 22.0,
        "temp_cheap": 19.0, "temp_expensive": 18.0, "current_price": price,
        "dynamic_limit": 0.0, "hysteresis": 0.0, "outdoor_avg_5d": 0.0, "heat_stop_outdoor": 17.0,
        "all_prices": [price] * 96,
    }
    st.update(extra)
    return st


def test_relativt_dyr_kvart_pa_billig_dag_behaller_komfort():
    """Rapport 2026-12-27: planen sa jämn komfort, styrningen sänkte till dyr el vid 0,4 öre."""
    cheap_day = [-0.05] * 48 + [0.004] * 48
    assert nordpool.calculate_day_strategy(cheap_day, 8)["mode"] == "comfort"
    # Styrningen jämför mot dygnets billigaste kvartar: 0,4 öre ligger över −5 öre.
    utan = GlobalPriorityManager().evaluate(_heat_state(0.004))
    assert utan["pump_mode"] == "EXPENSIVE"
    med = GlobalPriorityManager().evaluate(_heat_state(0.004, day_strategy_mode="comfort"))
    assert med["pump_mode"] == "CHEAP"
    assert med["pump_target_temp"] == 19.0
    assert any("Billig dag" in l for l in med["log"])
    assert med["space_heat_price_high"] is False


def test_tio_ore_ar_inte_dyr_el_under_komfortgransen():
    """Ursprunglig observation: spot 10,8 öre, prisläge Dyr el, kurvan sänkt."""
    st = _heat_state(0.108, dynamic_limit=0.05, hysteresis=0.01, comfort_below_price=0.50)
    a = GlobalPriorityManager().evaluate(st)
    assert a["pump_mode"] == "CHEAP"
    assert a["pump_target_temp"] == 19.0
    assert any("Lågt elpris" in l for l in a["log"])


def test_hogt_pris_optimeras_som_forut():
    a = GlobalPriorityManager().evaluate(_heat_state(
        1.80, dynamic_limit=0.80, hysteresis=0.10, comfort_below_price=0.50,
        temp_cheap=22.0, temp_expensive=20.0))
    assert a["pump_mode"] == "EXPENSIVE"
    assert a["pump_target_temp"] == 20.0


def test_noll_stanger_av_absolut_grans_men_billig_dag_galler():
    av = GlobalPriorityManager().evaluate(_heat_state(
        0.108, dynamic_limit=0.05, hysteresis=0.01, comfort_below_price=0.0))
    assert av["pump_mode"] == "EXPENSIVE"
    dag = GlobalPriorityManager().evaluate(_heat_state(
        0.108, dynamic_limit=0.05, hysteresis=0.01, comfort_below_price=0.0,
        day_strategy_mode="comfort"))
    assert dag["pump_mode"] == "CHEAP"


def test_saknad_grans_lamnar_relativa_regeln():
    a = GlobalPriorityManager().evaluate(_heat_state(0.108, dynamic_limit=0.05, hysteresis=0.01))
    assert a["pump_mode"] == "EXPENSIVE"


def test_komfortgolv_gar_fore_lag_pris():
    a = GlobalPriorityManager().evaluate(_heat_state(
        0.108, comfort_below_price=0.50, indoor_temp=17.5, indoor_min=19.0))
    assert a["pump_target_temp"] >= 19.0


def test_standardgransen_ar_billig_dag(monkeypatch):
    monkeypatch.setattr(nordpool, "PRICE_SOURCE", "elprisetjustnu")
    monkeypatch.setattr(nordpool, "price_scale", lambda c=None: 1.0)
    monkeypatch.setattr(nordpool, "prices_include_vat", lambda: False)
    assert nordpool.cheap_day_avg_limit() == 0.50
    import ew_settings
    monkeypatch.setattr(ew_settings, "get", lambda key, default=None: None)
    assert nordpool.comfort_below_price() == 0.50
    monkeypatch.setattr(ew_settings, "get", lambda key, default=None: 0)
    assert nordpool.comfort_below_price() == 0.0
    monkeypatch.setattr(ew_settings, "get", lambda key, default=None: 0.20)
    assert nordpool.comfort_below_price() == 0.20


def _prices(hourly, day=DAY):
    """24 timpriser -> 96 kvartspriser, samma upplösning som elpriser-tabellen."""
    return [(day + timedelta(minutes=15 * i), hourly[i // 4]) for i in range(96)]


def test_planen_visar_komfort_under_absolut_grans():
    hourly = [0.05] * 8 + [0.35] * 8 + [1.80] * 8
    utan = heat_items(_prices(hourly), DAY.replace(hour=10), nordpool.calculate_day_strategy, 8)
    assert utan[0]["mode"] == "EXPENSIVE"
    med = heat_items(_prices(hourly), DAY.replace(hour=10), nordpool.calculate_day_strategy, 8,
                     comfort_below_price=0.50)
    assert med[0]["mode"] == "CHEAP"
    assert any(i["mode"] == "EXPENSIVE" for i in med)


def test_elvarme_foljer_samma_komfortgrans():
    ctrl = electric_heat.Controller({"enabled": True, "control": False, "zones": [
        {"entity": "climate.sovrum", "min_c": 15, "max_c": 21}]})
    now = datetime(2026, 12, 27, 10, 20)
    ctrl.tick(now, 1.80, 0.80, 0.10, 0, False, False, False, lambda _e: 18,
              lambda *_: None, lambda *_: None, False)
    assert ctrl.mode == "EXPENSIVE"
    ctrl.tick(now, 0.108, 0.05, 0.01, 0, False, False, False, lambda _e: 18,
              lambda *_: None, lambda *_: None, False, comfort_below_price=0.50)
    assert ctrl.mode == "CHEAP"
    ctrl.tick(now, 0.004, 0.001, 0.0, 0, False, False, False, lambda _e: 18,
              lambda *_: None, lambda *_: None, False, day_strategy_mode="comfort")
    assert ctrl.mode == "CHEAP"
