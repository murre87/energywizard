"""#1085: fast pris i Perth ska användas direkt, aldrig Nord Pool, och en död prissensor ska inte spamma.

Pavan (Synergy A1): fast 0,33 A$/kWh köp och 0,02 sälj. Förut fortsatte EnergyWizard läsa en
prissensor som inte fanns (404 varje minut) och planerade på gårdagens profil.
"""
import asyncio
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest.mock import Mock
from uuid import uuid4

import pytest

import ew_settings
import nordpool

NOW = datetime(2026, 12, 18, 2, 5, tzinfo=timezone.utc)  # 10:05 i Perth


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)


@pytest.fixture
def perth(db, monkeypatch, tmp_path):
    schema = "fixed_" + uuid4().hex
    db.execute(f"CREATE SCHEMA {schema}")
    db.execute(f"SET search_path TO {schema}")

    @contextmanager
    def get_db():
        yield db

    monkeypatch.setattr(nordpool, "get_db", get_db)
    monkeypatch.setattr(nordpool, "datetime", Clock)
    monkeypatch.setattr(nordpool, "_ha_refresh_state", {})
    monkeypatch.setattr(nordpool, "_sensor_fail", {})
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "settings.json"))
    ew_settings._cache.update(mtime=None, data={})
    for key in ("PRICE_COUNTRY", "PRICE_CURRENCY", "PRICE_SOURCE", "PRICE_AREA", "PRICE_TIMEZONE", "NORDPOOL_HA_ENTITY",
                "PRICE_BUY_MODE", "PRICE_SELL_MODE", "PRICE_BUY_FIXED", "PRICE_SELL_FIXED"):
        monkeypatch.delenv(key, raising=False)
    ew_settings.update(price_country="AU", price_timezone="Australia/Perth", price_ha_entity="sensor.nordpool")
    nordpool.init_db()
    try:
        yield db
    finally:
        db.execute("SET search_path TO public")
        db.execute(f"DROP SCHEMA {schema} CASCADE")


def _no_ha(monkeypatch):
    calls = []

    def get(url, **kw):
        calls.append(url)
        return Mock(status_code=404)
    monkeypatch.setattr(nordpool.requests, "get", get)
    return calls


def test_fast_pris_at_bada_hallen_behover_ingen_prissensor(perth, monkeypatch):
    calls = _no_ha(monkeypatch)
    ew_settings.update(price_buy_mode="fixed", price_buy_fixed=0.33, price_sell_mode="fixed", price_sell_fixed=0.02)
    assert nordpool.price_source() == "fixed"
    current, _, strategy, profile = nordpool.get_price_info()
    assert calls == []                                   # ingen 404 mot en sensor som inte finns
    assert current == pytest.approx(0.33)
    assert len(profile) == 96 and profile == pytest.approx([0.33] * 96)
    assert not strategy.get("price_fallback")            # aldrig gårdagens profil
    assert nordpool.full_buy_cost(0.0) == pytest.approx(0.33)
    assert nordpool.full_sell_income(0.0) == pytest.approx(0.02)


def test_nytt_fast_pris_hamtas_om(perth, monkeypatch):
    _no_ha(monkeypatch)
    ew_settings.update(price_buy_mode="fixed", price_buy_fixed=0.33, price_sell_mode="fixed", price_sell_fixed=0.02)
    nordpool.get_price_info()
    ew_settings.update(price_buy_fixed=0.35)
    current, _, _, _ = nordpool.get_price_info()
    assert current == pytest.approx(0.35)


def test_spotforsaljning_behaller_spotkallan(perth, monkeypatch):
    ew_settings.update(price_buy_mode="fixed", price_buy_fixed=0.33, price_sell_mode="spot")
    assert nordpool.price_source() == "ha_nordpool"


def test_nordiska_hus_paverkas_inte(perth, monkeypatch):
    ew_settings.update(price_country="SE", price_ha_entity=None, price_timezone=None)
    assert nordpool.price_source() == nordpool.PRICE_SOURCE


def test_dod_sensor_loggar_en_gang_i_timmen_och_flaggas(perth, monkeypatch, capsys):
    t = [1000.0]
    for i in range(nordpool.SENSOR_DEAD_AFTER + 3):
        nordpool._sensor_failed("sensor.nordpool", 404, now=t[0] + 60 * i)
    out = capsys.readouterr().out
    assert out.count("svarade 404") == 1
    assert ew_settings.get("price_sensor_problem")["entity"] == "sensor.nordpool"
    assert nordpool.sensor_problem()["status"] == 404
    nordpool._sensor_failed("sensor.nordpool", 404, now=t[0] + 3700)
    assert "gånger i rad" in capsys.readouterr().out
    nordpool._sensor_ok("sensor.nordpool")
    assert ew_settings.get("price_sensor_problem") is None


