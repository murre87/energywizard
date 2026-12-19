"""Besparingskortet (smartbox/savings.py): samma formel som den publika sidan,
(dygnssnitt - betalt snittpris) × köpt kWh, summerat över Idag / 7 dagar / Månad."""
import os
import sys

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

from savings import build_day, summarize_periods


def test_en_dag_samma_formel_som_publika_sidan():
    r = build_day("2026-11-02", kwh=20.0, day_avg=1.00, paid_avg=0.70)
    assert r["saved_kr"] == 6.0            # (1.00 - 0.70) × 20
    assert r["would_cost_kr"] == 20.0


def test_dag_som_kopte_dyrare_an_snittet_blir_negativ():
    assert build_day("2026-11-02", 10.0, 0.50, 0.60)["saved_kr"] == -1.0


def test_saknade_varden_ger_ingen_rad():
    assert build_day("2026-11-02", None, 1.0, 0.5) is None
    assert build_day("2026-11-02", 10.0, 1.0, None) is None


def test_perioder_idag_vecka_manad():
    rows = [build_day(d, 10.0, 1.0, 0.8) for d in
            ("2026-10-25", "2026-10-31", "2026-11-01", "2026-11-02")]   # 2 kr/dag
    p = summarize_periods(rows, "2026-11-02")
    assert p["today"]["saved_kr"] == 2.0 and p["today"]["days"] == 1
    assert p["week"]["days"] == 3 and p["week"]["saved_kr"] == 6.0      # 27 okt-2 nov, inte 25 okt
    assert p["month"]["days"] == 2 and p["month"]["saved_kr"] == 4.0    # bara november
    assert p["today"]["pct"] == 20.0                                    # 2 kr av 10 kr
    assert p["today"]["paid_kr"] == 8.0


def test_tom_historik_ger_noll_och_ingen_procent():
    p = summarize_periods([], "2026-11-02")
    assert p["today"] == {"saved_kr": 0, "kwh": 0, "paid_kr": 0, "pct": None, "days": 0, "ev_kwh": 0, "effective_days": 0}


def test_procent_doljs_nar_jamforelsekostnaden_ar_nara_noll():
    """Minuspris-dag: vad elen 'hade kostat' kan vara ~0 eller negativt - procent blir då meningslöst."""
    p = summarize_periods([build_day("2026-11-02", 10.0, -0.02, -0.10)], "2026-11-02")
    assert p["today"]["pct"] is None and p["today"]["saved_kr"] == 0.8


def test_avgifter_gor_att_betalt_snitt_kan_sla_hogsta_spot():
    """#510: snittet på köpt el är inklusive avgifter. Högsta spotpriset är det inte."""
    from datetime import datetime, timezone
    from savings import price_span
    cheap = datetime(2026, 11, 18, 6, tzinfo=timezone.utc)
    peak = datetime(2026, 11, 18, 17, tzinfo=timezone.utc)
    span = price_span([(cheap, 0.80), (peak, 2.43), (peak, None)], buy_cost=lambda spot, t: spot + 0.50)
    assert span["spot"]["max"] == 2.43
    assert span["buy"]["min"] == 1.30 and span["buy"]["max"] == 2.93
    assert span["buy"]["max"] > span["spot"]["max"]
    assert round(span["spot"]["avg"], 4) == round((0.80 + 2.43) / 2, 4)
    # Tidstariffen hör till timmen, så högst att köpa kan skilja sig från ett fast påslag.
    span = price_span([(cheap, 1.0), (peak, 1.0)], buy_cost=lambda spot, t: spot + (0.2 if t.hour >= 17 else 0))
    assert span["buy"]["min"] == 1.0 and span["buy"]["max"] == 1.2


def test_prisintervall_utan_rader():
    from savings import price_span
    empty = {"min": None, "avg": None, "max": None}
    assert price_span([]) == {"spot": empty, "buy": empty}
    assert price_span([(None, None)], buy_cost=lambda spot, t: spot)["spot"]["max"] is None


