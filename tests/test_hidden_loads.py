"""Dolda laster (#1174 + säkra standby-delen av #217): syntetisk historik.

Kliv vid -1 °C ska hittas, jämn last och ren uppvärmningslutning ska INTE ge
falskt kliv, alltid-på med stigande-varning, ärliga pengar/täckning och
användarens namn/avfärdande. Ingen automatisk avstängning finns i modulen.
"""
import math
import os
import random
import sys
from datetime import datetime, timedelta, timezone

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import hidden_loads as hl

TZ = timezone.utc


def _hours(days=240, step_w=0.0, threshold=-1.0, slope=-40.0, base=500.0,
           floor_w=None, floor_rise_after=None, price=2.0, seed=7, start=None):
    """Syntetisk timhistorik: utetemp svänger över året, nattlugn residual."""
    rnd = random.Random(seed)
    start = start or datetime(2026, 1, 1, tzinfo=TZ)
    out = []
    for d in range(days):
        # Årstid: kallt i början/slutet, varmt i mitten + daglig variation.
        seasonal = 2 - 9 * math.cos(2 * math.pi * d / 240)
        for hour in range(24):
            t = start + timedelta(days=d, hours=hour)
            temp = seasonal + rnd.gauss(0, 2.5)
            y = base + slope * temp + rnd.gauss(0, 60)
            if step_w and temp < threshold:
                y += step_w
            if floor_w is not None and hour in hl.FLOOR_HOURS:
                level = floor_w
                if floor_rise_after is not None and d >= floor_rise_after:
                    level += 180
                y = level + abs(rnd.gauss(0, 15))
            if hour not in hl.NIGHT_HOURS:
                y += 700 + abs(rnd.gauss(0, 500))   # dagaktivitet ska inte störa
            out.append({"t": t, "house_w": y, "residual_w": y,
                        "outdoor_c": temp, "price": price})
    return out


def test_kliv_vid_minus1_hittas_med_storlek_och_kostnad():
    r = hl.analyze(_hours(step_w=1100))
    assert r["state"] == "ok"
    step = r["step"]
    assert step is not None
    assert abs(step["threshold_c"] - (-1.0)) <= 1.0
    assert abs(step["step_w"] - 1100) <= 200
    assert step["uncertainty_w"] < step["step_w"]
    assert step["days_below"] >= 10 and step["days_above"] >= 10
    # Pengar med verkligt pris 2 kr/kWh: årskostnad = kWh/år * 2 (avrundat).
    assert step["est_kwh_per_year"] > 500
    assert abs(step["est_money_per_year"] - 2 * step["est_kwh_per_year"]) <= 2
    assert step["price_share"] == 1.0
    assert r["coverage"]["days"] == 240


def test_jamn_last_ger_inget_falskt_kliv():
    r = hl.analyze(_hours(step_w=0, slope=0, base=600))
    assert r["step"] is None


def test_ren_uppvarmningslutning_ger_inget_falskt_kliv():
    # Värmepump som drar mer ju kallare det är, utan något kliv.
    r = hl.analyze(_hours(step_w=0, slope=-120, base=900))
    assert r["step"] is None


def test_litet_kliv_under_gransen_rapporteras_inte():
    r = hl.analyze(_hours(step_w=80))
    assert r["step"] is None


def test_for_kort_historik_ger_ingen_insikt_men_arlig_tackning():
    r = hl.analyze(_hours(days=10, step_w=1100))
    assert r["step"] is None
    assert r["coverage"]["days"] == 10
    assert r["state"] in ("collecting", "ok")


def test_ingen_historik_ar_arlig_tomvy():
    r = hl.analyze([])
    assert r["state"] == "no_data" and r["step"] is None and r["always_on"] is None
    assert r["coverage"]["hours"] == 0


def test_alltid_pa_nattminimum_med_arskostnad():
    r = hl.analyze(_hours(floor_w=300))
    ao = r["always_on"]
    assert ao is not None
    assert abs(ao["w"] - 300) <= 60
    assert ao["nights"] == 30
    assert abs(ao["kwh_per_year"] - ao["w"] * 8.76) <= 10
    assert abs(ao["money_per_year"] - 2 * ao["kwh_per_year"]) <= 3
    assert ao["rising"] is False


