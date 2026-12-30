"""Förslag och felval för elmätarval (#974, variant A "Bekräfta förslaget").

Vid en riktig installation 2026-12-16 stod användaren mellan fem likadana
Tibber Pulse-sensorer (Effekt, Elproduktion, Genomsnittlig, Max, Min) utan
att kunna veta vilken som är husets huvudmätare. EnergyWizard kan räkna ut
det: huvudmätaren är den momentana effekten (state_class measurement),
inte ett medelvärde, ett extremvärde eller produktionen. Den här modulen
klassar varje effektsensor så webben kan förvälja/märka förslaget och
stoppa fel val med en varning i stället för att tyst spara det.

Klassningen är medvetet försiktig: bara tydliga felval märks "wrong".
En sensor vi inte känner igen är "ok" - användaren kan ha en mätare med
eget namn som är helt rätt, och den ska aldrig stoppas på en gissning.

Installationsguide A rangordnar i stället för att bara lista: Tibber
Pulse/P1/HAN (nätmätare) före växelriktarens mätare före laddboxens
mätare. De två sista märks "warn" - de mäter bara en del av huset (eller
uppdateras långsamt) och varnas, men stoppas inte: för en del hus är de
det enda som finns. Varje rad får source och rank så webben kan visa
ordningen och förvälja förslaget med en mening om varför.
"""
import re

# Ord som betyder att sensorn INTE är momentan förbrukningseffekt.
_WRONG = [
    # Prissensor (Tibber Price Sensor) är ingen mätare, oavsett enhet
    # i listan (veckokoll punkt 5).
    (re.compile(r"price[._ ]?sensor|elpris|spotpris|tibber.*price|"
                r"price.*tibber|_price$|prisgivare|forecast[._ ]?solar|"
                r"solcast", re.I),
     "Det här är en prissensor eller prognos, inte en elmätare. Den "
     "mäter ingen effekt."),
    (re.compile(r"max|peak|topp", re.I),
     "Det här är den högsta effekten under en period, inte effekten just nu."),
    (re.compile(r"min[ _-]?effekt|min[ _-]?power|minimum|lägsta", re.I),
     "Det här är den lägsta effekten under en period, inte effekten just nu."),
    (re.compile(r"genomsnitt|average|medel|snitt", re.I),
     "Det här är ett medelvärde över tid, inte effekten just nu."),
    (re.compile(r"elproduktion|produktion|production|export|sol", re.I),
     "Det här är produktion/export (det du säljer), inte husets förbrukning."),
    (re.compile(r"ackumulerad|accumulated|total.?energi|energy.?total|förbrukning.?timme", re.I),
     "Det här är energi över tid (kWh), inte effekt just nu (W)."),
]
# Ord som pekar på en riktig huvudmätare: nätmätare med momentan effekt.
_MAIN_HINT = re.compile(
    r"tibber pulse|pulse|p1\b|han\b|elmätare|smart ?meter|power ?meter|nät|grid|import|netto|förbrukning|consumption|dsmr|homewizard|currently delivered|verbruik|slimme meter",
    re.I)
_PLAIN_POWER = re.compile(r"(^|[ _])(effekt|power|watt)(?![a-zåäö])", re.I)
# Källan avgör rangordningen. Nätmätare sitter på inkommande el och ser
# hela huset; växelriktaren ser sin egen produktion/förbrukning och
# laddboxen bara bilen. Easee Equalizer är undantaget: den ÄR en nätmätare.
_PULSE = re.compile(r"tibber pulse|pulse", re.I)
_P1 = re.compile(r"\bp1\b|\bhan\b|homewizard|dsmr|slimme meter|equalizer|kaifa|aidon|kamstrup|landis", re.I)
_INVERTER = re.compile(
    r"växelriktare|inverter|solaredge|huawei|fronius|sma\b|growatt|enphase|"
    r"goodwe|solis|sungrow|deye|victron|ferroamp|solax|kostal|apsystems|"
    r"saj\b|sigenergy|alpha ?ess|givenergy", re.I)
_CHARGER = re.compile(
    r"laddbox|charger|wallbox|easee|zaptec|charge ?amps|garo|ctek|go-?e|"
    r"webasto|ensto|defa|nex ?blue|ocpp", re.I)