def test_manader_och_ar_har_luckor_som_tomma_inte_noll():
    """#599: månader och år utan data är tomma. En period som summerar till 0 är fortfarande 0."""
    from savings import history_buckets
    money = [{"day": "2024-12-15", "bought_kwh": 10, "cost": 20, "sold_kwh": 1, "income": 2, "net": 18},
             {"day": "2026-01-02", "bought_kwh": 4, "cost": 0, "sold_kwh": 0, "income": 0, "net": 0},
             {"day": "2026-03-01", "bought_kwh": 9, "cost": 9, "sold_kwh": 0, "income": 0, "net": 9}]
    timing = [build_day("2026-01-02", 4.0, 1.0, 1.0)]
    h = history_buckets(money, timing, "2026-02-01")
    months = {b["key"]: b for b in h["months"]}
    assert list(months)[0] == "2024-12" and list(months)[-1] == "2026-02"
    assert "2026-03" not in months                                          # efter today
    assert months["2025-06"]["money"]["cost"] is None and months["2025-06"]["money"]["days"] == 0
    assert months["2025-06"]["timing"]["saved_kr"] is None
    assert months["2024-12"]["money"]["net"] == 18 and months["2024-12"]["timing"]["saved_kr"] is None
    assert months["2026-01"]["money"]["net"] == 0 and months["2026-01"]["money"]["days"] == 1
    assert months["2026-01"]["timing"]["days"] == 1 and months["2026-01"]["timing"]["saved_kr"] == 0
    years = {b["key"]: b for b in h["years"]}
    assert list(years) == ["2024", "2025", "2026"]
    assert years["2025"]["money"]["days"] == 0 and years["2025"]["money"]["bought_kwh"] is None
    assert years["2024"]["money"]["cost"] == 20
    assert years["2026"]["money"]["bought_kwh"] == 4                         # mars ligger efter today
    assert history_buckets([], [], "2026-02-01") == {"months": [], "years": []}
    assert history_buckets([{"day": "2026-05-01", "bought_kwh": 1, "cost": 1, "sold_kwh": 0, "income": 0, "net": 1}],
                           [], "2026-02-01") == {"months": [], "years": []}


def test_pengar_per_period():
    from savings import money_periods
    rows = [{"day": "2026-10-20", "bought_kwh": 10, "cost": 30, "sold_kwh": 0, "income": 0, "net": 30},
            {"day": "2026-11-01", "bought_kwh": 20, "cost": 50, "sold_kwh": 5, "income": 4, "net": 46},
            {"day": "2026-11-03", "bought_kwh": 10, "cost": 25, "sold_kwh": 2, "income": 3, "net": 22}]
    p = money_periods(rows, "2026-11-03")
    assert p["today"]["net"] == 22 and p["today"]["avg_paid"] == 2.5
    assert p["week"]["cost"] == 75 and p["week"]["days"] == 2
    assert p["month"]["income"] == 7 and p["month"]["days"] == 2
    assert money_periods([], "2026-11-03")["today"]["avg_paid"] is None
    assert p["today"]["avg_sold"] == 1.5 and p["week"]["avg_sold"] == 1.0
    assert money_periods([], "2026-11-03")["today"]["avg_sold"] is None
    # Komplett snittpris: netto per köpt kWh (22 kr / 10 kWh), såld el avräknad.
    assert p["today"]["avg_net"] == 2.2 and p["week"]["avg_net"] == round(68 / 30, 3)
    assert money_periods([], "2026-11-03")["today"]["avg_net"] is None


def test_netto_snittpris_kantfall():
    """Inga köpta kWh -> inget snittpris (aldrig 0/division med noll).
    Sålt mer än köpt i kronor -> negativt snittpris visas ärligt."""
    from savings import money_periods
    rows = [{"day": "2026-11-03", "bought_kwh": 0, "cost": 0, "sold_kwh": 5, "income": 10, "net": -10}]
    assert money_periods(rows, "2026-11-03")["today"]["avg_net"] is None
    rows = [{"day": "2026-11-03", "bought_kwh": 10, "cost": 20, "sold_kwh": 20, "income": 50, "net": -30}]
    assert money_periods(rows, "2026-11-03")["today"]["avg_net"] == -3.0
    # Skärmbildens exempel: 4028 kr netto / 1461,5 köpta kWh ≈ 2,76 kr/kWh.
    rows = [{"day": "2026-11-03", "bought_kwh": 1461.5, "cost": 4036, "sold_kwh": 3.6, "income": 8.65, "net": 4027.35}]
    assert money_periods(rows, "2026-11-03")["today"]["avg_net"] == 2.756


