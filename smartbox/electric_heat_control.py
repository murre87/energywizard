"""Prisstyrning av direktel och luft-luft via HA climate (#431, #926).

Av tills electric_heat.enabled är true. Varje zon är en climate-entitet med
lägsta och högsta börvärde. Dyrt blir lägsta, billigt och kraftigt
solöverskott blir högsta, med samma hysteres som värmepumpens grundläge.
Ett schema går före priset. Bortaläge går före schemat och sätter lägsta.
Sommarläge lagrar inte värme: billigt och solöverskott ger också lägsta,
schemat gäller ändå.

control måste vara true för att något ska skrivas. Annars loggas börvärdet
som en skuggåtgärd. Saknat pris, prisreserv (gårdagens profil) eller gråzon
utan tidigare läge lämnar börvärdet orört. Effekten, när en givare finns,
förklaras i lastnedbrytningen.

#926: varje zon har kind direct (element/golvvärme, t.ex. Nobö) eller
air_air (luft-luft, även Broadlink + SmartIR som climate). När börvärdet
ska värma aktivt (> min_c) sätts hvac_mode heat först om entiteten står i
annat läge (off/cool/dry/fan) - annars värmer ett börvärde ingenting.
Premiumplaneringens förvärmningsmål (planner_targets) kläms alltid till
komfortbandet här i Core; schema/borta/sommar går före planeringen och
enkel prisstyrning är reserven utan planner. Effekttaket är lokalt:
fuse_headroom_w är lediga watt mot huvudsäkringen. En höjning som inte
ryms (zonens rated_w) väntar i stället för att alla zoner slår på
samtidigt på billig el, och är taket redan överskridet sänks zonerna
till min_c (aldrig under) tills det finns plats igen.
"""
import math
import re
from datetime import datetime

_CLIMATE = re.compile(r"climate\.[a-z0-9_]{1,128}\Z")
_POWER = re.compile(r"sensor\.[a-z0-9_]{1,128}\Z")
_CLOCK = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9])\Z")
SOLAR_SURPLUS_W = -1500
DEADBAND_C = 0.2
_MIN_C, _MAX_C = 5.0, 35.0


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _clock(value):
    match = _CLOCK.fullmatch(str(value or "").strip())
    if not match:
        return None
    return int(match.group(1)) * 60 + int(match.group(2))


def _window(item):
    if not isinstance(item, dict):
        return None
    start, end = _clock(item.get("start")), _clock(item.get("end"))
    temp = item.get("temp_c")
    days = item.get("days")
    if start is None or end is None or start == end or not _finite(temp):
        return None
    if days is None:
        days = list(range(7))
    if not isinstance(days, list) or not days or any(not isinstance(d, int) or isinstance(d, bool) or d < 0 or d > 6 for d in days):
        return None
    return {"start": start, "end": end, "temp_c": float(temp), "days": set(days)}


def _covers(window, now):
    if now.weekday() not in window["days"]:
        return False
    minute = now.hour * 60 + now.minute
    if window["start"] < window["end"]:
        return window["start"] <= minute < window["end"]
    return minute >= window["start"] or minute < window["end"]


def zones(config):
    """Giltiga zoner. Ogiltiga poster hoppas över, motorn fortsätter."""
    if not isinstance(config, dict) or config.get("enabled") is not True:
        return []
    raw = config.get("zones")
    if not isinstance(raw, list):
        return []
    out, seen = [], set()
    for item in raw:
        if len(out) >= 16 or not isinstance(item, dict):
            continue
        entity = str(item.get("entity") or "")
        if not _CLIMATE.fullmatch(entity) or entity in seen:
            continue
        low, high = item.get("min_c"), item.get("max_c")
        if not _finite(low) or not _finite(high) or not _MIN_C <= float(low) < float(high) <= _MAX_C:
            continue
        power = item.get("power")
        power = str(power) if isinstance(power, str) and _POWER.fullmatch(power) else None
        name = str(item.get("name") or entity).strip().replace("\n", " ")[:40] or entity
        schedule = [w for w in (_window(x) for x in (item.get("schedule") or [])) if w]
        kind = str(item.get("kind") or "direct").strip().lower().replace("-", "_")
        kind = "air_air" if kind in ("air_air", "luft_luft", "heat_pump", "ac") else "direct"
        rated = item.get("rated_w")
        rated = float(rated) if _finite(rated) and 50 <= float(rated) <= 20000 else None
        room = str(item.get("room") or item.get("area") or "").strip().replace("\n", " ")[:40]
        seen.add(entity)
        out.append({"entity": entity, "name": name, "min_c": float(low), "max_c": float(high),
                    "power": power, "schedule": schedule, "kind": kind,
                    "rated_w": rated, "room": room})
    return out


def loads(config):
    """Effekten som lastnedbrytningen får förklara. Samma givare räknas en gång."""
    out, seen = [], set()
    for zone in zones(config):
        if not zone["power"] or zone["power"] in seen:
            continue
        seen.add(zone["power"])
        out.append({"name": zone["name"], "entities": [zone["power"]]})
    return out


def _clamp(zone, temp):
    return min(zone["max_c"], max(zone["min_c"], temp))


def target_for(zone, now, mode, solar, summer, away, planner_target=None):
    """(börvärde, orsak) eller (None, None) när inget ska ändras."""
    if not isinstance(now, datetime):
        return None, None
    if away:
        return zone["min_c"], "borta"
    for window in zone["schedule"]:
        if _covers(window, now):
            return _clamp(zone, window["temp_c"]), "schema"
    if summer:
        return zone["min_c"], "sommar"
    if _finite(planner_target):
        return _clamp(zone, float(planner_target)), "förvärmning"
    if mode not in ("CHEAP", "EXPENSIVE"):
        return None, None
    if solar and mode == "EXPENSIVE":
        return zone["max_c"], "solöverskott"
    if mode == "CHEAP":
        return zone["max_c"], "billigt"
    return zone["min_c"], "dyrt"


