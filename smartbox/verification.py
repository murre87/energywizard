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


def build_items(cfg, settings=None, indoor_labels=None, grid_rewards=None) -> list:
    """De 14 posterna för det här huset, i förslagets ordning."""
    cfg, settings = _d(cfg), _d(settings)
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
    items.append(_item(
        "utetemp", "Mäter", "Utetemperatur & väderprognos",
        ("Pumpens utegivare och prognos för er ort. " if has_outdoor else
         "Väderprognos för er ort" + (" (position inställd). " if has_pos else
          " (orten hämtas från Home Assistant). ")) +
        "Fel ort ger fel värmeplan.",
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
    if _enabled(battery):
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
        items.append(_item(
            "varmepump", "Styr", f"Värmepump{via}",
            "EnergyWizard flyttar värmen till billigare timmar inom era komfortgränser."
            + (" Stämmer det att Shellyn sitter på värmepumpen — inte på något annat?"
               if via == " via Shelly" else ""),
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
    has_hw = bool(hp_entities.get("water_temp") or hp_entities.get("water_start") or hw.get("enabled"))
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


def receipt(items, user, ts) -> dict:
    return {
        "ts": ts, "user": user or "owner",
        "fingerprint": fingerprint(items),
        "answers": {i["id"]: i["confirmed_as"] for i in items},
    }


def receipt_valid(saved, items) -> bool:
    return isinstance(saved, dict) and saved.get("fingerprint") == fingerprint(items)