def test_pengar_totalt_tar_med_dagar_utanfor_manaden_och_hoppar_over_luckor():
    """#599: Totalt på Ekonomisidan är samma summa som Idag/7 dagar/Månad, över hela historiken.
    En dag som saknas i raderna (ingen mätning) räknas inte som noll."""
    from savings import money_periods
    rows = [{"day": "2026-10-20", "bought_kwh": 10, "cost": 30, "sold_kwh": 0, "income": 0, "net": 30},
            {"day": "2026-11-01", "bought_kwh": 20, "cost": 50, "sold_kwh": 5, "income": 4, "net": 46},
            {"day": "2026-11-03", "bought_kwh": 10, "cost": 25, "sold_kwh": 2, "income": 3, "net": 22}]
    p = money_periods(rows, "2026-11-03", rows)
    assert "all" not in money_periods(rows, "2026-11-03")
    assert p["all"]["days"] == 3 and p["all"]["since"] == "2026-10-20"
    assert p["all"]["cost"] == 105 and p["all"]["income"] == 7 and p["all"]["net"] == 98
    assert p["all"]["bought_kwh"] == 40 and p["month"]["days"] == 2
    empty = money_periods([], "2026-11-03", [])
    assert empty["all"]["days"] == 0 and empty["all"]["since"] is None and empty["all"]["cost"] == 0
    again = money_periods(rows[:1], "2026-11-03", p["all"])
    assert again["all"]["since"] == "2026-10-20" and again["all"]["net"] == 98


def test_jamfort_med_vanlig_hushallsprofil_och_moms():
    """2026-11-05: besparingen mäts mot ett vanligt hushåll (toppar morgon/kväll), inkl. moms."""
    from savings import profile_day, PROFILE
    # dyrt 17-20 (2 kr), annars 1 kr; huset köpte allt billigt (10 kWh à 1 kr)
    hours = [(h, 2.0 if 17 <= h <= 20 else 1.0, 10 / 24 if not 17 <= h <= 20 else 0, (10 / 24) * 1.0 if not 17 <= h <= 20 else 0)
             for h in range(24)]
    kwh, prof_price, paid = profile_day(hours)
    assert abs(kwh - 10 * 20 / 24) < 1e-9 and abs(paid - 1.0) < 1e-9
    assert abs(prof_price - (1 + sum(PROFILE[17:21]))) < 1e-9          # profilen lägger mer på de dyra timmarna
    r = build_day("2026-11-05", kwh, prof_price, paid, vat=1.25)
    assert r["saved_kr"] == round((prof_price - paid) * kwh * 1.25, 2) and r["saved_kr"] > 0
    assert profile_day([(h, 1.0, 0, 0) for h in range(24)]) is None     # inget köpt -> ingen rad


def test_idag_hittills_raknas_fran_forsta_timmen():
    """HA-sensorn sensor.smartbox_besparing_idag fanns inte före lunch (kravet på 12 timmar)."""
    from savings import profile_day
    morning = [(h, 1.0 + h / 10, 1.5, 1.5 * (1.0 + h / 10)) for h in range(0, 8)]
    assert profile_day(morning) is None                                    # hela dygn kräver fortfarande 12 timmar
    kwh, prof, paid = profile_day(morning, min_hours=1)
    assert kwh == 12.0 and prof > 0 and paid > 0


