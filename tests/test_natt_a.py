"""Nattloop del A (2026-12-17): nio genomlysningsfynd, ett test per fynd.

1 verifieringstext/draft per kort, 2 greeting + väderspann, 3 bilnamn,
4 peak enabled/near_limit, 5 spa-eco, 6 aviseringsval, 7 temp-par,
8 solordning utan husbatteri, 9 version unknown.
"""
import ast
import datetime as dt
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))

import house_config  # noqa: E402
import notifier  # noqa: E402
import plan_brief  # noqa: E402
import settings  # noqa: E402
import solar_order  # noqa: E402
import timed_override  # noqa: E402
import update_check  # noqa: E402
import verification as v  # noqa: E402

FULL = {
    "_fuse_in_file": True, "fuse": {"main_fuse_a": 20},
    "power_meter": {"driver": "tibber_pulse"},
    "evs": [{"id": "kia_optima", "name": "Kia Optima SW PHEV 2019",
             "charger": {"id": "box1"}}],
    "heat_pump": {"enabled": True, "driver": "thermia_husdata",
                  "entities": {"water_temp": "sensor.vv", "outdoor_temp": "sensor.ute"}},
    "solar": {"enabled": True}, "spa": {"enabled": True},
}


def ewapp_helper(name, ns=None):
    """Plocka en ren hjälpare ur ewapp/app.py utan att importera appen (DB)."""
    tree = ast.parse((ROOT / "ewapp" / "app.py").read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    ns = dict(ns or {})
    exec(compile(ast.Module([fn], []), "ewapp/app.py", "exec"), ns)
    return ns[name]


# 1. Verifiering: draft per kort + skarp texter -------------------------------
def test_draft_per_kort_nollstaller_bara_andrat_kort():
    items = v.build_items(FULL, {}, indoor_labels=["Hall"])
    draft = v.make_draft(items, [i["id"] for i in items], "odlan", 123)
    # Säkringen ändras: bara sakring-kortet tappar sin bekräftelse.
    changed = v.build_items({**FULL, "fuse": {"main_fuse_a": 25}}, {},
                            indoor_labels=["Hall"])
    kept = v.draft_answers(draft, changed)
    assert "sakring" not in kept and len(kept) == len(items) - 1
    # Innegivarlistan flippar (HA tillfälligt onåbar): bara innetemp nollställs.
    flipped = v.build_items(FULL, {}, indoor_labels=[])
    kept = v.draft_answers(draft, flipped)
    assert "innetemp" not in kept and "bilar" in kept
    # Äldre draft utan per-kort-hash: exakt fingeravtryck krävs, som förut.
    legacy = {"fingerprint": v.fingerprint(items), "answers": ["bilar"]}
    assert v.draft_answers(legacy, items) == ["bilar"]
    assert v.draft_answers(legacy, changed) == []


def test_verifieringstext_sager_aldrig_skugglage_nar_skarp():
    for item in v.build_items(FULL, {}, indoor_labels=["Hall"]):
        assert "skuggläge" not in item["fix_text_sharp"].lower(), item["id"]
    js = (ROOT / "webdashboard" / "static" / "verification.js").read_text(encoding="utf-8")
    assert "Skarp styrning är på. Bekräfta varje sak igen" in js
    assert "Stämmer detta fortfarande?" in js and "fix_text_sharp" in js


# 2. Greeting + väderspann -----------------------------------------------------
def test_greeting_namn_aldrig_du_for_kand_anvandare():
    name = ewapp_helper("_display_name", {"_names": lambda: {"owner": "Anton"}})
    assert name("odlan", "owner") == "Anton"          # names nycklat på owner
    name = ewapp_helper("_display_name", {"_names": lambda: {"Odlan": "Anton A"}})
    assert name("odlan", "owner") == "Anton A"        # annan versalisering
    name = ewapp_helper("_display_name", {"_names": lambda: {}})
    assert name("odlan", "owner") == "Odlan"          # användarnamnet, inte "du"
    assert name("gäst", "guest") == "gäst"
    assert name("owner", "owner") == "du"             # okänd ägare utan namn


def test_vaderspann_ratt_dag_och_vindenhet():
    tz = lambda: ZoneInfo("Europe/Stockholm")  # noqa: E731
    pick = ewapp_helper("_forecast_for_day", {"dt": dt, "tz": tz})
    today = dt.date(2026, 12, 17)
    rows = [{"datetime": "2026-12-18T00:00:00+01:00", "temperature": 9, "templow": 4},
            {"datetime": "2026-12-17T00:00:00+01:00", "temperature": 6, "templow": 1}]
    assert pick(rows, today)["temperature"] == 6      # idag, inte forecast[0]
    assert pick(rows[:1], today) is None              # bara imorgon: inget spann
    assert pick([{"temperature": 6}], today)["temperature"] == 6
    wind = ewapp_helper("_wind_ms")
    assert wind({"wind_speed": 5, "wind_speed_unit": "m/s"}) == 5
    assert abs(wind({"wind_speed": 18, "wind_speed_unit": "km/h"}) - 5) < 0.01
    assert abs(wind({"wind_speed": 10, "wind_speed_unit": "mph"}) - 4.47) < 0.01


# 3. Bilnamn -------------------------------------------------------------------
def test_bilnamn_i_plan_headline():
    now = dt.datetime(2026, 12, 17, 12, 0, tzinfo=ZoneInfo("Europe/Stockholm"))
    rows = [("kia_optima", now + dt.timedelta(hours=1), 3.3)]
    names = house_config.car_names(FULL)
    assert names == {"kia_optima": "Kia Optima SW PHEV 2019"}
    brief = plan_brief.build_brief(now, [], rows, lambda p, c: {}, car_names=names)
    assert "Kia Optima SW PHEV 2019 laddar" in brief["headline"]
    assert "Kia_optima" not in brief["headline"]
    # Utan config (mounten nådde inte planvägen): läsbart id, aldrig understreck.
    brief = plan_brief.build_brief(now, [], rows, lambda p, c: {})
    assert "Kia optima laddar" in brief["headline"] and "_" not in brief["headline"]
    assert house_config.car_display_name({"id": "kia_optima"}) == "Kia optima"
    src = (ROOT / "smartbox" / "plan_service.py").read_text(encoding="utf-8")
    assert "car_names=car_names" in src and "house_config.car_names(house)" in src


# 4. Peak: enabled och near_limit separerade -----------------------------------
def test_peak_enabled_och_near_limit_separata():
    peak = ewapp_helper("_peak_fields")
    on_low = peak({"peak_shaving_enabled": True, "power_limit_kw": 10}, 2000)
    assert on_low == {"peak_enabled": True, "peak_near_limit": False, "peak": False}
    on_high = peak({"peak_shaving_enabled": True, "power_limit_kw": 10}, 9500)
    assert on_high["peak_enabled"] and on_high["peak_near_limit"] and on_high["peak"]
    off_high = peak({"peak_shaving_enabled": False, "power_limit_kw": 10}, 9500)
    assert not off_high["peak_enabled"] and not off_high["peak_near_limit"]
    js = (ROOT / "ewapp" / "static" / "app.js").read_text(encoding="utf-8")
    assert "pw.peak_enabled" in js and "nära gränsen" in js


# 5. Spa-eco -------------------------------------------------------------------
def test_spa_eco_utgangen_tid_ar_auto_och_faktiskt_lage_separat():
    now = 1_000_000.0
    assert timed_override.spa_eco_manual(
        {"spa_force_eco": "on", "spa_force_eco_until": str(now + 60)}, now)
    assert not timed_override.spa_eco_manual(
        {"spa_force_eco": "on", "spa_force_eco_until": str(now - 60)}, now)
    assert not timed_override.spa_eco_manual({"spa_force_eco": "auto"}, now)
    actual = ewapp_helper("_spa_eco_actual", {
        "SPA_E": {"economy_mode": "switch.spa_economy"},
        "val": lambda st, e: (st.get(e) or {}).get("state")})
    assert actual({"switch.spa_economy": {"state": "on"}}) is True
    assert actual({"switch.spa_economy": {"state": "off"}}) is False
    assert actual({}) is None


# 6. Aviseringsval ---------------------------------------------------------------
def test_aviseringsval_saknad_tjanst_syns_och_effective_ar_arlig():
    r = notifier.resolve_target("mobile_app_gammal", "", ["mobile_app_pixel"], [], [])
    assert r["selected"] == "mobile_app_gammal" and not r["selected_exists"]
    assert r["effective"] == "mobile_app_gammal" and r["stale"]   # byts aldrig tyst
    r = notifier.resolve_target("", "", ["mobile_app_pixel"], [], [])
    assert r["effective"] == "mobile_app_pixel" and r["source"] == "auto" and not r["stale"]
    r = notifier.resolve_target("notify.mobile_app_pixel", "", ["mobile_app_pixel"], [], [])
    assert r["selected_exists"] and r["effective_exists"] and not r["stale"]
    js = (ROOT / "webdashboard" / "static" / "app.js").read_text(encoding="utf-8")
    assert "saknas i Home Assistant" in js and "Aviseringarna går till" in js


# 7. Temp-par --------------------------------------------------------------------
def test_temp_par_omvant_klampas_lika_overallt():
    assert settings.effective_temp_pair(21.0, 22.0) == (21.0, 20.5)
    assert settings.effective_temp_pair(22.0, 20.0) == (22.0, 20.0)
    assert settings.effective_temp_pair(None, None) == (22.0, 20.0)
    pair = ewapp_helper("_effective_temp_pair")
    assert pair({"temp_cheap": 21.0, "temp_expensive": 22.0}) == (21.0, 20.5)
    js = (ROOT / "webdashboard" / "static" / "app.js").read_text(encoding="utf-8")
    assert 'cheap <= (d.temp_expensive ?? expensive)' in js   # sparordning


# 8. Solordning ------------------------------------------------------------------
def test_solordning_utan_husbatteri():
    cfg = {"evs": [{"id": "kia_optima"}], "spa": {"enabled": True},
           "heat_pump": {"enabled": True, "driver": "thermia_husdata"},
           "battery": {"enabled": True}}                    # tomt skal = inget batteri
    assert solar_order.available_loads(cfg) == ["ev", "spa", "hotwater", "house"]
    assert solar_order.visible_order(None, cfg)[0] == "ev"  # inte Husbatteri först
    merged = solar_order.merge_visible(None, ["house", "ev", "spa", "hotwater"], cfg)
    assert merged[0] == "battery"                            # dold last behåller plats
    assert solar_order.visible_order(merged, cfg) == ["house", "ev", "spa", "hotwater"]
    assert solar_order.available_loads({}) == list(solar_order.LOADS)  # okänd config


# 9. Version ---------------------------------------------------------------------
def test_version_unknown_visas_aldrig():
    assert update_check.running_version("") is None
    assert update_check.running_version("dev") is None
    assert update_check.running_version("local") is None
    assert update_check.running_version("unknown") is None
    assert update_check.running_version("1.340") == "1.340"
    sha = "5a21ccc5189bbf8062ef0ec131d9fd07cb10f568"
    assert update_check.running_version(sha) == "5a21ccc"
    info = update_check._docker_info(sha)
    assert info["kind"] == "docker" and info["running"] == "5a21ccc"
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert compose.count("APP_VERSION: ${APP_VERSION:-local}") >= 3
