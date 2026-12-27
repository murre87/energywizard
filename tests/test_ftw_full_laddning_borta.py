"""FTW 0.206/0.207 i EW: periodisk full laddning (opt-in) + bortaläge i batteriplanen."""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import away_recovery
import battery_balance as B
import battery_learning
import flex_load_forecast
import house_config

DAY = 86400
NOW = 1_800_000_000.0


def _obs(saved, soc=50.0, at=None, interval=30, target=100, now=None, permitted=True, **kw):
    now = NOW if now is None else now
    return B.observe_full_charge(saved, soc, now if at is None else at,
                                 interval, target, now, permitted, **kw)


def test_interval_normalization_and_default_off():
    assert B.full_charge_interval(None) == 0
    assert B.full_charge_interval(0) == 0
    assert B.full_charge_interval(14) == 14
    assert B.full_charge_interval("30") == 30
    assert B.full_charge_interval(90.0) == 90
    assert B.full_charge_interval(7) == 0
    assert B.full_charge_interval(True) == 0
    assert B.full_charge_interval("snart") == 0
    assert house_config.battery_settings({})["full_charge_interval_days"] == 0
    cfg = {"battery": {"full_charge_interval_days": 30}}
    assert house_config.battery_settings(cfg)["full_charge_interval_days"] == 30
    cfg = {"battery": {"full_charge_interval_days": 12}}
    assert house_config.battery_settings(cfg)["full_charge_interval_days"] == 0


def test_due_immediately_after_opt_in_without_known_full():
    _, status = _obs({})
    assert status["state"] == "requested" and status["request"]
    assert status["target_soc"] == 100 and status["hold_slots"] == 8
    assert status["deadline_slots"] == 144


def test_not_due_before_interval_due_at_interval():
    saved = {"last_full_at": NOW - 29 * DAY}
    _, status = _obs(saved)
    assert status["state"] == "waiting" and not status["request"]
    assert status["next_due_at"] == NOW + DAY
    saved = {"last_full_at": NOW - 30 * DAY}
    _, status = _obs(saved)
    assert status["request"]


def test_natural_full_two_hours_resets_interval():
    saved = {}
    saved, status = _obs(saved, 100)
    assert status["state"] == "requested"  # ännu inte bevisad hålltid
    saved, status = _obs(saved, 100, now=NOW + 7200)
    assert status["state"] == "completed" and not status["request"]
    assert saved["last_full_at"] == NOW + 7200
    # Lämnar målet efter bevisad fullperiod: intervallet räknas från utträdet.
    saved, status = _obs(saved, 80, now=NOW + 10800)
    assert saved["last_full_at"] == NOW + 10800
    assert status["state"] == "waiting"


def test_short_full_does_not_count_and_gap_resets_dwell():
    saved = {}
    saved, _ = _obs(saved, 100)
    saved, status = _obs(saved, 90, now=NOW + 3600)
    assert status["request"] and not saved.get("last_full_at")


def test_stale_or_missing_soc_never_requests_or_completes():
    for soc, at in ((50, NOW - 121), (None, NOW), (50, "missing"), (150, NOW),
                    (float("nan"), NOW)):
        _, status = _obs({}, soc, at=at)
        assert status["state"] == "missing_data" and not status["request"]


def test_shadow_calibrating_unsupported_never_request():
    _, status = _obs({}, permitted=False, blocked_reason="shadow")
    assert status["state"] == "shadow" and not status["request"]
    _, status = _obs({}, permitted=False, blocked_reason="calibrating")
    assert status["state"] == "calibrating" and not status["request"]
    _, status = _obs({}, permitted=False)
    assert status["state"] == "unsupported" and not status["request"]
    _, status = _obs({}, interval=0)
    assert status["state"] == "disabled" and not status["request"]


def test_timeout_then_retry_without_fake_completion():
    saved = {"last_full_at": NOW - 40 * DAY}
    saved, status = _obs(saved)
    assert status["request"]
    later = NOW + 37 * 3600
    saved, status = _obs(saved, now=later)
    assert status["state"] == "timeout" and not status["request"]
    assert saved["last_full_at"] == NOW - 40 * DAY
    assert status["next_attempt_at"] == later + DAY
    saved, status = _obs(saved, now=later + DAY)
    assert status["request"]


