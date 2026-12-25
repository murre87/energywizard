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

# Fast lista, i den ordning användaren ska ta dem: utrustning först
# (utan den finns inget att styra), sedan mätare och säkring (blockerar
# skarp styrning i verifieringen), sist innetemp (varnar, får godkännas
# medvetet — men ska synas exakt, inte gömmas).
MISSING_IDS = ("utrustning", "lastmatare", "sakring", "innetemp")


def _d(v) -> dict:
    return v if isinstance(v, dict) else {}


def missing(cfg: dict | None, settings: dict | None = None,
            has_indoor: bool | None = None) -> list[dict]:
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

    pm = _d(cfg.get("power_meter"))
    if not (pm.get("entities") or pm.get("entity") or pm.get("driver")):
        out.append({"id": "lastmatare", "blocking": True})

    choice = _d(settings.get("fuse_choice"))
    fuse_chosen = bool(cfg.get("_fuse_in_file")) or choice.get("a") is not None
    if not fuse_chosen:
        out.append({"id": "sakring", "blocking": True})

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
NEXT_STEP_IDS = ("approve_equipment", "connect_meter", "choose_fuse",
                 "turn_sharp", "verify_sharp", "system_test")


def next_step(cfg: dict | None, settings: dict | None = None,
              funnel_steps: dict | None = None, now: float | None = None,
              has_indoor: bool | None = None) -> dict | None:
    """{id} för det enda nästa steget, eller None när huset redan styr
    (första kommandot bekräftat) eller nyss blivit skarpt (<24 h: ge
    motorn tid att skicka första kommandot innan vi jagar användaren).

    - ingen styrbar utrustning: godkänn utrustning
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
    if "lastmatare" in blocking:
        return {"id": "connect_meter"}
    if "sakring" in blocking:
        return {"id": "choose_fuse"}
    mode = funnel.mode(settings, cfg)
    if mode == "shadow":
        return {"id": "turn_sharp"}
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
