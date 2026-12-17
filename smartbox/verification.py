"""Verifiering A före skarp styrning (#953): "Stämmer detta?"

Ren logik utan databas/nät: bygger de 14 posterna (Mäter / Styr / Skydd &
avtal) ur husets config + webbens inställningar, och avgör om ett sparat
kvitto fortfarande gäller för exakt den utrustning som visas nu
(fingeravtryck). Webben (webdashboard/app.py) sparar kvittot i
ew_settings och slår av skuggläget först när alla poster bekräftats.

Regler från förslaget Emil valde (variant A):
- En rad per sak, stora knappar, startknappen tänds först när allt
  bekräftats. Även frånvaro bekräftas ("inga spabad, stämmer det?").
- Dubbelregistrerad bil flaggas (t.ex. två likadana bilar, en laddare).
- Saknad lastmätare/Pulse blockerar: utan den är säkringsskyddet blint.
  Saknad innetempgivare varnar men får godkännas ("kör ändå").
- Säkringsskyddet är alltid på, även i skuggläge — sägs rakt ut i raden.
"""
from __future__ import annotations

import hashlib
import json
import os
from collections import Counter

GROUPS = ("Mäter", "Styr", "Skydd & avtal")
GROUP_NOTES = {
    "Mäter": "ser vi rätt?",
    "Styr": "allt som drar mycket",
    "Skydd & avtal": "ramarna styrningen aldrig får bryta",
}


def _d(v) -> dict:
    return v if isinstance(v, dict) else {}


def _enabled(section: dict) -> bool:
    return bool(section) and section.get("enabled") is not False


def _name(ev: dict) -> str:
    return str(ev.get("name") or ev.get("id") or "Bil").strip()


def _charger_ids(cfg: dict) -> list:
    ids = []
    for ev in cfg.get("evs") or []:
        ch = _d(_d(ev).get("charger"))
        if ch:
            ids.append(str(ch.get("id") or f"charger-{len(ids) + 1}"))
    for ch in cfg.get("chargers") or []:
        if isinstance(ch, dict) and ch:
            ids.append(str(ch.get("id") or f"charger-{len(ids) + 1}"))
    return ids


def _item(id_, group, title, desc, *, warn=False, warn_note="", yes="Stämmer",
          no="Ändra", confirmed=None, fix="", blocking=False):
    return {
        "id": id_, "group": group, "group_note": GROUP_NOTES[group],
        "title": title, "desc": desc, "warn": bool(warn),
        "warn_note": warn_note, "yes_label": yes, "no_label": no,
        "confirmed_as": confirmed or title,
        "fix_text": fix or "Då rättar vi det först. Ni stannar i skuggläge tills det är klart.",
        "blocking": bool(blocking),
    }


def _fmt_values(values) -> str:
    out = []
    for label, value in (values or {}).items():
        try:
            out.append(f"{label} {float(value):.0f} °C")
        except (TypeError, ValueError):
            out.append(str(label))
    return ", ".join(out)


def _husdata_hosts(cfg) -> list:
    """Adresser motorn faktiskt använder. PUMP_IP gör att configure() lämnar config orörd,
    så en tyst config-adress skulle visa en annan pump. XXX är en platshållare."""
    hp = _d(_d(cfg).get("heat_pump"))
    if str(hp.get("driver") or "") != "thermia_husdata":
        return []

    def clean(candidates) -> list:
        out = []
        for candidate in candidates:
            host = str(candidate or "").strip()
            if host and "XXX" not in host and host not in out:
                out.append(host)
        return out

    env = clean((os.environ.get("PUMP_IP", ""), os.environ.get("PUMP_IP_FALLBACK", "")))
    if env:
        return env
    raw = _d(hp.get("connection")).get("modbus_host")
    configured = [raw] if isinstance(raw, str) else list(raw or [])
    return clean(configured)


def husdata_snapshot(cfg):
    """H66:ans startsida till verifieringen, eller None om den inte går att läsa.
    Bara HTTP mot startsidan, aldrig en andra Modbus-klient mot gatewayen."""
    hosts = _husdata_hosts(cfg)
    if not hosts:
        return None
    try:
        import pump
    except Exception:
        return None
    for host in hosts[:2]:
        try:
            page = pump.fetch_home_page(host, timeout=2.0)
        except Exception:
            page = None
        if page:
            return pump.snapshot_for_verification(page)
    return None


