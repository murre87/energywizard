"""#603: årsförbrukning. En saknad månad är inte noll, och prognosen är ett spann."""
from datetime import datetime

from year_use import (SWE, assemble, cost_forecast, finish_part, forecast_span, grid_fraction, parse_history_csv,
                      split_hot_water, value_samples, winters)


def _year(year, values):
    return {(year, month): value for month, value in enumerate(values, start=1)}


def test_prognosen_ar_spannet_mellan_tidigare_ar():
    monthly = {}
    monthly.update(_year(2024, [50] * 6 + [50] + [80] * 5))
    monthly.update(_year(2025, [100] * 12))
    monthly.update(_year(2026, [200] * 6 + [50]))
    span = forecast_span(monthly, 2026, datetime(2026, 7, 15, tzinfo=SWE))
    assert span == {"low": 2400.0, "high": 3000.0, "years": 2}


def test_saknad_manad_hoppar_over_aret_och_blir_inte_noll():
    monthly = _year(2025, [100] * 12)
    monthly.update(_year(2026, [200] * 6 + [50]))
    broken = _year(2024, [50] * 12)
    del broken[(2024, 3)]
    monthly.update(broken)
    span = forecast_span(monthly, 2026, datetime(2026, 7, 15, tzinfo=SWE))
    assert span == {"low": 2400.0, "high": 2400.0, "years": 1}


def test_aret_behover_inte_borja_i_januari():
    monthly = _year(2025, [100] * 12)
    monthly.update({(2026, month): 200 for month in range(2, 7)})
    monthly[(2026, 7)] = 50
    span = forecast_span(monthly, 2026, datetime(2026, 7, 15, tzinfo=SWE))
    assert span == {"low": 2200.0, "high": 2200.0, "years": 1}


def test_ingen_prognos_utan_tidigare_ar_eller_i_januari():
    monthly = _year(2026, [200] * 6 + [50])
    now = datetime(2026, 7, 15, tzinfo=SWE)
    assert forecast_span(monthly, 2026, now) is None
    assert forecast_span(_year(2026, [10] * 12), 2026, datetime(2026, 1, 20, tzinfo=SWE)) is None


def test_tom_manad_ar_null_och_uppmatt_noll_finns_kvar():
    meter = [(datetime(2026, 1, 1, tzinfo=SWE), 10.0, 4.0), (datetime(2026, 3, 1, tzinfo=SWE), 0.0, None)]
    parts = [(datetime(2026, 1, 1, tzinfo=SWE), 2.0, None, 0.0, 1.0)]
    out = assemble(meter, parts, 2026, datetime(2026, 3, 2, tzinfo=SWE))
    january, february, march = out["months"][:3]
    assert january["used_kwh"] == 10.0 and january["bought_kwh"] == 4.0
    assert january["ev_kwh"] == 2.0 and january["spa_kwh"] == 0.0 and january["pump_kwh"] is None
    assert january["source"] == "measured" and january["hot_water_kwh"] is None
    assert february["used_kwh"] is None and february["ev_kwh"] is None and february["source"] is None
    assert march["used_kwh"] == 0.0 and march["bought_kwh"] is None
    assert out["used_kwh"] == 10.0 and out["parts"]["spa_kwh"] == 0.0 and out["parts"]["pump_kwh"] is None


def test_vintern_visar_saknade_manader_som_null():
    monthly = {(2025, 11): 100.0, (2025, 12): 110.0, (2026, 1): 120.0}
    rows = winters(monthly, 2026)
    assert rows[0]["label"] == "2025/26"
    assert [item["used_kwh"] for item in rows[0]["months"]] == [100.0, 110.0, 120.0, None, None]


def _minute(month, price, ev=0, pump=0, other=0, hot=None, used=1000, bought=1000, sensor=True, dt=3600):
    return {"month": month, "dt": dt, "used_w": used, "bought_w": bought, "price": price, "sensor": sensor,
            "ev": ev, "pump": pump, "spa": 0, "other": other, "hot_water": hot}


