"""Kontrakts-, RBAC- och API-tester för `/api/widget/summary`, `/api/tokens`, `/api/mobile/ping` och `/api/mobile/session` (#785)."""
from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
import sys

from asgi_client import ASGIClient
import jsonschema
import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

import device_tokens
import widget_summary

ROOT = Path(__file__).resolve().parent.parent
WIDGET_SCHEMA = json.loads((ROOT / "contracts" / "widget-summary.schema.json").read_text(encoding="utf-8"))
VALIDATOR = jsonschema.Draft202012Validator(WIDGET_SCHEMA, format_checker=jsonschema.FormatChecker())


def _sample_flow():
    return {
        "nodes": [
            {"key": "sol", "w": 3200, "active": True},
            {"key": "nat", "w": -450, "active": True},
            {"key": "hus", "w": 1850, "active": True},
            {"key": "batteri", "w": -900, "detail": "74 % · Laddar", "active": True},
            {"key": "ev_tesla", "label": "Tesla", "w": 0, "detail": "62 %", "active": False},
        ],
        "why": {"hus": "Billig el just nu – batteriet laddas"},
    }


def _sample_planclock(now_ts: int):
    def iso(ts: int) -> str:
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()

    return {
        "slots": [
            {"t": iso(now_ts - 900), "price": 0.42, "spot": 0.12, "heat": "CHEAP", "soc": 70},
            {"t": iso(now_ts), "price": 0.45, "spot": 0.15, "heat": "CHEAP", "soc": 74},
            {"t": iso(now_ts + 900), "price": 1.20, "spot": 0.90, "heat": "NORMAL", "soc": 76, "ev": {"tesla": 7.4}},
            {"t": iso(now_ts + 1800), "price": 1.85, "spot": 1.55, "heat": "EXPENSIVE", "soc": 72, "ev": {"tesla": 7.4}},
        ]
    }


def test_widget_summary_schema_is_valid():
    jsonschema.Draft202012Validator.check_schema(WIDGET_SCHEMA)
    assert WIDGET_SCHEMA["x-api-version"] == "1.1.0"


def test_build_summary_matches_contract_and_hides_savings_for_guest():
    now = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
    now_ts = int(now.timestamp())
    savings = {
        "today": {"saved_kr": 42.4, "pct": 31.2},
        "month": {"saved_kr": 815.6, "pct": 28.4},
    }
    cars_extra = [
        {"key": "tesla", "name": "Tesla Model Y", "soc": 62.4, "charging": False, "plugged": True, "power_kw": 0.0, "mode": "auto"}
    ]

    owner_out = widget_summary.build_summary(
        _sample_flow(),
        _sample_planclock(now_ts),
        now=now,
        savings_periods=savings,
        cars_extra=cars_extra,
        role="owner",
    )
    errs = list(VALIDATOR.iter_errors(owner_out))
    assert not errs, [e.message for e in errs]
    assert owner_out["price"] == {"now": 0.45, "spot": 0.15, "mode": "C", "level": "cheap"}
    assert owner_out["flow"]["solar_w"] == 3200
    assert owner_out["flow"]["battery_soc"] == 74
    assert owner_out["savings"] == {"today_kr": 42.4, "month_kr": 815.6, "pct": 28.4}
    assert len(owner_out["cars"]) == 1
    assert owner_out["cars"][0]["id"] == "tesla"
    assert owner_out["cars"][0]["next_start"] == now_ts + 900
    assert owner_out["cars"][0]["next_end"] == now_ts + 2700

    # Gästrollen ska aldrig se besparingssiffror.
    guest_out = widget_summary.build_summary(
        _sample_flow(),
        _sample_planclock(now_ts),
        now=now,
        savings_periods=savings,
        cars_extra=cars_extra,
        role="guest",
    )
    assert list(VALIDATOR.iter_errors(guest_out)) == []
    assert guest_out["role"] == "guest"
    assert guest_out["savings"] is None


def test_build_summary_empty_inputs_still_valid():
    now = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
    out = widget_summary.build_summary({}, {}, now=now, role="family")
    assert list(VALIDATOR.iter_errors(out)) == []
    assert out["price"]["level"] == "unknown"
    assert out["cars"] == []
    assert out["savings"] is None


