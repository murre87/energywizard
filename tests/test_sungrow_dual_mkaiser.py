"""Sungrow dual via mkaiser-paketet (#1050): två växelriktare/batteribankar blir ETT batteri.

Syntetiska entiteter efter yaml-paketets namn: kopian per växelriktare döps om med suffix
("EMS mode inv 1" / "Battery level inv 2") eller behåller namnen och HA skiljer entity-id med _2.
En bank kräver hela trion EMS + forced + SOC med samma suffix, en fantombank (kapacitet 0)
hoppas över, och en enda bank ger exakt samma skalära form som före #1050.
"""
from unittest.mock import call, patch

from discovery import _sungrow_mkaiser, discover_house
from drivers.battery_generic import GenericBatteryDriver
from drivers.solar_generic import GenericNumberSolarDriver


def _bank(suffix="", id_suffix="", capacity=None):
    """En mkaiser-bank: suffix i friendly name (' inv 1') och/eller id_suffix i entity-id ('_2')."""
    def e(domain, slug, name, u=None, st="50"):
        return {"e": f"{domain}.{slug}{id_suffix}", "n": name + suffix, "a": None, "d": None,
                "dn": None, "m": None, "mo": None, "dc": None, "u": u, "st": st}
    ents = [e("sensor", "battery_level", "Battery level", "%", "55"),
            e("sensor", "battery_charging_power_signed", "Battery charging power signed", "W", "0"),
            e("select", "ems_mode", "EMS mode", st="Self-consumption mode (default)"),
            e("select", "battery_forced_charge_discharge", "Battery forced charge discharge", st="Stop (default)"),
            e("number", "battery_forced_charge_discharge_power", "Battery forced charge discharge power", "W", "0")]
    if capacity is not None:
        ents.append(e("sensor", "battery_capacity", "Battery capacity", "kWh", str(capacity)))
    return ents


# ---------- discovery ----------

def test_tva_banker_inv1_inv2_blir_ett_batteri_med_listor():
    b = discover_house(_bank(" inv 1", "_inv_1", capacity=12.8) + _bank(" inv 2", "_inv_2", capacity=9.6))["battery"]
    gs = b["generic_suggestion"]
    assert gs["preset"] == "sungrow_mkaiser"
    assert gs["entities"]["soc"] == ["sensor.battery_level_inv_1", "sensor.battery_level_inv_2"]
    assert gs["entities"]["power"] == ["sensor.battery_charging_power_signed_inv_1",
                                       "sensor.battery_charging_power_signed_inv_2"]
    assert gs["entities"]["charge_power"] == ["number.battery_forced_charge_discharge_power_inv_1",
                                              "number.battery_forced_charge_discharge_power_inv_2"]
    assert gs["entities"]["discharge_power"] == gs["entities"]["charge_power"]
    for intent in ("auto", "idle", "charge", "discharge"):
        assert len(gs["modes"][intent]) == 4, intent        # EMS + forced per bank
    assert gs["modes"]["charge"] == {
        "select.ems_mode_inv_1": "Forced mode",
        "select.battery_forced_charge_discharge_inv_1": "Forced charge",
        "select.ems_mode_inv_2": "Forced mode",
        "select.battery_forced_charge_discharge_inv_2": "Forced charge"}
    assert gs["modes"]["auto"]["select.ems_mode_inv_2"] == "Self-consumption mode (default)"
    assert b["banks"] == ["Sungrow inv 1", "Sungrow inv 2"]
    assert b["soc_entity"] == "sensor.battery_level_inv_1, sensor.battery_level_inv_2"
    assert "2 växelriktare" in b["note"] and "bank_kwh" in b["note"] and "skuggläge" in b["note"]


def test_utan_suffix_plus_inv2_ar_tva_banker():
    b = _sungrow_mkaiser(_bank() + _bank(" inv 2", "_inv_2"))
    assert b["generic_suggestion"]["entities"]["soc"] == ["sensor.battery_level", "sensor.battery_level_inv_2"]
    assert b["banks"] == ["Sungrow", "Sungrow inv 2"]


