import os
import math
import time
import re
import requests as _requests_real


class _GuardedRequests:
    """requests, men anrop till HA:s /api/services/ (allt som ändrar något i huset) stoppas och loggas i skuggläget
    (shadow.py). Läsning, mallar och EnergyWizards egna sensorer (/api/states/sensor.smartbox_*) går som vanligt."""
    def __getattr__(self, name):
        return getattr(_requests_real, name)

    @staticmethod
    def post(url, *args, **kwargs):
        if "/services/" in str(url):
            import shadow
            if shadow.active():
                body = kwargs.get("json") or {}
                shadow.record(str(url).split("/services/", 1)[1], ", ".join(f"{k}={v}" for k, v in body.items()))
                return shadow.FakeResponse()
        return _requests_real.post(url, *args, **kwargs)


requests = _GuardedRequests()
import urllib3
import traceback

import command_guard
import reading

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# --- INSTÄLLNINGAR ---
# "none"/"null"/tomt i .env är INTE en adress (EW-NSW4R 2026-12-20: HA_IP=none
# räknades som ifyllt, motorn försökte nå https://none:8123 var 10:e sekund,
# startguidens sparade anslutning användes aldrig och WD låste fältet som
# env-styrt så användaren inte kunde laga det i gränssnittet). Sådana värden
# räknas som osatta överallt; det ogiltiga värdet sparas bara för diagnos/UI.
_UNSET_VALUES = {"", "none", "null", "nil", "undefined", "<none>", "nan"}


def clean_env_value(value) -> str:
    """Miljövärde rensat från citat/mellanslag; 'none'/'null'/tomt -> '' (osatt)."""
    v = str(value or "").strip().strip("\"'").strip()
    if v.lower() in _UNSET_VALUES:
        return ""
    if "://" in v:   # http://none:8123 är samma fel med schema framför
        host = v.split("://", 1)[1].split("/", 1)[0].rsplit(":", 1)[0].strip("[]").lower()
        if host in _UNSET_VALUES:
            return ""
    return v


def _env_value(name: str) -> str:
    raw = os.environ.get(name, "")
    cleaned = clean_env_value(raw)
    if raw.strip() and not cleaned:
        INVALID_ENV[name] = raw.strip().strip("\"'").strip()
    return cleaned


INVALID_ENV: dict = {}   # {"HA_IP": "none"} - satt men ogiltigt, för UI/diagnos

# PUMP_IP=none är samma fel. Termia-drivrutinen är vendorad (ändras i
# energywizard-drivers) och läser miljön rakt av, så rensa miljön här -
# drivrutinen importerar homeassistant innan den läser PUMP_IP.
for _name in ("PUMP_IP", "PUMP_IP_FALLBACK"):
    _cleaned = _env_value(_name)
    if _cleaned:
        os.environ[_name] = _cleaned
    else:
        os.environ.pop(_name, None)

HA_IP    = _env_value("HA_IP") or None
HA_PORT  = 8123
HA_TOKEN = _env_value("HA_TOKEN")
# HA_URL (t.ex. http://192.168.1.10:8123) går före HA_IP. Med bara HA_IP gäller det gamla:
# https på port 8123. En adress utan http:// får http://, och utan port får den :8123.
HA_URL = _env_value("HA_URL").rstrip("/")

# EnergyWizard Open, Spår B: körd som Home Assistant-tillägg (Supervisor) injicerar
# SUPERVISOR_TOKEN automatiskt - då nås Core API lokalt via Supervisorns egen proxy
# istället för HA_IP/HA_TOKEN, utan att användaren behöver klistra in en token alls.
# Helt bakåtkompatibelt: docker-compose-driften sätter aldrig SUPERVISOR_TOKEN, så den
# faller igenom till exakt samma HA_IP/HA_TOKEN-väg som innan, oförändrat.
SUPERVISOR_TOKEN = _env_value("SUPERVISOR_TOKEN") or None

# Easee-laddboxarnas id och entiteter kommer ur installationen (evs[].charger: id, entities, enable_switch).
# 2026-11-07: förut låg utvecklarens två laddboxar här som standard (serienummer, entiteter, påslagsbrytare).

# Givare väljs av användaren (Inställningar -> Givare, sparas som "sensors" i /data/energywizard.json):
#   {"indoor": [{"key": "in_1", "entity": "sensor.x_temperature", "label": "Vardagsrum",
#                "humidity": "sensor.x_humidity", "offset": -0.6, "esphome_ip": "192.168.1.50"}, ...],
#    "outdoor": "sensor.ute_temperatur"}
# Inget är hårdkodat (2026-11-04: förut låg utvecklarens egna givare här, och alla andra fick ingen innetemperatur
# utom värmepumpens). "key" styr loggkolumnen - indoor_1/matter_1..3/esp har egna kolumner i sensor_log.
def sensor_config() -> dict:
    try:
        import ew_settings
        cfg = ew_settings.get("sensors") or {}
        return cfg if isinstance(cfg, dict) else {}
    except Exception:
        return {}


# Utegivare i listan över innegivare (issue #149: "F750 Utomhustemperatur" 2,4 °C förkryssad bland innegivarna gav
# innetemperaturen (18,2 + 2,4) / 2 = 10,3 °C och larm om kallt hus). Samma mönster som webbens givarlista.
OUTDOOR_HINT = re.compile(r"\bute\b|utomhus|outdoor|outside|(^|[._\s])ute([._\s]|$)", re.I)
_outdoor_skip_warned: set = set()


def is_outdoor_sensor(entity: str | None, label: str | None = None, outdoor_entity: str | None = None) -> bool:
    if entity and outdoor_entity and entity == outdoor_entity:
        return True
    return bool(OUTDOOR_HINT.search(f"{entity or ''} {label or ''}"))


_PUBLISHED: set = set()          # entiteter EnergyWizard själv publicerar (publish_states)
_self_skip_warned: set = set()


def is_own_entity(entity) -> bool:
    """Publicerar EnergyWizard den här entiteten själv? Då får den aldrig läsas tillbaka som mätvärde (2026-11-15:
    sensor.smartbox_inomhustemp låg bland rumsgivarna; medianen läste sitt eget gamla värde och fastnade på 21,1 °C
    medan rummen svalnade)."""
    e = str(entity or "")
    return e in _PUBLISHED or e.startswith("sensor.smartbox_")


_cold_room_skip_warned: set = set()


def indoor_sensors() -> list:
    out = []
    cfg = sensor_config()
    # Planner-lärdom 1 (Emil 2026-12-23): givare i källare/tvättstuga
    # (Anton: Matkällare + Tvättstuga styrde värmen) räknas inte in
    # förrän ägaren bekräftat dem i verifieringen — försiktigt läge,
    # samma mönster som utegivaren nedan. Bekräftad givare räknas in
    # som förut; frågan och ett-tryck-bytet bor i planner_sanity.py.
    cold_confirmed = True
    smoke_confirmed = True
    try:
        import ew_settings
        import planner_sanity
        _settings = ew_settings.load()
        cold_confirmed = planner_sanity.indoor_confirmed(
            _settings, cfg.get("indoor") or [])
        # Veckokoll punkt 5: rökdetektor (Verisure) vald som innegivare
        # räknas inte in förrän ägaren bekräftat den i verifieringen —
        # den mäter vid taket vid larmet, inte rummet.
        smoke_confirmed = planner_sanity.indoor_smoke_confirmed(
            _settings, cfg.get("indoor") or [])
    except Exception:
        cold_confirmed = True   # läsfel får aldrig tysta alla givare
        smoke_confirmed = True
    for i, s in enumerate(cfg.get("indoor") or [], start=1):
        if not smoke_confirmed and isinstance(s, dict) \
                and planner_sanity.is_smoke_detector(
                    s.get("entity"), s.get("label")):
            key = str(s.get("entity") or s.get("label"))
            if key not in _cold_room_skip_warned:
                print(f"⚠️ Givaren {s.get('label') or s.get('entity')} sitter i en rökdetektor - räknas inte in i "
                      "innetemperaturen förrän den bekräftats i verifieringen.")
                _cold_room_skip_warned.add(key)
            continue
        if not cold_confirmed and isinstance(s, dict) \
                and planner_sanity.is_cold_room_sensor(
                    s.get("entity"), s.get("label")):
            key = str(s.get("entity") or s.get("label"))
            if key not in _cold_room_skip_warned:
                print(f"⚠️ Givaren {s.get('label') or s.get('entity')} sitter i källare/tvättstuga - räknas inte in i "
                      "innetemperaturen förrän den bekräftats i verifieringen.")
                _cold_room_skip_warned.add(key)
            continue
        if isinstance(s, dict) and is_own_entity(s.get("entity")):
            if s["entity"] not in _self_skip_warned:
                print(f"⚠️ Givaren {s.get('label') or s['entity']} är EnergyWizards egen publicerade sensor - räknas inte in i "
                      "innetemperaturen. Välj bort den bland rumsgivarna.")
                _self_skip_warned.add(s["entity"])
            continue
        if isinstance(s, dict) and s.get("entity") and is_outdoor_sensor(s.get("entity"), s.get("label"), cfg.get("outdoor")):
            if s["entity"] not in _outdoor_skip_warned:
                print(f"⚠️ Givaren {s.get('label') or s['entity']} är vald som innegivare men är en utegivare - räknas inte in i innetemperaturen.")
                _outdoor_skip_warned.add(s["entity"])
            continue
        if isinstance(s, dict) and (s.get("entity") or s.get("esphome_ip")):
            out.append({**s, "key": str(s.get("key") or f"in_{i}"), "label": s.get("label") or s.get("entity") or f"Givare {i}"})
    return out


def indoor_sensor_labels() -> dict:
    return {s["key"]: s["label"] for s in indoor_sensors()}


# Bilarnas entiteter kommer ur installationen (evs[].entities, drivers/car_generic.py) - inga inbyggda namn.

# --- TIBBER (Ersätter Shelly för husets total) ---
# Elmätaren (nätimport/-export, fasströmmar) kommer från husets config (power_meter: i
# house_config.yaml), satt av main.py via configure_power_meter() vid start. Förut hårdkodad
# till ett enda hus Tibber Pulse - då fick alla andra installationer ingen nätmätning alls.
POWER_METER = {}


def configure_power_meter(entities: dict | None):
    """Sätter elmätarens entiteter. Stödda former (se read_power_meter):
      per fas:   voltage_l1..3 + current_l1..3            (t.ex. Tibber Pulse)
      netto:     power_w (+ power_w_invert: true om export är positiv) (+ current_l1..3 valfritt)
      import/export: import_w + export_w                   (t.ex. P1/HAN-mätare) (+ current_l1..3 valfritt)
      active phase power: import_l{1,2,3}_w + export_l{1,2,3}_w (W/kW; optional with totals)
    Valfritt: hour_kwh = förbrukad energi hittills denna timme (effektvakten)."""
    POWER_METER.clear()
    POWER_METER.update({k: v for k, v in (entities or {}).items() if v not in (None, "")})


# Valfri andra mätpunkt: LASTSIDAN (det som en säkring/brytare bakom batteri/sol-anslutningen ser).
# Bara fasströmmar behövs (current_l1..3, alltid positiva) - nettoeffekt och export hanteras av power_meter.
LOAD_METER = {}


def configure_load_meter(entities: dict | None):
    LOAD_METER.clear()
    LOAD_METER.update({k: v for k, v in (entities or {}).items() if v not in (None, "")})


def read_load_meter():
    """{'l1_a','l2_a','l3_a'} från lastsidans mätpunkt, None om den inte är konfigurerad eller inte svarar."""
    e = LOAD_METER
    if not all(e.get(k) for k in ("current_l1", "current_l2", "current_l3")):
        return None
    cur = [reading.current_a(_get_numeric_state(e[k]), f"lastmätarens fasström {k}", lo=0.0)
           for k in ("current_l1", "current_l2", "current_l3")]
    if None in cur:
        return None
    return {"l1_a": cur[0], "l2_a": cur[1], "l3_a": cur[2]}

# --- SOLAREDGE / GECKO ---
# Entiteterna kommer ur installationen (solar.entities / spa.entities i house_config.yaml) - inga husspecifika
# namn här. För SolarEdge finns bara de officiella integrationernas egna standardnamn som reserv.
from drivers.ha_solaredge import DEFAULT_PV as SOLAREDGE_DEFAULT_PV, DEFAULT_TODAY as SOLAREDGE_DEFAULT_TODAY, \
    DEFAULT_STATUS as SOLAREDGE_DEFAULT_STATUS, DEFAULT_LIMIT as SOLAREDGE_DEFAULT_LIMIT   # steg 5b: bor hos drivrutinen


def _as_list(v):
    if v in (None, ""):
        return []
    return [x for x in (v if isinstance(v, (list, tuple)) else [v]) if x]


def normalize_ha_url(url: str) -> str:
    """'192.168.1.10' -> 'http://192.168.1.10:8123'.

    En domän med http:// eller https:// lämnas som den är (den kan ligga bakom
    en proxy på port 443). Men en IP-adress, en .local-adress eller ett enkelt
    värdnamn utan port är Home Assistant direkt på det lokala nätet, och HA
    lyssnar på 8123 - inte på 80/443. Utan porten här fick varje kommando
    "connection refused" mot port 443 (telemetri 2026-12-21: SolarEdge-,
    spa-plugg- och Gecko-kommandon i ett hus med HA_URL=https://<ip>)."""
    url = (url or "").strip().rstrip("/")
    if url.endswith("/api"):
        url = url[:-4].rstrip("/")
    scheme, sep, rest = url.partition("://")
    if not sep:
        scheme, rest = "http", url
    host = rest.split("/", 1)[0]
    hostname = host.rsplit("]", 1)[0].strip("[") if host.startswith("[") else host.split(":", 1)[0]
    has_port = ":" in host.rsplit("]", 1)[-1]
    is_ip = all(part.isdigit() for part in hostname.split(".")) and hostname.count(".") == 3
    is_local = is_ip or hostname.endswith(".local") or "." not in hostname
    if not has_port and is_local:
        rest = host + ":8123" + rest[len(host):]
    return f"{scheme}://{rest}"