def test_varmvatten_tas_ur_ovrigt_och_pris_noll_ar_en_kostnad():
    assert split_hot_water(1000, None) == (1000, None)
    assert split_hot_water(1000, 400) == (600, 400)
    assert split_hot_water(100, 400) == (0, 400)
    assert grid_fraction(1000, 2500) == 1.0
    out = value_samples([_minute((2026, 1), 0, other=1000, hot=400)])
    assert out[(2026, 1)]["other"] == {"kwh": 0.6, "bought_kwh": 0.6, "cost_kr": 0.0}
    assert out[(2026, 1)]["hot_water"]["kwh"] == 0.4
    assert "hot_water" not in value_samples([_minute((2026, 1), 1, other=1000, hot=None)])[(2026, 1)]


def test_elbilen_kostar_sin_billiga_timme_och_pumpen_sin_dyra():
    samples = [
        _minute((2026, 1), 0.5, ev=1000, other=None),
        _minute((2026, 1), 3, pump=1000, other=None),
    ]
    out = value_samples(samples)[(2026, 1)]
    assert out["ev"] == {"kwh": 1.0, "bought_kwh": 1.0, "cost_kr": 0.5}
    assert out["pump"] == {"kwh": 1.0, "bought_kwh": 1.0, "cost_kr": 3.0}


def test_saknat_pris_lamnar_kostnaden_tom_men_visar_kopt_el():
    out = value_samples([
        _minute((2026, 1), 1, ev=1000),
        _minute((2026, 1), None, ev=1000),
    ])[(2026, 1)]["ev"]
    assert out["kwh"] == 2.0 and out["bought_kwh"] == 2.0 and out["cost_kr"] is None


def test_lucka_i_loggen_gor_inte_kostnaden_for_lag():
    out = value_samples([
        _minute((2026, 1), 1, ev=1000, sensor=True),
        _minute((2026, 1), None, ev=1000, sensor=False),
    ])[(2026, 1)]["ev"]
    assert out["kwh"] == 2.0 and out["bought_kwh"] is None and out["cost_kr"] is None


def test_solel_hela_minuten_kostar_inget_aven_utan_pris():
    out = value_samples([_minute((2026, 1), None, ev=1000, bought=0)])[(2026, 1)]["ev"]
    assert out == {"kwh": 1.0, "bought_kwh": 0.0, "cost_kr": 0.0}


def test_kostnadsfragan_tar_med_varmvatten_och_alla_delar():
    import year_use
    sql = year_use._valued_sql()
    for expr in ("ev_w", "pump_w", "spa_w", "other_w", "hot_w"):
        assert expr in sql
    assert "hot_water_power_w" in sql and "unexplained_w" in sql
    # En aggregeringspass över joinen, inte en per del (UNION ALL x5 var långsamt).
    assert "UNION ALL" not in sql and sql.count("GROUP BY 1") == 2


