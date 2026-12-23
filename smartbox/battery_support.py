"""Optional estimated credit for the lab's live battery plan."""
from datetime import timedelta
import math
import threading
from time import monotonic

from sqlalchemy import text

from electricity_support import COVERED_SHARE, active_rule, eligible_area, grid_import, month_to_date, spot_average

_lock = threading.Lock()
_loading = False
_key = None
_attempted_at = -math.inf
_quote = None


def _refresh(engine, area, start, end, key):
    global _loading, _quote
    quote = None
    try:
        average = spot_average(area, start, end)
        threshold = active_rule()["threshold_kr"]
        if average is not None and average > threshold:
            with engine.connect() as conn:
                conn.execute(text("SET LOCAL statement_timeout = '2s'"))
                imported, coverage = grid_import(conn, start, end)
            if imported is not None and math.isfinite(imported) and 0 < coverage <= 1:
                quote = (end, (average - threshold) * COVERED_SHARE, imported, coverage)
    except Exception:
        pass  # The normal tariff remains available if the estimate fails.
    finally:
        with _lock:
            if _key == key:
                _quote = quote
            _loading = False


def estimated_quote(engine, tariff, now):
    """Return a fresh quote if available. Never block the control loop on a network call."""
    global _loading, _key, _attempted_at, _quote
    area = eligible_area(tariff, now)
    if area is None:
        return None
    start, end = month_to_date(now)
    key = (area, start, active_rule()["threshold_kr"], active_rule()["cap_kwh"])
    with _lock:
        if key != _key:
            _key, _attempted_at, _quote = key, -math.inf, None
        clock = monotonic()
        if not _loading and clock - _attempted_at >= 300:
            _loading, _attempted_at = True, clock
            try:
                threading.Thread(target=_refresh, args=(engine, area, start, end, key), daemon=True).start()
            except RuntimeError:
                _loading = False
        if _quote is None or not timedelta(0) <= now - _quote[0] <= timedelta(minutes=20):
            return None
        return start, *_quote


def apply_credit(slots, quote, now, charge_kw, fuse_a):
    """Discount import prices only while the covered horizon fits below the estimated cap."""
    if quote is None or fuse_a is None or not math.isfinite(fuse_a) or fuse_a <= 0:
        return slots, 0.0
    start, measured_to, credit, imported, coverage = quote
    month_end, _ = month_to_date(start + timedelta(days=32))
    quarter = timedelta(minutes=15)
    covered = [s for s in slots if start <= s["t"] and s["t"] + quarter <= month_end]
    if not covered:
        return slots, 0.0
    # Budget missing and newly elapsed readings at the configured three-phase fuse limit.
    missing_hours = ((measured_to - start) * (1 - coverage) + (now - measured_to)).total_seconds() / 3600
    unmeasured_kwh = missing_hours * (3 * 253 * fuse_a / 1000)
    # Count all modeled load plus full battery charging in every covered slot, with no solar offset.
    horizon_kwh = sum(max(0, s["load_kw"]) + max(0, s.get("ev_kw", 0)) + charge_kw for s in covered) / 4
    if imported + unmeasured_kwh + horizon_kwh >= active_rule()["cap_kwh"]:
        return slots, 0.0
    return [({**s, "buy": s["buy"] - credit} if start <= s["t"] and s["t"] + quarter <= month_end else s)
            for s in slots], credit
