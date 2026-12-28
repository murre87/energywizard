"""Husbatteriet som del av hela systemet (smartbox/battery_control.py, drivers/battery_generic.py)."""
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest

from battery_control import decide, keepalive_allowed, should_apply
from drivers.battery_generic import GenericBatteryDriver
from house_config import battery_settings, build_battery_driver
from decision_summary import summarize

STYR = {"control": "styr", "reserve_soc": 20.0, "priority_soc": 50.0, "max_soc": 100.0, "max_power_w": 5000.0}
ALL = frozenset({"auto", "hold", "idle", "charge", "discharge"})
BASE = {"soc": 60.0, "price": 1.0, "avg_net_w": 800.0, "meter_fresh": True, "fuse_state": "ok", "peak_reached": False,
        "ev_charging_grid": False, "ev_solar_active": False, "prices_rest_of_day": [1.0] * 20}


def d(**kw):
    return decide({**BASE, **kw}, STYR, ALL)


def test_samarbete_skriver_aldrig_men_forklarar():
    r = decide(BASE, {**STYR, "control": "samarbete"}, ALL)
    assert r["intent"] is None and "samarbete" in r["rule"] and "60 %" in r["reason"]
    assert decide(BASE, {**STYR, "control": "av"}, ALL)["intent"] is None


def test_gammal_data_lamnar_till_vaxelriktaren():
    assert d(meter_fresh=False)["intent"] == "auto"
    assert d(soc=None)["intent"] == "auto"


def test_sakring_och_effekttak_laddar_ur_men_inte_under_reserv():
    assert d(fuse_state="overload")["intent"] == "discharge"
    assert d(peak_reached=True)["intent"] == "discharge"
    assert d(peak_reached=True, soc=15)["intent"] == "hold"        # reservnivån går före
    assert d(peak_reached=True, avg_net_w=-200)["intent"] == "auto"   # säljer redan - inget att täcka


def test_minuspris_laddar_fran_natet_upp_till_max():
    assert d(price=-0.2)["intent"] == "charge"
    assert d(price=-0.2, soc=100)["intent"] != "charge"


def test_elbil_fran_natet_tommer_inte_batteriet():
    r = d(ev_charging_grid=True)
    assert r["intent"] == "hold" and "töms inte i bilen" in r["reason"]


def test_solprioritet_mellan_batteri_och_bil():
    assert d(ev_solar_active=True, soc=70)["intent"] == "idle"       # över prioritetsnivån: bilen först
    assert d(ev_solar_active=True, soc=30)["intent"] == "auto"       # under: batteriet laddar först


def test_reservniva_och_billig_timme():
    assert d(soc=18)["intent"] == "hold"
    cheap = d(price=0.4, prices_rest_of_day=[0.4] * 8 + [2.0] * 12)
    assert cheap["intent"] == "hold" and cheap["rule"] == "cheap_hour"
    assert d()["intent"] == "auto" and d()["rule"] == "default"


def test_saknat_lage_faller_tillbaka_saakert():
    r = decide({**BASE, "ev_solar_active": True, "soc": 70}, STYR, frozenset({"auto", "hold"}))
    assert r["intent"] == "hold" and "saknar läget 'idle'" in r["reason"]
    assert decide({**BASE, "price": -1}, STYR, frozenset({"auto"}))["intent"] == "auto"


def test_lagesbyten_sparsamt_men_sakerhet_direkt():
    t = datetime(2026, 11, 2, 12, 0)
    auto = {"intent": "auto", "power_w": None, "rule": "default"}
    hold = {"intent": "hold", "power_w": None, "rule": "ev_grid"}
    peak = {"intent": "discharge", "power_w": 5000.0, "rule": "peak"}
    assert should_apply(auto, None, None, t)
    assert not should_apply(auto, auto, t - timedelta(hours=1), t)
    assert not should_apply(hold, auto, t - timedelta(minutes=2), t)
    assert should_apply(hold, auto, t - timedelta(minutes=5), t)
    assert should_apply(peak, auto, t - timedelta(seconds=10), t)
    assert not should_apply({"intent": None}, auto, None, t)


