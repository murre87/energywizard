"""#1021: en enhet med egen IP som bytt adress hittas på MAC, serienummer
eller samma bekräftade signatur.

Adressen skrivs aldrig om i tysthet. Sökningen föreslår en ny adress,
ägaren byter med ett tryck. Flera träffar gissas inte. PUMP_IP i miljön
vinner över husfilen, samma regel som motorn redan följer.
"""
from __future__ import annotations

import ipaddress
import os
import re
import socket
from concurrent.futures import ThreadPoolExecutor

_MAC = re.compile(r"^[0-9a-f]{2}(?::[0-9a-f]{2}){5}$")
_UNSET = {"", "none", "null"}


def norm_mac(value) -> str:
    text = re.sub(r"[^0-9a-f]", "", str(value or "").lower())
    if len(text) != 12:
        return ""
    mac = ":".join(text[i:i + 2] for i in range(0, 12, 2))
    return mac if _MAC.match(mac) and mac != "00:00:00:00:00:00" else ""


def norm_serial(value) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def clean_host(value) -> str | None:
    host = str(value or "").strip()
    if host.lower() in _UNSET or "XXX" in host:
        return None
    return host or None


def is_private_ip(host) -> bool:
    try:
        addr = ipaddress.ip_address(str(host or "").strip())
    except ValueError:
        return False
    return bool(addr.is_private and not addr.is_loopback)


def validate_ip(ip) -> str:
    host = str(ip or "").strip()
    if not is_private_ip(host):
        raise ValueError("invalid_ip")
    return str(ipaddress.ip_address(host))


def _port(value, default: int) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError):
        return default
    return port if 1 <= port <= 65535 else default


def _identity(section: dict | None) -> dict:
    section = section or {}
    conn = section.get("connection") if isinstance(section.get("connection"), dict) else {}
    modbus = section.get("modbus") if isinstance(section.get("modbus"), dict) else {}
    mqtt = section.get("mqtt") if isinstance(section.get("mqtt"), dict) else {}
    ftw = section.get("ftw") if isinstance(section.get("ftw"), dict) else {}
    mac = (norm_mac(section.get("mac") or conn.get("mac") or modbus.get("mac")
                    or mqtt.get("mac") or ftw.get("mac")))
    serial = (section.get("serial") or conn.get("serial") or modbus.get("serial")
              or mqtt.get("serial") or ftw.get("serial") or "")
    return {"mac": mac, "serial": str(serial).strip()}


def _endpoint(eid, role, name, host, port, store, path, section=None,
              managed_env=False, driver="") -> dict | None:
    host = clean_host(host)
    if not host:
        return None
    ident = _identity(section)
    return {
        "id": eid, "role": role, "name": name, "host": host,
        "port": _port(port, 502), "store": store, "path": path,
        "mac": ident["mac"], "serial": ident["serial"],
        "managed_env": bool(managed_env), "driver": driver or "",
        "lan": is_private_ip(host),
    }


