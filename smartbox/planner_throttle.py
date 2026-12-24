"""Glesare planeraranrop (planner-lärdom 6, Emil 2026-12-23).

Planeraren anropades varje minut (~1440/dygn och hus) även när ingenting
som påverkar planen hade ändrats. Regeln här: anropa högst var femte
minut så länge det materiella läget är oförändrat, men direkt när pris
eller laddnivå (SOC) ändras - och likaså när annat som styr beslutet
ändras materiellt (temperaturer, sol, säkringsutrymme, manuella val).

A/B-flagga, skuggläge först för Emil+Anton:
  EW_PLANNER_THROTTLE=off      som förut, anrop varje varv (standard)
  EW_PLANNER_THROTTLE=compare  skugga: anropa ändå varje varv, men räkna
                               hur många anrop som hade kunnat hoppas över
                               och om beslutet hade blivit detsamma
  EW_PLANNER_THROTTLE=on       skarpt: återanvänd senaste beslutet
Samma val kan sättas i inställningarna som planner_throttle_ab.
Utan uttryckligt val kör hus med premium_admin (Emil) compare, alla
andra off - ingen användares styrning ändras av den här PR:en.
Anton slås på med planner_throttle_ab="compare" i hans inställningar.

Den lokala motorn och säkerhetsspärrarna körs varje varv som förut;
det här glesar bara anropet till planeringens process/molnet.
"""
import hashlib
import json
import os

INTERVAL_S = 300.0          # var femte minut när läget är oförändrat
MODES = ("off", "compare", "on")

# Fält som styr beslutet. Pris och SOC är Emils uttryckliga direktvillkor;
# resten är det som annars hade gjort ett återanvänt beslut inaktuellt.
_PRICE_FIELDS = ("current_price", "dynamic_limit")
_PRICE_LISTS = ("all_prices", "all_prices_tou", "prices_tomorrow_tou")
_TEMP_FIELDS = ("indoor_temp", "indoor_low2", "outdoor_temp", "water_temp",
                "spa_temp", "forward_temp")
_FLAG_FIELDS = ("away_mode_active", "away_recovering", "spa_should_heat_now",
                "spa_target_scheduled_active", "sun_day", "has_spa",
                "has_heat_pump", "indoor_sensors_missing")
_LIMIT_FIELDS = ("ev_fuse_cap_a", "ev_load_cap_a", "max_fuse_a",
                 "current_solar_limit_pct", "current_target_limit")


def mode(environ=None, get=None):
    """Flaggan: miljön vinner, sedan inställningen, sedan admin-skugga."""
    environ = os.environ if environ is None else environ
    raw = str(environ.get("EW_PLANNER_THROTTLE", "") or "").strip().lower()
    if raw in MODES:
        return raw
    if get is None:
        try:
            import ew_settings
            get = ew_settings.get
        except Exception:
            get = lambda _k: None
    try:
        saved = str(get("planner_throttle_ab") or "").strip().lower()
        if saved in MODES:
            return saved
        if get("premium_admin") is True:
            return "compare"
    except Exception:
        pass
    return "off"


def _round(value, step):
    try:
        return round(float(value) / step) * step
    except (TypeError, ValueError):
        return None


def fingerprint(state) -> str:
    """Materiellt läge som hash. SOC avrundas till hela procent (en
    tiondels procent under laddning är ingen ny plan), temperaturer
    till en halv grad, soleffekt till 500 W. Pris är exakt: en
    prisändring ska alltid ge ett direkt anrop."""
    state = state if isinstance(state, dict) else {}
    parts = {}
    for key in _PRICE_FIELDS:
        v = state.get(key)
        parts[key] = round(float(v), 4) if isinstance(v, (int, float)) \
            and not isinstance(v, bool) else v
    for key in _PRICE_LISTS:
        v = state.get(key)
        if isinstance(v, (list, tuple)):
            parts[key] = [round(float(x), 4) if isinstance(x, (int, float))
                          and not isinstance(x, bool) else x for x in v]
    parts["battery_soc"] = _round(state.get("battery_soc"), 1.0)
    for car in state.get("car_ids") or []:
        parts[f"{car}_soc"] = _round(state.get(f"{car}_soc"), 1.0)
        for suffix in ("connected", "plugged", "charge_completed",
                       "force_amps", "force_phases", "hold", "grid_allowed"):
            parts[f"{car}_{suffix}"] = state.get(f"{car}_{suffix}")
    for key in _TEMP_FIELDS:
        parts[key] = _round(state.get(key), 0.5)
    for key in _FLAG_FIELDS + _LIMIT_FIELDS:
        parts[key] = state.get(key)
    parts["pv_power_w"] = _round(state.get("pv_power_w"), 500.0)
    parts["house_load_a"] = _round(state.get("house_load_a"), 2.0)
    parts["ev_power_kw"] = _round(state.get("ev_power_kw"), 1.0)
    parts["solar_order"] = state.get("solar_order")
    raw = json.dumps(parts, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


class Throttle:
    """Beslutar om planeraren ska anropas det här varvet."""

    def __init__(self, interval_s=INTERVAL_S):
        self.interval_s = float(interval_s)
        self._last_call_at = None
        self._last_fingerprint = None
        self.stats = {"calls": 0, "reused": 0, "would_skip": 0,
                      "compare_same": 0, "compare_diff": 0}

    def should_call(self, state, now):
        """True vid första varvet, vid materiell ändring (pris/SOC m.m.)
        eller när intervallet gått. Annars False: planen är oförändrad."""
        if self._last_call_at is None:
            return True
        if fingerprint(state) != self._last_fingerprint:
            return True
        return now - self._last_call_at >= self.interval_s

    def note_call(self, state, now):
        self._last_call_at = now
        self._last_fingerprint = fingerprint(state)
        self.stats["calls"] += 1

    def note_reused(self):
        self.stats["reused"] += 1

    def note_compare(self, same_decision):
        """Skuggläget: anropet gjordes ändå; hade det kunnat hoppas över
        med samma beslut?"""
        self.stats["would_skip"] += 1
        self.stats["compare_same" if same_decision else "compare_diff"] += 1