def test_drivrutinen_mappar_avsikter_till_batteriets_egna_lagen():
    drv = GenericBatteryDriver(entities={"mode_select": "select.bat", "discharge_power": "number.ur"},
                               modes={"auto": "Self-use", "discharge": "Force discharge", "okänd": "x"})
    assert drv.supported_intents() == {"auto", "discharge"}
    with patch("drivers.battery_generic.homeassistant") as ha:
        ha.set_select.return_value = True; ha.set_number.return_value = True
        assert drv.apply_intent("discharge", 3000.0) is True
        assert drv.apply_intent("hold") is False
    ha.set_number.assert_called_once_with("number.ur", 3000)
    ha.set_select.assert_called_once_with("select.bat", "Force discharge")


def test_utan_lagesmappning_bara_lasning():
    assert GenericBatteryDriver(entities={"mode_select": "select.bat"}).supported_intents() == set()


def test_config_standard_ar_samarbete():
    cfg = {"battery": {"enabled": True, "driver": "generic", "entities": {"soc": "sensor.s"}}}
    assert battery_settings(cfg)["control"] == "samarbete"
    assert battery_settings({"battery": {"enabled": False, "control": "styr"}})["control"] == "av"
    assert battery_settings({"battery": {"enabled": True, "control": "STYR"}})["control"] == "styr"
    drv = build_battery_driver({"battery": {"enabled": True, "driver": "generic", "entities": {"mode_select": "select.b"},
                                            "modes": {"auto": "A"}}})
    assert drv.supported_intents() == {"auto"}


def test_batteriet_syns_i_vad_gors_nu():
    s = summarize(["🔋 (BATTERI): Elbilen laddar från nätet - batteriet töms inte i bilen."])
    assert s["items"] == [{"key": "batteri", "icon": "🔋", "label": "Batteri", "text": "Elbilen laddar från nätet - batteriet töms inte i bilen."}]


def test_planen_styr_men_sakerhet_och_elbil_gar_fore():
    r = d(planned_action="charge", plan_saving_kr=12.0, price=0.3)
    assert r["intent"] == "charge" and r["rule"] == "plan" and "sparar ≈ 12 kr" in r["reason"]
    assert d(planned_action="discharge", price=2.5)["intent"] == "discharge"
    assert d(planned_action="charge", peak_reached=True)["intent"] == "discharge"      # effekttaket först
    assert d(planned_action="discharge", ev_charging_grid=True)["intent"] == "hold"    # töm inte i bilen
    assert d(planned_action="discharge", soc=15)["intent"] == "hold"                   # reservnivån först
    assert d(planned_action=None)["rule"] == "default"                                 # utan plan: reglerna


def test_plan_installningar():
    cfg = battery_settings({"battery": {"enabled": True, "control": "styr", "capacity_kwh": 10, "plan": False}})
    assert cfg["plan"] is False and cfg["capacity_kwh"] == 10.0 and cfg["efficiency"] == 0.9
    assert battery_settings({"battery": {"enabled": True}})["plan"] is True


def test_sakringsskydd_laddar_bara_ur_overskottet():
    # 2 A över på värsta fasen -> 2 × 230 × 3 × 1,2 ≈ 1 656 W, inte hela 5 000 W
    r = d(fuse_state="overload", fuse_excess_a=2.0)
    assert r["intent"] == "discharge" and 1600 < r["power_w"] < 1700
    assert d(fuse_state="trip", fuse_excess_a=50.0)["power_w"] == 5000.0     # taket gäller
    assert d(fuse_state="overload", fuse_excess_a=0.1)["power_w"] == 500      # minsta steg
    assert d(fuse_state="overload")["power_w"] == 5000.0                       # okänt överskott


def test_elmatare_som_fastnat_raknas_som_dod():
    from battery_control import MeterFreeze
    m = MeterFreeze(after_s=600)
    assert not m.update(1234.0, 0)
    assert not m.update(1234.0, 599)
    assert m.update(1234.0, 600)                  # samma värde i 10 min
    assert not m.update(1235.0, 601)              # ändras igen -> levande


