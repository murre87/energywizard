"""Plug-and-play-rester: #1025 inlärning, #988 total, #1018 funnel-okända,
#986 feltyp->issue->testhus, #1022 fler nätbolag, #256 utfallstext i UI."""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import charger_history
import funnel
import genomlysning
import grid_operators
import house_learning as hl

ROOT = os.path.join(os.path.dirname(__file__), "..")


# ---- #1025: lär känna huset själv -------------------------------------------

def test_kapacitet_ur_laddsessioner_med_osakerhet():
    sessions = [{"kwh": 22.4, "soc_start": 20, "soc_end": 70, "hours": 3.0},
                {"kwh": 17.9, "soc_start": 30, "soc_end": 70, "hours": 2.5},
                {"kwh": 26.9, "soc_start": 10, "soc_end": 70, "hours": 3.6},
                {"kwh": 1.0, "soc_start": 90, "soc_end": 93}]      # för liten rörelse
    out = hl.capacity_from_sessions(sessions)
    assert out["n"] == 3 and abs(out["value_kwh"] - 40) < 1.5
    assert out["confidence"] in ("medium", "high") and out["charge_kw"] > 5


def test_kapacitet_otillrackligt_underlag_gissas_inte():
    out = hl.capacity_from_sessions([{"kwh": 10, "soc_start": 20, "soc_end": 50}])
    assert out["value_kwh"] is None and out["confidence"] == "insufficient"


def test_sessioner_ur_matsamples():
    samples = []
    t = 0
    for i in range(61):                       # 1 h laddning 7 kW, SoC 20->37,5
        samples.append((t, 7.0, 20 + i * 0.2917)); t += 60
    for i in range(30):
        samples.append((t, 0.0, 37.5)); t += 60
    sessions = hl.sessions_from_samples(samples)
    assert len(sessions) == 1 and abs(sessions[0]["kwh"] - 7.0) < 0.2


def test_typisk_tid_over_midnatt():
    out = hl.typical_time([23 * 60 + 50, 10, 0, 23 * 60 + 55, 5, 23 * 60 + 45])
    assert out["value_min"] in (0, 1439, 1, 1438, 2) or out["value_min"] >= 1435
    assert hl.typical_time([420, 430])["confidence"] == "insufficient"


def test_avgang_ur_narvaro_och_kalender():
    rows = [
        {"state": "home", "last_changed": "2026-12-01T06:00:00+00:00"},
        {"state": "not_home", "last_changed": "2026-12-01T07:10:00+00:00"},
        {"state": "home", "last_changed": "2026-12-01T17:00:00+00:00"},
        {"state": "not_home", "last_changed": "2026-12-02T07:12:00+00:00"},
        {"state": "unavailable", "last_changed": "2026-12-03T07:00:00+00:00"},
        {"state": "home", "last_changed": "2026-12-03T18:00:00+00:00"},
        {"state": "not_home", "last_changed": "2026-12-04T07:08:00+00:00"},
    ]
    mins = hl.departures_from_presence(rows)
    assert mins == [7 * 60 + 10, 7 * 60 + 12, 7 * 60 + 8]
    events = [
        {"summary": "Åker till jobbet", "start": {"dateTime": "2026-12-01T07:15:00+00:00"}},
        {"summary": "Tandläkare", "start": {"dateTime": "2026-12-01T07:15:00+00:00"}},
        {"summary": "Leave for work", "start": {"date": "2026-12-02"}},
        {"summary": "Work", "start": {"dateTime": "2026-12-03T14:00:00+00:00"}},
    ]
    assert hl.departures_from_calendar(events) == [7 * 60 + 15]
    assert hl.format_hhmm(7 * 60 + 15) == "07:15"
    assert hl.parse_hhmm("07:15") == 435
    assert hl.parse_hhmm("25:00") is None


def test_tidskonstant_ur_temperaturer():
    inne, rows = 21.0, []
    for h in range(24 * 14):
        ute = 0.0 if h % 48 < 24 else 10.0
        rows.append((inne, ute))
        inne += (ute - inne) / 50.0 + 0.21    # tau 50 h + konstant värme
    out = hl.thermal_time_constant(rows)
    assert out["value_h"] is not None and abs(out["value_h"] - 50) < 8
    assert hl.thermal_time_constant([(21, 21)] * 100)["value_h"] is None


def test_fasbalans_och_forslag_rattelse_vinner():
    out = hl.phase_balance([(10, 5, 5)] * 100)
    assert out["mean_a"] == [10, 5, 5] and out["imbalance_pct"] > 50
    learned = {"car_battery_kwh": {"value_kwh": 40.0, "confidence": "high", "n": 9}}
    assert hl.proposals(learned, {"car_battery_kwh": 60})[0]["learned"] == 40.0
    assert hl.proposals(learned, {"car_battery_kwh": 41}) == []          # stämmer redan
    assert hl.proposals(learned, {"car_battery_kwh": 60},
                        {"car_battery_kwh": 58}) == []                   # rättelse vinner


# ---- #988: 12 hela månader ---------------------------------------------------

