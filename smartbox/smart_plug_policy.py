"""Owner-facing smart-plug policy (#217). Validates enrollment; never switches a plug.

The price/standby/presence controllers stay in smart_plugs.py and
plug_presence.py. This module only reads and writes the house_config
``smart_plugs`` block so Settings can enroll plugs without YAML.
Locks, alarms and garage doors are never enrolled.
"""
from __future__ import annotations

import math
import re

import plug_presence
import smart_plugs

_SWITCH = re.compile(r"switch\.[a-z0-9_]+")
_SENSOR = re.compile(r"sensor\.[a-z0-9_]+")
_PRESENCE = re.compile(r"(?:binary_sensor|input_boolean|device_tracker|person)\.[a-z0-9_]+")
_VACATION = re.compile(r"(?:binary_sensor|input_boolean)\.[a-z0-9_]+")
_FORBIDDEN = re.compile(r"(?:^|[._])(?:lock|larm|alarm|garage|las)(?:[._]|$)", re.I)

MAX_DEVICES = 32


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _number(raw, default=None):
    if raw is None or raw == "":
        return default
    if isinstance(raw, bool):
        raise ValueError("Ogiltigt tal")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ValueError("Ogiltigt tal")
    if not math.isfinite(value):
        raise ValueError("Ogiltigt tal")
    return value


def _flag(raw, default=False):
    if raw is None:
        return default
    if raw is True or raw is False:
        return raw
    raise ValueError("Ogiltigt ja/nej-värde")


def _text(raw):
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise ValueError("Ogiltig text")
    return raw.strip()


def forbidden_switch(entity):
    """True when the switch name is a lock, alarm or garage — never enrolled."""
    if not isinstance(entity, str) or "." not in entity:
        return False
    name = entity.split(".", 1)[1]
    return bool(_FORBIDDEN.search(name))


def empty_policy():
    return {
        "enabled": False,
        "home": "",
        "away_minutes": 15,
        "vacation": "",
        "devices": [],
    }


def public_policy(cfg):
    """Safe view of the stored block. Unknown keys are dropped."""
    out = empty_policy()
    if not isinstance(cfg, dict):
        return out
    out["enabled"] = cfg.get("enabled") is True
    home = cfg.get("home")
    out["home"] = home.strip() if isinstance(home, str) else ""
    vacation = cfg.get("vacation")
    out["vacation"] = vacation.strip() if isinstance(vacation, str) else ""
    minutes = cfg.get("away_minutes", 15)
    out["away_minutes"] = minutes if _finite(minutes) else 15
    devices = cfg.get("devices") if isinstance(cfg.get("devices"), list) else []
    for item in devices[:MAX_DEVICES]:
        if not isinstance(item, dict):
            continue
        switch = item.get("switch")
        row = {
            "switch": switch.strip() if isinstance(switch, str) else "",
            "enabled": item.get("enabled") is True,
            "nonessential": item.get("nonessential") is True,
            "always_on": item.get("always_on") is True,
            "off_above": item.get("off_above") if _finite(item.get("off_above")) else None,
            "restore_below": item.get("restore_below") if _finite(item.get("restore_below")) else None,
            "min_on_minutes": item.get("min_on_minutes", 15) if _finite(item.get("min_on_minutes", 15)) else 15,
            "min_off_minutes": item.get("min_off_minutes", 15) if _finite(item.get("min_off_minutes", 15)) else 15,
            "power": item.get("power").strip() if isinstance(item.get("power"), str) else "",
            "standby_below_w": item.get("standby_below_w", 5) if _finite(item.get("standby_below_w", 5)) else 5,
            "standby_minutes": item.get("standby_minutes", 30) if _finite(item.get("standby_minutes", 30)) else 30,
            "standby_off": item.get("standby_off") is True,
            "occupied": item.get("occupied").strip() if isinstance(item.get("occupied"), str) else "",
            "unoccupied_minutes": item.get("unoccupied_minutes", 15) if _finite(item.get("unoccupied_minutes", 15)) else 15,
            "away": item.get("away") is True,
            "vacation": item.get("vacation") is True,
            "presence_off": item.get("presence_off") is True,
        }
        out["devices"].append(row)
    return out


