"""Batch 2 Data som förstörs/ljuger (buggjakt 2026-12-18, punkt 2, 19-21,
26-28 + medel: net_power-glitch, partiell prisdag).

Kärnan: gallrad äldre historik ska summera som ogallrad, gårdagens pris
ska aldrig loggas som dagens verkliga, tillfälliga fel/okänt elstöd ska
aldrig frysas som fakta, supportloggen ska skrubbas med husets ord,
telemetridokumentationen ska säga exakt vad som skickas, och ett
orimligt remote-plannerbeslut ska avvisas med lokalt fallback.
"""
import math
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _decision(**over):
    d = {
        "pump_mode": "CHEAP", "pump_target_temp": 21.0, "pump_run_water": True,
        "water_target_temp": 55.0, "spa_target": 38.0, "spa_eco": False,
        "spa_solar_boost_active": False, "solar_limit_pct": 100,
        "solar_order": None,
        "solar_info": {k: {"active": False, "min_w": 1000, "wants": False}
                       for k in ("ev", "hotwater", "house", "spa")},
        "ev": {"bil1": {"limit_a": 10, "panic": False, "set_phases": None}},
        "bil1_limit_a": 10, "bil1_panic": False, "bil1_set_phases": None,
        "electric_heat_targets": {},
        "log": ["rad"],
    }
    d.update(over)
    return d


# --- 2. Nedgallring förstör inte äldre historik ---------------------------

def test_gallrad_data_summerar_som_ogallrad():
    import row_weight
    start = datetime(2025, 1, 1, 0, 0, tzinfo=timezone.utc)
    # En rad efter perioden finns i verklig historik och ger sista raden
    # dess vikt; den räknas inte med i summan.
    minutes = [start + timedelta(minutes=i) for i in range(255)]
    power_w, price = 6000.0, 1.50
    full_kwh = sum(power_w * w
                   for w in row_weight.row_weights(minutes)[:240]) / 60000
    gallrad = [t for t in minutes if t.minute in (0, 15, 30, 45)]
    gallrad_kwh = sum(power_w * w
                      for w in row_weight.row_weights(gallrad)[:16]) / 60000
    # 4 timmar à 6 kW = 24 kWh.
    assert full_kwh == pytest.approx(24.0, abs=0.01)
    assert gallrad_kwh == pytest.approx(full_kwh, rel=0.01)
    assert gallrad_kwh * price == pytest.approx(full_kwh * price, rel=0.01)


def test_glapp_och_dod_givare_raknas_inte_som_forbrukning():
    import row_weight
    t0 = datetime(2026, 1, 1, 10, 7, tzinfo=timezone.utc)   # inte kvartstimme
    weights = row_weight.row_weights(
        [t0, t0 + timedelta(hours=3), t0 + timedelta(hours=3, minutes=1)])
    assert weights[0] == 1.0          # 3 timmars glapp räknas inte
    assert weights[1] == 1.0
    # Kvartstidsrad före långt glapp: tak 15 minuter, aldrig mer.
    q0 = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    assert row_weight.row_weights([q0, q0 + timedelta(hours=5)])[0] == 15.0
    # Normal minutlogg väger ~1 per rad.
    normal = [q0 + timedelta(minutes=i) for i in range(5)]
    assert row_weight.row_weights(normal) == [1.0] * 5


def test_pengar_sql_ar_tidsviktad_och_glitchskyddad():
    import savings
    assert "ew_w_min" in savings._HOURLY_SQL
    assert "abs(net_power)" in savings._HOURLY_SQL
    money_sql = str(savings._money_sql())
    assert "ew_w_min" in money_sql and "abs(net_power)" in money_sql


def test_gallrad_historik_i_riktig_databas(smartbox, db):
    """Samma pengar före/efter gallring, i riktig Postgres (CI)."""
    import os

    import psycopg
    from sqlalchemy import create_engine, text

    import savings
    params = dict(db.info.get_parameters(), password=os.environ["POSTGRES_PASSWORD"])
    engine = create_engine("postgresql+psycopg://",
                           creator=lambda: psycopg.connect(**params))
    start = (datetime.now(timezone.utc) - timedelta(hours=3)).replace(
        minute=0, second=0, microsecond=0)
    try:
        with engine.begin() as conn:
            conn.execute(text("TRUNCATE sensor_log"))
            conn.execute(
                text("INSERT INTO sensor_log (timestamp, price, net_power) "
                     "VALUES (:ts, 1.0, 6000)"),
                [{"ts": start + timedelta(minutes=i)} for i in range(120)])
            # Glitch: 9 MW en minut ska aldrig bli enorma kronor.
            conn.execute(
                text("INSERT INTO sensor_log (timestamp, price, net_power) "
                     "VALUES (:ts, 1.0, 9000000)"),
                {"ts": start + timedelta(minutes=121)})
        with engine.connect() as conn:
            before = savings.money_rows(conn, days=2)
        bought_before = sum(r["bought_kwh"] for r in before)
        assert bought_before == pytest.approx(12.0, abs=0.15)   # 2 h à 6 kW
        with engine.begin() as conn:      # gallra som logger.downsample_old_data
            conn.execute(text(
                "DELETE FROM sensor_log WHERE net_power <= 60000 "
                "AND EXTRACT(MINUTE FROM timestamp) NOT IN (0, 15, 30, 45)"))
        with engine.connect() as conn:
            after = savings.money_rows(conn, days=2)
        bought_after = sum(r["bought_kwh"] for r in after)
        assert bought_after == pytest.approx(bought_before, rel=0.02)
    finally:
        with engine.begin() as conn:
            conn.execute(text("TRUNCATE sensor_log"))
        engine.dispose()