def _husdata_card(snap) -> tuple:
    """(text att lägga efter värmepumpens beskrivning, varna, varningstext)."""
    if not isinstance(snap, dict) or "trusted" not in snap:
        return (
            " Registerlistan på H66 kunde inte läsas härifrån. Vald karta och avlästa värden "
            "visas när startsidan går att nå.",
            True,
            "Jämför framledning, ute, inne och varmvatten med H66:ans startsida innan skarp styrning.",
        )
    ctrl = snap.get("controller") or "okänd styrenhet"
    fw = snap.get("firmware")
    who = f"{ctrl}, firmware {fw}" if fw else ctrl
    if not snap.get("trusted"):
        return (
            f" Registerlistan från {who} gick att läsa, men kartan kunde inte väljas efter namnen. "
            "Värdena visas när de väsentliga namnen finns i listan.",
            True,
            "Jämför med H66:ans startsida innan skarp styrning. En karta som inte valts efter namn "
            "kan peka på fel givare.",
        )
    bits = [f"{r.get('label')} {r.get('value')}"
            for r in (snap.get("readings") or []) if r.get("label") and r.get("value")]
    variant = snap.get("variant") or "vald efter gatewayens namn"
    text = f" Vald karta: {who}, {variant}."
    if bits:
        return text + " Avläst på gatewayen: " + ", ".join(bits) + ".", False, ""
    return (
        text + " Gatewayen visade inga värden för framledning, ute, inne, varmvatten eller värmebör.",
        True,
        "Kartan är vald. Värdena syntes inte på startsidan, så jämför dem där innan skarp styrning.",
    )


def collect_facts(cfg=None) -> dict:
    """Konkreta värden till verifieringskorten (Emil 2026-12-16: "Hur vet jag att det
    stämmer med ort här?") - ort/koordinater + prognostemp och givarnamn + värde, så
    Stämmer/Fel går att bedöma. Husdata lägger till vald registerkarta och gatewayens
    egna värden (#977). Bara i korttexten, aldrig i kvittots fingeravtryck."""
    facts = {}
    snap = husdata_snapshot(cfg)
    if snap:
        facts["husdata"] = snap
    try:
        import weather
        lat, lon = weather.refresh_location()
        src = {"inställning": "inställd position", "zone.home": "Home Assistants hemzon",
               "reserv": "reservläge - ingen position hittad"}.get(weather.LOCATION_SOURCE, weather.LOCATION_SOURCE)
        facts["place"] = f"{src} {lat:.2f}, {lon:.2f}"
        facts["forecast_temp"] = weather.get_current_weather()[3]
    except Exception:
        pass
    try:
        import homeassistant
        values = {}
        for sensor in homeassistant.indoor_sensors():
            if sensor.get("entity"):
                value = homeassistant._get_numeric_state(sensor["entity"])
                if value is not None:
                    values[sensor.get("label") or sensor["entity"]] = value
        if values:
            facts["indoor_values"] = values
        outdoor = _d(_d(cfg).get("heat_pump")).get("entities", {}).get("outdoor_temp") \
            if isinstance(_d(_d(cfg).get("heat_pump")).get("entities"), dict) else None
        if outdoor:
            facts["outdoor_value"] = homeassistant._get_numeric_state(outdoor)
    except Exception:
        pass
    return facts