def test_planen_styr_effekten():
    r = d(planned_action="discharge", planned_power_w=1800.0)
    assert r["intent"] == "discharge" and r["power_w"] == 1800.0
    assert d(planned_action="charge", planned_power_w=99999.0)["power_w"] == 5000.0   # taket gäller

def test_wear_keeps_negative_price_and_no_plan_behaviour():
    cfg = {**STYR, "cycle_cost": 0.30, "discharge_wear_cost_sek_per_kwh": 0.5}
    assert decide({**BASE, "price": -0.01}, cfg, ALL)["intent"] == "charge"
    assert decide({**BASE, "price": -0.01, "planned_action": "idle"}, cfg, ALL)["intent"] == "charge"
    assert decide(BASE, cfg, ALL)["intent"] == "auto"
    assert decide({**BASE, "peak_reached": True}, cfg, ALL)["intent"] == "discharge"


def test_cycle_cost_config_keeps_default_and_existing_values():
    cfg = battery_settings({"battery": {"enabled": True}})
    assert cfg["cycle_cost"] == 0.30
    assert cfg["charge_wear_cost_sek_per_kwh"] == cfg["discharge_wear_cost_sek_per_kwh"] == 0
    cfg = battery_settings({"battery": {"enabled": True, "cycle_cost": 0.75,
                                       "discharge_wear_cost_sek_per_kwh": 0.1}})
    assert cfg["cycle_cost"] == 0.75 and cfg["discharge_wear_cost_sek_per_kwh"] == 0.1
    assert battery_settings({"battery": {"enabled": True, "cycle_cost": 0}})["cycle_cost"] == 0


def test_configurable_command_dwell_keeps_safety_override():
    t = datetime(2026, 11, 3, 12)
    charge = {"intent": "charge", "rule": "plan"}
    discharge = {"intent": "discharge", "rule": "plan"}
    assert not should_apply(discharge, charge, t - timedelta(minutes=15), t, 30)
    assert should_apply(discharge, charge, t - timedelta(minutes=30), t, 30)
    assert should_apply({**discharge, "rule": "fuse"}, charge, t, t, 30)


def test_ensidigt_exportskydd_urladdning_aldrig_over_husets_behov():
    """FTW-lärdom: med export avstängd får urladdningen aldrig ge export - sikta på lite import."""
    from battery_control import decide
    cfg = {"control": "styr", "reserve_soc": 20, "priority_soc": 50, "max_power_w": 5000, "allow_export": False}
    s = {"soc": 80, "meter_fresh": True, "peak_reached": True, "avg_net_w": 1200, "battery_w": 0, "price": 2.0}
    d = decide(s, cfg, {"auto", "discharge", "charge", "hold"})
    # #491: peak dimensioneras mot husnettot med 200 W import kvar (förut full
    # effekt kapad av exportskyddet till 1150/2150, okapad 5000 - det var
    # överskjutningen som släckte peak-grinden och flip-floppade mot planen).
    assert d["intent"] == "discharge" and d["power_w"] == 1000         # 1200 W husnetto - 200 W målimport
    s["battery_w"] = -1000                                             # laddar redan ur 1 kW, nätet visar resten
    assert decide(s, cfg, {"auto", "discharge", "charge", "hold"})["power_w"] == 2000
    cfg["allow_export"] = True
    assert decide(s, cfg, {"auto", "discharge", "charge", "hold"})["power_w"] == 2000


def test_liten_effektandring_i_samma_lage_skrivs_inte():
    """#194: effektbörvärden sparas ofta i flash - samma läge och < 200 W / 10 % ändring skrivs inte."""
    from datetime import datetime, timedelta
    import battery_control as bc
    t0 = datetime(2026, 11, 8, 10, 0)
    last = {"intent": "discharge", "power_w": 3000, "rule": "plan"}
    later = t0 + timedelta(minutes=30)
    assert bc.should_apply({"intent": "discharge", "power_w": 3150, "rule": "plan"}, last, t0, later) is False
    assert bc.should_apply({"intent": "discharge", "power_w": 3500, "rule": "plan"}, last, t0, later) is True
    assert bc.should_apply({"intent": "charge", "power_w": 3000, "rule": "plan"}, last, t0, later) is True