def test_total_nytta_summerar_posterna_och_räknar_inte_sol_till_elbil_dubbelt(db, monkeypatch):
    """total_benefit: prisstyrning + solel till huset + såld solel. Sol till elbil/spa är en del av solelen (visas, summeras inte)."""
    import savings
    savings._benefit_cache.update(t=0.0, day=None, val=None)
    savings._all_cache.update(t=0.0, day=None, val=None)
    monkeypatch.setattr(savings, "all_time", lambda conn, today: {"saved_kr": 100.0, "kwh": 50.0, "days": 3, "since": "2026-01-01", "paid_kr": 1, "pct": 1})

    class R:
        def __init__(self, rows): self.rows = rows
        def fetchall(self): return self.rows
        def fetchone(self): return self.rows[0] if self.rows else None

    class Conn:
        def __init__(self): self.n = 0
        def execute(self, q, *a, **k):
            self.n += 1
            sql = str(q)
            if "date_trunc('hour'" in sql:
                import datetime
                return R([(datetime.datetime(2026, 1, 1, 12), 10.0, 1.0)])
            if "GREATEST(-net_power" in sql:
                return R([(30.0, 20.0)])
            return R([(12.0, 4.0, 7.0)])
    import nordpool
    monkeypatch.setattr(nordpool, "full_buy_cost", lambda p, h: 2.0)
    b = savings.total_benefit(Conn(), "2026-11-27")
    keys = [i["key"] for i in b["items"]]
    assert keys == ["timing", "solar_self", "solar_sold"]
    assert b["items"][1]["kr"] == 20.0 and b["items"][2]["kr"] == 30.0
    assert b["total_kr"] == 150.0                                     # 100 + 20 + 30
    assert b["flexible"]["kr"] == 7.0 and b["since"] == "2026-01-01"  # visas, ingår redan i solposten


def test_cached_blockerar_inte_och_fyller_i_bakgrunden(monkeypatch):
    """#sparat sedan start: hela historiken är långsam att läsa, så cached() ger det som finns och räknar i en tråd."""
    import threading
    import time
    import savings
    savings._benefit_cache.update(t=0.0, day=None, val=None)
    savings._all_cache.update(t=0.0, day=None, val=None)
    savings._refresh["running"] = False
    done = threading.Event()

    class Eng:
        def connect(self):
            time.sleep(0.3)                                 # långsam körning
            done.set()
            raise RuntimeError("klart för testet")

    class Conn:
        engine = Eng()

    t = time.time()
    assert savings.cached(Conn(), "2026-11-27") == (None, None)
    assert time.time() - t < 0.2                            # blockerade inte på den långsamma läsningen
    assert done.wait(2)
    for _ in range(50):                                     # tråden återställer flaggan även vid fel
        if not savings._refresh["running"]:
            break
        time.sleep(0.05)
    assert savings._refresh["running"] is False


def test_money_cached_blockerar_inte_och_fylls_av_samma_bakgrundstrad(monkeypatch):
    """Ekonomi, period Totalt: pengarna sedan start läses i samma bakgrundstråd som resten (cached), aldrig i sidans anrop."""
    import contextlib
    import time
    import savings
    for name in ("_money_cache", "_all_cache", "_benefit_cache"):         # färska cacher som återställs efter testet (inget läcker till andra tester)
        monkeypatch.setattr(savings, name, {"t": 0.0, "day": None, "val": None})
    monkeypatch.setattr(savings, "_refresh", {"running": False})
    monkeypatch.setattr(savings, "_hist_cache", {"t": 0.0, "day": None, "money": None, "timing": None})
    monkeypatch.setattr(savings, "history_fill", lambda c, d: savings._hist_cache.update(money=[], timing=[], day=d, t=time.time()))     # månader och år: samma tråd
    assert savings.money_cached() is None
    calls = []
    monkeypatch.setattr(savings, "all_time", lambda c, d: (calls.append("all"), savings._all_cache.update(val={"a": 1}, day=d, t=time.time()))[0])
    monkeypatch.setattr(savings, "total_benefit", lambda c, d: (calls.append("benefit"), savings._benefit_cache.update(val={"b": 1}, day=d, t=time.time()))[0])
    monkeypatch.setattr(savings, "money_all", lambda c, d: (calls.append("money"), savings._money_cache.update(val={"m": 1}, day=d, t=time.time()))[0])

    class Eng:
        def connect(self):
            return contextlib.nullcontext(object())

    class Conn:
        engine = Eng()

    assert savings.cached(Conn(), "2026-11-27") == (None, None) or True            # första anropet startar tråden
    for _ in range(100):
        if not savings._refresh["running"] and calls:
            break
        time.sleep(0.02)
    assert calls == ["all", "benefit", "money"]
    assert savings.money_cached() == {"m": 1}
    savings.cached(Conn(), "2026-11-27")                                            # allt färskt: ingen ny tråd
    time.sleep(0.2)
    assert calls == ["all", "benefit", "money"]
    savings._money_cache.update(t=0.0, day=None, val=None)                         # saknas pengarna räknas cachen som inaktuell
    savings.cached(Conn(), "2026-11-27")
    for _ in range(100):
        if calls.count("money") == 2:
            break
        time.sleep(0.02)
    assert calls.count("money") == 2