def test_stigande_alltid_pa_varnar():
    r = hl.analyze(_hours(days=60, floor_w=250, floor_rise_after=40, slope=0))
    ao = r["always_on"]
    assert ao is not None and ao["rising"] is True
    assert ao["recent_w"] - ao["earlier_w"] >= 50


def test_utan_pris_visas_kwh_men_inga_gissade_pengar():
    r = hl.analyze(_hours(step_w=1100, price=None))
    assert r["step"]["est_kwh_per_year"] > 0
    assert r["step"]["est_money_per_year"] is None
    assert r["always_on"]["money_per_year"] is None


def test_namnge_och_avfarda_galler_bara_samma_troskel():
    r = hl.analyze(_hours(step_w=1100))
    thr = r["step"]["threshold_c"]
    named = hl.apply_marks(r, {"step": {"name": "Värmekabel vattenrör",
                                        "dismissed": False, "threshold_c": thr}})
    assert named["step"]["name"] == "Värmekabel vattenrör"
    assert named["step"]["dismissed"] is False
    dismissed = hl.apply_marks(r, {"step": {"name": "", "dismissed": True,
                                            "threshold_c": thr + 5}})
    assert dismissed["step"]["dismissed"] is False   # annat kliv visas igen
    same = hl.apply_marks(r, {"step": {"name": "", "dismissed": True,
                                       "threshold_c": thr}})
    assert same["step"]["dismissed"] is True


def test_marks_saneras():
    marks = hl.sanitize_marks('{"step": {"name": "  Kabel\\u0001  ", "dismissed": true,'
                              ' "threshold_c": -1}, "always_on": {"name": "", "dismissed": false},'
                              ' "okand": {"name": "x"}}')
    assert marks["step"]["name"] == "Kabel"
    assert marks["step"]["dismissed"] is True
    assert "always_on" not in marks and "okand" not in marks
    assert hl.sanitize_marks("inte json") == {}
    assert hl.sanitize_marks(None) == {}


def test_modulen_styr_ingenting():
    """Säkerhet: ingen skrivning till enheter, ingen avstängning i modulen."""
    src = open(hl.__file__, encoding="utf-8").read()
    for forbidden in ("turn_off", "switch.turn", "call_service", "requests."):
        assert forbidden not in src


def test_db_lasning_drar_bort_kanda_laster_och_sparar_marks(db):
    """Samma SQL som i drift mot temp-tabeller: kompressor/spa/elbil dras
    bort, batteriet INTE (husförbrukningen är redan sol+nät-batteri, #1188),
    pris via pris_fn, namn/avfärdande rundtur i overrides."""
    import psycopg
    from sqlalchemy import create_engine, text
    params = dict(db.info.get_parameters())
    params["password"] = os.environ["POSTGRES_PASSWORD"]
    engine = create_engine("postgresql+psycopg://", creator=lambda: psycopg.connect(**params))
    with engine.connect() as conn:
        conn.execute(text("""CREATE TEMP TABLE sensor_log (
            timestamp TIMESTAMPTZ, house_consumption_w NUMERIC, net_power NUMERIC,
            pv_power_w NUMERIC, battery_power_w NUMERIC, outdoor_temp NUMERIC,
            price NUMERIC, compressor_power_w NUMERIC, spa_power_w NUMERIC,
            ev_power_kw NUMERIC, ev_carport_power_kw NUMERIC,
            compressor_running NUMERIC, compressor_power_kw NUMERIC)"""))
        conn.execute(text("""CREATE TEMP TABLE overrides (
            device TEXT PRIMARY KEY, mode TEXT, updated_at TIMESTAMPTZ)"""))
        start = datetime(2026, 11, 1, tzinfo=TZ)
        rows = []
        for d in range(60):
            for hour in range(24):
                temp = -8.0 + (d % 16) * 0.9 + hour * 0.01
                residual = 400 + (1100 if temp < -1 else 0)
                house = residual + 800 + 200 + 3000   # kända laster; batteriet är redan utanför huset (#1188)
                battery = 500 if hour % 2 == 0 else -500
                rows.append({"t": start + timedelta(days=d, hours=hour),
                             "temp": temp, "battery": battery, "net": house + battery,
                             "stored_house": house if d % 2 == 0 else None})
        conn.execute(text("""INSERT INTO sensor_log
            (timestamp, house_consumption_w, net_power, pv_power_w, battery_power_w,
             outdoor_temp, price, compressor_power_w, spa_power_w, ev_power_kw, ev_carport_power_kw)
            VALUES
            (:t, :stored_house, :net, 0, :battery, :temp, 1.0, 800, 200, 3.0, 0)"""), rows)
        now = start + timedelta(days=61)
        hours = hl.load_hours(conn, now=now)
        assert len(hours) == len(rows)
        for h in hours:
            assert h["residual_w"] == (1500 if h["outdoor_c"] < -1 else 400)
        result = hl.payload(conn, now=now, tz=TZ, price_fn=lambda spot, t: spot + 1.0)
        assert result["ok"] and result["step"] is not None
        assert abs(result["step"]["step_w"] - 1100) <= 150
        assert result["step"]["est_money_per_year"] is not None
        hl.write_marks(conn, {"step": {"name": "Värmekabel", "dismissed": False,
                                       "threshold_c": result["step"]["threshold_c"]}})
        again = hl.payload(conn, now=now, tz=TZ, price_fn=lambda spot, t: spot + 1.0)
        assert again["step"]["name"] == "Värmekabel"
        conn.rollback()


