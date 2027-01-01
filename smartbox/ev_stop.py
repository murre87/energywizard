"""ev_stop.py - varför laddar bilen inte, och varför stoppade senaste laddningen? (#802)

FTW (segran2) lade laddarrapporterade stoppskäl, pilotdata-utgång och Easee-diagnostik.
Inventering av vad EnergyWizard faktiskt har i dag (2026-12-09):

  - Easee via HA: status, reason_no_current (Easees reasonForNoCurrent-sensor, hittas av
    discovery.py), erbjuden ström (output_limit), dynamisk gräns, kretsgräns (Equalizer),
    maxgräns, online, fasströmmar. reason_no_current användes bara när bilen laddade
    långsammare än beställt (charger_limit.py/ev_hold.py) - vid ett stopp (0 A) visades
    den aldrig.
  - Generisk laddbox/OCPP: bara normaliserad status (SuspendedEV -> completed,
    SuspendedEVSE -> paused, Faulted -> offline) + effekt/ström. Inget stoppskäl.
  - Bilen: laddnivå, kabel, charging_state (charging/stopped/complete) och i vissa
    integrationer begärd ström. Inget stoppskäl.
  - EnergyWizards egna beslut: beställd ström och gpm-loggens stopprad (plan/säkring/pris).

Här byggs förklaringen bara av sådant som faktiskt rapporterats eller beslutats. Saknas
skäl sägs det rakt ut ("Okänt skäl") - inget gissas. Pilotdata (laddboxens erbjudna
ström/status) bär sin ålder: är laddboxens data gammal markeras förklaringen som
möjligen inaktuell i stället för att visas som aktuell. Ren logik, testas i
tests/test_ev_stop_802.py; motorn (main.py) sparar notisen som överstyrning
(<bil>_stop_note) som bilkortet läser, och journalen (control_journal.py) får samma
text som avvikelseförklaring.
"""
from datetime import datetime, timezone

DRAWING_A = 1.0          # minst så mycket ström = bilen laddar
DRAWING_KW = 0.3
CONFIRM_S = 90.0         # så länge ska strömmen vara borta innan det räknas som ett stopp (rampar/brus)
STALE_MIN = 30.0         # laddboxdata äldre än så markeras som möjligen inaktuell

_BENIGN = ("", "unknown", "unavailable", "none", "no_current_request", "ok")
# Easees reasonForNoCurrent (som text i HA) -> förklaring. Samma kategorier som charger_limit.py.
_EASEE_TEXT = (
    (("circuit", "dynamic"), "Laddboxen ger ingen ström: lastbalanseringen håller emot."),
    (("schedule",), "Laddboxen ger ingen ström: laddboxens eget schema håller emot."),
    (("charger",), "Laddboxen ger ingen ström: laddboxens maxgräns håller emot."),
    (("car",), "Laddboxen ger ingen ström: bilen tar inte emot laddning."),
)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _status(reading):
    return str((reading or {}).get("status") or "").strip().lower().replace(" ", "_")


def drawing(reading):
    """True/False om bilen drar ström, None när laddboxen inte rapporterar något att avgöra på."""
    cur, kw = _num((reading or {}).get("current_a")), _num((reading or {}).get("power_kw"))
    if kw is not None:
        return kw > DRAWING_KW          # uppmätt effekt går före ström (generisk laddbox kan rapportera gränsen som ström)
    if cur is None:
        return None
    return cur >= DRAWING_A