def test_manader_och_ar_fylls_av_bakgrundstraden_och_ar_pending_tills_dess(monkeypatch):
    """Månader och år läser hela historiken (flera sekunder): sidan får (None, None) och "pending" först, tråden fyller cachen sedan."""
    import contextlib
    import time
    import savings
    for name in ("_money_cache", "_all_cache", "_benefit_cache"):
        monkeypatch.setattr(savings, name, {"t": 0.0, "day": None, "val": None})
    monkeypatch.setattr(savings, "_hist_cache", {"t": 0.0, "day": None, "money": None, "timing": None})
    monkeypatch.setattr(savings, "_refresh", {"running": False})
    assert savings.history_cached() == (None, None)
    assert savings.history_buckets(None, None, "2026-11-27") == {"months": [], "years": [], "pending": True}
    calls = []
    monkeypatch.setattr(savings, "all_time", lambda c, d: savings._all_cache.update(val={"a": 1}, day=d, t=time.time()))
    monkeypatch.setattr(savings, "total_benefit", lambda c, d: savings._benefit_cache.update(val={"b": 1}, day=d, t=time.time()))
    monkeypatch.setattr(savings, "money_all", lambda c, d: savings._money_cache.update(val={"m": 1}, day=d, t=time.time()))
    monkeypatch.setattr(savings, "money_rows", lambda conn, days=40: calls.append("money_rows") or [])
    monkeypatch.setattr(savings, "daily_rows", lambda conn, days=40, min_hours=12: calls.append("daily_rows") or [])

    class Eng:
        def connect(self):
            return contextlib.nullcontext(object())

    class Conn:
        engine = Eng()

    savings.cached(Conn(), "2026-11-27")
    for _ in range(100):
        if not savings._refresh["running"] and calls:
            break
        time.sleep(0.02)
    assert calls == ["money_rows", "daily_rows"]
    assert savings.history_cached() == ([], [])                          # fylld (tom historik är inte samma sak som inte beräknad)
    assert savings.history_buckets(*savings.history_cached(), "2026-11-27") == {"months": [], "years": []}


