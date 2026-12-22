"""Genomlysning: gränssnittet får aldrig ljuga (Emil 2026-12-16).

Körs lokalt mot house_config + upptäckta entiteter. Varje påstående UI:t
gör jämförs mot konfigen: batteri som inte finns, varmvatten som påstås
ostyrt trots aktiv pump, spa som påstås saknas trots Balboa, sol som inte
hittas, bil som skrivs över av skanning, exportgräns på ostyrbar
växelriktare, lampor som frågar registrerad efter e-post.

Resultatet är anonymt per konstruktion: bara felkoder + utrustningstyper.
Inga entitetsnamn, adresser, temperaturer, priser eller förbrukning.
Anonym felrapportering (#986, Emils beslut 2026-12-19): på från början, men
första sändningen sker först när användaren sett exakt vad som skickas
(startguiden eller Inställningar → Appen). Avstängning med ett tryck raderar
det slumpade id:t; ett nytt skapas om den slås på igen. Mottagaren är den
befintliga telemetrisamlaren och sparar rådata i 90 dagar.
"""
import hashlib
import hmac
import json
import re
import secrets
from datetime import datetime, timedelta, timezone

import house_config

# Fasta listor: allt annat tvättas bort före sändning (och samlaren avvisar det).
CODES = frozenset({
    "battery_settings_without_battery", "spa_enabled_without_entities", "export_limit_uncontrollable",
    "generic_60kwh_car", "lamp_asks_registered", "hot_water_status_denies_control",
    "temp_expensive_not_below_cheap", "peak_shaving_active_while_disabled", "notify_recipient_unexplained",
    "command_rejected_by_ha", "spa_ready_at_in_past", "solar_not_found",
})
EQUIPMENT_TYPES = ("heat_pump", "spa", "solar", "battery", "ev", "lamps", "meter", "notify", "ha")
# Feltyp -> issue som äger den (#986). Varje kod i CODES ska ha en ägare och
# ett syntetiskt testhus i tests/test_genomlysning.py som utlöser den; testet
# fäller bygget om en ny kod läggs till utan koppling. Adminvyn visar
# issue-numret bredvid aggregatet så en feltyp aldrig blir en lös siffra.
CODE_ISSUES = {code: 986 for code in CODES}
MAX_FINDINGS = 30
REPORT_EVERY = timedelta(hours=24)
PENDING_EVERY = timedelta(hours=1)
RETENTION_DAYS = 90
PATH = "/ingest/genomlysning"
_AREA_RE = re.compile(r"^[A-Z0-9-]{2,8}$")
_VERSION_RE = re.compile(r"[^0-9A-Za-z._+-]")


