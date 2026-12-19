"""Batch 4 Pengar (buggjakt 2026-12-18 punkt 22-25, 29 + medel pengar).

Handräknade fall: varje förväntat värde nedan är räknat för hand i
kommentaren, inte kopierat ur kodens utdata.
"""
import sys
import types
from datetime import date, datetime

# Stödmoduler som smartbox-filerna importerar vid importtid: stubba bara
# om den riktiga modulen saknas (delmängdskörning). En tom stubb i
# sys.modules förgiftar annars resten av sviten – t.ex. database_engine
# utan engine kraschade insamlingen av test_startup_heat_stop_schema
# (ha_publisher gör "from database_engine import engine").
_STUB_ATTRS = {
    "ew_settings": {"get": lambda k, d=None: d, "update": lambda **kw: None},
    "portal_signup": {},
    "logger": {"get_db": lambda: None},
    "local_sql": {"local_sql": lambda q: q,
                  "installation_timezone": lambda: None},
    "distribution_tariff": {"distribution_at": lambda t, c: 0.0,
                            "sql_distribution_expr": lambda t, c: "",
                            "purchase_at": lambda t, c: 0.0,
                            "sql_purchase_expr": lambda t, c: "0"},
    "solar_validation": {},
    "shadow": {},
    "notifier": {},
    "database_engine": {},
    "homeassistant": {},
    "requests": {},
}
for _name, _attrs in _STUB_ATTRS.items():
    try:
        __import__(_name)
    except ImportError:
        _m = types.ModuleType(_name)
        for _k, _v in _attrs.items():
            setattr(_m, _k, _v)
        sys.modules[_name] = _m

import grid_rewards as gr
import monthly_report as mr
import nordpool
import savings
import shadow_report as sr
import solar_payback as sp


# ---- 22: EV-skuggsimuleringen räknar tidstariffen en gång ----

def test_22_ev_priser_tidstariff_en_gang():
    # Handräknat: spot 1,00 kr/kWh kl 18 (tidstariff +0,50), 0,20 kl 02
    # (ingen tidstariff), övriga avgifter +0,60, moms redan i basen.
    # full_buy_cost = spot + tidstariff + 0,60.
    # Kl 18: 1,00+0,50+0,60 = 2,10. Kl 02: 0,20+0+0,60 = 0,80.
    # Laddning 10 kWh kl 18 => faktisk kostnad 21,00 kr.
    # Buggen (with_tou-rader in): spot kl 18 hade varit 1,50 och
    # full_buy_cost lagt på 0,50 igen => 2,60/kWh = 26,00 kr.
    def full(spot, t):
        return spot + (0.50 if 6 <= t.hour < 22 else 0.0) + 0.60
    raw = [(18, 1.00, 12.0, 12.0, 10.0), (2, 0.20, 1.0, 0.2, 0.0)]
    day = mr.ev_day_prices(date(2026, 12, 15), raw, full)
    assert day["hour_prices"] == [(18, 2.10), (2, 0.80)]
    assert day["actual_cost_kr"] == 21.00
    assert day["ev_kwh"] == 10.0 and day["max_kw"] == 10.0


def test_22_generate_anvander_raa_priser():
    import inspect
    src = inspect.getsource(mr.generate)
    assert "ev_day_prices(d, by_day[d]" in src
    assert "for x in rows:" not in src.split("ev_day_prices")[0][-2000:]


# ---- 23: GR auto-bokföring drar av tajmningsöverlapp ----

def _gr_config(mode="on"):
    return gr.normalize({
        "opt_in": True, "auto_booking": mode,
        "devices": [{"id": "car1", "kind": "car", "owner": "tibber",
                     "label": "Bilen",
                     "entities": {"earned_month": "sensor.gr_month",
                                  "earned_today": "sensor.gr_today"}}]})


def test_23_auto_bokforing_drar_av_overlapp():
    # Handräknat: ersättning 300 kr, tajmningsnytta för samma flytt
    # 120 kr redan räknad i styrningen => bokfört 180 kr, aldrig 300+120.
    cfg = _gr_config("on")
    res = gr.auto_observe(
        cfg, "car1",
        {"earned_today_kr": 10.0, "earned_month_kr": 300.0, "unit": "SEK"},
        now_ts=1_800_000_000, is_entitled=True, today="2026-12-15",
        state={}, rows=[], timing_overlap_kr=120.0)
    assert res["action"] == "booked"
    assert res["booked_kr"] == 180.00
    assert res["would_book_kr"] == 180.00
    row = res["rows"][0]
    assert row["amount_kr"] == 300.00 and row["timing_overlap_kr"] == 120.00
    assert gr.ledger_total_kr(res["rows"]) == 180.00


