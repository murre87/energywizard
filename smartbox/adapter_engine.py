"""Generisk adaptermotor: en motor, profildata per märke/repo.

Emil 2026-12-20: skriv en adapter för alla hittade repon utan massor
av kod. Motorn gör igenkänning, entitetsmatchning, kommandokörning,
säkerhet, verifiering och diagnostik en gång. Profilen är data
(brand_control.profile): integration, entitetsmönster, kommandon,
återställning, fällor, nivå. Handkod bara undantag som redan finns:
Huawei-tjänster, SolaX-lägen, Ferroamp MQTT, Thermia-register
(discovery-presets + vendored drivrutiner) — motorn ersätter dem inte,
den täcker alla andra märken ur matrisen.

Säkerhet: läs-/saknas-nivå vägras, lås/larm/garage rörs aldrig, bara
alternativ entiteten själv erbjuder skrivs, auto-återväg krävs för
batteri, skuggläge journalför i stället för att skicka.
"""
from __future__ import annotations

import re

import brand_control

_FORBIDDEN = re.compile(r"lock|alarm|garage|lås|larm", re.I)


def _blob(e):
    return f"{e.get('n') or ''} {e['e'].replace('_', ' ')}".lower()


def match_entities(brand, role, ents):
    """Entitetsmatchning ur profilens mönster. Returnerar {roll: entitet}."""
    prof = brand_control.profile(brand, role)
    ents = [e for e in ents if not _FORBIDDEN.search(_blob(e))]
    matched = {}
    if role == "battery":
        preset = brand_control.generic_battery_preset(ents, brand)
        if preset:
            matched["preset"] = preset
    elif role == "charger":
        preset = brand_control.generic_charger_preset(ents, brand)
        if preset:
            matched["preset"] = preset
    elif role == "heatpump":
        sg = brand_control.sg_ready_preset(ents)
        climate = next((e for e in ents if e["e"].startswith("climate.")), None)
        if sg:
            matched["sg_ready"] = sg
        if climate:
            matched["climate"] = climate["e"]
    elif role == "spa":
        e = next((x for x in ents if x["e"].startswith(("climate.", "water_heater."))), None)
        if e:
            matched["climate"] = e["e"]
    elif role == "solar":
        num = next((x for x in ents if x["e"].startswith("number.")
                    and re.search(r"export|feed.?in|output.?limit", _blob(x))), None)
        if num:
            matched["export_limit"] = num["e"]
    elif role == "car":
        climate = next((x for x in ents if x["e"].startswith("climate.")), None)
        limit = next((x for x in ents if x["e"].startswith("number.")
                      and x.get("u") == "%"
                      and re.search(r"charge limit|laddgräns|target soc", _blob(x))), None)
        if climate:
            matched["climate"] = climate["e"]
        if limit:
            matched["charge_limit"] = limit["e"]
    matched["_profile"] = prof
    return matched


def diagnostics(brand, role, ents):
    """Strukturerad diagnostik: code + message + action, aldrig gissning."""
    prof = brand_control.profile(brand, role)
    if prof["level"] in ("lases", "saknas"):
        return [{"code": "read_only_brand",
                 # ·-avgränsare: varje del (märke/nivå/beskrivning) översätts för sig i UI:t
                 "message": f"{brand} · {brand_control.LEVEL_SV[prof['level']]} · {prof['description']}",
                 "action": "Planen räknar runt enheten; ingen styrning föreslås."}]
    matched = match_entities(brand, role, ents)
    keys = [k for k in matched if not k.startswith("_")]
    if not keys:
        if ents:
            # Entiteter finns men ingen säker styrväg är bekräftad
            # (t.ex. lägesväljaren avstängd): säg det, påstå inte att
            # integrationen saknas och gissa aldrig styrning.
            return [{"code": "control_unconfirmed",
                     "message": f"{brand}: entiteter hittades men ingen säker styrväg är bekräftad ännu ({prof['integration']}).",
                     "action": "Slå på lägesväljaren/styrentiteterna i Home Assistant och sök i mitt hem igen. Börja i skuggläge."}]
        return [{"code": "missing_required_signal",
                 "message": f"Inga styrentiteter hittades för {brand}. Installera {prof['integration']} i Home Assistant och slå på entiteterna.",
                 "action": "Sök i mitt hem igen efter installation."}]
    return [{"code": "ok_shadow_first",
             "message": f"{brand}: styrentiteter hittade ({', '.join(keys)}).",
             "action": "Börja i skuggläge; verifiera med provskrivning + återläsning före skarp styrning."}]


