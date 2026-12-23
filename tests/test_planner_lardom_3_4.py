"""Planner-lärdom 3+4 (Emil 2026-12-23).

3: pristillägg per hus aldrig kopierat - standard/obekräftat märks
obekräftat, total nytta visas som intervall tills avtalet bekräftats
med ett tryck. Nätnytta datumstyrd på ETT ställe (Jönköping 1,7 öre
t.o.m. 2026-12-31, 2,7 från 2027-01-01), ingen dubbelräkning mot
solkalkylens gamla 2,1.
4: ready-by standardfråga för bil - fråga en gång, annars gissning
märkt gissning. Golv 100 % varnas "laddar alltid direkt" med
ett-trycksrättelse.
"""
from datetime import datetime

import pytest

import ev_rules
import grid_operators
import nordpool as N
import price_contract
import solar_payback

EMIL = {"price_buy_extra": 0.62675, "price_sell_extra": 0.02125}
COST = {"buy_extra": 0.62675, "sell_extra": 0.02125,
        "sell_extra_base": 0.02125, "sell_extra_schedule": []}
ITEMS = [{"key": "timing", "kr": 1000, "kwh": 5000},
         {"key": "solar_self", "kr": 6000, "kwh": 4000},
         {"key": "solar_sold", "kr": 3000, "kwh": 3000},
         {"key": "support", "kr": 500, "kwh": 0}]


def test_kopierade_tillagg_ar_obekraftade():
    # Anton hade exakt Emils tillägg: inskrivna värden är inte bevis
    # för att de är husets eget avtal.
    st = price_contract.status(dict(EMIL), dict(COST))
    assert st["confirmed"] is False
    assert st["source"] == "unconfirmed"
    # Inget inskrivet alls = standard, också obekräftat.
    assert price_contract.status({}, dict(COST))["source"] == "standard"


def test_ett_tryck_bekraftar_och_andring_faller():
    record = price_contract.confirm_record(COST, "2026-12-23")
    settings = {**EMIL, "price_contract_confirmed": record}
    assert price_contract.status(settings, dict(COST))["confirmed"] is True
    # Ändras ett värde efteråt faller bekräftelsen för det fältet -
    # den följer aldrig med tyst till ett nytt obekräftat värde.
    changed = {**COST, "buy_extra": 0.71}
    st = price_contract.status(settings, changed)
    assert st["buy_confirmed"] is False and st["sell_confirmed"] is True
    assert st["confirmed"] is False


def test_natbolag_bekraftar_bara_kop_och_natnytta_bara_salj():
    settings = {**EMIL, "grid_operator": {"buy_extra_ore": 62.675}}
    st = price_contract.status(settings, dict(COST))
    assert st["buy_confirmed"] is True and st["sell_confirmed"] is False
    settings = {**EMIL, "grid_benefit": {"sell_extra_ore": 2.125,
                                         "sell_extra_schedule": []}}
    st = price_contract.status(settings, dict(COST))
    assert st["sell_confirmed"] is True and st["buy_confirmed"] is False


def test_intervall_utan_tillagg_till_med_obekraftade():
    total = sum(i["kr"] for i in ITEMS)          # 10 500
    lo, hi = price_contract.interval_kr(total, ITEMS, COST)
    # Beroende av tilläggen: 4000 kWh x 0,62675 + 3000 kWh x 0,02125
    # = 2507 + 63,75. Tajmningen (konstant tillägg tar ut sig) och
    # uppskattat elstöd (egen post) ingår inte i intervallets bredd.
    assert hi == total
    assert lo == pytest.approx(total - 2570.75, abs=1)


def test_attach_intervall_bara_obekraftat():
    benefit = {"total_kr": 10500, "items": ITEMS, "monthly_kr": 1050}
    out = price_contract.attach(dict(benefit), dict(EMIL), dict(COST))
    assert out["price_contract"]["confirmed"] is False
    assert out["price_contract"]["total_interval_kr"][1] == 10500
    assert out["price_contract"]["monthly_interval_kr"][1] == 1050
    record = price_contract.confirm_record(COST, "2026-12-23")
    out = price_contract.attach(dict(benefit),
                                {**EMIL, "price_contract_confirmed": record},
                                dict(COST))
    assert out["price_contract"]["confirmed"] is True
    assert "total_interval_kr" not in out["price_contract"]