def build_items(cfg, settings=None, indoor_labels=None, grid_rewards=None, facts=None) -> list:
    """De 14 posterna för det här huset, i förslagets ordning."""
    cfg, settings, facts = _d(cfg), _d(settings), _d(facts)
    items = []

    # ---- Mäter ----
    pm = _d(cfg.get("power_meter"))
    pm_driver = str(pm.get("driver") or "").strip()
    if pm_driver:
        label = "Pulse i elmätaren" if "pulse" in pm_driver else f"elmätare ({pm_driver})"
        items.append(_item(
            "lastmatare", "Mäter", f"Lastmätare: {label}",
            "Läser husets totala förbrukning och export. Utan den är säkringsskyddet "
            "blint och besparingen går inte att mäta.",
            no="Annan / saknas", confirmed=f"Lastmätare: {label}",
            fix="Utan lastmätare kan vi varken skydda säkringen eller mäta besparingen. "
                "Lägg till den först — det här blockerar skarp styrning."))
    else:
        items.append(_item(
            "lastmatare", "Mäter", "Lastmätare: saknas",
            "Ingen lastmätare/Pulse är registrerad. EnergyWizard letar efter en Tibber "
            "Pulse automatiskt, men har ingen bekräftad mätare att visa.",
            warn=True,
            warn_note="Utan lastmätare är säkringsskyddet blint och besparingen går inte "
                      "att mäta. Det här blockerar skarp styrning.",
            yes="Stämmer", no="Lägg till lastmätare",
            confirmed="Lastmätare saknas",
            fix="Lägg till lastmätaren (Tibber Pulse eller EnergyWizards egen) i "
                "Inställningar först, så kör vi verifieringen igen.",
            blocking=True))

    labels = [str(x) for x in (indoor_labels or []) if str(x).strip()]
    hp = _d(cfg.get("heat_pump"))
    hp_entities = _d(hp.get("entities"))
    if not labels and hp_entities.get("indoor_temp"):
        labels = ["värmepumpens rumsgivare"]
    if labels:
        items.append(_item(
            "innetemp", "Mäter", f"Innetempgivare: {', '.join(labels)}",
            (f"Visar just nu: {_fmt_values(facts.get('indoor_values'))}. " if facts.get("indoor_values") else "") +
            "Mäter temperaturen inne, så värmen aldrig sänks för mycket. Givaren ska "
            "sitta i ett rum ni vistas i — inte i solsken eller bredvid kaminen.",
            confirmed=f"Innetempgivare: {', '.join(labels)}",
            fix="Då rättar vi givaren först, så styrningen inte luras av sol eller kamin."))
    else:
        items.append(_item(
            "innetemp", "Mäter", "Innetempgivare: saknas",
            "Mäter temperaturen inne, så värmen aldrig sänks för mycket.",
            warn=True,
            warn_note="Vi hittar ingen innetempgivare. Utan den styr vi efter utetemperatur "
                      "och pumpens egen kurva — och vet inte om det blir för kallt inne.",
            yes="Okej, kör ändå", no="Jag lägger till en givare",
            confirmed="Ingen innetempgivare — godkänt av användaren",
            fix="Bra. Sätt givaren i ett rum ni vistas i, inte i solsken eller bredvid "
                "kaminen. Sedan kör vi verifieringen igen."))

    has_outdoor = bool(hp_entities.get("outdoor_temp") or _d(settings.get("sensors")).get("outdoor"))
    has_pos = bool(settings.get("home_latitude") and settings.get("home_longitude"))
    place = facts.get("place") or ("position inställd" if has_pos else "orten hämtas från Home Assistant")
    concrete = f"Prognosen gäller {place}"
    if facts.get("forecast_temp") is not None:
        concrete += f" och säger {float(facts['forecast_temp']):.0f} °C just nu"
    if facts.get("outdoor_value") is not None:
        concrete += f"; utegivaren visar {float(facts['outdoor_value']):.0f} °C"
    items.append(_item(
        "utetemp", "Mäter", "Utetemperatur & väderprognos",
        concrete + ". Stämmer det med vädret hos er? Fel ort ger fel värmeplan.",
        no="Fel ort", confirmed="Utetemp & väderprognos för orten",
        fix="Då rättar vi orten först, så värmeplanen räknar på rätt väder."))

    solar = _d(cfg.get("solar"))
    if _enabled(solar):
        items.append(_item(
            "solceller", "Mäter", "Solceller på taket",
            "Mäts bara, styrs inte. Produktionen räknas in i planen.",
            confirmed="Solceller, mäts bara",
            fix="Då rättar vi solcellerna först. Ni stannar i skuggläge tills det är klart."))
    else:
        items.append(_item(
            "solceller", "Mäter", "Solceller: inga",
            "Inga solceller registrerade, så ingen solel räknas in i planen.",
            yes="Stämmer, inga", no="Lägg till",
            confirmed="Inga solceller — bekräftat",
            fix="Lägg till solcellerna först, så planen räknar med produktionen."))

    # ---- Styr ----
    evs = [e for e in (cfg.get("evs") or []) if isinstance(e, dict)]
    chargers = _charger_ids(cfg)
    if evs:
        names = [_name(e) for e in evs]
        dup = [n for n, c in Counter(x.lower() for x in names).items() if c > 1]
        title_names = " + ".join(names)
        warn = bool(dup) or len(evs) > max(len(chargers), 0) and len(evs) > 1
        note = ""
        if dup:
            shown = next(n for n in names if n.lower() == dup[0])
            note = (f"Vi ser {names.count(shown)} likadana bilar ({shown}) men "
                    f"{len(chargers)} laddare. Har ni verkligen {names.count(shown)} stycken?")
        elif warn:
            note = (f"Vi ser {len(evs)} bilar men bara {len(chargers)} laddare. "
                    "Stämmer det, eller är en bil dubbelregistrerad?")
        items.append(_item(
            "bilar", "Styr", f"Bilar: {title_names}",
            "EnergyWizard planerar laddningen efter elpris och avfärdstid.",
            warn=warn, warn_note=note,
            yes="Ja, det stämmer" if warn else "Stämmer",
            no="Nej, rätta bilarna",
            confirmed=f"Bilar: {title_names}" + (" — dubbel bekräftad av användaren" if dup else ""),
            fix="Då tar vi bort dubbeln eller rättar bilarna. Ni stannar i skuggläge "
                "tills det är rättat."))
    else:
        items.append(_item(
            "bilar", "Styr", "Bilar: inga",
            "Ingen elbil registrerad, så ingen billaddning planeras.",
            yes="Stämmer, inga", no="Lägg till bil",
            confirmed="Inga bilar — bekräftat",
            fix="Lägg till bilen först, så laddningen kan planeras."))

    if chargers:
        items.append(_item(
            "laddbox", "Styr", f"Laddbox: {len(chargers)} styck",
            "EnergyWizard bestämmer när bilen laddar, inom säkringens gräns.",
            confirmed=f"{len(chargers)} laddbox, styrs av EnergyWizard",
            fix="Då rättar vi laddboxen först. Ni stannar i skuggläge tills det är klart."))
    else:
        items.append(_item(
            "laddbox", "Styr", "Laddbox: ingen",
            "Ingen laddbox registrerad" + (" — bilen kan då inte laddas av EnergyWizard." if evs else "."),
            warn=bool(evs),
            warn_note="Det finns en bil men ingen laddbox. Utan laddbox kan vi inte styra laddningen." if evs else "",
            yes="Stämmer, ingen", no="Lägg till laddbox",
            confirmed="Ingen laddbox — bekräftat",
            fix="Lägg till laddboxen först, så bilen kan laddas skarpt."))

    battery = _d(cfg.get("battery"))
    # Bara enabled:true utan drivrutin/kapacitet/entiteter är ett tomt skal
    # (Growatts tomma batterifält på odlan 2026-12-16) — inget batteri.
    has_battery = _enabled(battery) and bool(
        battery.get("driver") or battery.get("capacity_kwh") or battery.get("entities"))
    if has_battery:
        ctrl = str(battery.get("control") or "").strip()
        who = "EnergyWizard bestämmer när det laddar och laddar ur." if ctrl == "styr" else \
            "EnergyWizard läser batteriet; styrningen sker " + \
            ("av någon annan (samarbete)." if ctrl == "samarbete" else "inte skarpt än.")
        items.append(_item(
            "batteri", "Styr", "Hembatteri", who,
            confirmed="Hembatteri" + (", styrs av EnergyWizard" if ctrl == "styr" else f" ({ctrl or 'läge ej valt'})"),
            fix="Då rättar vi batteriet först. Ni stannar i skuggläge tills det är klart."))
    else:
        items.append(_item(
            "batteri", "Styr", "Hembatteri: inget",
            "Inget hembatteri registrerat.",
            yes="Stämmer, inget", no="Lägg till",
            confirmed="Inget hembatteri — bekräftat",
            fix="Lägg till batteriet först, så planen räknar med det."))

    if _enabled(hp):
        driver = str(hp.get("driver") or "").strip()
        via = " via Shelly" if driver in ("shelly", "switch") else (f" ({driver})" if driver else "")
        desc = (
            "EnergyWizard flyttar värmen till billigare timmar inom era komfortgränser."
            + (" Stämmer det att Shellyn sitter på värmepumpen — inte på något annat?"
               if via == " via Shelly" else "")
        )
        warn, warn_note = False, ""
        if driver == "thermia_husdata":
            extra, warn, warn_note = _husdata_card(facts.get("husdata"))
            desc += extra
        items.append(_item(
            "varmepump", "Styr", f"Värmepump{via}", desc,
            warn=warn, warn_note=warn_note,
            confirmed=f"Värmepump{via}, styrs av EnergyWizard",
            fix="Då rättar vi värmepumpen först. Att styra fel sak är värre än att vänta."))
    else:
        eh = _d(cfg.get("electric_heat"))
        if _enabled(eh) and (eh.get("zones") or []):
            items.append(_item(
                "varmepump", "Styr", "Värme: elvärme med egen termostat",
                "Element/golvvärme följer elpriset inom era komfortgränser.",
                confirmed="Elvärme, styrs av EnergyWizard",
                fix="Då rättar vi värmen först. Ni stannar i skuggläge tills det är klart."))
        else:
            items.append(_item(
                "varmepump", "Styr", "Värmepump: ingen",
                "Ingen värmepump eller elvärme registrerad, så värmen styrs inte.",
                yes="Stämmer, ingen", no="Lägg till",
                confirmed="Ingen värmepump — bekräftat",
                fix="Lägg till värmepumpen först, så värmen kan styras."))

    hw = _d(hp.get("hot_water_control"))
    # Pump med egen varmvattenstyrning via drivrutinen (Husdata/Thermia, Nibe ...)
    # räknas även utan HA-entiteter: varmvattnet läses/styrs via pumpen.
    pump_hw = _enabled(hp) and str(hp.get("driver") or "") in (
        "thermia_husdata", "nibe_local", "nibe_myuplink", "heishamon", "daikin")
    has_hw = bool(hp_entities.get("water_temp") or hp_entities.get("water_temp_top") or hp_entities.get("water_temp_mid")
              or hp_entities.get("water_temp_start") or hp_entities.get("water_start") or hw.get("enabled")
              or pump_hw)
    if has_hw:
        items.append(_item(
            "varmvatten", "Styr", "Varmvatten via värmepumpen",
            "EnergyWizard får flytta uppvärmningen till billigare timmar, aldrig under "
            "er lägsta temperatur.",
            confirmed="Varmvatten via pumpen, med lägsta temperatur",
            fix="Då rättar vi varmvatteninställningen först, så ingen står utan varmvatten."))
    else:
        items.append(_item(
            "varmvatten", "Styr", "Varmvatten: styrs inte",
            "Ingen varmvattenstyrning registrerad, så varmvattnet lämnas i fred.",
            yes="Stämmer", no="Ändra",
            confirmed="Varmvatten styrs inte — bekräftat",
            fix="Då ställer vi in varmvattnet först, så ingen står utan varmvatten."))

    spa = _d(cfg.get("spa"))
    plugs = cfg.get("smart_plugs") or []
    if _enabled(spa):
        items.append(_item(
            "spabad", "Styr", "Spabad",
            "EnergyWizard flyttar uppvärmningen till billigare timmar, aldrig under "
            "er lägsta temperatur.",
            confirmed="Spabad, styrs av EnergyWizard",
            fix="Då rättar vi spabadet först, så planen och säkringsskyddet räknar med det."))
    else:
        extra = " Smarta uttag finns registrerade." if plugs else ""
        items.append(_item(
            "spabad", "Styr", "Spabad & andra stora laster: inga",
            "Inget spabad, pool eller bastu registrerat. En stor last vi inte känner "
            "till kan spräcka både plan och säkring." + extra,
            yes="Stämmer, inga", no="Lägg till",
            confirmed="Inga övriga stora laster — bekräftat",
            fix="Lägg till den stora lasten först, så planen och säkringsskyddet räknar med den."))

    # ---- Skydd & avtal ----
    fuse_a = _d(cfg.get("fuse")).get("main_fuse_a")
    try:
        fuse_txt = f"{float(fuse_a):g} A" if fuse_a else None
    except (TypeError, ValueError):
        fuse_txt = None
    items.append(_item(
        "sakring", "Skydd & avtal",
        f"Huvudsäkring {fuse_txt}" if fuse_txt else "Huvudsäkring: storlek okänd",
        "Säkringsskyddet är alltid på och går inte att stänga av — även före "
        "verifieringen och i skuggläge.",
        warn=not cfg.get("_fuse_in_file"),
        warn_note="" if cfg.get("_fuse_in_file") else
        "Storleken är ett standardvärde, inte angiven för ert hus. Kontrollera "
        "huvudsäkringen — fel storlek ger fel skydd.",
        no="Fel storlek",
        confirmed=f"Huvudsäkring {fuse_txt or 'okänd'}, skydd alltid på",
        fix="Viktigt att den stämmer. Rätta storleken så kör vi verifieringen igen."))

    area = str(settings.get("price_area") or "").strip()
    gr = _d(grid_rewards)
    tibber = [d for d in (gr.get("devices") or [])
              if isinstance(d, dict) and d.get("owner") == "tibber"] if gr.get("opt_in") else []
    who = ("Tibber styr " + ", ".join(str(d.get("id")) for d in tibber) +
           " via Grid Rewards; EnergyWizard styr inte samma sak samtidigt."
           if tibber else "EnergyWizard styr det som är registrerat ovan.")
    items.append(_item(
        "elavtal", "Skydd & avtal", "Elavtal, elområde & vem som styr",
        (f"Priserna hämtas för elområde {area}. " if area else
         "Priserna hämtas för ert elområde (standard om inget valt). ") + who,
        confirmed=(f"Elområde {area}" if area else "Elområde") +
                  (" & Tibber styr via Grid Rewards — bekräftat" if tibber
                   else " & vem som styr vad — bekräftat"),
        fix="Då rättar vi elområde och vem som styr vad först. Två system som styr "
            "samma sak samtidigt blir fel."))

    cap = _d(settings.get("capacity_tariff"))
    if cap.get("enabled"):
        items.append(_item(
            "effektavgift", "Skydd & avtal", "Effektavgift: påslagen",
            "Nätägarens effekttariff är inställd, så topparna hålls nere i planen.",
            confirmed="Effektavgift påslagen — bekräftad",
            fix="Lägg in effektavgiftens regler först, så planen håller nere topparna."))
    else:
        items.append(_item(
            "effektavgift", "Skydd & avtal", "Effektavgift: ingen registrerad",
            "Vissa nätägare tar betalt för effekttoppar. Har ni en sådan ska topparna "
            "hållas nere, annars kan en billig timme bli dyr.",
            yes="Stämmer, ingen", no="Vi har effektavgift",
            confirmed="Ingen effektavgift — bekräftat",
            fix="Lägg in effektavgiftens regler först, så planen håller nere topparna."))

    lo = settings.get("heat_feedback_min_sp")
    comfort_bits = []
    if lo:
        comfort_bits.append(f"lägsta börvärde {float(lo):g} °C")
    items.append(_item(
        "komfort", "Skydd & avtal", "Komfortgränser",
        "Lägsta innetemperatur, lägsta varmvatten och tiden bilen ska vara klar"
        + (f" ({', '.join(comfort_bits)})" if comfort_bits else "") +
        ". Det är löftet styrningen aldrig får bryta för att spara.",
        no="Ändra gränser", confirmed="Komfortgränser — bekräftade",
        fix="Ställ in gränserna först. Utan dem vet vi inte vad som är okej att flytta."))

    return items