@pytest.fixture()
def ewapp_client(monkeypatch, tmp_path):
    """Laddar ewapp/app.py med en isolerad SQLite-in-memory-databas för API- och RBAC-tester."""
    monkeypatch.setenv("POSTGRES_USER", "postgres")
    monkeypatch.setenv("POSTGRES_PASSWORD", "test")
    monkeypatch.setenv("POSTGRES_DB", "smartbox_test")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "test-owner-pw")

    (tmp_path / "static" / "icons").mkdir(parents=True)  # ikoner genereras i Dockerbygget
    monkeypatch.chdir(tmp_path)  # ewapp monterar static/icons relativt
    ewapp_dir = str(ROOT / "ewapp")
    ewapp_dir_added = ewapp_dir not in sys.path
    if ewapp_dir_added:
        sys.path.insert(0, ewapp_dir)
    sys.modules.pop("app", None)
    ewapp_mod = importlib.import_module("app")

    eng = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    with eng.begin() as c:
        device_tokens.ensure_table(c)

    monkeypatch.setattr(ewapp_mod, "ENGINE", eng)
    monkeypatch.setattr(ewapp_mod, "logact", lambda req, txt: None)
    monkeypatch.setattr(ewapp_mod, "CARS", {
        "tesla": {
            "name": "Tesla",
            "lock": "lock.tesla_doors",
            "trunk": "cover.tesla_trunk",
            "frunk": "cover.tesla_frunk",
            "status": "sensor.tesla_charger_status",
            "power": "sensor.tesla_charger_power",
            "soc": "sensor.tesla_soc",
            "tracker": "device_tracker.tesla",
            "cap_kwh": 75.0,
            "phases": 3,
            "fixed_phases": False,
            "max_a": 16,
            "arrival": None,
            "dist": None,
            "destination": None,
            "climate": None,
            "inside": None,
            "shift": None,
            "facts": {},
            "tpms": [],
            "buttons": {},
            "notify": None,
            "sleeps": False,
        }
    })
    monkeypatch.setattr(ewapp_mod, "states", lambda: {})
    monkeypatch.setattr(ewapp_mod, "overrides", lambda: {})

    def fake_load_widget_summary(conn, *, house_config_path=None, role="owner", now=None, cars_extra=None):
        return widget_summary.build_summary(
            _sample_flow(),
            _sample_planclock(int(datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc).timestamp())),
            now=datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc),
            savings_periods={"today": {"saved_kr": 25.0, "pct": 20.0}, "month": {"saved_kr": 500.0, "pct": 22.0}},
            role=role,
        )

    monkeypatch.setattr(widget_summary, "load_widget_summary", fake_load_widget_summary)

    with eng.begin() as c:
        tok_owner, meta_owner = device_tokens.create_token(c, name="Admin Pixel", role="owner", created_by="owner")
        tok_family, _ = device_tokens.create_token(c, name="Familj Mobil", role="family", created_by="owner", user_name="elin")
        tok_guest, _ = device_tokens.create_token(c, name="Gästplatta", role="guest", created_by="owner", user_name="gast")

    yield ASGIClient(ewapp_mod.app), {
        "owner": tok_owner,
        "owner_id": meta_owner["id"],
        "family": tok_family,
        "guest": tok_guest,
        "engine": eng,
    }
    eng.dispose()
    sys.modules.pop("app", None)
    if ewapp_dir_added and ewapp_dir in sys.path:
        sys.path.remove(ewapp_dir)        # ewappens app.py får inte skugga webdashboardens för senare tester i samma körning


