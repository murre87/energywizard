"""Döda givare (veckokoll punkt 3): upptäck, väck, rensa, säg exakt vad som saknas.

Veckokollen 2027-01-01: 26 av 69 riktiga hus hade en vald givare som var
unavailable eller frusen — sol 11, värme 8, innetemp 5, laddbox 2.
entity_health såg dem redan, men bara i verifieringen (som få öppnar),
ingen försökte väcka givaren, och texten sa inte exakt vilken entitet
det gällde, hur länge den varit tyst eller vad EnergyWizard inte kan
göra tills den svarar.

Här, i ren logik utan databas/nät (som entity_health/sharp_gate):

- find() räknar om hälsan varje varv ur config + HA-states och ger en
  rad per död/frusen vald givare av de fyra sorterna, med entitets-id,
  värde, ålder (bara när HA faktiskt vet den — aldrig påhittad),
  konsekvens i klartext och exakt nästa åtgärd. Saknas HA-states helt
  returneras None: läget är okänt, ingenting påstås och ingen varning
  rensas på gissning (HA-tappet varnas på annat håll).
- WakeWatch försöker väcka givaren läsande: motorn ber Home Assistant
  läsa av entiteten igen (homeassistant.update_entity, samma väg som
  bilarnas refresh). Det är ingen styrning — inget börvärde, ingen
  switch, ingen knapp — så det sker även i skuggläge, men med nådatid
  (ett HA-omstartglapp ska inte väckas), backoff (15 min, 1 h, 6 h,
  sedan var 24:e timme) och aldrig i en tät loop mot en död integration.
  OCPP-laddbox och Husdata-pump har ingen HA-entitet att väcka: OCPP
  ber redan boxen om färsk status (TriggerMessage i ocpp_server) och
  Husdata läses direkt — där sägs det rakt ut i stället för att låtsas.
- Väckning räknas aldrig som lyckad för att anropet gick iväg. Den är
  lyckad först när givaren nästa varv svarar med ett levande, rörligt
  värde — då försvinner raden av sig själv (auto-heal) och ett
  "svarar igen"-besked ges en gång, bara om varningen faktiskt visats.
  Svarar den med samma frusna värde står varningen kvar.
- En död innegivare bland levande varnar för just den givaren men
  påstår inte att värmen är blind: texten säger att värmen styrs
  efter de övriga. Först när alla valda är döda/frusna sägs det att
  pumpens eget börvärde gäller (samma gräns som sharp_gate).
- Sol på 0 W en natt är ingen död givare: entity_healths frusengräns
  (36 h på exakt 0) gäller oförändrad. Inga besparingssiffror rörs här;
  texten säger bara att solelssiffror kan saknas tills mätaren svarar.

Motorn (main.py) äger WakeWatch, väcker i tråd och skriver det publika
tillståndet till ew_settings ("dead_sensors_state") vid ändring, så
webben och appen visar samma sanning motorn styr efter och varningen
försvinner överallt samtidigt när givaren svarar. Visningen räknar
aldrig om själv.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

# De fyra sorterna ur veckokollen. Elmätare/säkring har egna vägar
# (sharp_gate blockerar skarpt) och rörs inte här.
TYPES = ("sol", "varme", "innetemp", "laddbox")
CODES = ("unavailable", "unknown", "frozen")

SETTING_KEY = "dead_sensors_state"

# Nådatid före första väckförsök för en tyst givare: HA-omstart och
# integrationsglapp är minuter. Frusen givare är redan bevis över
# timmar/dygn och väcks direkt.
WAKE_GRACE_S = 15 * 60
# Backoff mellan väckförsök för samma givare; sista värdet upprepas.
WAKE_BACKOFF_S = (15 * 60, 60 * 60, 6 * 3600, 24 * 3600)

# Konsekvens i klartext per sort. Svenska nycklar — översätts via i18n
# som all annan användartext (15 språk). Varje mening för sig, så
# meningsuppdelningen i i18n översätter hela varningen.
CONSEQUENCE = {
    "sol": "EnergyWizard ser inte solelen just nu, så solelssiffrorna "
           "kan saknas tills mätaren svarar igen.",
    "varme": "EnergyWizard kan inte läsa värmepumpen just nu; pumpens "
             "egen styrning fortsätter.",
    "innetemp_all_dead": "Ingen vald innegivare svarar, så värmen styrs "
                         "efter pumpens eget börvärde tills en givare "
                         "lever igen.",
    "innetemp_some_alive": "Övriga valda innegivare svarar, så värmen "
                           "styrs efter dem.",
    "laddbox": "EnergyWizard kan inte styra laddningen förrän laddboxen "
               "svarar igen; laddboxens egen gräns gäller.",
}

# Exakt nästa åtgärd per sort — vad som saknas och var det rättas.
ACTION = {
    "sol": "Kontrollera växelriktaren och dess integration i Home "
           "Assistant, eller byt till en levande solmätare under "
           "Inställningar.",
    "varme": "Kontrollera värmepumpens integration i Home Assistant och "
             "att pumpen har ström och nätverk.",
    "innetemp": "Kontrollera givarens batteri och anslutning i Home "
                "Assistant, eller välj en annan innegivare under "
                "Inställningar, Givare.",
    "laddbox": "Kontrollera laddboxens integration i Home Assistant och "
               "att boxen har ström och nätverk.",
}

WAKE_PENDING = ("EnergyWizard ber Home Assistant läsa av givaren igen "
                "automatiskt.")
WAKE_TRIED = ("EnergyWizard har bett Home Assistant läsa av givaren "
              "igen, men den svarar fortfarande inte.")
WAKE_IMPOSSIBLE = "Den här kopplingen kan EnergyWizard inte väcka själv."


def _d(v) -> dict:
    return v if isinstance(v, dict) else {}


def _age_hours(state, now: datetime):
    """Ålder på senaste värdeändring i timmar, eller None när HA inte
    vet den. Gissas aldrig: en påhittad tystnadstid är en lögn."""
    raw = _d(state).get("last_changed") or _d(state).get("last_updated")
    if not raw:
        return None
    try:
        changed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if changed.tzinfo is None:
        changed = changed.replace(tzinfo=timezone.utc)
    return max(0.0, (now - changed).total_seconds() / 3600.0)


def _age_text(hours: float) -> str:
    if hours >= 48:
        return f"{hours / 24:.0f} dygn"
    if hours >= 1:
        return f"{hours:.0f} timmar"
    return "en stund"


def find(cfg, states, indoor_sensors=None, now=None, ocpp_stations=None,
         husdata=None):
    """Döda/frusna valda givare just nu, eller None när läget är okänt.

    None (inga HA-states alls) betyder "vet inte" — anroparen ska då
    varken varna, väcka eller rensa en gammal varning. Tom lista
    betyder bevisligen friskt: varningar får rensas.
    """
    if not states:
        return None
    import entity_health
    now = now or datetime.now(timezone.utc)
    health = entity_health.collect(
        cfg, states, indoor_sensors=indoor_sensors, husdata=husdata,
        now=now, ocpp_stations=ocpp_stations)
    indoor_rows = [r for r in health if r.get("type") == "innetemp"]
    indoor_alive = any(r.get("status") == "ok" for r in indoor_rows)
    out = []
    for row in health:
        type_ = row.get("type")
        if type_ not in TYPES:
            continue
        codes = [c for c in row.get("codes") or [] if c in CODES]
        if not codes:
            continue
        code = codes[0]
        entity = row.get("entity") or None
        age = _age_hours(states.get(entity), now) if entity else None
        if type_ == "innetemp":
            consequence = CONSEQUENCE[
                "innetemp_some_alive" if indoor_alive
                else "innetemp_all_dead"]
        else:
            consequence = CONSEQUENCE[type_]
        out.append({
            "type": type_, "code": code, "label": row.get("label"),
            "entity": entity, "value_text": row.get("value_text"),
            "age_hours": round(age, 1) if age is not None else None,
            "consequence": consequence, "action": ACTION[type_],
            # Bara en riktig HA-entitet kan väckas läsande. OCPP-box
            # (TriggerMessage redan) och Husdata (direktläsning) har
            # ingen entitet — säg det, låtsas inte väcka dem.
            "wakeable": bool(entity and "." in str(entity)),
            "key": f"{type_}:{entity or row.get('label')}",
        })
    return out


def message(finding, wake_attempts: int = 0) -> str:
    """Hela varningen i klartext: exakt vilken givare, vad som saknas,
    vad det betyder, vad EnergyWizard försökt och vad ägaren kan göra.

    Mening för mening med {v1}-mallar, så i18n översätter allt på
    alla 15 språk. Entitets-id och värde är fakta ur HA, aldrig gissade.
    """
    label = finding.get("label") or finding.get("type")
    entity = finding.get("entity")
    code = finding.get("code")
    age = finding.get("age_hours")
    if entity and code == "frozen":
        first = (f"{label} ({entity}) har visat samma värde "
                 f"({finding.get('value_text')}) i "
                 f"{_age_text(age) if age is not None else 'en stund'}.")
    elif entity and code == "unknown":
        first = f"{label} ({entity}) har inget värde i Home Assistant än."
    elif entity:
        first = f"{label} ({entity}) svarar inte i Home Assistant."
        if age is not None and age >= 1:
            first += f" Senaste värde är {_age_text(age)} gammalt."
    elif code == "unknown":
        first = f"{label} har inget värde än."
    else:
        first = f"{label} svarar inte."
    if not finding.get("wakeable"):
        wake = WAKE_IMPOSSIBLE
    elif wake_attempts:
        wake = WAKE_TRIED
    else:
        wake = WAKE_PENDING
    return " ".join([first, finding["consequence"], wake,
                     finding["action"]])


def public_state(findings, attempts=None, ts=None):
    """Varningarna som webben/appen visar, eller None när allt är friskt.

    Bara fasta sorter/koder släpps igenom; trasigt tillstånd ger None
    (inget påstås) i stället för en halv varning. Tom findings = givarna
    svarar igen = varningen är rensad överallt samtidigt.
    """
    attempts = attempts or {}
    rows = []
    for f in findings or []:
        if not isinstance(f, dict) or f.get("type") not in TYPES \
                or f.get("code") not in CODES:
            continue
        rows.append({
            "type": f["type"], "code": f["code"], "label": f.get("label"),
            "entity": f.get("entity"), "value_text": f.get("value_text"),
            # Hela timmar: tillståndet skrivs bara vid ändring, och
            # åldern ska inte tvinga en skrivning var sjätte minut.
            "age_hours": (round(f["age_hours"])
                          if f.get("age_hours") is not None else None),
            "wake_attempts": int(attempts.get(f.get("key")) or 0),
            "message": message(f, int(attempts.get(f.get("key")) or 0)),
        })
    if not rows:
        return None
    return {"rows": rows, "ts": int(ts if ts is not None else time.time())}


def validate_public(state):
    """Motorns persisterade varningstillstånd, filtrerat för visning.

    Webben/appen räknar aldrig om givarna själv; den visar motorns
    tillstånd efter att fasta sorter/koder och en riktig text
    kontrollerats. Trasigt eller tomt tillstånd ger None — ingen
    halv varning, och en rensad varning (None från motorn) visas
    aldrig igen ur en gammal kopia.
    """
    if not isinstance(state, dict):
        return None
    rows = []
    for r in state.get("rows") or []:
        if not isinstance(r, dict) or r.get("type") not in TYPES \
                or r.get("code") not in CODES \
                or not isinstance(r.get("message"), str) \
                or not r["message"]:
            continue
        rows.append({k: r.get(k) for k in
                     ("type", "code", "label", "entity", "value_text",
                      "age_hours", "wake_attempts", "message")})
    return {"rows": rows, "ts": state.get("ts")} if rows else None


class WakeWatch:
    """Motorns väcknings- och varningstillstånd mellan varv.

    update(findings, now_ts, wake) -> {"wake": [entiteter att väcka nu],
    "recovered": [rader som svarar igen], "attempts": {nyckel: antal}}
    findings=None (okänt läge) ändrar ingenting. wake anropas inte här:
    motorn väcker i tråd så en hängande integration aldrig blockerar
    huvudloopen, och resultatet läses ur nästa varvs findings.
    """

    def __init__(self):
        self._since: dict = {}       # nyckel -> första sedd död (epoch)
        self._attempts: dict = {}    # nyckel -> antal väckförsök
        self._last_wake: dict = {}   # nyckel -> senaste försök (epoch)
        self._known: dict = {}       # nyckel -> senaste rad (för återkomst)

    def attempts(self) -> dict:
        return dict(self._attempts)

    def update(self, findings, now_ts=None) -> dict:
        now_ts = time.time() if now_ts is None else now_ts
        if findings is None:
            return {"wake": [], "recovered": [],
                    "attempts": self.attempts()}
        wake, recovered = [], []
        current = {}
        for f in findings:
            key = f["key"]
            current[key] = f
            self._known[key] = f
            since = self._since.setdefault(key, now_ts)
            if not f.get("wakeable"):
                continue
            attempts = self._attempts.get(key, 0)
            if attempts == 0:
                # Frusen = bevis över tid, väck direkt. Tyst givare får
                # nådatid så HA-omstartglapp inte väcks i onödan.
                due = f.get("code") == "frozen" \
                    or now_ts - since >= WAKE_GRACE_S
            else:
                backoff = WAKE_BACKOFF_S[min(attempts - 1,
                                             len(WAKE_BACKOFF_S) - 1)]
                due = now_ts - self._last_wake.get(key, 0) >= backoff
            if due:
                self._attempts[key] = attempts + 1
                self._last_wake[key] = now_ts
                wake.append(f["entity"])
        for key in list(self._since):
            if key not in current:
                # Svarar igen (levande, rörligt värde — annars stod den
                # kvar i findings): rensa allt spår så nästa död börjar
                # om med nådatid, och besked ges en enda gång.
                recovered.append(self._known.pop(key, {"key": key}))
                self._since.pop(key, None)
                self._attempts.pop(key, None)
                self._last_wake.pop(key, None)
        return {"wake": wake, "recovered": recovered,
                "attempts": self.attempts()}