def test_samma_namn_med_2_i_entity_id_ar_tva_banker():
    b = _sungrow_mkaiser(_bank() + _bank(id_suffix="_2"))
    gs = b["generic_suggestion"]
    assert gs["entities"]["soc"] == ["sensor.battery_level", "sensor.battery_level_2"]
    assert gs["entities"]["charge_power"] == ["number.battery_forced_charge_discharge_power",
                                              "number.battery_forced_charge_discharge_power_2"]
    assert len(gs["modes"]["discharge"]) == 4
    assert "select.ems_mode_2" in gs["modes"]["discharge"]


def test_fantombank_med_kapacitet_noll_hoppas_over():
    b = _sungrow_mkaiser(_bank(" inv 1", "_inv_1", capacity=12.8) + _bank(" inv 2", "_inv_2", capacity=0))
    gs = b["generic_suggestion"]
    assert gs["entities"]["soc"] == "sensor.battery_level_inv_1"     # skalär form, en riktig bank
    assert "banks" not in b


def test_ofullstandig_trio_foreslas_aldrig():
    half = [x for x in _bank(" inv 2", "_inv_2") if "forced_charge_discharge" not in x["e"]
            or x["e"].startswith("number.")]
    b = _sungrow_mkaiser(_bank(" inv 1", "_inv_1") + half)
    assert b["generic_suggestion"]["entities"]["soc"] == "sensor.battery_level_inv_1"
    assert _sungrow_mkaiser(half) is None                            # ingen hel bank alls


def test_en_bank_exakt_samma_skalara_form_som_forut():
    assert _sungrow_mkaiser(_bank()) == {
        "device_name": "Sungrow", "maker": "Sungrow", "soc_entity": "sensor.battery_level",
        "power_entity": "sensor.battery_charging_power_signed",
        "driver": None, "driver_known": False, "control_preset": "sungrow_mkaiser",
        "generic_suggestion": {
            "driver": "generic", "preset": "sungrow_mkaiser",
            "entities": {"soc": "sensor.battery_level", "power": "sensor.battery_charging_power_signed",
                         "charge_power": "number.battery_forced_charge_discharge_power",
                         "discharge_power": "number.battery_forced_charge_discharge_power"},
            "modes": {"auto": {"select.ems_mode": "Self-consumption mode (default)",
                               "select.battery_forced_charge_discharge": "Stop (default)"},
                      "idle": {"select.ems_mode": "Forced mode",
                               "select.battery_forced_charge_discharge": "Stop (default)"},
                      "charge": {"select.ems_mode": "Forced mode",
                                 "select.battery_forced_charge_discharge": "Forced charge"},
                      "discharge": {"select.ems_mode": "Forced mode",
                                    "select.battery_forced_charge_discharge": "Forced discharge"}}},
        "note": "Sungrow (mkaiser): provad mot yaml-filen, inte på riktig hårdvara - börja i skuggläge."}


# ---------- batteridrivrutin: fördelning + rollback ----------

MODES = {"auto": {"select.ems1": "Self-consumption mode (default)", "select.fcd1": "Stop (default)",
                  "select.ems2": "Self-consumption mode (default)", "select.fcd2": "Stop (default)"},
         "charge": {"select.ems1": "Forced mode", "select.fcd1": "Forced charge",
                    "select.ems2": "Forced mode", "select.fcd2": "Forced charge"},
         "discharge": {"select.ems1": "Forced mode", "select.fcd1": "Forced discharge",
                       "select.ems2": "Forced mode", "select.fcd2": "Forced discharge"}}
ENTS = {"soc": ["sensor.soc1", "sensor.soc2"], "power": ["sensor.p1", "sensor.p2"],
        "charge_power": ["number.cp1", "number.cp2"], "discharge_power": ["number.cp1", "number.cp2"]}


def _driver(**extra):
    return GenericBatteryDriver(entities={**ENTS, **extra}, modes=MODES)


def _attrs(ha, spec):
    """spec: entity -> (unit, max). Saknad entitet/nyckel = None (inget känt tak)."""
    ha.get_attribute.side_effect = lambda e, k: dict(zip(("unit_of_measurement", "max"), spec.get(e, (None, None)))).get(k)