def reconfigure():
    """Sätter _BASE/_HEADERS/_VERIFY. Ordning: Supervisor (HA-tillägget), miljövariablerna
    HA_URL/HA_IP + HA_TOKEN, och sist det som sparats i webbens startguide (ew_settings).
    Anropas vid import och igen när guiden sparat en ny anslutning."""
    global _BASE, _HEADERS, _VERIFY, HA_URL, HA_TOKEN, _unconfigured_warned
    if SUPERVISOR_TOKEN:
        _BASE = "http://supervisor/core/api"
        _HEADERS = {"Authorization": f"Bearer {SUPERVISOR_TOKEN}", "Content-Type": "application/json"}
        _VERIFY = True   # intern anslutning inom Supervisorns eget nät, ingen TLS-fråga
        _unconfigured_warned = False
        return
    # Adress och token var för sig: env går före, annars startguidens sparade.
    # HA_IP=none är osatt (clean_env_value), så guiden tar över och UI kan laga det.
    url, token = _ENV_URL, _ENV_TOKEN
    if not (url or HA_IP) or not token:
        import ew_settings
        st = ew_settings.load()
        if not (url or HA_IP):
            url = clean_env_value(st.get("ha_url")).rstrip("/")
        if not token:
            token = clean_env_value(st.get("ha_token"))
    HA_URL, HA_TOKEN = url, token
    if url:
        _BASE = f"{normalize_ha_url(url)}/api"
    elif HA_IP:
        _BASE = f"https://{HA_IP}:{HA_PORT}/api"
    else:
        _BASE = ""   # ingen adress: inga nätverksförsök alls, aldrig https://None:8123
    _HEADERS = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    _VERIFY = False  # oförändrat: självsignerat/okänt cert mot HA_IP, som idag
    if configured():
        _unconfigured_warned = False


def configured() -> bool:
    """Finns det någon väg till Home Assistant alls?"""
    return bool(SUPERVISOR_TOKEN or ((HA_URL or HA_IP) and HA_TOKEN))


def env_address_managed() -> bool:
    """Styrs HA-adressen av en giltig HA_URL/HA_IP i .env? Ogiltiga värden
    (HA_IP=none) låser aldrig UI:t - då ska startguiden kunna laga det."""
    return bool(_ENV_URL or HA_IP)


def invalid_env_address() -> dict | None:
    """{"var": "HA_IP", "value": "none"} om .env har en ogiltig HA-adress, annars None.
    Bara för ägarens UI/diagnos - värdet är användarens eget, aldrig en token."""
    for var in ("HA_URL", "HA_IP"):
        if var in INVALID_ENV:
            return {"var": var, "value": INVALID_ENV[var]}
    return None


_unconfigured_warned = False


def _warn_unconfigured() -> None:
    """En tydlig rad när HA inte är kopplat - aldrig felspam var 5:e/10:e sekund."""
    global _unconfigured_warned
    if _unconfigured_warned:
        return
    _unconfigured_warned = True
    bad = invalid_env_address()
    if bad:
        print(f"⚠️ HA-adressen i .env är ogiltig ({bad['var']}={bad['value']}) och räknas som inte ifylld. "
              "Fyll i rätt adress och token i startguiden, eller rätta .env och starta om. "
              "Ingen styrning sker förrän Home Assistant är kopplat.", flush=True)
    else:
        print("⚠️ Home Assistant är inte kopplat än - ingen styrning sker förrän adress och token "
              "är ifyllda i startguiden.", flush=True)


def test_connection(url: str, token: str, timeout: float = 10.0):
    """(ok, meddelande) för en adress + token, innan den sparas. Rör inte den aktiva anslutningen."""
    if not clean_env_value(url):
        return False, "Adressen är tom eller ogiltig. Fyll i Home Assistants adress, t.ex. 192.168.1.10."
    if not clean_env_value(token):
        return False, "Token saknas. Skapa en långlivad token i Home Assistant och klistra in den."
    base = normalize_ha_url(url)
    try:
        r = requests.get(f"{base}/api/", headers={"Authorization": f"Bearer {token.strip()}"},
                         timeout=timeout, verify=False)
    except requests.exceptions.SSLError:
        return False, f"Kunde inte prata krypterat med {base}. Prova http:// i stället."
    except requests.exceptions.RequestException:
        return False, f"Fick inget svar från {base}. Stämmer adressen, och når servern Home Assistant?"
    if r.status_code == 200:
        return True, f"Kontakt med Home Assistant på {base}."
    if r.status_code in (401, 403):
        return False, "Home Assistant svarade men tog inte emot token. Skapa en ny och klistra in den igen."
    return False, f"Oväntat svar från {base} ({r.status_code}). Är det rätt adress till Home Assistant?"


_ENV_URL, _ENV_TOKEN = HA_URL, HA_TOKEN
reconfigure()

_states_cache = {}

# Avvisade kommandon (2026-12-17 spa-incidenten): HA nekade climate/set_temperature
# 10 °C 76 gånger/dygn men systemtestet sa spa=ok. Varje slutligt avvisat
# serviceanrop registreras här (tjänst + entitetsdomän + antal + senast) så att
# systemtest och genomlysning kan säga sanningen. Inga entitetsnamn/värden sparas.
_rejected = {}

def _record_rejected(entity_id, service):
    domain = str(entity_id).split('.')[0] if entity_id else ''
    key = (str(service), domain)
    rec = _rejected.setdefault(key, {"service": str(service), "domain": domain, "count": 0, "last": 0.0})
    rec["count"] += 1
    rec["last"] = time.time()

def rejected_commands(within_s=86400):
    """Avvisade HA-kommandon senaste dygnet: [{service, domain, count, last}]."""
    now = time.time()
    return [dict(r) for r in _rejected.values() if now - r["last"] <= within_s]

def stopped_commands():
    """Kommandon som stoppats efter upprepade fel (command_guard):
    [{entity_id, service, kind, retry_in_s, suppressed}]. Lokalt bara -
    entitetsnamn följer aldrig med telemetrin."""
    return command_guard.GUARD.snapshot()

def publish_states(entities: dict):
    """Publicerar smartbox-värden som sensorer i HA (POST /api/states/<entity_id>) så de kan visas i dashboarden.
    entities = {entity_id: (state, attributes)}. Sensorerna är icke-persistenta (finns tills HA startas om) och
    uppdateras varje minut. Körs i egen tråd; avbryter vid första fel så att en nedstängd HA aldrig hindrar något."""
    _PUBLISHED.update(entities.keys())
    if not _BASE:
        _warn_unconfigured()
        return
    for entity_id, (state, attrs) in entities.items():
        if state is None:
            continue
        try:
            r = requests.post(f"{_BASE}/states/{entity_id}", headers=_HEADERS,
                              json={"state": state, "attributes": attrs}, timeout=3, verify=_VERIFY)
            r.raise_for_status()
        except Exception:
            return

def states_snapshot(fetch=True):
    """Alla HA-states som dict entity_id -> state-objekt (entitetshälsan i
    verifieringen). Hämtar bara om cachen är tom och fetch=True — motorns
    telemetri använder fetch=False och räknar på det som redan lästs."""
    if fetch and not _states_cache and _ha_probe_due():
        update_states()
    return dict(_states_cache)


last_update_ok = True   # Senaste update_states() lyckades? (används av health.LinkWatch)

_ha_fail = {"n": 0}


# --- Fel-episoder: en rad + sammanfattning, aldrig spam (Emils hus 2026-12-25) ---
# Telemetrin visade 65 ConnectionError/dygn för ett hus (SolarEdge-limit,
# spa-plugg, call_service): kommandobackoffen stoppade själva kommandona,
# men varje avstått försök loggades ändå vidare av drivrutinen, och
# läsningar mot den felande HA/integrationen provades om varje varv.
# Regeln här gäller alla HA-fel genom _fail/post_service:
#  * samma fel loggas en gång per episod; upprepningar räknas och
#    sammanfattas högst var 15:e minut (gate-stopp: var timme), så
#    logg/telemetri ser episoden, inte varje minut av den;
#  * fel som redan rapporterats en gång per episod (offline entitet,
#    HA nere, ogiltigt värde, återläsning som inte stämde) markeras
#    ew_reported på undantaget och loggas inte igen av drivrutinen;
#  * läsningar backar av med växande intervall (30 s -> 15 min) medan
#    HA/integrationen inte svarar, med ett prov när intervallet gått ut;
#  * när det svarar igen nollställs episoden och återhämtningen sägs
#    en gång med antalet undertryckta upprepningar (auto-heal).
# Inget av detta ändrar utfallet: avstått/misslyckat är fortfarande
# False/undantag, aldrig fake-success, och skuggläget rörs inte.
_FAIL_WINDOW_S = 900          # sammanfattning högst var 15:e minut per episod
_FAIL_GATE_WINDOW_S = 3600    # redan stoppat kommando: högst en rad i timmen
_fail_episodes: dict = {}     # nyckel -> {first, printed, count, suppressed, entity, window}
_read_backoff: dict = {}      # entity_id -> {until, fails} för läsningar mot felande integration
_READ_BACKOFF_S = (60, 300, 900)


def _ha_probe_wait_s() -> float:
    """Väntetid före nästa läsprov mot HA efter upprepade fel."""
    n = int(_ha_fail.get("n") or 0)
    if n <= 0:
        return 0.0
    if n <= 2:
        return 30.0
    # Tätast i början (HA-omstart är över på minuter), glesare ju längre
    # avbrottet varar: 60 s -> 2 -> 4 -> 8 -> 15 min tak.
    return min(30.0 * 2 ** (n - 2), 900.0)


def _ha_probe_due() -> bool:
    """Är det dags för ett nytt läsprov mot HA, eller backar vi fortfarande av?"""
    at = _ha_fail.get("at") or 0
    return not at or time.time() - at >= _ha_probe_wait_s()


def _episode_key(text: str, err) -> str:
    key = getattr(err, "ew_episode_key", None)
    if key:
        return str(key)
    norm = re.sub(r"https?://\S+", "<url>", str(text))
    norm = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", "<ip>", norm)
    norm = re.sub(r"\d+(?:[.,]\d+)?", "#", norm)
    status = getattr(getattr(err, "response", None), "status_code", "")
    body = ""
    if status:
        # Samma text+status men olika HA-svar är olika fel (t.ex.
        # "not running" mot "not ready" vid Supervisor-omstart).
        body = " ".join(str(getattr(getattr(err, "response", None),
                                     "text", "") or "").split())[:120]
    return f"{type(err).__name__}{status}:{norm[:160]}:{body}"


def _entity_hint(text: str, err):
    entity = getattr(err, "ew_entity", None)
    if entity:
        return str(entity)
    m = re.search(r"\b[a-z_]+\.[a-z0-9_]+\b", str(text))
    return m.group(0) if m else None


def _note_episode_recovery(entity=None, ha: bool = False) -> None:
    """Auto-heal: episoder för entiteten (eller HA som helhet) är över.
    Sägs en gång, med antalet undertryckta upprepningar, bara om något
    faktiskt undertrycktes - annars är återhämtningen redan synlig."""
    done = []
    for key, ep in list(_fail_episodes.items()):
        if ha or (entity and ep.get("entity") == entity):
            done.append(ep)
            del _fail_episodes[key]
    suppressed = sum(ep.get("suppressed") or 0 for ep in done)
    if suppressed:
        what = "Home Assistant svarar igen" if ha else f"{entity} svarar igen"
        print(f"✅ {what} - {suppressed} upprepade felrader undertrycktes "
              f"under avbrottet", flush=True)


def _read_blocked(entity_id) -> bool:
    rec = _read_backoff.get(str(entity_id)) or {}
    return rec.get("until", 0) > time.time()


def _note_read_failure(entity_id) -> None:
    if not entity_id or "." not in str(entity_id):
        return
    rec = _read_backoff.get(str(entity_id)) or {"fails": 0}
    rec["fails"] = int(rec.get("fails") or 0) + 1
    rec["until"] = time.time() + _READ_BACKOFF_S[
        min(rec["fails"] - 1, len(_READ_BACKOFF_S) - 1)]
    _read_backoff[str(entity_id)] = rec


def _note_read_success(entity_id) -> None:
    if entity_id and _read_backoff.pop(str(entity_id), None) is not None:
        _note_episode_recovery(entity=str(entity_id))


def _quiet(err, entity=None):
    """Undantag vars fel redan rapporterats en gång per episod: drivrutinen
    som fångar det ska inte logga samma sak igen varje varv."""
    err.ew_reported = True
    if entity:
        err.ew_entity = str(entity)
    return err


def _aliases() -> dict:
    """#1021: gammalt entity_id -> nytt efter namnbyte i HA (entity_follow.py)."""
    try:
        import ew_settings
        a = ew_settings.get("entity_aliases") or {}
        return a if isinstance(a, dict) else {}
    except Exception:
        return {}


def _apply_aliases(cache: dict) -> None:
    """Gamla namnet läses som det nya, så styrningen fortsätter efter ett namnbyte i HA."""
    for old, new in _aliases().items():
        if old not in cache and new in cache:
            cache[old] = dict(cache[new])


def resolve_alias(entity_id):
    if isinstance(entity_id, str):
        return _aliases().get(entity_id, entity_id)
    return entity_id


