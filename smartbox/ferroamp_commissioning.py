"""Ferroamp EnergyHub: driftsättning från webben i stället för handskriven YAML (#1049).

Kortet i Inställningar skriver bara batteri-sektionen (och solens Modbus-adress om
solen redan är ferroamp_modbus). Styrning kräver samma uttryckliga intyg som YAML-vägen:
standardläget (Modbus) eller MQTT-styrningen verifierad på plats, och att inget annat
system styr batteriet. Utan alla intyg blir läget "samarbete" (läs bara). Motorns
globala skuggläge gäller alltid först: drivrutinen skriver inget skarpt förrän
installationen själv lämnar skuggläget, och live_control_confirmed sätts aldrig härifrån.
"""
from __future__ import annotations

import ipaddress
import re
from copy import deepcopy

TRANSPORTS = ("modbus", "mqtt")
_HOST = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")


def _valid_host(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return bool(_HOST.match(host)) and "XXX" not in host.upper()


def status(cfg: dict) -> dict:
    """Vad kortet visar: finns en Ferroamp, adress, transport och vilka intyg som är gjorda."""
    bat = (cfg or {}).get("battery") or {}
    present = isinstance(bat, dict) and bat.get("driver") == "ferroamp_modbus"
    if not present:
        # Plug-and-play (Emil 2026-12-18): kortet visas bara när Ferroamp
        # faktiskt finns i huset (solen är samma EnergyHub). "Inget batteri"
        # är inte ett fynd - hus utan Ferroamp ska aldrig se märket.
        # Den som har en EnergyHub men inget i configen ännu når kortet via
        # "Lägg till utrustning" i Sök i mitt hem, som öppnar det uttryckligen.
        sol = (cfg or {}).get("solar") or {}
        return {"present": False,
                "offer": isinstance(sol, dict) and sol.get("driver") == "ferroamp_modbus"}
    transport = str(bat.get("command_transport") or "modbus")
    verified = bool(bat.get("default_mode_verified") if transport == "modbus" else bat.get("mqtt_control_verified"))
    exclusive = bool(bat.get("exclusive_owner_confirmed"))
    control = str(bat.get("control", "samarbete")).strip().lower()
    return {
        "present": True,
        "host": str((bat.get("modbus") or {}).get("host") or ""),
        "mqtt_host": str((bat.get("mqtt") or {}).get("host") or ""),
        "transport": transport,
        "control": control,
        "default_mode_verified": bool(bat.get("default_mode_verified")),
        "mqtt_control_verified": bool(bat.get("mqtt_control_verified")),
        "exclusive_owner_confirmed": exclusive,
        "live_control_confirmed": bool(bat.get("live_control_confirmed")),
        # Drivrutinen släpper bara igenom skrivningar när allt detta stämmer.
        "can_control": control == "styr" and verified,
        "hardware_verified": False,
    }


def apply(cfg: dict, form: dict) -> tuple[dict, str | None]:
    """Ny config med kortets val, eller (oförändrad config, felmeddelande).

    form: host, transport (modbus|mqtt), mqtt_host (vid mqtt), control (styr|samarbete),
    default_mode_verified, mqtt_control_verified, exclusive_owner_confirmed (bool)."""
    cfg = deepcopy(cfg or {})
    form = form if isinstance(form, dict) else {}
    host = str(form.get("host") or "").strip()
    if not host or not _valid_host(host):
        return cfg, "Ange EnergyHubens IP-adress eller värdnamn."
    transport = str(form.get("transport") or "modbus")
    if transport not in TRANSPORTS:
        return cfg, "Välj Modbus eller MQTT."
    mqtt_host = str(form.get("mqtt_host") or "").strip()
    if transport == "mqtt" and (not mqtt_host or not _valid_host(mqtt_host)):
        return cfg, "Ange MQTT-brokerns adress."
    want = str(form.get("control") or "samarbete").strip().lower()
    if want not in ("styr", "samarbete"):
        return cfg, "Välj styr eller läs bara."
    default_ok = form.get("default_mode_verified") is True
    mqtt_ok = form.get("mqtt_control_verified") is True
    exclusive = form.get("exclusive_owner_confirmed") is True
    verified = default_ok if transport == "modbus" else mqtt_ok
    if want == "styr" and not (verified and exclusive):
        return cfg, ("Styrning kräver att du verifierat " +
                     ("standardläget (Modbus)" if transport == "modbus" else "MQTT-styrningen") +
                     " på plats och att inget annat system styr batteriet.")

    old = cfg.get("battery") if isinstance(cfg.get("battery"), dict) else {}
    same = old.get("driver") == "ferroamp_modbus"
    if not same and old.get("enabled") and old.get("driver"):
        return cfg, "Ett annat batteri är redan inställt. Byt det i installationsguiden först."
    bat = deepcopy(old) if same else {}
    bat["enabled"] = True
    bat["driver"] = "ferroamp_modbus"
    bat["control"] = want
    bat["command_transport"] = transport
    modbus = dict(bat.get("modbus") or {}) if same else {}
    modbus["host"] = host
    modbus.setdefault("port", 502)
    modbus.setdefault("unit_id", 1)
    bat["modbus"] = modbus
    if transport == "mqtt":
        mqtt = dict(bat.get("mqtt") or {})
        mqtt.update(host=mqtt_host)
        mqtt.setdefault("port", 1883)
        mqtt.setdefault("username_env", "FERROAMP_MQTT_USERNAME")
        mqtt.setdefault("password_env", "FERROAMP_MQTT_PASSWORD")
        bat["mqtt"] = mqtt
    bat["default_mode_verified"] = default_ok
    bat["mqtt_control_verified"] = mqtt_ok
    bat["exclusive_owner_confirmed"] = exclusive
    # Skarp styrning i skuggläge är ett eget beslut på plats - aldrig från kortet.
    bat["live_control_confirmed"] = bool(old.get("live_control_confirmed")) if same and want == "styr" else False
    if want != "styr":
        bat["live_control_confirmed"] = False
    for key, default in (("capacity_kwh", 10), ("reserve_soc", 20), ("max_soc", 100), ("max_power_w", 3000)):
        bat.setdefault(key, default)
    cfg["battery"] = bat

    sol = cfg.get("solar")
    if isinstance(sol, dict) and sol.get("driver") == "ferroamp_modbus":
        sol_modbus = dict(sol.get("modbus") or {})
        sol_modbus.update(host=host)
        sol_modbus.setdefault("port", 502)
        sol_modbus.setdefault("unit_id", 1)
        sol["modbus"] = sol_modbus
    return cfg, None