def test_aret_summerar_kostnad_och_tar_bort_varmvatten_fran_ovrigt():
    meter = [(datetime(2026, 1, 1, tzinfo=SWE), 10.0, 4.0), (datetime(2026, 2, 1, tzinfo=SWE), 5.0, 5.0)]
    parts = [
        (datetime(2026, 1, 1, tzinfo=SWE), 2.0, None, 0.0, 1.0),
        (datetime(2026, 2, 1, tzinfo=SWE), 1.0, None, 0.0, 1.0),
    ]
    valued = {
        (2026, 1): {
            "ev": {"kwh": 2.0, "bought_kwh": 1.0, "cost_kr": 0.5},
            "other": {"kwh": 0.6, "bought_kwh": 0.6, "cost_kr": 1.2},
            "hot_water": {"kwh": 0.4, "bought_kwh": 0.4, "cost_kr": 0.8},
        },
        (2026, 2): {
            "ev": {"kwh": 1.0, "bought_kwh": 1.0, "cost_kr": None},
            "other": {"kwh": 1.0, "bought_kwh": 1.0, "cost_kr": 2.0},
        },
    }
    out = assemble(meter, parts, 2026, datetime(2026, 3, 2, tzinfo=SWE), valued=valued)
    january = out["months"][0]
    assert january["other_kwh"] == 0.6 and january["hot_water_kwh"] == 0.4
    assert january["costs"]["ev"]["cost_kr"] == 0.5
    assert out["months"][1]["other_kwh"] == 1.0 and out["months"][1]["hot_water_kwh"] is None
    assert out["parts"]["other_kwh"] == 1.6 and out["parts"]["hot_water_kwh"] == 0.4
    assert out["parts"]["costs"]["ev"]["cost_kr"] is None
    assert out["parts"]["costs"]["hot_water"]["cost_kr"] == 0.8
    assert finish_part(0, 0, 0, 0, 0, False) is None
_HEAD = "manad;anvant_kwh;kopt_kwh;elbil_kwh;varmepump_kwh;varmvatten_kwh;spabad_kwh;ovrigt_kwh"


def test_csv_med_semikolon_decimalkomma_och_tom_cell_ar_inte_noll():
    rows, errors = parse_history_csv("\ufeff" + _HEAD + "\n2024-01;1 820,5;1 640;210;;140;0;\n")
    assert errors == []
    assert rows == [{"manad": "2024-01", "anvant_kwh": 1820.5, "kopt_kwh": 1640.0, "elbil_kwh": 210.0,
                     "varmvatten_kwh": 140.0, "spabad_kwh": 0.0}]
    short, short_errors = parse_history_csv("manad;anvant_kwh;kopt_kwh\n2023-12;10;9\n")
    assert short_errors == [] and short == [{"manad": "2023-12", "anvant_kwh": 10.0, "kopt_kwh": 9.0}]


def test_csv_rubrikerna_avgor_ordningen_och_sista_dubbletten_galler():
    text = "Köpt_kWh\tMånad\tanvant_kwh\n8\t2024-03\t10\n9\t2024-03\t11\n"
    rows, errors = parse_history_csv(text)
    assert rows == [{"manad": "2024-03", "anvant_kwh": 11.0, "kopt_kwh": 9.0}]
    assert "finns två gånger" in errors[0]


def test_csv_felaktiga_rader_tas_inte_med():
    text = _HEAD + "\n2024-13;1;1;;;;;\n2024-02;10;10;20;;;;\n2024-03;;;;;;\n"
    rows, errors = parse_history_csv(text)
    assert rows == []
    assert any("2024-13" in err for err in errors)
    assert any("mer än" in err for err in errors)
    assert any("minst ett tal" in err for err in errors)
    assert parse_history_csv("")[1] == ["Filen är tom"]
    assert "Saknar kolumn" in parse_history_csv("a;b\n1;2\n")[1][0]


def test_inskrivet_skriver_over_faltet_och_lamnar_resten():
    meter = [(datetime(2026, 1, 1, tzinfo=SWE), 10.0, 4.0)]
    parts = [(datetime(2026, 1, 1, tzinfo=SWE), 2.0, 3.0, None, 1.0)]
    history = [{"manad": "2026-01", "anvant_kwh": 12.5, "varmvatten_kwh": 1.5},
               {"manad": "2025-11", "anvant_kwh": 80}]
    out = assemble(meter, parts, 2026, datetime(2026, 3, 2, tzinfo=SWE), history)
    january = out["months"][0]
    assert january["used_kwh"] == 12.5 and january["bought_kwh"] == 4.0
    assert january["ev_kwh"] == 2.0 and january["pump_kwh"] == 3.0 and january["hot_water_kwh"] == 1.5
    assert january["source"] == "mixed"
    assert out["used_kwh"] == 12.5 and out["parts"]["hot_water_kwh"] == 1.5
    assert out["years"] == [2025, 2026]
    winter = out["winters"][0]["months"][0]
    assert winter["used_kwh"] == 80.0 and winter["source"] == "entered"