def update_states(force: bool = False):
    """Hämtar ALLA states från Home Assistant API:et i en enda effektiv request.

    Läs-backoff: efter 3 misslyckanden i rad provas HA inte oftare än
    _ha_probe_wait_s() (växande till 15 min), oavsett hur ofta anroparna
    frågar - annars blev en nere HA hundratusentals läsförsök och
    felrader (506 060 i rad i ett hus 2026-12-25). Provet när väntetiden
    gått ut är auto-heal: svarar HA nollställs allt direkt. force=True
    är för anropare som uttryckligen måste prova nu (aldrig i loop)."""
    global _states_cache, last_update_ok
    if not force and int(_ha_fail.get("n") or 0) >= 3 and not _ha_probe_due():
        last_update_ok = False
        return False
    if not _BASE:
        # Ingen/ogiltig adress: inget nätverksförsök, en tydlig rad (EW-NSW4R).
        last_update_ok = False
        _states_cache.clear()
        _warn_unconfigured()
        return False
    try:
        r = requests.get(f"{_BASE}/states", headers=_HEADERS, timeout=5, verify=_VERIFY)
        r.raise_for_status()
        _states_cache = {s["entity_id"]: s for s in r.json()}
        _apply_aliases(_states_cache)
        last_update_ok = True
        was_down = int(_ha_fail.get("n") or 0) >= 3
        _ha_fail["n"] = 0
        _ha_fail.pop("at", None)
        if was_down:
            _offline_episode.discard("__ha__")
            _note_episode_recovery(ha=True)
        return True
    except Exception as e:
        last_update_ok = False
        _states_cache.clear()
        _ha_fail["n"] += 1
        _ha_fail["at"] = time.time()
        net = isinstance(e, (requests.RequestException, OSError))   # timeout, nekad anslutning, SSL-handskakning ...
        status = getattr(getattr(e, "response", None), "status_code", None)
        if status == 401:                                      # fel eller utgången token: kräver att användaren gör något
            if _ha_fail["n"] in (1, 30) or _ha_fail["n"] % 360 == 0:
                print(f"❌ HA: token godkänns inte (401) - skapa en ny långlivad token i Home Assistant och lägg in den i EnergyWizard")
            return False
        # En enstaka timeout (HA upptagen en stund) är en varning. HTTP-svar som inte är en omstart
        # blir ett fel när de upprepas. Avbrott utan HTTP-svar (ConnectionError, timeout) förblir
        # varning även efter många försök: det är drift, och ❌ blir ett GitHub-ärende (#228).
        # Nätverksfel skrivs utan förlopp - bara oväntade fel får hela tracebacken.
        n = _ha_fail["n"]
        # 502/503/504 = Supervisor-proxyn svarar innan HA är uppe. Även långa avbrott är driftvarningar.
        # #119: Supervisor-proxyn kan även svara 400 ("Home Assistant is not running") medan HA Core startar om
        # efter en uppdatering (25 hus samtidigt 2026-12-03). 400 mot Supervisor är omstartsväntan
        # (⚠️) oavsett hur länge den varar - ❌ här blev telemetriärenden i 33 hus (#119).
        dropped = net and not isinstance(e, requests.HTTPError)
        body = ""
        if isinstance(e, requests.HTTPError) and getattr(e, "response", None) is not None:
            try:
                body = " ".join(str(e.response.text or "").split())[:200]
            except Exception:
                body = ""
        # 400 på GET /states (telemetri 16-20 dec 2026: 8 rapporter, 7 hus, alla på
        # novemberversioner utan svarskropp i loggen): anropet har varken parametrar
        # eller kropp, så det finns inget värde i anropet att laga - HA/Supervisor/
        # proxyn svarar 400 för sitt eget tillstånd ("System is not ready with
        # state: setup", "Home Assistant is not running", tom proxy-400). Det är
        # drift (⚠️) oavsett svarskroppens ordalydelse, precis som 502/503/504
        # (#228) och 429. Svarskroppen skrivs med i varningen så att nästa
        # förekomst går att läsa i loggen/felrapporten utan gissning; håller det
        # i sig ~1 timme sägs det rakt ut att adressen kan peka fel.
        restart = status in (400, 429, 502, 503, 504) or dropped
        detail = f"{type(e).__name__}{' ' + str(status) if status else ''}"
        if body:
            detail += f": {body}"
        if restart and n < 30:
            if n in (1, 10, 20):
                print(f"⚠️ HA svarar inte än ({detail}) - väntar, troligen en omstart")
            return False
        if restart:
            if status == 400 and n % 360 == 0:
                print(f"⚠️ HA har svarat 400 på läsningen i {n} försök i rad ({detail}) - "
                      "kontrollera att HA-adressen pekar på Home Assistant; fortsätter försöka")
            elif n % 60 == 0:
                print(f"⚠️ HA svarar inte ({n} i rad, {detail}) - fortsätter försöka")
            return False
        if n < 3 and net:
            print(f"⚠️ HA svarade inte ({type(e).__name__}) - försöker igen")
        elif n == 3 or n % 10 == 0 or not net:
            extra = f" (HA svarade {status}: {body})" if status is not None and body else ""
            print(f"❌ HA: Fel vid update_states ({n} i rad): {type(e).__name__}: {str(e)[:160]}{extra}")
            if not net:
                traceback.print_exc()
        return False



_RESTART_WINDOW_S = 600


def _ha_restarting() -> bool:
    """#629: True om HA startar eller stänger av just nu, eller inte svarade de senaste 10 minuterna.
    Frågar /api/config (fältet state: RUNNING, STARTING, STOPPING ...). Svarar HA inte alls är det också drift."""
    if time.time() - _ha_fail.get("at", 0) < _RESTART_WINDOW_S:
        return True
    try:
        r = requests.get(f"{_BASE}/config", headers=_HEADERS, timeout=3, verify=_VERIFY)
        if r.status_code >= 400:
            return r.status_code >= 500 or r.status_code == 400
        state = str((r.json() or {}).get("state") or "").upper()
        return bool(state) and state != "RUNNING"
    except Exception:
        return True


def _fail(text: str, err) -> None:
    """Fångat undantag i en skrivfunktion: nätverksfel mot HA (nere, omstart, ogiltig adress, timeout) är drift, inte ett
    programfel - ⚠️ så att de inte blir GitHub-ärenden (#588-#595: ConnectionError och InvalidURL i toggle_spa_plug,
    set_gecko_*, set_solaredge_limit). Övriga fel förblir ❌.

    #629: HTTPError delas upp. 5xx (502/503/504 när HA eller Supervisor-proxyn startar om, typiskt vid nattens
    uppdatering eller säkerhetskopia) är drift. 4xx är ett riktigt fel i anropet och förblir ❌, nu med HA:s eget svar så
    att det går att se vilken entitet eller vilket värde HA avvisade."""
    status = None
    try:
        net = isinstance(err, (requests.ConnectionError, requests.Timeout, requests.exceptions.InvalidURL,
                               requests.exceptions.InvalidSchema, requests.exceptions.MissingSchema,
                               requests.exceptions.ChunkedEncodingError, ConnectionError, TimeoutError))   # HTTPError (401/500) är OSError, men inte drift
        if isinstance(err, requests.HTTPError) and getattr(err, "response", None) is not None:
            status = int(err.response.status_code)
            net = net or status >= 500 or status == 429
            if status == 400:
                # #629/#119: samma Supervisor-omstart som update_states väntar på (⚠️) kan träffa en
                # skrivning mitt i omstarten - "not running"/"not ready" är drift, inte anropsfel.
                body = " ".join(str(err.response.text or "").split()).lower()
                net = net or "not running" in body or "not ready" in body
                # #629: HA:s api svarar en tom "400: Bad Request" (ingen JSON-förklaring) bara när tjänsten
                # inte finns eller schemat inte stämmer. I telemetrin (9-18 dec) kom varje sådan rad precis
                # när HA startade om: switch-/number-/select-domänen var inte registrerad än. Kör HA inte
                # (eller svarade inte nyss) är det drift. Kör HA normalt förblir det ❌ - då är anropet fel.
                if not net and body in ("", "400: bad request", "bad request"):
                    net = _ha_restarting()
    except Exception:
        net = False
    if not _BASE:
        _warn_unconfigured()   # en rad räcker; felet är redan förklarat
        return
    if getattr(err, "ew_reported", False):
        return   # redan rapporterat en gång den här episoden (post_service-gate)
    if status is not None and not net:
        try:
            body = " ".join(str(err.response.text or "").split())[:200]
        except Exception:
            body = ""
        if body:
            text = f"{text} (HA svarade {status}: {body})"
    # Episod-dedup: samma fel varje varv är en episod, inte hundratals
    # rader/telemetrirapporter. Första raden direkt, sedan högst en
    # sammanfattning per fönster med antalet upprepningar.
    now = time.time()
    key = _episode_key(text, err)
    ep = _fail_episodes.get(key)
    if ep is not None and now - ep["printed"] < ep["window"]:
        ep["count"] += 1
        ep["suppressed"] += 1
        return
    window = float(getattr(err, "ew_window_s", 0) or _FAIL_WINDOW_S)
    if ep is not None and now - ep["printed"] > ep["window"] * 4:
        ep = None   # lång tystnad: nytt fel är en ny episod, inte en fortsättning
    repeated = ep["count"] if ep else 0
    _fail_episodes[key] = {"first": ep["first"] if ep else now, "printed": now,
                           "count": 0, "suppressed": ep["suppressed"] if ep else 0,
                           "entity": _entity_hint(text, err), "window": window}
    suffix = (f" (samma fel {repeated} gånger sedan förra raden - "
              f"sammanfattas i stället för att loggas varje varv)") if repeated else ""
    print(f"{'⚠️' if net else '❌'} {text}{suffix}")


report_failure = _fail   # steg 5b: drivrutinerna rapporterar fel på samma sätt (⚠️ för drift, ❌ för programfel)


def post_service(service_path: str, payload: dict, timeout: float = 5):
    """POST /services/<domän>/<tjänst> (t.ex. "switch/turn_on") mot HA. Ger svaret, och kastar vid fel (raise_for_status) så att
    anroparen avgör hur felet rapporteras. Går genom skuggläget som alla skrivningar. Generiskt: märkeskunskapen bor i drivrutinerna.

    Samma kommandokvitto som _call_service (planner-lärdom 2): bara
    återläst värde räknas som lyckat, upprepade fel stoppas med backoff
    (command_guard) i stället för att skickas varje varv. Stopp och
    återläsning som inte stämmer kastas som ConnectionError, så
    anroparens befintliga felväg rapporterar ärligt False. Offline entitet
    (unavailable/unknown i HA) anropas inte alls - samma regel som
    _call_service (Antons Balboa 2026-12-23): ConnectionError direkt i
    stället för hängande anrop, funnel-kvitto skipped_offline en gång
    per episod."""
    if not _BASE:
        _warn_unconfigured()
        raise _quiet(ConnectionError("Home Assistant är inte kopplat (adress saknas eller är ogiltig)"))
    entity_id = payload.get("entity_id") if isinstance(payload, dict) else None
    entity_id = entity_id if isinstance(entity_id, str) else service_path.split("/")[0]
    shadow = _shadow_active()
    if isinstance(entity_id, str) and not shadow and _entity_offline(entity_id):
        if entity_id not in _offline_episode:
            _offline_episode.add(entity_id)
            _receipt(service_path, "skipped_offline")
            print(f"⚠️ {service_path} på {entity_id} skickades inte: entiteten är offline "
                  f"(unavailable i HA) - försöker igen när den svarar")
        raise _quiet(ConnectionError(f"{entity_id} är offline (unavailable i HA), kommandot skickades inte"), entity_id)
    if not shadow and _ha_down_gate(service_path):
        raise _quiet(ConnectionError("Home Assistant svarar inte, kommandot skickades inte"))
    if not shadow and _refuse_invalid(entity_id, service_path, payload):
        raise _quiet(ConnectionError(f"{service_path} på {entity_id} skickades inte: ogiltig entitet/värde"), entity_id)
    if not shadow and command_guard.GUARD.blocked(entity_id, service_path, payload)[0]:
        # Stoppet är redan varnat för när det slog till; drivrutinen ska
        # inte logga det avstådda försöket varje varv (Emils hus
        # 2026-12-25: backoffen stoppade kommandona, felen loggades ändå).
        err = ConnectionError(
            f"{service_path} på {entity_id} är stoppad efter upprepade fel "
            f"(provas igen efter backoff)")
        err.ew_episode_key = f"guard:{entity_id}:{service_path}"
        err.ew_entity = str(entity_id)
        err.ew_window_s = _FAIL_GATE_WINDOW_S
        raise err
    try:
        r = requests.post(f"{_BASE}/services/{service_path}", headers=_HEADERS, json=payload, timeout=timeout, verify=_VERIFY)
        r.raise_for_status()
    except Exception as e:
        if not shadow:
            status = getattr(getattr(e, "response", None), "status_code", None)
            if isinstance(e, requests.HTTPError) and status is not None \
                    and 400 <= status < 500 and status != 429:
                _guard_failure(entity_id, service_path, payload, "rejected",
                               f"HTTP {status}")
                _receipt(service_path, "rejected")
            elif isinstance(e, (requests.Timeout, requests.ConnectionError)):
                _guard_failure(entity_id, service_path, payload, "timeout",
                               type(e).__name__)
                _receipt(service_path, "timeout")
            try:
                e.ew_entity = str(entity_id)
            except Exception:
                pass
        raise
    if shadow:
        return r
    readback = _readback_matches(entity_id, service_path, payload)
    if readback is True:
        _guard_success(entity_id, service_path, payload)
        _receipt(service_path, "confirmed")
        return r
    _receipt(service_path, "unverified")
    if readback is False:
        if service_path == "climate/set_hvac_mode":
            # Bilens climate-entitet växlar läge först när tillverkarens
            # moln svarat (Leaf/Tesla 15-40 s, Emils video 2026-12-29):
            # kommandot ÄR skickat (HA svarade 200) och car_climate_watch
            # verifierar/skickar om tills bilen faktiskt bytt läge.
            # Att fälla det här gav falskt "Bilen svarade inte" i appen
            # fast värmen startade, och temperatursteget nåddes aldrig.
            # Räknas inte som guard-fel: upprepade tryck ska inte till
            # slut stoppa kommandot från att ens skickas.
            print(f"🚗 {service_path} på {entity_id}: skickat, bilens "
                  f"entitet har inte växlat än - uppföljningen verifierar")
            return r
        print(f"⚠️ {service_path} på {entity_id}: skickat men det återlästa "
              f"värdet stämde inte - räknas inte som lyckat")
        _guard_failure(entity_id, service_path, payload, "unverified",
                       "återläst värde stämde inte")
        if service_path in ("climate/set_temperature",
                            "water_heater/set_temperature"):
            # Temperaturattributet släpar efter hos bil/spa (Tesla
            # vaknar, Gecko uppdaterar långsamt): läget är kvittot,
            # temperaturen räknas ärligt obekräftad ovan och stoppas
            # av guarden vid upprepning, men hela kommandot fälls inte
            # (samma semantik som bilklimatets timeout, #190).
            return r
        raise _quiet(ConnectionError(
            f"{service_path} på {entity_id}: skickat men återläst värde "
            f"stämde inte"), entity_id)
    return r


def fetch_services():
    """HA:s tjänstelista (GET /api/services) som mängd av "domän.tjänst", för
    systemtestets kontroll av konfigurationens tjänster (#1129). Ren läsning,
    skickar inget kommando och går därför även i skuggläge. None när listan
    inte går att hämta (ingen adress, HA nere, oväntat svar eller tom lista -
    ett riktigt HA har alltid tjänster): okänt är inte fel, anroparen får
    aldrig rapportera tjänster som saknade på ett misslyckat hämtförsök."""
    if not _BASE:
        return None
    try:
        r = requests.get(f"{_BASE}/services", headers=_HEADERS, timeout=5, verify=_VERIFY)
        r.raise_for_status()
        out = set()
        for entry in r.json() or []:
            if isinstance(entry, dict) and entry.get("domain"):
                for name in (entry.get("services") or {}):
                    out.add(f"{entry['domain']}.{name}")
        return out or None
    except Exception:
        return None