# --- 19. Gårdagens pris loggas aldrig som dagens verkliga -----------------

def test_historik_markning_av_pris():
    import logger
    price, label = logger.history_price(1.23, "fallback:yesterday", "2026-12-17")
    assert price is None                       # aldrig dagens verkliga pris
    assert label == "fallback:yesterday:2026-12-17"
    assert logger.history_price(1.23, "actual", "2026-12-18") == (1.23, "actual")
    price, label = logger.history_price(1.23, "partial", "2026-12-18")
    assert price == 1.23 and label == "partial:2026-12-18"
    assert logger.history_price(1.23) == (1.23, None)   # äldre anrop oförändrat


def test_partiell_prisdag_tackning():
    import nordpool
    day = datetime(2026, 12, 18, tzinfo=timezone.utc)
    rows = [(day + timedelta(hours=h), day + timedelta(hours=h + 1), 1.0)
            for h in range(12)]
    assert nordpool.day_price_coverage(rows, day, day + timedelta(days=1)) == 0.5
    full = [(day + timedelta(minutes=15 * i), day + timedelta(minutes=15 * (i + 1)), 1.0)
            for i in range(96)]
    assert nordpool.day_price_coverage(full, day, day + timedelta(days=1)) == 1.0
    overlap = [(day, day + timedelta(hours=12), 1.0),
               (day + timedelta(hours=6), day + timedelta(hours=18), 1.0)]
    assert nordpool.day_price_coverage(
        overlap, day, day + timedelta(days=1)) == pytest.approx(0.75)


# --- 20/21. Elstöd och månadsrapport fryses aldrig fel --------------------

def test_elstod_beslut_per_manad():
    import monthly_report as mr
    se3 = {"country": "SE", "area": "SE3"}
    # Utanför förslaget: gäller inte, aldrig okänt för alltid.
    assert mr.support_decision("2026-09", se3, None, False) == (0.0, "na", None)
    assert mr.support_decision("2026-10", se3, None, False) == (0.0, "na", None)
    assert mr.support_decision("2026-11", {"country": "CZ", "area": "SE3"},
                               None, False) == (0.0, "na", None)
    # Efter kända perioden: okänt + preliminärt (omräkningsbart).
    kr, status, reason = mr.support_decision("2027-02", se3, None, False)
    assert kr is None and status == "unknown" and reason
    # Inom perioden utan uppskattning: väntande + preliminärt.
    kr, status, reason = mr.support_decision("2026-11", se3, None, True)
    assert kr is None and status == "pending" and reason
    # Inom perioden med uppskattning: egen post, komplett.
    assert mr.support_decision("2026-11", se3, 300.0, True) == (300.0, "estimated", None)


def _fake_settings(monkeypatch):
    store = {}
    fake = types.SimpleNamespace(
        get=lambda k, d=None: store.get(k, d),
        update=lambda **kw: store.update(kw))
    monkeypatch.setitem(sys.modules, "ew_settings", fake)
    return store


def _report(month="2026-11", **over):
    import monthly_report as mr
    kw = dict(money={"bought_kwh": 1000, "cost": 2612, "sold_kwh": 0,
                     "income": 0, "net": 2612},
              timing_kr=1286, counted_days=30,
              support_kr=0.0, support_status="na")
    kw.update(over)
    return mr.build_report(month, **kw)


def test_preliminar_rapport_fryses_aldrig_som_fakta(monkeypatch):
    import monthly_report as mr
    _fake_settings(monkeypatch)
    prelim = _report(incomplete=["nätfel vid genereringen"],
                     support_kr=None, support_status="pending")
    assert prelim["preliminary"] is True and prelim["frozen"] is False
    assert "preliminär" in mr.report_lines(prelim)[0]
    mr.freeze(prelim)
    assert mr.archived("2026-11")["preliminary"] is True
    # Komplett omräkning ersätter den preliminära och fryses.
    complete = _report()
    assert complete["frozen"] is True and complete["preliminary"] is False
    assert mr.freeze(complete)["frozen"] is True
    # En fryst komplett rapport skrivs aldrig över.
    annan = _report(timing_kr=1)
    assert mr.freeze(annan)["steering_kr"] == 1286