def reason_text(ordered_a, reading, car_charging_state=None, ew_reason=None, shadow=False):
    """(text, källa) för varför bilen inte laddar just nu. Källa: energywizard/charger/car/unknown.
    Bara rapporterade eller beslutade fakta - annars ärligt okänt.
    Skuggläge sägs först (EW-A2R4B): planen kan pausa, men det avgörande är
    att inget skickas till laddboxen alls - även Ladda nu i skuggläge."""
    ordered = _num(ordered_a) or 0.0
    if shadow:
        why = str(ew_reason or "").strip()
        base = "Skuggläge: EnergyWizard skickar ingenting till laddboxen, så laddningen startar inte härifrån."
        if ordered <= 0 and why:
            return f"{base} {why}", "energywizard"
        if ordered > 0:
            return f"{base} Beställningen var {ordered:.0f} A men skickades inte.", "energywizard"
        return base, "energywizard"
    if ordered <= 0:
        why = str(ew_reason or "").strip()
        return (f"EnergyWizard beställde 0 A. {why}" if why else "EnergyWizard beställde 0 A enligt planen.",
                "energywizard")
    why = str((reading or {}).get("reason_no_current") or "").strip()
    if why.lower() not in _BENIGN:
        low = why.lower()
        for keys, text in _EASEE_TEXT:
            if any(k in low for k in keys):
                return text, "charger"
        return f"Laddboxen anger skälet: {why.replace('_', ' ')}.", "charger"
    status = _status(reading)
    car = str(car_charging_state or "").strip().lower()
    if status == "completed":
        return "Laddningen är klar enligt laddboxen.", "charger"
    if car in ("complete", "completed"):
        return "Laddningen är klar enligt bilen.", "car"
    if status in ("offline", "error", "faulted"):
        return "Laddboxen är offline eller rapporterar fel.", "charger"
    if status == "paused":
        return "Laddboxen är pausad.", "charger"
    out = _num((reading or {}).get("output_limit_a"))
    if out is not None and out <= 0:
        return "Laddboxen erbjuder 0 A just nu.", "charger"
    if car == "stopped":
        return "Bilen har stoppat laddningen.", "car"
    if status == "awaiting_start":
        return f"Laddboxen väntar på start fast EnergyWizard beställde {ordered:.0f} A.", "charger"
    return (f"Okänt skäl: laddaren rapporterar inget stoppskäl. EnergyWizard beställde {ordered:.0f} A.",
            "unknown")


def diag_text(reading):
    """Easee-diagnostik på en rad, bara fält laddboxen faktiskt rapporterar. None när inget finns
    (generisk laddbox/OCPP rapporterar varken skäl eller gränser)."""
    r = reading or {}
    parts = []
    if r.get("status"):
        _sv={"awaiting_start":"väntar på start","charging":"laddar","completed":"klar","paused":"pausad","offline":"offline","ready_to_charge":"redo att ladda","disconnected":"ingen kabel"}
        parts.append("laddboxen "+_sv.get(str(r["status"]).lower(),str(r["status"])))
    why = str(r.get("reason_no_current") or "").strip()
    if why and why.lower() not in _BENIGN:
        parts.append(f"skäl {why}")
    for key, label in (("output_limit_a", "erbjuden"), ("dynamic_limit_a", "dynamisk gräns"),
                       ("circuit_limit_a", "kretsgräns"), ("max_limit_a", "maxgräns")):
        v = _num(r.get(key))
        if v is not None:
            parts.append(f"{label} {v:.0f} A")
    if r.get("online") is not None and ("output_limit_a" in r or "reason_no_current" in r):
        parts.append("online" if r["online"] else "offline")
    return " · ".join(parts) if len(parts) > 1 else None


def age_min(stamp, now):
    """Minuter sedan HA-entitetens tidsstämpel (last_reported/last_updated, ISO), None om okänd.
    Negativ ålder (klockskew) räknas som 0 - framtida data är inte utgången."""
    if not stamp or now is None:
        return None
    try:
        t = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    ref = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    return max(0.0, (ref - t).total_seconds() / 60.0)


ONLINE_FRESH_MIN = 15.0   # online-entitetens puls är färskare än så = integrationen lever