def test_prognos_per_forbrukare_kraver_tidigare_ar_och_blir_inte_noll():
    history = []
    for year, kwh in ((2025, 100), (2026, 200)):
        last = 7 if year == 2026 else 12
        for month in range(1, last + 1):
            history.append({"manad": f"{year}-{month:02d}", "anvant_kwh": kwh, "elbil_kwh": kwh / 2,
                            "varmepump_kwh": kwh / 4, "ovrigt_kwh": kwh / 4})
    history[-1]["anvant_kwh"] = 50
    history[-1]["elbil_kwh"] = 25
    history[-1]["varmepump_kwh"] = 12.5
    history[-1]["ovrigt_kwh"] = 12.5
    out = assemble([], [], 2026, datetime(2026, 7, 15, tzinfo=SWE), history)
    assert out["forecast"] == {"low": 2400.0, "high": 2400.0, "years": 1}
    assert out["part_forecasts"]["ev"]["low"] == 1200.0 and out["part_forecasts"]["ev"]["high"] == 1200.0
    assert out["part_forecasts"]["pump"]["low"] == 600.0
    assert out["part_forecasts"]["spa"] is None
    assert out["part_forecasts"]["hot_water"] is None
    none = assemble([], [], 2026, datetime(2026, 7, 15, tzinfo=SWE),
                    [{"manad": f"2026-{month:02d}", "anvant_kwh": 200, "elbil_kwh": 50} for month in range(1, 8)])
    assert none["part_forecasts"]["ev"] is None


def test_arskostnad_per_forbrukare_skalas_och_saknat_pris_lamnas_tomt():
    span = {"low": 2400.0, "high": 3000.0, "years": 2}
    assert cost_forecast(span, 1200.0, 600.0) == {"low": 1200.0, "high": 1500.0}
    assert cost_forecast(span, 1200.0, None) is None
    assert cost_forecast(None, 1200.0, 600.0) is None
    assert cost_forecast(span, 0, 600.0) is None
    history = [{"manad": f"2025-{month:02d}", "anvant_kwh": 100, "elbil_kwh": 40} for month in range(1, 13)]
    history += [{"manad": f"2026-{month:02d}", "anvant_kwh": 200, "elbil_kwh": 80} for month in range(1, 7)]
    history.append({"manad": "2026-07", "anvant_kwh": 50, "elbil_kwh": 20})
    meter = [(datetime(2026, month, 1, tzinfo=SWE), 200.0, 200.0) for month in range(1, 7)]
    meter.append((datetime(2026, 7, 1, tzinfo=SWE), 50.0, 50.0))
    parts = [(datetime(2026, month, 1, tzinfo=SWE), 80.0, None, None, None) for month in range(1, 7)]
    parts.append((datetime(2026, 7, 1, tzinfo=SWE), 20.0, None, None, None))
    valued = {(2026, month): {"ev": {"kwh": 80.0, "bought_kwh": 80.0, "cost_kr": 40.0}} for month in range(1, 7)}
    valued[(2026, 7)] = {"ev": {"kwh": 20.0, "bought_kwh": 20.0, "cost_kr": 10.0}}
    out = assemble(meter, parts, 2026, datetime(2026, 7, 15, tzinfo=SWE), history, valued)
    ev = out["part_forecasts"]["ev"]
    assert ev["low"] == 960.0
    # 6*40 + 10 = 250 kr hittills, 500 kWh hittills, prognos 960 kWh -> 480 kr
    assert ev["cost_low"] == 480.0 and ev["cost_high"] == 480.0
    valued[(2026, 7)] = {"ev": {"kwh": 20.0, "bought_kwh": 20.0, "cost_kr": None}}
    missing = assemble(meter, parts, 2026, datetime(2026, 7, 15, tzinfo=SWE), history, valued)
    assert missing["part_forecasts"]["ev"]["low"] == 960.0
    assert "cost_low" not in missing["part_forecasts"]["ev"]