def normalize(body):
    """Return a house_config smart_plugs dict, or raise ValueError with a Swedish reason."""
    if not isinstance(body, dict):
        raise ValueError("Ogiltig smartkontakt-policy")
    enabled = _flag(body.get("enabled"), False)
    home = _text(body.get("home"))
    vacation = _text(body.get("vacation"))
    away_minutes = _number(body.get("away_minutes"), 15)
    if home and not _PRESENCE.fullmatch(home):
        raise ValueError("Hemma-givaren ska vara person, device_tracker, binary_sensor eller input_boolean")
    if vacation and not _VACATION.fullmatch(vacation):
        raise ValueError("Semester-givaren ska vara binary_sensor eller input_boolean")
    if home and (not _finite(away_minutes) or not 5 <= away_minutes <= 1440):
        raise ValueError("Borta-väntan ska vara 5–1440 minuter")
    raw_devices = body.get("devices")
    if raw_devices is None:
        raw_devices = []
    if not isinstance(raw_devices, list) or len(raw_devices) > MAX_DEVICES:
        raise ValueError("Högst 32 smarta kontakter kan skrivas in")
    devices = []
    seen = set()
    for item in raw_devices:
        if not isinstance(item, dict):
            raise ValueError("Ogiltig smart kontakt")
        switch = _text(item.get("switch")).lower()
        if not switch:
            raise ValueError("Varje kontakt behöver ett switch-id, till exempel switch.lampa")
        if not _SWITCH.fullmatch(switch):
            raise ValueError("Kontakten ska vara switch.namn med bara små bokstäver, siffror och _")
        if forbidden_switch(switch):
            raise ValueError("Lås, larm och garage skrivs aldrig in")
        if switch in seen:
            raise ValueError("Samma kontakt kan inte skrivas in två gånger")
        seen.add(switch)
        device_enabled = _flag(item.get("enabled"), False)
        nonessential = _flag(item.get("nonessential"), False)
        always_on = _flag(item.get("always_on"), False)
        off_above = _number(item.get("off_above"))
        restore_below = _number(item.get("restore_below"))
        min_on = _number(item.get("min_on_minutes"), 15)
        min_off = _number(item.get("min_off_minutes"), 15)
        power = _text(item.get("power")).lower()
        standby_w = _number(item.get("standby_below_w"), 5)
        standby_m = _number(item.get("standby_minutes"), 30)
        standby_off = _flag(item.get("standby_off"), False)
        occupied = _text(item.get("occupied"))
        unoccupied = _number(item.get("unoccupied_minutes"), 15)
        away = _flag(item.get("away"), False)
        follow_vacation = _flag(item.get("vacation"), False)
        presence_off = _flag(item.get("presence_off"), False)
        if device_enabled and not nonessential:
            raise ValueError("Kryssa i att kontakten inte är nödvändig innan den skrivs in")
        if device_enabled and always_on:
            raise ValueError("En kontakt som alltid ska vara på kan inte styras")
        if off_above is None or restore_below is None:
            raise ValueError("Ange pris för att stänga av och pris för att slå på igen")
        if restore_below >= off_above:
            raise ValueError("På-priset måste vara lägre än av-priset")
        if not 5 <= min_on <= 1440 or not 5 <= min_off <= 1440:
            raise ValueError("Minsta på- och av-tid ska vara 5–1440 minuter")
        if power:
            if not _SENSOR.fullmatch(power):
                raise ValueError("Effektsensorn ska vara sensor.namn")
            if not 0 < standby_w <= 100 or not 5 <= standby_m <= 1440:
                raise ValueError("Standby-gränsen ska vara över 0 och högst 100 W, väntan 5–1440 minuter")
        elif standby_off:
            raise ValueError("Standby-avstängning kräver en effektsensor")
        if occupied:
            if not _PRESENCE.fullmatch(occupied):
                raise ValueError("Rumsgivaren ska vara binary_sensor, input_boolean, device_tracker eller person")
            if not 5 <= unoccupied <= 1440:
                raise ValueError("Tomt-rum-väntan ska vara 5–1440 minuter")
        if away and not home:
            raise ValueError("Borta-styrning kräver en hemma-givare för huset")
        if follow_vacation and not vacation:
            raise ValueError("Semester-styrning kräver en semester-givare för huset")
        if presence_off and not occupied and not away and not follow_vacation:
            raise ValueError("Frånvaro-avstängning kräver rum, borta eller semester")
        row = {
            "switch": switch,
            "enabled": device_enabled,
            "nonessential": nonessential,
            "always_on": always_on,
            "off_above": off_above,
            "restore_below": restore_below,
            "min_on_minutes": min_on,
            "min_off_minutes": min_off,
        }
        if power:
            row["power"] = power
            row["standby_below_w"] = standby_w
            row["standby_minutes"] = standby_m
            row["standby_off"] = standby_off
        if occupied:
            row["occupied"] = occupied
            row["unoccupied_minutes"] = unoccupied
        if away:
            row["away"] = True
        if follow_vacation:
            row["vacation"] = True
        if presence_off:
            row["presence_off"] = True
        devices.append(row)
    policy = {"enabled": enabled, "devices": devices}
    if home:
        policy["home"] = home
        policy["away_minutes"] = away_minutes
    if vacation:
        policy["vacation"] = vacation
    if enabled:
        try:
            smart_plugs.Controller(policy)
        except ValueError as exc:
            raise ValueError("Policyn går inte att använda: " + str(exc)) from exc
        try:
            plug_presence.Watch(policy)
        except ValueError as exc:
            raise ValueError("Närvaron går inte att använda: " + str(exc)) from exc
    return policy