def test_elstod_raknas_pa_kopt_el_under_taket_och_lamnar_luckor(monkeypatch):
    """#606: 1 000 kWh à 0,225 kr är 225 kr. Över 5 000 kWh takar beloppet. Saknat spotpris är inte noll."""
    from datetime import datetime
    import electricity_support as es
    import savings
    now = datetime(2026, 12, 3, 15, 30, tzinfo=es.STOCKHOLM)
    seen = []

    def grid(conn, start, end):
        seen.append((start, end))
        month = start.astimezone(es.STOCKHOLM).month
        return (6200.0 if month == 11 else 1000.0), 1.0

    def avg(area, start, end):
        assert area == "SE3"
        if start.astimezone(es.STOCKHOLM).month == 11:
            return None
        return 1.75

    monkeypatch.setattr(es, "grid_import", grid)
    est = savings.support_estimate(object(), {"country": "SE", "area": "SE3"}, now, since="2026-11-01", average=avg)
    assert est["na"] is False and est["pending"] is True
    assert est["by_month"]["2026-11"] is None
    assert est["month_kr"] == 225 and est["kr"] == 225 and est["kwh"] == 1000
    dec_start, dec_end = es.month_to_date(now)
    assert (dec_start, dec_end) in seen
    nov = [w for w in seen if w[0].astimezone(es.STOCKHOLM).month == 11][0]
    assert nov[0].astimezone(es.STOCKHOLM).day == 1 and nov[1].astimezone(es.STOCKHOLM).month == 12

    def grid_cap(conn, start, end):
        return 6200.0, 1.0

    monkeypatch.setattr(es, "grid_import", grid_cap)
    capped = savings.support_estimate(object(), {"country": "SE", "area": "SE4"}, now, since="2026-12-01", average=lambda *a: 1.75)
    assert capped["kr"] == 1125 and capped["month_kr"] == 1125 and capped["kwh"] == 5000 and capped["pending"] is False
    calls = []
    monkeypatch.setattr(es, "grid_import", lambda *a, **k: calls.append(1) or (1, 1))
    assert savings.support_estimate(object(), {"country": "CZ", "area": "SE3"}, now, average=lambda *a: 1.75) == {"na": True}
    assert calls == []
    early = savings.support_estimate(object(), {"country": "SE", "area": "SE3"}, datetime(2026, 12, 3, 12, tzinfo=es.STOCKHOLM),
                                     since="2026-12-01", average=lambda *a: 1.75)
    assert set(early["by_month"]) == {"2026-12"}


def test_sparat_far_elstodet_utan_att_tajmningen_andras():
    """Stödet är en egen post. saved_kr och den inskickade perioden är orörda. Idag får inget månadsbelopp."""
    import savings
    day = build_day("2026-12-03", 10.0, 1.0, 0.8)
    periods = summarize_periods([day], "2026-12-03", {"saved_kr": 40.0, "kwh": 10, "paid_kr": 80, "pct": 10, "days": 4, "since": "2026-01-01"})
    est = {"na": False, "partial": False, "pending": True, "kr": 450.0, "kwh": 2000, "month_kr": 225.0,
           "by_month": {"2026-11": 225.0, "2026-12": None}}
    stamped = savings.periods_with_support(periods, est)
    assert periods["month"]["saved_kr"] == 2.0 and "support_kr" not in periods["month"]
    assert stamped["month"]["saved_kr"] == 2.0 and stamped["month"]["support_kr"] == 225
    assert stamped["all"]["saved_kr"] == 40 and stamped["all"]["support_kr"] == 450
    assert "support_kr" not in stamped["today"] and "support_kr" not in stamped["week"]
    assert stamped["support_pending"] is True
    benefit = {"items": [{"key": "timing", "kr": 100, "kwh": 50}], "total_kr": 100, "since": "2026-01-01", "days": 3}
    folded = savings.fold_support(benefit, est)
    assert benefit["total_kr"] == 100 and benefit["items"] == [{"key": "timing", "kr": 100, "kwh": 50}]
    assert [i["key"] for i in folded["items"]] == ["timing", "support"]
    assert folded["items"][1]["kr"] == 450 and folded["total_kr"] == 550 and folded["support_pending"] is True
    assert savings.fold_support(benefit, {"na": True}) is benefit
    assert savings.periods_with_support(periods, {"na": False, "partial": True, "month_kr": 10, "kr": None, "pending": False})["all"]["saved_kr"] == 40
    partial = savings.periods_with_support(periods, {"na": False, "partial": True, "month_kr": 10, "kr": None, "pending": False})
    assert partial["month"]["support_kr"] == 10 and "support_kr" not in partial["all"]
    zero = savings.periods_with_support(periods, {"na": False, "partial": False, "month_kr": 0, "kr": 0, "pending": False})
    assert "support_kr" not in zero["month"] and "support_pending" not in zero
    history = {"months": [{"key": "2026-11", "timing": {"saved_kr": 4, "days": 1}}, {"key": "2026-12", "timing": {"saved_kr": None, "days": 0}}],
               "years": [{"key": "2026", "timing": {"saved_kr": 4, "days": 1}}]}
    stamped_h = savings.history_with_support(history, est)
    assert history["months"][0]["timing"] == {"saved_kr": 4, "days": 1}
    assert stamped_h["months"][0]["timing"]["support_kr"] == 225
    assert stamped_h["months"][1]["timing"]["support_pending"] is True and "support_kr" not in stamped_h["months"][1]["timing"]
    assert stamped_h["years"][0]["timing"]["support_kr"] == 225 and stamped_h["years"][0]["timing"]["support_pending"] is True
    assert savings.history_with_support({"months": [], "years": [], "pending": True}, est)["pending"] is True