def _get_raw_state(entity_id):
    """Hämtar rå-strängen från en sensor utan att konvertera den till siffror."""
    # Tom cache: hämta - men inte om HA nyss inte svarade. Annars försöker varje enskild avläsning igen och väntar ut sin
    # timeout när HA är nere (2026-11-06: dussintals försök i minuten under en omstart av HA).
    if not _states_cache and _ha_probe_due():
        update_states()
    s = _states_cache.get(entity_id)
    if not s:
        return None
    state = s.get("state", "unavailable")
    return state if state not in ("unavailable", "unknown", "") else None


def _get_numeric_state(entity_id):
    """
    Hämtar tillstånd och konverterar allt till siffror.
    'on'/'open' -> 1
    'off'/'closed' -> 0
    Returnerar float om möjligt, annars str/None.
    """
    raw = _get_raw_state(entity_id)
    if raw is None:
        return None
        
    # Översätt ord till 1 eller 0 för ML
    if raw.lower() in ("on", "open", "true"):
        return 1.0
    if raw.lower() in ("off", "closed", "false"):
        return 0.0
        
    try:
        v = float(raw)
    except ValueError:
        # Kan vara en status-text (t.ex. 'charging'), skippa varning.
        return None
    # "inf"/"nan" (en mall i HA som delar med noll, #171: laddnivå "inf %") är inget mätvärde
    return v if math.isfinite(v) else None

def room_temps():
    """Rummen = de valda innegivarna (Inställningar -> Givare), live: [{'name', 'temp'}]. Inga fasta rum i koden."""
    out = []
    try:
        chosen = indoor_sensors()
        if chosen and (last_update_ok or _ha_probe_due()):
            update_states()   # läs-backoff när HA är nere: cachen/None räcker
        for sn in chosen:
            v = reading.temp_c(_get_numeric_state(sn["entity"]), f"innegivaren {sn.get('label') or sn['entity']}") \
                if sn.get("entity") else None
            if v is not None:
                out.append({"name": sn.get("label") or sn["entity"], "temp": round(float(v) + float(sn.get("offset") or 0), 1)})
    except Exception as e:
        print(f"⚠️ Rumstemperaturerna: {e}", flush=True)
    return out


_ENERGY_UNITS = {"Wh", "kWh", "MWh", "GWh"}
_warned_energy_entities = set()


def get_state_str(entity_id):
    """Status som text (t.ex. Miele sensor.tvattmaskin = in_use), None om okänd/saknas."""
    if not _states_cache:
        update_states()
    st = (_states_cache.get(entity_id) or {}).get("state")
    return None if st in (None, "", "unavailable", "unknown") else str(st)


def get_energy_kwh(entity_id):
    """Energiräknare i kWh (Wh/MWh räknas om), None om saknas. För vitvaror utan effektsensor."""
    v = _get_numeric_state(entity_id)
    if v is None:
        return None
    unit = str(((_states_cache.get(entity_id) or {}).get("attributes") or {}).get("unit_of_measurement") or "").strip()
    return v * {"Wh": 0.001, "MWh": 1000.0}.get(unit, 1.0)


def get_power_w(entity_id):
    """Effekt i watt oavsett vilken enhet sensorn har (W, kW, MW enligt unit_of_measurement). En batteri- eller
    mätarsensor i kW lästes förut som watt (#139). En energigivare (kWh, device_class energy) vald som
    effektgivare är saknad data, inte watt (#913): en ackumulerad räknare läst som W står högt dygnet
    runt och blåser upp besparingen. Okänd enhet läses som W som förut (många mallgivare saknar enhet)."""
    v = _get_numeric_state(entity_id)
    if v is None:
        return None
    attrs = ((_states_cache.get(entity_id) or {}).get("attributes") or {})
    unit = str(attrs.get("unit_of_measurement") or "").strip()
    if unit in _ENERGY_UNITS or str(attrs.get("device_class") or "") == "energy":
        if entity_id not in _warned_energy_entities:
            _warned_energy_entities.add(entity_id)
            print(f"⚠️ {entity_id} är en energigivare ({unit or 'device_class energy'}), inte effekt - "
                  f"värdet ignoreras. Välj en effektgivare (W/kW) i stället (#913).", flush=True)
        return None
    return v * {"kW": 1000.0, "MW": 1_000_000.0, "mW": 0.001}.get(unit, 1.0)


def _get_numeric_attribute(entity_id, attribute):
    """Hämtar ett specifikt attribut från en entitet och konverterar till float."""
    if not _states_cache and _ha_probe_due():
        update_states()
    s = _states_cache.get(entity_id)
    if not s:
        return None
    raw = s.get("attributes", {}).get(attribute)
    
    if raw in ("unavailable", "unknown", "", None):
        return None
        
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None

def read_temperatures():
    """Råvärden per vald innegivare (nyckel = givarens key) + "ute". Korrigeringen (offset) läggs på i main.py,
    så att loggen behåller givarens eget värde. ESPHome-adressen används när entiteten saknar värde."""
    out = {}
    for s in indoor_sensors():
        v = reading.temp_c(_get_numeric_state(s["entity"]), f"innegivaren {s.get('label') or s['entity']}") \
            if s.get("entity") else None
        if v is None and s.get("esphome_ip"):
            v = read_esphome_temp(s["esphome_ip"])
        out[s["key"]] = v
    ute = sensor_config().get("outdoor")
    out["ute"] = reading.temp_c(_get_numeric_state(ute), "utegivaren") if ute else None
    return out

def read_humidities():
    """Luftfuktighet (%) per innegivare som har en fuktentitet, samma nycklar som read_temperatures."""
    return {s["key"]: reading.percent(_get_numeric_state(s["humidity"]), f"fuktgivaren {s.get('label') or s['humidity']}")
            for s in indoor_sensors() if s.get("humidity") and not is_own_entity(s["humidity"])}



def _read_easee_charger(entities: dict, charger_id: str | None = None):
    """Vidarekoppling: koden bor i drivers/ha_easee.py (steg 5b)."""
    from drivers import ha_easee
    return ha_easee.read_charger(entities, charger_id)





# Prefixet är fritt: äldre Tibber-integrationer döpte entiteterna "tibber_pulse_<hem>_...", nyare efter hemmets namn
# ("sensor.hemma_power"). Med bara "tibber_pulse_" hittades spänning/ström men inte köp/sälj hos de nyare, och då blev
# försäljning köp (U x I saknar tecken, #171: "Köper 6,2 kW" när huset sålde 6 kW från batteriet).
_PULSE_PATTERNS = {
    "voltage": re.compile(r"^sensor\.(.+?)_(?:spanning_fas|voltage_phase|voltage_l)([123])$"),
    "current": re.compile(r"^sensor\.(.+?)_(?:strom_fas|current_phase|current_l)([123])$"),
    "hour": re.compile(r"^sensor\.(.+?)_(?:ackumulerad_forbrukning_under_aktuell_timme|accumulated_consumption_current_hour)$"),
    # Verklig köp- och säljeffekt (W). Pulsens fasström saknar tecken, så U x I kan inte se export (issue #114).
    "import": re.compile(r"^sensor\.(.+?)_(?:power|effekt)$"),
    # Anton/odlan: exporten heter sensor.tibber_pulse_elproduktion. Utan den
    # kastades importen och U x I (skenbar effekt, inget tecken) blev nätet.
    "export": re.compile(r"^sensor\.(.+?)_(?:power_production|effekt_produktion|produktionseffekt|production_power|elproduktion)$"),
}


def detect_tibber_pulse(entity_ids) -> dict:
    """Hittar en Tibber Pulse bland HA:s entiteter efter namnmönster (svenska eller engelska namn).
    Kräver spänning + ström på alla tre faser från SAMMA Pulse. {} om ingen hittas."""
    found = {}
    for eid in entity_ids:
        for kind, rx in _PULSE_PATTERNS.items():
            m = rx.match(eid)
            if m:
                key = {"hour": "hour_kwh", "import": "import_w", "export": "export_w"}.get(kind) or f"{kind}_l{m.group(2)}"
                found.setdefault(m.group(1), {})[key] = eid
    for prefix in sorted(found):
        e = found[prefix]
        if all(f"{k}_l{n}" in e for k in ("voltage", "current") for n in (1, 2, 3)):
            if not ("import_w" in e and "export_w" in e):       # köp utan sälj räcker inte - då U x I som förut
                e.pop("import_w", None)
                e.pop("export_w", None)
            return e
    # #171: många Pulse-installationer har bara köp- och säljeffekt (ingen spänning/ström per fas) - det räcker
    for prefix in sorted(found):
        e = found[prefix]
        if "import_w" in e and "export_w" in e:
            return {k: v for k, v in e.items() if k in ("import_w", "export_w", "hour_kwh")}
    return {}


def _setting(key):
    try:
        import ew_settings
        return bool(ew_settings.get(key, False))
    except Exception:
        return False


_METER_MAX_AGE_S = 120          # styrningsbarriär: äldre än så är mätaren okänd för styrning/säkring
_METER_SLOW_MAX_AGE_S = 900     # läsning/historik: molnpollade mätare (Fox via HA) rapporterar långsammare;
                                # värdet får loggas med åldersmärkning men matar aldrig styrning/säkring
_meter_stale_warned_at = 0.0
_METER_ENTITY_KEYS = ("import_w", "export_w", "power_w",
                      "current_l1", "current_l2", "current_l3",
                      "voltage_l1", "voltage_l2", "voltage_l3",
                      "import_l1_w", "import_l2_w", "import_l3_w",
                      "export_l1_w", "export_l2_w", "export_l3_w")


def _state_age_s(eid, now=None):
    s = _states_cache.get(eid) or {}
    stamp = s.get("last_reported") or s.get("last_updated")
    if not stamp:
        return None
    try:
        from datetime import datetime
        ts = datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).timestamp()
    except (ValueError, OverflowError, OSError):
        return None
    return max(0.0, (time.time() if now is None else now) - ts)


def _entity_device_ids():
    """entity_id -> HA device_id, cachad av entity_follow (timvis registerläsning)."""
    try:
        import ew_settings
        m = ew_settings.get("entity_device_ids")
        return m if isinstance(m, dict) else {}
    except Exception:
        return {}


def _same_meter(a, b, device_ids=None):
    """Samma fysiska mätare? Device-register vinner; annars namnprefix-heuristik
    (från larsfrisk/energywizard lokal 12.3, AGPL-3.0). Kända olika device_id
    ursäktar aldrig, även om namnen delar prefix."""
    if not a or not b or a == b:
        return False
    device_ids = _entity_device_ids() if device_ids is None else device_ids
    da, db = device_ids.get(a), device_ids.get(b)
    if da and db:
        return da == db
    if "." not in a or "." not in b or a.split(".", 1)[0] != b.split(".", 1)[0]:
        return False
    oa, ob = a.split(".", 1)[1], b.split(".", 1)[1]
    common = 0
    for ca, cb in zip(oa, ob):
        if ca != cb:
            break
        common += 1
    # Prefixet räknas till sista ordgränsen i det gemensamma och ska
    # täcka en rejäl del av det kortare namnet, annars kan två olika
    # mätare ursäkta varandra.
    boundary = oa.rfind("_", 0, common)
    return boundary >= 6 and boundary >= 0.4 * min(len(oa), len(ob))


def _meter_alive_sibling(eid, now, max_age=_METER_MAX_AGE_S):
    """Färsk syskonentitet från samma mätare bevisar att mätaren lever:
    HA uppdaterar inte tidsstämpeln när värdet står still (säljeffekt
    0 W hela natten är oförändrat, inte fruset)."""
    device_ids = _entity_device_ids()
    for other, s in _states_cache.items():
        if other == eid or not isinstance(s, dict):
            continue
        if str(s.get("state", "")).lower() in ("unavailable", "unknown", ""):
            continue
        age = _state_age_s(other, now)
        if age is not None and age <= max_age and _same_meter(eid, other, device_ids):
            return other
    return None


def _net_bearing_keys(e):
    """Entiteterna den valda nettogrenen faktiskt räknar på. Hjälpentiteter
    (fasström/spänning vid köp/sälj-grenen) får inte döda nettot."""
    if e.get("import_w") and e.get("export_w"):
        return ("import_w", "export_w")
    phase = tuple(k for k in _METER_ENTITY_KEYS
                  if k.startswith(("import_l", "export_l")) and e.get(k))
    if phase and not e.get("power_w") and not e.get("import_w"):
        return phase
    if all(e.get(k) for k in ("voltage_l1", "voltage_l2", "voltage_l3",
                              "current_l1", "current_l2", "current_l3")) \
            and not e.get("power_w"):
        return ("voltage_l1", "voltage_l2", "voltage_l3",
                "current_l1", "current_l2", "current_l3")
    if e.get("power_w"):
        return ("power_w",)
    if e.get("import_w"):
        return ("import_w",)
    return _METER_ENTITY_KEYS


def _meter_stale_entity(e, max_age=_METER_MAX_AGE_S):
    """Första netto-bärande mätarentiteten som bevisligen är frusen, annars None.

    En frusen elmätare (HA svarar, värdet står still) såg förut färsk ut för
    säkringsskyddet. Men oförändrat värde är inte fruset: HA stämplar bara
    om vid ändring, så säljeffekt 0 W hela natten såg gammal ut och
    batteriet släpptes från planen (#1192, från larsfrisk/energywizard
    lokal 12.3, AGPL-3.0). En gammal entitet ursäktas därför bara om en
    färsk syskonentitet från samma mätare bevisar att den lever; står
    hela mätaren still gäller spärren som förut. Saknas tidsstämpel
    blockeras ingenting."""
    now = time.time()
    for k in _net_bearing_keys(e):
        eid = e.get(k)
        if not eid:
            continue
        age = _state_age_s(eid, now)
        if age is not None and age > max_age \
                and _meter_alive_sibling(eid, now, max_age) is None:
            return eid, age
    return None


def _aux_stale(eid):
    """Hjälpentitet bevisligen gammal utan levande syskon: värdet är okänt,
    men nettot (från andra entiteter) står kvar."""
    if not eid:
        return False
    now = time.time()
    age = _state_age_s(eid, now)
    return age is not None and age > _METER_MAX_AGE_S \
        and _meter_alive_sibling(eid, now) is None


def entity_age_s(entity_id):
    """Sekunder sedan entiteten senast rapporterade, eller None utan tidsstämpel."""
    return _state_age_s(entity_id)


