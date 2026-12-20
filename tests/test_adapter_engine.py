"""Generisk adaptermotor + genererade mocktester ur matrisen.

En motor, profildata per märke. Varje profil i registret får samma
mocktest: diagnostik ärlig, läs-märken vägras, styrbara kräver
entiteter och planerar bara säkra kommandon.
"""
import pytest

import adapter_engine
import brand_control


def ent(e, n="", u=None, options=None):
    d = {"e": e, "n": n, "u": u, "st": "0"}
    if options is not None:
        d["options"] = options
    return d


@pytest.mark.parametrize("brand,role,level,path,desc", brand_control.BRANDS)
def test_every_profile_diagnostics_and_safety(brand, role, level, path, desc):
    diag = adapter_engine.diagnostics(brand, role, [])
    assert diag and diag[0]["code"] and diag[0]["message"] and diag[0]["action"]
    if level in ("lases", "saknas"):
        assert diag[0]["code"] == "read_only_brand"
        assert adapter_engine.plan_commands(brand, role, "charge", []) == []
        assert adapter_engine.verify(brand, role, [])["ok"] is False
    else:
        assert diag[0]["code"] == "missing_required_signal"


def test_battery_engine_plans_and_restores():
    ents = [ent("select.givtcp_mode", "Mode", options=["Eco", "Timed Charge", "Timed Export"]),
            ent("number.givtcp_battery_charge_rate", "Battery Charge Rate", u="W")]
    steps = adapter_engine.plan_commands("GivEnergy", "battery", "charge", ents, power_w=3000)
    assert steps[0]["data"]["option"] == "Timed Charge"
    assert steps[1]["data"]["value"] == 3000
    auto = adapter_engine.plan_commands("GivEnergy", "battery", "auto", ents)
    assert auto[0]["data"]["option"] == "Eco"


def test_charger_engine_never_locks():
    ents = [ent("sensor.alfen_status", "Status"),
            ent("switch.alfen_charging", "Charging"),
            ent("switch.alfen_lock", "Lock"),
            ent("number.alfen_current_limit", "Current Limit", u="A")]
    steps = adapter_engine.plan_commands("Alfen", "charger", "turn_off", ents, limit_a=6)
    assert all("lock" not in s["data"]["entity_id"] for s in steps)
    assert steps[0]["service"] == "switch.turn_off"


def test_heatpump_sg_ready_and_climate():
    ents = [ent("select.pump_sg_ready", "SG Ready", options=["Block", "Normal", "Extra", "Max"])]
    steps = adapter_engine.plan_commands("SG Ready", "heatpump", "block", ents)
    assert steps[0]["data"]["option"] == "Block"
    ents = [ent("climate.ivt", "IVT")]
    steps = adapter_engine.plan_commands("IVT", "heatpump", "set_room_temp", ents, target_c=20.5)
    assert steps[0]["service"] == "climate.set_temperature"


def test_spa_solar_car_engine():
    steps = adapter_engine.plan_commands(
        "Jacuzzi", "spa", "set_target_temp", [ent("climate.jacuzzi", "Jacuzzi")], target_c=38)
    assert steps[0]["data"]["temperature"] == 38
    steps = adapter_engine.plan_commands(
        "APsystems", "solar", "set_export_limit",
        [ent("number.apsystems_output_limit", "Output Limit", u="W")], power_w=800)
    assert steps[0]["data"]["value"] == 800
    steps = adapter_engine.plan_commands(
        "Kia", "car", "set_climate",
        [ent("climate.kia", "Kia"), ent("number.kia_charge_limit", "Charge Limit", u="%")],
        limit_a=80)
    assert steps[0]["service"] == "climate.turn_on"
    assert steps[1]["data"]["value"] == 80


def test_execute_shadow_simulates(monkeypatch):
    monkeypatch.setenv("SHADOW_MODE", "true")
    ents = [ent("select.givtcp_mode", "Mode", options=["Eco", "Timed Charge"])]
    result = adapter_engine.execute("GivEnergy", "battery", "charge", ents)
    assert result["ok"] and result["simulated"] is True
    ver = adapter_engine.verify("GivEnergy", "battery", ents)
    assert ver["ok"] and ver["owner_enable_required"] is True


def test_sunspec_standard_engine():
    import sunspec
    regs = [0x5375, 0x6E53, 1, 4, 0, 0, 0, 0, 103, 10] + [0] * 10 + [124, 8] + [0] * 8 + [0xFFFF, 0]
    chain = sunspec.parse_model_chain(regs)
    assert [m for m, _s, _l in chain] == [1, 103, 124]
    assert sunspec.storage_control_plan("charge", 2500, 5000)["InWRte"] == 50.0
    assert sunspec.storage_control_plan("hold")["StorCtl_Mod"] == 0b11
    assert sunspec.storage_control_plan("auto") == {"StorCtl_Mod": 0}
    assert sunspec.export_limit_plan(30)["WMaxLimPct"] == 30
    assert sunspec.parse_model_chain([1, 2, 3]) == []