def test_gammal_fryst_okand_rapport_raknas_om(monkeypatch):
    import monthly_report as mr
    _fake_settings(monkeypatch)
    gammal = _report(support_kr=None, support_status="unknown")
    gammal["frozen"] = True            # som före fixen: okänt fryst för alltid
    mr.freeze(gammal)
    assert mr._suspect(mr.archived("2026-11")) is True
    ny = _report()                     # elstöd na/estimated efter omräkning
    assert mr.freeze(ny)["support_status"] == "na"
    assert mr._suspect(mr.archived("2026-11")) is False


# --- 26. Supportlogg skrubbas med husets känsliga ord ---------------------

def test_supportlogg_skrubbas_med_husets_ord(monkeypatch):
    import log_scrub
    import telemetry
    monkeypatch.setattr(log_scrub, "sensitive_words",
                        lambda: [("Exempelbyn", "<plats>")])
    sent = {}

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"ref": "EW-TEST1"}

    def fake_post(url, timeout=None, json=None):
        sent.update(json or {})
        return Resp()

    monkeypatch.setattr(telemetry.requests, "post", fake_post)
    cfg = {"house_id": "pahittat-hus-1",
           "evs": [{"name": "Exempelbilens smeknamn"}],
           "city": "Exempelbyn"}
    text = ("Fel hos Exempelbyn, Exempelbilens smeknamn laddar inte, "
            "hus pahittat-hus-1. Vanlig rad utan namn.")
    ref = telemetry.send_support_bundle(text, cfg)
    assert ref == "EW-TEST1"
    body = sent["text"]
    assert "Exempelbyn" not in body
    assert "Exempelbilens smeknamn" not in body
    assert "pahittat-hus-1" not in body
    assert "<plats>" in body and "<bil 1>" in body
    assert "Vanlig rad utan namn." in body


# --- 27. Telemetridokumentationen är sann ---------------------------------

def test_telemetridokumentation_sager_vad_som_skickas():
    docs = (ROOT / "docs/telemetri.md").read_text(encoding="utf-8")
    code = (ROOT / "smartbox/telemetry.py").read_text(encoding="utf-8")
    for word in ("ort", "elområde", "köpta kWh"):
        assert word in docs
    assert "aldrig plats" not in docs.lower()
    assert "inga elpriser eller förbrukning" not in docs.lower()
    assert "ingen plats" not in code.lower()
    # Koden skickar verkligen det dokumentationen nu lovar.
    assert "city:" in code and "area:" in code and "bought_kwh" in code
    # Ingen avstängning låtsas finnas; godkännande för full logg nämns.
    assert "ingen avstängning" in docs
    assert "frågar dig först" in docs


# --- 28. Remote-plannerbeslut valideras -----------------------------------

@pytest.mark.parametrize("over", [
    {"pump_target_temp": None},
    {"pump_target_temp": float("nan")},
    {"water_target_temp": float("inf")},
    {"spa_target": 9999},
    {"pump_target_temp": 9999},
    {"solar_limit_pct": 9999},
    {"bil1_limit_a": 9999},
    {"bil1_limit_a": -1},
    {"pump_mode": "TURBO"},
    {"pump_run_water": "ja"},
    {"electric_heat_targets": {"climate.x": 9999}},
    {"ev": {"bil1": {"limit_a": None, "panic": False, "set_phases": None}}},
    {"log": [123]},
])
def test_orimligt_remote_beslut_avvisas(over):
    import planner_bridge
    local = _decision()
    remote = _decision(**over)
    assert planner_bridge.validate_remote_decision(remote, local)


def test_giltigt_remote_beslut_slipper_igenom():
    import planner_bridge
    assert planner_bridge.validate_remote_decision(_decision(), _decision()) == []
    # null är tillåtet där schemat tillåter det.
    assert planner_bridge.validate_remote_decision(
        _decision(solar_order=["ev", "spa"]), _decision()) == []


def test_remote_fallback_och_arlig_logg_vid_orimligt_beslut():
    import planner_bridge
    local = _decision()
    bad = _decision(spa_target=9999)
    lines = []
    bridge = planner_bridge.Bridge(
        mode="remote", spawn=False, echo=lines.append,
        post=lambda path, wire: bad)
    engine = types.SimpleNamespace(evaluate=lambda state: dict(local))
    out = bridge.evaluate(engine, {})
    assert out["spa_target"] == local["spa_target"]     # lokalt fallback
    assert bridge.stats["invalid"] == 1
    assert bridge.stats["remote"] == 0                  # aldrig fake-success
    assert any("avvisades" in line for line in lines)
    assert not math.isnan(out["spa_target"])
