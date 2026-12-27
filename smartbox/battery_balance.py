"""Battery maintenance requests. This module never writes to a device.

Module balancing is demand-triggered by a sustained SOC spread. Periodic
full charging is a separate explicit opt-in for an ordinary aggregate
battery: charge to the configured maintenance ceiling and hold there for
two hours at least every chosen interval. Both use the same planner
request shape, so the day plan still chooses the cheapest feasible window
and every ordinary safety rule still wins.

SOC is percentage points with a source timestamp, never a cache-read time.
The spread is a configurable heuristic, not a manufacturer BMS diagnosis.
"""
import math

MESSAGES = {
    "unsupported": "Balansering kräver batteristyrning, dygnsplan och stöd för laddning och hålläge.",
    "missing_data": "Balansering väntar på färska laddnivåer från minst två batterimoduler.",
    "storage_error": "Balansering är pausad eftersom underhållsstatus inte kunde sparas. Vanlig batteriplanering fortsätter.",
    "confirming": "Skillnad mellan batterimodulerna upptäckt - inväntar bekräftelse.",
    "requested": "Balansering behövs - planeras efter elpris och solprognos.",
    "active": "Balansering pågår: batteriet laddas eller hålls vid målnivån. Vanlig batteriplanering återupptas efter balanseringen.",
    "paused": "Balanseringen är pausad av husets övriga skydd eller laddbehov och planeras om.",
    "deferred": "Balansering skjuts upp - ingen genomförbar period i den kända planen.",
    "timeout": "Balanseringen blev inte klar inom 36 timmar. Vanlig batteriplanering återupptas; kontrollera batteriets app.",
    "cooldown": "Balansering avvaktar efter föregående försök eller fulladdning.",
    "completed": "Batterimodulerna har hållit målnivån under hela balanseringstiden.",
    "balanced": "Ingen bekräftad skillnad som kräver balansering.",
}


FULL_CHARGE_INTERVALS = (0, 14, 30, 90)
FULL_CHARGE_HOLD_MINUTES = 120
FULL_CHARGE_DEADLINE_HOURS = 36
FULL_CHARGE_RETRY_HOURS = 24

FULL_MESSAGES = {
    "unsupported": "Full laddning kräver batteristyrning, dygnsplan och stöd för laddning och hålläge.",
    "shadow": "Full laddning väntar tills aktiv styrning är på.",
    "calibrating": "Full laddning är pausad medan batteriet kalibrerar.",
    "missing_data": "Full laddning väntar på en färsk laddnivå från batteriet.",
    "storage_error": "Full laddning är pausad eftersom underhållsstatus inte kunde sparas. Vanlig batteriplanering fortsätter.",
    "requested": "Full laddning behövs - planeras under de billigaste timmarna.",
    "active": "Full laddning pågår: batteriet laddas eller hålls vid målnivån i två timmar.",
    "paused": "Den fulla laddningen är pausad av husets övriga skydd eller laddbehov och planeras om.",
    "deferred": "Full laddning skjuts upp - ingen genomförbar period i den kända planen.",
    "timeout": "Full laddning blev inte klar inom 36 timmar. EnergyWizard försöker igen om ett dygn; kontrollera batteriets app.",
    "waiting": "Full laddning är planerad enligt valt intervall.",
    "completed": "Batteriet har hållit målnivån i två timmar.",
}


def full_charge_interval(value):
    """Normalize the explicit opt-in. Anything else is safely off."""
    if isinstance(value, bool):
        return 0
    try:
        days = int(value)
    except (TypeError, ValueError, OverflowError):
        return 0
    return days if days in FULL_CHARGE_INTERVALS and float(value) == days else 0