def test_effekt_fordelas_efter_bank_kwh_och_skrivs_fore_lagen():
    d = _driver(bank_kwh=[10, 5])
    with patch("drivers.battery_generic.homeassistant") as ha:
        _attrs(ha, {})
        ha.set_number.return_value = ha.set_select.return_value = True
        assert d.apply_intent("charge", 3000)
    assert ha.set_number.call_args_list == [call("number.cp1", 2000), call("number.cp2", 1000)]
    kinds = [c[0] for c in ha.mock_calls if c[0] in ("set_number", "set_select")]
    assert kinds == ["set_number", "set_number"] + ["set_select"] * 4
    assert ha.set_select.call_args_list == [call(e, o) for e, o in MODES["charge"].items()]


def test_lika_fordelning_utan_bank_kwh_och_waterfill_mot_tak():
    d = _driver()
    with patch("drivers.battery_generic.homeassistant") as ha:
        _attrs(ha, {"number.cp1": ("W", 1000), "number.cp2": ("W", 10000)})
        ha.set_number.return_value = ha.set_select.return_value = True
        assert d.apply_intent("discharge", 3000)
    # Lika vore 1500/1500 men bank 1 kapar vid 1000 - resten går till bank 2, totalen består.
    assert ha.set_number.call_args_list == [call("number.cp1", 1000), call("number.cp2", 2000)]


def test_tak_i_kw_raknas_om_till_watt():
    d = _driver()
    with patch("drivers.battery_generic.homeassistant") as ha:
        _attrs(ha, {"number.cp1": ("kW", 1), "number.cp2": ("W", 10000)})
        ha.set_number.return_value = ha.set_select.return_value = True
        assert d.apply_intent("charge", 3000)
    assert ha.set_number.call_args_list == [call("number.cp1", 1.0), call("number.cp2", 2000)]


def test_delvis_effektfel_rullar_tillbaka_till_auto_utan_lagesbyte():
    d = _driver(bank_kwh=[10, 10])
    with patch("drivers.battery_generic.homeassistant") as ha:
        _attrs(ha, {})
        ha.set_number.side_effect = [True, False]
        ha.set_select.return_value = True
        assert d.apply_intent("charge", 2000) is False
    # Inget tvångsläge skrevs; alla banker rullades tillbaka till auto.
    assert ha.set_select.call_args_list == [call(e, o) for e, o in MODES["auto"].items()]


def test_delvis_lagesfel_forsoker_alla_och_rullar_tillbaka_till_auto():
    d = _driver(bank_kwh=[10, 10])
    with patch("drivers.battery_generic.homeassistant") as ha:
        _attrs(ha, {})
        ha.set_number.return_value = True
        ha.set_select.side_effect = [True, False, True, True] + [True] * 4
        assert d.apply_intent("charge", 2000) is False
    assert ha.set_select.call_args_list == ([call(e, o) for e, o in MODES["charge"].items()]
                                            + [call(e, o) for e, o in MODES["auto"].items()])


def test_rollback_tolkar_aldrig_tjanststeg_som_selectar():
    d = GenericBatteryDriver(entities=ENTS, modes={
        "auto": {"service": "x.stop", "data": {}},
        "charge": {"service": "x.charge", "data": {}, "power_field": "power"}})
    with patch("drivers.battery_generic.homeassistant") as ha:
        _attrs(ha, {})
        ha.set_number.side_effect = [True, False]
        assert d.apply_intent("charge", 2000) is False
    ha.set_select.assert_not_called()
    ha.call_service.assert_not_called()


def test_skalar_batteriform_oforandrad():
    d = GenericBatteryDriver(entities={"soc": "sensor.soc", "charge_power": "number.cp"},
                             modes={"auto": {"select.ems": "Self-consumption mode (default)",
                                             "select.fcd": "Stop (default)"},
                                    "charge": {"select.ems": "Forced mode", "select.fcd": "Forced charge"}})
    with patch("drivers.battery_generic.homeassistant") as ha:
        _attrs(ha, {})
        ha.set_number.return_value = ha.set_select.return_value = True
        assert d.apply_intent("charge", 2500)
    assert ha.set_number.call_args_list == [call("number.cp", 2500)]
    assert ha.set_select.call_args_list == [call("select.ems", "Forced mode"), call("select.fcd", "Forced charge")]