def test_problemet_visas_inte_nar_fast_pris_valts(perth):
    ew_settings.update(price_sensor_problem={"entity": "sensor.nordpool", "status": 404, "since": "x"})
    assert nordpool.sensor_problem() is not None
    ew_settings.update(price_buy_mode="fixed", price_buy_fixed=0.33, price_sell_mode="fixed", price_sell_fixed=0.02)
    assert nordpool.sensor_problem() is None


@pytest.mark.parametrize("value,currency,guess", [(33, "AUD", 0.33), (0.33, "AUD", None), (2, "SEK", None),
                                                  (150, "SEK", 1.5), (4, "CZK", None), (9, "EUR", 0.09)])
def test_rimlighetskoll(value, currency, guess):
    assert nordpool.implausible_price(value, currency) == guess


def test_api_fragar_menar_du_och_foreslar_fast_pris(perth, monkeypatch):
    from test_solax_modbus_battery import _builder
    _builder()
    app = sys.modules["webdashboard_app"]
    monkeypatch.setattr(app.AUTH, "session", lambda request: ("owner", "test"))

    def req(data):
        async def json_body():
            return data
        return Mock(json=json_body)

    body = {"country": "AU", "timezone": "Australia/Perth", "buy_mode": "fixed", "buy_fixed": "33",
            "sell_mode": "fixed", "sell_fixed": "0,02"}
    r = asyncio.run(app.price_settings_set(req(body)))
    assert r.status_code == 400
    import json
    j = json.loads(r.body)
    assert j["suggest"] == 0.33 and j["field"] == "buy_fixed"
    assert ew_settings.get("price_buy_fixed") is None       # inget sparat
    assert asyncio.run(app.price_settings_set(req({**body, "buy_fixed": "0,33"}))) == {"ok": True}
    got = asyncio.run(app.price_settings_get())
    assert got["source"] == "fixed" and got["buy_fixed"] == 0.33 and got["suggest_fixed"] is False
    assert asyncio.run(app.price_settings_set(req({**body, "confirm_high": True}))) == {"ok": True}

    ew_settings.update(price_buy_mode="spot", price_sell_mode="spot", price_ha_entity=None)
    monkeypatch.setattr(nordpool, "auto_price_entity", lambda c=None: (None, None))
    assert asyncio.run(app.price_settings_get())["suggest_fixed"] is True


def test_au_utan_sensor_provar_aldrig_sensor_nordpool(perth, monkeypatch):
    ew_settings.update(price_ha_entity=None)
    monkeypatch.setattr(nordpool, "auto_price_entity", lambda c=None: (None, None))
    assert nordpool._price_entities() == []


def test_fast_forsaljning_utan_varde_kraschar_inte(perth):
    ew_settings.update(price_buy_mode="fixed", price_buy_fixed=0.33,
                       price_sell_mode="fixed", price_sell_fixed=None)
    assert nordpool.fixed_only() is False
    assert nordpool.full_sell_income(0.1) == pytest.approx(0.0)


def test_nytt_hus_arver_land_och_tidszon_fran_ha(perth, monkeypatch):
    ew_settings.update(price_country=None, price_timezone=None, price_currency=None)
    monkeypatch.setattr(nordpool, "_ha_country_checked_at", 0.0)
    import homeassistant
    monkeypatch.setattr(homeassistant, "_BASE", "http://ha/api")
    monkeypatch.setattr(homeassistant, "_HEADERS", {})
    monkeypatch.setattr(homeassistant, "_VERIFY", True)
    monkeypatch.setattr(nordpool.requests, "get", lambda *a, **kw: Mock(
        status_code=200, json=lambda: {"country": "AU",
                                       "time_zone": "Australia/Perth",
                                       "currency": "AUD"}))
    assert nordpool.adopt_ha_country(now=10_000.0) is True
    c = nordpool.cost_settings()
    assert c["country"] == "AU" and c["timezone"] == "Australia/Perth"
    # Användarens val skrivs aldrig över
    ew_settings.update(price_country="SE")
    assert nordpool.adopt_ha_country(now=20_000.0) is False
    assert nordpool.cost_settings()["country"] == "SE"