@pytest.mark.parametrize("soc", [0.0, 17.0, 20.0, 21.0])
@pytest.mark.parametrize("supported", [ALL, frozenset({"auto", "charge", "discharge"})])
def test_planned_charge_can_recover_battery_at_or_below_reserve(soc, supported):
    # Solis has no hold mode: the old reserve rule fell back to auto and never charged.
    r = decide({**BASE, "soc": soc, "price": 0.3,
                "planned_action": "charge", "planned_power_w": 1800.0}, STYR, supported)
    assert r["intent"] == "charge"
    assert r["rule"] == "plan"
    assert r["power_w"] == 1800.0


@pytest.mark.parametrize("soc", [0.0, 17.0, 20.0])
@pytest.mark.parametrize("planned", [None, "auto", "hold", "idle", "discharge"])
def test_reserve_still_blocks_non_charging_plans(soc, planned):
    r = d(soc=soc, planned_action=planned)
    assert r["intent"] == "hold" and r["rule"] == "reserve"
    assert r["power_w"] is None


@pytest.mark.parametrize("soc", [17.0, 20.0])
def test_low_soc_charge_keeps_command_limits_and_priority(soc):
    s = {**BASE, "soc": soc, "planned_action": "charge", "planned_power_w": 99999.0}
    assert decide(s, STYR, ALL)["power_w"] == STYR["max_power_w"]
    assert decide({**s, "meter_fresh": False}, STYR, ALL)["rule"] == "stale"
    assert decide({**s, "ev_charging_grid": True}, STYR, ALL)["rule"] == "ev_grid"
    assert decide({**s, "price": -0.1}, STYR, ALL)["rule"] == "negative"
    assert decide(s, STYR, {"auto"})["intent"] == "auto"
    for control in ("samarbete", "av"):
        assert decide(s, {**STYR, "control": control}, ALL)["intent"] is None


def test_reservnivan_fornyas_bara_nar_hall_redan_ar_skrivet():
    """#615: oförändrat håll skrivs inte om av should_apply (flash). Håll-vid-liv får förnya det,
    men inte en laddning eller urladdning som ännu inte bytts ut."""
    t = datetime(2026, 11, 26, 12, 0)
    hold = {"intent": "hold", "power_w": None, "rule": "reserve"}
    discharge = {"intent": "discharge", "power_w": 2000, "rule": "plan"}
    assert should_apply(hold, hold, t, t + timedelta(minutes=30)) is False
    assert should_apply(hold, discharge, t, t) is True
    assert keepalive_allowed("reserve", hold)
    assert keepalive_allowed("reserve", {"intent": "hold", "power_w": None, "rule": "ev_grid"})
    assert not keepalive_allowed("reserve", discharge)
    assert not keepalive_allowed("reserve", {"intent": "charge", "power_w": 3000, "rule": "plan"})
    assert not keepalive_allowed("reserve", {"intent": "auto", "power_w": None, "rule": "reserve"})
    assert not keepalive_allowed("reserve", None)
    # Håll förnyas under alla regler utom gammal data (larsfrisk 12.17): vid laddtaket
    # släppte Solis RC håll efter timeout och batteriet laddade ur mot huset.
    for rule in ("fuse", "fuse_cap", "peak", "soc_limit"):
        assert keepalive_allowed(rule, hold)
        assert not keepalive_allowed(rule, discharge)
    assert not keepalive_allowed("stale", hold)
    assert not keepalive_allowed("stale", discharge)
    assert not keepalive_allowed("soc_limit", {"intent": "charge", "power_w": 3000, "rule": "plan"})
    assert keepalive_allowed("plan", {"intent": "charge", "power_w": 3000, "rule": "plan"})
    assert keepalive_allowed("ev_grid", {"intent": "hold", "power_w": None, "rule": "ev_grid"})
    assert keepalive_allowed(None, None)