def test_monitor_persists_and_storage_failure_is_honest(monkeypatch):
    import ew_settings
    store = {}
    monkeypatch.setattr(ew_settings, "get", lambda key, default=None: store.get(key, default))
    monkeypatch.setattr(ew_settings, "update",
                        lambda **kw: store.update(kw))
    state = lambda soc, at: {"soc_pct": soc, "soc_sample_at": at}
    monitor = B.FullChargeMonitor()
    status = monitor.update(state(100, NOW), 30, 100, NOW, True)
    assert status["request"]
    # Omstart + mätlucka: obevisad hålltid nollställs, last_full_at består.
    monitor2 = B.FullChargeMonitor()
    status = monitor2.update(state(100, NOW + 7200), 30, 100, NOW + 7200, True)
    assert status["state"] == "requested"
    for step in range(1, 61):
        at = NOW + 7200 + step * 120
        status = monitor2.update(state(100, at), 30, 100, at, True)
    assert status["state"] == "completed"
    assert store["battery_full_charge_state"]["last_full_at"] == NOW + 14400

    def boom(**kw):
        raise OSError("disk full")

    monkeypatch.setattr(ew_settings, "update", boom)
    monkeypatch.setattr(ew_settings, "get", lambda key, default=None: {})
    monitor3 = B.FullChargeMonitor()
    status = monitor3.update(state(50, NOW), 30, 100, NOW, True)
    assert status["state"] == "storage_error" and not status["request"]


def test_combine_requests_takes_max_target_hold_min_deadline():
    module = {"request": True, "target_soc": 98, "hold_slots": 4, "deadline_slots": 48}
    full = {"request": True, "target_soc": 100, "hold_slots": 8, "deadline_slots": 144}
    combined = B.combine_requests(module, full)
    assert combined == {"request": True, "target_soc": 100, "hold_slots": 8,
                        "deadline_slots": 48, "kinds": ["balance", "full_charge"]}
    assert B.combine_requests({"request": False}, full)["kinds"] == ["full_charge"]
    assert B.combine_requests({"request": False}, {"request": False})["request"] is False


def test_display_full_active_paused_deferred():
    status = {"state": "requested", "request": True}
    plan = {"balance_now": True, "balance_deferred": False}
    dec = {"rule": "balance", "intent": "charge"}
    assert B.display_full(status, plan, dec, {"intent": "charge"}) == B.FULL_MESSAGES["active"]
    assert B.display_full(status, plan, {"rule": "price", "intent": "x"}, {"intent": "x"}) == B.FULL_MESSAGES["paused"]
    plan = {"balance_now": False, "balance_deferred": True}
    assert B.display_full(status, plan, None, None) == B.FULL_MESSAGES["deferred"]
    assert B.display_full({"state": "waiting"}, None, None, None) == B.FULL_MESSAGES["waiting"]


def test_low_load_profile_learns_empty_house_without_inventing_zero():
    rows = [(d % 7, h, v) for h in range(24) for d, v in enumerate([0.2] * 3 + [2.0] * 10)]
    profile = battery_learning.low_load_profile(rows)
    assert len(profile) == 24 and all(v == 0.2 for v in profile.values())
    # För få prov: ingen profil för timmen.
    assert battery_learning.low_load_profile([(1, 3, 0.2)] * 3) == {}
    # Nollor är mätfel, inte tomt hus.
    assert battery_learning.low_load_profile([(1, 3, 0.0)] * 10) == {}
    model = {"use": {"away_load_profile": profile}}
    assert battery_learning.model_from_dict(
        battery_learning.model_to_dict(model))["use"]["away_load_profile"] == profile


def test_flex_filter_drops_away_keeps_warmup_and_return():
    tz = timezone.utc
    now = datetime(2026, 12, 27, 12, 0, tzinfo=tz)
    ret = now + timedelta(hours=3)
    view = away_recovery.view(True, ret, 15, 20.5, 21.0, now)
    entries = flex_load_forecast.window_entries(
        "spa", now, now + timedelta(hours=6), 3.0, tz=tz)
    kept = flex_load_forecast.filter_away(entries, view, tz=tz)
    modes = [away_recovery.plan_mode_at(
        e["t"].replace(tzinfo=tz) if e["t"].tzinfo is None else e["t"], view) for e in kept]
    assert "AWAY" not in modes and "AWAY_WARMUP" in modes
    assert any((e["t"].replace(tzinfo=tz) if e["t"].tzinfo is None else e["t"]) >= ret for e in kept)
    assert flex_load_forecast.filter_away(entries, None, tz=tz) == entries