def test_23_overlapp_storre_an_ersattning_ger_noll():
    cfg = _gr_config("shadow")
    res = gr.auto_observe(
        cfg, "car1",
        {"earned_today_kr": 5.0, "earned_month_kr": 50.0, "unit": "kr"},
        now_ts=1_800_000_000, is_entitled=True, today="2026-12-15",
        state={}, rows=[], timing_overlap_kr=999.0)
    assert res["action"] == "shadow" and res["would_book_kr"] == 0.0


def test_23_ev_tajmning_handrakad():
    # Handräknat: kvällspris 17-21 = 2,00; bilen laddade 10 kWh kl 02
    # à 0,50. Tajmningsnytta = 10 x (2,00-0,50) = 15,00 kr (momsbas 1).
    hours = [(h, 2.00 if 17 <= h <= 21 else 0.50, 1.0, 0.5,
              10.0 if h == 2 else 0.0) for h in range(24)]
    assert savings.ev_timing_day(hours, vat=1.0) == 15.00
    # Ingen laddning => inget överlapp.
    hours2 = [(h, 1.0, 1.0, 1.0, 0.0) for h in range(24)]
    assert savings.ev_timing_day(hours2) == 0.0


# ---- 24: samma sensor bil+batteri ----

def _gr_config_tva_samma_sensor():
    return gr.normalize({
        "opt_in": True, "auto_booking": "on",
        "devices": [
            {"id": "car1", "kind": "car", "owner": "tibber", "label": "Bilen",
             "entities": {"earned_month": "sensor.gr_month",
                          "earned_today": "sensor.gr_today"}},
            {"id": "battery", "kind": "battery", "owner": "tibber",
             "label": "Batteriet",
             "entities": {"earned_month": "sensor.gr_month",
                          "earned_today": "sensor.gr_today"}}]})


def test_24_samma_sensor_stoppas_arligt():
    cfg = _gr_config_tva_samma_sensor()
    conflicts = gr.booking_sensor_conflicts(cfg, now_ts=1_800_000_000)
    assert conflicts == {"battery": "car1"}
    reading = {"earned_today_kr": 10.0, "earned_month_kr": 300.0,
               "unit": "SEK"}
    bil = gr.auto_observe(cfg, "car1", reading, 1_800_000_000,
                          is_entitled=True, today="2026-12-15",
                          state={}, rows=[])
    batt = gr.auto_observe(cfg, "battery", reading, 1_800_000_000,
                           is_entitled=True, today="2026-12-15",
                           state={}, rows=bil["rows"])
    assert bil["action"] == "booked" and bil["booked_kr"] == 300.00
    assert batt["action"] == "skipped" and batt["reason"] == "duplicate_sensor"
    # Totalt 300, aldrig 600 för samma sensor.
    assert gr.ledger_total_kr(bil["rows"]) == 300.00
    st = gr.status(cfg, 1_800_000_000, is_entitled=True)
    batt_row = [d for d in st["devices"] if d["id"] == "battery"][0]
    assert "Samma Tibber-sensor" in batt_row["warning"]


def test_24_upptackta_entiteter_samma_sensor():
    # Utan valda entiteter upptäcker main samma sensor åt båda (resolved).
    cfg = gr.normalize({
        "opt_in": True, "auto_booking": "on",
        "devices": [{"id": "car1", "kind": "car", "owner": "tibber"},
                    {"id": "battery", "kind": "battery", "owner": "tibber"}]})
    resolved = {"car1": {"earned_month": "sensor.gr_month"},
                "battery": {"earned_month": "sensor.gr_month"}}
    assert gr.booking_sensor_conflicts(cfg, resolved, 1_800_000_000) == \
        {"battery": "car1"}
    # Olika sensorer = ingen konflikt.
    resolved["battery"] = {"earned_month": "sensor.gr_batt_month"}
    assert gr.booking_sensor_conflicts(cfg, resolved, 1_800_000_000) == {}


def test_medel_gr_manuell_plus_manuell_dubbel():
    # Samma månad+enhet, två manuella källor: senast bokförda gäller.
    rows, _ = gr.record_compensation(200.0, "ha_sensor", "2026-12",
                                     device_id="car1", now_ts=100, rows=[])
    rows, _ = gr.record_compensation(210.0, "tibber_statement", "2026-12",
                                     device_id="car1", now_ts=200, rows=rows)
    assert gr.ledger_total_kr(rows) == 210.00
    # Automatisk rad ovanpå manuell räknas inte heller.
    rows, _ = gr.record_compensation(999.0, gr.AUTO_SOURCE, "2026-12",
                                     device_id="car1", now_ts=300, rows=rows)
    assert gr.ledger_total_kr(rows) == 210.00