def test_jonkoping_natnytta_datumgrans():
    upd = grid_operators.grid_benefit_confirm_settings("jonkoping-energi",
                                                       "2026-12-23")
    assert upd["price_sell_extra"] == 0.017
    assert upd["price_sell_extra_schedule"] == [{"from": "2027-01-01", "ore": 2.7}]
    cost = {"sell_extra_base": upd["price_sell_extra"],
            "sell_extra_schedule": upd["price_sell_extra_schedule"],
            "timezone": "Europe/Stockholm"}
    assert N.sell_extra_at("2026-12-31", cost) == pytest.approx(0.017)
    assert N.sell_extra_at("2027-01-01", cost) == pytest.approx(0.027)
    # Bekräftelsen märker säljdelen bekräftad med just de värdena.
    settings = {"price_sell_extra": 0.017,
                "price_sell_extra_schedule": upd["price_sell_extra_schedule"],
                "grid_benefit": upd["grid_benefit"]}
    full = {**COST, "sell_extra": 0.017, "sell_extra_base": 0.017,
            "sell_extra_schedule": upd["price_sell_extra_schedule"]}
    assert price_contract.status(settings, full)["sell_confirmed"] is True
    assert grid_operators.grid_benefit_confirm_settings("okand") is None


def test_solkalkylen_har_ingen_egen_natnytta():
    # Gamla klienter som skickar natnytta till solkalkylen får den
    # inte sparad där - ett ställe gäller.
    clean, errors = solar_payback.validate_settings(
        {"investment_kr": 100000, "start_date": "2023-01-01",
         "natnytta_ore": 2.1,
         "natnytta_schedule": [{"from": "2027-01-01", "ore": 2.7}]})
    assert errors == []
    assert "natnytta_ore" not in clean and "natnytta_schedule" not in clean
    # estimate med nn=None lägger inget ovanpå loggens säljpris, som
    # redan innehåller prisinställningarnas datumstyrda nätnytta:
    # 400 kWh sålt a 0,517 kr (spot 0,50 + nätnytta 0,017) = 206,80,
    # aldrig plus solkalkylens gamla 2,1 öre en gång till.
    raw = {"month": "2026-12", "produced_kwh": 1000, "sold_kwh": 400,
           "bought_kwh": 500, "buy_kr_kwh": 2.0, "sell_kr_kwh": 0.517,
           "sell_extra_kr_kwh": 0.017, "coverage": 1.0, "open": True}
    r = solar_payback.estimate(raw, 1, 1, None, 0, "")
    assert r["income_kr"] == pytest.approx(206.80)


def test_ready_by_fraga_en_gang_annars_gissning():
    assert ev_rules.ready_state({}) == {"ready_by": "07:00",
                                        "ready_source": "guess", "ask": True}
    # Svarat "ingen fast tid": frågan ställs inte igen, gissningen
    # märks fortfarande gissning.
    st = ev_rules.ready_state({"ready_asked": True})
    assert st["ask"] is False and st["ready_source"] == "guess"
    st = ev_rules.ready_state({"ready_by": "6:45"})
    assert st == {"ready_by": "06:45", "ready_source": "user", "ask": False}
    rule, err = ev_rules.validate({"ready_by": "25:00"})
    assert rule is None and err
    dt, source = ev_rules.next_ready_dt(datetime(2026, 12, 23, 18, 0), {})
    assert (dt, source) == (datetime(2026, 12, 24, 7, 0), "guess")


def test_golv_100_varnas_med_ett_trycksrattelse():
    anton = {"floor_soc": 100, "max_wait_h": 24, "max_price": 3}
    assert ev_rules.warnings(anton) == [
        {"code": "floor_100_charges_directly", "fix": {"floor_soc": 50}}]
    emil = {"floor_soc": 50, "solar_soc": 100, "max_wait_h": 36}
    assert ev_rules.warnings(emil) == []
    # Bara sol: golvet laddar inte från nätet, ingen varning.
    assert ev_rules.warnings({**anton, "grid": False}) == []


def test_anvandarsvar_satter_deadline_gissning_flyttar_inget():
    import decisions
    now = datetime(2026, 12, 23, 18, 0)
    schedule = {"bil": {d: {"enabled": False} for d in range(7)}}
    open_goal = (80, datetime(2026, 12, 25, 6, 0))     # max väntan 36 h
    # Ägarens avgång 07:00 i morgon är klar-tiden för öppet mål.
    dt, soc, kwh, _ = decisions.get_car_plan_details(
        now, "bil", schedule, 40, 60, floor_soc=50, open_goal=open_goal,
        ready_time=(datetime(2026, 12, 24, 7, 0), "user"))
    assert dt == datetime(2026, 12, 24, 7, 0) and soc == 80 and kwh > 0
    # Gissningen förstör inte mål-utan-klar-tid (#426).
    dt, soc, _, _ = decisions.get_car_plan_details(
        now, "bil", schedule, 40, 60, floor_soc=50, open_goal=open_goal,
        ready_time=(datetime(2026, 12, 24, 7, 0), "guess"))
    assert dt == open_goal[1]
    # Utan öppet mål: golvet före avgång om ägaren åker före kl 06,
    # aldrig senare än kl 06 på en gissning.
    dt, soc, _, _ = decisions.get_car_plan_details(
        now, "bil", schedule, 40, 60, floor_soc=50,
        ready_time=(datetime(2026, 12, 24, 5, 30), "user"))
    assert dt == datetime(2026, 12, 24, 5, 30) and soc == 50
    dt, soc, _, _ = decisions.get_car_plan_details(
        now, "bil", schedule, 40, 60, floor_soc=50,
        ready_time=(datetime(2026, 12, 24, 9, 0), "guess"))
    assert dt == datetime(2026, 12, 24, 6, 0) and soc == 50


