"""#1012: en Husdata-pump som hittats på nätet sparas direkt, utan .env och omstart.

Skriver ``heat_pump.connection.modbus_host`` i house_config.yaml. Tar aldrig över
en annan värmepumpsdrivrutin (aldrig två skrivare): finns redan en annan pump
i konfigurationen säger vi det och ändrar inget.
"""
from __future__ import annotations

import ipaddress

DRIVER = "thermia_husdata"


def validate_ip(ip) -> str:
    try:
        addr = ipaddress.ip_address(str(ip or "").strip())
    except ValueError:
        raise ValueError("invalid_ip")
    if not addr.is_private or addr.is_loopback:
        raise ValueError("invalid_ip")
    return str(addr)


def apply(cfg: dict, ip) -> tuple[dict, str]:
    """(ny config, meddelande). ValueError("invalid_ip"|"other_driver") när inget får ändras."""
    ip = validate_ip(ip)
    cfg = dict(cfg or {})
    hp = dict(cfg.get("heat_pump") or {})
    current = hp.get("driver")
    if hp.get("enabled") and current and current != DRIVER:
        raise ValueError("other_driver")
    conn = dict(hp.get("connection") or {})
    old = conn.get("modbus_host")
    conn.update(modbus_host=ip, modbus_port=int(conn.get("modbus_port") or 502),
                unit_id=int(conn.get("unit_id") or 1))
    hp.update(enabled=True, driver=DRIVER, connection=conn)
    cfg["heat_pump"] = hp
    msg = ("Pumpens adress är bytt till " + ip if old and old != ip else
           "Husdata-pumpen är sparad på " + ip)
    return cfg, msg