# ---------- soldrivrutin: listor ----------

SOLAR_W = {"export_limit_w": ["number.el1", "number.el2"],
           "export_limit_switch": ["switch.el1", "switch.el2"]}


def test_exportgrans_watt_per_vaxelriktare_mot_eget_max():
    d = GenericNumberSolarDriver(entities=SOLAR_W)
    with patch("drivers.solar_generic.homeassistant") as ha:
        ha.get_attribute.side_effect = lambda e, k: {"number.el1": 10000, "number.el2": 5000}[e]
        ha.set_number.return_value = ha.set_switch.return_value = True
        assert d.set_export_limit_pct(30) is True
        assert d.set_export_limit_pct(100) is True
    assert ha.set_number.call_args_list == [call("number.el1", 3000), call("number.el2", 1500),
                                            call("number.el1", 10000), call("number.el2", 5000)]
    assert ha.set_switch.call_args_list == [call("switch.el1", True), call("switch.el2", True),
                                            call("switch.el1", False), call("switch.el2", False)]


def test_exportgrans_okant_max_pa_en_vaxelriktare_skriver_ingenting():
    d = GenericNumberSolarDriver(entities=SOLAR_W)
    with patch("drivers.solar_generic.homeassistant") as ha:
        ha.get_attribute.side_effect = lambda e, k: {"number.el1": 10000, "number.el2": None}[e]
        assert d.set_export_limit_pct(30) is False
    ha.set_number.assert_not_called()
    ha.set_switch.assert_not_called()


def test_exportgrans_procentlista_och_vagd_avlasning():
    d = GenericNumberSolarDriver(entities={"export_limit_pct": ["number.p1", "number.p2"],
                                           "export_limit_switch": ["switch.p1", "switch.p2"],
                                           "export_limit_max_w": [10000, 5000]})
    with patch("drivers.solar_generic.homeassistant") as ha:
        ha.set_number.return_value = ha.set_switch.return_value = True
        assert d.set_export_limit_pct(40) is True
        assert ha.set_number.call_args_list == [call("number.p1", 40), call("number.p2", 40)]
        assert ha.set_switch.call_args_list == [call("switch.p1", True), call("switch.p2", True)]
        vals = {"number.p1": 20.0, "number.p2": 50.0, "switch.p1": 1.0, "switch.p2": 1.0}
        ha._get_numeric_state.side_effect = lambda e: vals[e]
        assert d.get_export_limit_pct() == 30.0          # (20*10000 + 50*5000) / 15000
        vals["switch.p1"] = 0.0                          # växelriktare 1 ostrypt = 100 %
        assert d.get_export_limit_pct() == 83.3          # (100*10000 + 50*5000) / 15000


def test_exportgrans_watt_vagd_avlasning_och_alla_switchar_av():
    d = GenericNumberSolarDriver(entities=SOLAR_W)
    with patch("drivers.solar_generic.homeassistant") as ha:
        ha.get_attribute.side_effect = lambda e, k: {"number.el1": 10000, "number.el2": 5000}[e]
        vals = {"number.el1": 2500.0, "number.el2": 5000.0, "switch.el1": 1.0, "switch.el2": 1.0}
        ha._get_numeric_state.side_effect = lambda e: vals[e]
        assert d.get_export_limit_pct() == 50.0          # 25 % av 10 kW + 100 % av 5 kW, vägt
        vals["switch.el1"] = vals["switch.el2"] = 0.0
        assert d.get_export_limit_pct() == 100.0


def test_exportgrans_skalar_form_oforandrad():
    d = GenericNumberSolarDriver(entities={"export_limit_w": "number.el",
                                           "export_limit_switch": "switch.el"})
    with patch("drivers.solar_generic.homeassistant") as ha:
        ha.get_attribute.return_value = 10000
        ha.set_number.return_value = ha.set_switch.return_value = True
        assert d.set_export_limit_pct(30) is True
        ha._get_numeric_state.side_effect = lambda e: {"switch.el": 1.0, "number.el": 2500.0}[e]
        assert d.get_export_limit_pct() == 25.0
    ha.set_number.assert_called_once_with("number.el", 3000)
    ha.set_switch.assert_called_once_with("switch.el", True)