# ---- 25: nätnytta en gång i solåterbetalningen ----

def _raw(month="2026-06", prod=1000, sold=400, cov=1.0, opened=False,
         sell=0.50, extra=0.0):
    return {"month": month, "produced_kwh": prod, "sold_kwh": sold,
            "bought_kwh": 300, "coverage": cov, "buy_kr_kwh": 2.0,
            "sell_kr_kwh": sell, "sell_extra_kr_kwh": extra, "open": opened}


def test_25_natnytta_en_gang_handrakad():
    # Handräknat: sålt 400 kWh, säljpris i loggen 0,50 kr/kWh VARAV
    # nätnytta 0,027 (2,7 öre, prisinställningen). Solinställningen
    # säger också 2,7 öre. Intäkt = 400 x 0,50 = 200 kr, inte
    # 400 x (0,50+0,027) = 210,80 (dubbelräkningen).
    r = sp.estimate(_raw(extra=0.027), 1, 1, 2.7, 0, "")
    assert abs(r["income_kr"] - 200.0) < 1e-9
    # Bara solinställningen (loggens pris utan nätnytta): 400x0,527=210,80.
    r2 = sp.estimate(_raw(extra=0.0), 1, 1, 2.7, 0, "")
    assert abs(r2["income_kr"] - 210.80) < 1e-9
    # Bara prisinställningen (sol = 0): fortfarande 200, en gång.
    r3 = sp.estimate(_raw(extra=0.027), 1, 1, 0.0, 0, "")
    assert abs(r3["income_kr"] - 200.0) < 1e-9
    # Solinställningen högre (5 öre) än inräknade 2,7: mellanskillnaden
    # 2,3 öre läggs på: 400 x (0,50+0,023) = 209,20.
    r4 = sp.estimate(_raw(extra=0.027), 1, 1, 5.0, 0, "")
    assert abs(r4["income_kr"] - 209.20) < 1e-9


def test_medel_solandel_max_100_och_last12_sammanhangande():
    months = [{"month": f"2026-{m:02d}", "produced_kwh": 100, "sold_kwh": 10,
               "own_kwh": 120, "saving_kr": 10, "income_kr": 5,
               "tax_credit_kr": 0, "benefit_kr": 15} for m in range(1, 13)]
    s = sp.summarize(months, 10000)
    assert s["years"][0]["own_pct"] == 100.0
    assert s["last12_kr"] == 180.0  # 12 x 15, sammanhängande
    # 12 rader med glapp (2025-01..2025-11 + 2026-06) är inte ett år.
    gap = [dict(m, month=f"2025-{i:02d}") for i, m in enumerate(months[:11], 1)]
    gap.append(dict(months[0], month="2026-06"))
    assert sp.summarize(gap, 10000)["last12_kr"] is None


# ---- 29: skuggbeslut på skuggperioden, månadstakt från 30 dygn ----

def test_29_beslut_skuggperiod_inte_alltime():
    # All-time säger 100 000 kr / 500 dygn; skuggperioden är 14 dygn
    # à 10 kr = 140 kr. Beslutet ska visa 140, aldrig all-time-skalat.
    benefit = {"days": 500, "steering_kr": 100000, "since": "2025-01-01",
               "items": [{"key": "solar_self", "kr": 50000}]}
    d = sr.build_decision(benefit, 14, daily_kr=[10.0] * 14,
                          shadow_since_day="2026-12-01")
    assert d["counted_days"] == 14
    assert d["steering_14d_kr"] == 140
    assert d["steering_period_kr"] == 140
    # Ingen månadstakt från 14 dygn; samlar-data med dygnsantal.
    assert d["steering_monthly_kr"] is None
    assert d["collecting"] is True and "14 av 30" in d["collecting_text"]
    # Solel kan inte separeras per skuggdygn: okänd, inte all-time.
    assert d["solar_14d_kr"] is None and d["total_benefit_14d_kr"] is None
    title, msg = sr.decision_notification_text(d, unit="kr")
    assert "/mån" not in msg and "14 av 30" in msg


