"""Vitvara utan effektsensor (Miele): beräknad effekt ur energiräknaren ska
förklara tvättmaskinens last i stället för falsk oförklarad-notis (2026-12-27)."""
from appliance_load import EnergyPowerEstimator
from house_config import custom_loads


def test_miele_steg_ger_rimlig_effekt():
    e = EnergyPowerEstimator()
    assert e.update(0, 0.0, "in_use") == 0.0
    w = e.update(180, 0.1, "in_use")          # 0,1 kWh på 3 min = 2 kW värmeelement
    assert 1900 < w < 2100
    assert e.update(300, 0.1, "in_use") == w  # hålls mellan de grova stegen
    assert e.update(180 + 400, 0.1, "in_use") == 0.0   # för gammalt steg: ingen gissning


def test_status_av_och_nollstalld_raknare():
    e = EnergyPowerEstimator()
    e.update(0, 0.0, "in_use"); e.update(180, 0.1, "in_use")
    assert e.update(200, 0.1, "off") == 0.0
    e.update(300, 0.9, "in_use")
    assert e.update(400, 0.0, "in_use") == 0.0   # nytt program, räknaren nollad


def test_custom_loads_energy_status():
    cfg = {"loads": [{"name": "Tvättmaskin", "energy": "sensor.tvattmaskin_energiforbrukning",
                      "status": "sensor.tvattmaskin"},
                     {"name": "Bastu", "power": "sensor.bastu_power"}]}
    out = custom_loads(cfg)
    assert out[0] == {"name": "Tvättmaskin", "entities": [],
                      "energy": "sensor.tvattmaskin_energiforbrukning", "status": "sensor.tvattmaskin"}
    assert out[1]["entities"] == ["sensor.bastu_power"] and out[1]["energy"] is None