def test_away_load_fallback_never_invents_zero():
    import battery_plan
    t = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)  # söndag
    settings = {"load_profile": {(d, 12): v for d, v in
                                 enumerate([0.5, 0.6] + [2.0] * 5)}}
    kw, source = battery_plan._away_load_kw(settings, {}, t, 2.0)
    assert kw == 0.6 and source == "learned_profile_low"
    kw, source = battery_plan._away_load_kw({}, {}, t, 2.0)
    assert kw is None and source == "unavailable"
    settings["away_load_profile"] = {12: 0.2}
    kw, source = battery_plan._away_load_kw(settings, {}, t, 2.0)
    assert kw == 0.2 and source == "learned_low_percentile"
    # Bortalasten är aldrig högre än den vanliga förväntan samma kvart.
    settings["away_load_profile"] = {12: 5.0}
    kw, _ = battery_plan._away_load_kw(settings, {}, t, 2.0)
    assert kw == 2.0


def test_ferroamp_runtime_maintenance_ceiling():
    # Drivrutinfilen är vendorerad; runtime-opt-in går via house_config.
    class Driver:
        _maintenance_soc = None
        _maintenance = False
    driver = Driver()
    assert house_config.configure_maintenance_soc(driver, 100)
    assert driver._maintenance_soc == 100.0
    assert house_config.configure_maintenance_soc(driver, None)
    assert driver._maintenance_soc is None and driver._maintenance is False
    for bad in (0, 101, "full", True):
        try:
            house_config.configure_maintenance_soc(driver, bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"{bad!r} skulle avvisas")
    assert driver._maintenance_soc is None
    assert house_config.configure_maintenance_soc(object(), 100) is False


def test_plan_away_load_and_forecast_exclusion(db, monkeypatch, tmp_path):
    """Borta före uppvärmning: tomt-hus-last; uppvärmning/hemkomst: vanlig profil.
    Bortakvartar skrivs inte i plan-mot-utfall (skulle snedvrida bias-inlärningen)."""
    import battery_plan
    import ew_settings
    import ha_solar_forecast
    import learning
    import nordpool
    import plan_snapshot
    import weather
    from sqlalchemy import create_engine
    import psycopg

    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "settings.json"))
    monkeypatch.setattr(plan_snapshot, "capture", lambda *args, **kwargs: None)
    monkeypatch.setattr(learning, "predict_base_load", lambda *args: 2.0)
    monkeypatch.setattr(ha_solar_forecast, "power_at", lambda *args: None)
    monkeypatch.setattr(weather, "get_weather_at", lambda *args: (0, 0, 0, 0))
    monkeypatch.setattr(weather, "get_smart_solar_w", lambda *args, **kw: 0)
    monkeypatch.setattr(nordpool, "full_buy_cost", lambda price, at: price)
    monkeypatch.setattr(nordpool, "full_sell_income", lambda price, t=None: 0)
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    now = now.replace(minute=now.minute // 15 * 15)
    db.execute("TRUNCATE elpriser")
    for i in range(16):
        db.execute("INSERT INTO elpriser VALUES (%s, %s)",
                   (now + timedelta(minutes=i * 15), 1.0))
    db.execute("DROP TABLE IF EXISTS battery_plan_forecast")
    engine = create_engine(
        "postgresql+psycopg://",
        creator=lambda: psycopg.connect(db.info.dsn, password=os.getenv("POSTGRES_PASSWORD")))
    ret = now + timedelta(hours=3)
    view = away_recovery.view(True, ret, 15, 20.5, 21.0, now)
    settings = {"capacity_kwh": 10, "reserve_soc": 10, "max_soc": 90,
                "max_power_w": 5000, "efficiency": 0.9, "cycle_cost": 0.3,
                "load_profile": {(d, h): 2.0 for d in range(7) for h in range(24)},
                "away_load_profile": {h: 0.2 for h in range(24)},
                "away": view}
    try:
        result = battery_plan.plan_from_db(engine, now, 50, settings, {},
                                           {"auto", "charge", "hold"})
        assert result["away_slots"] >= 1
        assert result["away_load_source"] == ["learned_low_percentile"]
        assert result["input_quality"]["away"]["away_slots"] == result["away_slots"]
        with engine.connect() as conn:
            from sqlalchemy import text
            rows = conn.execute(text(
                "SELECT t_slot, load_kw FROM battery_plan_forecast ORDER BY t_slot")).fetchall()
        assert rows
        # Bortakvartar (tomt hus, 0,2 kW) skrivs inte i plan-mot-utfall;
        # uppvärmning/hemkomst har vanlig last.
        assert all(t >= view["warmup_start"] for t, _ in rows)
        assert all(load > 0.2 for _, load in rows)
    finally:
        engine.dispose()