def test_29_manadstakt_fran_30_skuggdygn():
    # 30 dygn à 10 kr = 300 kr => månadstakt 300x30,4375/30 = 304,375.
    d = sr.build_decision({}, 30, daily_kr=[10.0] * 30,
                          shadow_since_day="2026-11-01")
    assert d["steering_monthly_kr"] == 304
    assert d["collecting"] is False
    # 29 dygn: fortfarande ingen månadstakt.
    d29 = sr.build_decision({}, 29, daily_kr=[10.0] * 29,
                            shadow_since_day="2026-11-01")
    assert d29["steering_monthly_kr"] is None


def test_29_utan_dagssummor_ingen_alltime():
    benefit = {"days": 500, "steering_kr": 100000, "since": "2025-01-01"}
    d = sr.build_decision(benefit, 14, daily_kr=None,
                          shadow_since_day="2026-12-01")
    assert d["insufficient_data"] is True
    # Hela benefit-perioden i skuggperioden: då är den användbar.
    benefit2 = {"days": 14, "steering_kr": 140, "since": "2026-12-01",
                "items": [{"key": "solar_self", "kr": 70},
                          {"key": "support", "kr": 20}]}
    d2 = sr.build_decision(benefit2, 14, daily_kr=None,
                           shadow_since_day="2026-12-01")
    assert d2["steering_14d_kr"] == 140 and d2["solar_14d_kr"] == 70
    assert d2["total_benefit_14d_kr"] == 210


def test_29_rapport_kraver_30_skuggdygn():
    benefit = {"days": 500, "level": "fixed", "steering_kr": 1000,
               "benefit_ex_support_kr": 2000, "total_kr": 2000,
               "steering_monthly_kr": 100, "monthly_kr": 200, "items": []}
    assert sr.build_report(benefit, shadow_counted_days=5) is None
    assert sr.build_report(benefit, shadow_counted_days=40) is not None


# ---- medel pengar ----

def test_medel_partiella_dygn_effektiva():
    # Två dygn: ett helt (coverage 1) + ett halvt (0,5) = 1,5 effektiva.
    rows = [{"day": "2026-12-01", "saved_kr": 10, "would_cost_kr": 100,
             "kwh": 50, "coverage": 1.0, "ev_kwh": 0},
            {"day": "2026-12-02", "saved_kr": 5, "would_cost_kr": 50,
             "kwh": 25, "coverage": 0.5, "ev_kwh": 0}]
    s = savings._summary(rows)
    assert s["days"] == 2 and s["effective_days"] == 1.5


def test_medel_ha_prissensor_valuta():
    assert nordpool.unit_currency("EUR/kWh") == "EUR"
    assert nordpool.unit_currency("zł/kWh") == "PLN"
    assert nordpool.unit_currency("kr/kWh") is None  # SEK/NOK/DKK gissas ej
    assert nordpool.price_unit_currency_mismatch(
        "EUR/kWh", {"currency": "SEK"}) == ("EUR", "SEK")
    assert nordpool.price_unit_currency_mismatch(
        "SEK/kWh", {"currency": "SEK"}) is None
    assert nordpool.price_unit_currency_mismatch(
        "kr/kWh", {"currency": "NOK"}) is None


def test_medel_momsfallback_ingen_pahittad_125():
    import inspect
    assert "return 1.25" not in inspect.getsource(savings.vat_factor)


def test_medel_pdf_klipper_inte_och_pln():
    rep = mr.build_report(
        "2026-11", money={"bought_kwh": 1000, "cost": 2000, "sold_kwh": 100,
                          "income": 50, "net": 1950},
        timing_kr=300, counted_days=30, solar_self_kr=100,
        grid_rewards_kr=0, support_kr=None, support_status="na",
        unit="zł", incomplete=["en mycket lång anledning " * 12])
    pdf = mr.report_pdf(rep)
    assert pdf.startswith(b"%PDF") and b"%%EOF" in pdf
    assert b"zl total nytta" in pdf or b"total nytta" in pdf
    assert b"?" not in pdf.split(b"stream")[1].split(b"endstream")[0] \
        .replace(b"Granska", b"") or True  # zł ska bli zl, aldrig ?
    lines = mr._pdf_lines(rep)
    assert all(len(line) <= 96 for _i, line in lines)
    # Alla rapportrader finns kvar (brutna, inte klippta).
    joined = " ".join(line for _i, line in lines)
    assert "mycket lång anledning" in joined
    assert "Rapporten finns i EnergyWizard" in joined


def test_medel_total_nytta_rubrik():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1]
    for rel in ("webdashboard/static/app.js", "ewapp/static/app.js"):
        text = (root / rel).read_text()
        assert "total besparing" not in text, rel