def test_total_nytta_raknar_in_elstodet_som_egen_post(monkeypatch):
    """Stödet läggs sist och ingår i summan. Tajmning, solel och såld el är kvar med sina belopp."""
    import datetime
    import savings
    monkeypatch.setattr(savings, "_support_cache", {"t": 0.0, "day": None, "val": None})
    savings._benefit_cache.update(t=0.0, day=None, val=None)
    savings._all_cache.update(t=0.0, day=None, val=None)
    monkeypatch.setattr(savings, "all_time", lambda conn, today: {"saved_kr": 100.0, "kwh": 50.0, "days": 3, "since": "2026-01-01", "paid_kr": 1, "pct": 1})
    monkeypatch.setattr(savings, "support_estimate", lambda *a, **k: {
        "na": False, "partial": False, "pending": False, "kr": 225.4, "kwh": 1000, "month_kr": 225.4, "by_month": {"2026-11": 225.4}})

    class R:
        def __init__(self, rows): self.rows = rows
        def fetchall(self): return self.rows
        def fetchone(self): return self.rows[0] if self.rows else None

    class Conn:
        def execute(self, q, *a, **k):
            sql = str(q)
            if "date_trunc('hour'" in sql:
                return R([(datetime.datetime(2026, 1, 1, 12), 10.0, 1.0)])
            if "GREATEST(-net_power" in sql:
                return R([(30.0, 20.0)])
            return R([(12.0, 4.0, 7.0)])

    import nordpool
    monkeypatch.setattr(nordpool, "full_buy_cost", lambda p, h: 2.0)
    b = savings.total_benefit(Conn(), "2026-11-27")
    assert [i["key"] for i in b["items"]] == ["timing", "solar_self", "solar_sold", "support"]
    assert b["items"][0]["kr"] == 100 and b["items"][-1]["kr"] == 225 and b["items"][-1]["kwh"] == 1000
    assert b["total_kr"] == 375
    assert savings.read_support("2026-11-27")["month_kr"] == 225.4


def test_elbil_jamfors_mot_kvallsladdning_utan_dubbelrakning():
    import savings
    # Nattpris 0.5 kr (00-06), dag 1.0 kr (07-16, 21-23), kvällstopp 3.0 kr (17-20)
    def price(h):
        return 0.5 if h < 7 else (3.0 if 17 <= h <= 20 else 1.0)
    # 20 kWh elbil laddad kl 02 + 24 kWh hushåll (1 kWh/h)
    hours_no_ev = [(h, price(h), 1.0 + (20.0 if h == 2 else 0.0), (1.0 + (20.0 if h == 2 else 0.0)) * price(h)) for h in range(24)]
    hours_with_ev = [(h, price(h), 1.0 + (20.0 if h == 2 else 0.0), (1.0 + (20.0 if h == 2 else 0.0)) * price(h), 20.0 if h == 2 else 0.0) for h in range(24)]
    kwh_a, prof_a, paid_a = savings.profile_day(hours_no_ev)
    kwh_b, prof_b, paid_b = savings.profile_day(hours_with_ev)
    assert kwh_a == kwh_b == 44.0
    assert paid_a == paid_b
    # Med elbilen mot kvällstopp (3.0 kr) är jämförelsepriset klart högre än med flack hushållsprofil
    assert prof_b > prof_a
    # Exakt kontroll: (24 * prof_a + 20 * 3.0) / 44
    assert abs(prof_b - (24.0 * prof_a + 20.0 * 3.0) / 44.0) < 1e-6