def test_ewapp_mobile_endpoints_and_token_rbac(ewapp_client):
    client, ctx = ewapp_client

    # Oautentiserad åtkomst nekas alltid.
    assert client.get("/api/mobile/ping").status_code == 401
    assert client.get("/api/widget/summary").status_code == 401
    assert client.get("/api/tokens").status_code == 401
    assert client.post("/api/mobile/session").status_code == 401

    # Ping fungerar för alla tre roller.
    r_ping = client.get("/api/mobile/ping", headers={"Authorization": f"Bearer {ctx['owner']}"})
    assert r_ping.status_code == 200 and r_ping.json()["role"] == "owner"

    # Widget-sammanfattning uppfyller schemat och respekterar gästroll.
    r_sum_owner = client.get("/api/widget/summary", headers={"Authorization": f"Bearer {ctx['owner']}"})
    assert r_sum_owner.status_code == 200
    assert list(VALIDATOR.iter_errors(r_sum_owner.json())) == []
    assert r_sum_owner.json()["savings"] is not None

    r_sum_guest = client.get("/api/widget/summary", headers={"Authorization": f"Bearer {ctx['guest']}"})
    assert r_sum_guest.status_code == 200
    assert list(VALIDATOR.iter_errors(r_sum_guest.json())) == []
    assert r_sum_guest.json()["savings"] is None

    # /api/tokens: endast owner får lista, skapa och återkalla.
    assert client.get("/api/tokens", headers={"Authorization": f"Bearer {ctx['family']}"}).status_code == 403
    assert client.get("/api/tokens", headers={"Authorization": f"Bearer {ctx['guest']}"}).status_code == 403
    assert client.post("/api/tokens", json={"name": "Hack", "role": "owner"}, headers={"Authorization": f"Bearer {ctx['family']}"}).status_code == 403
    assert client.delete(f"/api/tokens/{ctx['owner_id']}", headers={"Authorization": f"Bearer {ctx['family']}"}).status_code == 403

    # Ogiltig remote_url (http) ger 400 och rullar tillbaka DB-transaktionen (inga föräldralösa tokens).
    before_count = len(client.get("/api/tokens", headers={"Authorization": f"Bearer {ctx['owner']}"}).json()["tokens"])
    r_bad = client.post(
        "/api/tokens",
        json={"name": "Trasig", "role": "family", "remote_url": "http://insecure.example.se"},
        headers={"Authorization": f"Bearer {ctx['owner']}"},
    )
    assert r_bad.status_code == 400
    after_bad_count = len(client.get("/api/tokens", headers={"Authorization": f"Bearer {ctx['owner']}"}).json()["tokens"])
    assert after_bad_count == before_count

    # Owner skapar en ny token, använder den och återkallar den omedelbart.
    r_create = client.post(
        "/api/tokens",
        json={"name": "Ny Android", "role": "family", "local_url": "http://192.168.1.50:8088", "remote_url": "https://ew.example.se/m"},
        headers={"Authorization": f"Bearer {ctx['owner']}"},
    )
    assert r_create.status_code == 200
    created = r_create.json()
    new_raw = created["token"]
    new_id = created["meta"]["id"]
    assert created["pairing_uri"].startswith("ewpair://v1?")
    assert client.get("/api/mobile/ping", headers={"Authorization": f"Bearer {new_raw}"}).status_code == 200

    # WebView-session: växlar Bearer-token mot kortlivad ew-kaka, ALDRIG ew2.
    r_sess = client.post("/api/mobile/session", headers={"Authorization": f"Bearer {new_raw}"})
    assert r_sess.status_code == 200
    assert "ew" in r_sess.cookies and "ew2" not in r_sess.cookies

    # Bilupplåsning kräver fortfarande /api/secure (ew2) — Bearer-token kringgår inte låsskyddet!
    r_unlock = client.post(
        "/api/car/tesla/access",
        json={"what": "unlock"},
        headers={"Authorization": f"Bearer {ctx['owner']}"},
    )
    assert r_unlock.status_code == 403 and r_unlock.json()["detail"] == "secure"

    # Återkallning slår igenom direkt.
    r_del = client.delete(f"/api/tokens/{new_id}", headers={"Authorization": f"Bearer {ctx['owner']}"})
    assert r_del.status_code == 200
    assert client.get("/api/mobile/ping", headers={"Authorization": f"Bearer {new_raw}"}).status_code == 401
    assert client.post("/api/mobile/session", headers={"Authorization": f"Bearer {new_raw}"}).status_code == 401
