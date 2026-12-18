"""Installationsguide A: checklista till vänster, en fråga per skärm.

Emil valde variant A (artefakt energywizard-installationsguide-forslag):
checklistan ligger till vänster, varje skärm ställer en fråga, förslaget är
förvalt med en mening om varför, och guiden frågar aldrig det Home Assistant
redan vet (ort/koordinater, land, elområde). Guiden minns var man var, så
den går att lämna och återuppta.

Den här modulen är ren logik: stegen, rangordningen av mätare/givare,
fakta som redan är kända och det sparade läget. Webben
(webdashboard/static/app.js) ritar checklistan och skärmarna; valen sparas
som förut via entitetsväljaren. Kopplar till #974 (mätarval med
rekommendation) och #975 (?-hjälp vid varje val).
"""
from __future__ import annotations

import re

import meter_choice

# Sex steg, huvudmätaren är steg 3 (exemplet i artefakten). Frågan är det
# enda skärmen frågar; help är ?-hjälpens nyckel i webben (#975).
STEPS = (
    {"id": "plats", "title": "Ort", "question": "Stämmer orten?", "help": "place"},
    {"id": "varme", "title": "Värme", "question": "Hur värms huset?", "help": "heat_pump"},
    {"id": "huvudmatare", "title": "Huvudmätare",
     "question": "Vilken mätare sitter på inkommande el?", "help": "main_meter"},
    {"id": "sol_batteri", "title": "Sol och batteri",
     "question": "Har huset solceller, batteri eller spa?", "help": "solar"},
    {"id": "bil_laddare", "title": "Bil och laddare",
     "question": "Vilken bil och laddare ska planeras?", "help": "cars"},
    {"id": "elpris_klart", "title": "Elpris och klart",
     "question": "Stämmer elpriset?", "help": "price"},
)
STEP_IDS = tuple(s["id"] for s in STEPS)

# Riktig givare före prognos: en prognos (Forecast.Solar, Solcast, väder)
# mäter ingenting och ska aldrig väljas som givare.
_FORECAST = re.compile(
    r"forecast|prognos|solcast|forecast\.solar|met\.no|openmeteo|weather|väder",
    re.I)


def rank_sensors(entities: list[dict]) -> list[dict]:
    """Givare rangordnade: riktig mätning först, prognos sist med varning.

    Ändrar inte indata. Varje rad får verdict ("ok"/"warn"), reason och rank.
    """
    out = []
    for e in entities or []:
        text = f"{e.get('entity', '')} {e.get('name', '')} {e.get('maker', '')}"
        if _FORECAST.search(text):
            out.append({**e, "verdict": "warn", "rank": 1,
                        "reason": "Det här är en prognos, inte en mätare. "
                                  "Välj den riktiga givaren i stället."})
        else:
            out.append({**e, "verdict": "ok", "rank": 0, "reason": ""})
    out.sort(key=lambda e: (e["rank"], str(e.get("name", "")).lower()))
    return out


def rank_meters(entities: list[dict]) -> list[dict]:
    """Huvudmätarkandidater rangordnade, bästa först (#974).

    Tibber Pulse/P1/HAN före växelriktarens mätare före laddboxens mätare;
    fel sorts givare (Max/Min/Genomsnittlig/Elproduktion) sist. Listan
    rekommenderar — den är inte en likvärdig meny att gissa ur.
    """
    return meter_choice.annotate(entities or [])


def recommended_meter(entities: list[dict]) -> dict | None:
    """Förslaget som förväljs i steg 3, med en mening om varför.

    Bara ett säkert förslag förväljs (meter_choice.recommend_main); finns
    inget säkert förslag returneras None och guiden säger det rakt ut i
    stället för att gissa.
    """
    rec = meter_choice.recommend_main(entities or [])
    if not rec:
        return None
    return {"entity": rec["entity"], "name": rec.get("name") or rec["entity"],
            "state": rec.get("state"), "unit": rec.get("unit"),
            "source": rec.get("source"), "why": rec.get("reason") or ""}