def test_laddbox_total_12_manader_eller_none():
    months = [{"month": f"2025-{m:02d}", "kwh": 100.0, "missing": False, "partial": None}
              for m in range(1, 13)]
    months.append({"month": "2026-01", "kwh": 50.0, "missing": False, "partial": "current"})
    assert charger_history._total_complete(months, date(2026, 1, 15), 12) == 1200.0
    months[3] = {"month": "2025-04", "kwh": None, "missing": True, "partial": None}
    assert charger_history._total_complete(months, date(2026, 1, 15), 12) is None


# ---- #1018: funnel hittad men okänd, utan märkesnamn ------------------------

def test_funnel_okanda_per_roll_utan_namn():
    result = {"devices": [
        {"kind": "heat_pump", "maker": "Acme", "profile": None},
        {"kind": "heat_pump", "maker": "Thermia", "profile": {"id": "x"}},
        {"kind": "charger", "profile": None},
        {"kind": "home_assistant", "profile": None}]}
    assert funnel.unknown_roles_from_home_search(result) == {"heat_pump": 1, "charger": 1}


def test_samlaren_aggregerar_okanda_och_tvattar_namn():
    # Samlaren laddas med eget modulnamn: "app" krockar med webdashboardens
    # app-modul när hela sviten körs.
    import importlib.util
    import pathlib
    path = pathlib.Path(__file__).resolve().parent.parent / "telemetry-collector" / "app.py"
    spec = importlib.util.spec_from_file_location("collector_plugplay_test", path)
    collector = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(collector)
    clean = collector._clean_scan({"roles": {"heat_pump": 2},
                                   "unknown": {"heat_pump": 1, "acme_secret": 5},
                                   "complete": True})
    assert clean["unknown"] == {"heat_pump": 1}
    assert "acme" not in str(clean)


# ---- #986: feltyp -> issue -> syntetiskt testhus ----------------------------

SYNTHETIC = {
    "battery_settings_without_battery": ({"battery": {"control": "styr"}}, {}),
    "spa_enabled_without_entities": ({"spa": {"enabled": True}}, {}),
    "export_limit_uncontrollable": (
        {"solar": {"enabled": True, "driver": "generic_number",
                   "export_limit_ui_active": True}}, {}),
    "generic_60kwh_car": ({"evs": [{"driver": "generic_ev", "battery_kwh": 60}]}, {}),
    "lamp_asks_registered": ({}, {"registered": True, "lamp_entitled": False}),
    "hot_water_status_denies_control": (
        {"heat_pump": {"enabled": True, "driver": "thermia_husdata"}},
        {"claims": {"hot_water_enabled": False}}),
    "temp_expensive_not_below_cheap": (
        {}, {"claims": {"temp_cheap": 20, "temp_expensive": 21}}),
    "peak_shaving_active_while_disabled": (
        {}, {"claims": {"peak_shaving_active": True, "peak_shaving_enabled": False}}),
    "notify_recipient_unexplained": ({}, {"claims": {"notify_effective": True}}),
    "command_rejected_by_ha": (
        {}, {"claims": {"rejected_commands": [{"count": 3, "domain": "climate"}]}}),
    "spa_ready_at_in_past": ({}, {"claims": {"spa_ready_at_past": True}}),
    "solar_not_found": ({"solar_expected": True}, {"discovered": {"solar": True}}),
}


def test_varje_feltyp_har_issue_och_testhus_som_utloser_den():
    assert set(genomlysning.CODE_ISSUES) == set(genomlysning.CODES)
    assert set(SYNTHETIC) == set(genomlysning.CODES), \
        "ny felkod utan syntetiskt testhus (#986)"
    for code, (cfg, kw) in SYNTHETIC.items():
        found = {f["code"] for f in genomlysning.check(cfg, **kw)}
        assert code in found, f"{code} utlöses inte av sitt testhus"


def test_adminvisningen_finns_i_samlaren():
    html = open(os.path.join(ROOT, "telemetry-collector", "admin.html"),
                encoding="utf-8").read()
    assert "genomlysningView" in html and "api/genomlysning" in html
    assert "unknown_by_role" in html


# ---- #1022: fler nätbolag med källa hos bolaget -----------------------------

def test_malarenergi_och_gotland_med_kalla():
    assert grid_operators.suggest(postal="722 10") == "malarenergi-elnat"
    assert grid_operators.suggest(ort="Visby") == "gotlands-elnat"
    p = grid_operators.proposal("malarenergi-elnat", 20, "2026-12-22")
    assert p["transfer_ore"] == 54.0 and p["effect_kr_kw_month"] is None
    assert p["next_change"]["from"] == "2027-01-01"
    assert p["next_change"]["transfer_ore"] == 50.5
    g = grid_operators.proposal("gotlands-elnat", 16, "2026-12-22")
    assert g["transfer_ore"] == 52.5 and g["fixed_kr_year"] == 6145
    for op in grid_operators.OPERATORS:
        for period in op["periods"]:
            assert period["source_url"].startswith("https://")


# ---- #256: utfallstext i UI, Stage B orörd ----------------------------------

def test_batteriutfall_renderas_och_skugglage_ljuger_inte():
    js = open(os.path.join(ROOT, "webdashboard", "static", "app.js"),
              encoding="utf-8").read()
    assert "batteryCommandHtml" in js
    assert "Skuggläge: inget fysiskt kommando skickades." in js
    assert "battery_command" in open(os.path.join(
        ROOT, "webdashboard", "app.py"), encoding="utf-8").read()