def read_power_meter(for_control=True):
    """{'net_power_w': W (+ köper, - säljer), 'l1_a'/'l2_a'/'l3_a': A eller None,
    'meter_age_s': ålder på äldsta nettoentiteten eller None, 'meter_slow': True när
    värdet bara duger för läsning/historik} - None om mätaren
    inte är konfigurerad eller inte svarar. Utan power_meter: i configen letas en Tibber Pulse
    upp automatiskt (en gång), så befintliga installationer fortsätter fungera.
    Configured active phase pairs also return signed l1_w/l2_w/l3_w (None if unavailable).
    Phase currents are signed at this boundary (+ import, - export), see
    meter_frame.sign_currents: RMS-only meters otherwise look like they
    import while exporting."""
    global _meter_stale_warned_at
    e = POWER_METER
    if e.get('frame_timestamp'):
        import meter_frame
        return meter_frame.read(e, _states_cache, time.time())
    if not e:
        if not _states_cache:
            update_states()
        auto = detect_tibber_pulse(_states_cache.keys())
        if not auto:
            return None
        POWER_METER.update(auto)
        how = (f"köp {auto['import_w']}, sälj {auto['export_w']}" if auto.get("import_w") else
               "spänning × ström - kan inte se försäljning; välj elmätarens köp- och säljeffekt i installationen")
        print(f"🔌 Elmätare: ingen power_meter i house_config.yaml - hittade en Tibber Pulse automatiskt ({how}).")
        e = POWER_METER
    if e.get("voltage_l1") and not e.get("import_w") and not e.get("power_w") and _states_cache:
        # Befintlig config med bara spänning/ström (Anton): samma Pulse har
        # verklig köp-/säljeffekt i HA. U x I är skenbar effekt (~5 % hög
        # hos Anton, PF 95 %) och ser aldrig export - en av tre
        # effekttotaler som inte stämde. Bara samma mätare (samma
        # spänningsentitet) får uppgraderas, aldrig en gissad annan.
        auto = detect_tibber_pulse(_states_cache.keys())
        if auto.get("import_w") and auto.get("export_w") and auto.get("voltage_l1") == e.get("voltage_l1"):
            e["import_w"], e["export_w"] = auto["import_w"], auto["export_w"]
            print(f"🔌 Elmätare: använder verklig köp-/säljeffekt ({auto['import_w']} / {auto['export_w']}) "
                  "i stället för spänning × ström.")
    max_age = _METER_MAX_AGE_S if for_control else _METER_SLOW_MAX_AGE_S
    stale = _meter_stale_entity(e, max_age)
    if stale is not None:
        if time.time() - _meter_stale_warned_at > 600:
            _meter_stale_warned_at = time.time()
            print(f"⚠️ Elmätaren är frusen: {stale[0]} har inte rapporterat på {stale[1]:.0f} s - "
                  "mätaren räknas som okänd tills den svarar igen.")
        return None
    try:
        # Gammal hjälpfasström utan levande syskon är okänd fas (None),
        # inte ett fryst värde säkringsskyddet litar på - men nettot
        # från köp/sälj-grenen dödas inte av den (#1192).
        cur = [reading.current_a(_get_numeric_state(e[k]), f"elmätarens fasström {k}")
               if e.get(k) and not _aux_stale(e[k]) else None
               for k in ("current_l1", "current_l2", "current_l3")]
        phase_power = {}
        for ph in (1, 2, 3):
            imp_key, exp_key = f"import_l{ph}_w", f"export_l{ph}_w"
            if e.get(imp_key) or e.get(exp_key):
                imp = reading.power_w(get_power_w(e[imp_key]), f"elmätarens köpeffekt fas {ph}", lo=0.0) \
                    if e.get(imp_key) else None
                exp = reading.power_w(get_power_w(e[exp_key]), f"elmätarens säljeffekt fas {ph}", lo=0.0) \
                    if e.get(exp_key) else None
                # Missing/unavailable measurements must not become zero power.
                # Stale phase pair without a living sibling is unknown, not frozen.
                if _aux_stale(e.get(imp_key)) or _aux_stale(e.get(exp_key)):
                    imp = exp = None
                phase_power[f"l{ph}_w"] = imp - exp if imp is not None and exp is not None else None
        if e.get("import_w") and e.get("export_w"):
            # Verklig köp- och säljeffekt går före U x I: fasströmmen (t.ex. Tibber Pulse) saknar ofta tecken, så
            # export syns inte, och U x I är skenbar effekt (issue #114).
            # Båda är konfigurerade, så båda krävs (#800): saknas den ena är nettot okänt -
            # förut räknades den saknade som 0, vilket hittade på import eller export.
            imp = reading.power_w(get_power_w(e["import_w"]), "elmätarens köpeffekt", lo=0.0)
            exp = reading.power_w(get_power_w(e["export_w"]), "elmätarens säljeffekt", lo=0.0)
            if imp is None or exp is None:
                return None
            net = imp - exp
        elif not e.get("power_w") and not e.get("import_w") and phase_power:
            if len(phase_power) != 3 or any(v is None for v in phase_power.values()):
                return None
            net = sum(phase_power.values())
        elif all(e.get(k) for k in ("voltage_l1", "voltage_l2", "voltage_l3", "current_l1", "current_l2", "current_l3")):
            volt = [reading.plausible(_get_numeric_state(e[k]), name=f"elmätarens fasspänning {k}",
                                       lo=0.0, hi=500.0, unit="V") for k in ("voltage_l1", "voltage_l2", "voltage_l3")]
            if None in volt or None in cur:
                return None
            net = sum(v * i for v, i in zip(volt, cur))          # P = U × I, negativ ström = export
        elif e.get("power_w"):
            net = reading.power_w(get_power_w(e["power_w"]), "elmätarens nettoeffekt")
            if net is None:
                return None
            if str(e.get("power_w_invert", "")).lower() in ("1", "true", "yes", "ja"):
                net = -net
            elif "power_w_invert" not in e and _setting("grid_power_invert"):     # valet i webben (#171)
                net = -net
        elif e.get("import_w"):
            # Bara köpeffekt konfigurerad: export finns inte i installationen, så den är
            # verkligen 0 - till skillnad från fallet ovan där båda är konfigurerade (#800).
            imp = reading.power_w(get_power_w(e["import_w"]), "elmätarens köpeffekt", lo=0.0)
            if imp is None:
                return None
            net = imp
        else:
            return None
        net = reading.power_w(net, "elmätarens nettoeffekt")
        if net is None:
            return None
        ages = [_state_age_s(e[k]) for k in _net_bearing_keys(e) if e.get(k)]
        ages = [a for a in ages if a is not None]
        age = max(ages) if ages else None
        slow = age is not None and age > _METER_MAX_AGE_S
        if slow:
            # Långsam mätare: nettot duger för historik, fasströmmar aldrig för säkring.
            cur = [None, None, None]
            phase_power = {k: None for k in phase_power}
        else:
            import meter_frame
            cur = meter_frame.sign_currents(
                cur, [phase_power.get(f"l{i}_w") for i in (1, 2, 3)], net)
        return {"net_power_w": net, "l1_a": cur[0], "l2_a": cur[1], "l3_a": cur[2],
                "meter_age_s": age, "meter_slow": slow, **phase_power}
    except Exception as ex:
        _fail(f"Fel vid läsning av elmätaren: {ex}", ex)
        return None


def read_hour_kwh():
    """Förbrukad energi denna timme från mätarens egen sensor, None om den inte är konfigurerad."""
    k = POWER_METER.get("hour_kwh")
    if not k:
        return None
    # Negativ eller absurd timenergi är en trasig givare, inte 0 kWh: None låter
    # effektvakten falla tillbaka på integrerad nettoeffekt i stället (#800).
    return reading.plausible(_get_numeric_state(k), name="elmätarens timenergi",
                              lo=0.0, hi=500.0, unit="kWh")


read_tibber_data = read_power_meter      # gammalt namn, kvar för bakåtkompatibilitet


def read_solaredge(entities=None):
    """Vidarekoppling: koden bor i drivers/ha_solaredge.py (steg 5b)."""
    from drivers import ha_solaredge
    return ha_solaredge.read(entities)

def read_gecko(entities=None):
    """Vidarekoppling: koden bor i drivers/ha_gecko.py (steg 5b)."""
    from drivers import ha_gecko
    return ha_gecko.read(entities)

def all_entity_names():
    """{entity_id: friendly_name} för alla entiteter i HA:s tillståndscache (hämtar den om den är tom)."""
    if not _states_cache:
        update_states()
    return {eid: str((s.get("attributes") or {}).get("friendly_name") or "") for eid, s in _states_cache.items()}


def read_spa_power(entities=None):
    """Vidarekoppling: koden bor i drivers/ha_gecko.py (steg 5b)."""
    from drivers import ha_gecko
    return ha_gecko.read_power(entities)

def read_spa_activities(entities=None):
    """Vidarekoppling: koden bor i drivers/ha_gecko.py (steg 5b)."""
    from drivers import ha_gecko
    return ha_gecko.read_activities(entities)

def set_gecko_economy(enable: bool, entity: str | None = None):
    """Vidarekoppling: koden bor i drivers/ha_gecko.py (steg 5b)."""
    from drivers import ha_gecko
    return ha_gecko.set_economy(enable, entity)

def set_gecko_target(temp: float, entity: str | None = None):
    """Vidarekoppling: koden bor i drivers/ha_gecko.py (steg 5b)."""
    from drivers import ha_gecko
    return ha_gecko.set_target(temp, entity)

def _charger_shadow_blocked(what: str, detail: str) -> bool:
    """#981: ärlig skugglägeslogg för laddboxkommandon som aldrig skickades.
    Drivrutinen (vendored) loggar annars 'skickade' trots FakeResponse."""
    import shadow
    if not shadow.active():
        return False
    shadow.record(what, detail)
    print(f"🕶️ Easee: skuggläge, {what} ({detail}) skickades INTE")
    return True

def set_ev_dynamic_limit(charger_id: str, ampere: int, reason: str = None):
    """Vidarekoppling: koden bor i drivers/ha_easee.py (steg 5b)."""
    if _charger_shadow_blocked("dynamisk gräns", f"{charger_id} {ampere} A"):
        return False
    from drivers import ha_easee
    return ha_easee.set_dynamic_limit(charger_id, ampere, reason)

def set_easee_phases(charger_id: str, phases: int):
    """Vidarekoppling: koden bor i drivers/ha_easee.py (steg 5b)."""
    if _charger_shadow_blocked("fasläge", f"{charger_id} {phases}-fas"):
        return False
    from drivers import ha_easee
    return ha_easee.set_phases(charger_id, phases)

def turn_on_charger(charger_id: str, entity_id: str | None = None):
    """Vidarekoppling: koden bor i drivers/ha_easee.py (steg 5b)."""
    if _charger_shadow_blocked("turn_on", str(charger_id)):
        return False
    from drivers import ha_easee
    return ha_easee.turn_on(charger_id, entity_id)

def turn_off_charger(charger_id: str, entity_id: str | None = None):
    """Vidarekoppling: koden bor i drivers/ha_easee.py (steg 5b)."""
    if _charger_shadow_blocked("turn_off", str(charger_id)):
        return False
    from drivers import ha_easee
    return ha_easee.turn_off(charger_id, entity_id)

def get_solaredge_limit(entity: str | None = None):
    """Vidarekoppling: koden bor i drivers/ha_solaredge.py (steg 5b)."""
    from drivers import ha_solaredge
    return ha_solaredge.get_limit(entity)

def set_solaredge_limit(limit: int, entity: str | None = None):
    """Vidarekoppling: koden bor i drivers/ha_solaredge.py (steg 5b)."""
    from drivers import ha_solaredge
    return ha_solaredge.set_limit(limit, entity)

def press_button(entity_id: str, timeout: float = 5):
    """Trycker på en knapp i HA (t.ex. button.tesla_model_y_wake_up). Returnerar True om anropet gick igenom."""
    if not _shadow_active() and _entity_offline(entity_id):
        if entity_id not in _offline_episode:
            _offline_episode.add(entity_id)
            _receipt("button/press", "skipped_offline")
            print(f"⚠️ {entity_id} trycktes inte: entiteten är offline (unavailable i HA)")
        return False
    try:
        r = requests.post(f"{_BASE}/services/button/press", headers=_HEADERS,
                          json={"entity_id": entity_id}, timeout=timeout, verify=_VERIFY)
        r.raise_for_status()
        return True
    except requests.exceptions.ReadTimeout:
        # Knappen är tryckt; HA svarar först när tillverkarens moln svarat (Nissan tar ofta 10-30 s). Normalt - ingen
        # varning (2026-11-06: en ⚠️ var 30:e minut för Leafens uppdateringsknapp).
        print(f"ℹ️ {entity_id}: tryckt, svaret från bilens moln dröjer")
        return False
    except requests.HTTPError as e:
        status = getattr(getattr(e, "response", None), "status_code", None)
        if status in (500, 502, 503, 504):
            # #866: molnintegrationer (t.ex. NissanConnect) kan kasta 500/502/503/504 i HA vid molnhicka
            print(f"⚠️ {entity_id}: HA/molnintegration svarade med HTTP {status} (tillfälligt)")
            return False
        _fail(f"Kunde inte trycka på {entity_id}: {e}", e)
        return False
    except Exception as e:
        _fail(f"Kunde inte trycka på {entity_id}: {e}", e)
        return False

from drivers.ha_car import CLIMATE_TIMEOUT_S as CAR_CLIMATE_TIMEOUT_S


def refresh_entity(entity_id: str, button: str | None = None) -> bool:
    """Vidarekoppling: koden bor i drivers/ha_car.py (steg 5b)."""
    from drivers import ha_car
    return ha_car.refresh_entity(entity_id, button)


def _climate_now(entity_id: str):
    """Entitetens läge direkt från HA (inte ur cachen)."""
    try:
        r = requests.get(f"{_BASE}/states/{entity_id}", headers=_HEADERS, verify=_VERIFY, timeout=10)
        r.raise_for_status()
        return r.json().get("state")
    except Exception:
        return None


def set_car_climate(entity_id: str, hvac_mode: str, temperature: float = None):
    """Vidarekoppling: koden bor i drivers/ha_car.py (steg 5b)."""
    from drivers import ha_car
    return ha_car.set_climate(entity_id, hvac_mode, temperature)


def turn_on_lights(entity_ids: list):
    """Tänder en lista med lampor i Home Assistant."""
    if not entity_ids: return False
    try:
        r = requests.post(
            f"{_BASE}/services/light/turn_on",
            headers=_HEADERS,
            json={"entity_id": entity_ids},
            timeout=5,
            verify=_VERIFY,
        )
        r.raise_for_status()
        print(f"💡 Tände lampor: {', '.join(entity_ids)}")
        return True
    except Exception as e:
        _fail(f"Fel vid tändning av lampor i HA: {e}", e)
        return False

def toggle_spa_plug(turn_on: bool, entity: str | None = None):
    """Vidarekoppling: koden bor i drivers/ha_gecko.py (steg 5b)."""
    from drivers import ha_gecko
    return ha_gecko.toggle_plug(turn_on, entity)


