"""#965: datumstyrd nätnytta - förinställ gäller-från-datum + öre/kWh.

Jönköping Energi höjer nätnyttan 1,7 -> 2,7 öre/kWh 2027-01-01. Värdet ska byta
automatiskt den dagen, historik/månadsrapport/besparing ska räkna med periodens
värde, och hus utan lista ska vara exakt som förut.
"""
import asyncio
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

import ew_settings
import nordpool as N
import solar_payback

TZ = ZoneInfo("Europe/Stockholm")
SCHEDULE = [{"from": "2027-01-01", "ore": 2.7}]


@pytest.fixture
def house(monkeypatch):
    values = {"price_country": "SE", "price_sell_extra": 0.017,
              "price_sell_extra_schedule": SCHEDULE}
    monkeypatch.setattr(ew_settings, "get", lambda key, default=None: values.get(key, default))
    monkeypatch.setattr(N, "prices_include_vat", lambda: False)
    for env in ("PRICE_SELL_EXTRA", "PRICE_SELL_EXTRA_SCHEDULE", "PRICE_SELL_FACTOR",
                "PRICE_SELL_NEGATIVE_FACTOR"):
        monkeypatch.delenv(env, raising=False)
    return values


def test_parse_normaliserar_sorterar_och_sista_datumet_galler():
    raw = [{"from": "2028-01-01", "ore": "3,1"}, {"from": "2027-01-01", "ore": 2.7},
           {"from": "2027-01-01", "ore": 2.8}, {"from": "skräp", "ore": 9},
           {"from": "2029-01-01", "ore": "x"}, "inte en rad"]
    assert N.parse_sell_extra_schedule(raw) == [{"from": "2027-01-01", "ore": 2.8},
                                                {"from": "2028-01-01", "ore": 3.1}]
    assert N.parse_sell_extra_schedule(None) == []
    assert N.parse_sell_extra_schedule('[{"from": "2027-01-01", "ore": 2.7}]') == SCHEDULE
    with pytest.raises(ValueError):
        N.parse_sell_extra_schedule([{"from": "2027-13-01", "ore": 2.7}], strict=True)
    with pytest.raises(ValueError):
        N.parse_sell_extra_schedule([{"from": "2027-01-01", "ore": True}], strict=True)


def test_varde_fore_pa_och_efter_datumet(house):
    assert N.sell_extra_at(datetime(2026, 12, 31, 23, 0, tzinfo=TZ)) == pytest.approx(0.017)
    assert N.sell_extra_at(datetime(2027, 1, 1, 0, 0, tzinfo=TZ)) == pytest.approx(0.027)
    assert N.sell_extra_at("2027-06-15") == pytest.approx(0.027)
    assert N.full_sell_income(1.0, datetime(2026, 12, 31, 12, tzinfo=TZ)) == pytest.approx(1.017)
    assert N.full_sell_income(1.0, datetime(2027, 1, 1, 12, tzinfo=TZ)) == pytest.approx(1.027)
    house.update(price_sell_mode="fixed", price_sell_fixed=1.5)
    assert N.full_sell_income(9.9, datetime(2027, 1, 1, 12, tzinfo=TZ)) == pytest.approx(1.527)


def test_befintligt_hus_utan_lista_ar_oforandrat(house):
    del house["price_sell_extra_schedule"]
    c = N.cost_settings()
    assert c["sell_extra"] == c["sell_extra_base"] == 0.017
    assert c["sell_extra_schedule"] == []
    assert N.full_sell_income(1.0, datetime(2027, 1, 1, tzinfo=TZ)) == pytest.approx(1.017)
    assert "CASE" not in N.sql_sell_income_expr("price", "timestamp")


def test_sql_valjer_periodens_varde_rad_for_rad(db, house):
    expr = N.sql_sell_income_expr("price", "timestamp")
    rows = db.execute(
        f"SELECT {expr} FROM (VALUES "
        "(timestamptz '2026-12-31 12:00+01', 1.0::numeric), "
        "(timestamptz '2027-01-01 12:00+01', 1.0::numeric)) AS q(timestamp, price) "
        "ORDER BY timestamp").fetchall()
    assert [float(r[0]) for r in rows] == [pytest.approx(1.017), pytest.approx(1.027)]


def test_solar_payback_manadsviktar_mitt_i_manaden():
    sched = [{"from": "2027-01-16", "ore": 2.7}]
    assert solar_payback.natnytta_ore_for_month("2026-12", 1.7, sched) == pytest.approx(1.7)
    assert solar_payback.natnytta_ore_for_month("2027-02", 1.7, sched) == pytest.approx(2.7)
    # 15 dagar med 1,7 och 16 dagar med 2,7
    assert solar_payback.natnytta_ore_for_month("2027-01", 1.7, sched) == pytest.approx(
        (15 * 1.7 + 16 * 2.7) / 31)
    # Solkalkylen har ingen egen nätnytta längre (ett ställe:
    # prisinställningarna); gamla fält tas inte emot där.
    clean, errors = solar_payback.validate_settings(
        {"investment_kr": 100000, "start_date": "2023-01-01", "natnytta_ore": 1.7,
         "natnytta_schedule": SCHEDULE})
    assert errors == [] and "natnytta_schedule" not in clean


def test_api_rundtur_och_avvisning(tmp_path, monkeypatch):
    monkeypatch.chdir(Path(__file__).resolve().parents[1] / "webdashboard")
    import webdashboard.app as app
    monkeypatch.setattr(app.AUTH, "session", lambda request: ("owner", "test"))
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "settings.json"))
    ew_settings._cache.update(mtime=None, data={})
    monkeypatch.setattr(N, "price_source", lambda: "elprisetjustnu")
    monkeypatch.setattr(N, "prices_include_vat", lambda: False)

    def request(body):
        async def json_body():
            return body
        return Mock(json=json_body)

    base = {"country": "SE", "area": "SE3", "sell_extra": 0.017}
    assert asyncio.run(app.price_settings_set(
        request(base | {"sell_extra_schedule": [{"from": "2027-01-01", "ore": "2,7"}]}))) == {"ok": True}
    result = asyncio.run(app.price_settings_get())
    assert result["sell_extra_base"] == 0.017
    assert result["sell_extra_schedule"] == SCHEDULE
    # Äldre klient utan fältet rör inte listan.
    assert asyncio.run(app.price_settings_set(request(base))) == {"ok": True}
    assert N.cost_settings()["sell_extra_schedule"] == SCHEDULE
    bad = asyncio.run(app.price_settings_set(
        request(base | {"sell_extra_schedule": [{"from": "snart", "ore": 2.7}]})))
    assert bad.status_code == 400
    assert N.cost_settings()["sell_extra_schedule"] == SCHEDULE
    # Tom lista = ingen datumstyrning längre.
    assert asyncio.run(app.price_settings_set(request(base | {"sell_extra_schedule": []}))) == {"ok": True}
    assert N.cost_settings()["sell_extra_schedule"] == []
