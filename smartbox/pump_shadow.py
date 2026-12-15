"""Shadow-opt-in för overifierade värmepumpar (#900, idé från hittepos fork, egen implementation).

En pumpmodell EnergyWizard inte provat på riktig hårdvara (t.ex. NIBE F730/F370
via HA-entiteter) ska inte styras skarpt av misstag:
  - Skuggläge är standard: planens börvärde räknas om exakt som det verkliga
    kommandot (samma kurvförskjutning) och journalförs, men skickas inte.
  - Aktiv styrning kräver uttrycklig bekräftelse i webben, inklusive att
    inget annat system (Node-RED, HA-automation, tillverkarapp) styr samtidigt.
  - Vid omstart faller bekräftelsen tillbaka till skuggläge. Hade EnergyWizard
    själv bekräftad styrning före omstarten nollställs en kvarvarande
    kurvförskjutning till husets normala - pumpen ska inte stå kvar med ett
    gammalt börvärde ingen längre äger. Var styrningen aldrig bekräftad rör vi
    ingenting (förskjutningen kan vara användarens egen) men varnar i loggen.

Befintliga installationer påverkas inte: grinden gäller bara pumpar märkta
``unverified: true`` eller med F730/F370-preset i house_config.yaml.
"""
import time

import ew_settings

KEY = "pump_control"
PRESETS = ("nibe_f730", "nibe_f370")


def applies(heat_pump_cfg) -> bool:
    hp = heat_pump_cfg or {}
    return bool(hp.get("enabled")) and (hp.get("unverified") is True or hp.get("preset") in PRESETS)


def state() -> dict:
    saved = ew_settings.get(KEY)
    saved = saved if isinstance(saved, dict) else {}
    return {"confirmed": saved.get("confirmed") is True,
            "exclusive_confirmed": saved.get("exclusive_confirmed") is True,
            "confirmed_at": saved.get("confirmed_at")}


def allowed(heat_pump_cfg) -> bool:
    """Får ett verkligt kommando skickas till pumpen?"""
    if not applies(heat_pump_cfg):
        return True
    st = state()
    return st["confirmed"] and st["exclusive_confirmed"]


def confirm(exclusive: bool) -> dict:
    if not exclusive:
        raise ValueError("Bekräfta att inget annat system styr pumpen samtidigt")
    ew_settings.update(**{KEY: {"confirmed": True, "exclusive_confirmed": True,
                                 "confirmed_at": int(time.time())}})
    return state()


def back_to_shadow() -> dict:
    ew_settings.update(**{KEY: {"confirmed": False, "exclusive_confirmed": False,
                                 "confirmed_at": None}})
    return state()


def reset_on_start(heat_pump_cfg, read_offset=None, write_offset=None, log=print) -> dict:
    """Omstart = skuggläge igen. Returnerar vad som hände, för logg/test.

    read_offset/write_offset är callables mot kurvförskjutningsentiteten;
    utan dem (ingen kurvstyrning) återställs bara bekräftelsen."""
    result = {"applied": applies(heat_pump_cfg), "was_confirmed": False,
              "residual_offset": None, "reset_offset": False, "warned": False}
    if not result["applied"]:
        return result
    result["was_confirmed"] = allowed(heat_pump_cfg)
    normal = 0.0
    try:
        normal = float((heat_pump_cfg or {}).get("offset_normal") or 0)
    except (TypeError, ValueError):
        normal = 0.0
    current = None
    if read_offset is not None:
        try:
            current = read_offset()
        except Exception:
            current = None
    if isinstance(current, (int, float)) and not isinstance(current, bool):
        result["residual_offset"] = float(current)
    back_to_shadow()
    if result["residual_offset"] is None or result["residual_offset"] == normal:
        log("🕶️ Overifierad värmepump: skuggläge efter omstart - aktiv styrning kräver ny bekräftelse i webben.")
        return result
    if result["was_confirmed"] and write_offset is not None:
        try:
            if write_offset(normal):
                result["reset_offset"] = True
                log(f"🕶️ Overifierad värmepump: kvarvarande kurvförskjutning {result['residual_offset']:g} "
                    f"nollställd till {normal:g} efter omstart, skuggläge gäller tills du bekräftar igen.")
                return result
        except Exception:
            pass
    result["warned"] = True
    log(f"⚠️ Overifierad värmepump: kurvförskjutningen står på {result['residual_offset']:g} "
        f"(normalt {normal:g}) och EnergyWizard styr inte skarpt. Kontrollera att inget annat "
        "system styr pumpen, eller ställ tillbaka förskjutningen för hand.")
    return result