def data_age_min(status_raw, online_raw, now, extra_raws=()):
    """Ålder på laddboxens data, inte på statussträngen (Anton 2026-12-17).

    Easee-integrationen rapporterar bara vid ändring: en full bil står på
    ready_to_charge/0 kW i timmar, så statusentitetens tidsstämpel blir
    timmar gammal fast laddboxen är online, pulsen färsk och SignalR
    ansluten. Motorn sa då "laddboxens data var 229 min gammal" om data
    som var aktuell (ewapp räknade redan minsta åldern över
    status/effekt/online). En färsk online-puls med ansluten SignalR
    bevisar att en statusändring skulle ha rapporterats - då är den
    oförändrade statusen aktuell, inte gammal. Är online av/gammal eller
    SignalR nere gäller statusens egen ålder som förut.

    extra_raws (#1123, Zaptec): laddboxens övriga entiteter (effekt,
    strömgräns, switch). En färsk rapport från någon av dem bevisar att
    integrationen lever och rapporterar - en oförändrad statussträng
    sedan pausen i går kväll är då aktuell, inte 10 timmar gammal."""
    status_age = age_min((status_raw or {}).get("last_reported")
                         or (status_raw or {}).get("last_updated"), now)
    extra_ages = [a for a in (age_min((r or {}).get("last_reported")
                                      or (r or {}).get("last_updated"), now)
                              for r in extra_raws or ()) if a is not None]
    if extra_ages and min(extra_ages) <= ONLINE_FRESH_MIN:
        return min(extra_ages) if status_age is None else min(status_age, min(extra_ages))
    online = online_raw or {}
    if str(online.get("state") or "").strip().lower() not in ("on", "true", "1", "1.0"):
        return status_age
    attrs = online.get("attributes") or {}
    for key in ("state_signalRConnected", "state_connectedToCloud"):
        if attrs.get(key) is False or str(attrs.get(key)).strip().lower() == "false":
            return status_age
    online_age = age_min(online.get("last_reported") or online.get("last_updated"), now)
    if online_age is None or online_age > ONLINE_FRESH_MIN:
        return status_age
    return online_age if status_age is None else min(status_age, online_age)


def _note(kind, at, text, source, reading, data_age_min):
    stale = data_age_min is not None and data_age_min > STALE_MIN
    if stale:
        text = f"{text} Laddboxens data var {data_age_min:.0f} min gammal, så skälet kan vara inaktuellt."
    return {"kind": kind, "at": at.isoformat(), "text": text, "source": source,
            "diag": diag_text(reading), "stale": stale}


class StopWatch:
    """Per bil: senaste laddstoppets skäl, eller varför bilen väntar. step() returnerar en ny
    notis att spara när något ändrats, annars None. Ett stopp bekräftas först efter CONFIRM_S
    utan ström (bilen rampar), men tidsstämplas när strömmen försvann. Fasbyte räknas inte
    som stopp. Kabel ur under laddning är ett stopp med känt skäl."""

    def __init__(self):
        self._cars = {}

    def step(self, car_id, *, connected, reading, ordered_a, car_charging_state=None,
             ew_reason=None, phase_switch=False, data_age_min=None, now, shadow=False):
        st = self._cars.setdefault(car_id, {"charging": False, "stop_since": None, "note": None})
        if phase_switch:
            st["stop_since"] = None
            return None
        now_drawing = drawing(reading) if connected else False
        if now_drawing is None:
            return None                       # ingen data att avgöra på: behåll förra notisen
        if now_drawing:
            st["charging"], st["stop_since"] = True, None
            return None
        if not connected:
            if st["charging"]:
                st["charging"], st["stop_since"] = False, None
                st["note"] = _note("stop", now, "Kabeln kopplades ur.", "charger", reading, None)
                return st["note"]
            st["stop_since"] = None
            return None
        text, source = reason_text(ordered_a, reading, car_charging_state, ew_reason, shadow=shadow)
        if st["charging"]:
            if st["stop_since"] is None:
                st["stop_since"] = now
                return None
            if (now - st["stop_since"]).total_seconds() < CONFIRM_S:
                return None
            st["charging"] = False
            at, st["stop_since"] = st["stop_since"], None
            st["note"] = _note("stop", at, text, source, reading, data_age_min)
            return st["note"]
        # Inkopplad men laddar inte (och har inte laddat i den här sessionen): förklara väntan,
        # men skriv inte över ett stopp med samma text - stoppets tid är den intressanta.
        cur = st["note"]
        if cur and cur["text"].startswith(text) and cur["source"] == source:
            st["wait_since"] = None
            return None
        if (_num(ordered_a) or 0) > 0 and source in ("unknown", "charger") and _status(reading) in ("", "awaiting_start"):
            # Beställd ström men ingen laddning än kan vara normal uppstart: vänta ut den innan
            # bilkortet säger att något håller emot. Klara/pausade/offline-lägen är fakta direkt.
            if st.get("wait_text") != text or st.get("wait_since") is None:
                st["wait_text"], st["wait_since"] = text, now
                return None
            if (now - st["wait_since"]).total_seconds() < CONFIRM_S:
                return None
        st["wait_since"] = None
        st["note"] = _note("waiting", now, text, source, reading, data_age_min)
        return st["note"]
