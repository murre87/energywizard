"""Vad som saknas för att installationen ska bli klar — en enda sanning.

Fastnade nyinstallationer (2026-12-21: av 107 aktiva hus saknade 35
mätartagg, 37 innetemp, 13 bekräftad säkring) fick förut bara spridda
banners på Översikt: elmätare och innegivare gick att klicka bort för
alltid (localStorage), säkringen syntes bara inne i verifieringen och
ett hus helt utan utrustning såg ingenting alls. Den som fastnat har
ingen kontaktväg — produkten själv måste säga exakt vad som saknas
och erbjuda åtgärden i samma kort, varje gång den öppnas, tills det
är löst. Därför räknas listan live ur configen vid varje sidladdning:
när saken är på plats försvinner raden av sig själv (autoheal), och
inget "visa inte igen" kan gömma ett blockerande fel för alltid.

Ren logik utan databas/nät, som verification.py. Bara id:n ur fast
lista lämnar modulen; texterna bor i webben (i18n, 15 språk).
"""
from __future__ import annotations

import os

# Fast lista, i den ordning användaren ska ta dem: utrustning först
# (utan den finns inget att styra), sedan mätare och säkring (blockerar
# skarp styrning i verifieringen), sist innetemp (varnar, får godkännas
# medvetet — men ska synas exakt, inte gömmas).
MISSING_IDS = ("utrustning", "pumpadress", "pumpborvarde",
               "batteridrivrutin", "lastmatare", "sakring", "prisavtal",
               "innetemp")


def husdata_hosts(cfg: dict | None, env: dict | None = None) -> list:
    """Adresser motorn faktiskt använder för en Husdata-pump.

    PUMP_IP/PUMP_IP_FALLBACK i miljön vinner (configure() lämnar då
    configen orörd, så en tyst config-adress skulle visa en annan
    pump); annars heat_pump.connection.modbus_host. XXX är
    guidens FYLL I-platshållare och räknas aldrig som adress.
    Tom lista för andra drivrutiner och för avstängd pump.
    """
    hp = _d(_d(cfg).get("heat_pump"))
    if hp.get("enabled") is False:
        return []
    if str(hp.get("driver") or "") != "thermia_husdata":
        return []

    def clean(candidates) -> list:
        out = []
        for candidate in candidates:
            host = str(candidate or "").strip()
            if (host and host.lower() not in ("none", "null")
                    and "XXX" not in host and host not in out):
                out.append(host)
        return out

    environ = os.environ if env is None else env
    from_env = clean((environ.get("PUMP_IP", ""),
                      environ.get("PUMP_IP_FALLBACK", "")))
    if from_env:
        return from_env
    raw = _d(hp.get("connection")).get("modbus_host")
    configured = [raw] if isinstance(raw, str) else list(raw or [])
    return clean(configured)


def pump_address_missing(cfg: dict | None, env: dict | None = None) -> bool:
    """Thermia/Husdata påslagen men ingen adress någonstans.

    Stockholm c8d9a0ed (2026-12-27): HA-skanningen sparade
    drivrutinen thermia_husdata utan Modbus-IP, så motorn kunde
    varken läsa eller styra pumpen och huset fastnade i skuggläge
    i sju dygn utan att någon yta sa varför. Det är ett eget
    blockerande tillstånd, skilt från "gatewayen svarar inte".
    """
    hp = _d(_d(cfg).get("heat_pump"))
    return bool(hp and hp.get("enabled") is not False
                and str(hp.get("driver") or "") == "thermia_husdata"
                and not husdata_hosts(cfg, env))


def pump_setpoint_missing(cfg: dict | None) -> bool:
    """HA-pump sparad utan skrivväg för värmen (Karlskrona 8741750c).

    ha_entities utan room_target och utan curve_offset kan bara läsa:
    set_room_temp() returnerar False och loggar "läser bara, styr
    inte". Ändå räknades pumpen som styrbar och nästa steg blev
    "slå på skarp styrning" — samma klass som Stockholm-pumpadressen.
    generic_climate utan climate-entitet är samma sak.
    """
    hp = _d(_d(cfg).get("heat_pump"))
    if not hp or hp.get("enabled") is False:
        return False
    driver = str(hp.get("driver") or "")
    ents = _d(hp.get("entities"))
    if driver == "ha_entities":
        return not (ents.get("room_target") or ents.get("curve_offset"))
    if driver == "generic_climate":
        return not (ents.get("climate") or ents.get("room_target"))
    return False


# FTW-drivrutiner för kommersiella SvK-anläggningar (50-125 kW /
# 261 kWh), aldrig ett vanligt hembatteri. deye-svk är en lean-variant
# för samma SUN-hybrid som deye och räknas inte hit.
CI_SVK_PREFIXES = ("50-125k-svk", "konja-261-svk")