def test_db_lastnedbrytningens_pump_w_dras_bort_utan_kompressorgivare_1222(db):
    """Samma SQL som i drift: saknad compressor_power_w, pump_w i lastnedbrytningen."""
    import psycopg
    from sqlalchemy import create_engine, text
    params = dict(db.info.get_parameters())
    params["password"] = os.environ["POSTGRES_PASSWORD"]
    engine = create_engine("postgresql+psycopg://", creator=lambda: psycopg.connect(**params))
    with engine.connect() as conn:
        conn.execute(text("""CREATE TEMP TABLE sensor_log (
            timestamp TIMESTAMPTZ, house_consumption_w NUMERIC, net_power NUMERIC,
            pv_power_w NUMERIC, battery_power_w NUMERIC, outdoor_temp NUMERIC,
            price NUMERIC, compressor_power_w NUMERIC, spa_power_w NUMERIC,
            ev_power_kw NUMERIC, ev_carport_power_kw NUMERIC,
            compressor_running NUMERIC, compressor_power_kw NUMERIC)"""))
        conn.execute(text("""CREATE TEMP TABLE load_breakdown (
            timestamp TIMESTAMPTZ, pump_w REAL)"""))
        start = datetime(2026, 11, 1, tzinfo=TZ)
        sensor_rows, breakdown_rows = [], []
        for d in range(40):
            for hour in range(24):
                t = start + timedelta(days=d, hours=hour)
                sensor_rows.append({"t": t})
                breakdown_rows.append({"t": t})
        conn.execute(text("""INSERT INTO sensor_log
            (timestamp, house_consumption_w, net_power, pv_power_w, battery_power_w,
             outdoor_temp, price, compressor_power_w, spa_power_w, ev_power_kw,
             ev_carport_power_kw, compressor_running, compressor_power_kw)
            VALUES (:t, 2400, 2400, 0, 0, -4, 1.0, NULL, NULL, 0, 0, 1, 8)"""),
                     sensor_rows)
        conn.execute(text("INSERT INTO load_breakdown (timestamp, pump_w) VALUES (:t, 2000)"),
                     breakdown_rows)
        now = start + timedelta(days=41)
        hours = hl.load_hours(conn, now=now)
        assert hours and all(abs(h["residual_w"] - 400) < 1 for h in hours)
        result = hl.analyze(hours)
        assert result["always_on"] is not None
        assert abs(result["always_on"]["w"] - 400) <= 20
        assert result["always_on"]["kwh_per_year"] < 5000
        conn.rollback()