def set_climate_temperature(entity_id: str, target_c: float) -> bool:
    """Genuint generisk climate.set_temperature på en valfri entitet - samma
    HA-tjänst set_car_climate() redan använder, men utan bilspecifik loggning/
    hvac_mode-växling. Återanvänds av generiska drivrutiner (t.ex. värmepump).
    #866: går via _call_service() för omprövning vid tillfällig HA-timeout/502-504.
    Läs före skriv som set_number: står börvärdet redan rätt (samma
    tolerans som återläsningen, enheten rundar till 0,5 °C) kvitteras det
    utan POST - samma värde skrivs inte om varje varv."""
    if _already(entity_id, target_c, field="temperature", tol=0.51):
        if not _shadow_active():
            _guard_success(entity_id, "climate/set_temperature",
                           {"entity_id": entity_id, "temperature": target_c})
        return True
    return _call_service(entity_id, "climate/set_temperature",
                         {"entity_id": entity_id, "temperature": target_c})


def set_climate_hvac_mode(entity_id: str, mode: str) -> bool:
    """climate.set_hvac_mode (#926): luft-luft/Nobö som står i off/cool värmer
    inte av ett börvärde ensamt. Bara heat används av elvärmen."""
    if mode not in ("heat", "off", "cool", "dry", "fan_only", "heat_cool", "auto"):
        return False
    return _call_service(entity_id, "climate/set_hvac_mode",
                         {"entity_id": entity_id, "hvac_mode": mode})


def set_switch(entity_id: str, turn_on: bool) -> bool:
    """Genuint generisk switch.turn_on/turn_off på en valfri entitet - samma HA-anrop
    som toggle_spa_plug/turn_on_charger redan gör var för sig mot
    hårdkodade entiteter, men återanvändbar av GENERISKA drivrutiner (laddare m.fl.)
    som får sin entitet från husets config istället.
    #866: går via _call_service() för omprövning vid tillfällig HA-timeout/502-504."""
    service = "turn_on" if turn_on else "turn_off"
    return _call_service(entity_id, f"switch/{service}", {"entity_id": entity_id})


def get_attribute(entity_id: str, attribute: str):
    """Ett attribut från senast hämtade states (t.ex. en number-entitets 'max'). None om det saknas."""
    if not entity_id:
        return None
    if not _states_cache and _ha_probe_due():
        update_states()
    s = _states_cache.get(entity_id)
    return (s.get("attributes") or {}).get(attribute) if s else None


def call_service(domain: str, service: str, data: dict) -> bool:
    """Genuint generiskt tjänsteanrop (POST /api/services/<domain>/<service>) för drivrutiner som
    styrs via en integrations egna tjänster istället för en entitet - t.ex. huawei_solar:s
    exportgräns eller HA:s inbyggda modbus.write_register.
    #866: går via _call_service() för omprövning vid tillfällig HA-timeout/502-504."""
    target = str((data or {}).get("entity_id") or domain)
    return _call_service(target, f"{domain}/{service}", data)


def _already(entity_id: str, want, force: bool = False, field: str = "state",
             tol: float | None = None) -> bool:
    """Läs före skriv (#194): står entiteten redan på värdet skrivs det inte igen. Många växelriktare och batterier
    sparar number/select-värden i flashminne som tål ett begränsat antal skrivningar.
    field="temperature" läser attributet i stället för state (climate-börvärde);
    tol sätter den numeriska toleransen (standard: numbers snäva)."""
    if not force and (not _ha_probe_due() or _read_blocked(entity_id)):
        return False   # HA/integrationen svarade nyss inte: läs-backoff, ingen timeout-spam varje varv
    # force = återläsning efter timeout (_landed): kvittot på om
    # kommandot gick igenom får aldrig blockeras av läs-backoffen.
    try:
        r = requests.get(f"{_BASE}/states/{entity_id}", headers=_HEADERS, timeout=5, verify=_VERIFY)
        if r.status_code != 200:
            _note_read_failure(entity_id)
            return False
        _note_read_success(entity_id)
        data = r.json()
        if isinstance(data, dict) and data.get("entity_id"):
            # Attributen (options/min/max/min_temp) följer med svaret - spara dem
            # så att _invalid_for_entity kan validera även när bulk-cachen är tom
            # (rensad efter ett HA-avbrott). Annars skickades t.ex. select "Low"
            # ovaliderat och HA svarade 400 (telemetri 16-17 dec 2026).
            _states_cache[entity_id] = data
        if str(data.get("state") or "").lower() in ("unavailable", "unknown", ""):
            return False   # offline: gamla attribut är inget kvitto
        cur = data.get("state") if field == "state" \
            else (data.get("attributes") or {}).get(field)
        if isinstance(want, (int, float)) and not isinstance(want, bool):
            c = float(cur)
            return abs(c - float(want)) <= (tol if tol is not None
                                            else max(0.01, abs(float(want)) * 0.005))
        # Skiftläge ensamt är samma läge ("low" på entiteten, "Low" begärt -
        # Balboa 16-17 dec 2026): annars skrivs samma värde om i onödan.
        return str(cur).casefold() == str(want).casefold()
    except Exception:
        _note_read_failure(entity_id)
        return False


_SERVICE_TIMEOUT_S = (5, 15)   # (connect, read): molnskrivningar kan ta över 10 s (#568), men en
                               # hängande integration (Antons Balboa-box offline 16-23 dec 2026)
                               # ska inte blockera huvudloopen 2x20 s per cykel - en omgång,
                               # sedan backoff (nedan) i stället för omedelbar omprövning.


def _shadow_active() -> bool:
    try:
        import shadow
        return shadow.active()
    except Exception:
        return False


def _expected_readback(entity_id: str, service: str, payload: dict):
    """(fält, förväntat värde) som ska läsas tillbaka på entiteten, eller
    None när tjänsten inte har ett värde att läsa tillbaka (generiska
    integrationstjänster, knappar). Då kan kommandot aldrig kallas
    bekräftat - det är skickat, inte lyckat (planner-lärdom 2)."""
    if not isinstance(payload, dict) or not isinstance(entity_id, str) \
            or "." not in entity_id:
        return None
    if service == "number/set_value" and "value" in payload:
        return ("state", payload["value"])
    if service == "select/select_option" and "option" in payload:
        return ("state", payload["option"])
    if service in ("climate/set_temperature", "water_heater/set_temperature") \
            and "temperature" in payload:
        return ("temperature", payload["temperature"])
    if service == "climate/set_hvac_mode" and "hvac_mode" in payload:
        return ("state", payload["hvac_mode"])
    if service == "water_heater/set_operation_mode" and "operation_mode" in payload:
        return ("operation_mode", payload["operation_mode"])
    domain, _, action = service.partition("/")
    if domain in ("switch", "light", "input_boolean") and action in ("turn_on", "turn_off"):
        return ("state", "on" if action == "turn_on" else "off")
    return None


# Återläsningens pauser mellan läsningarna. Börvärden (number/climate/
# water_heater) läses vid 0/2/5/10 s: långsamma integrationer (molnpumpar,
# spa) hinner ofta inte uppdatera attributet på 2 s, och ett för tidigt
# "stämmer inte" gav falska fel + guard-stopp fast kommandot landat.
# Bara läsningar förlängs - kommandot skickas aldrig om här. Övriga
# tjänster behåller 0/2 s. Injicerbart (delays/sleep) så tester inte sover.
_READBACK_DELAYS_S = {"number/set_value": (2, 3, 5),
                      "climate/set_temperature": (2, 3, 5),
                      "water_heater/set_temperature": (2, 3, 5)}
_READBACK_DEFAULT_DELAYS_S = (2,)


def _readback_matches(entity_id: str, service: str, payload: dict,
                      delays=None, sleep=None):
    """True: återläst värde stämmer. False: det stämmer inte (eller går
    inte att läsa). None: tjänsten har inget återläsbart värde."""
    expected = _expected_readback(entity_id, service, payload)
    if expected is None:
        return None
    field, want = expected
    if delays is None:
        delays = _READBACK_DELAYS_S.get(service, _READBACK_DEFAULT_DELAYS_S)
    if sleep is None:
        sleep = time.sleep
    for attempt in range(len(delays) + 1):
        try:
            r = requests.get(f"{_BASE}/states/{entity_id}", headers=_HEADERS,
                             timeout=5, verify=_VERIFY)
            if r.status_code == 200:
                data = r.json()
                if isinstance(data, dict) and data.get("entity_id"):
                    _states_cache[entity_id] = data
                if str(data.get("state") or "").lower() in ("unavailable", "unknown", ""):
                    cur = None   # offline: gamla attribut bekräftar ingenting
                else:
                    cur = data.get("state") if field == "state" \
                        else (data.get("attributes") or {}).get(field)
                if isinstance(want, (int, float)) and not isinstance(want, bool) \
                        or (isinstance(want, str) and field == "state"
                            and service == "number/set_value"):
                    try:
                        # Temperatursteg rundas av enheten (0,5 °C); number
                        # behåller den gamla snäva toleransen (_already).
                        tol = 0.51 if field == "temperature" \
                            else max(0.01, abs(float(want)) * 0.005)
                        if abs(float(cur) - float(want)) <= tol:
                            return True
                    except (TypeError, ValueError):
                        pass
                elif cur is not None and str(cur) == str(want):
                    return True
        except Exception:
            _note_read_failure(entity_id)
        if attempt < len(delays):
            sleep(delays[attempt])   # nästa läsning enligt schemat ovan
    return False


def _landed(entity_id: str, payload: dict) -> bool:
    """Står entiteten nu på det vi bad om? (efter en read-timeout på själva skrivningen)"""
    try:
        time.sleep(3)
        if "value" in payload:
            return _already(entity_id, float(payload["value"]), force=True)
        if "option" in payload:
            return _already(entity_id, payload["option"], force=True)
        if "temperature" in payload:
            _already(entity_id, "\0", force=True)   # hämtar färsk state+attribut till cachen
            cur = ((_states_cache.get(entity_id) or {}).get("attributes") or {}).get("temperature")
            return cur is not None and abs(float(cur) - float(payload["temperature"])) <= 0.11
        # Övriga återläsbara tjänster (climate hvac-mode, water_heater
        # operation-mode) prövas likadant; tjänsten härleds ur payloaden
        # bara för dessa kända former. Temperatur ovan behåller den
        # snäva toleransen från Anton-fixen.
        for service in ("climate/set_hvac_mode",
                        "water_heater/set_operation_mode"):
            if _expected_readback(entity_id, service, payload) is not None:
                return _readback_matches(entity_id, service, payload) is True
    except (TypeError, ValueError):
        pass
    return False


def _guard_failure(entity_id, service, payload, kind, detail=""):
    """Räkna felet; varningen skrivs bara när stoppet slår till (sist)."""
    warning = command_guard.GUARD.record_failure(
        entity_id, service, payload, kind, detail)
    if warning:
        print(warning)
    return warning


def _guard_success(entity_id, service, payload):
    recovered = command_guard.GUARD.record_success(entity_id, service, payload)
    if recovered:
        print(recovered)
    _read_backoff.pop(str(entity_id), None)
    _note_episode_recovery(entity=str(entity_id))


def _receipt(service: str, outcome: str) -> None:
    """Kommandokvitto (funnel.py): bara kommandotyp + utfall, aldrig entiteten.
    I skuggläget skickas ingenting på riktigt (FakeResponse), så inget kvitto —
    annars skulle första-kommandot-steget nås utan att huset styrts."""
    try:
        import shadow
        if shadow.active():
            return
        import funnel
        funnel.record_command(service, outcome)
    except Exception:
        pass


# --- Avstå + backa av när entiteten är offline / kommandot hänger ---
# Antons Balboa-spa 16-23 dec 2026: spa-boxen tappade nätet periodvis, HA:s
# select_option hängde till timeout och motorn skickade om var 15:e minut -
# 170 timeouts i funnel, huvudloopen blockerad upp till 42 s per försök.
# Reglerna här gäller ALLA HA-kommandon genom _call_service, inte bara spa:
#  * entitet unavailable/unknown -> inget anrop alls, ärlig statusrad och
#    funnel-kvittot "skipped_offline" en gång per offline-episod;
#  * timeout/avvisat -> växande paus 15/30/60 min för samma entitet+tjänst,
#    sedan ett nytt prov; lyckat anrop (eller entiteten tillbaka) nollställer.
# I skuggläget gäller inget av detta: där ska det tänkta kommandot registreras
# precis som förut, och inget skickas på riktigt ändå.
_CMD_BACKOFF_S = (900, 1800, 3600)
_cmd_backoff: dict = {}        # (entity_id, service) -> {"until": ts, "fails": n}
_offline_episode: set = set()  # entity_id som redan fått statusrad + kvitto den här episoden
_offline_checked_at: dict = {} # entity_id -> ts för senaste färska offline-bekräftelse


def _shadow_active() -> bool:
    try:
        import shadow
        return bool(shadow.active())
    except Exception:
        return False


def _entity_offline(entity_id: str) -> bool:
    """True bara när HA själv säger unavailable/unknown. Källan är cachen:
    motorn hämtar alla states (update_states) före kommandona varje cykel,
    och läs-före-skriv (_already/_ensure_entity_cached) hämtar just den här
    entiteten för number/select/climate - så även första installationen och
    rensad cache täcks där. Saknas entiteten helt i cachen vet vi ingenting
    och anropet går som förut (timeout+backoff skyddar); vi gör ingen extra
    GET då - den hängde tester och processer utan bulk-cache. Säger cachen
    offline bekräftas det färskt (högst 1/min) så återupptagandet sker
    direkt när enheten är tillbaka, inte vid nästa bulk-hämtning."""
    if not entity_id or "." not in str(entity_id):
        return False
    cached = _states_cache.get(entity_id)
    if cached is None:
        return False
    state = str(cached.get("state") or "").lower()
    if state not in ("unavailable", "unknown", ""):
        _offline_episode.discard(entity_id)
        return False
    now = time.time()
    # Färsk bekräftelse högst 1/min först, sedan växande (läs-backoff):
    # bulk-cachen varje varv visar ändå direkt när entiteten är tillbaka.
    # Bekräftelseprovet är själva återupptagandet och throttlas redan
    # till 1/min; läs-backoffen får inte blockera det, annars märks
    # aldrig att entiteten är tillbaka (Anton-testet).
    if now - _offline_checked_at.get(entity_id, 0) < 60:
        return state in ("unavailable", "unknown")
    if not _ha_probe_due():
        return state in ("unavailable", "unknown")
    _offline_checked_at[entity_id] = now
    try:
        r = requests.get(f"{_BASE}/states/{entity_id}", headers=_HEADERS, timeout=5, verify=_VERIFY)
        if r.status_code != 200:
            return False   # okänd entitet: låt HA svara på anropet som förut
        data = r.json()
        if isinstance(data, dict) and data.get("entity_id"):
            _states_cache[entity_id] = data
            state = str(data.get("state") or "").lower()
    except Exception:
        _note_read_failure(entity_id)
        return state in ("unavailable", "unknown")
    if state in ("unavailable", "unknown"):
        _note_read_failure(entity_id)   # fortfarande offline: nästa färska prov senare
        return True
    _note_read_success(entity_id)
    _offline_episode.discard(entity_id)
    return False


