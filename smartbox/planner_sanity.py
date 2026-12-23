"""Planner-lärdom 1+5 (Emil 2026-12-23): givare/SOC som ljuger och
inställningar som säger emot varandra.

Rotorsak först, varning sista skydd:
1. Innegivare i källare/tvättstuga (Anton: Matkällare + Tvättstuga styrde
   värmen) räknas inte in i innetemperaturen förrän ägaren bekräftat att
   givaren verkligen ska styra — samma mönster som utegivaren i
   innegivarlistan (#149). Skanningen föreslår dem aldrig; det här stänger
   hålet för redan valda givare. Bilens laddnivåentitet som heter
   målladdning/target (Anton: Kia PHEV:s SOC-entitet var målladdningen
   100 %, planeraren trodde bilen alltid var full) väljs aldrig av
   skanningen och läses som okänd laddnivå tills ägaren bekräftat den
   eller bytt till den riktiga entiteten ur skanningen med ett tryck.
   Samma sak för en laddnivå som stått på 100 % i minst en vecka.
5. Motsägelser — effektvakten av men höglastfönstret på, spa i
   inga-bad-läge med badtider satta, effektavgiften av men ett effekttak
   satt — ändras aldrig tyst. De blir en fråga med ett tryck att rätta
   åt det håll ägaren väljer, eller bekräfta att det är meningen.
   Emil har ingen effektavgift: den förblir av, rättningen tar bort
   taket eller bekräftar läget, den slår aldrig på en avgift.

Ren logik här: frågorna byggs ur config + inställningar + fakta, och
verifieringen (verification.py) visar dem som kort. Bekräftelser sparas
som fingeravtryck i ew_settings "sanity_confirmed", så samma fråga inte
tjatar efter ett svar — men ändras givaren/entiteten/värdena frågar vi
igen om det nya. Ingenting här styr något; försiktigt läge är att den
misstänkta givaren/entiteten inte används förrän svaret finns.
"""
from __future__ import annotations

import hashlib
import json
import re

CONFIRMED_KEY = "sanity_confirmed"
SOC_WATCH_KEY = "sanity_soc_watch"

# Rum som inte är vistelserum: kalla rum drar ner innetemperaturen och
# värmen styrs efter källaren i stället för vardagsrummet. Bara de rum
# Emil namngav (källare/tvättstuga) + samma ord på engelska — garage och
# förråd flaggas inte här, de kan vara uppvärmda vistelseytor.
COLD_ROOM = re.compile(
    r"källare|kallare|tvättstuga|tvattstuga|basement|cellar|laundry",
    re.I)

# En laddnivåentitet som heter målladdning/target är börvärdet bilen ska
# laddas till, inte laddnivån den har. Samma familj som husbatteriets
# SOC-rangordning redan utesluter (discovery._soc_rank).
TARGET_SOC = re.compile(
    r"målladdning|malladdning|target|desired|setpoint|börvärde|borvarde|"
    r"laddgräns|laddgrans|charge.?limit|charging.?limit|limit.?soc|"
    r"max.?soc|min.?soc|reserve",
    re.I)

_AUX_BATTERY = re.compile(
    r"12 ?v\b|auxiliary|\baux\b|car battery|starter|startbatteri|hjälpbatteri",
    re.I)

# Vistelserum för ett-tryck-rättningen: bara en givare som tydligt sitter
# där folk vistas föreslås, aldrig en gissning bland okända namn.
LIVING_ROOM = re.compile(
    r"vardagsrum|living|allrum|sovrum|bedroom|kök|kok|kitchen|hall|"
    r"kontor|office|barnrum|gästrum|gastrum",
    re.I)
_NOT_ROOM = re.compile(
    r"cpu|processor|battery|batteri|tesla|leaf|car|bil|inverter|"
    r"växelriktare|framledning|retur|forward|return|brine|köldbärare|"
    r"varmvatten|hot ?water|dhw|spa|pool|bad|tank|frys|kyl|freezer|"
    r"fridge|motor|chip|disk|nas|router|compressor|kompressor|"
    r"utomhus|outdoor|outside|garage|förråd|forrad|uterum",
    re.I)

FULL_SOC = 99.5
FULL_MIN_DAYS = 7
FULL_MIN_SAMPLES = 20


def _d(v) -> dict:
    return v if isinstance(v, dict) else {}


