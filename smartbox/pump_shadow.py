"""Shadow-opt-in för overifierade värmepumpar (#900, idé från hittepos fork, egen implementation).

En pumpmodell EnergyWizard inte provat på riktig hårdvara (t.ex. NIBE F730/F370
via HA-entiteter) ska inte styras skarpt av misstag:
  - Skuggläge är standard: planens börvärde räknas om exakt som det verkliga
    kommandot (samma kurvförskjutning) och journalförs, men skickas inte.
  - Aktiv styrning kräver uttrycklig bekräftelse i webben, inklusive att
    inget annat system (Node-RED, HA-automation, tillverkarapp) styr samtidigt.
  - Bekräftelsen överlever omstart och uppdatering (#1121: förr föll den
    tillbaka till skuggläge vid varje omstart, så en Watchtower-uppdatering
    tyst slutade styra pumpen fast gränssnittet visade verifierad skarp
    styrning). I stället binds bekräftelsen till pumpens identitet -
    preset, drivrutin, unverified-flagga och entiteter - med ett
    fingeravtryck som sparas vid bekräftelsen. Ändras identiteten efter
    bekräftelsen gäller den inte längre: pumpen kör i skuggläge tills
    ägaren bekräftar den nya pumpen/entiteterna. Återställs den gamla
    konfigurationen gäller den gamla bekräftelsen igen.
  - Bakåtkompatibilitet: en bekräftelse gjord med gamla koden saknar
    fingeravtryck. Gamla koden återställde bekräftelsen vid varje omstart,
    så en sparad bekräftelse vid första start med nya koden betyder att
    ägaren bekräftat efter senaste omstart och ännu inte startat om - den
    accepteras och stämplas med aktuell pumps fingeravtryck, så ingen
    tappar styrningen vid uppdateringen. (Hade han redan startat om med
    gamla koden var bekräftelsen redan borta och han bekräftar en sista
    gång.) Det finns ingen gammal identitet att jämföra mot, så stämpeln
    binder till pumpen som den ser ut vid uppdateringen.
  - Var styrningen aldrig bekräftad rör vi ingenting vid omstart
    (en kvarvarande kurvförskjutning kan vara användarens egen) men
    varnar i loggen om den avviker från husets normala.

Befintliga installationer påverkas inte: grinden gäller bara pumpar märkta
``unverified: true`` eller med en overifierad preset (NIBE F730/F370, CTC,
Daikin, Mitsubishi via HA) i house_config.yaml. För generic_climate-preseten
är det house_config:s omslag som frågar allowed() före varje börvärde.
"""
import hashlib
import json
import time

import ew_settings

KEY = "pump_control"
# #1047/#1048: Thermia Sigrin (Genesis-plattformen) och Qvantum QE6 via
# HA-entiteter är overifierade på riktig hårdvara - samma skugggrind som
# NIBE-preseten, även om unverified-flaggan skulle tappas i config.
PRESETS = ("nibe_f730", "nibe_f370", "thermia_sigrin", "qvantum_qe6",
           "ctc_ha", "daikin_ha", "mitsubishi_ha")

_warned_mismatch = set()   # (sparat, aktuellt) fingeravtryck redan loggat i den här processen


def applies(heat_pump_cfg) -> bool:
    hp = heat_pump_cfg or {}
    # #491: HeishaMon/Aquarea är overifierad (0 verifierade hus) men har ingen
    # preset - drivrutinen själv utlöser grinden, annars skrevs kurvförskjutningen
    # skarpt direkt utan bekräftelse.
    return bool(hp.get("enabled")) and (hp.get("unverified") is True
                                        or hp.get("preset") in PRESETS
                                        or hp.get("driver") == "heishamon")


