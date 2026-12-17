"""Genomlysning: gränssnittet får aldrig ljuga (Emil 2026-12-16).

Körs lokalt mot house_config + upptäckta entiteter. Varje påstående UI:t
gör jämförs mot konfigen: batteri som inte finns, varmvatten som påstås
ostyrt trots aktiv pump, spa som påstås saknas trots Balboa, sol som inte
hittas, bil som skrivs över av skanning, exportgräns på ostyrbar
växelriktare, lampor som frågar registrerad efter e-post.

Resultatet är anonymt per konstruktion: bara felkoder + utrustningstyper.
Inga entitetsnamn, adresser, temperaturer, priser eller förbrukning.
Skickas bara med uttryckligt samtycke (ew_settings genomlysning_consent).
"""
import house_config


def check(cfg: dict, discovered: dict | None = None, registered: bool = False,
          lamp_entitled: bool | None = None, claims: dict | None = None) -> list[dict]:
    """[{code, equipment}] — tom lista = gränssnittet ljuger inte."""
    cfg = cfg or {}
    found = []
    bat = cfg.get("battery") or {}
    real_battery = bool(bat.get("enabled")) and bool(
        bat.get("driver") or bat.get("capacity_kwh") or bat.get("entities")
        or bat.get("host") or bat.get("control"))
    if house_config.battery_settings(cfg)["control"] != "av" and not real_battery:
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


def report_payload(cfg: dict, findings: list[dict], version: str, price_area: str) -> dict:
    """Exakt det som skickas vid samtycke — visas för användaren före påslag."""
    equipment = sorted({k for k in ("heat_pump", "spa", "solar", "battery")
                        if (cfg.get(k) or {}).get("enabled")}
                       | ({"ev"} if cfg.get("evs") else set()))
    return {"findings": findings, "equipment": equipment,
            "version": version, "price_area": price_area}