def test_varmvatten_tidigare_ar_tas_ur_ovrigt_innan_prognosen():
    parts = []
    hot_rows = []
    for year in (2025, 2026):
        last = 7 if year == 2026 else 12
        for month in range(1, last + 1):
            stamp = datetime(year, month, 1, tzinfo=SWE)
            parts.append((stamp, None, None, None, 100.0))
            hot_rows.append((stamp, 20.0))
    out = assemble([], parts, 2026, datetime(2026, 7, 15, tzinfo=SWE), hot_rows=hot_rows)
    assert out["months"][0]["other_kwh"] == 80.0 and out["months"][0]["hot_water_kwh"] == 20.0
    assert out["part_forecasts"]["other"]["low"] == 960.0
    assert out["part_forecasts"]["hot_water"]["low"] == 240.0
    raw = assemble([], parts, 2026, datetime(2026, 7, 15, tzinfo=SWE))
    assert raw["part_forecasts"]["other"]["low"] == 1200.0
    assert raw["part_forecasts"]["hot_water"] is None


def test_inskrivet_tidigare_ar_bar_prognosen_och_noll_ar_ett_tal():
    history = [{"manad": f"2025-{month:02d}", "anvant_kwh": 100} for month in range(1, 13)]
    history += [{"manad": f"2026-{month:02d}", "anvant_kwh": 200} for month in range(1, 7)]
    history.append({"manad": "2026-07", "kopt_kwh": 0, "anvant_kwh": 50, "spabad_kwh": 0})
    out = assemble([], [], 2026, datetime(2026, 7, 15, tzinfo=SWE), history)
    assert out["forecast"] == {"low": 2400.0, "high": 2400.0, "years": 1}
    july = out["months"][6]
    assert july["bought_kwh"] == 0.0 and july["spa_kwh"] == 0.0 and july["source"] == "entered"
    assert out["months"][7]["source"] is None
    assert out["used_kwh"] == 1250.0


def test_inskrivet_och_kostnad_tillsammans():
    """En inskriven månad har ingen kostnad: årets kostnad blir tom i stället för för låg. Inskrivet varmvatten går före mätt."""
    meter = [(datetime(2026, 2, 1, tzinfo=SWE), 10.0, 5.0)]
    parts = [(datetime(2026, 2, 1, tzinfo=SWE), 2.0, None, 0.0, 1.0)]
    valued = {(2026, 2): {"ev": {"kwh": 2.0, "bought_kwh": 1.0, "cost_kr": 0.5},
                          "other": {"kwh": 0.6, "bought_kwh": 0.6, "cost_kr": 1.2},
                          "hot_water": {"kwh": 0.4, "bought_kwh": 0.4, "cost_kr": 0.8}}}
    history = [{"manad": "2026-01", "anvant_kwh": 50, "elbil_kwh": 10}, {"manad": "2026-02", "varmvatten_kwh": 0.5}]
    out = assemble(meter, parts, 2026, datetime(2026, 3, 2, tzinfo=SWE), history, valued)
    january, february = out["months"][0], out["months"][1]
    assert january["source"] == "entered" and january["costs"] == {}
    assert february["source"] == "mixed" and february["hot_water_kwh"] == 0.5 and february["other_kwh"] == 0.6
    assert february["costs"]["ev"]["cost_kr"] == 0.5
    assert out["parts"]["costs"]["ev"]["cost_kr"] is None                     # januari har elbilsenergi men ingen kostnad
    assert out["parts"]["costs"]["other"]["cost_kr"] == 1.2