class _FakeConn:
    """load_hours SQL-svar utan databas: (h, hus, ute, spot, komp, spa, ev_kw, n)."""
    def __init__(self, rows, breakdown=False):
        self._rows = rows
        self._breakdown = breakdown
    def execute(self, statement, *a, **k):
        sql = str(statement)
        if "to_regclass" in sql:
            present = "load_breakdown" if self._breakdown else None
            return type("R", (), {"scalar": lambda self, v=present: v})()
        rows = self._rows
        return type("R", (), {"fetchall": lambda self: rows})()


def _battery_rows(days=60, charge_w=4000.0, step_w=0.0, charge_after=None):
    """Jämn huslast 400 W; batteriet laddar 00-04. house_consumption_w är
    sol+nät-batteri, så den är 400 W även under laddning (nätet drar 4 400 W).
    charge_after=(dag, watt): annan laddeffekt senare period (#1188)."""
    start = datetime(2026, 11, 1, tzinfo=TZ)
    rows = []
    for d in range(days):
        for hour in range(24):
            temp = -8.0 + (d % 16) * 0.9
            house = 400 + (step_w if temp < -1 else 0)
            rows.append((start + timedelta(days=d, hours=hour), float(house),
                         temp, 1.0, None, None, 0.0, 60))
    return rows, start


def test_nattladdning_av_husbatteri_dras_inte_bort_tva_ganger_1188():
    rows, start = _battery_rows()
    hours = hl.load_hours(_FakeConn(rows), now=start + timedelta(days=61))
    assert [h["residual_w"] for h in hours[:5]] == [400.0] * 5
    r = hl.analyze(hours)
    assert r["always_on"] is not None and r["always_on"]["w"] == 400
    assert r["always_on"]["rising"] is False
    assert r["step"] is None


def test_kliv_hittas_aven_nar_batteriet_laddar_kalla_natter_1188():
    # Värmekabel +1 100 W under -1 °C och batteriladdning samma kalla nätter:
    # dubbelavdraget dolde klivet helt före #1188.
    rows, start = _battery_rows(step_w=1100.0)
    r = hl.analyze(hl.load_hours(_FakeConn(rows), now=start + timedelta(days=61)))
    assert r["step"] is not None
    assert abs(r["step"]["step_w"] - 1100) <= 150
    assert r["always_on"] is not None and r["always_on"]["rising"] is False


def _pump_night_rows(days=40, house_w=2400.0, pump_w=2000.0, running=1.0,
                     measured=None, breakdown=True):
    """Decembernätter: huset drar house_w, pumpen går. measured =
    compressor_power_w (None = saknas). breakdown lägger pump_w sist."""
    start = datetime(2026, 11, 1, tzinfo=TZ)
    rows = []
    for d in range(days):
        for hour in range(24):
            row = [start + timedelta(days=d, hours=hour), float(house_w),
                   -4.0, 1.0, measured, None, 0.0, 60, running, 8.0]
            if breakdown:
                row.append(pump_w)
            rows.append(tuple(row))
    return rows, start


def test_uppskattad_pumpeffekt_dras_bort_sa_standby_inte_blir_varmen_1222():
    # Rapporten: 2 404 W nattminimum och 21 055 kWh/år. Här 2 400 W hus
    # varav 2 000 W pump i lastnedbrytningen, utan compressor_power_w.
    rows, start = _pump_night_rows()
    hours = hl.load_hours(_FakeConn(rows, breakdown=True), now=start + timedelta(days=41))
    assert all(abs(h["residual_w"] - 400) < 1 for h in hours)
    assert not any(h["pump_unknown"] for h in hours)
    r = hl.analyze(hours)
    assert r["always_on"] is not None
    assert abs(r["always_on"]["w"] - 400) <= 20
    assert r["always_on"]["kwh_per_year"] < 5000
    assert r.get("always_on_reason") is None


def test_pump_utan_eleffekt_raknas_inte_som_standby_1222():
    rows, start = _pump_night_rows(pump_w=0.0, breakdown=True)
    hours = hl.load_hours(_FakeConn(rows, breakdown=True), now=start + timedelta(days=41))
    assert all(h["pump_unknown"] for h in hours)
    r = hl.analyze(hours)
    assert r["always_on"] is None
    assert r["always_on_reason"] == "pump_unknown"
    assert r["state"] == "collecting"
