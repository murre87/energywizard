"""Nattloop del C (2026-12-17): _2-entiteter i ewapp Hem, fasampere som watt,
långsam consumption-year och planner active/status-motsägelser."""
import importlib
import importlib.util
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))
sys.path.insert(0, str(ROOT / "webdashboard"))


def _load(name, path, chdir):
    for key, value in (("POSTGRES_USER", "u"), ("POSTGRES_PASSWORD", "p"),
                       ("POSTGRES_DB", "d"), ("DASHBOARD_PASSWORD", "test"),
                       ("EW_NO_WATCH", "1")):
        os.environ.setdefault(key, value)
    from starlette.staticfiles import StaticFiles
    original = StaticFiles.__init__
    StaticFiles.__init__ = lambda self, *a, **kw: original(
        self, *a, **{**kw, "check_dir": False})
    cwd = os.getcwd()
    os.chdir(chdir)
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        os.chdir(cwd)
        StaticFiles.__init__ = original
    return mod


def _ewapp():
    return _load("ewapp_natt_c", ROOT / "ewapp" / "app.py", ROOT / "ewapp")


def _wd():
    sys.modules.pop("app", None)
    cwd = os.getcwd()
    os.chdir(ROOT / "webdashboard")
    try:
        return importlib.import_module("app")
    finally:
        os.chdir(cwd)


# --- 1. _2-suffix i HA: värde i stället för streck, ärligt fel annars ---------

def test_ewapp_laser_2_suffix_nar_exakt_id_saknas():
    mod = _ewapp()
    st = {"sensor.smartbox_effekt_total_2": {"state": "1234"},
          "sensor.smartbox_effekt_elbil_2": {"state": "7000"}}
    assert mod.num(st, "sensor.smartbox_effekt_total") == 1234.0
    assert mod._power_error(st) is None


def test_ewapp_exakt_id_vinner_och_unavailable_faller_till_2():
    mod = _ewapp()
    st = {"sensor.smartbox_effekt_total": {"state": "500"},
          "sensor.smartbox_effekt_total_2": {"state": "9999"}}
    assert mod.num(st, "sensor.smartbox_effekt_total") == 500.0
    st["sensor.smartbox_effekt_total"] = {"state": "unavailable"}
    assert mod.num(st, "sensor.smartbox_effekt_total") == 9999.0


def test_ewapp_saknad_effekt_ger_arligt_fel_inte_tyst_streck():
    mod = _ewapp()
    err = mod._power_error({})
    assert err and "sensor.smartbox_effekt_total" in err and "_2" in err
    err = mod._power_error({"sensor.smartbox_effekt_total_2": {"state": "unavailable"}})
    assert err and "unavailable" in err
    js = (ROOT / "ewapp" / "static" / "app.js").read_text(encoding="utf-8")
    assert "pw.error" in js


# --- 2. Fasvärden är ampere, inte watt ----------------------------------------

def test_fasstrommar_lases_som_ampere_i_ui():
    classic = (ROOT / "webdashboard" / "static" / "app.js").read_text(encoding="utf-8")
    wd2 = (ROOT / "webdashboard" / "static" / "wd2" / "wd2.js").read_text(encoding="utf-8")
    assert 'd["phase_a_" + ph]' in classic and "d.pump_power_w" in classic
    assert "cons.phase_a_l1" in wd2 and "cons.phase_a_l3" in wd2
    # Ingen konsument läser längre fasvärdena enbart under _w-namnet.
    assert "[cons.avg_w_l1" not in wd2 and 'd["avg_w_" + ph])' not in classic
    app_py = (ROOT / "webdashboard" / "app.py").read_text(encoding="utf-8")
    assert '"phase_unit": "A"' in app_py


# --- 3. consumption-year: smala fönster, en pass ------------------------------

def test_year_use_fonster_per_fraga():
    import year_use
    calls = []

    def fake_rows(conn, sql, start, end):
        calls.append((sql, start, end))
        return []

    orig_rows, orig_valued = year_use._rows, year_use._valued
    year_use._rows = fake_rows
    year_use._valued = lambda conn, start, end: calls.append(("valued", start, end)) or {}
    year_use._clear_cache()   # varv 14: avslutade månader cachas, annars kan anropen utebli
    try:
        now = datetime(2026, 12, 17, tzinfo=year_use.SWE)
        out = year_use.load(object(), 2026, now=now)
    finally:
        year_use._rows, year_use._valued = orig_rows, orig_valued
        year_use._clear_cache()
    assert out["ok"] is True
    # Varv 14 delar varje fråga i historik (cachad) + innevarande månad:
    # tidigaste start per slag är fönstret, sista anropet är december.
    earliest = {}
    for c in calls:
        kind = ("valued" if c[0] == "valued" else
                "parts" if "load_breakdown" in c[0] else
                "hot" if "hot_water_power_w" in c[0] else
                "meter")
        earliest[kind] = min(earliest.get(kind, c[1]), c[1])
    assert earliest["meter"].year == 2022          # prognos: 4 år bakåt
    assert (earliest["parts"].year, earliest["parts"].month) == (2024, 11)
    assert (earliest["hot"].year, earliest["hot"].month) == (2024, 11)  # varmvatten för delarnas prognos
    assert earliest["valued"].year == 2026         # köpt/kostnad: bara valt år
    # Historikfrågan går en dag förbi månadsskiftet (lead()-dt), aktuell till nu.
    assert all(c[2] in (now, datetime(2026, 12, 2, tzinfo=year_use.SWE)) for c in calls)


