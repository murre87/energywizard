"""#1013: hitta MQTT-brokern via Home Assistant i stället för tomma fält.

Två källor, i den här ordningen:

1. Som HA-tillägg: Supervisorns MQTT-tjänst (``GET http://supervisor/services/mqtt``,
   kräver ``services: [mqtt:want]`` i tilläggets config.yaml). Den ger värd, port,
   användare och lösenord för Mosquitto-tillägget eller den broker HA använder.
2. Annars: HA:s MQTT-integration via websocket ``config_entries/get``. Där finns
   bara integrationens titel, som HA sätter till brokerns adress. Port och
   inloggning syns inte, så användaren fyller i dem själv.

Förslaget sparas aldrig av sig självt: webben visar det med källan och ägaren
trycker "Använd". Lösenordet lämnar aldrig servern; det hämtas igen från
Supervisorn i samma anrop som sparar (``resolve``).
"""
from __future__ import annotations

import os
import re

_HOST = re.compile(r"[A-Za-z0-9.\-:\[\]]{1,253}")

SOURCE_SUPERVISOR = "supervisor"
SOURCE_HA_INTEGRATION = "ha_integration"
SOURCE_HA_HOST_PROBE = "ha_host_probe"


def _valid_host(host) -> str | None:
    host = str(host or "").strip()
    return host if _HOST.fullmatch(host) else None


def _port(value, default=1883) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError):
        return default
    return port if 0 < port < 65536 else default


def supervisor_service(get=None) -> dict | None:
    """Supervisorns MQTT-tjänst, med lösenord. None utanför tillägget eller om ingen finns."""
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        return None
    if get is None:
        import requests
        get = requests.get
    try:
        r = get("http://supervisor/services/mqtt",
                headers={"Authorization": f"Bearer {token}"}, timeout=8)
        if getattr(r, "status_code", 200) != 200:
            return None
        data = (r.json() or {}).get("data") or {}
    except Exception:
        return None
    host = _valid_host(data.get("host"))
    if not host:
        return None
    return {"host": host, "port": _port(data.get("port")),
            "user": str(data.get("username") or "").strip() or None,
            "password": data.get("password") or None,
            "ssl": bool(data.get("ssl"))}


def from_integration(entries) -> dict | None:
    """Brokerns adress ur HA:s MQTT-integration (titeln), om den är laddad."""
    for entry in entries or []:
        if not isinstance(entry, dict) or entry.get("domain", "mqtt") != "mqtt":
            continue
        if entry.get("state") not in (None, "loaded"):
            continue
        host = _valid_host(entry.get("title"))
        if host:
            return {"host": host, "port": None, "user": None, "password": None, "ssl": False}
    return None


def probe_host(host, port=1883, connect=None) -> dict | None:
    """Sista källan (Docker, inget tillägg): svarar något på HA-värden:1883?

    Bara en TCP-anslutning som stängs direkt - inget MQTT-handshake, ingen
    inloggning, inget publiceras. Svarar porten är det med stor sannolikhet
    brokern HA använder (Mosquitto på samma värd), och ägaren får en knapp
    i stället för tomma fält. Användare/lösenord syns inte den här vägen."""
    host = _valid_host(host)
    if not host:
        return None
    port = _port(port)
    if connect is None:
        import socket
        connect = socket.create_connection
    try:
        sock = connect((host, port), timeout=2)
    except Exception:
        return None
    try:
        sock.close()
    except Exception:
        pass
    return {"host": host, "port": port, "user": None, "password": None,
            "ssl": False}


def suggest(ws_result=None, get=None, ha_host=None, connect=None) -> dict | None:
    """Förslag för webben, utan lösenord. ws_result(msg_type, payload) ger HA:s svar."""
    found = supervisor_service(get)
    source = SOURCE_SUPERVISOR
    if not found and ws_result is not None:
        try:
            found = from_integration(ws_result("config_entries/get", {"domain": "mqtt"}))
        except Exception:
            found = None
        source = SOURCE_HA_INTEGRATION
    if not found and ha_host:
        found = probe_host(ha_host, connect=connect)
        source = SOURCE_HA_HOST_PROBE
    if not found:
        return None
    return {"source": source, "host": found["host"], "port": found["port"],
            "user": found["user"], "has_password": bool(found["password"]),
            "ssl": found["ssl"]}


def resolve(get=None) -> dict | None:
    """Supervisorns broker med lösenord, för att spara när ägaren tryckt "Använd"."""
    return supervisor_service(get)