class Controller:
    def __init__(self, config):
        self.zones = zones(config)
        self.control = isinstance(config, dict) and config.get("control") is True and bool(self.zones)
        self.mode = None
        self._sent = {}          # entity -> (mål, tid) spam-skydd vid okänt börvärde

    def _mode(self, price, limit, hysteresis, comfort_below_price=None, day_strategy_mode=None):
        if not _finite(price) or not _finite(limit):
            return None
        hyst = hysteresis if _finite(hysteresis) and hysteresis >= 0 else 0.10
        if price <= limit - hyst:
            self.mode = "CHEAP"
        elif price >= limit + hyst:
            self.mode = "EXPENSIVE"
        # #1296: samma komfortregel som värmepumpen. Billig dag eller lågt
        # absolut pris sänker inte elvärmen bara för att kvarten är relativt dyr.
        if day_strategy_mode == "comfort" or (
                _finite(comfort_below_price) and comfort_below_price > 0 and price <= comfort_below_price):
            self.mode = "CHEAP"
        return self.mode

    def tick(self, now, price, limit, hysteresis, avg_net, summer, away, fallback, read, write, record, shadow,
             planner_targets=None, fuse_headroom_w=None, read_mode=None, write_mode=None,
             comfort_below_price=None, day_strategy_mode=None):
        """read(entity) -> börvärde eller None. write/record bara vid verklig skillnad.

        planner_targets: {entity: °C} från premiumplaneringen (kläms till bandet).
        fuse_headroom_w: lediga watt mot huvudsäkringen, None = okänt (ingen spärr).
        read_mode/write_mode: hvac_mode-läsning/-skrivning (heat sätts vid aktiv värme).
        """
        if not self.zones or fallback:
            return []
        mode = self._mode(price, limit, hysteresis, comfort_below_price, day_strategy_mode)
        solar = _finite(avg_net) and avg_net < SOLAR_SURPLUS_W
        targets = planner_targets if isinstance(planner_targets, dict) else {}
        headroom = float(fuse_headroom_w) if _finite(fuse_headroom_w) else None
        done = []
        for zone in self.zones:
            target, reason = target_for(zone, now, mode, solar, bool(summer), bool(away),
                                        targets.get(zone["entity"]))
            if target is None:
                continue
            try:
                current = read(zone["entity"])
            except Exception:
                current = None
            raising = target > zone["min_c"] + DEADBAND_C and (
                not _finite(current) or float(current) < target - DEADBAND_C)
            if headroom is not None and headroom < 0 and target > zone["min_c"]:
                target, reason, raising = zone["min_c"], "effekttak", False
            elif headroom is not None and raising and zone.get("rated_w"):
                if zone["rated_w"] > headroom:
                    record("Elvärme", f"{zone['entity']} väntar på effekttaket "
                                       f"({zone['rated_w']:.0f} W behövs, {max(headroom, 0):.0f} W ledigt)")
                    continue
                headroom -= zone["rated_w"]
            hvac = None
            if target > zone["min_c"] + DEADBAND_C and callable(read_mode):
                try:
                    hvac = read_mode(zone["entity"])
                except Exception:
                    hvac = None
            need_heat_mode = isinstance(hvac, str) and hvac not in ("heat", "unavailable", "unknown")
            if _finite(current) and abs(float(current) - target) < DEADBAND_C and not need_heat_mode:
                continue
            if not _finite(current) and not need_heat_mode:
                # Okänt börvärde: samma mål skickas högst var 15:e minut,
                # annars skrivs det varje varv för evigt mot en död givare.
                prev = self._sent.get(zone["entity"])
                if prev and abs(prev[0] - target) < DEADBAND_C:
                    try:
                        if (now - prev[1]).total_seconds() < 900:
                            continue
                    except (TypeError, AttributeError):
                        pass
            detail = f"{zone['entity']} {target:.1f} °C ({reason})"
            if self.control and not shadow:
                try:
                    if need_heat_mode and callable(write_mode):
                        if write_mode(zone["entity"], "heat") is False:
                            continue
                        detail += f", läge {hvac}→heat"
                    if not (_finite(current) and abs(float(current) - target) < DEADBAND_C):
                        if write(zone["entity"], target) is False:
                            continue
                except Exception:
                    continue
            else:
                if need_heat_mode:
                    detail += f", skulle sätta läge {hvac}→heat"
                record("Elvärme", detail)
            self._sent[zone["entity"]] = (target, now)
            done.append(detail)
        return done


def planner_zones(config, read_current=None):
    """Zonerna som planeringen får se (#926): band, typ, effekt och schema.

    Inga entitetshemligheter - entity är nyckeln målet kommer tillbaka på.
    """
    out = []
    for zone in zones(config):
        current = None
        if callable(read_current):
            try:
                value = read_current(zone["entity"])
                current = float(value) if _finite(value) else None
            except Exception:
                current = None
        out.append({"entity": zone["entity"], "kind": zone["kind"], "current_c": current,
                    "min_c": zone["min_c"], "max_c": zone["max_c"],
                    "rated_w": zone["rated_w"],
                    "schedule": [{"start": f"{w['start'] // 60:02d}:{w['start'] % 60:02d}",
                                  "end": f"{w['end'] // 60:02d}:{w['end'] % 60:02d}",
                                  "temp_c": w["temp_c"], "days": sorted(w["days"])}
                                 for w in zone["schedule"]]})
    return out