def _finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def observe_full_charge(saved, soc_pct, soc_sample_at, interval_days, target_soc, now,
                        permitted=True, active=False, blocked_reason=None):
    """Return (durable state, status) for periodic full charging.

    A natural full charge counts only after the aggregate SOC has stayed at
    the target (with half a point of sensor rounding) for the full two
    hours on fresh source samples. Missing/stale SOC never triggers,
    completes, or extends a request. A failed 36-hour attempt retries after
    a day rather than looping or pretending it completed.
    """
    state = dict(saved or {})
    interval = full_charge_interval(interval_days)
    try:
        target = float(target_soc)
    except (TypeError, ValueError, OverflowError):
        target = 100.0
    if not math.isfinite(target):
        target = 100.0
    target = min(100.0, max(50.0, target))
    status = {"state": "disabled", "request": False, "target_soc": target,
              "interval_days": interval, "hold_slots": FULL_CHARGE_HOLD_MINUTES // 15,
              "last_full_at": state.get("last_full_at"),
              "next_due_at": None, "next_attempt_at": state.get("retry_after")}
    fresh = (_finite_number(soc_pct) and 0 <= soc_pct <= 100
             and _finite_number(soc_sample_at) and _finite_number(now)
             and 0 <= now - soc_sample_at <= 120)
    at_target = bool(fresh and soc_pct >= target - 0.5)
    completed_now = False
    if fresh:
        if at_target:
            if not state.get("full_seen"):
                state.setdefault("hold_since", now)
                if now - state["hold_since"] >= FULL_CHARGE_HOLD_MINUTES * 60:
                    state.update(last_full_at=now, full_seen=True)
                    for key in ("request_until", "started", "attempted_at", "retry_after"):
                        state.pop(key, None)
                    completed_now = True
        else:
            if state.get("full_seen"):
                # The battery was proven full and has only now been seen below
                # target; the interval runs from the end of that full period.
                state["last_full_at"] = now
            state.pop("full_seen", None)
            state.pop("hold_since", None)
    else:
        # A gap cannot prove uninterrupted dwell. A previously proven full
        # period remains proven, but missing data does not extend it.
        state.pop("hold_since", None)

    last_full = state.get("last_full_at")
    if not _finite_number(last_full):
        last_full = None
        state.pop("last_full_at", None)
    status["last_full_at"] = last_full
    if interval:
        status["next_due_at"] = (last_full + interval * 86400) if last_full is not None else now

    if not interval:
        for key in ("request_until", "started", "retry_after"):
            state.pop(key, None)
        status["next_attempt_at"] = None
        return state, status

    if completed_now:
        status.update(state="completed", next_due_at=now + interval * 86400,
                      next_attempt_at=None)
        return state, status

    if state.get("request_until") is not None and not _finite_number(state.get("request_until")):
        state.pop("request_until", None)
    if state.get("request_until", now + 1) <= now:
        state.update(attempted_at=now, retry_after=now + FULL_CHARGE_RETRY_HOURS * 3600)
        for key in ("request_until", "started"):
            state.pop(key, None)
        status.update(state="timeout", next_attempt_at=state["retry_after"])
        return state, status

    if not permitted:
        for key in ("request_until", "started"):
            state.pop(key, None)
        status["state"] = blocked_reason if blocked_reason in ("shadow", "calibrating") else "unsupported"
        return state, status
    if not fresh:
        status["state"] = "missing_data"
        return state, status

    due = last_full is None or now - last_full >= interval * 86400
    # Already full for the proven dwell: no request, even if the calendar
    # interval elapsed while it stayed full. Leaving target restarts it.
    if state.get("full_seen") and at_target:
        status["state"] = "completed"
        return state, status
    retry_after = state.get("retry_after")
    if due and _finite_number(retry_after) and retry_after > now and not state.get("request_until"):
        status.update(state="timeout", next_attempt_at=retry_after)
        return state, status
    if due and not state.get("request_until"):
        state["request_until"] = now + FULL_CHARGE_DEADLINE_HOURS * 3600
        state.pop("retry_after", None)
    if active and state.get("request_until"):
        state["started"] = True
    if state.get("request_until"):
        remaining = FULL_CHARGE_HOLD_MINUTES
        if state.get("hold_since") is not None:
            remaining = max(15, FULL_CHARGE_HOLD_MINUTES - (now - state["hold_since"]) / 60)
        status.update(state="requested", request=True,
                      hold_slots=min(FULL_CHARGE_HOLD_MINUTES // 15, math.ceil(remaining / 15)),
                      deadline_slots=max(1, math.ceil((state["request_until"] - now) / 900)),
                      next_attempt_at=None)
    else:
        status["state"] = "waiting"
    return state, status


def combine_requests(module_status, full_status):
    """One planner maintenance request from module balancing + full charge."""
    requests = [s for s in (module_status, full_status) if s and s.get("request")]
    if not requests:
        return {"request": False}
    return {"request": True,
            "target_soc": max(float(s["target_soc"]) for s in requests),
            "hold_slots": max(int(s["hold_slots"]) for s in requests),
            "deadline_slots": min(int(s["deadline_slots"]) for s in requests),
            "kinds": [kind for kind, s in (("balance", module_status),
                                           ("full_charge", full_status))
                      if s and s.get("request")]}


def display_full(status, plan=None, decision=None, applied=None):
    """Describe the actual full-charge command state, like display()."""
    plan, decision, applied = plan or {}, decision or {}, applied or {}
    state = status.get("state", "disabled")
    if status.get("request"):
        if not plan or plan.get("balance_deferred"):
            state = "deferred"
        elif plan.get("balance_now"):
            state = "active" if decision.get("rule") in ("balance", "soc_limit") and applied.get("intent") == decision.get("intent") else "paused"
    return FULL_MESSAGES.get(state, "")


def settings(battery):
    raw = battery.get("balance") or {}
    def number(key, default, low, high):
        value = float(raw.get(key, default))
        if not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"battery.balance.{key} outside {low}..{high}")
        return value
    if not isinstance(raw, dict):
        raise ValueError("battery.balance must be a mapping")
    entities = raw.get("module_entities") or []
    if not isinstance(entities, list) or any(not isinstance(e, str) or not e.startswith("sensor.") for e in entities) or len(set(entities)) != len(entities):
        raise ValueError("battery.balance.module_entities must be unique HA sensor IDs")
    return {"enabled": raw.get("enabled") is True,
            "spread_pct": number("spread_pct", 5, 0.1, 100),
            "target_soc": number("target_soc", 100, 50, 100),
            "hold_minutes": number("hold_minutes", 120, 15, 240),
            "confirm_minutes": number("confirm_minutes", 5, 1, 60),
            "min_interval_days": number("min_interval_days", 7, 1, 365),
            "standby_dwell_verified": raw.get('standby_dwell_verified') is True,
            "full_charge_verified": raw.get('full_charge_verified') is True,
            "module_entities": entities}


