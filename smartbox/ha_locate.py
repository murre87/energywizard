"""#1013: hitta Home Assistant i Docker-drift och förifyll adressen.

Som tillägg behövs inget: Supervisorn ger adress och token (homeassistant.py,
SUPERVISOR_TOKEN). I Docker letar vi efter HA i lokala nätet:

1. mDNS ``_home-assistant._tcp`` (hörs inte alltid genom Docker-nät).
2. ``homeassistant.local`` och Docker-värden (``host.docker.internal``,
   standardgatewayen) på port 8123.

Varje kandidat bekräftas med ``/manifest.json`` (HA:s frontend, kräver ingen
token). Bara privata adresser provas. Förslaget fylls i fältet, sparas inte, och
länken till tokensidan (``/profile/security``) öppnas av användaren själv.
"""
from __future__ import annotations

import ipaddress
import socket

PORT = 8123


def _private(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, PORT, proto=socket.IPPROTO_TCP)
    except (OSError, UnicodeError):
        return False
    ips = {info[4][0] for info in infos}
    return bool(ips) and all(ipaddress.ip_address(ip.split("%")[0]).is_private for ip in ips)


def _gateway() -> str | None:
    try:
        with open("/proc/net/route", encoding="ascii") as fh:
            for line in fh.readlines()[1:]:
                parts = line.split()
                if len(parts) > 2 and parts[1] == "00000000":
                    return socket.inet_ntoa(bytes.fromhex(parts[2])[::-1])
    except (OSError, ValueError):
        pass
    return None


def candidate_hosts(mdns_ips=()) -> list[str]:
    hosts = [ip for ip in mdns_ips if ip]
    hosts += ["homeassistant.local", "homeassistant", "host.docker.internal"]
    gw = _gateway()
    if gw:
        hosts.append(gw)
    out = []
    for h in hosts:
        if h not in out:
            out.append(h)
    return out


def is_home_assistant(base: str, get=None) -> bool:
    if get is None:
        import requests
        get = requests.get
    try:
        r = get(f"{base}/manifest.json", timeout=2, allow_redirects=False)
        if getattr(r, "status_code", 0) != 200:
            return False
        return "home assistant" in str((r.json() or {}).get("name", "")).lower()
    except Exception:
        return False


def find(mdns_ips=(), get=None, private=_private) -> dict | None:
    """Första bekräftade HA: {url, token_page, source}. None om inget svarar."""
    for host in candidate_hosts(mdns_ips):
        if not private(host):
            continue
        base = f"http://{host}:{PORT}"
        if is_home_assistant(base, get):
            return {"url": base, "token_page": f"{base}/profile/security",
                    "source": "mDNS" if host in mdns_ips else "lokala nätet"}
    return None