def battery_driver_mismatch(cfg: dict | None) -> bool:
    """Sparat hembatteri med C&I/SvK-drivrutin (Karlskrona 8741750c).

    50-125k-svk är Solis S6 50-125 kW C&I för SvK FFR/FCR; mot ett
    10-15 kWh hembatteri svarar den inte (serial number INIT FAIL i
    loggen) och batteriet såg ändå sparat/klart ut. Kapacitet >= 50
    kWh kan vara en riktig C&I-anläggning och jagas inte.
    """
    bat = _d(_d(cfg).get("battery"))
    if not bat or bat.get("enabled") is False:
        return False
    if str(bat.get("driver") or "") != "ftw":
        return False
    driver = str(_d(bat.get("ftw")).get("driver") or "")
    if not driver.startswith(CI_SVK_PREFIXES):
        return False
    try:
        capacity = float(bat.get("capacity_kwh"))
    except (TypeError, ValueError):
        capacity = 0.0
    return capacity < 50


def _d(v) -> dict:
    return v if isinstance(v, dict) else {}


def missing(cfg: dict | None, settings: dict | None = None,
            has_indoor: bool | None = None,
            cost: dict | None = None) -> list[dict]:
    """[{id, blocking}] för det som saknas just nu, tom lista = klart.

    has_indoor: True/False om en innetempgivare svarar (webben vet via
    HA-cachen); None = okänt, då avgör configen (cfg.indoor / pumpens
    rumsgivare). Innetemp krävs bara där den används: hus med värme
    (värmepump/elvärme) eller hus som ännu inte har någon utrustning
    alls (installationen är inte klar). Ett rent batteri-/bilhus utan
    värme ska inte jagas om en givare det inte styr efter.
    """
    cfg, settings = _d(cfg), _d(settings)
    import funnel
    out = []

    controllable = funnel.has_controllable(cfg)
    if not controllable:
        out.append({"id": "utrustning", "blocking": True})

    # Pump utan adress är sparad men ostyrbar: den blockerar lika
    # hårt som saknad utrustning och ska namnges exakt, med
    # sökknappen i samma kort — aldrig gömd bakom "slå på skarpt".
    if pump_address_missing(cfg):
        out.append({"id": "pumpadress", "blocking": True})

    # Pump utan börvärde/kurvförskjutning är sparad men kan inte styra
    # värmen (Karlskrona): namnge exakt, blockera "slå på skarpt" som
    # nästa steg, och låt kortet rensa sig när entiteten väljs.
    if pump_setpoint_missing(cfg):
        out.append({"id": "pumpborvarde", "blocking": True})

    # Hembatteri med C&I/SvK-drivrutin svarar inte och ska sökas om
    # med vanlig hembatteridrivrutin. Blockerar inte annan styrning.
    if battery_driver_mismatch(cfg):
        out.append({"id": "batteridrivrutin", "blocking": False})

    pm = _d(cfg.get("power_meter"))
    if not (pm.get("entities") or pm.get("entity") or pm.get("driver")):
        out.append({"id": "lastmatare", "blocking": True})

    choice = _d(settings.get("fuse_choice"))
    fuse_chosen = bool(cfg.get("_fuse_in_file")) or choice.get("a") is not None
    if not fuse_chosen:
        out.append({"id": "sakring", "blocking": True})

    # Veckokoll 2026-12-30 punkt 1: pristillägget obekräftat i 200 av
    # 274 aktiva hus. Bekräftelsen hör hemma i samma kort som
    # säkringen, med faktiskt värde och ett tryck — inte gömd i
    # besparingskortet/inställningarna. Blockerar aldrig skarp
    # styrning (tajmningen beror inte på ett konstant tillägg), men
    # raden lever kvar tills ägaren bekräftat sitt eget avtal.
    # cost=None (anropare utan prisdata, t.ex. auto-skarp/påminnelse)
    # ger ingen rad: okänt jagas aldrig som fel.
    if cost is not None:
        import confirm_defaults
        if confirm_defaults.price_unconfirmed(settings, cost):
            out.append({"id": "prisavtal", "blocking": False})

    hp = _d(cfg.get("heat_pump"))
    eh = _d(cfg.get("electric_heat"))
    has_heat = bool((hp.get("enabled") and hp.get("driver"))
                    or (eh.get("enabled") and eh.get("zones")))
    if has_indoor is None:
        has_indoor = bool(cfg.get("indoor")
                          or _d(hp.get("entities")).get("indoor_temp"))
    if not has_indoor and (has_heat or not controllable):
        out.append({"id": "innetemp", "blocking": False})

    return out


