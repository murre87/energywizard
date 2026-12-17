"""Nattloop varv 13 del A: Anton + Easee (2026-12-17 ~01:34 CET).

Läge: Easee-entiteterna såg stale ut (status 229 min, effekt 288 min),
men HA-loggen hade inga Easee-fel, config entry var loaded, online-
entiteten rapporterade färskt (<1 min, latestPulse 01:34, SignalR +
cloud anslutna). Integrationen rapporterar bara vid ändring: full bil
= ready_to_charge/0 kW oförändrat i timmar. Motorns text "laddboxens
data var 229 min gammal" var därför fel om aktuell data - ingen
omladning av config entry behövdes eller gjordes.

Dessutom: ewapp GET /api/home gav 422 - @app.get-dekoratorn satt på
_power_error(st) i stället för home() (varv C), så Hus-sidan i appen
var trasig. Och legionella: varmvattenhistoriken i EW (sedan
installationen 2026-12-16) max 54 °C, aldrig >= 59,5 - alltså aldrig
uppmätt legionellatemperatur ännu, men installationen är <1 dygn så
ingen tvingande körning ska ha triggats (hot_water_hygiene).
"""
import importlib.util
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))

import ev_stop  # noqa: E402
import hot_water_hygiene  # noqa: E402

NOW = datetime(2026, 12, 17, 1, 34, tzinfo=timezone.utc)


def _raw(state, age_min, attrs=None):
    stamp = (NOW - timedelta(minutes=age_min)).isoformat()
    return {"state": state, "last_reported": stamp, "last_updated": stamp,
            "attributes": attrs or {}}


# --- Easee: oförändrad status + färsk online-puls är inte gammal data ---

def test_full_bil_status_gammal_online_farsk_ar_aktuell():
    status = _raw("ready_to_charge", 229)
    online = _raw("on", 0.7, {"state_signalRConnected": True,
                              "state_connectedToCloud": True})
    assert ev_stop.data_age_min(status, online, NOW) < 1.0


def test_online_av_behaller_statusens_alder():
    assert ev_stop.data_age_min(_raw("ready_to_charge", 229),
                                _raw("off", 0.7), NOW) == 229.0


def test_online_gammal_behaller_statusens_alder():
    assert ev_stop.data_age_min(_raw("ready_to_charge", 229),
                                _raw("on", 60), NOW) == 229.0


def test_signalr_nere_behaller_statusens_alder():
    online = _raw("on", 0.7, {"state_signalRConnected": False})
    assert ev_stop.data_age_min(_raw("ready_to_charge", 229), online, NOW) == 229.0


def test_utan_online_entitet_som_forut():
    assert ev_stop.data_age_min(_raw("ready_to_charge", 229), {}, NOW) == 229.0
    assert ev_stop.data_age_min({}, {}, NOW) is None


def test_farsk_status_vinner_over_online():
    assert ev_stop.data_age_min(_raw("charging", 2), _raw("on", 10), NOW) == 2.0


# --- ewapp: /api/home ska vara home(), inte _power_error ----------------

def _ewapp():
    for key, value in (("POSTGRES_USER", "u"), ("POSTGRES_PASSWORD", "p"),
                       ("POSTGRES_DB", "d"), ("DASHBOARD_PASSWORD", "test"),
                       ("EW_NO_WATCH", "1")):
        os.environ.setdefault(key, value)
    from starlette.staticfiles import StaticFiles
    original = StaticFiles.__init__
    StaticFiles.__init__ = lambda self, *a, **kw: original(
        self, *a, **{**kw, "check_dir": False})
    cwd = os.getcwd()
    os.chdir(ROOT / "ewapp")
    try:
        spec = importlib.util.spec_from_file_location(
            "ewapp_natt_varv13", ROOT / "ewapp" / "app.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        os.chdir(cwd)
        StaticFiles.__init__ = original
    return mod


def test_api_home_ar_home_inte_power_error():
    mod = _ewapp()
    routes = {(r.path, tuple(sorted(r.methods or ()))): r.endpoint.__name__
              for r in mod.app.routes if getattr(r, "path", None) == "/api/home"}
    assert routes.get(("/api/home", ("GET",))) == "home"


# --- Legionella: aldrig uppmätt 60, men ny installation -----------------

def test_legionella_aldrig_uppmatt_ny_installation_ingen_tvangskorning():
    # Anton installerad 2026-12-16 18:07, max uppmätt varmvatten 54 °C.
    days = hot_water_hygiene.days_since(
        None, "2026-12-16T18:07:05.228219",
        now=datetime(2026, 12, 17, 0, 34, tzinfo=timezone.utc))
    assert 0 < days < 1  # långt under 14-dygnsgränsen: ingen tvingande körning