def test_overbelastad_sakring_minskar_laddningen_i_stallet_for_att_ladda_ur_eller_stoppa():
    # Batteriet laddar 5 kW från nätet och säkringen är 2 A över: minska med överskottet (2 A x 230 x 3 x 1,2 = 1656 W), inte noll
    r = d(fuse_state="overload", battery_w=5000.0, fuse_excess_a=2.0)
    assert r["intent"] == "charge" and r["rule"] == "fuse" and r["power_w"] == pytest.approx(5000.0 - 2.0 * 230 * 3 * 1.2)
    # blir det som är kvar under 500 W, eller är överskottet okänt, eller är det trip: håll (ingen urladdning)
    for st in (dict(fuse_state="overload", battery_w=1500.0, fuse_excess_a=2.0),
               dict(fuse_state="overload", battery_w=5000.0, fuse_excess_a=0),
               dict(fuse_state="overload", battery_w=5000.0),
               dict(fuse_state="trip", battery_w=5000.0, fuse_excess_a=2.0),
               dict(fuse_state="trip", battery_w=3000.0)):
        r = d(**st)
        assert r["intent"] == "hold" and r["rule"] == "fuse" and "slutar ladda" in r["reason"] and r["power_w"] is None, st
    # också vid/under reservnivån: laddningen hör till belastningen
    assert d(fuse_state="overload", battery_w=2000.0, soc=15.0)["intent"] == "hold"


def test_overbelastad_sakring_laddar_ur_nar_batteriet_inte_laddar():
    assert d(fuse_state="overload", battery_w=0.0)["intent"] == "discharge"
    assert d(fuse_state="overload", battery_w=-1000.0)["intent"] == "discharge"
    assert d(fuse_state="overload", battery_w=300.0)["intent"] == "discharge"        # under tröskeln räknas inte som laddning
    assert d(fuse_state="overload", battery_w=None)["intent"] == "discharge"


def test_termisk_overbelastning_som_klingar_av_laddar_inte_ur_om_stommen_ar_under_gransen():
    r = d(fuse_state="overload", battery_w=0.0, fuse_inst_over=False)
    assert r["intent"] != "discharge"
    assert d(fuse_state="overload", battery_w=0.0, fuse_inst_over=True)["intent"] == "discharge"
    assert d(fuse_state="trip", battery_w=0.0, fuse_inst_over=False)["intent"] == "discharge"   # trip går alltid före


def test_saekringstaket_foernyas_nar_senast_skrivet_ocksaa_var_en_saekringsregel():
    # Solis RC går ut efter sin timeout om en begränsad laddning inte förnyas; då laddar växelriktaren ur mot huset
    last = {"intent": "charge", "rule": "fuse_cap", "power_w": 5000.0}
    assert keepalive_allowed("fuse_cap", last) is True
    assert keepalive_allowed("fuse", {"intent": "hold", "rule": "fuse"}) is True
    assert keepalive_allowed("fuse_cap", {"intent": "hold", "rule": "fuse_cap"}) is True
    # ett äldre kommando på full effekt (planen) eller en urladdning förlängs inte
    assert keepalive_allowed("fuse_cap", {"intent": "charge", "rule": "plan", "power_w": 9000.0}) is False
    assert keepalive_allowed("fuse", {"intent": "discharge", "rule": "fuse", "power_w": 3000.0}) is False
    assert keepalive_allowed("fuse_cap", None) is False
    # övriga säkerhetsregler är oförändrade
    assert keepalive_allowed("peak", {"intent": "discharge", "rule": "peak"}) is False


def test_peak_dimensioneras_pa_ogonblicksnetto_under_ramp():
    # Rampminut: batteriet började ladda ur 2 kW mitt i minuten.
    # Minutsnittet (avg_net 2000) + ögonblickseffekten (-2000) skulle
    # räkna huslasten till 4000 och dimensionera 3800 W urladdning
    # (1000 W export). Ögonblicksnettot (1000) ger rätt: huslast
    # 3000, urladdning 2800 med 200 W import kvar.
    r = d(peak_reached=True, avg_net_w=2000.0, net_w=1000.0,
          battery_w=-2000.0)
    assert r["intent"] == "discharge" and r["rule"] == "peak"
    assert r["power_w"] == 2800.0
    # Utan ögonblicksnetto gäller minutsnittet som förut.
    r2 = d(peak_reached=True, avg_net_w=2000.0, battery_w=-2000.0)
    assert r2["power_w"] == 3800.0