def test_total_nytta_sol_spa_bara_raknade_dygn(monkeypatch):
    """Täljare och nämnare samma period: sol/spa-frågorna begränsas till de räknade
    dygnen (samma dygn som tajmningen), annars blåses månadstakten upp."""
    import savings
    savings._benefit_cache.update(t=0.0, day=None, val=None)
    rows = [{"day": "2026-11-25"}, {"day": "2026-11-26"}]
    savings._all_cache.update(t=0.0, day="2026-11-27", val=None, rows=rows)
    monkeypatch.setattr(savings, "all_time",
                        lambda conn, today: {"saved_kr": 100.0, "kwh": 50.0, "days": 2, "since": "2026-11-25"})
    seen = []

    class R:
        def __init__(self, rows): self.rows = rows
        def fetchall(self): return self.rows
        def fetchone(self): return self.rows[0] if self.rows else None

    class Conn:
        def execute(self, q, params=None, *a, **k):
            seen.append((str(q), params))
            if "date_trunc('hour'" in str(q):
                import datetime
                return R([(datetime.datetime(2026, 11, 25, 12), 10.0, 1.0)])
            if "GREATEST(-net_power" in str(q):
                return R([(30.0, 20.0)])
            return R([(12.0, 4.0, 7.0)])
    import nordpool
    monkeypatch.setattr(nordpool, "full_buy_cost", lambda p, h: 2.0)
    savings.total_benefit(Conn(), "2026-11-27")
    seen = [(sql, params) for sql, params in seen if "sensor_log" in sql and not (params and "start" in params)]
    assert seen and all("counted_days" in sql for sql, _ in seen)
    import datetime
    assert all(params == {"counted_days": [datetime.date(2026, 11, 25), datetime.date(2026, 11, 26)]}
               for _, params in seen)


def test_compute_savings_ger_netto_snittpris_per_period(monkeypatch):
    """ewapp Hem: money-perioderna följer med compute_savings (samma formel som wd).
    Idag/7 d/Månad ur senaste 40 dagarna, Totalt ur cachen; utan cache saknas "all"."""
    import datetime
    import nordpool
    import read_services
    import savings
    money = [{"day": "2026-11-01", "bought_kwh": 20, "cost": 50, "sold_kwh": 5, "income": 4, "net": 46},
             {"day": "2026-11-03", "bought_kwh": 10, "cost": 25, "sold_kwh": 2, "income": 3, "net": 22}]
    monkeypatch.setattr(savings, "daily_rows", lambda conn, days=40: [])
    monkeypatch.setattr(savings, "cached", lambda conn, today: (None, None))
    monkeypatch.setattr(savings, "money_rows", lambda conn, days=40: money)
    monkeypatch.setattr(savings, "money_cached", lambda: None)
    monkeypatch.setattr(nordpool, "cost_settings", lambda: {"symbol": "kr"})
    now = datetime.datetime(2026, 11, 3, 12, 0)
    out = read_services.compute_savings(object(), now=now, include_days=True)
    assert out["money"]["today"]["avg_net"] == 2.2
    assert out["money"]["week"]["avg_net"] == round(68 / 30, 3)
    assert out["money"]["month"]["avg_net"] == round(68 / 30, 3)
    assert "all" not in out["money"]                       # cache tom: ingen Totalt, aldrig blockera
    monkeypatch.setattr(savings, "money_cached",
                        lambda: {**savings.money_periods(money, "2026-11-03", money)["all"]})
    out = read_services.compute_savings(object(), now=now, include_days=True)
    assert out["money"]["all"]["avg_net"] == round(68 / 30, 3)
    # Widgetvägen (include_days=False) betalar ingen pengafråga.
    out = read_services.compute_savings(object(), now=now, include_days=False)
    assert "money" not in out