def _canonical(value):
    """Stabil form för fingeravtrycket: dict-nycklar sorteras av json,
    listor av entiteter sorteras så ren omordning inte kräver ny bekräftelse."""
    if isinstance(value, dict):
        return {str(k): _canonical(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        items = [_canonical(v) for v in value]
        if all(isinstance(v, str) for v in items):
            items.sort()
        return items
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def fingerprint(heat_pump_cfg) -> str:
    """Pumpens identitet bekräftelsen binds till: preset, drivrutin,
    unverified-flagga och entiteter. ``enabled`` ingår inte (drivrutinerna
    frågar allowed() med enabled tvingad till True)."""
    hp = heat_pump_cfg or {}
    identity = {"preset": hp.get("preset"), "driver": hp.get("driver"),
                "unverified": hp.get("unverified") is True,
                "entities": _canonical(hp.get("entities") or {})}
    if hp.get("host"):
        identity["host"] = hp.get("host")   # HeishaMon: annan pump = ny bekräftelse
    raw = json.dumps(identity, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _saved() -> dict:
    saved = ew_settings.get(KEY)
    return saved if isinstance(saved, dict) else {}


def state() -> dict:
    saved = _saved()
    return {"confirmed": saved.get("confirmed") is True,
            "exclusive_confirmed": saved.get("exclusive_confirmed") is True,
            "confirmed_at": saved.get("confirmed_at"),
            "identity_bound": bool(saved.get("fingerprint"))}


def _stamp_legacy(heat_pump_cfg) -> None:
    """Legacy-bekräftelse utan fingeravtryck (gamla koden): bind den till
    pumpen som den ser ut nu, en gång. Se moduldocstringen."""
    saved = dict(_saved())
    saved["fingerprint"] = fingerprint(heat_pump_cfg)
    ew_settings.update(**{KEY: saved})


def allowed(heat_pump_cfg) -> bool:
    """Får ett verkligt kommando skickas till pumpen?"""
    if not applies(heat_pump_cfg):
        return True
    saved = _saved()
    if saved.get("confirmed") is not True or saved.get("exclusive_confirmed") is not True:
        return False
    bound = saved.get("fingerprint")
    if not bound:
        _stamp_legacy(heat_pump_cfg)   # bekräftad med gamla koden, ännu ingen omstart
        return True
    if bound != fingerprint(heat_pump_cfg):
        key = (bound, fingerprint(heat_pump_cfg))
        if key not in _warned_mismatch:
            _warned_mismatch.add(key)
            print("🕶️ Overifierad värmepump: pumpens inställningar (preset/entiteter) har "
                  "ändrats sedan aktiv styrning bekräftades - pumpen kör i skuggläge "
                  "tills du bekräftar igen i webben.")
        return False
    return True


def status(heat_pump_cfg) -> dict:
    """Ärlig status för gränssnittet: bekräftad men ändrad pump ska synas
    som 'väntar på ny bekräftelse', aldrig som skarp styrning."""
    st = state()
    ok = allowed(heat_pump_cfg)
    return {"applies": applies(heat_pump_cfg), "allowed": ok, **st,
            "identity_changed": bool(applies(heat_pump_cfg) and st["confirmed"]
                                     and st["exclusive_confirmed"] and not ok)}


def confirm(exclusive: bool, heat_pump_cfg=None) -> dict:
    if not exclusive:
        raise ValueError("Bekräfta att inget annat system styr pumpen samtidigt")
    saved = {"confirmed": True, "exclusive_confirmed": True,
             "confirmed_at": int(time.time())}
    if heat_pump_cfg is not None:
        # Bind bekräftelsen till just den här pumpen. Utan config (gamla
        # anropare/tester) sparas legacy-formen och allowed() stämplar den.
        saved["fingerprint"] = fingerprint(heat_pump_cfg)
    ew_settings.update(**{KEY: saved})
    return state()


def back_to_shadow() -> dict:
    ew_settings.update(**{KEY: {"confirmed": False, "exclusive_confirmed": False,
                                 "confirmed_at": None}})
    return state()


def reset_on_start(heat_pump_cfg, read_offset=None, write_offset=None, log=print) -> dict:
    """Uppstartskontroll (#1121): bekräftelsen överlever omstarten så länge
    pumpen är densamma. Returnerar vad som hände, för logg/test.

    read_offset/write_offset är callables mot kurvförskjutningsentiteten.
    write_offset används inte längre - en bekräftad pump behåller sin
    förskjutning (motorn skriver planens värde ändå), och en obekräftad
    pumps förskjutning kan vara användarens egen och rörs aldrig.
    Parametern behålls så anroparen i main.py inte behöver ändras form."""
    result = {"applied": applies(heat_pump_cfg), "was_confirmed": False,
              "residual_offset": None, "reset_offset": False, "warned": False,
              "kept_confirmation": False, "identity_changed": False}
    if not result["applied"]:
        return result
    saved = _saved()
    confirmed = (saved.get("confirmed") is True
                 and saved.get("exclusive_confirmed") is True)
    result["was_confirmed"] = confirmed
    result["identity_changed"] = bool(
        confirmed and saved.get("fingerprint")
        and saved["fingerprint"] != fingerprint(heat_pump_cfg))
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
    if confirmed and not result["identity_changed"]:
        if not saved.get("fingerprint"):
            _stamp_legacy(heat_pump_cfg)
        result["kept_confirmation"] = True
        log("♨️ Overifierad värmepump: aktiv styrning var bekräftad och pumpen är "
            "densamma - bekräftelsen gäller fortfarande efter omstart.")
        return result
    if result["identity_changed"]:
        # Behåll den sparade bekräftelsen: återställs gamla konfigurationen
        # gäller den igen. Men skriv ingenting till den nya pumpen.
        log("🕶️ Overifierad värmepump: pumpens inställningar (preset/entiteter) har "
            "ändrats sedan aktiv styrning bekräftades - pumpen kör i skuggläge "
            "tills du bekräftar igen i webben.")
    else:
        back_to_shadow()
        log("🕶️ Overifierad värmepump: skuggläge - aktiv styrning kräver "
            "bekräftelse i webben.")
    if result["residual_offset"] is not None and result["residual_offset"] != normal:
        result["warned"] = True
        log(f"⚠️ Overifierad värmepump: kurvförskjutningen står på {result['residual_offset']:g} "
            f"(normalt {normal:g}) och EnergyWizard styr inte skarpt. Kontrollera att inget annat "
            "system styr pumpen, eller ställ tillbaka förskjutningen för hand.")
    return result