def fingerprint(items) -> str:
    """Hash av exakt det användaren såg: ändras utrustningen gäller inte kvittot."""
    payload = json.dumps(
        [[i["id"], i["title"], i["confirmed_as"], i["blocking"]] for i in items],
        ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def validate_answers(items, answers) -> str | None:
    """None om alla 14 bekräftats och inget blockerar, annars feltext."""
    blocking = [i for i in items if i["blocking"]]
    if blocking:
        return blocking[0]["warn_note"] or "Något blockerar skarp styrning."
    want = {i["id"] for i in items}
    got = set(answers or [])
    if got != want:
        missing = [i["title"] for i in items if i["id"] not in got]
        return "Bekräfta allt först. Kvar: " + ", ".join(missing) if missing else \
            "Okända poster i verifieringen."
    return None


def draft_answers(saved, items) -> list:
    """Sparade delbekräftelser (Emil 2026-12-16: valen ska kommas ihåg om man går
    ut och in igen). Gäller bara om utrustningen är exakt densamma (fingeravtryck)."""
    if not isinstance(saved, dict) or saved.get("fingerprint") != fingerprint(items):
        return []
    valid = {i["id"] for i in items}
    return [a for a in (saved.get("answers") or []) if a in valid]


def make_draft(items, answers, user, ts) -> dict:
    valid = {i["id"] for i in items}
    return {"fingerprint": fingerprint(items), "user": user or "owner", "ts": ts,
            "answers": [a for a in (answers or []) if a in valid]}


def receipt(items, user, ts) -> dict:
    return {
        "ts": ts, "user": user or "owner",
        "fingerprint": fingerprint(items),
        "answers": {i["id"]: i["confirmed_as"] for i in items},
    }


def receipt_valid(saved, items) -> bool:
    return isinstance(saved, dict) and saved.get("fingerprint") == fingerprint(items)


# Feltexten när någon försöker lämna skuggläget utan giltigt kvitto. Samma
# text på varje väg (webb, MQTT/Home Assistant, ewapp/mobil) så ingen väg
# kan kringgå verifieringen eller ge ett obegripligt fel. Svenska är nyckeln
# i i18n-filerna; en/cs ligger här så även MQTT/ewapp, som inte går via
# webbens översättning, svarar på användarens språk.
LEAVE_SHADOW_ERROR = {
    "sv": "Verifiera först: skarp styrning startas i EnergyWizard genom att "
          "bekräfta att utrustningen stämmer (Skarp styrning uppe till höger). "
          "Skuggläget är kvar på tills verifieringen är klar.",
    "en": "Verify first: live control starts in EnergyWizard by confirming "
          "that the equipment is correct (Live control at the top right). "
          "Shadow mode stays on until the verification is done.",
    "cs": "Nejprve ověřte: ostré řízení se spouští v EnergyWizard potvrzením, "
          "že vybavení souhlasí (Ostré řízení vpravo nahoře). Stínový režim "
          "zůstává zapnutý, dokud ověření není hotové.",
}


def leave_shadow_error(items, saved, lang="sv") -> str | None:
    """None om skuggläget får lämnas (giltigt kvitto för exakt den
    utrustning som visas nu), annars feltext på användarens språk."""
    if receipt_valid(saved, items):
        return None
    return LEAVE_SHADOW_ERROR.get(str(lang or "sv")[:2], LEAVE_SHADOW_ERROR["sv"])


def current_state(house_config_path=None):
    """(poster, sparat kvitto, giltigt?) för huset som det ser ut nu — samma
    underlag som webbens verifiering, delat av MQTT-bryggan och ewapp så
    grinden är identisk överallt. Fel vid läsning ger tom config, vilket
    gör kvittot ogiltigt (stängt, aldrig öppet)."""
    import os

    import ew_settings
    try:
        import house_config
        cfg = house_config.load_house_config(
            house_config_path or os.environ.get("HOUSE_CONFIG_PATH", "/house_config.yaml"))
    except Exception:
        cfg = {}
    try:
        import homeassistant
        labels = [s.get("label") for s in homeassistant.indoor_sensors()]
    except Exception:
        labels = []
    try:
        import grid_rewards
        import house_config
        gr = grid_rewards.load_with_fallback(house_config.grid_rewards_config(cfg))
    except Exception:
        gr = None
    items = build_items(cfg, ew_settings.load(), indoor_labels=labels,
                        grid_rewards=gr, facts=collect_facts(cfg))
    saved = ew_settings.get("sharp_verification")
    return items, saved, receipt_valid(saved, items)


def gate_error(lang="sv", house_config_path=None) -> str | None:
    """Grinden för att lämna skuggläget, för varje väg utom själva
    verifieringsflödet: None = giltigt kvitto, annars feltext (sv/en/cs)."""
    items, saved, _valid = current_state(house_config_path)
    return leave_shadow_error(items, saved, lang)