def test_exportskydd_dimensioneras_pa_ogonblicksnetto_under_ramp():
    cfg = {**STYR, "allow_export": False}
    # Planerad urladdning 5 kW, huset köper 1000 W just nu och
    # batteriet laddar redan ur 2000: taket är 1000+2000-50=2950,
    # inte minutsnittets 2000+2000-50=3950.
    r = decide({**BASE, "avg_net_w": 2000.0, "net_w": 1000.0,
                "battery_w": -2000.0, "planned_action": "discharge"},
               cfg, ALL)
    assert r["intent"] == "discharge"
    assert r["power_w"] == 2950.0


def test_kalibrerande_batteri_far_inga_kommandon():
    r = d(battery_calibrating=True, peak_reached=True)
    assert r["intent"] is None and r["rule"] == "calibrating"
    assert "kalibrerar" in r["reason"]
    # Även i samarbete sägs det ärligt, inget låtsas följa planen.
    r2 = decide({**BASE, "battery_calibrating": True},
                {**STYR, "control": "samarbete"}, ALL)
    assert r2["intent"] is None and r2["rule"] == "calibrating"


def test_soc_none_nar_beslutet_och_keepalive_utan_beslut_fornyar_inget():
    """SOC=None ska nå decide() och ge stale -> auto (växelriktaren tar
    över), inte stoppas av grinden i main.py så att ett gammalt kommando
    hålls vid liv. Plan och toppning kräver däremot känd SOC."""
    r = d(soc=None, planned_action="charge", topup_target=90)
    assert r["intent"] == "auto" and r["rule"] == "stale"
    for intent in ("hold", "charge", "discharge", "idle"):
        assert keepalive_allowed(None, {"intent": intent, "rule": "plan"}) is False
    assert keepalive_allowed(None, None)          # inget att förnya
    from pathlib import Path
    main = (Path(__file__).resolve().parent.parent / "smartbox" / "main.py").read_text(encoding="utf-8")
    assert 'if battery_cfg["control"] != "av":' in main
    assert 'battery_cfg["control"] != "av" and battery_state.get("soc_pct")' not in main
    assert 'battery_state.get("soc_pct") is not None and (_battery["plan_at"]' in main
    assert "if _tu_soc is None:" in main


def test_export_over_sakringen_stoppar_urladdning_men_inte_bilen():
    # fuse_guard rapporterar export_overload separat: batteriet ska sluta
    # ladda ur (håll tar upp solöverskott), oavsett plan/effekttak. Bilen
    # stryps aldrig för export - det syns i fuse_guard, inte här.
    for st in (dict(planned_action="discharge"),
               dict(peak_reached=True),
               dict(battery_w=-3000.0),          # laddar ur just nu
               dict(ev_charging_grid=True)):     # bilen laddar: orörd av regeln
        r = d(fuse_state="export_overload", fuse_excess_a=4.0, **st)
        assert r["intent"] == "hold" and r["rule"] == "fuse_export", st
        assert "Exporten passerar säkringen" in r["reason"] and "4 A över" in r["reason"]
    # Säkerhetsregel: bytet skrivs direkt, och en gammal urladdning förnyas inte.
    t0 = datetime(2026, 11, 2, 12, 0)
    last = {"intent": "discharge", "power_w": 3000.0, "rule": "plan"}
    new = d(fuse_state="export_overload", planned_action="discharge")
    assert should_apply(new, last, t0, t0 + timedelta(seconds=10))
    assert not keepalive_allowed("fuse_export", last)
    assert keepalive_allowed("fuse_export", {"intent": "hold", "rule": "fuse_export"})
    # Importöverlast är fortfarande urladdning för avlastning, inte exportstopp.
    assert d(fuse_state="overload", battery_w=0.0)["intent"] == "discharge"
