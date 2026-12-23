"""Veckokoll punkterna 1, 2, 3, 5, 7 (Emil 2026-12-23).

1 telemetri som kan bevisa (sanity-flaggor + collector-lagring),
2 uppdateringstryck >2 versioner, 3 skarp utan första kommando,
5 givar-/mätargap ett tryck, 7 besparingsflagga intervall.
"""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))
sys.path.insert(0, os.path.join(ROOT, "telemetry-collector"))

import auto_found
import onboarding_status
import sanity_flags
import savings
import update_check


# ---- 1: sanity-flaggor -------------------------------------------------

def test_innegivare_i_kallare_flaggas_bara():
    assert sanity_flags.indoor_flags(["Källare temperatur"]) == [
        {"role": "indoor", "flag": "suspect_room"}]
    assert sanity_flags.indoor_flags(["sensor.tvattstuga_temp"])
    assert sanity_flags.indoor_flags(["Vardagsrum"]) == []
    assert sanity_flags.indoor_flags([]) == []


def _samples(value, n=30, span_h=48):
    start = 1_700_000_000
    return [(start + i * span_h * 3600 // (n - 1), value) for i in range(n)]


def test_bil_soc_alltid_100_kraver_bevis_over_tid():
    assert sanity_flags.car_soc_flags({"bil": _samples(100)}) == [
        {"role": "car", "flag": "soc_always_100"}]
    # Ett ögonblick bevisar ingenting.
    assert sanity_flags.car_soc_flags({"bil": [(1, 100), (2, 100)]}) == []
    # Rörlig laddnivå flaggas aldrig.
    rows = _samples(100)
    rows[5] = (rows[5][0], 62)
    assert sanity_flags.car_soc_flags({"bil": rows}) == []


def test_bil_soc_alltid_malladdning():
    assert sanity_flags.car_soc_flags(
        {"bil": _samples(80)}, {"bil": 80}) == [
        {"role": "car", "flag": "soc_always_target"}]
    # Konstant men inte målet: ingen flagga (kan stå parkerad).
    assert sanity_flags.car_soc_flags({"bil": _samples(80)}, {"bil": 90}) == []
    assert sanity_flags.car_soc_flags({"bil": _samples(80)}) == []


def test_pristillagg_obekraftat_och_kopierat():
    cost = {"country": "SE", "buy_extra": 0.62675}
    # Aldrig inskrivet: standardvärdet gäller.
    assert sanity_flags.price_extra_flags({}, cost)
    # Inskrivet exakt som standardvärdet: kopierat.
    assert sanity_flags.price_extra_flags(
        {"price_buy_extra": 0.62675}, cost)
    assert sanity_flags.price_extra_flags(
        {"price_buy_extra": "0,63"}, cost)
    # Eget värde från elräkningen: bekräftat nog.
    assert sanity_flags.price_extra_flags(
        {"price_buy_extra": 0.71}, {**cost, "buy_extra": 0.71}) == []
    # Bekräftat nätbolag med samma värde flaggas aldrig.
    confirmed = {"price_buy_extra": 0.62675,
                 "grid_operator": {"confirmed_at": "2026-12-01",
                                   "buy_extra_ore": 62.675}}
    assert sanity_flags.price_extra_flags(confirmed, cost) == []


def test_skarp_utan_kommando_24h_flagga():
    now = 1_700_000_000
    assert sanity_flags.sharp_no_command_flag(
        {"sharp": now - 25 * 3600}, now)
    assert sanity_flags.sharp_no_command_flag(
        {"sharp": now - 3600}, now) == []
    assert sanity_flags.sharp_no_command_flag(
        {"sharp": now - 25 * 3600, "first_command_ok": now - 3600}, now) == []


def test_collector_lagrar_bara_vitlistade_flaggor():
    # Ladda collectorn på sökväg: bara "app" kan vara webdashboardens modul
    # när hela sviten körs i samma process.
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "ew_telemetry_collector", os.path.join(ROOT, "telemetry-collector", "app.py"))
    collector = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(collector)
    cleaned = collector._clean_sanity([
        {"role": "indoor", "flag": "suspect_room"},
        {"role": "indoor", "flag": "sensor.kallare_temp"},   # entitets-ID kastas
        {"role": "car", "flag": "soc_always_100", "value": 100},
        {"role": "okand", "flag": "suspect_room"},
        "skrap",
    ])
    assert cleaned == [{"role": "indoor", "flag": "suspect_room"},
                       {"role": "car", "flag": "soc_always_100"}]
    # Gamla hus utan fält kraschar inte.
    assert collector._parse_sanity(None) == []
    assert collector._parse_sanity("inte json") == []
    assert collector._sanity_json(None) is None


# ---- 2: uppdateringstryck ----------------------------------------------

def test_versionsbanner_bara_mer_an_tva_efter():
    assert update_check.versions_behind("1.900", "1.903") == 3
    assert update_check.versions_behind("1.2.410", "1.2.412") == 2
    assert update_check.banner_due(
        {"outdated": True, "latest": "1.903", "running": "1.900"})
    assert not update_check.banner_due(
        {"outdated": True, "latest": "1.902", "running": "1.900"})
    assert not update_check.banner_due(
        {"outdated": False, "latest": "1.903", "running": "1.903"})
    # Okänt avstånd men bevisat äldre: banner (Pavan-fallet).
    assert update_check.banner_due(
        {"outdated": True, "latest": "1.2.410", "running": "abc1234"})


# ---- 3: exakt nästa steg ------------------------------------------------

CFG = {"heat_pump": {"enabled": True, "driver": "husdata"},
       "power_meter": {"entities": {"power_w": "sensor.matare"}}}
SETTINGS = {"fuse_choice": {"a": 20}, "shadow_mode": True,
            "sharp_verification": {"ok": True}}


def test_nasta_steg_beroende_pa_lage():
    now = 1_700_000_000
    # Ingen utrustning: godkänn utrustning.
    assert onboarding_status.next_step({}, {}, {}, now) == {
        "id": "approve_equipment"}
    # Skuggläge med utrustning: slå på skarp.
    assert onboarding_status.next_step(
        CFG, SETTINGS, {}, now, has_indoor=True) == {"id": "turn_sharp"}
    # Skarp >24 h utan kommando: systemtest.
    sharp = {**SETTINGS, "shadow_mode": False}
    assert onboarding_status.next_step(
        CFG, sharp, {"sharp": now - 25 * 3600}, now,
        has_indoor=True) == {"id": "system_test"}
    # Nyss skarp: ge motorn tid, inget jagande.
    assert onboarding_status.next_step(
        CFG, sharp, {"sharp": now - 3600}, now, has_indoor=True) is None
    # Första kommandot bekräftat: klart, inget steg.
    assert onboarding_status.next_step(
        CFG, sharp, {"sharp": now - 99 * 3600,
                     "first_command_ok": now - 3600}, now,
        has_indoor=True) is None


# ---- 5: givar-/mätargap ett tryck ---------------------------------------

DISCOVERY = {
    "cars": [],
    "indoor_sensors": [
        {"entity": "sensor.vardagsrum_temp", "name": "Vardagsrum",
         "value": 21.4, "area": "Vardagsrum"},
        {"entity": "sensor.sovrum_temp", "name": "Sovrum", "value": 19.0},
    ],
    "power_meter": {"driver": "power_w",
                    "entities": {"power_w": "sensor.huvudmatare"},
                    "value_now_w": 1234,
                    "value_entity": "sensor.huvudmatare",
                    "value_name": "Huvudmätare"},
}


def test_gap_forslag_med_verkligt_varde():
    proposals = auto_found.proposals({}, DISCOVERY, settings={})
    kinds = {p["kind"]: p for p in proposals}
    assert kinds["attach_indoor_sensor"]["value_now"] == 21.4
    assert kinds["attach_indoor_sensor"]["entity"] == \
        "sensor.vardagsrum_temp"
    assert kinds["attach_meter"]["value_now_w"] == 1234


def test_gap_forslag_bara_nar_det_saknas():
    cfg = {"power_meter": {"entities": {"power_w": "sensor.x"}}}
    settings = {"sensors": {"indoor": [{"entity": "sensor.y"}]}}
    proposals = auto_found.proposals(cfg, DISCOVERY, settings=settings)
    assert proposals == []
    # Avvisat förslag tjatar inte.
    first = auto_found.proposals({}, DISCOVERY, settings={})
    dismissed = [p["fingerprint"] for p in first]
    assert auto_found.proposals({}, DISCOVERY, dismissed=dismissed,
                                settings={}) == []


def test_gap_apply_sparar():
    proposals = {p["kind"]: p
                 for p in auto_found.proposals({}, DISCOVERY, settings={})}
    cfg = {}
    auto_found.apply(cfg, proposals["attach_meter"])
    assert cfg["power_meter"]["entities"]["power_w"] == \
        "sensor.huvudmatare"
    chosen = auto_found.apply({}, proposals["attach_indoor_sensor"])
    assert chosen["entity"] == "sensor.vardagsrum_temp"


# ---- 7: besparingsflagga -------------------------------------------------

def test_besparingsintervall_over_075_per_kopt_kwh():
    assert savings.steering_interval(750, 1000) is None      # exakt taket
    assert savings.steering_interval(500, 1000) is None
    suspect = savings.steering_interval(1500, 1000)
    assert suspect["per_kwh"] == 1.5
    assert suspect["low_kr"] == 750
    assert suspect["high_kr"] == 1500
    assert savings.steering_interval(1500, 0) is None
    assert savings.steering_interval(None, 1000) is None


def test_manadsrapport_visar_intervall():
    import monthly_report
    rep = monthly_report.build_report(
        "2026-11", money={"bought_kwh": 1000, "cost": 2000,
                          "sold_kwh": 0, "income": 0, "net": 2000},
        timing_kr=1500, counted_days=30)
    assert rep["steering_suspect"]["low_kr"] == 750
    lines = "\n".join(monthly_report.report_lines(rep))
    assert "750" in lines and "intervall" in lines
    title, msg = monthly_report.notification_text(rep)
    assert "intervall" in msg
    # Rimlig månad: exakt siffra som förut, ingen flagga.
    rep2 = monthly_report.build_report(
        "2026-11", money={"bought_kwh": 1000, "cost": 2000,
                          "sold_kwh": 0, "income": 0, "net": 2000},
        timing_kr=500, counted_days=30)
    assert rep2["steering_suspect"] is None