def check(cfg: dict, discovered: dict | None = None, registered: bool = False,
          lamp_entitled: bool | None = None, claims: dict | None = None) -> list[dict]:
    """[{code, equipment}] — tom lista = gränssnittet ljuger inte."""
    cfg = cfg or {}
    found = []
    bat = cfg.get("battery") or {}
    real_battery = bool(bat.get("enabled")) and bool(
        bat.get("driver") or bat.get("capacity_kwh") or bat.get("entities")
        or bat.get("host") or bat.get("control"))
    # Inställningar som påstår styrning/samarbete utan verkligt batteri.
    # (battery_settings() städar tomma skal till "av", så påståendet läses
    # ur configen själv — annars vore koden ouppnåelig.)
    if str(bat.get("control") or "").strip().lower() in ("styr", "samarbete") \
            and not real_battery:
        found.append({"code": "battery_settings_without_battery", "equipment": "battery"})
    spa = cfg.get("spa") or {}
    if spa.get("enabled") and not (spa.get("entities") or {}):
        found.append({"code": "spa_enabled_without_entities", "equipment": "spa"})
    solar = cfg.get("solar") or {}
    if solar.get("enabled"):
        if not house_config.solar_can_limit_export(cfg) and solar.get("export_limit_ui_active"):
            found.append({"code": "export_limit_uncontrollable", "equipment": "solar"})
    for car in cfg.get("evs") or []:
        if isinstance(car, dict) and car.get("battery_kwh") == 60 and car.get("driver") == "generic_ev" \
                and not car.get("name"):
            found.append({"code": "generic_60kwh_car", "equipment": "ev"})
    if registered and lamp_entitled is False:
        found.append({"code": "lamp_asks_registered", "equipment": "lamps"})
    # Varv 2: påståenden från API:erna jämförs mot konfigen.
    claims = claims or {}
    mode = house_config.hot_water_mode(cfg)
    if claims.get("hot_water_enabled") is False and mode != "off":
        found.append({"code": "hot_water_status_denies_control", "equipment": "heat_pump"})
    if claims.get("temp_cheap") is not None and claims.get("temp_expensive") is not None \
            and claims["temp_expensive"] >= claims["temp_cheap"]:
        found.append({"code": "temp_expensive_not_below_cheap", "equipment": "heat_pump"})
    if claims.get("peak_shaving_active") and claims.get("peak_shaving_enabled") is False:
        found.append({"code": "peak_shaving_active_while_disabled", "equipment": "meter"})
    if claims.get("notify_effective") and not claims.get("notify_selected") \
            and not claims.get("notify_source"):
        found.append({"code": "notify_recipient_unexplained", "equipment": "notify"})
    for rej in claims.get("rejected_commands") or []:
        # HA avvisade ett styrkommando (spa 2026-12-17: 10 °C nekades 76 ggr/dygn
        # medan testet sa ok). Bara tjänst/domän/antal — aldrig entitetsnamn.
        if isinstance(rej, dict) and rej.get("count"):
            found.append({"code": "command_rejected_by_ha", "equipment": rej.get("domain") or "ha",
                          "service": rej.get("service"), "count": rej.get("count")})
    if claims.get("spa_ready_at_past"):
        found.append({"code": "spa_ready_at_in_past", "equipment": "spa"})
    if discovered is not None:
        if (discovered.get("solar") and not solar.get("enabled")
                and cfg.get("solar_expected")):
            found.append({"code": "solar_not_found", "equipment": "solar"})
    return found


def clean_findings(findings) -> list[dict]:
    """Bara {code, equipment} ur de fasta listorna. Allt annat (tjänst, antal, namn) tas bort."""
    out, seen = [], set()
    for f in findings or []:
        if not isinstance(f, dict) or f.get("code") not in CODES:
            continue
        eq = f.get("equipment") if f.get("equipment") in EQUIPMENT_TYPES else "ha"
        key = (f["code"], eq)
        if key not in seen:
            seen.add(key)
            out.append({"code": f["code"], "equipment": eq})
    return out[:MAX_FINDINGS]


def clean_price_area(area) -> str:
    a = str(area or "").strip().upper()
    return a if _AREA_RE.match(a) else ""


def clean_version(version) -> str:
    return _VERSION_RE.sub("", str(version or ""))[:40]


def report_payload(cfg: dict, findings: list[dict], version: str, price_area: str) -> dict:
    """Exakt det som skickas — visas för användaren före första sändningen."""
    cfg = cfg or {}
    equipment = sorted({k for k in ("heat_pump", "spa", "solar", "battery")
                        if (cfg.get(k) or {}).get("enabled")}
                       | ({"ev"} if cfg.get("evs") else set()))
    return {"findings": clean_findings(findings), "equipment": equipment,
            "version": clean_version(version), "price_area": clean_price_area(price_area)}


# ---- Inställningar (ew_settings) -------------------------------------------------------------------------------
def _settings() -> dict:
    import ew_settings
    try:
        return ew_settings.load() or {}
    except Exception:
        return {}


def enabled(settings: dict | None = None) -> bool:
    s = _settings() if settings is None else settings
    return s.get("genomlysning_enabled", True) is not False


def shown(settings: dict | None = None) -> bool:
    s = _settings() if settings is None else settings
    return bool(s.get("genomlysning_shown_at"))


def mark_shown(now: datetime | None = None) -> None:
    """Användaren har sett exakt vad som skickas. Först därefter får något skickas."""
    import ew_settings
    if not shown():
        ew_settings.update(genomlysning_shown_at=(now or datetime.now(timezone.utc)).isoformat())


def set_enabled(on: bool) -> None:
    """Av: raderar det slumpade id:t och nyckeln, så att en senare påslagning blir ett nytt, okopplat hus."""
    import ew_settings
    if on:
        ew_settings.update(genomlysning_enabled=True)
    else:
        ew_settings.update(genomlysning_enabled=False, genomlysning_id=None, genomlysning_key=None,
                           genomlysning_registered=None, genomlysning_last_sent=None)