def fingerprint(code: str, identity) -> str:
    raw = json.dumps([code, identity], ensure_ascii=False, sort_keys=True,
                     default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def is_cold_room_sensor(entity=None, label=None) -> bool:
    return bool(COLD_ROOM.search(f"{entity or ''} {label or ''}"))


def is_target_soc(entity=None, name=None) -> bool:
    return bool(TARGET_SOC.search(f"{entity or ''} {name or ''}"))


def confirmed_fingerprints(settings) -> set:
    raw = _d(settings).get(CONFIRMED_KEY)
    return {str(x) for x in raw} if isinstance(raw, list) else set()


def indoor_confirmed(settings, sensors) -> bool:
    """Har ägaren bekräftat just den här uppsättningen kalla givare?

    Samma fingeravtryck som frågan i verifieringen: byts en givare
    frågar vi igen, bekräftelsen följer aldrig med till en ny givare."""
    cold = [s for s in (sensors or []) if isinstance(s, dict)
            and is_cold_room_sensor(s.get("entity"), s.get("label"))]
    if not cold:
        return True
    identity = {"sensors": sorted(
        str(s.get("entity") or s.get("label")) for s in cold)}
    return fingerprint("indoor_cold_room", identity) \
        in confirmed_fingerprints(settings)


def car_soc_confirmed(settings, car_id, soc_entity, code="car_soc_target"):
    identity = {"car": str(car_id), "soc": soc_entity}
    return fingerprint(code, identity) in confirmed_fingerprints(settings)


def _question(code, identity, title, desc, warn_note, yes, fix_actions,
              fix_text, confirmed_as, settings):
    fp = fingerprint(code, identity)
    return {
        "id": f"sanity_{code}" if not identity.get("car") else
              f"sanity_{code}_{identity['car']}",
        "code": code,
        "fingerprint": fp,
        "identity": identity,
        "title": title,
        "desc": desc,
        "warn_note": warn_note,
        "yes_label": yes,
        "fix_actions": fix_actions,
        "fix_text": fix_text,
        "confirmed_as": confirmed_as,
        "confirmed": fp in confirmed_fingerprints(settings),
    }


def _indoor_question(cfg, settings, indoor_labels):
    sensors = [s for s in (_d(settings.get("sensors")).get("indoor") or [])
               if isinstance(s, dict)]
    cold = [s for s in sensors
            if is_cold_room_sensor(s.get("entity"), s.get("label"))]
    labels = [str(s.get("label") or s.get("entity")) for s in cold]
    if not labels:
        # Verifieringen kan få bara etiketterna (äldre anropare): samma
        # fråga, men utan entitet att byta — rättningen går via skanningen.
        labels = [str(x) for x in (indoor_labels or [])
                  if is_cold_room_sensor(None, x)]
        cold = [{"label": x} for x in labels]
    if not labels:
        return None
    names = ", ".join(labels)
    identity = {"sensors": sorted(
        str(s.get("entity") or s.get("label")) for s in cold)}
    return _question(
        "indoor_cold_room", identity,
        "Innegivare i källare eller tvättstuga: {namn}".replace("{namn}", names),
        "Givaren {namn} sitter i ett kallt rum och räknas inte in i "
        "innetemperaturen just nu, så värmen styrs inte efter källaren. "
        "Sitter den verkligen i ett rum ni vistas i kan ni bekräfta den, "
        "annars byter ett tryck till en givare i ett vistelserum ur "
        "skanningen om en sådan finns.".replace("{namn}", names),
        "En givare i källare eller tvättstuga visar kallare än rummen ni "
        "vistas i. Styr värmen efter den blir det för varmt inne.",
        "Ja, den ska styra värmen",
        [{"id": "replace_indoor_from_scan",
          "label": "Byt till givare i vistelserum"}],
        "Välj en givare i ett rum ni vistas i under Inställningar, "
        "Givare. Tills dess räknas den kalla givaren inte in.",
        "Innegivare i källare/tvättstuga bekräftad: {namn}".replace(
            "{namn}", names),
        settings)


def always_full(evidence) -> bool:
    """Laddnivå som stått på 100 % minst en vecka med många avläsningar.

    evidence: {"samples": n, "days": spann i dygn, "min": lägsta värde}
    eller en lista med värden + "days" bredvid. En bil som verkligen
    står full en vecka flaggas som fråga, aldrig som fel — ägaren
    bekräftar med ett tryck och frågan tystnar för den entiteten."""
    ev = _d(evidence)
    try:
        samples = int(ev.get("samples") or 0)
        days = float(ev.get("days") or 0)
        lowest = float(ev.get("min"))
    except (TypeError, ValueError):
        return False
    return (samples >= FULL_MIN_SAMPLES and days >= FULL_MIN_DAYS
            and lowest >= FULL_SOC)


def _car_questions(cfg, settings, facts):
    out = []
    history = _d(_d(facts).get("car_soc_history"))
    for car in cfg.get("evs") or []:
        if not isinstance(car, dict) or car.get("driver") == "manual":
            continue
        soc = _d(car.get("entities")).get("soc")
        if not isinstance(soc, str) or not soc:
            continue
        name = str(car.get("name") or car.get("id") or "Bil")
        identity = {"car": str(car.get("id") or name), "soc": soc}
        if is_target_soc(soc):
            out.append(_question(
                "car_soc_target", identity,
                "Bilens laddnivå ser ut som målladdning: {namn}".replace(
                    "{namn}", name),
                "Entiteten {entitet} heter målladdning eller target, så "
                "den visar nivån bilen ska laddas till — inte nivån den "
                "har. Den läses som okänd laddnivå just nu, så planeraren "
                "tror inte att bilen alltid är full. Ett tryck byter "
                "till bilens riktiga laddnivåentitet ur skanningen om "
                "den finns där.".replace("{entitet}", soc),
                "Målladdningen står ofta på 100 %. Läses den som laddnivå "
                "planeras ingen laddning alls.",
                "Ja, det är laddnivån",
                [{"id": "replace_car_soc_from_scan",
                  "label": "Byt till riktig laddnivåentitet"}],
                "Välj bilens laddnivåentitet under Inställningar, Bilar. "
                "Tills dess behandlas laddnivån som okänd.",
                "Bilens laddnivåentitet bekräftad: {namn}".replace(
                    "{namn}", name),
                settings))
        elif always_full(history.get(str(car.get("id")))):
            out.append(_question(
                "car_soc_always_full", identity,
                "Bilens laddnivå har stått på 100 % länge: {namn}".replace(
                    "{namn}", name),
                "Entiteten {entitet} har visat 100 % vid varje avläsning "
                "i minst en vecka. Det kan vara en målladdning eller en "
                "fryst sensor i stället för bilens verkliga laddnivå. "
                "Ett tryck byter till en annan laddnivåentitet ur "
                "skanningen om en sådan finns.".replace("{entitet}", soc),
                "Står laddnivån alltid på 100 % planeras ingen laddning, "
                "även när bilen är tom.",
                "Ja, bilen står full",
                [{"id": "replace_car_soc_from_scan",
                  "label": "Byt till riktig laddnivåentitet"}],
                "Välj bilens laddnivåentitet under Inställningar, Bilar, "
                "eller bekräfta att bilen verkligen står full.",
                "Bilens laddnivå på 100 % bekräftad: {namn}".replace(
                    "{namn}", name),
                settings))
    return out


def _contradictions(settings, db):
    out = []
    # Effektvakten av + höglastfönstret på: fönstret styr ingenting när
    # vakten är av, så någon av dem är troligen fel satt.
    if db.get("peak_shaving_enabled") is False \
            and settings.get("power_high_enabled") is True:
        out.append(_question(
            "peak_off_high_on",
            {"peak_shaving_enabled": False, "power_high_enabled": True,
             "hours": settings.get("power_high_hours")},
            "Effektvakten är av men höglastfönstret är på",
            "Höglastfönstret används bara av effektvakten. Är vakten av "
            "gör fönstret ingenting, så antingen ska vakten på eller "
            "fönstret av. Ingenting ändras förrän ni väljer.",
            "Två inställningar säger emot varandra. Välj vilken som gäller.",
            "Behåll som det är",
            [{"id": "peak_on", "label": "Slå på effektvakten"},
             {"id": "high_off", "label": "Stäng av höglastfönstret"}],
            "Slå på effektvakten eller stäng av höglastfönstret under "
            "Inställningar.",
            "Effektvakt av med höglastfönster på — bekräftat",
            settings))
    # Spa i inga-bad-läge med tider satta: tiderna betyder då tider man
    # INTE badar. Var de menade som badtider svalnar badet exakt när man
    # vill bada.
    windows = settings.get("spa_bath_windows")
    on_days = [w for w in windows if isinstance(w, dict) and w.get("on")] \
        if isinstance(windows, list) else []
    if settings.get("spa_bath_mode") == "nobath" and on_days:
        out.append(_question(
            "spa_nobath_windows",
            {"mode": "nobath",
             "windows": [[w.get("from"), w.get("to")] for w in on_days]},
            "Spabadet står på inga bad men har badtider satta",
            "I läget inga bad betyder de satta tiderna tider ni inte "
            "badar, och badet får svalna då. Var tiderna menade som "
            "badtider byter ett tryck läge, så badet är varmt de tiderna "
            "i stället. Ingenting ändras förrän ni väljer.",
            "Samma tider betyder motsatsen i de två lägena. Välj vilket "
            "som gäller.",
            "Tiderna är inga-bad-tider",
            [{"id": "spa_bath_mode", "label": "Tiderna är badtider"},
             {"id": "spa_clear_windows", "label": "Ta bort tiderna"}],
            "Byt spabadets läge eller tider under Inställningar, Spabad.",
            "Spabadets inga-bad-tider bekräftade",
            settings))
    # Effektavgift av + effekttak satt: taket hör till avgiften. Emil har
    # ingen effektavgift och det förblir rätt — rättningen tar bort
    # taket, den slår aldrig på en avgift åt någon.
    cap = _d(settings.get("capacity_tariff"))
    cap_target = cap.get("target_kw") or cap.get("kw_limit")
    try:
        cap_target = float(cap_target) if cap_target else None
    except (TypeError, ValueError):
        cap_target = None
    hog = db.get("power_limit_kw_hog") or 0
    bas = db.get("power_limit_kw_bas") or 0
    try:
        hog, bas = float(hog), float(bas)
    except (TypeError, ValueError):
        hog = bas = 0.0
    if not cap.get("enabled") and (cap_target or hog > 0 or bas > 0):
        out.append(_question(
            "capacity_off_cap_on",
            {"capacity_enabled": False, "target_kw": cap_target,
             "hog": hog or None, "bas": bas or None},
            "Effektavgiften är av men ett effekttak är satt",
            "Ett effekttak är satt fast ingen effektavgift är påslagen. "
            "Har ni ingen effektavgift ska taket bort, så planen inte "
            "håller nere toppar i onödan. Har ni en effektavgift läggs "
            "den in under Inställningar först. Ingenting ändras förrän "
            "ni väljer.",
            "Taket utan avgift kan göra laddningen långsammare utan att "
            "spara något.",
            "Behåll taket ändå",
            [{"id": "cap_off", "label": "Ta bort effekttaket"}],
            "Ta bort effekttaket eller lägg in effektavgiftens regler "
            "under Inställningar.",
            "Effekttak utan effektavgift — bekräftat",
            settings))
    return out


def questions(cfg=None, settings=None, db_settings=None,
              indoor_labels=None, facts=None) -> list:
    """Alla sanity-frågor för huset, bekräftade med confirmed=True.

    cfg: house_config, settings: ew_settings, db_settings: motorns
    system_settings-rad (peak_shaving_enabled, power_limit_kw_hog/bas).
    Utan db_settings flaggas inga motsägelser som kräver den raden —
    standardvärden gissas aldrig fram som en motsägelse."""
    cfg, settings, db = _d(cfg), _d(settings), _d(db_settings)
    out = []
    indoor = _indoor_question(cfg, settings, indoor_labels)
    if indoor:
        out.append(indoor)
    out.extend(_car_questions(cfg, settings, facts))
    out.extend(_contradictions(settings, db))
    return out


def indoor_candidate(entities, exclude=()):
    """Bästa givare i ett vistelserum ur skanningen, eller None.

    entities: discovery.read_all_entities-formen {e, n, dc, u, st}.
    Bara temperaturgivare med levande värde 10-30 °C i ett namngivet
    vistelserum, aldrig källare/tvättstuga/ute/annat än rum. Vardagsrum
    först. Finns ingen gissar vi inte — användaren väljer själv."""
    excluded = set(exclude or ())
    ranked = []
    for x in entities or []:
        if not isinstance(x, dict):
            continue
        entity = str(x.get("e") or "")
        name = str(x.get("n") or entity)
        if not entity.startswith("sensor.") or entity in excluded:
            continue
        if x.get("dc") != "temperature" and x.get("u") not in ("°C", "°F"):
            continue
        blob = f"{entity} {name}"
        if not LIVING_ROOM.search(blob) or COLD_ROOM.search(blob) \
                or _NOT_ROOM.search(blob):
            continue
        try:
            value = float(str(x.get("st")).replace(",", "."))
        except (TypeError, ValueError):
            continue
        if x.get("u") == "°F":
            value = (value - 32) * 5 / 9
        if not 10 <= value <= 30:
            continue
        living = 0 if re.search(r"vardagsrum|living|allrum", blob, re.I) else 1
        ranked.append((living, name.lower(),
                       {"entity": entity, "name": name[:60],
                        "value": round(value, 1)}))
    ranked.sort(key=lambda r: (r[0], r[1]))
    return ranked[0][2] if ranked else None


def soc_candidate(options, current=None):
    """Riktiga laddnivåentiteten ur soc_options, eller None.

    Aldrig målladdning/target, aldrig 12 V-batteriet, bara levande
    värde över 0. Nuvarande entitet väljs aldrig igen."""
    for row in options or []:
        if not isinstance(row, dict):
            continue
        entity = str(row.get("entity") or "")
        if not entity or entity == current:
            continue
        if is_target_soc(entity, row.get("name")) \
                or _AUX_BATTERY.search(f"{entity} {row.get('name') or ''}"):
            continue
        try:
            state = float(str(row.get("state")).replace(",", "."))
        except (TypeError, ValueError):
            continue
        if 0 < state <= 100:
            return {"entity": entity, "name": row.get("name") or entity,
                    "state": state}
    return None


def sane_soc(car_id, soc_entity, soc, settings=None, now_ts=None,
             save_watch=None):
    """(laddnivå att planera efter, misstänkt?) för en avläsning.

    Målladdning/target eller 100 % i minst en vecka blir okänd
    laddnivå tills ägaren bekräftat entiteten. settings/save_watch
    injiceras i tester; utan dem läses/sparas ew_settings, högst en
    skrivning i timmen. Läsfel får aldrig tysta en riktig laddnivå."""
    if not soc_entity or soc is None:
        return soc, False
    try:
        if settings is None:
            import ew_settings
            settings = ew_settings.load()
        if is_target_soc(soc_entity):
            if car_soc_confirmed(settings, car_id, soc_entity):
                return soc, False
            return None, True
        import time
        now_ts = time.time() if now_ts is None else now_ts
        watch = _d(settings.get(SOC_WATCH_KEY))
        mine = watch.get(str(car_id))
        new_watch, suspect = soc_watch_step(mine, soc_entity, soc, now_ts)
        last = mine.get("last") if isinstance(mine, dict) else None
        if new_watch != mine and (new_watch is None or suspect
                                  or last is None
                                  or now_ts - float(last) >= 3600):
            updated = {**watch, str(car_id): new_watch}
            if save_watch is not None:
                save_watch(updated)
            else:
                import ew_settings
                ew_settings.update(**{SOC_WATCH_KEY: updated})
        if suspect and not car_soc_confirmed(
                settings, car_id, soc_entity, code="car_soc_always_full"):
            return None, True
    except Exception:
        return soc, False
    return soc, False


def wrap_car_driver(driver, soc_entity):
    """Samma drivrutin, med sanity på laddnivån i read_state.

    Dynamisk subklass så isinstance och klassnamn består (drivrutinerna
    synkas från energywizard-drivers och rörs inte här). Bilar utan
    laddnivåentitet lämnas orörda."""
    if not soc_entity:
        return driver

    class SaneCarDriver(driver.__class__):
        def read_state(self):
            state = super().read_state() or {}
            soc, suspect = sane_soc(self.id, soc_entity, state.get("soc"))
            return {**state, "soc": soc, "soc_suspect": suspect}

    SaneCarDriver.__name__ = driver.__class__.__name__
    SaneCarDriver.__qualname__ = driver.__class__.__qualname__
    wrapped = object.__new__(SaneCarDriver)
    wrapped.__dict__.update(driver.__dict__)
    return wrapped


def soc_watch_step(watch, entity, soc, now_ts):
    """Alltid-100-bevakning för drivrutinen: (ny watch, misstänkt?).

    watch: {entity, since, last, samples} eller None. Värde under
    99,5 % eller ny entitet nollställer. Misstänkt först efter minst
    en vecka och 20 avläsningar på 100 % — en fulladdad bil över
    helgen flaggas aldrig. Anroparen sparar watch högst en gång i
    timmen (last styr det), så inställningsfilen inte skrivs varje varv."""
    try:
        value = float(soc)
    except (TypeError, ValueError):
        return watch, False
    if value < FULL_SOC or not entity:
        return None, False
    watch = _d(watch)
    if watch.get("entity") != entity:
        watch = {"entity": entity, "since": now_ts, "last": now_ts,
                 "samples": 1}
    else:
        watch = {**watch, "samples": int(watch.get("samples") or 0) + 1,
                 "last": now_ts}
    since = watch.get("since")
    days = (now_ts - float(now_ts if since is None else since)) / 86400
    return watch, always_full({"samples": watch["samples"], "days": days,
                               "min": FULL_SOC})