def test_build_visar_legacy_och_raknar_prisinstallningens_natnytta(monkeypatch):
    # Emils fall: solkalkylen hade 2,1 öre, prisinställningarna (efter
    # Jönköping-bekräftelse) 1,7 -> 2,7. Legacy visas för ett-trycks-
    # flytt och räknas aldrig in; visat värde är prisinställningarnas.
    from datetime import date
    monkeypatch.setattr(solar_payback, "load_frozen", lambda conn: {})
    monkeypatch.setattr(solar_payback, "ew_months",
                        lambda *a, **k: ([], (1.0, 1.0, 0)))
    import ew_settings
    monkeypatch.setattr(ew_settings, "get", lambda key, default=None: {
        "price_country": "SE", "price_sell_extra": 0.017,
        "price_sell_extra_schedule": [{"from": "2027-01-01", "ore": 2.7}],
    }.get(key, default))
    out = solar_payback.build(
        None, {"investment_kr": 100000, "start_date": "2023-01-01",
               "natnytta_ore": 2.1}, date(2026, 12, 23), freeze_months=False)
    assert out["natnytta_ore"] == pytest.approx(1.7)
    assert out["natnytta_schedule"] == [{"from": "2027-01-01", "ore": 2.7}]
    assert out["natnytta_legacy"] == {"natnytta_ore": 2.1,
                                      "natnytta_schedule": []}


def test_api_ett_tryck_bekraftar_och_deluppdatering(tmp_path, monkeypatch):
    import asyncio
    from pathlib import Path
    from unittest.mock import Mock
    import ew_settings
    monkeypatch.chdir(Path(__file__).resolve().parents[1] / "webdashboard")
    import webdashboard.app as app
    monkeypatch.setattr(app.AUTH, "session", lambda request: ("owner", "test"))
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "settings.json"))
    ew_settings._cache.update(mtime=None, data={})
    monkeypatch.setattr(N, "prices_include_vat", lambda: False)
    ew_settings.update(price_country="SE", price_buy_extra=0.62675,
                       price_sell_extra=0.02125,
                       solar_payback={"natnytta_ore": 2.1})

    def request(body):
        async def json_body():
            return body
        return Mock(json=json_body)

    # Jönköping-nätnytta med ett tryck: skriver enda stället och
    # bekräftar säljdelen; köpdelen är fortfarande obekräftad.
    out = asyncio.run(app.price_contract_confirm(
        request({"grid_benefit": "jonkoping-energi"})))
    assert out["ok"] and out["price_contract"]["sell_confirmed"] is True
    assert out["price_contract"]["buy_confirmed"] is False
    assert ew_settings.get("price_sell_extra") == 0.017
    assert ew_settings.get("price_sell_extra_schedule") == [
        {"from": "2027-01-01", "ore": 2.7}]
    # "Detta är mitt avtal" bekräftar resten.
    out = asyncio.run(app.price_contract_confirm(request({})))
    assert out["price_contract"]["confirmed"] is True
    # Legacy-flytt: solkalkylens 2,1 till prisinställningarna, borta
    # ur solkalkylen efteråt.
    out = asyncio.run(app.price_contract_confirm(
        request({"legacy_natnytta": True})))
    assert out["ok"] and ew_settings.get("price_sell_extra") == 0.021
    assert "natnytta_ore" not in (ew_settings.get("solar_payback") or {})
    # ev-rules deluppdatering: golv-rättelsen nollställer inget annat.
    monkeypatch.setattr(app, "_ev_house_cfg",
                        lambda: {"evs": [{"id": "bil"}]})
    ew_settings.update(ev_rules={"bil": {"floor_soc": 100, "max_price": 3,
                                         "max_wait_h": 24}})
    out = asyncio.run(app.api_ev_rules_save(
        request({"car": "bil", "floor_soc": 50})))
    assert out["floor_soc"] == 50 and out["max_price"] == 3
    assert out["max_wait_h"] == 24 and out["warnings"] == []
    out = asyncio.run(app.api_ev_rules_save(
        request({"car": "bil", "ready_by": "06:45", "ready_asked": True})))
    assert out["ready_source"] == "user" and out["ask"] is False