def known_facts() -> dict:
    """Det Home Assistant/installationen redan vet — guiden frågar det aldrig.

    Ort och koordinater kommer från HA:s hemzon (zone.home) eller inställd
    position, ortnamnet slås upp som i verifieringen (#989/PR #991). Land
    och elområde kommer från prisinställningen. Saknas positionen sägs det
    ärligt (known=False) i stället för att reservläget låtsas vara orten.
    """
    facts: dict = {"place_known": False}
    try:
        import weather
        lat, lon = weather.refresh_location()
        if weather.LOCATION_SOURCE != "reserv":
            facts.update(place_known=True, latitude=round(lat, 2),
                         longitude=round(lon, 2),
                         place_source=weather.LOCATION_SOURCE,
                         place_name=weather.place_name(lat, lon))
    except Exception:
        pass
    try:
        import nordpool
        cost = nordpool.cost_settings()
        facts.update(country=cost.get("country"), price_area=cost.get("area"),
                     currency=cost.get("currency"))
        # #1013: ett elområde ingen valt är en gissning (SE3-default), inte ett känt faktum.
        if nordpool._setting("price_area", "PRICE_AREA") is None:
            facts["price_area"] = None
            facts["price_area_suggestion"] = _price_area_suggestion(
                facts.get("country"), facts.get("latitude"), facts.get("longitude"))
    except Exception:
        pass
    return facts


def _price_area_suggestion(country, lat, lon):
    import nordpool
    import price_area_guess
    entities = []
    try:
        for entity in nordpool._price_entities():
            state = nordpool._ha_state(entity)
            if state:                         # bara en sensor som faktiskt finns i HA
                entities.append((entity, state.get("attributes") or {}))
    except Exception:
        pass
    return price_area_guess.suggest(country, lat, lon, entities)


def normalize_progress(body) -> dict:
    """Sparat läge i checklistan: vilket steg man är på och vilka som är klara.

    Tål gammalt/trasigt innehåll: okända steg släpps, steget kläms till
    0..5. Det är det här som gör guiden återupptagbar.
    """
    body = body if isinstance(body, dict) else {}
    try:
        step = int(body.get("step") or 0)
    except (TypeError, ValueError):
        step = 0
    step = max(0, min(step, len(STEPS) - 1))
    done = [s for s in (body.get("done") or []) if s in STEP_IDS]
    # Ordningen i checklistan, utan dubbletter.
    done = [s for s in STEP_IDS if s in set(done)]
    return {"step": step, "done": done}


def build_guide(discovery: dict | None = None, known: dict | None = None,
                progress=None) -> dict:
    """Allt webben behöver för att rita guiden ur en skanning.

    `discovery` är entitetsväljarens svar (kan saknas före skanning);
    `known` är known_facts() (hämtas annars); `progress` är sparat läge.
    """
    d = discovery if isinstance(discovery, dict) else {}
    known = known if isinstance(known, dict) else known_facts()
    meters = rank_meters(d.get("power_sensors") or [])
    found = {
        "plats": bool(known.get("place_known")),
        "varme": bool(d.get("heat_pump") or d.get("radiators")),
        "huvudmatare": bool(d.get("power_meter") or meters),
        "sol_batteri": bool(d.get("solar") or d.get("battery") or d.get("spa")),
        "bil_laddare": bool(d.get("cars") or d.get("chargers")),
        # #1013: ett föreslaget men obekräftat elområde är inte klart.
        "elpris_klart": bool(known.get("price_area") or
                             (known.get("country") and not known.get("price_area_suggestion"))),
    }
    steps = [{**s, "found": found[s["id"]]} for s in STEPS]
    return {"steps": steps, "known": known, "meters": meters,
            "recommended_meter": recommended_meter(d.get("power_sensors") or []),
            "progress": normalize_progress(progress)}