# Exakt nästa steg (veckokoll punkt 3, 2026-12-23): 19 hus stod skarpa
# utan ett enda lyckat kommando och ingen yta sade vad som skulle göras.
# Ett steg i taget, beroende på läge — aldrig en lista att gissa ur.
# 2026-12-25 (punkt 4): av 10 aktiva skarpa hus utan first_command_ok
# hade 9 inget verifieringskvitto alls och noll skickade kommandon —
# de blev "skarpa" för att skuggläget aldrig slagits på, inte för att
# någon verifierat och provskrivit. Deras exakta steg är verifieringen
# (med provskrivning), inte ett generiskt systemtest. Blockerande
# mätare/säkring går före allt annat: utan dem är skyddet blint även
# i ett hus som redan styr.
NEXT_STEP_IDS = ("approve_equipment", "connect_pump",
                 "connect_pump_setpoint", "connect_meter",
                 "choose_fuse", "fix_sensor", "connect_planner",
                 "turn_sharp", "verify_sharp", "system_test")


def next_step(cfg: dict | None, settings: dict | None = None,
              funnel_steps: dict | None = None, now: float | None = None,
              has_indoor: bool | None = None,
              planner_waiting: bool | None = None) -> dict | None:
    """{id} för det enda nästa steget, eller None när huset redan styr
    (första kommandot bekräftat) eller nyss blivit skarpt (<24 h: ge
    motorn tid att skicka första kommandot innan vi jagar användaren).

    - ingen styrbar utrustning: godkänn utrustning
    - Husdata-pump utan adress: koppla pumpen (sök på nätverket)
      före allt annat — utan adress kan inget verifieras eller styras
    - elmätare/huvudsäkring saknas: koppla mätaren / välj säkringen
      (blockerar och gör skyddet blint, även i ett skarpt hus)
    - skuggläge med utrustning på plats: slå på skarp styrning
    - skarpt utan verifieringskvitto och utan lyckat kommando:
      verifiera (provskrivningen ingår i det trycket)
    - skarp >24 h utan lyckat kommando: kör systemtestet
    """
    import time
    now = time.time() if now is None else now
    cfg, settings = _d(cfg), _d(settings)
    steps = _d(funnel_steps)
    import funnel
    if not funnel.has_controllable(cfg):
        return {"id": "approve_equipment"}
    blocking = [m.get("id") for m in missing(cfg, settings,
                                             has_indoor=has_indoor)
                if m.get("blocking") and m.get("id") != "utrustning"]
    if "pumpadress" in blocking:
        return {"id": "connect_pump"}
    if "pumpborvarde" in blocking:
        return {"id": "connect_pump_setpoint"}
    if "lastmatare" in blocking:
        return {"id": "connect_meter"}
    if "sakring" in blocking:
        return {"id": "choose_fuse"}
    # Planner-väntande (veckokoll 2026-12-30 punkt 7): huset har ingen
    # molnnyckel och planeraren anropas aldrig. Det konkreta steget är
    # att ansluta (ett tryck i kortet), före skarp-steget: molnet är
    # halva skarpa styrningen. planner_waiting räknas av anroparen
    # (planner_next_step.due: väntande >= 1 dygn, inget opt-out/nej).
    # None/False = steget visas inte: dygnsgrinden får aldrig gissas
    # här, annars ser varje nyinstallation kortet direkt.
    if planner_waiting:
        return {"id": "connect_planner"}
    mode = funnel.mode(settings, cfg)
    if mode == "shadow":
        return {"id": "turn_sharp"}
    # Skarp-grinden pausar styrning på trasig grunddata (veckokoll
    # punkt 4): det konkreta nästa steget är givaren, inte
    # verifiering/systemtest — de kan inte lyckas på en död givare.
    # Tillståndet skrivs av motorn (sharp_gate_state); här läses det
    # bara, aldrig räknas om.
    gate = _d(settings.get("sharp_gate_state"))
    paused = _d(gate.get("paused"))
    if paused:
        reasons = [r for r in gate.get("reasons") or []
                   if isinstance(r, dict) and r.get("text")]
        return {"id": "fix_sensor",
                "paused": sorted(paused),
                "code": next(iter(paused.values())),
                "text": reasons[0]["text"] if reasons else None}
    # Skarpt: bara ett steg kvar att bevisa — att ett kommando landar.
    if steps.get("first_command_ok"):
        return None
    if not settings.get("sharp_verification"):
        # Skarpt på pappret men aldrig verifierat (skuggläget slogs
        # aldrig på): verifieringen med provskrivning är steget, och
        # den ska inte vänta 24 h — huset har aldrig bevisat något.
        return {"id": "verify_sharp"}
    sharp_at = steps.get("sharp")
    if isinstance(sharp_at, (int, float)) and now - float(sharp_at) <= 24 * 3600:
        return None
    # Saknas sharp-tiden (hus före mätningen) men läget är skarpt utan
    # kvitto på kommando: systemtestet är ändå det exakta nästa steget.
    return {"id": "system_test"}
