"""\"Så räknar planen\" (smartbox/battery_plan_view.py) + Igår i historiken.

Planantagandena ska vara exakt motorns kedja (battery_settings ->
battery_limits.resolve -> battery_learning.apply -> planning_kw), och
standardvärden som ingen valt för huset ska märkas som standard.
"""
import os
import sys
from datetime import datetime

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import battery_learning
import battery_plan_view
from energy_history import PERIODS, SWE, period_end, period_start


def _cfg(**bat):
    base = {"enabled": True, "driver": "test", "control": "styr"}
    base.update(bat)
    return {"battery": base}


def test_utan_batteri_ingen_planvy():
    assert battery_plan_view.plan_view({}) == {"has_battery": False}
    assert battery_plan_view.plan_view({"battery": {"enabled": True}}) == {"has_battery": False}


def test_standardvarden_marks_som_standard():
    """Bara kapacitet satt: verkningsgrad 0,9, maxeffekt 5 kW och reserv 20 %
    är tysta standardvärden och ska säga det."""
    v = battery_plan_view.plan_view(_cfg(capacity_kwh=10), {}, soc_pct=50)
    assert v["has_battery"] is True
    assert v["energy_kwh"] == 5.0
    assert v["capacity_kwh"] == 10.0 and v["capacity_source"] == "config"
    assert v["efficiency"] == 0.9 and v["efficiency_source"] == "standard"
    assert v["charge_kw"] == 5.0 and v["charge_source"] == "standard"
    assert v["discharge_kw"] == 5.0 and v["discharge_source"] == "standard"
    assert v["charge_plan_kw"] == 4.0          # schemamarginal 80 %
    assert v["reserve_soc"] == 20.0 and v["reserve_source"] == "standard"
    assert v["ceiling_soc"] == 100.0 and v["ceiling_source"] == "standard"


def test_installda_varden_ar_inte_standard():
    v = battery_plan_view.plan_view(
        _cfg(capacity_kwh=13.5, efficiency=0.92, max_power_w=8000,
             reserve_soc=10, normal_max_soc=90), {}, soc_pct=80)
    assert v["energy_kwh"] == 10.8
    assert v["efficiency"] == 0.92 and v["efficiency_source"] == "config"
    assert v["charge_kw"] == 8.0 and v["charge_source"] == "config"
    assert v["reserve_soc"] == 10.0 and v["reserve_source"] == "config"
    assert v["ceiling_soc"] == 90.0 and v["ceiling_source"] == "config"


def test_riktad_verkningsgrad_och_riktade_tak():
    v = battery_plan_view.plan_view(
        _cfg(capacity_kwh=10, charge_efficiency=0.95, discharge_efficiency=0.94,
             max_charge_w=3000, max_discharge_w=6000), {}, soc_pct=100)
    assert v["efficiency"] == round(0.95 * 0.94, 3)
    assert v["efficiency_source"] == "config"
    assert v["charge_kw"] == 3.0 and v["charge_source"] == "config"
    assert v["discharge_kw"] == 6.0 and v["discharge_source"] == "config"


def test_okand_kapacitet_sags_raka():
    """Utan kapacitet kan planen inte räkna - energin blir None, inte påhittad."""
    v = battery_plan_view.plan_view(_cfg(), {}, soc_pct=50)
    assert v["capacity_kwh"] is None and v["capacity_source"] is None
    assert v["energy_kwh"] is None


def test_inlart_och_uppmatt_vinner_med_kalla():
    model = battery_learning.model_to_dict(
        {"use": {"efficiency": 0.87, "capacity_kwh": 9.6, "charge_kw": 4.2}})
    ew = {battery_learning.SETTING_MODEL: model}
    v = battery_plan_view.plan_view(_cfg(capacity_kwh=10), ew, soc_pct=50)
    assert v["capacity_kwh"] == 9.6 and v["capacity_source"] == "learned"
    assert v["efficiency"] == 0.87 and v["efficiency_source"] == "learned"
    assert v["charge_kw"] == 4.2 and v["charge_source"] == "learned"
    assert v["energy_kwh"] == 4.8


def test_vaxelriktarens_golv_visas():
    """#927: drivrutinsrapporterad minsta nivå över reserven är golvet."""
    v = battery_plan_view.plan_view(_cfg(capacity_kwh=10, reserve_soc=0), {},
                                    soc_pct=50, device_min_soc=15)
    assert v["reserve_soc"] == 0.0
    assert v["discharge_floor_soc"] == 15.0
    assert v["discharge_floor_source"] == "device"


def test_igar_ar_ett_helt_dygn():
    now = datetime(2026, 12, 25, 9, 30, tzinfo=SWE)
    assert "yesterday" in PERIODS
    assert period_start(now, "yesterday") == datetime(2026, 12, 24, tzinfo=SWE)
    assert period_end(now, "yesterday") == datetime(2026, 12, 25, tzinfo=SWE)
    assert period_end(now, "today") == now
    assert period_start(now, "today") == datetime(2026, 12, 25, tzinfo=SWE)