def endpoints(cfg: dict | None, env: dict | None = None,
              mqtt: dict | None = None) -> list[dict]:
    """Konfigurerade adresser som huset självt pratar med, inte HA-entiteter."""
    cfg = cfg or {}
    environ = os.environ if env is None else env
    out: list[dict] = []

    hp = cfg.get("heat_pump") if isinstance(cfg.get("heat_pump"), dict) else {}
    if hp.get("enabled") is not False:
        driver = str(hp.get("driver") or "")
        conn = hp.get("connection") if isinstance(hp.get("connection"), dict) else {}
        env_ip = clean_host(environ.get("PUMP_IP"))
        if driver == "thermia_husdata" or env_ip or conn.get("modbus_host"):
            host = env_ip or conn.get("modbus_host") or hp.get("host")
            item = _endpoint("heat_pump", "heat_pump", "Värmepumpen", host,
                             conn.get("modbus_port") or hp.get("port") or 502,
                             "config", "heat_pump.connection.modbus_host",
                             hp, managed_env=bool(env_ip), driver=driver)
            if item:
                out.append(item)
        elif driver == "nibe_local" or conn.get("host"):
            item = _endpoint("heat_pump", "heat_pump", "Värmepumpen",
                             conn.get("host") or hp.get("host"),
                             conn.get("port") or 8443, "config",
                             "heat_pump.connection.host", hp, driver=driver)
            if item:
                out.append(item)
        elif driver == "heishamon" or hp.get("host"):
            item = _endpoint("heat_pump", "heat_pump", "Värmepumpen",
                             hp.get("host"), hp.get("port") or 80, "config",
                             "heat_pump.host", hp, driver=driver)
            if item:
                out.append(item)

    for role, name, key in (("battery", "Batteriet", "battery"),
                            ("solar", "Solcellerna", "solar")):
        section = cfg.get(key) if isinstance(cfg.get(key), dict) else {}
        if section.get("enabled") is False:
            continue
        modbus = section.get("modbus") if isinstance(section.get("modbus"), dict) else {}
        ftw = section.get("ftw") if isinstance(section.get("ftw"), dict) else {}
        mqtt_s = section.get("mqtt") if isinstance(section.get("mqtt"), dict) else {}
        if modbus.get("host"):
            item = _endpoint(f"{key}_modbus", role, name, modbus.get("host"),
                             modbus.get("port") or 502, "config",
                             f"{key}.modbus.host", section)
            if item:
                out.append(item)
        if ftw.get("host"):
            item = _endpoint(f"{key}_ftw", role, name, ftw.get("host"),
                             ftw.get("port") or 502, "config",
                             f"{key}.ftw.host", section)
            if item:
                out.append(item)
        if mqtt_s.get("host"):
            item = _endpoint(f"{key}_mqtt", role, name, mqtt_s.get("host"),
                             mqtt_s.get("port") or 1883, "config",
                             f"{key}.mqtt.host", section)
            if item:
                out.append(item)

    broker = mqtt or {}
    mqtt_env = clean_host(environ.get("MQTT_HOST"))
    mqtt_host = mqtt_env or broker.get("host")
    if mqtt_host:
        item = _endpoint("mqtt", "mqtt", "MQTT-brokern", mqtt_host,
                         broker.get("port") or environ.get("MQTT_PORT") or 1883,
                         "settings", "mqtt_host", broker,
                         managed_env=bool(mqtt_env))
        if item:
            out.append(item)

    sensors = cfg.get("sensors") if isinstance(cfg.get("sensors"), dict) else {}
    indoor = sensors.get("indoor") if isinstance(sensors.get("indoor"), list) else []
    for idx, sensor in enumerate(indoor):
        if not isinstance(sensor, dict):
            continue
        item = _endpoint(f"esphome:{idx}", "indoor",
                         sensor.get("label") or "Innegivaren",
                         sensor.get("esphome_ip"), 80, "config",
                         f"sensors.indoor.{idx}.esphome_ip", sensor)
        if item:
            out.append(item)
    return out