def test_cache_splittrar_avslutade_manader_fran_innevarande():
    """Varv 14: historiska månader cachas långt, innevarande kort; dagen efter
    månadsskiftet (för lead-dt) filtreras bort ur historiken."""
    import year_use
    year_use._clear_cache()
    calls = []
    split = datetime(2026, 12, 1, tzinfo=SWE)

    def fetch(start, end):
        calls.append((start, end))
        if start < split:      # historiskt fönster går en dag in i december
            return [(datetime(2026, 11, 1, tzinfo=SWE), 10.0, 4.0),
                    (datetime(2026, 12, 1, tzinfo=SWE), 1.0, 1.0)]
        return [(datetime(2026, 12, 1, tzinfo=SWE), 2.0, 1.0)]

    conn = object()
    args = (conn, "meter", "sql", datetime(2026, 1, 1, tzinfo=SWE),
            datetime(2026, 12, 17, tzinfo=SWE), split, fetch)
    rows = year_use._fetch_split(*args)
    assert [row[1] for row in rows] == [10.0, 2.0]
    assert calls[0][1] == datetime(2026, 12, 2, tzinfo=SWE)   # +1 dag för dt vid skiftet
    assert year_use._fetch_split(*args) == rows and len(calls) == 2   # cacheträff, ingen ny fråga
    year_use._clear_cache()


def test_cache_sparar_inte_fel_och_valued_begransar_sensor_log():
    import year_use
    year_use._clear_cache()
    attempts = []

    def flaky():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("db nere")
        return ["ok"]

    conn = object()
    try:
        year_use._cached(conn, "meter", "sql", None, None, 60, flaky)
        raise AssertionError("skulle ha kastat")
    except RuntimeError:
        pass
    assert year_use._cached(conn, "meter", "sql", None, None, 60, flaky) == ["ok"]
    year_use._clear_cache()
    sql = year_use._valued_sql()
    assert "min(timestamp)) FROM lb" in sql and "price::float8" in sql


def test_forvarmning_fraschar_vid_halva_ttl_och_behaller_gammal_vid_fel():
    """Varv 15: warm() ska fräscha historikcachen innan 6 h-TTL:en går ut
    framför en besökare, men aldrig kasta bort giltig cache vid DB-fel.
    Besökarvägen (warm=False) rör inte cachen före TTL-utgång."""
    import time

    import year_use
    year_use._clear_cache()
    conn = object()
    calls = []

    def fetch(value):
        def _fetch():
            calls.append(value)
            return [value]
        return _fetch

    def backdate(seconds):
        for key, (_ts, value) in list(year_use._CACHE.items()):
            year_use._CACHE[key] = (time.monotonic() - seconds, value)

    ttl = year_use._HIST_TTL
    assert year_use._cached(conn, "meter", "sql", None, None, ttl, fetch("a"), warm=True) == ["a"]
    backdate(ttl / 4)            # ung cache: förvärmning hämtar inte om
    assert year_use._cached(conn, "meter", "sql", None, None, ttl, fetch("b"), warm=True) == ["a"]
    backdate(ttl * 3 / 4)        # äldre än halva TTL: besökare får träff, warm fräschar
    assert year_use._cached(conn, "meter", "sql", None, None, ttl, fetch("b")) == ["a"]
    assert year_use._cached(conn, "meter", "sql", None, None, ttl, fetch("b"), warm=True) == ["b"]
    backdate(ttl * 3 / 4)        # DB-fel under förvärmning: gammal träff står kvar

    def broken():
        raise RuntimeError("db nere")

    assert year_use._cached(conn, "meter", "sql", None, None, ttl, broken, warm=True) == ["b"]
    year_use._clear_cache()


def test_warm_laddar_innevarande_ar_med_warm_flagga(monkeypatch):
    import year_use
    seen = {}
    monkeypatch.setattr(year_use, "load",
                        lambda conn, year, now=None, history=None, warm=False:
                        seen.update(year=year, warm=warm) or {"ok": True})
    assert year_use.warm(object()) == {"ok": True}
    assert seen == {"year": None, "warm": True}