def test_year_use_valued_bred_rad_mappas_per_del():
    import year_use
    month = datetime(2026, 1, 1, tzinfo=year_use.SWE)
    # 6 tal per del: ws, känd ws, köpt ws, kostnad, oprisad ws, antal.
    row = [month] + [3.6e6, 3.6e6, 1.8e6, 1.8e6, 0, 60] + [0, 0, 0, 0, 0, 0] * 4
    orig = year_use._rows
    year_use._rows = lambda conn, sql, start, end: [tuple(row)]
    try:
        out = year_use._valued(object(), month, month)
    finally:
        year_use._rows = orig
    assert out[(2026, 1)]["ev"] == {"kwh": 1.0, "bought_kwh": 0.5, "cost_kr": 0.5}
    assert "pump" not in out[(2026, 1)]              # count 0 = delen saknas


def test_load_breakdown_har_timestamp_index():
    logger_py = (ROOT / "smartbox" / "logger.py").read_text(encoding="utf-8")
    assert "CREATE INDEX IF NOT EXISTS load_breakdown_timestamp_idx" in logger_py


# --- 4. Planner: active och status motsäger aldrig varandra -------------------

def _planner(monkeypatch, store, env=None):
    mod = _wd()
    monkeypatch.setattr(mod.ew_settings, "get",
                        lambda key, default=None: store.get(key, default))
    for key in ("EW_PLANNER_MODE", "EW_PLANNER_URL", "EW_PLANNER_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    for key, value in (env or {}).items():
        monkeypatch.setenv(key, value)
    return mod._planner_cloud_status()


def test_planner_lagrad_active_utan_token_ar_inaktiv(monkeypatch):
    out = _planner(monkeypatch, {"planner_status": "active"})
    assert out["active"] is False and out["status"] == "inactive"


def test_planner_token_remote_ar_aktiv(monkeypatch):
    out = _planner(monkeypatch, {"planner_token": "t", "planner_mode": "remote",
                                 "planner_status": "active", "planner_email": "a@b.se"})
    assert out["active"] is True and out["status"] == "active" and out["mode"] == "remote"


def test_planner_payment_required_ar_inte_aktiv(monkeypatch):
    out = _planner(monkeypatch, {"planner_token": "t", "planner_mode": "remote",
                                 "planner_status": "payment_required"})
    assert out["active"] is False and out["status"] == "payment_required"


def test_planner_shadow_och_local_styr_inte(monkeypatch):
    out = _planner(monkeypatch, {"planner_token": "t", "planner_mode": "shadow"})
    assert out["active"] is False and out["status"] == "shadow"
    out = _planner(monkeypatch, {"planner_token": "t", "planner_mode": "local",
                                 "planner_status": "active"})
    assert out["active"] is False and out["status"] == "inactive"


def test_planner_env_local_vinner_over_sparad_token(monkeypatch):
    out = _planner(monkeypatch, {"planner_token": "t", "planner_mode": "remote"},
                   env={"EW_PLANNER_MODE": "local"})
    assert out["active"] is False and out["status"] == "inactive" and out["mode"] == "local"


def test_planner_env_remote_utan_url_ar_inte_moln(monkeypatch):
    out = _planner(monkeypatch, {}, env={"EW_PLANNER_MODE": "remote"})
    assert out["active"] is False and out["status"] == "inactive"
    out = _planner(monkeypatch, {"planner_status": "active"},
                   env={"EW_PLANNER_MODE": "remote",
                        "EW_PLANNER_URL": "https://example.invalid/planner"})
    assert out["active"] is True and out["status"] == "active"


def test_compose_planner_env_nar_motor_och_webb():
    """Molnet styrde hos Emil men knappen sa "Moln av": EW_PLANNER_MODE/URL
    fanns bara i smartbox-containern. Compose ska skicka läge+URL till
    smartbox, ewapp och webdashboard (token bara till motorn)."""
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert compose.count("EW_PLANNER_MODE=${EW_PLANNER_MODE:-}") == 3
    assert compose.count("EW_PLANNER_URL=${EW_PLANNER_URL:-}") == 3
    assert compose.count("EW_PLANNER_TOKEN=${EW_PLANNER_TOKEN:-}") == 1


def test_topbar_hus_id_trunkeras_inte_over_knappar():
    css = (ROOT / "webdashboard/static/verification.css").read_text(encoding="utf-8")
    assert "#house-id" in css and "text-overflow:ellipsis" in css
    assert "#sharpbtn { margin-left:auto" in css  # EN pill längst till höger