def _identity(create: bool = True):
    """(id, nyckel): slumpade lokalt, aldrig kopplade till telemetrins id, e-post eller registrering."""
    import ew_settings
    s = _settings()
    hid, key = s.get("genomlysning_id"), s.get("genomlysning_key")
    if (not hid or not key) and create:
        hid, key = secrets.token_hex(16), secrets.token_hex(32)
        ew_settings.update(genomlysning_id=hid, genomlysning_key=key, genomlysning_registered=None)
    return hid, key


def sign(key_hex: str, raw: bytes) -> str:
    return hmac.new(bytes.fromhex(key_hex), raw, hashlib.sha256).hexdigest()


def body(payload: dict, hid: str, key: str, registered: bool) -> dict:
    """Det som faktiskt skickas: payload + det slumpade id:t. Nyckeln följer bara med tills samlaren tagit emot den."""
    out = {"id": hid, **payload}
    if not registered:
        out["key"] = key
    return out


def preview(settings: dict | None = None) -> dict | None:
    """Nästa rapport precis som motorn räknat fram den (utan id, nyckel och signatur)."""
    s = _settings() if settings is None else settings
    p = s.get("genomlysning_pending")
    return p if isinstance(p, dict) else None


def _engine_findings(cfg: dict) -> list[dict]:
    claims = {}
    try:
        import homeassistant
        claims["rejected_commands"] = homeassistant.rejected_commands()
    except Exception:
        pass
    return check(cfg, claims=claims)


_last_pending: datetime | None = None


def maybe_send(cfg: dict, now: datetime | None = None, post=None, version: str | None = None,
               price_area: str | None = None, findings: list[dict] | None = None) -> str:
    """Anropas varje varv i motorn. Räknar fram nästa rapport (högst en gång i timmen) och skickar den
    en gång per dygn — bara om rapporteringen är på och användaren sett innehållet. Returnerar vad som hände."""
    global _last_pending
    import ew_settings
    now = now or datetime.now(timezone.utc)
    s = _settings()
    if not enabled(s):
        return "off"
    if _last_pending is not None and now - _last_pending < PENDING_EVERY and findings is None:
        return "wait"
    _last_pending = now
    if version is None:
        import telemetry
        version = telemetry._software_version()
    if price_area is None:
        try:
            import nordpool
            price_area = nordpool.cost_settings().get("area")
        except Exception:
            price_area = ""
    payload = report_payload(cfg, _engine_findings(cfg) if findings is None else findings, version, price_area)
    if s.get("genomlysning_pending") != payload:
        ew_settings.update(genomlysning_pending=payload)
    if not shown(s):
        return "not_shown"
    try:
        last = datetime.fromisoformat(s["genomlysning_last_sent"]) if s.get("genomlysning_last_sent") else None
    except (TypeError, ValueError):
        last = None
    if last is not None and now - last < REPORT_EVERY:
        return "sent_recently"
    hid, key = _identity()
    raw = json.dumps(body(payload, hid, key, bool(s.get("genomlysning_registered"))), separators=(",", ":"),
                     sort_keys=True).encode()
    ew_settings.update(genomlysning_last_sent=now.isoformat())    # även vid fel: aldrig mer än ett försök per dygn
    if post is None:
        import threading
        threading.Thread(target=_post, args=(raw, key), daemon=True, name="genomlysning").start()
        return "sending"
    return _handle(post(raw, sign(key, raw)))


def _handle(status: int) -> str:
    import ew_settings
    if status == 200:
        ew_settings.update(genomlysning_registered=True)
        return "sent"
    if status == 409:                    # samlaren känner inte id:t (rensat efter 90 dagar): skicka nyckeln nästa gång
        ew_settings.update(genomlysning_registered=None)
    return f"failed:{status}"


def _post(raw: bytes, key: str) -> None:
    try:
        import requests
        import telemetry
        r = requests.post(telemetry.ENDPOINT + PATH, data=raw, timeout=8,
                          headers={"Content-Type": "application/json", "X-EW-Signature": sign(key, raw)})
        _handle(r.status_code)
    except Exception as e:
        print(f"ℹ️ Anonym felrapportering kunde inte skickas, fortsätter ändå: {type(e).__name__}")