def ha_modules(entities):
    """Explicit HA SOC sensors (0..100%), usable with any battery brand/driver."""
    import homeassistant
    from datetime import datetime
    out = {}
    for entity in entities:
        raw = homeassistant._states_cache.get(entity) or {}
        try:
            stamp = datetime.fromisoformat((raw.get("last_reported") or raw["last_updated"]).replace("Z", "+00:00"))
            if stamp.utcoffset() is None:
                continue
            out[entity] = {"soc_pct": float(raw["state"]), "sample_at": stamp.timestamp()}
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return out


def observe(saved, modules, cfg, now, permitted=True, active=False):
    """Return (durable state, status). Missing data never triggers/completes.

    A completed attempt is latched until the spread has cleared. A minimum
    interval additionally prevents repeated full charges for unresolved faults.
    Hold time uses consecutive fresh observations; restart/gaps reset the hold.
    """
    state = dict(saved or {})
    status = {"state": "disabled", "request": False, "target_soc": cfg["target_soc"]}
    if not cfg["enabled"] or not permitted:
        state.pop("request_until", None)
        state.pop("hold_since", None)
        state.pop("candidate_since", None)
        state.pop("started", None)
        state.pop("clear_since", None)
        if not cfg["enabled"]:
            state.pop("modules", None)
        return state, {**status, "state": "unsupported" if cfg["enabled"] and not permitted else "disabled"}
    values = []
    known = set(state.get("modules", [])) | set(modules)
    state["modules"] = sorted(known)
    fresh = len(known) >= 2 and set(modules) == known
    for sample in modules.values():
        try:
            soc, at = float(sample["soc_pct"]), float(sample["sample_at"])
            if not (math.isfinite(soc) and 0 <= soc <= 100 and math.isfinite(at) and 0 <= now - at <= 120):
                fresh = False
            values.append(soc)
        except (KeyError, ValueError, TypeError):
            fresh = False
    if not fresh:
        state.pop("candidate_since", None)
        state.pop("hold_since", None)
        state.pop("clear_since", None)
        return state, {**status, "state": "missing_data"}
    spread = max(values) - min(values)
    if active and state.get("request_until"):
        state["started"] = True
    if state.get("request_until", now + 1) <= now:
        state.update(attempted_at=now, latched=True)
        for key in ("request_until", "hold_since", "started", "candidate_since"):
            state.pop(key, None)
        return state, {**status, "state": "timeout", "spread_pct": round(spread, 2)}
    status.update(spread_pct=round(spread, 2), state="balanced")
    cleared = spread < cfg["spread_pct"] / 2
    if cleared:
        state.setdefault("clear_since", now)
        if now - state["clear_since"] >= cfg["confirm_minutes"] * 60:
            state.pop("latched", None)
            if not state.get("started"):
                state.pop("request_until", None)
        state.pop("candidate_since", None)
    else:
        state.pop("clear_since", None)
    # Natural full charges count too. All modules, not just the aggregate, must
    # remain at the configured target (allowing half a point of sensor rounding).
    if min(values) >= cfg["target_soc"] - 0.5 and not state.get("full_seen"):
        state.setdefault("hold_since", now)
        if now - state["hold_since"] >= cfg["hold_minutes"] * 60:
            state.update(completed_at=now, latched=True, full_seen=True)
            state.pop("request_until", None)
            state.pop("hold_since", None)
            state.pop("started", None)
            return state, {**status, "state": "completed"}
    else:
        state.pop("hold_since", None)
        if min(values) < cfg["target_soc"] - 0.5:
            state.pop("full_seen", None)
    cooldown = now - max(state.get("completed_at", -1e20), state.get("attempted_at", -1e20)) < cfg["min_interval_days"] * 86400
    if spread >= cfg["spread_pct"] and not cooldown and not state.get("latched"):
        state.setdefault("candidate_since", now)
        if now - state["candidate_since"] >= cfg["confirm_minutes"] * 60:
            if not state.get("request_until"):
                state["request_until"] = now + 36 * 3600
    elif spread < cfg["spread_pct"]:
        state.pop("candidate_since", None)
    if state.get("request_until"):
        remaining = max(15, cfg["hold_minutes"] - (now - state.get("hold_since", now)) / 60)
        status.update(state="requested", request=True, hold_slots=math.ceil(remaining / 15),
                      deadline_slots=max(1, math.ceil((state["request_until"] - now) / 900)))
    elif cooldown or state.get("latched"):
        status["state"] = "timeout" if state.get("attempted_at", 0) > state.get("completed_at", 0) else "cooldown"
    elif spread >= cfg["spread_pct"]:
        status["state"] = "confirming"
    return state, status