def tcp_open(host: str, port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def read_arp(path: str = "/proc/net/arp") -> dict[str, str]:
    """MAC -> IP från kärnans ARP-tabell. Ofullständiga rader hoppas över."""
    found: dict[str, str] = {}
    try:
        with open(path, encoding="ascii") as fh:
            lines = fh.readlines()[1:]
    except OSError:
        return found
    for line in lines:
        parts = line.split()
        if len(parts) < 4:
            continue
        ip, mac = parts[0], norm_mac(parts[3])
        if mac and is_private_ip(ip):
            found[mac] = ip
    return found


def mac_for_ip(ip: str, arp: dict[str, str] | None = None) -> str:
    table = read_arp() if arp is None else arp
    for mac, addr in table.items():
        if addr == ip:
            return mac
    return ""


def subnet_of(host: str) -> str | None:
    if not is_private_ip(host) or str(host).count(".") != 3:
        return None
    return ".".join(str(host).split(".")[:3])


def scan_port(subnet: str, port: int, probe=tcp_open,
              timeout_workers: int = 64) -> list[str]:
    if not subnet or subnet.count(".") != 2:
        return []
    candidates = [f"{subnet}.{i}" for i in range(1, 255)]
    workers = max(1, min(int(timeout_workers), 64))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        flags = list(pool.map(lambda ip: probe(ip, port), candidates))
    return [ip for ip, ok in zip(candidates, flags) if ok]


def _same_serial(a, b) -> bool:
    left, right = norm_serial(a), norm_serial(b)
    return bool(left and left == right)


def match_found(endpoint: dict, found: list[dict], arp: dict[str, str] | None = None
                ) -> tuple[dict | None, str]:
    """(träff, säkerhet). Säkerhet: mac, serial, signature, port, ambiguous, none."""
    old = endpoint.get("host")
    mac = norm_mac(endpoint.get("mac"))
    serial = endpoint.get("serial")
    arp = arp or {}

    if mac and mac in arp and arp[mac] != old:
        return {"ip": arp[mac], "mac": mac, "how": "mac"}, "mac"

    serial_hits = [d for d in found or []
                   if _same_serial(serial, d.get("serial")) and d.get("ip")
                   and d.get("ip") != old]
    mac_hits = [d for d in found or []
                if mac and norm_mac(d.get("mac")) == mac and d.get("ip")
                and d.get("ip") != old]
    certain = []
    for hit in mac_hits + serial_hits:
        if hit["ip"] not in {c["ip"] for c in certain}:
            certain.append(hit)
    if len(certain) == 1:
        how = "mac" if mac and norm_mac(certain[0].get("mac")) == mac else "serial"
        return {"ip": certain[0]["ip"], "mac": norm_mac(certain[0].get("mac")),
                "how": how}, how
    if len(certain) > 1:
        return None, "ambiguous"

    signature = [d for d in found or []
                 if d.get("signature") and d.get("ip") and d.get("ip") != old
                 and (not d.get("role") or d.get("role") == endpoint.get("role"))]
    if len(signature) == 1:
        return {"ip": signature[0]["ip"], "mac": norm_mac(signature[0].get("mac")),
                "how": "signature"}, "signature"
    if len(signature) > 1:
        return None, "ambiguous"

    ports = [d for d in found or []
             if d.get("ip") and d.get("ip") != old and d.get("port_open")]
    others = {e for e in (endpoint.get("other_hosts") or []) if e}
    ports = [d for d in ports if d["ip"] not in others]
    if len(ports) == 1:
        return {"ip": ports[0]["ip"], "mac": norm_mac(ports[0].get("mac")),
                "how": "port"}, "port"
    if len(ports) > 1:
        return None, "ambiguous"
    return None, "none"


def status(cfg: dict | None, env: dict | None = None, mqtt: dict | None = None,
           probe=tcp_open) -> dict:
    rows = []
    silent = []
    for item in endpoints(cfg, env, mqtt):
        alive = bool(item["lan"] and probe(item["host"], item["port"]))
        row = {k: item[k] for k in
               ("id", "role", "name", "host", "port", "managed_env", "lan")}
        row["alive"] = alive
        rows.append(row)
        if item["lan"] and not alive:
            silent.append(row)
    return {"ok": True, "devices": rows, "silent": silent}


def search(endpoint: dict, others: list[dict] | None = None, probe=tcp_open,
           arp_reader=read_arp, husdata_scan=None, confirm_husdata=None) -> dict:
    """Leta efter samma enhet. Skriver ingenting."""
    if endpoint.get("managed_env"):
        return {"ok": True, "found": None, "reason": "env",
                "detail": "Adressen styrs av miljön och ändras där."}
    if not endpoint.get("lan"):
        return {"ok": True, "found": None, "reason": "not_lan",
                "detail": "Adressen är inget lokalt IP-nummer."}
    if probe(endpoint["host"], endpoint["port"]):
        mac = mac_for_ip(endpoint["host"], arp_reader())
        return {"ok": True, "found": None, "reason": "alive", "mac": mac,
                "detail": "Enheten svarar redan på den sparade adressen."}

    arp = arp_reader()
    mac = norm_mac(endpoint.get("mac"))
    if mac and mac in arp and arp[mac] != endpoint["host"]:
        return {"ok": True, "found": {"ip": arp[mac], "mac": mac, "how": "mac"},
                "reason": "mac", "certain": True}

    subnet = subnet_of(endpoint["host"])
    found: list[dict] = []
    if subnet:
        for ip in scan_port(subnet, endpoint["port"], probe=probe):
            found.append({"ip": ip, "port_open": True, "role": endpoint.get("role")})

    driver = endpoint.get("driver") or ""
    if driver == "thermia_husdata" or endpoint.get("path") == "heat_pump.connection.modbus_host":
        scan = husdata_scan
        if scan is None:
            try:
                from drivers.thermia_pump import scan_for_husdata as scan
            except Exception:
                scan = None
        if scan is not None:
            try:
                for hit in scan(subnet) or []:
                    ip = hit.get("ip") if isinstance(hit, dict) else None
                    if ip:
                        found.append({"ip": ip, "signature": "husdata",
                                      "role": "heat_pump",
                                      "mac": hit.get("mac"),
                                      "serial": hit.get("serial")})
            except Exception:
                pass
        elif confirm_husdata is not None:
            for row in found:
                try:
                    if confirm_husdata(row["ip"]):
                        row["signature"] = "husdata"
                        row["role"] = "heat_pump"
                except Exception:
                    pass

    arp = arp_reader()
    for row in found:
        row["mac"] = row.get("mac") or mac_for_ip(row["ip"], arp)
    endpoint = dict(endpoint)
    endpoint["other_hosts"] = [o.get("host") for o in (others or [])
                               if o.get("id") != endpoint.get("id")]
    hit, how = match_found(endpoint, found, arp)
    if hit:
        return {"ok": True, "found": hit, "reason": how,
                "certain": how in ("mac", "serial", "signature")}
    return {"ok": True, "found": None, "reason": how,
            "detail": ("Flera enheter svarar. EnergyWizard gissar inte vilken som är din."
                       if how == "ambiguous" else
                       "Hittade ingen säker träff. Kontrollera att enheten är igång och på samma nätverk.")}


def apply_config(cfg: dict, endpoint_id: str, new_ip, mac: str = "") -> tuple[dict, str]:
    """Byt en sparad config-adress. MQTT i inställningarna hanteras inte här."""
    new_ip = validate_ip(new_ip)
    cfg = dict(cfg or {})
    mac = norm_mac(mac)

    def remember(section: dict) -> dict:
        section = dict(section or {})
        if mac:
            section["mac"] = mac
        return section

    if endpoint_id == "heat_pump":
        hp = dict(cfg.get("heat_pump") or {})
        conn = dict(hp.get("connection") or {})
        driver = str(hp.get("driver") or "")
        if driver == "nibe_local" or (conn.get("host") and not conn.get("modbus_host")):
            old = conn.get("host")
            conn["host"] = new_ip
            hp["connection"] = remember(conn)
        elif driver == "heishamon" or (hp.get("host") and not conn.get("modbus_host")):
            old = hp.get("host")
            hp["host"] = new_ip
            hp = remember(hp)
        else:
            old = conn.get("modbus_host")
            conn["modbus_host"] = new_ip
            hp["connection"] = remember(conn)
        cfg["heat_pump"] = hp
        return cfg, ("Pumpens adress är bytt till " + new_ip if old and old != new_ip
                     else "Pumpens adress är sparad på " + new_ip)

    if endpoint_id.endswith("_modbus") or endpoint_id.endswith("_ftw") or endpoint_id.endswith("_mqtt"):
        key, kind = endpoint_id.rsplit("_", 1)
        section = dict(cfg.get(key) or {})
        block = dict(section.get(kind) or {})
        old = block.get("host")
        block["host"] = new_ip
        if mac:
            block["mac"] = mac
        section[kind] = block
        cfg[key] = section
        label = "Batteriets" if key == "battery" else "Solcellernas"
        return cfg, (f"{label} adress är bytt till " + new_ip if old and old != new_ip
                     else f"{label} adress är sparad på " + new_ip)

    if endpoint_id.startswith("esphome:"):
        idx = int(endpoint_id.split(":", 1)[1])
        sensors = dict(cfg.get("sensors") or {})
        indoor = list(sensors.get("indoor") or [])
        if idx < 0 or idx >= len(indoor) or not isinstance(indoor[idx], dict):
            raise ValueError("unknown_device")
        row = dict(indoor[idx])
        old = row.get("esphome_ip")
        row["esphome_ip"] = new_ip
        if mac:
            row["mac"] = mac
        indoor[idx] = row
        sensors["indoor"] = indoor
        cfg["sensors"] = sensors
        return cfg, ("Givarens adress är bytt till " + new_ip if old and old != new_ip
                     else "Givarens adress är sparad på " + new_ip)

    raise ValueError("unknown_device")