def _source(text: str) -> str:
    if _PULSE.search(text):
        return "pulse"
    if _P1.search(text):
        return "p1"
    if _INVERTER.search(text):
        return "inverter"
    if _CHARGER.search(text):
        return "charger"
    if _MAIN_HINT.search(text):
        return "grid"
    return "other"


# Lägre rank = bättre huvudmätare. Pulse/P1 först, sedan annan nätmätare,
# vanlig effektsensor, växelriktare, laddbox och fel sorts givare sist.
_RANK = {"pulse": 0, "p1": 1, "grid": 2, "other": 3, "inverter": 4, "charger": 5}


def classify(entity: str, name: str = "", state_class: str | None = None,
             unit: str | None = None, maker: str = "") -> dict:
    """{"verdict", "reason", "source", "rank"} för en effektsensor som
    kandidat till husets huvudmätare. verdict är "recommended" (förslaget),
    "ok", "warn" (växelriktare/laddbox - varnas, stoppas inte) eller
    "wrong" (fel sorts givare, stoppas)."""
    text = f"{entity} {name} {maker or ''}"
    source = _source(text)
    base = {"source": source, "rank": _RANK[source]}
    for rx, reason in _WRONG:
        if rx.search(text):
            return {"verdict": "wrong", "reason": reason, **base, "rank": 6}
    if unit and unit not in ("W", "kW"):
        return {"verdict": "wrong",
                "reason": f"Enheten är {unit}, inte W. Huvudmätaren ska visa effekt just nu.",
                **base, "rank": 6}
    if state_class and state_class != "measurement":
        return {"verdict": "wrong",
                "reason": "Sensorn är en räknare över tid, inte effekten just nu.",
                **base, "rank": 6}
    if source == "inverter":
        return {"verdict": "warn",
                "reason": "Växelriktarens mätare ser inte hela huset och uppdateras "
                          "ofta långsamt. En Tibber Pulse eller P1-mätare på inkommande "
                          "el är bättre som huvudmätare.",
                **base}
    if source == "charger":
        return {"verdict": "warn",
                "reason": "Laddboxens mätare ser bara bilens laddning, inte hela huset. "
                          "Den duger inte som huvudmätare om det finns en Pulse eller "
                          "P1-mätare.",
                **base}
    if source in ("pulse", "p1", "grid") and _PLAIN_POWER.search(text):
        why = ("Tibber Pulse sitter på inkommande el och visar hela husets effekt "
               "just nu, per fas - det är den EnergyWizard behöver för säkringsskydd "
               "och planering." if source == "pulse" else
               "Mätaren sitter på inkommande el och visar hela husets effekt just nu "
               "- det är den EnergyWizard behöver för säkringsskydd och planering.")
        return {"verdict": "recommended", "reason": why, **base}
    if state_class == "measurement" and _PLAIN_POWER.search(text):
        return {"verdict": "recommended",
                "reason": "Momentan effekt (uppdateras löpande) - rätt sorts givare "
                          "för en huvudmätare.",
                **base}
    return {"verdict": "ok", "reason": "", **base}


def annotate(entities: list[dict]) -> list[dict]:
    """Lägger verdict/reason på varje entitet (entity/name/state_class/unit)
    och sorterar förslaget först, fel val sist. Ändrar inte indata."""
    out = []
    for e in entities or []:
        c = classify(e.get("entity", ""), e.get("name", ""),
                     e.get("state_class"), e.get("unit"),
                     e.get("maker") or e.get("device_name") or "")
        out.append({**e, **c})
    verdict_rank = {"recommended": 0, "ok": 1, "warn": 2, "wrong": 3}
    out.sort(key=lambda e: (e["rank"], verdict_rank.get(e["verdict"], 1),
                            str(e.get("name", "")).lower()))
    return out


def recommend_main(entities: list[dict]) -> dict | None:
    """Bästa förslaget till husets huvudmätare, eller None om inget är säkert.
    Bara en entydig rekommenderad sensor föreslås - vid tvekan inget förval,
    hellre fråga än gissa fel mätare."""
    annotated = annotate(entities)
    recs = [e for e in annotated if e["verdict"] == "recommended"]
    if not recs:
        return None
    # Rangordningen avgör: Pulse före P1 före annan nätmätare före vanlig
    # effektsensor. Bara när bästa ranken delas av flera är det oklart -
    # då inget förval, hellre fråga än gissa fel mätare.
    best = min(e["rank"] for e in recs)
    pool = [e for e in recs if e["rank"] == best]
    return pool[0] if len(pool) == 1 else None