def _note_cmd_failure(entity_id: str, service: str) -> int:
    """Registrera ett misslyckat kommando och sätt växande paus. Ger pausen i sekunder."""
    key = (entity_id, service)
    fails = int((_cmd_backoff.get(key) or {}).get("fails") or 0) + 1
    pause = _CMD_BACKOFF_S[min(fails - 1, len(_CMD_BACKOFF_S) - 1)]
    _cmd_backoff[key] = {"until": time.time() + pause, "fails": fails}
    return pause


def _note_cmd_success(entity_id: str, service: str) -> None:
    _cmd_backoff.pop((entity_id, service), None)
    _offline_episode.discard(entity_id)
    _read_backoff.pop(str(entity_id), None)
    _note_episode_recovery(entity=str(entity_id))


def _ha_recently_down() -> bool:
    """HA har misslyckats minst 3 läsningar i rad och senaste felet är
    färskt (<60 s): skicka inga kommandon alls. Emils hus 2026-12-24:
    SolarEdge-limit och spa-plug skickades om mot en HA som inte
    svarade och gav hundratals ConnectionError i telemetrin, trots
    backoff per entitet. update_states fortsätter proba varje cykel,
    så återupptagandet sker direkt när HA svarar igen."""
    return (_ha_fail.get("n", 0) >= 3
            and (time.time() - _ha_fail.get("at", 0) < 60 or not _ha_probe_due()))


def _ha_down_gate(service: str) -> bool:
    """True = avstå. Kvitto skipped_offline en gång per HA-nere-episod."""
    if not _ha_recently_down():
        _offline_episode.discard("__ha__")
        return False
    if "__ha__" not in _offline_episode:
        _offline_episode.add("__ha__")
        _receipt(service, "skipped_offline")
        print("⚠️ Home Assistant svarar inte - kommandon skickas inte "
              "förrän HA svarar igen")
    return True


def _call_service(entity_id: str, service: str, payload: dict, *, retry: bool = True) -> bool:
    """POST /services/<service>. Omprövning bara vid snabba, tillfälliga avbrott
    (502/503/504 från Supervisor-proxyn, anslutningsfel innan HA svarat - #486/#866).
    Read-timeout omprövas INTE direkt: HA har tagit emot anropet och integrationen
    hänger (offline enhet/moln), en omprövning fördubblar bara blockeringen av
    huvudloopen. I stället återläses värdet (_landed) och nästa prov sker efter
    backoff-pausen. Riktiga fel (401/404/...) är ❌ utan omprövning, som förut.
    Offline entitet (unavailable/unknown) anropas inte alls (Antons Balboa).

    Kommandokvitto (planner-lärdom 2): bara ett värde som lästs tillbaka på
    entiteten räknas som lyckat. HTTP 200 ensamt är "skickat, obekräftat"
    (unverified). Upprepade fel på samma kommando stoppas med backoff
    (command_guard + pausen 15/30/60 min) i stället för att skickas varje
    varv; varningen kommer när stoppet slår till, med orsak. Skuggläget
    skickar inget på riktigt och räknas aldrig som lyckat eller misslyckat."""
    if isinstance(payload, dict) and isinstance(payload.get("entity_id"), str):
        new_id = resolve_alias(payload["entity_id"])
        if new_id != payload["entity_id"]:
            payload = {**payload, "entity_id": new_id}
            entity_id = new_id
    payload = _correct_select_option(entity_id, service, payload)
    shadow = _shadow_active()
    if not _BASE:
        _warn_unconfigured()
        return False
    if not _shadow_active():
        if _entity_offline(entity_id):
            if entity_id not in _offline_episode:
                _offline_episode.add(entity_id)
                _receipt(service, "skipped_offline")
                print(f"⚠️ {service} på {entity_id} skickades inte: entiteten är offline "
                      f"(unavailable i HA) - försöker igen när den svarar")
            return False
        if _ha_down_gate(service):
            return False
        backoff = _cmd_backoff.get((entity_id, service)) or {}
        if retry and backoff.get("until", 0) > time.time():
            return False   # paus efter timeout/avvisat; statusraden gavs när pausen sattes
        if command_guard.GUARD.blocked(entity_id, service, payload)[0]:
            return False   # stoppad efter upprepade fel; varningen är redan given
    if _refuse_invalid(entity_id, service, payload):
        return False
    for attempt in ((1, 2) if retry else (1,)):
        try:
            r = requests.post(
                f"{_BASE}/services/{service}",
                headers=_HEADERS,
                json=payload,
                timeout=_SERVICE_TIMEOUT_S,
                verify=_VERIFY,
            )
            r.raise_for_status()
            if shadow:
                return True       # simulerat: inget kvitto, ingen guard
            _note_cmd_success(entity_id, service)   # HA svarade: offline-/timeoutpausen hävs
            readback = _readback_matches(entity_id, service, payload)
            if readback is True:
                _guard_success(entity_id, service, payload)
                _receipt(service, "confirmed")   # återläst värde stämmer
                return True
            # Skickat men inte återläst: räknas inte som lyckat. Tjänster
            # utan återläsbart värde (readback None) returnerar ändå True
            # till anroparen - anropet togs emot - men kvittot säger
            # ärligt "unverified", aldrig "confirmed".
            _receipt(service, "unverified")
            if readback is False:
                print(f"⚠️ {service} på {entity_id}: skickat men det återlästa "
                      f"värdet stämde inte - räknas inte som lyckat")
                _guard_failure(entity_id, service, payload, "unverified",
                               "återläst värde stämde inte")
                return False
            return True
        except requests.HTTPError as e:
            status = getattr(getattr(e, "response", None), "status_code", None)
            if retry and status in (502, 503, 504) and attempt == 1:
                print(f"⚠️ {service} på {entity_id}: HA svarade inte än (HTTP {status}) - försöker igen")
                time.sleep(2)
                continue
            _record_rejected(entity_id, service)
            _receipt(service, "rejected")
            if not shadow:
                # 5xx/429 är drift (HA startar om), inte fel entitet/värde:
                # det ska inte stoppa kommandot som om det vore felbyggt.
                if status is not None and 400 <= status < 500 and status != 429:
                    _guard_failure(entity_id, service, payload, "rejected",
                                   f"HTTP {status}")
            pause = _note_cmd_failure(entity_id, service) if retry and not shadow else 0
            _fail(f"Fel vid {service} på {entity_id}: {e}" + (f" (nästa försök om {pause // 60} min)" if pause else ""), e)
            return False
        except requests.RequestException as e:
            # Anslutningsfel innan HA svarat (omstart/upptagen) är snabbt och
            # tillfälligt: en omprövning. ReadTimeout är det inte - se docstring.
            if retry and attempt == 1 and isinstance(e, requests.ConnectionError) \
                    and not isinstance(e, requests.ReadTimeout):
                print(f"⚠️ {service} på {entity_id} svarade inte ({type(e).__name__}) - försöker igen")
                time.sleep(2)
                continue
            if retry and isinstance(e, (requests.ReadTimeout, requests.ConnectionError)) and _landed(entity_id, payload):
                # Integrationer som ringer ett moln (Tesla, myUplink) svarar ibland efter timeout fast kommandot gick
                # igenom (#568): står entiteten redan på värdet var det ingen tappad styrsignal.
                print(f"⚠️ {service} på {entity_id}: svaret dröjde men värdet gick igenom")
                if not shadow:
                    _guard_success(entity_id, service, payload)
                    _note_cmd_success(entity_id, service)
                _receipt(service, "confirmed")   # återläst på entiteten trots timeout
                return True
            _record_rejected(entity_id, service)
            _receipt(service, "timeout" if isinstance(e, (requests.Timeout, requests.ConnectionError)) else "rejected")
            if not shadow:
                _guard_failure(entity_id, service, payload, "timeout",
                               type(e).__name__)
            pause = _note_cmd_failure(entity_id, service) if retry and not shadow else 0
            _fail(f"Fel vid {service} på {entity_id}: {e}" + (f" (nästa försök om {pause // 60} min)" if pause else ""), e)
            return False
        except Exception as e:
            _record_rejected(entity_id, service)
            _receipt(service, "rejected")
            if not shadow:
                _guard_failure(entity_id, service, payload, "error",
                               type(e).__name__)
                if retry:
                    _note_cmd_failure(entity_id, service)
            _fail(f"Fel vid {service} på {entity_id}: {e}", e)
            return False
    return False



_VALIDATED_SERVICES = ("number/set_value", "select/select_option",
                       "climate/set_temperature", "water_heater/set_temperature")


def _ensure_entity_cached(entity_id: str, service: str) -> None:
    """Valideringen (_invalid_for_entity) läser entitetens attribut ur cachen.
    Saknas entiteten där (bulk-cachen rensad efter HA-avbrott, eller skrivning
    utan läs-före-skriv) hämtas just den entiteten en gång - annars skickas
    värdet ovaliderat och HA:s 400 blir ett ❌ i stället för en ⚠️-vägran.
    Har HA nyss inte svarat (<30 s) hämtas inget: ingen timeout-spam."""
    if service not in _VALIDATED_SERVICES or not _BASE or entity_id in _states_cache:
        return
    if not _ha_probe_due() or _read_blocked(entity_id):
        return
    try:
        r = requests.get(f"{_BASE}/states/{entity_id}", headers=_HEADERS, timeout=5, verify=_VERIFY)
        if r.status_code == 200:
            _note_read_success(entity_id)
            data = r.json()
            if isinstance(data, dict) and data.get("entity_id"):
                _states_cache[entity_id] = data
        else:
            _note_read_failure(entity_id)
    except Exception:
        _note_read_failure(entity_id)


def _correct_select_option(entity_id: str, service: str, payload: dict) -> dict:
    """Select-alternativ är skiftlägeskänsliga i HA: "Low" avvisades med 400 när
    alternativen är low/high (telemetri 16-17 dec 2026, Balboa/BWA). Finns exakt
    ett alternativ som bara skiljer i skiftläge skickas HA:s egen stavning -
    samma läge, rättat - i stället för att vägra eller få 400. Finns inget eller
    flera matchningar rörs ingenting; _invalid_for_entity vägrar då som förut."""
    if service != "select/select_option" or not isinstance(payload, dict):
        return payload
    _ensure_entity_cached(entity_id, service)
    options = ((_states_cache.get(entity_id) or {}).get("attributes") or {}).get("options")
    want = payload.get("option")
    if not isinstance(options, list) or not isinstance(want, str) or want in options:
        return payload
    matches = [o for o in options if isinstance(o, str) and o.casefold() == want.casefold()]
    if len(matches) == 1:
        return {**payload, "option": matches[0]}
    return payload


def _invalid_for_entity(entity_id: str, service: str, payload: dict) -> str | None:
    """#629: ett värde som HA ändå skulle avvisa med 400 (utanför number-entitetens min/max, eller ett
    select-alternativ som inte finns) skickas inte. Skälet sägs som ⚠️ och räknas som avvisat, så att
    systemtestet ser det, men det blir inget ❌-ärende. Värdet ändras aldrig (ingen klampning): fel
    riktning kan värma eller ladda, och HA hade inte utfört anropet ändå."""
    # Fel domän på entiteten (t.ex. switch/turn_off mot en sensor) avvisas
    # av HA varje gång - hus 0b961a51 hade 288 rejected switch_off.
    # Skicka aldrig ett kommando HA per konstruktion måste avvisa.
    _DOMAIN_SERVICES = {
        "switch/turn_on": ("switch",), "switch/turn_off": ("switch",),
        "light/turn_on": ("light",), "light/turn_off": ("light",),
        "input_boolean/turn_on": ("input_boolean",),
        "input_boolean/turn_off": ("input_boolean",),
        "number/set_value": ("number", "input_number"),
        "select/select_option": ("select", "input_select"),
        "climate/set_temperature": ("climate",),
        "climate/set_hvac_mode": ("climate",),
        "water_heater/set_temperature": ("water_heater",),
        "water_heater/set_operation_mode": ("water_heater",),
        "button/press": ("button", "input_button"),
    }
    domains = _DOMAIN_SERVICES.get(service)
    if domains and isinstance(entity_id, str) and "." in entity_id:
        if entity_id.split(".", 1)[0] not in domains:
            return (f"entiteten är en {entity_id.split('.', 1)[0]}, "
                    f"tjänsten {service} kräver {'/'.join(domains)} - "
                    "kontrollera att rätt entitet är vald")
    attrs = (_states_cache.get(entity_id) or {}).get("attributes") or {}
    if service == "number/set_value":
        try:
            value = float(payload.get("value"))
        except (TypeError, ValueError):
            return None
        for key, bad in (("min", lambda v, b: v < b), ("max", lambda v, b: v > b)):
            try:
                bound = float(attrs[key])
            except (KeyError, TypeError, ValueError):
                continue
            if bad(value, bound - 1e-9 if key == "min" else bound + 1e-9):
                return f"{value:g} ligger utanför entitetens {key} {bound:g}"
    elif service in ("climate/set_temperature", "water_heater/set_temperature"):
        # #629: Balboa-spat (2026-12-16/17) fick 10,0 när HA bara tar 26,5-40 - 42 ❌-rader.
        # Spa-drivrutinen väljer nu eco under min_temp; det här är skyddsnätet för alla termostater.
        if "temperature" not in payload:
            return None
        try:
            value = float(payload.get("temperature"))
        except (TypeError, ValueError):
            return None
        for key, bad in (("min_temp", lambda v, b: v < b - 1e-9), ("max_temp", lambda v, b: v > b + 1e-9)):
            try:
                bound = float(attrs[key])
            except (KeyError, TypeError, ValueError):
                continue
            if bad(value, bound):
                return f"{value:g} ligger utanför entitetens {key} {bound:g}"
    elif service == "select/select_option":
        options = attrs.get("options")
        if isinstance(options, list) and options and payload.get("option") not in options:
            return f"alternativet {payload.get('option')!r} finns inte ({', '.join(map(str, options[:8]))})"
    return None