# ---------- topologigrind + exportgräns i discovery (#1050) ----------

def test_master_slave_aggregerar_lasning_men_styr_bara_master():
    b = _sungrow_mkaiser(_bank(" master", "_master", capacity=12.8)
                         + _bank(" slave", "_slave", capacity=9.6))
    gs = b["generic_suggestion"]
    assert b["topology"] == "master_slave"
    assert gs["entities"]["soc"] == ["sensor.battery_level_master", "sensor.battery_level_slave"]
    assert gs["entities"]["power"] == ["sensor.battery_charging_power_signed_master",
                                       "sensor.battery_charging_power_signed_slave"]
    # Bara master skrivs: effekt skalär, lägen bara masters selectar.
    assert gs["entities"]["charge_power"] == "number.battery_forced_charge_discharge_power_master"
    for intent in ("auto", "idle", "charge", "discharge"):
        assert set(gs["modes"][intent]) == {"select.ems_mode_master",
                                            "select.battery_forced_charge_discharge_master"}
    assert "bara master styrs" in b["note"]


def test_slave_utan_master_ar_lasning_utan_styrforslag():
    b = _sungrow_mkaiser(_bank(" slave", "_slave", capacity=9.6))
    assert b["topology"] == "slave_utan_master"
    assert b["control_preset"] is None and "generic_suggestion" not in b
    assert b["soc_entity"] == "sensor.battery_level_slave"


def test_oberoende_banker_utan_markorer_styrs_bada():
    b = _sungrow_mkaiser(_bank(" inv 1", "_inv_1") + _bank(" inv 2", "_inv_2"))
    assert b["topology"] == "oberoende"
    assert len(b["generic_suggestion"]["modes"]["charge"]) == 4


def _pv(suffix, id_suffix):
    return {"e": f"sensor.total_dc_power{id_suffix}", "n": "Total DC power" + suffix,
            "a": None, "d": None, "dn": None, "m": "Sungrow", "mo": "SH10RT",
            "dc": "power", "u": "W", "st": "3000"}


def _limit(suffix, id_suffix, domain="number", unit="W"):
    return {"e": f"{domain}.export_power_limit{id_suffix}", "n": "Export power limit" + suffix,
            "a": None, "d": None, "dn": None, "m": None, "mo": None,
            "dc": None, "u": unit, "st": "10000"}


def test_dual_exportgrans_och_switch_paras_per_suffix():
    ents = [_pv(" inv 1", "_inv_1"), _pv(" inv 2", "_inv_2"),
            _limit(" inv 1", "_inv_1"), _limit(" inv 2", "_inv_2"),
            _limit(" inv 1", "_inv_1", "switch", None), _limit(" inv 2", "_inv_2", "switch", None)]
    sug = discover_house(ents)["solar"]["generic_suggestion"]["entities"]
    assert sug["export_limit_w"] == ["number.export_power_limit_inv_1",
                                     "number.export_power_limit_inv_2"]
    assert sug["export_limit_switch"] == ["switch.export_power_limit_inv_1",
                                          "switch.export_power_limit_inv_2"]


def test_enkel_sungrow_far_exportgrans_och_switch_utan_enhet():
    sug = discover_house([_pv("", ""), _limit("", ""), _limit("", "", "switch", None)]
                         )["solar"]["generic_suggestion"]["entities"]
    assert sug["export_limit_w"] == "number.export_power_limit"
    assert sug["export_limit_switch"] == "switch.export_power_limit"


def test_master_slave_sol_masters_grans_styr_bada():
    ents = [_pv(" master", "_master"), _pv(" slave", "_slave"),
            _limit(" master", "_master"), _limit(" master", "_master", "switch", None)]
    solar = discover_house(ents)["solar"]
    sug = solar["generic_suggestion"]["entities"]
    assert solar["topology"] == "master_slave"
    assert sug["export_limit_w"] == "number.export_power_limit_master"
    assert sug["export_limit_switch"] == "switch.export_power_limit_master"
