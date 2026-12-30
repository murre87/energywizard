"""Skarp-grind mot trasig grunddata (veckokoll 2026-12-30, punkt 4).

Skarpa hus styrde vidare på trasig grund: 1 sharp-hus utan mätare, 1 med
indoor:none, 4 med entityhealth-fel; battery_styr-hus med innetemp
unavailable/frozen. Styrning på en död givare är värre än ingen styrning:
säkringsskyddet är blint utan mätare och värmen styrs efter en givare som
inte lever. Därför pausas den berörda skarpa styrningen — till skugga för
just den styrningen — tills givaren lever igen. Ingenting ändras i
inställningarna; pausen är ett tillstånd som räknas om varje varv och
släpper av sig själv (autoheal) när givaren svarar.

Gränser (holistisk kontroll):
- Bara berörd styrning pausas: död innegivare pausar värmen, inte
  batteriet/bilen (de styrs inte efter rumstemperatur). Död/saknad
  elmätare pausar all laststyrning (värme, batteri, bil, spa) eftersom
  säkringsskyddet då är blint.
- En levande givare bland flera räcker: Emil har 7 innegivare varav en
  unavailable — huset pausas inte för det. Paus först när ALLA valda
  innegivare är döda/frusna/orimliga.
- Lokal säkerhet/grund fortsätter alltid: pausen skickar ingenting, så
  pumpens eget börvärde, växelriktarens eget läge (batteriets auto),
  laddboxens egen gräns och spabadets eget mål gäller. Säkerhetsregler
  (säkringsbroms, batteriets auto/reserv) blockeras aldrig av grinden —
  det avgör anroparen i main.py, grinden bara namnger pausen.
- Lås/larm/garage rörs aldrig (de styrs inte av EnergyWizard alls) och
  dubbelstyrning skapas inte: paus är frånvaro av skrivning, inte en
  andra ägare.
- Död givare (unavailable/unknown) kräver nådatid: ett HA-omstartglapp
  på någon minut ska inte pausa huset. Frusen/orimlig/fel sak är redan
  bevis över tid eller i configen och pausar direkt.
- Okänt läge (inga HA-states alls, t.ex. motorn nyss startad) pausar
  ingenting och påstår ingenting — samma regel som resten av systemet:
  aldrig skarp eller paus på gissning. Saknad mätare i configen är
  däremot ett faktum, inte en gissning.

Ren logik: assess() tar config + HA-states + valda innegivare och ger
pausade styrningar med orsakskod och klartext. Motorn (main.py) håller
nådatidens första-seen och skriver tillståndet till ew_settings
("sharp_gate_state") så webben/appen visar samma sanning motorn styr
efter; webben räknar aldrig om grinden själv.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone

# Fasta listor — telemetri och webb får bara innehålla dessa.
CONTROLS = ("heat", "battery", "ev", "spa")
CODES = ("meter_missing", "meter_dead", "meter_frozen", "meter_wrong",
         "indoor_dead", "indoor_frozen", "indoor_wrong")

# Död givare pausar först efter så här länge i sträck. HA-omstart och
# Pulse-glapp är minuter; en givare som varit borta en kvart är död.
DEAD_GRACE_S = 15 * 60
# Elmätarens effekt exakt oförändrad så här länge = frusen. Pulse/HAN
# ändrar värde hela tiden i ett levande hus; en timmes exakt samma watt
# är ingen mätning. (entity_healths 6 h är för långsamt för en grind.)
METER_FROZEN_S = 60 * 60
# Innegivare exakt samma värde så här länge = frusen (samma som
# entity_health: rumstemperatur får stå stilla länge, men ett dygn
# exakt samma tiondel på ALLA givare är inte ett levande hus).
INDOOR_FROZEN_S = 24 * 3600

SETTING_KEY = "sharp_gate_state"

_PRICE_SENSOR = re.compile(
    r"price[._ ]?sensor|elpris|spotpris|nordpool.*price|tibber.*price|"
    r"price.*tibber|_price$|prisgivare", re.I)
_FORECAST = re.compile(r"forecast[._ ]?solar|solcast", re.I)
_PRICE_UNITS = {"kr/kwh", "sek/kwh", "öre/kwh", "ore/kwh", "eur/kwh",
                "€/kwh", "czk/kwh", "nok/kwh", "dkk/kwh", "gbp/kwh",
                "kr/mwh", "sek/mwh", "eur/mwh", "czk/mwh"}


def _d(v) -> dict:
    return v if isinstance(v, dict) else {}


def _age_s(state: dict, now: datetime) -> float | None:
    raw = _d(state).get("last_changed") or _d(state).get("last_updated")
    if not raw:
        return None
    try:
        changed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if changed.tzinfo is None:
        changed = changed.replace(tzinfo=timezone.utc)
    return max(0.0, (now - changed).total_seconds())


def _state_kind(state) -> str:
    """live / dead / missing för en HA-state."""
    if not isinstance(state, dict):
        return "missing"
    raw = state.get("state")
    if raw is None or str(raw).strip() == "" \
            or str(raw).lower() in ("unavailable", "unknown"):
        return "dead"
    return "live"


def _number(state):
    try:
        return float(_d(state).get("state"))
    except (TypeError, ValueError):
        return None


def meter_entities(cfg) -> list:
    """Elmätarens entiteter ur configen, huvudmätningen först."""
    pm = _d(_d(cfg).get("power_meter"))
    ents = _d(pm.get("entities"))
    out = []
    for key in ("power_w", "import_w", "export_w", "current_l1",
                "current_l2", "current_l3", "voltage_l1"):
        value = ents.get(key)
        if isinstance(value, str) and value and value not in out:
            out.append(value)
    if isinstance(pm.get("entity"), str) and pm["entity"] not in out:
        out.append(pm["entity"])
    return out


def meter_configured(cfg) -> bool:
    pm = _d(_d(cfg).get("power_meter"))
    return bool(pm.get("entities") or pm.get("entity") or pm.get("driver"))


def _meter_verdict(cfg, states, now, dead_since, now_ts):
    """(kod eller None, entitet) för elmätaren.

    None = mätaren går att lita på (eller läget är okänt och inget
    påstås). dead_since: {nyckel: epoch} för nådatiden, muteras.
    """
    if not meter_configured(cfg):
        return "meter_missing", None
    entities = meter_entities(cfg)
    if not entities:
        # Drivrutin vald men inga entiteter (Pulse auto-upptäcks av
        # motorn): leta samma namnmönster som entity_health gör.
        for eid in sorted(states or {}):
            if re.match(r"sensor\..+_(?:strom_fas|current_phase|current_l)1$",
                        eid):
                entities = [eid]
                break
    if not entities:
        # Vald drivrutin utan entitet att läsa är ingen mätare att
        # styra efter — men bara om HA faktiskt svarat (states finns).
        return ("meter_missing", None) if states else (None, None)
    if not states:
        return None, None            # okänt läge: påstå ingenting
    # Fel sak vald som mätare (prissensor/prognos) är ett configfaktum
    # och pausar direkt, utan nådatid.
    for entity in entities:
        state = _d(states.get(entity))
        attrs = _d(state.get("attributes"))
        unit = str(attrs.get("unit_of_measurement") or "").strip().lower()
        blob = " ".join(str(x or "") for x in (
            entity, attrs.get("friendly_name"), attrs.get("attribution")))
        if unit in _PRICE_UNITS or _PRICE_SENSOR.search(blob) \
                or _FORECAST.search(blob):
            return "meter_wrong", entity
    kinds = {e: _state_kind(states.get(e)) for e in entities}
    if all(k != "live" for k in kinds.values()):
        first = dead_since.setdefault("meter", now_ts)
        if now_ts - first >= DEAD_GRACE_S:
            return "meter_dead", entities[0]
        return None, None            # nådatid: glapp pausar inte
    dead_since.pop("meter", None)
    # Frusen: huvudmätningen exakt oförändrad i en timme. Bara
    # effekt/ström — spänning kan stå stilla i ett friskt hus.
    main = entities[0]
    if not re.search(r"voltage|spanning|spänning", main, re.I):
        age = _age_s(states.get(main), now)
        if age is not None and age >= METER_FROZEN_S \
                and _number(states.get(main)) is not None:
            return "meter_frozen", main
    return None, None


def _indoor_verdict(cfg, states, indoor_sensors, now, dead_since, now_ts,
                    indoor_chosen=0):
    """(kod eller None, entitet) för innegivarna. Paus bara när alla
    inräknade givare är dåliga; en levande räcker för att värmen ska
    styra. indoor_sensors = givarna som faktiskt räknas in
    (homeassistant.indoor_sensors); indoor_chosen = antal valda i
    inställningarna. Valda men borträknade (rökdetektor/kallrum
    obekräftade) lämnar värmen utan innegivare att styra efter."""
    sensors = [s for s in (indoor_sensors or [])
               if isinstance(s, dict) and s.get("entity")]
    entities = [s["entity"] for s in sensors]
    if not entities:
        hp_indoor = _d(_d(_d(cfg).get("heat_pump")).get("entities")) \
            .get("indoor_temp")
        if isinstance(hp_indoor, str) and hp_indoor:
            entities = [hp_indoor]
    if not entities:
        if indoor_chosen:
            return "indoor_wrong", None
        # Ingen vald givare är verifieringens varning, inte grindens:
        # värme via pumpens kurva utan rumsgivare är ett medvetet val
        # hos en del hus och pausas inte här.
        return None, None
    if not states:
        return None, None
    verdicts = []
    for entity in entities:
        state = states.get(entity)
        kind = _state_kind(state)
        if kind != "live":
            verdicts.append(("indoor_dead", entity))
            continue
        value = _number(state)
        unit = str(_d(_d(state).get("attributes"))
                   .get("unit_of_measurement") or "").strip()
        if value is None or (unit in ("°C", "C", "") and not -10 <= value <= 40):
            verdicts.append(("indoor_wrong", entity))
            continue
        age = _age_s(state, now)
        if age is not None and age >= INDOOR_FROZEN_S:
            verdicts.append(("indoor_frozen", entity))
            continue
        verdicts.append((None, entity))
    if any(code is None for code, _e in verdicts):
        dead_since.pop("indoor", None)
        return None, None
    # Alla dåliga. Död kräver nådatid; frusen/orimlig är bevis nog.
    codes = {code for code, _e in verdicts}
    if codes == {"indoor_dead"}:
        first = dead_since.setdefault("indoor", now_ts)
        if now_ts - first < DEAD_GRACE_S:
            return None, None
    else:
        dead_since.pop("indoor", None)
    # Orsaken som visas: den mest bevisande (frusen/orimlig före död).
    for wanted in ("indoor_wrong", "indoor_frozen", "indoor_dead"):
        for code, entity in verdicts:
            if code == wanted:
                return code, entity
    return verdicts[0]


def sharp_controls(cfg) -> list:
    """Styrningar som faktiskt kan vara skarpa i huset. Samarbete-
    batteri (växelriktarens eget läge) och avstängd utrustning pausas
    aldrig — det finns ingen skarp styrning att pausa."""
    cfg = _d(cfg)
    out = []
    hp = _d(cfg.get("heat_pump"))
    eh = _d(cfg.get("electric_heat"))
    if (hp.get("enabled") and hp.get("driver")) \
            or (eh.get("enabled") and eh.get("zones")):
        out.append("heat")
    bat = _d(cfg.get("battery"))
    if bat.get("enabled") and str(bat.get("control") or "").lower() == "styr":
        out.append("battery")
    # Bil utan laddbox styrs inte (bara läsning) — ingen paus att visa.
    if cfg.get("chargers") or any(
            isinstance(ev, dict) and ev.get("charger")
            for ev in cfg.get("evs") or []):
        out.append("ev")
    spa = _d(cfg.get("spa"))
    if spa.get("enabled") and spa.get("driver"):
        out.append("spa")
    return out


# Klartext per kod. Svenska nycklar — översätts via i18n som all annan
# användartext (15 språk). Texten säger vad som pausats, varför, vad som
# fortsätter (grunden) och att det släpper av sig själv.
TEXTS = {
    "meter_missing": "Elmätaren saknas, så säkringsskyddet är blint. "
                     "Skarp laststyrning är pausad tills en elmätare är "
                     "vald under Inställningar. Husets egen grundstyrning "
                     "fortsätter som vanligt.",
    "meter_dead": "Elmätaren svarar inte, så säkringsskyddet är blint. "
                  "Skarp laststyrning är pausad tills mätaren lever "
                  "igen — då återupptas den av sig själv. Husets egen "
                  "grundstyrning fortsätter som vanligt.",
    "meter_frozen": "Elmätaren har visat exakt samma värde i över en "
                    "timme och verkar ha fastnat. Skarp laststyrning är "
                    "pausad tills mätaren rör sig igen — då återupptas "
                    "den av sig själv. Husets egen grundstyrning "
                    "fortsätter som vanligt.",
    "meter_wrong": "Det som är valt som elmätare är ingen mätare (det "
                   "ser ut som en prissensor eller prognos), så "
                   "säkringsskyddet är blint. Skarp laststyrning är "
                   "pausad tills riktiga elmätaren är vald under "
                   "Inställningar. Husets egen grundstyrning fortsätter "
                   "som vanligt.",
    "indoor_dead": "Innegivaren svarar inte, så värmen styrs inte "
                   "skarpt just nu. Pumpens eget börvärde gäller tills "
                   "givaren lever igen — då återupptas styrningen av "
                   "sig själv. Övrig styrning påverkas inte.",
    "indoor_frozen": "Innegivaren har visat exakt samma värde i över "
                     "ett dygn och verkar ha fastnat, så värmen styrs "
                     "inte skarpt just nu. Pumpens eget börvärde gäller "
                     "tills givaren rör sig igen — då återupptas "
                     "styrningen av sig själv. Övrig styrning påverkas "
                     "inte.",
    "indoor_wrong": "Innegivaren visar ett värde som inte kan stämma "
                    "inne, så värmen styrs inte skarpt just nu. "
                    "Pumpens eget börvärde gäller tills en riktig "
                    "givare är vald under Inställningar, Givare. Övrig "
                    "styrning påverkas inte.",
}

CONTROL_SV = {"heat": "värme", "battery": "batteri", "ev": "bil",
              "spa": "spabad"}


def assess(cfg, states, indoor_sensors=None, now=None, dead_since=None,
           now_ts=None, indoor_chosen=0) -> dict:
    """{"paused": {styrning: kod}, "reasons": [{control, code, text,
    entity}]} — tom paused = allt får styra skarpt.

    dead_since bär nådatiden mellan varv (motorn äger dict:en); utan
    den räknas död givare som nyss död och pausar inte än.
    """
    now = now or datetime.now(timezone.utc)
    now_ts = time.time() if now_ts is None else now_ts
    dead_since = {} if dead_since is None else dead_since
    states = states if isinstance(states, dict) else {}
    controls = sharp_controls(cfg)
    paused, reasons = {}, []
    meter_code, meter_entity = _meter_verdict(
        cfg, states, now, dead_since, now_ts)
    if meter_code:
        for control in controls:
            paused[control] = meter_code
        reasons.append({"control": "all", "code": meter_code,
                        "entity": meter_entity,
                        "text": TEXTS[meter_code]})
    if "heat" in controls and "heat" not in paused:
        indoor_code, indoor_entity = _indoor_verdict(
            cfg, states, indoor_sensors, now, dead_since, now_ts,
            indoor_chosen=indoor_chosen)
        if indoor_code:
            paused["heat"] = indoor_code
            reasons.append({"control": "heat", "code": indoor_code,
                            "entity": indoor_entity,
                            "text": TEXTS[indoor_code]})
    return {"paused": paused, "reasons": reasons}


def public_state(gate, shadow_active: bool):
    """Pausläget som webben/ewapp/Android-appen visar, eller None.

    Samma form överallt (webdashboardens banderoll, ewapps
    /api/shadow, native Android-banderoll): {"paused": [styrningar],
    "reasons": [{control, code, text}], "ts": epoch}. Motorns
    persisterade tillstånd läses bara — grinden räknas aldrig om i
    visningslagret, så alla ytor visar samma sanning motorn styr
    efter. I skuggläge är pausen meningslös och visas inte. Bara
    fasta styrningar/koder släpps igenom; trasigt tillstånd ger None
    (inget påstås) i stället för en halv banderoll.
    """
    if shadow_active or not isinstance(gate, dict):
        return None
    paused = gate.get("paused")
    if not isinstance(paused, dict) or not paused:
        return None
    controls = [c for c in CONTROLS if c in paused]
    if not controls:
        return None
    reasons = []
    for reason in gate.get("reasons") or []:
        if not isinstance(reason, dict) or not reason.get("text"):
            continue
        reasons.append({
            "control": reason.get("control")
            if reason.get("control") in CONTROLS + ("all",) else "all",
            "code": reason.get("code")
            if reason.get("code") in CODES else "unknown",
            "text": reason["text"],
        })
    return {"paused": controls, "reasons": reasons, "ts": gate.get("ts")}


def telemetry_tags(state) -> list:
    """Anonymt: bara "sharpgate:<styrning>:<kod>" ur fasta listor."""
    tags = []
    for control, code in sorted(_d(_d(state).get("paused")).items()):
        if control in CONTROLS and code in CODES:
            tags.append(f"sharpgate:{control}:{code}")
    return tags


class Gate:
    """Motorns grindtillstånd: nådatid + senaste bedömning + persistens.

    refresh() anropas varje varv i main-loopen. Tillståndet skrivs till
    ew_settings bara vid ändring, så webben/appen visar samma paus
    motorn styr efter utan att räkna om den. Loggar övergångar en gång.
    """

    def __init__(self):
        self._dead_since: dict = {}
        self.state: dict = {"paused": {}, "reasons": []}
        self._persisted: str | None = None

    def paused(self, control: str) -> str | None:
        """Orsakskod om styrningen är pausad, annars None."""
        return _d(self.state.get("paused")).get(control)

    def clear(self, save=None, now_ts=None):
        """Nolla pausen även persisterat (globalt skuggläge: allt är
        redan skugga, en gammal paus i ew_settings skulle ljuga i
        telemetri/banderoll). Skriver bara vid faktisk ändring."""
        had = bool(_d(self.state.get("paused")))
        self.state = {"paused": {}, "reasons": []}
        self._dead_since.clear()
        if had or self._persisted not in (None, repr([])):
            self._persist(save, now_ts)

    def refresh(self, cfg, states, indoor_sensors=None, now=None,
                now_ts=None, save=None, log=print, indoor_chosen=0) -> dict:
        before = dict(_d(self.state.get("paused")))
        self.state = assess(cfg, states, indoor_sensors, now=now,
                            dead_since=self._dead_since, now_ts=now_ts,
                            indoor_chosen=indoor_chosen)
        after = dict(_d(self.state.get("paused")))
        if after != before:
            for reason in self.state["reasons"]:
                if reason["code"] not in before.values():
                    log(f"⏸️ Skarp-grind: {reason['text']}")
            for control in before:
                if control not in after:
                    log(f"▶️ Skarp-grind: {CONTROL_SV.get(control, control)} "
                        "styrs skarpt igen — givaren lever.")
            self._persist(save, now_ts)
        return self.state

    def _persist(self, save, now_ts):
        payload = {
            "paused": dict(_d(self.state.get("paused"))),
            "reasons": [{"control": r["control"], "code": r["code"],
                         "text": r["text"]}
                        for r in self.state.get("reasons") or []],
            "ts": int(now_ts if now_ts is not None else time.time()),
        }
        key = repr(sorted(payload["paused"].items()))
        if key == self._persisted:
            return
        self._persisted = key
        try:
            if save is not None:
                save(payload)
            else:
                import ew_settings
                ew_settings.update(**{SETTING_KEY: payload})
        except Exception:
            pass            # visningen får aldrig störa styrningen