_refused_until: dict = {}   # (entity_id, service, payload-signatur) -> ts


def _refuse_invalid(entity_id: str, service: str, payload: dict) -> bool:
    _ensure_entity_cached(entity_id, service)
    why = _invalid_for_entity(entity_id, service, payload)
    if not why:
        return False
    # Samma ogiltiga värde cykel efter cykel ska inte bli hundratals
    # "rejected" i funnel/logg (Antons 28 avvisade select_option): räkna och
    # logga en gång, avstå tyst i en timme. Ändrat värde = ny signatur = nytt
    # besked direkt.
    sig = repr(sorted((payload or {}).items()))
    key = (entity_id, service, sig)
    if _refused_until.get(key, 0) > time.time():
        return True
    _refused_until[key] = time.time() + 3600
    _record_rejected(entity_id, service)
    _receipt(service, "rejected")
    # Fel entitet/värde felsöks, inte upprepas: efter tröskeln stoppas
    # kommandot med backoff och varningen med orsak skrivs en gång.
    # I skuggläget skickas inget på riktigt, så inget stopp räknas där.
    if _shadow_active() or not _guard_failure(
            entity_id, service, payload, "invalid", why):
        print(f"⚠️ {service} på {entity_id} skickades inte: {why}")
    return True


def set_number(entity_id: str, value: float, force: bool = False) -> bool:
    """Genuint generisk number.set_value på en valfri entitet - samma mönster som
    set_solaredge_limit redan gör mot en hårdkodad entitet, återanvändbar av generiska
    drivrutiner (laddström, exportgräns m.fl.). force=True skriver även om värdet redan stämmer (håll-vid-liv)."""
    if not force and _already(entity_id, value):
        # Värdet lästes tillbaka på entiteten: det är kvittot, och ett
        # tidigare stopp för samma kommando hävs.
        if not _shadow_active():
            _guard_success(entity_id, "number/set_value",
                           {"entity_id": entity_id, "value": str(value)})
        return True
    return _call_service(entity_id, "number/set_value",
                         {"entity_id": entity_id, "value": str(value)})


def set_number_once(entity_id: str, value: float) -> bool:
    """Leave ambiguous writes to a caller that verifies readback and delivery."""
    return _call_service(entity_id, "number/set_value",
                         {"entity_id": entity_id, "value": str(value)}, retry=False)


def set_select(entity_id: str, option: str, force: bool = False) -> bool:
    """Genuint generisk select.select_option på en valfri entitet - de flesta
    batteriintegrationers lägesväljare (ladda/ladda ur/auto/vila) är en select-entitet,
    inte number/switch. Återanvänds av generiska drivrutiner. Läs före skriv som set_number (#194).
    Skiftläget rättas FÖRE läs-före-skriv: står entiteten redan på "low" och
    drivrutinen ber om "Low" ska ingenting skickas alls (Balboa 16-17 dec 2026)."""
    option = _correct_select_option(entity_id, "select/select_option",
                                    {"entity_id": entity_id, "option": option}).get("option", option)
    if not force and _already(entity_id, option):
        if not _shadow_active():
            _guard_success(entity_id, "select/select_option",
                           {"entity_id": entity_id, "option": option})
        return True
    return _call_service(entity_id, "select/select_option",
                         {"entity_id": entity_id, "option": option})




def read_esphome_temp(ip):
    """Försöker läsa temperaturen direkt från ESPHome:s inbyggda webbserver som fallback."""
    endpoints = ["temperature", "temperatur", "esp_tempsensor_temperature"]
    for ep in endpoints:
        try:
            r = requests.get(f"http://{ip}/sensor/{ep}", timeout=2)
            if r.status_code == 200:
                val = r.json().get("value")
                if val is not None:
                    # DS18B20:s felvärde 85 °C (och -127 vid bortfall) är inte rumstemperatur (#800).
                    v = reading.temp_c(float(val), f"ESPHome-givaren {ip}")
                    if v is not None:
                        return v
        except Exception:
            continue
    return None

# Nordpool-integrationens egna schema-defaults (config_flow.py:async_step_user) för de fält
# som INTE går att läsa tillbaka på något sätt (varken via REST-config-entries, som bara ger
# metadata - inte entry.data - eller via sensorns publika attribut). Bekräftat: HA:s
# GET /api/config/config_entries/entry exponerar medvetet aldrig entry.data (integrationer
# kan ha tokens där), och nordpool saknar diagnostics.py som annars brukar erbjuda en
# säker väg till den sortens config-innehåll.
_NORDPOOL_DEFAULT_PRECISION = 3
_NORDPOOL_DEFAULT_LOW_PRICE_CUTOFF = 1.0
_NORDPOOL_DEFAULT_ADDITIONAL_COSTS = "{{0.0|float}}"
_NORDPOOL_DEFAULT_PRICE_TYPE = "kWh"


def _nordpool_entry_id() -> str | None:
    """Live-läsning av entry_id mot HA - vi speglar aldrig det här i vår egen databas."""
    try:
        r = requests.get(f"{_BASE}/config/config_entries/entry", params={"domain": "nordpool"},
                          headers=_HEADERS, timeout=5, verify=_VERIFY)
        r.raise_for_status()
        entries = r.json()
        if not entries:
            print("❌ Nordpool-integrationen hittades inte i Home Assistant.")
            return None
        return entries[0].get("entry_id")
    except Exception as e:
        print(f"❌ Kunde inte läsa nordpool-integrationens config: {e}")
        return None


def get_nordpool_config() -> dict:
    """Bästa möjliga (INTE garanterat kompletta) bild av nordpool-integrationens
    inställningar - entry_id + region/currency/price_in_cents rekonstruerat från
    sensor.nordpool:s publika attribut. VAT:s NUVARANDE värde går inte att läsa tillbaka
    på något sätt (varken config entry eller sensorattribut avslöjar det), så fältet
    saknas helt i svaret - anroparen måste visa "okänt", aldrig gissa ett värde."""
    entry_id = _nordpool_entry_id()
    if not entry_id:
        return {}
    try:
        r = requests.get(f"{_BASE}/states/sensor.nordpool", headers=_HEADERS, timeout=5, verify=_VERIFY)
        r.raise_for_status()
        attrs = r.json().get("attributes", {})
    except Exception as e:
        print(f"❌ Kunde inte läsa sensor.nordpool för att rekonstruera konfigurationen: {e}")
        return {}
    return {
        "entry_id": entry_id,
        "region": attrs.get("region"),
        "currency": attrs.get("currency"),
        "price_in_cents": bool(attrs.get("price_in_cents", False)),
        "additional_costs_current_hour": attrs.get("additional_costs_current_hour"),
    }


def set_nordpool_vat(enabled: bool) -> bool:
    """Växlar momsinställningen i HA:s RIKTIGA nordpool-integration, istället för att
    EnergyWizard underhåller egen på/av-momslogik (se smartbox/gpm.py:s IMPORT_PROFIT_SPOT
    för exemplet på just den sortens kod vi vill slippa duplicera).

    Integrationen saknar OptionsFlow/reconfigure (verifierat i dess egen config_flow.py) -
    enda vägen att ändra ett redan satt fält är att radera config entry och skapa en ny via
    HA:s riktiga config-flow-REST-API. Sätter inget unique_id, så ny MÅSTE skapas efter att
    gamla raderats, annars blir det sensor.nordpool_2 istället för sensor.nordpool och allt
    som redan pekar på det namnet (i och utanför EnergyWizard) går sönder.

    BEST EFFORT (inte en exakt spegling - se get_nordpool_config): region/currency/
    price_in_cents rekonstrueras från sensor.nordpool:s publika attribut, resten (precision/
    low_price_cutoff/additional_costs/price_type) sätts till integrationens egna schema-
    defaults. Om additional_costs_current_hour != 0 just nu finns sannolikt en anpassad
    avgiftsmall vi INTE kan bevara - vägrar växla då istället för att tyst nolla ut den.

    Ger en kort lucka (några sekunder) där sensor.nordpool inte finns - EnergyWizards egen
    prishämtning (nordpool.fetch_ha_nordpool_and_save) faller automatiskt tillbaka till
    elprisetjustnu.se om den hinner träffa luckan."""
    cfg = get_nordpool_config()
    entry_id = cfg.get("entry_id")
    if not entry_id or not cfg.get("region") or not cfg.get("currency"):
        print("❌ Kan inte ändra moms: nordpool-integrationens inställningar kunde inte rekonstrueras.")
        return False

    extra_costs = cfg.get("additional_costs_current_hour")
    if extra_costs not in (None, 0, 0.0):
        print(f"❌ Vägrar växla moms: additional_costs_current_hour = {extra_costs} (≠ 0) tyder på "
              f"en anpassad avgiftsmall som INTE kan bevaras vid återskapning - ändra manuellt i HA istället.")
        return False

    data = {
        "region": cfg["region"],
        "currency": cfg["currency"],
        "VAT": bool(enabled),
        "precision": _NORDPOOL_DEFAULT_PRECISION,
        "low_price_cutoff": _NORDPOOL_DEFAULT_LOW_PRICE_CUTOFF,
        "price_in_cents": cfg["price_in_cents"],
        "price_type": _NORDPOOL_DEFAULT_PRICE_TYPE,
        "additional_costs": _NORDPOOL_DEFAULT_ADDITIONAL_COSTS,
    }

    try:
        r_del = requests.delete(f"{_BASE}/config/config_entries/entry/{entry_id}",
                                 headers=_HEADERS, timeout=10, verify=_VERIFY)
        r_del.raise_for_status()
    except Exception as e:
        print(f"❌ Kunde inte radera nordpool-integrationens gamla config: {e}")
        return False

    try:
        r_flow = requests.post(f"{_BASE}/config/config_entries/flow", headers=_HEADERS,
                                json={"handler": "nordpool"}, timeout=10, verify=_VERIFY)
        r_flow.raise_for_status()
        flow_id = r_flow.json()["flow_id"]

        r_create = requests.post(f"{_BASE}/config/config_entries/flow/{flow_id}",
                                  headers=_HEADERS, json=data, timeout=10, verify=_VERIFY)
        r_create.raise_for_status()
    except Exception as e:
        # KRITISKT: gamla entryn är redan raderad och nya kunde inte skapas - sensor.nordpool
        # saknas nu helt tills någon lägger till integrationen manuellt i HA:s UI.
        print(f"❌ KRITISKT: Nordpool-integrationen raderad men kunde INTE skapas om "
              f"(VAT={enabled}): {e}. Lägg till den manuellt i Home Assistant igen.")
        return False

    for _ in range(6):
        try:
            r_check = requests.get(f"{_BASE}/states/sensor.nordpool", headers=_HEADERS,
                                    timeout=5, verify=_VERIFY)
            if r_check.status_code == 200:
                print(f"✅ Nordpool-integrationen återskapad med VAT={enabled}, sensor.nordpool svarar.")
                return True
        except Exception:
            pass
        time.sleep(2)

    print(f"⚠️ Nordpool-integrationen återskapad (VAT={enabled}) men sensor.nordpool "
          f"svarade inte inom 12 s - kan dyka upp strax, kolla HA manuellt.")
    return False


def get_own_base_url(retries: int = 0, wait_s: float = 5.0) -> str | None:
    """HA:s egen, redan korrekt ifyllda internal_url/external_url (Inställningar →
    System → Nätverk) - mer pålitligt än att gissa värdens LAN-IP inifrån en
    bridge-nätverkad container (containerns egen IP är inte samma sak som värdens,
    skulle bli missvisande). Föredrar internal_url (lokalt nät, samma plats de flesta
    kör EnergyWizard ifrån)."""
    # #434: vid start svarar HA ofta 502 eller inte alls medan den själv startar om. Det är inget fel i EnergyWizard:
    # försök igen (retries) och logga som varning - bara oväntade fel (t.ex. 401/404) blir ❌ och når telemetrin.
    import time as _t
    for attempt in range(retries + 1):
        try:
            r = requests.get(f"{_BASE}/config", headers=_HEADERS, timeout=5, verify=_VERIFY)
            r.raise_for_status()
            d = r.json()
            return d.get("internal_url") or d.get("external_url")
        except (requests.ConnectionError, requests.Timeout) as e:
            transient = e
        except requests.HTTPError as e:
            if e.response is None or e.response.status_code < 500:
                _fail(f"Kunde inte läsa HA:s egen internal_url/external_url: {e}", e)
                return None
            transient = e
        except Exception as e:
            _fail(f"Kunde inte läsa HA:s egen internal_url/external_url: {e}", e)
            return None
        if attempt < retries:
            _t.sleep(wait_s)
    print(f"⚠️ HA svarar inte än (läser internal_url/external_url): {type(transient).__name__}")
    return None


def send_persistent_notification(notification_id: str, title: str, message: str) -> bool:
    """Genuint generisk persistent_notification.create - ligger kvar synlig i HA:s eget
    notisfält tills användaren själv kryssar bort den (samma mekanism HACS och många
    tillägg använder för "kräver uppmärksamhet"). notification_id gör anropet
    idempotent - samma id uppdaterar/ersätter istället för att stapla dubbletter."""
    try:
        r = requests.post(
            f"{_BASE}/services/persistent_notification/create",
            headers=_HEADERS,
            json={"notification_id": notification_id, "title": title, "message": message},
            timeout=5,
            verify=_VERIFY,
        )
        r.raise_for_status()
        return True
    except Exception as e:
        _fail(f"Fel vid persistent_notification.create: {e}", e)
        return False


if __name__ == "__main__":
    print("Home Assistant Modul laddad.")

def read_ready_by(entity_id: str | None, now=None):
    """#200 (Jonas): "klar senast" för bilen ur en valfri HA-entitet. input_datetime med datum och tid
    ("2026-11-08 15:30:00"), bara tid ("15:30:00" -> nästa gång klockan blir det) eller en sensor med tidsstämpel
    (ISO, med tidszon). Returnerar en tidszonsmedveten tid i framtiden, annars None."""
    if not entity_id:
        return None
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    swe = ZoneInfo("Europe/Stockholm")
    now = now or datetime.now(swe)
    raw = str(_get_raw_state(entity_id) or "").strip()
    if raw in ("", "unknown", "unavailable", "None"):
        return None
    try:
        if len(raw) <= 8 and ":" in raw:                       # bara tid
            h, m = (int(x) for x in raw.split(":")[:2])
            dt = now.replace(hour=h, minute=m, second=0, microsecond=0)
            return dt if dt > now else dt + timedelta(days=1)
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        dt = dt.replace(tzinfo=swe) if dt.tzinfo is None else dt.astimezone(swe)
        return dt if dt > now else None
    except (ValueError, TypeError):
        return None