def plan_commands(brand, role, intent, ents, power_w=None, target_c=None, limit_a=None):
    """Kommandosteg som data, eller [] när säkert kommando saknas."""
    prof = brand_control.profile(brand, role)
    if prof["level"] in ("lases", "saknas"):
        return []
    matched = match_entities(brand, role, ents)
    steps = []
    if role == "battery" and matched.get("preset"):
        preset = matched["preset"]
        mode = preset["modes"].get(intent)
        if mode is None:
            return []
        if isinstance(mode, list):
            steps += mode
        elif preset["entities"].get("mode_select"):
            steps.append({"service": "select.select_option",
                          "data": {"entity_id": preset["entities"]["mode_select"], "option": mode}})
        num_key = "charge_power" if intent == "charge" else "discharge_power"
        if power_w is not None and preset["entities"].get(num_key):
            steps.append({"service": "number.set_value",
                          "data": {"entity_id": preset["entities"][num_key],
                                   "value": abs(float(power_w))}})
    elif role == "charger" and matched.get("preset"):
        e = matched["preset"]["entities"]
        if intent in ("turn_off", "pause"):
            if e.get("switch"):
                steps.append({"service": "switch.turn_off", "data": {"entity_id": e["switch"]}})
            elif e.get("mode_select"):
                steps.append({"service": "select.select_option",
                              "data": {"entity_id": e["mode_select"], "option": e["mode_off"]}})
        elif intent in ("turn_on", "resume"):
            if e.get("switch"):
                steps.append({"service": "switch.turn_on", "data": {"entity_id": e["switch"]}})
            elif e.get("mode_select"):
                steps.append({"service": "select.select_option",
                              "data": {"entity_id": e["mode_select"], "option": e["mode_on"]}})
        if limit_a is not None and e.get("current_limit"):
            steps.append({"service": "number.set_value",
                          "data": {"entity_id": e["current_limit"], "value": float(limit_a)}})
    elif role == "heatpump":
        if matched.get("sg_ready") and intent in matched["sg_ready"]["modes"]:
            steps.append({"service": "select.select_option",
                          "data": {"entity_id": matched["sg_ready"]["entities"]["mode_select"],
                                   "option": matched["sg_ready"]["modes"][intent]}})
        elif matched.get("climate") and target_c is not None:
            steps.append({"service": "climate.set_temperature",
                          "data": {"entity_id": matched["climate"], "temperature": float(target_c)}})
    elif role == "spa" and matched.get("climate") and target_c is not None:
        domain = matched["climate"].split(".", 1)[0]
        steps.append({"service": f"{domain}.set_temperature",
                      "data": {"entity_id": matched["climate"], "temperature": float(target_c)}})
    elif role == "solar" and matched.get("export_limit") and power_w is not None:
        steps.append({"service": "number.set_value",
                      "data": {"entity_id": matched["export_limit"], "value": abs(float(power_w))}})
    elif role == "car":
        if matched.get("climate") and intent == "set_climate":
            steps.append({"service": "climate.turn_on", "data": {"entity_id": matched["climate"]}})
        if matched.get("charge_limit") and limit_a is not None:
            steps.append({"service": "number.set_value",
                          "data": {"entity_id": matched["charge_limit"], "value": float(limit_a)}})
    # Säkerhet: aldrig lås/larm/garage, aldrig tomt entity_id.
    return [s for s in steps
            if s["data"].get("entity_id") and not _FORBIDDEN.search(s["data"]["entity_id"])]


def execute(brand, role, intent, ents, **kw):
    """Kör kommandon via HA. Skuggläge journalför, skickar inget."""
    steps = plan_commands(brand, role, intent, ents, **kw)
    if not steps:
        return {"ok": False, "steps": [], "diagnostics": diagnostics(brand, role, ents)}
    import shadow
    if shadow.active():
        for s in steps:
            shadow.record(f"Adapter {brand}", f"{s['service']} {s['data']}")
        return {"ok": True, "simulated": True, "steps": steps}
    import homeassistant
    ok = True
    for s in steps:
        domain, _, service = s["service"].partition(".")
        ok = bool(homeassistant.call_service(domain, service, s["data"])) and ok
    return {"ok": ok, "simulated": False, "steps": steps}


def verify(brand, role, ents):
    """Verifiering: provskrivning av återställningsläget + återläsning.

    Skriver bara normalläget (auto/normal/på) och läser tillbaka
    entitetens tillstånd. Ägarens påslag krävs separat före skarp
    styrning — motorn slår aldrig på själv.
    """
    prof = brand_control.profile(brand, role)
    if prof["level"] in ("lases", "saknas"):
        return {"ok": False, "reason": "read_only", "diagnostics": diagnostics(brand, role, ents)}
    intent = {"battery": "auto", "heatpump": "normal", "charger": "turn_on"}.get(role)
    if intent is None:
        return {"ok": False, "reason": "no_safe_probe",
                "diagnostics": diagnostics(brand, role, ents)}
    result = execute(brand, role, intent, ents)
    if not result["ok"]:
        return {"ok": False, "reason": "probe_failed", "diagnostics": diagnostics(brand, role, ents)}
    import homeassistant
    readback = {}
    for s in result["steps"]:
        eid = s["data"]["entity_id"]
        readback[eid] = homeassistant._get_raw_state(eid)
    return {"ok": True, "simulated": result.get("simulated", False),
            "readback": readback, "owner_enable_required": True}