class Monitor:
    def __init__(self):
        import ew_settings
        self.saved = ew_settings.get("battery_balance_state", {})
        if not isinstance(self.saved, dict):
            self.saved = {}
        # A process restart cannot prove uninterrupted dwell/confirmation.
        self.saved = {k: v for k, v in self.saved.items() if k not in ("hold_since", "candidate_since", "clear_since")}
        self.last_at = None

    def update(self, battery_state, cfg, now, permitted, active=False):
        import ew_settings
        if self.last_at is None or now - self.last_at > 120:
            for key in ("hold_since", "candidate_since", "clear_since"):
                self.saved.pop(key, None)
        self.last_at = now
        entities = cfg["module_entities"]
        if self.saved.get("source_entities", []) != entities:
            self.saved.pop("modules", None)
            self.saved["source_entities"] = list(entities)
        modules = ha_modules(entities) if entities else battery_state.get("modules") or {}
        # A configured sensor that has never reported must not be silently omitted.
        if entities:
            modules = {entity: modules.get(entity, {}) for entity in entities}
        saved, status = observe(self.saved, modules, cfg, now, permitted, active)
        if saved != self.saved:
            try:
                ew_settings.update(battery_balance_state=saved)
            except OSError:
                # Maintenance storage must never disable ordinary battery
                # control or its safety decisions. Do not act on unsaved state.
                return {"request": False, "state": "storage_error"}
            self.saved = saved
        return status


class FullChargeMonitor:
    """Persistent periodic-full-charge state (last proven full charge)."""

    def __init__(self):
        import ew_settings
        self.saved = ew_settings.get("battery_full_charge_state", {})
        if not isinstance(self.saved, dict):
            self.saved = {}
        # Restart cannot prove an uninterrupted dwell that was in progress.
        self.saved.pop("hold_since", None)
        self.last_at = None

    def update(self, battery_state, interval_days, target_soc, now, permitted,
               active=False, blocked_reason=None):
        import ew_settings
        if self.last_at is None or now - self.last_at > 120:
            self.saved.pop("hold_since", None)
        self.last_at = now
        battery_state = battery_state or {}
        saved, status = observe_full_charge(
            self.saved, battery_state.get("soc_pct"),
            battery_state.get("soc_sample_at"), interval_days, target_soc, now,
            permitted, active, blocked_reason)
        if saved != self.saved:
            try:
                ew_settings.update(battery_full_charge_state=saved)
            except OSError:
                return {"request": False, "state": "storage_error",
                        "target_soc": status.get("target_soc"),
                        "interval_days": status.get("interval_days", 0),
                        "last_full_at": status.get("last_full_at"),
                        "next_due_at": status.get("next_due_at"),
                        "next_attempt_at": status.get("next_attempt_at")}
            self.saved = saved
        return status


def display(status, plan=None, decision=None, applied=None):
    """Describe actual command state separately from the future schedule."""
    plan, decision, applied = plan or {}, decision or {}, applied or {}
    state = status["state"]
    if status["request"]:
        if not plan or plan.get("balance_deferred"):
            state = "deferred"
        elif plan.get("balance_now"):
            state = "active" if decision.get("rule") in ("balance", "soc_limit") and applied.get("intent") == decision.get("intent") else "paused"
    return MESSAGES.get(state, "")
