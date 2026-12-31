"""Grid Rewards-grunden (#930): Tibber styr bil/batteri, EnergyWizard samordnar resten.

Beslut (Emil 2026-12-15): ägarskap per enhet är det som respekteras av alla, premium
eller inte — en Tibber-ägd bil/batteri lämnas helt i fred av EnergyWizard (inga
skrivningar, ingen planering av den), annars slåss två system om samma enhet och
Tibbers exklusivitetsvillkor bryts. Säkringsskyddet är säkerhet och aldrig premium:
uppmätt effekt från Tibber-enheten räknas alltid mot huvudsäkringen (fuse_guard
matas med verkliga fasströmmar oavsett ägare), och egna laster dras ned i stället.

Premium (portal_signup.entitled(), samma rättighet som lamp_menu.registered()) ger
samordningen ovanpå: läsning av Grid Rewards-status/ersättning via HA-sensorer
(JohNan/homeassistant-tibber_grid_rewards) eller avvikelsedetektion som standard
utan installation, hård avfärdsgaranti (sista timmen vinner EnergyWizard),
säkringssamordning med larm, och ersättningen bokförd som egen post i total nytta.
Utan premium: ingen Grid Rewards-läsning, ingen detektion, ingen avfärdsgaranti
utlovas — EnergyWizard styr värme/spabad/lampor med Tibber-priser som vanligt.

Installationen av HACS-integrationen kräver custom repository + omstart +
Tibber-inloggning + API-token (den finns inte i HACS standardkatalog), så den är
aldrig ett krav: avvikelsedetektion är standard, guiden erbjuder enklickslänken
för exakta siffror. EnergyWizard lagrar aldrig Tibber-lösenord; inloggningen sker
i Home Assistant-integrationen, inte här.

Ren logik + konfig/bokföring i ew_settings (som lamp_menu). Motorn (main.py) matar
detektorn per minut, grindar skrivningar mot Tibber-ägda enheter och publicerar
status; webben (webdashboard) sköter opt-in. Detektionen säger alltid "sannolikt
extern styrning" — bekräftad status kräver HA-sensorn.
"""
import re
import time

import ew_settings

KEY = "grid_rewards"
LEDGER_KEY = "grid_rewards_ledger"
EVENTS_KEY = "grid_rewards_events"
AUTO_STATE_KEY = "grid_rewards_auto"
# Automatisk bokföring från HA-sensorn: shadow är standard tills en riktig
# Tibber-testare bekräftat sensorns semantik på plats. "on" är det uttryckliga
# valet att bokföra skarpt; "off" stänger av även skuggberäkningen.
AUTO_MODES = ("shadow", "on", "off")
AUTO_DEFAULT = "shadow"
# Rimlighetstak: känt är bil ~1 000 kr/år och batteri ~580 kr en bra månad.
# Taken ligger klart över det men stoppar sensorfel (t.ex. öre i stället för
# kronor, x100). Dagsdeltat kontrolleras också: månadssensorn får inte hoppa
# mer än ett dygnstak mellan två observationer samma dygn.
AUTO_DAY_CAP_KR = 200.0
AUTO_MONTH_CAP_KR = 3000.0
AUTO_JUMP_CAP_KR = AUTO_DAY_CAP_KR
OWNERS = ("ew", "tibber", "manual", "none")
KINDS = ("car", "battery")
HACS_LINK = ("https://my.home-assistant.io/redirect/hacs_repository/"
             "?owner=JohNan&repository=homeassistant-tibber_grid_rewards&category=integration")
# Avvikelsedetektion: residualen ska vara stor både absolut och relativt, och hålla
# i sig — en enstaka minut är en vattenkokare, inte extern styrning.
RESIDUAL_MIN_W = 300.0
RESIDUAL_MIN_SHARE = 0.20
DETECT_SUSTAIN_S = 180.0        # 3 min (acceptanskriteriet: 3–5 min)
DETECT_CLEAR_S = 60.0           # hysteres: effekten ska vara tillbaka en minut
STALE_S = 120.0                 # äldre mätdata än så här utlöser aldrig
SETPOINT_GRACE_S = 120.0        # eget börvärde nyss ändrat: bilen hinner inte svara än
TAPER_SOC_PP = 5.0              # inom så här många procentenheter av målet trappar bilen ned själv
MANUAL_DEFAULT_MIN = 120        # manuell övertagning gäller 2 h om inget annat valts
GUARANTEE_MARGIN_MIN = 15       # marginal före avfärd utöver ren laddtid
LAST_HOUR_S = 3600.0            # sista timmen före avfärd vinner EnergyWizard alltid
CHARGE_EFFICIENCY = 0.92        # vägg-till-batteri, samma storleksordning som planens 1,12
CONFIRMED_SOURCES = ("ha_sensor", "ha_sensor_auto", "tibber_statement")
AUTO_SOURCE = "ha_sensor_auto"
_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
_ENTITY = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class GridRewardsError(ValueError):
    """Fel med text som går att visa för användaren."""


def entitled() -> bool:
    """Premiumrättigheten: registrerad hos plannern eller adminflagga (portal_signup)."""
    import portal_signup
    return portal_signup.entitled()


def authorize(role, is_entitled=None, premium=False):
    """None = ok, annars (status, text). Opt-in/ägarskap är öppen grund (owner-only);
    samordning, detektion, garanti och bokföring kräver premium."""
    if role != "owner":
        return 403, "Bara ägaren"
    if premium:
        if is_entitled is None:
            is_entitled = entitled()
        if not is_entitled:
            return 403, "Grid Rewards-samordningen ingår när du registrerar dig"
    return None


# ---------- konfig: opt-in och ägarskap per enhet ----------

def _num(value, lo, hi, default=None):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if v != v:
        return default
    return max(lo, min(hi, v))


def _device(raw, idx) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    did = str(raw.get("id") or "").strip().lower()
    if not _ID.match(did):
        raise GridRewardsError("Varje enhet behöver ett id (bilens id i installationen, eller 'battery')")
    kind = raw.get("kind") if raw.get("kind") in KINDS else ("battery" if did == "battery" else "car")
    owner = raw.get("owner") if raw.get("owner") in OWNERS else "ew"
    until = _num(raw.get("until_ts"), 0, 4102444800)
    deadline = str(raw.get("deadline") or "").strip()
    if deadline and not _TIME.match(deadline):
        raise GridRewardsError("Avfärdstiden ska vara HH:MM")
    entities = {}
    for k, v in (raw.get("entities") or {}).items():
        if isinstance(v, str) and _ENTITY.match(v.strip()):
            entities[str(k)[:30]] = v.strip()
    return {
        "id": did, "kind": kind, "owner": owner,
        "label": str(raw.get("label") or did).strip()[:60] or did,
        # Ägarskapet gäller till until_ts (None = tills vidare) och går då tillbaka
        # till return_owner av sig själv — en glömd opt-in ska inte låsa enheten för evigt
        # om användaren satte en gräns, och en manuell övertagning ska alltid löpa ut.
        "until_ts": until,
        "return_owner": raw.get("return_owner") if raw.get("return_owner") in OWNERS else "ew",
        "target_soc": _num(raw.get("target_soc"), 10, 100, 80.0 if kind == "car" else 100.0),
        "deadline": deadline or None,
        "max_power_w": _num(raw.get("max_power_w"), 500, 50000),
        "battery_kwh": _num(raw.get("battery_kwh"), 1, 300),
        "entities": entities,
        "homevolt": raw.get("homevolt") is True,
        "local_mode": raw.get("local_mode") is True,
    }


def normalize(raw) -> dict:
    """Validerar opt-in-konfigen. Kastar GridRewardsError i stället för att tappa värden tyst.
    Tibber-lösenord/token accepteras aldrig här — de hör hemma i HA-integrationen."""
    raw = raw if isinstance(raw, dict) else {}
    for k in raw:
        if any(s in str(k).lower() for s in ("password", "token", "secret")):
            raise GridRewardsError("EnergyWizard lagrar aldrig Tibber-lösenord eller token")
    devices, seen = [], set()
    for i, d in enumerate(raw.get("devices") or []):
        dev = _device(d, i)
        if dev["id"] in seen:
            raise GridRewardsError(f"Enheten {dev['id']} finns två gånger")
        seen.add(dev["id"])
        devices.append(dev)
    auto = raw.get("auto_booking")
    return {"opt_in": raw.get("opt_in") is True, "devices": devices,
            "opt_in_ts": _num(raw.get("opt_in_ts"), 0, 4102444800),
            # Okänt/saknat värde = shadow, aldrig skarpt av misstag.
            "auto_booking": auto if auto in AUTO_MODES else AUTO_DEFAULT}


def load() -> dict:
    saved = ew_settings.get(KEY)
    return normalize(saved) if isinstance(saved, dict) else normalize({})


def load_with_fallback(yaml_config) -> dict:
    """Webbens sparade opt-in vinner; saknas den gäller house_config.yaml-sektionen."""
    saved = ew_settings.get(KEY)
    if isinstance(saved, dict) and saved.get("devices") is not None:
        return normalize(saved)
    return normalize(yaml_config) if isinstance(yaml_config, dict) else normalize({})


def save(raw, now_ts=None) -> dict:
    config = normalize(raw)
    if config["opt_in"] and not config["opt_in_ts"]:
        config["opt_in_ts"] = float(now_ts if now_ts is not None else time.time())
    ew_settings.update(**{KEY: config})
    return config


def device(config, device_id):
    for d in (config or {}).get("devices") or []:
        if d["id"] == device_id:
            return d
    return None


def effective_owner(config, device_id, now_ts) -> str:
    """Ägaren just nu. Utan opt-in äger EnergyWizard allt (som i dag). Ett ägarskap
    vars tidsgräns passerat har gått tillbaka till return_owner (auto-utgång)."""
    if not (config or {}).get("opt_in"):
        return "ew"
    dev = device(config, device_id)
    if dev is None:
        return "ew"
    if dev.get("until_ts") and now_ts >= dev["until_ts"]:
        return dev.get("return_owner") or "ew"
    return dev["owner"]


def may_write(config, device_id, now_ts) -> bool:
    """Skriv bara mot EW:s egna enheter och vid manuell övertagning. Tibber-ägd
    och ingen-styr-enhet skrivs aldrig — inte ens för säkringen, då dras egna
    laster ned i stället (fuse_coordination)."""
    return effective_owner(config, device_id, now_ts) in ("ew", "manual")


def tibber_owned(config, now_ts) -> list:
    return [d for d in (config or {}).get("devices") or []
            if effective_owner(config, d["id"], now_ts) == "tibber"]


def battery_control_override(control, config, now_ts) -> str:
    """Husbatteriets läge efter ägarskap: Tibber-ägt batteri läses bara (samarbete),
    oavsett vad house_config säger — EnergyWizard sätter inga börvärden på det."""
    owner = effective_owner(config, "battery", now_ts)
    if owner == "tibber":
        return "samarbete"
    if owner == "none":
        return "av"
    return control


def manual_takeover(config, device_id, now_ts, minutes=MANUAL_DEFAULT_MIN) -> tuple:
    """Användaren tar tillbaka enheten: ägare manual med tidsgräns, sedan tillbaka
    till den ägare som gällde (oftast tibber). Returnerar (ny konfig, händelse)."""
    dev = device(config, device_id)
    if dev is None:
        raise GridRewardsError("Okänd enhet")
    prev = effective_owner(config, device_id, now_ts)
    minutes = int(_num(minutes, 15, 24 * 60, MANUAL_DEFAULT_MIN))
    dev = {**dev, "owner": "manual", "until_ts": float(now_ts) + minutes * 60,
           "return_owner": prev if prev != "manual" else dev.get("return_owner") or "ew"}
    config = {**config, "devices": [dev if d["id"] == device_id else d
                                     for d in config.get("devices") or []]}
    event = {"ts": float(now_ts), "device": device_id, "kind": "manual_takeover",
             "text": f"{dev['label']}: du tog tillbaka styrningen i {minutes} min"}
    return normalize(config), event


def hand_back(config, device_id, now_ts) -> tuple:
    """Lämna tillbaka enheten till Tibber efter en manuell övertagning (eller direkt)."""
    dev = device(config, device_id)
    if dev is None:
        raise GridRewardsError("Okänd enhet")
    dev = {**dev, "owner": "tibber", "until_ts": None, "return_owner": "ew"}
    config = {**config, "opt_in": True,
              "devices": [dev if d["id"] == device_id else d for d in config.get("devices") or []]}
    event = {"ts": float(now_ts), "device": device_id, "kind": "hand_back",
             "text": f"{dev['label']}: Tibber styr igen (Grid Rewards)"}
    return normalize(config), event


def set_owner(config, device_id, kind, label, owner) -> dict:
    """Ägarvalet från "Vem styr vad?"-menyn: enheten skapas förifylld om den
    saknas, befintliga avancerade fält (mål, avfärd, entiteter) behålls.
    Tibber/ingen kräver opt_in så valet faktiskt gäller; EW-valet lämnar
    opt_in som den är (andra enheter kan fortfarande vara Tibbers)."""
    if owner not in ("ew", "tibber", "none"):
        raise GridRewardsError("Okänt val")
    config = normalize(config)
    dev = device(config, device_id)
    if dev is None:
        dev = {"id": device_id, "kind": kind, "label": label}
        config = {**config, "devices": [*config["devices"], _device(dev, 0)]}
        dev = device(config, device_id)
    dev = {**dev, "owner": owner, "until_ts": None, "return_owner": "ew",
           "label": label or dev["label"]}
    config = {**config, "devices": [dev if d["id"] == device_id else d
                                     for d in config["devices"]]}
    if owner in ("tibber", "none"):
        config = {**config, "opt_in": True}
    return normalize(config)


def expiry_events(config, prev_owners: dict, now_ts) -> list:
    """Händelser när ett ägarskap löpt ut sedan förra varvet (auto-utgång loggas)."""
    out = []
    for d in (config or {}).get("devices") or []:
        now_owner = effective_owner(config, d["id"], now_ts)
        prev = (prev_owners or {}).get(d["id"])
        if prev and prev != now_owner:
            out.append({"ts": float(now_ts), "device": d["id"], "kind": "owner_expired",
                        "text": f"{d['label']}: ägarskapet gick tillbaka till "
                                f"{'Tibber' if now_owner == 'tibber' else 'ingen' if now_owner == 'none' else 'EnergyWizard'} (tidsgränsen passerad)"})
    return out


def append_events(events, cap=100) -> list:
    """Händelselogg i ew_settings (manuell övertagning, detektion, garanti, larm)."""
    if not events:
        return ew_settings.get(EVENTS_KEY) or []
    log = list(ew_settings.get(EVENTS_KEY) or [])
    log.extend(events)
    log = log[-cap:]
    ew_settings.update(**{EVENTS_KEY: log})
    return log


def events() -> list:
    log = ew_settings.get(EVENTS_KEY)
    return list(log) if isinstance(log, list) else []


# ---------- avvikelsedetektion (standard utan HA-integration) ----------

def residual_threshold_w(expected_w) -> float:
    return max(RESIDUAL_MIN_W, RESIDUAL_MIN_SHARE * max(0.0, float(expected_w or 0)))


def deviation_reason(sample) -> str:
    """Varför ett prov INTE är extern styrning, eller '' om residualen är äkta.
    sample: connected, soc, target_soc, expected_w (vad enheten skulle dra ostyrd/
    enligt eget börvärde), measured_w, manual_pause, fuse_derated (egen säkrings-
    nedreglering), data_age_s, setpoint_age_s (sekunder sedan eget börvärde ändrades)."""
    s = sample or {}
    if not s.get("connected"):
        return "not_connected"
    if s.get("manual_pause"):
        return "manual_pause"
    if s.get("fuse_derated"):
        return "own_fuse_derating"
    age = s.get("data_age_s")
    if age is None or float(age) > STALE_S:
        return "stale_data"
    sp_age = s.get("setpoint_age_s")
    if sp_age is not None and float(sp_age) < SETPOINT_GRACE_S:
        return "setpoint_changed"
    soc, target = s.get("soc"), s.get("target_soc")
    if soc is None or target is None:
        return "soc_unknown"          # utan SoC kan vi inte veta att den borde ladda
    if float(soc) >= float(target):
        return "target_reached"
    if float(soc) >= float(target) - TAPER_SOC_PP:
        return "taper_near_full"      # bilen/batteriet trappar ned själv nära målet
    expected, measured = s.get("expected_w"), s.get("measured_w")
    if expected is None or measured is None or float(expected) <= 0:
        return "no_expectation"
    if float(expected) - float(measured) <= residual_threshold_w(expected):
        return "within_threshold"
    return ""


class DeviationDetector:
    """En detektor per enhet. step(sample, now_ts) -> None eller händelse
    ('started'|'ended', text). Start kräver äkta residual i DETECT_SUSTAIN_S
    sammanhängande; slut kräver att residualen försvunnit i DETECT_CLEAR_S
    (hysteres, så en kort lucka inte fladdrar statusen)."""

    def __init__(self, sustain_s=DETECT_SUSTAIN_S, clear_s=DETECT_CLEAR_S):
        self.sustain_s = float(sustain_s)
        self.clear_s = float(clear_s)
        self.active = False
        self.since = None             # när pågående händelse började (första avvikande provet)
        self._candidate_since = None
        self._clear_since = None
        self.last_reason = ""

    def step(self, sample, now_ts):
        reason = deviation_reason(sample)
        self.last_reason = reason
        deviating = reason == ""
        if not self.active:
            if not deviating:
                self._candidate_since = None
                return None
            if self._candidate_since is None:
                self._candidate_since = float(now_ts)
            if float(now_ts) - self._candidate_since >= self.sustain_s:
                self.active = True
                self.since = self._candidate_since
                self._candidate_since = None
                self._clear_since = None
                return ("started", "sannolikt extern styrning")
            return None
        # Aktiv: bara ett prov som visar att effekten är tillbaka (eller målet nått/
        # urkopplad) avslutar; stale/manuel paus håller statusen (vi vet inte).
        if reason in ("within_threshold", "target_reached", "not_connected", "taper_near_full"):
            if self._clear_since is None:
                self._clear_since = float(now_ts)
            if float(now_ts) - self._clear_since >= self.clear_s:
                self.active = False
                started, self.since = self.since, None
                self._clear_since = None
                return ("ended", started)
        else:
            self._clear_since = None
        return None

    def status(self, now_ts) -> dict:
        return {"active": self.active, "label": "sannolikt extern styrning" if self.active else None,
                "since_ts": self.since, "confirmed": False}


# ---------- HA-sensorer (JohNan/homeassistant-tibber_grid_rewards) ----------

def discover_entities(states: dict) -> dict:
    """Hittar Grid Rewards-entiteter i HA:s tillstånd genom namnet. Exakta entitetsnamn
    beror på integrationens version och användarens namngivning, så de kan också
    pekas ut för hand i konfigen (devices[].entities) — det här är förslaget."""
    found = {}
    for eid in sorted((states or {}).keys()):
        low = str(eid).lower()
        # JohNan-integrationen heter tibber_grid_reward (singular) i HA;
        # "grid_reward" täcker singular och plural.
        if "grid_reward" not in low and "gridreward" not in low:
            continue
        rest = low.replace("grid_rewards", "").replace("grid_reward", "").replace("gridrewards", "")
        # Ordningen spelar roll: earned today/month och live före generisk
        # ersättning, reason före status.
        if "today" in rest or "idag" in rest:
            found.setdefault("earned_today", eid)
        elif "month" in rest or "manad" in rest:
            found.setdefault("earned_month", eid)
        elif "live" in rest or "session" in rest:
            found.setdefault("live", eid)
        elif "reason" in rest or "orsak" in rest:
            found.setdefault("reason", eid)
        elif any(k in rest for k in ("reward", "compensation", "earning", "ersattning", "intjanat")):
            found.setdefault("compensation", eid)
        elif any(k in rest for k in ("active", "status", "event", "paus", "state")):
            found.setdefault("active", eid)
        elif "power" in rest or "effekt" in rest:
            found.setdefault("power", eid)
    return found


def _state_value(states, entity):
    st = (states or {}).get(entity) or {}
    return st.get("state") if isinstance(st, dict) else None


def _state_unit(states, entity):
    st = (states or {}).get(entity) or {}
    attrs = st.get("attributes") if isinstance(st, dict) else None
    unit = (attrs or {}).get("unit_of_measurement")
    return str(unit).strip() if unit else None


def _kr_value(states, entity):
    """Kronvärde ur en sensor, eller None. unknown/unavailable/icke-numeriskt
    är None — aldrig gissat, aldrig 0."""
    if not entity:
        return None
    raw = _state_value(states, entity)
    if raw is None or str(raw).strip().lower() in ("unknown", "unavailable", "none", ""):
        return None
    return _num(raw, -1000000, 1000000)


def read_ha(states: dict, entities: dict) -> dict:
    """Bekräftad status/ersättning ur HA-sensorerna (JohNan: status/reason,
    earned today + month, live session). Saknas sensorn är värdet None —
    aldrig gissat. confirmed=True bara när en riktig sensor svarar."""
    entities = entities or {}
    out = {"active": None, "status": None, "reason": None, "compensation_kr": None,
           "earned_today_kr": None, "earned_month_kr": None, "live_kr": None,
           "unit": None, "power_w": None, "confirmed": False}
    active_e = entities.get("active")
    if active_e and _state_value(states, active_e) is not None:
        v = str(_state_value(states, active_e)).strip().lower()
        if v not in ("unknown", "unavailable", ""):
            out["status"] = v
        if v in ("on", "true", "active", "aktiv", "paused", "pausad", "charging", "discharging"):
            out["active"], out["confirmed"] = True, True
        elif v in ("off", "false", "inactive", "idle", "normal"):
            out["active"], out["confirmed"] = False, True
    reason_e = entities.get("reason")
    if reason_e and _state_value(states, reason_e) is not None:
        v = str(_state_value(states, reason_e)).strip()
        if v.lower() not in ("unknown", "unavailable", ""):
            out["reason"] = v[:120]
    for key, field in (("compensation", "compensation_kr"),
                       ("earned_today", "earned_today_kr"),
                       ("earned_month", "earned_month_kr"),
                       ("live", "live_kr")):
        v = _kr_value(states, entities.get(key))
        if v is not None:
            out[field] = v
            if key != "live":
                out["confirmed"] = True
    # Enheten tas från månadssensorn (bokföringsbasen), annars dagssensorn.
    out["unit"] = (_state_unit(states, entities.get("earned_month"))
                   or _state_unit(states, entities.get("earned_today")))
    power_e = entities.get("power")
    if power_e:
        out["power_w"] = _num(_state_value(states, power_e), -100000, 100000)
    return out


# ---------- avfärdsgaranti (premium) ----------

def need_kwh(soc, target_soc, battery_kwh) -> float:
    if soc is None or target_soc is None or not battery_kwh:
        return 0.0
    return max(0.0, (float(target_soc) - float(soc)) / 100.0 * float(battery_kwh)) / CHARGE_EFFICIENCY


def latest_start_ts(deadline_ts, need, max_power_w, margin_min=GUARANTEE_MARGIN_MIN):
    """Senaste starttid = deadline − behov/maxeffekt − marginal. None utan effekt/behov."""
    if not need or need <= 0 or not max_power_w or float(max_power_w) <= 0:
        return None
    hours = float(need) / (float(max_power_w) / 1000.0)
    return float(deadline_ts) - hours * 3600.0 - float(margin_min) * 60.0


def guarantee(now_ts, deadline_ts, soc, target_soc, battery_kwh, max_power_w,
              external_active=False, margin_min=GUARANTEE_MARGIN_MIN) -> dict:
    """Avfärdsgarantins beslut. action: 'ok' (målet nått/inget behov), 'wait'
    (Tibber får fortsätta), 'reclaim' (extern paus förbi senaste starttid eller
    sista timmen: EnergyWizard tar tillbaka och laddar — panic + notis)."""
    need = need_kwh(soc, target_soc, battery_kwh)
    latest = latest_start_ts(deadline_ts, need, max_power_w, margin_min)
    out = {"need_kwh": round(need, 2), "latest_start_ts": latest,
           "deadline_ts": float(deadline_ts) if deadline_ts else None,
           "last_hour": bool(deadline_ts and float(deadline_ts) - float(now_ts) <= LAST_HOUR_S),
           "action": "ok", "panic": False, "notify": False}
    if soc is None or target_soc is None or not battery_kwh or not max_power_w:
        # Okänd laddnivå: garantin kan varken lova "klart" eller räkna en
        # senaste starttid. Ärligt besked + notis; sista timmen tas bilen
        # tillbaka och laddas (laddboxen stannar själv om bilen är full),
        # annars väntar vi men säger att läget är okänt - aldrig "ok".
        out["need_kwh"] = None
        out["unknown_soc"] = soc is None
        if out["last_hour"] and deadline_ts and float(deadline_ts) > float(now_ts):
            out.update(action="reclaim", panic=True, notify=True,
                       reason="laddnivån är okänd och det är sista timmen före avfärd")
        else:
            out.update(action="unknown", notify=True,
                       reason="laddnivån är okänd - avfärdsgarantin kan inte räknas")
        return out
    if need <= 0 or latest is None:
        return out
    if float(now_ts) >= latest:
        # Förbi senaste starttid: väntar vi längre hinner bilen inte målet. Sista
        # timmen gäller samma sak oavsett extern paus eller inte.
        out.update(action="reclaim", panic=True, notify=True,
                   reason=("sista timmen före avfärd" if out["last_hour"]
                           else "extern paus förbi senaste starttid" if external_active
                           else "senaste starttid passerad"))
    else:
        out["action"] = "wait"
    return out


# ---------- säkringssamordning ----------

def fuse_coordination(limit_w, tibber_w, own_planned_w, other_w=0.0) -> dict:
    """Säkringen räknar Tibber-enhetens uppmätta effekt alltid. Egna laster får det
    som blir över; räcker det inte skjuts egna laster upp, och överskrids taket
    ändå (Tibber + övrigt ensamt över) dras egna laster till noll och larm går —
    aldrig en skrivning mot Tibber-enheten."""
    limit = max(0.0, float(limit_w or 0))
    tibber = max(0.0, float(tibber_w or 0))
    own = max(0.0, float(own_planned_w or 0))
    other = max(0.0, float(other_w or 0))
    allowed_own = max(0.0, limit - tibber - other)
    over = tibber + other > limit
    return {"limit_w": limit, "tibber_w": tibber, "allowed_own_w": allowed_own,
            "defer_own_w": max(0.0, own - allowed_own),
            "own_cut_to_w": min(own, allowed_own),
            "alarm": bool(over), "excess_w": max(0.0, tibber + other - limit),
            "write_tibber": False}


def handover_cap_a(fuse_a, margin_a, house_load_a, charger_max_a) -> int:
    """Taket som sätts hos laddboxen FÖRE Tibber-fönstret (vid överlämnandet, den
    enda skrivningen): Tibber får aldrig kunna dra mer än säkringen minus husets
    last. Under fönstret skrivs ingenting mot enheten."""
    room = float(fuse_a or 0) - max(0.0, float(margin_a or 0)) - max(0.0, float(house_load_a or 0))
    return int(max(0, min(float(charger_max_a or 0), room)))


HANDOVER_KEY = "grid_rewards_handover"
CHARGER_MIN_A = 6            # under laddboxens minsta ström är 0 (stopp) det säkra valet


def safe_handover_cap_a(fuse_a, margin_a, house_load_a, charger_max_a) -> int:
    """Överlämningstaket med säkra gränser: aldrig över laddboxens max, aldrig
    över säkringen minus marginal och huslast, och ryms inte ens minsta
    laddström (6 A) inom säkringen sätts 0 i stället för ett tak som ändå
    spräcker säkringen. Okänd säkring/laddbox ger 0, aldrig en gissning uppåt."""
    cap = handover_cap_a(fuse_a, margin_a, house_load_a, charger_max_a)
    return cap if cap >= CHARGER_MIN_A else 0


def handover_state() -> dict:
    saved = ew_settings.get(HANDOVER_KEY)
    return dict(saved) if isinstance(saved, dict) else {}


def handover_actions(config, now_ts, fuse_a, margin_a, house_load_a,
                     charger_max_by_device, state=None) -> tuple:
    """Vilka överlämningstak som ska skrivas nu. Ett tak skrivs exakt en gång
    per ägarskapsbyte för en bil: när den lämnas tillbaka till Tibber
    (hand_back, manuell övertagning som löper ut, avfärdsgarantin klar) och
    när EnergyWizard tar tillbaka den (manuell övertagning/avfärdsgaranti —
    taket är då den säkra startgränsen innan planens egna gränser tar över).
    Under ett pågående Tibber-fönster skrivs aldrig något: oförändrat
    ägarskap ger inga åtgärder, och tillståndet (ew_settings) gör att en
    omstart mitt i fönstret inte skriver om taket. Första gången en bil ses
    som Tibber-ägd utan känt förra ägarskap skrivs taket en gång (det är
    överlämningen, även om den skedde via webben/appen medan motorn var nere).
    Säkringsskydd är aldrig premium: detta gäller med och utan registrering.
    Returnerar (åtgärder, nytt tillstånd); motorn skriver och sparar
    tillståndet först när skrivningen lyckats (applied=True)."""
    state = dict(handover_state() if state is None else state)
    actions = []
    for dev in (config or {}).get("devices") or []:
        if dev.get("kind") != "car":
            continue
        did = dev["id"]
        owner = effective_owner(config, did, now_ts)
        prev = state.get(did) or {}
        if prev.get("owner") == owner and prev.get("applied"):
            continue
        if owner not in ("tibber", "manual"):
            # EW/ingen äger bilen: planens egna gränser gäller, inget tak här.
            # Tillståndet följer ägaren så nästa överlämning upptäcks.
            if prev.get("owner") != owner:
                state[did] = {"owner": owner, "applied": True, "cap_a": None,
                              "ts": float(now_ts)}
            continue
        cap = safe_handover_cap_a(fuse_a, margin_a, house_load_a,
                                  (charger_max_by_device or {}).get(did))
        actions.append({"device": did, "label": dev["label"], "owner": owner,
                        "from_owner": prev.get("owner"), "cap_a": cap,
                        "kind": "hand_back" if owner == "tibber" else "takeover"})
    return actions, state


def handover_done(state, action, now_ts, applied=True) -> dict:
    """Markera ett tak som skrivet (eller försökt i skuggläge: applied=False
    lämnar ägaren omarkerad så taket skrivs en gång när skarp styrning börjar,
    i stället för att låtsas vara satt)."""
    state = dict(state or {})
    if applied:
        state[action["device"]] = {"owner": action["owner"], "applied": True,
                                   "cap_a": action["cap_a"], "ts": float(now_ts),
                                   "kind": action["kind"]}
    return state


def save_handover_state(state) -> None:
    ew_settings.update(**{HANDOVER_KEY: state})


# ---------- värme/spabad flyttas runt Grid Rewards-blocket (premium) ----------
# Tibber styr bilen/batteriet; EnergyWizard rör aldrig den enheten. Däremot
# flyttar den sina EGNA laster: under ett pågående Grid Rewards-block (extern
# paus upptäckt/bekräftad) eller när Tibber-enheten laddar hårt mot säkringen
# skjuts spabadets uppvärmning upp till eco-golvet och värmen sänks mot
# komfortgolvet, så säkringen har marginal och nätblocket inte motverkas av
# husets egna toppar. När blocket släpper återgår planen av sig själv
# (upphämtning till normala mål). Komfortgränserna bryts aldrig: golven är
# användarens egna (temp_expensive / spa eco-golv), och sänkningen är takad.

SHIFT_HEAT_MAX_DROP_C = 1.5
SHIFT_TIBBER_SHARE = 0.5        # Tibber-last över halva säkringstaket = flytta egna laster


def load_shift(config, now_ts, *, is_entitled=False, tibber_active=False,
               tibber_w=0.0, fuse_limit_w=0.0, heat_target_c=None,
               heat_floor_c=None, spa_target_c=None, spa_floor_c=None) -> dict:
    """Beslutet att flytta värme/spabad runt ett Grid Rewards-block. Bara
    premium + opt-in + deklarerad Tibber-enhet; annars exakt de planerade
    målen (active=False). Returnerar nya mål (None = rör inte) och anledning."""
    out = {"active": False, "reason": None, "heat_target_c": heat_target_c,
           "spa_target_c": spa_target_c, "spa_eco": None, "write_tibber": False}
    if not is_entitled or not (config or {}).get("opt_in"):
        return out
    if not tibber_owned(config, now_ts):
        return out
    heavy = bool(fuse_limit_w and float(tibber_w or 0) > SHIFT_TIBBER_SHARE * float(fuse_limit_w))
    if not tibber_active and not heavy:
        return out
    out["active"] = True
    out["reason"] = (("Grid Rewards-block pågår: värme och spabad flyttas undan" if spa_target_c is not None else "Grid Rewards-block pågår: värmen flyttas undan")
                     if tibber_active else
                     "Tibber-enheten laddar hårt mot säkringen: egna laster flyttas undan")
    if heat_target_c is not None and heat_floor_c is not None:
        lowered = max(float(heat_floor_c),
                      float(heat_target_c) - SHIFT_HEAT_MAX_DROP_C)
        out["heat_target_c"] = round(min(float(heat_target_c), lowered), 1)
    if spa_target_c is not None and spa_floor_c is not None:
        out["spa_target_c"] = round(min(float(spa_target_c), float(spa_floor_c)), 1)
        out["spa_eco"] = True
    return out


# ---------- externt batteri / Homevolt ----------

def external_battery_view(soc, power_w, capacity_kwh=None, forecast_kwh=None) -> dict:
    """Externt styrt batteri läses bara: SoC och effekt in i husets prognos, inga
    börvärden ut. forecast_kwh = användbar energi över reserven om den är känd."""
    usable = None
    if soc is not None and capacity_kwh:
        usable = round(max(0.0, float(soc)) / 100.0 * float(capacity_kwh), 2)
    return {"soc": soc, "power_w": power_w, "usable_kwh": usable,
            "forecast_kwh": forecast_kwh if forecast_kwh is not None else usable,
            "setpoint_w": None, "read_only": True}


def homevolt_warning(device) -> str:
    """Homevolt läses lokalt via HA. Local mode bryter Grid Rewards — varna, styr inte."""
    if not (device or {}).get("homevolt"):
        return ""
    if (device or {}).get("local_mode"):
        return ("Homevolt står i Local mode: då bryts Tibber Grid Rewards. "
                "EnergyWizard läser batteriet lokalt via Home Assistant och styr det inte.")
    return ("Homevolt läses lokalt via Home Assistant. Sätt inte batteriet i Local mode "
            "om du vill behålla Tibber Grid Rewards — Local mode bryter Grid Rewards.")


# ---------- bokföring: ersättning som egen post ----------

def ledger() -> list:
    rows = ew_settings.get(LEDGER_KEY)
    return list(rows) if isinstance(rows, list) else []


def record_compensation(amount_kr, source, period, device_id="battery",
                        timing_overlap_kr=0.0, now_ts=None, rows=None) -> tuple:
    """Bokför bekräftad ersättning. Ingen ersättning utan bekräftad källa: detektion
    ('sannolikt') bokförs aldrig, bara HA-sensorns siffra eller Tibbers besked.
    timing_overlap_kr = tajmningsbesparing som redan räknats för samma paus; den dras
    av så samma krona inte räknas två gånger (försiktigt, se savings.fold_grid_rewards).
    Samma period+enhet+källa bokförs en gång (sensorns totalsiffra uppdateras i stället).
    Returnerar (rader, raden)."""
    if source not in CONFIRMED_SOURCES:
        raise GridRewardsError("Ersättning bokförs bara från en bekräftad källa "
                               "(Home Assistant-sensorn eller Tibbers besked), aldrig från detektion")
    amount = _num(amount_kr, 0, 1000000)
    if amount is None:
        raise GridRewardsError("Ogiltigt ersättningsbelopp")
    period = str(period or "").strip()[:20]
    if not period:
        raise GridRewardsError("Period saknas (t.ex. 2026-12)")
    overlap = max(0.0, _num(timing_overlap_kr, 0, 1000000, 0.0))
    row = {"period": period, "device": str(device_id)[:40], "source": source,
           "amount_kr": round(amount, 2), "timing_overlap_kr": round(overlap, 2),
           "credited_kr": round(max(0.0, amount - overlap), 2),
           "ts": float(now_ts if now_ts is not None else time.time())}
    persist = rows is None
    rows = list(ledger() if persist else rows)
    rows = [r for r in rows if not (r.get("period") == period and r.get("device") == row["device"]
                                    and r.get("source") == source)]
    rows.append(row)
    if persist:
        ew_settings.update(**{LEDGER_KEY: rows[-240:]})
    return rows, row


def ledger_total_kr(rows=None) -> float:
    """Total bokförd ersättning: EN rad per period+enhet räknas.

    Manuell bokföring vinner över automatisk för samma period+enhet, och
    två manuella källor (ha_sensor + tibber_statement) för samma månad är
    samma ersättning två gånger - den senast bokförda manuella raden
    gäller (korrigering), den andra räknas inte (medel pengar)."""
    rows = ledger() if rows is None else rows
    best = {}
    for r in rows:
        key = (r.get("period"), r.get("device"))
        rank = (0 if r.get("source") == AUTO_SOURCE else 1,
                float(r.get("ts") or 0))
        if key not in best or rank >= best[key][0]:
            best[key] = (rank, float(r.get("credited_kr") or 0))
    return round(sum(v for _rank, v in best.values()), 2)


def booking_sensor_conflicts(config, resolved_entities=None, now_ts=None) -> dict:
    """{enhet: första enheten} för Tibber-enheter som delar bokföringssensor
    (earned_today/earned_month) med en tidigare Tibber-enhet (punkt 24).

    Samma HA-sensor kan inte bokföras för både bil och batteri: sensorns
    månadssiffra är EN ersättning. resolved_entities = {enhet: entities}
    efter discover_entities (main); utan den används konfigens entiteter.
    Första enheten i konfigordningen äger sensorn, övriga stoppas ärligt."""
    ts = float(now_ts if now_ts is not None else time.time())
    seen, conflicts = {}, {}
    for dev in tibber_owned(config, ts):
        ents = (resolved_entities or {}).get(dev["id"]) or dev.get("entities") or {}
        sensors = {ents.get(k) for k in ("earned_month", "earned_today")} - {None, ""}
        owner = next((seen[x] for x in sensors if x in seen), None)
        if owner and owner != dev["id"]:
            conflicts[dev["id"]] = owner
        for x in sensors:
            seen.setdefault(x, dev["id"])
    return conflicts


# ---------- automatisk bokföring från HA-sensorn (shadow som standard) ----------
# Månadssensorn (earned this month) är bokföringsbasen: raden för perioden
# YYYY-MM uppdateras till sensorns ackumulerade värde, så samma månad bokförs
# en gång och omstart/omkörning är idempotent. Dagssensorn är korskontroll.
# Shadow räknar och visar "skulle bokföras" utan att röra bokföringen eller
# total nytta; skarpt läge kräver det uttryckliga valet auto_booking="on".

AUTO_REASONS = {
    "off": "automatisk bokföring är avstängd",
    "not_premium": "kräver registrering (premium)",
    "not_opt_in": "Grid Rewards opt-in är inte påslaget",
    "not_tibber_owned": "enheten är inte deklarerad som Tibber-styrd",
    "sensor_missing": "HA-sensorn för intjänat idag/månad saknas eller svarar unknown",
    "unknown_unit": "sensorns enhet är inte kronor (SEK/kr) — semantiken är obekräftad",
    "negative": "sensorn visar negativ ersättning",
    "today_exceeds_month": "intjänat idag är större än intjänat denna månad — sensorerna stämmer inte överens",
    "implausible_cap": "värdet ligger över rimlighetstaket (dygn/månad) — troligt sensorfel",
    "sensor_drop": "sensorn sjönk inom samma dygn/månad (reset eller fel) — bokför inte",
    "implausible_jump": "sensorn hoppade mer än dygnstaket mellan observationer — bokför inte",
    "month_not_reset": "månadssensorn nollställdes inte vid månadsskiftet — bokför inte",
    "manual_wins": "manuell bokföring finns för perioden och vinner över automatiken",
    "duplicate_sensor": "samma Tibber-sensor är vald för en annan enhet också - en sensor bokförs för en enhet, välj rätt sensor per enhet",
    "device_unknown": "enheten saknas i Grid Rewards-inställningen — bokför inte",
    "sensor_invalid": "sensorn gav ett värde som inte är ett tal — bokför inte",
    "overlap_unknown": "tajmningsöverlappet för enheten kan inte separeras ännu — bokför inte skarpt hellre än dubbelräknar",
}


def auto_state() -> dict:
    saved = ew_settings.get(AUTO_STATE_KEY)
    return dict(saved) if isinstance(saved, dict) else {}


def _auto_skip(state, device_id, mode, reason, now_ts, period=None, would=None):
    prev = dict((state.get(device_id) or {}))
    entry = {**prev, "mode": mode, "action": "skipped", "reason": reason,
             "reason_text": AUTO_REASONS.get(reason, reason),
             "period": period or prev.get("period"),
             "would_book_kr": would if would is not None else prev.get("would_book_kr"),
             "last_ts": float(now_ts)}
    changed = any(entry.get(k) != prev.get(k)
                  for k in ("mode", "action", "reason", "period", "would_book_kr"))
    state[device_id] = entry
    return {"action": "skipped", "reason": reason, "reason_text": entry["reason_text"],
            "mode": mode, "device": device_id, "period": entry["period"],
            "would_book_kr": entry["would_book_kr"], "changed": changed}


def auto_observe(config, device_id, reading, now_ts, is_entitled=False,
                 today=None, state=None, rows=None, timing_overlap_kr=0.0,
                 duplicate_of=None) -> dict:
    """En observation av HA-sensorn för en enhet. Bokför (eller skuggberäknar)
    månadens ackumulerade ersättning om alla grindar passerar; annars ingen
    bokföring och en loggad anledning. Aldrig gissat: saknad/okänd/negativ/
    hoppande sensor ger alltid skip. state/rows kan injiceras i tester;
    annars persisteras i ew_settings (bara vid ändring, så minutloopen inte
    skriver filen i onödan). today = 'YYYY-MM-DD' i installationens tid."""
    import datetime as _dt
    persist_state = state is None
    state = auto_state() if persist_state else state
    if not device_id or device(config, device_id) is None:
        return {"action": "skipped", "reason": "device_unknown",
                "reason_text": AUTO_REASONS["device_unknown"],
                "mode": (config or {}).get("auto_booking") or AUTO_DEFAULT,
                "device": device_id, "period": str(today)[:7] if today else None,
                "would_book_kr": None, "changed": False, "state": state}
    mode = (config or {}).get("auto_booking")
    mode = mode if mode in AUTO_MODES else AUTO_DEFAULT
    if today is None:
        today = _dt.datetime.fromtimestamp(float(now_ts)).date().isoformat()
    period = str(today)[:7]

    def finish(result):
        if persist_state and result.get("changed"):
            ew_settings.update(**{AUTO_STATE_KEY: state})
        result["state"] = state
        return result

    # Samma grind som resten av samordningen: premium + opt-in + deklarerat
    # Tibber-ägarskap. Utan premium läses sensorn inte ens (reading=None).
    if mode == "off":
        return finish(_auto_skip(state, device_id, mode, "off", now_ts, period))
    if not is_entitled:
        return finish(_auto_skip(state, device_id, mode, "not_premium", now_ts, period))
    if not (config or {}).get("opt_in"):
        return finish(_auto_skip(state, device_id, mode, "not_opt_in", now_ts, period))
    if effective_owner(config, device_id, now_ts) != "tibber":
        return finish(_auto_skip(state, device_id, mode, "not_tibber_owned", now_ts, period))
    # Punkt 24: samma sensor för bil+batteri bokförs aldrig två gånger.
    # duplicate_of sätts av main ur booking_sensor_conflicts (upptäckta
    # entiteter); konfigens egna entiteter kontrolleras här också.
    if duplicate_of is None:
        duplicate_of = booking_sensor_conflicts(config, now_ts=now_ts).get(device_id)
    if duplicate_of:
        return finish(_auto_skip(state, device_id, mode, "duplicate_sensor",
                                 now_ts, period))

    reading = reading or {}
    today_kr = reading.get("earned_today_kr")
    month_kr = reading.get("earned_month_kr")
    if today_kr is None or month_kr is None:
        return finish(_auto_skip(state, device_id, mode, "sensor_missing", now_ts, period))
    unit = reading.get("unit")
    if unit and str(unit).strip().lower() not in ("sek", "kr"):
        return finish(_auto_skip(state, device_id, mode, "unknown_unit", now_ts, period))
    try:
        today_kr, month_kr = float(today_kr), float(month_kr)
    except (TypeError, ValueError):
        return finish(_auto_skip(state, device_id, mode, "sensor_invalid", now_ts, period))
    if today_kr != today_kr or month_kr != month_kr:      # NaN
        return finish(_auto_skip(state, device_id, mode, "sensor_invalid", now_ts, period))
    if today_kr < 0 or month_kr < 0:
        return finish(_auto_skip(state, device_id, mode, "negative", now_ts, period))
    if today_kr > month_kr + 0.01:
        return finish(_auto_skip(state, device_id, mode, "today_exceeds_month", now_ts, period))
    if today_kr > AUTO_DAY_CAP_KR or month_kr > AUTO_MONTH_CAP_KR:
        return finish(_auto_skip(state, device_id, mode, "implausible_cap", now_ts, period))

    prev = state.get(device_id) or {}
    prev_day, prev_month = prev.get("day"), prev.get("period")
    prev_today, prev_month_kr = prev.get("last_today_kr"), prev.get("last_month_kr")
    if prev_day == today and prev_today is not None and today_kr < float(prev_today) - 0.01:
        return finish(_auto_skip(state, device_id, mode, "sensor_drop", now_ts, period))
    if prev_month == period and prev_month_kr is not None:
        delta = month_kr - float(prev_month_kr)
        if delta < -0.01:
            return finish(_auto_skip(state, device_id, mode, "sensor_drop", now_ts, period))
        # Dagsdelta: inom samma dygn får månaden inte hoppa mer än dygnstaket;
        # över dygnsgränser skalas taket med antalet dygn sedan förra observationen
        # (motorn kan ha varit nere), men aldrig mer än dygnstak per dygn.
        try:
            days_gap = max(1, (_dt.date.fromisoformat(today)
                               - _dt.date.fromisoformat(prev_day)).days) if prev_day else 1
        except ValueError:
            days_gap = 1
        if delta > AUTO_JUMP_CAP_KR * days_gap:
            return finish(_auto_skip(state, device_id, mode, "implausible_jump", now_ts, period))
    elif prev_month and prev_month != period:
        # Månadsskifte: månadssensorn ska ha nollställts. Första dygnet ska
        # den ligga i nivå med dagssensorn. Var motorn nere över skiftet och
        # första observationen kommer senare gäller samma sak baklänges:
        # innehåller månadssiffran fortfarande förra månadens total
        # (månad - idag >= förra månadens sista värde) är den inte nollställd
        # och förra månadens kronor bokförs aldrig som den nya månadens.
        if str(today)[8:10] == "01" and month_kr > today_kr + 1.0:
            return finish(_auto_skip(state, device_id, mode, "month_not_reset", now_ts, period))
        if (prev_month_kr is not None and float(prev_month_kr) > 1.0
                and month_kr - today_kr >= float(prev_month_kr) - 1.0):
            return finish(_auto_skip(state, device_id, mode, "month_not_reset", now_ts, period))

    # Manuell bokföring vinner: automatiken rör inte perioden alls.
    all_rows = ledger() if rows is None else rows
    if any(r.get("period") == period and r.get("device") == device_id
           and r.get("source") != AUTO_SOURCE for r in all_rows):
        result = _auto_skip(state, device_id, mode, "manual_wins", now_ts, period,
                            would=round(month_kr, 2))
        # Baslinjen uppdateras ändå, så en senare återgång till auto inte
        # ser ett falskt hopp.
        state[device_id].update(day=today, last_today_kr=round(today_kr, 2),
                                last_month_kr=round(month_kr, 2))
        result["changed"] = True
        return finish(result)

    # Punkt 23: tajmningsnyttan för samma paus/flytt är redan räknad i
    # styrningen (savings). Den dras av ersättningen - aldrig över
    # ersättningen själv - så samma krona inte räknas två gånger.
    # timing_overlap_kr=None betyder OKÄNT överlapp (batteriet i dag):
    # skuggberäkning visas märkt, men skarp bokföring vägras hellre än
    # att gissa 0 och dubbelräkna.
    if timing_overlap_kr is None and mode != "shadow":
        return finish(_auto_skip(state, device_id, mode, "overlap_unknown",
                                 now_ts, period, would=round(month_kr, 2)))
    overlap = min(month_kr, max(0.0, _num(timing_overlap_kr, 0, 1000000, 0.0)))
    credited = round(max(0.0, month_kr - overlap), 2)
    entry = {**prev, "mode": mode, "day": today, "period": period,
             "last_today_kr": round(today_kr, 2), "last_month_kr": round(month_kr, 2),
             "last_ts": float(now_ts), "reason": None, "reason_text": None,
             "would_book_kr": credited,
             "timing_overlap_kr": round(overlap, 2),
             "status": reading.get("status"), "sensor_reason": reading.get("reason"),
             "live_kr": reading.get("live_kr")}
    if mode == "shadow":
        entry["action"] = "shadow"
        entry["shadow"] = {**(prev.get("shadow") or {}), period: credited}
        changed = {k: v for k, v in entry.items() if k != "last_ts"} != \
            {k: v for k, v in prev.items() if k != "last_ts"}
        state[device_id] = entry
        return finish({"action": "shadow", "reason": None, "mode": mode,
                       "device": device_id, "period": period,
                       "would_book_kr": credited, "changed": changed})
    # Skarpt läge: samma period+enhet+källa uppdateras (dedupe/idempotent).
    # Oförändrat belopp skrivs inte om — motorn observerar varje minut.
    existing = next((r for r in all_rows if r.get("period") == period
                     and r.get("device") == device_id
                     and r.get("source") == AUTO_SOURCE), None)
    if (existing is not None
            and abs(float(existing.get("amount_kr") or 0) - month_kr) < 0.005
            and abs(float(existing.get("timing_overlap_kr") or 0) - overlap) < 0.005):
        new_rows, row = all_rows, existing
    else:
        new_rows, row = record_compensation(month_kr, AUTO_SOURCE, period,
                                            device_id=device_id, now_ts=now_ts,
                                            timing_overlap_kr=overlap,
                                            rows=None if rows is None else all_rows)
    entry["action"] = "booked"
    entry["booked"] = {**(prev.get("booked") or {}), period: row["credited_kr"]}
    changed = {k: v for k, v in entry.items() if k != "last_ts"} != \
        {k: v for k, v in prev.items() if k != "last_ts"}
    state[device_id] = entry
    return finish({"action": "booked", "reason": None, "mode": mode,
                   "device": device_id, "period": period,
                   "would_book_kr": credited,
                   "booked_kr": row["credited_kr"], "rows": new_rows,
                   "changed": changed})


# ---------- opt-in-text och installationsguide (UI) ----------

def opt_in_info(config=None, is_entitled=False) -> dict:
    """Vem/varför/till när, i klartext för opt-in-UI:t. 'Sannolikt'-märkningen och
    exklusiviteten står här så de inte kan tappas bort i frontendtext."""
    return {
        "who": "Tibber styr den valda bilen eller batteriet (Grid Rewards). EnergyWizard "
               "styr resten av huset — värme, spabad och lampor — med Tibber-priser.",
        "why": "Tibber pausar eller flyttar laddningen när elnätet behöver det och betalar "
               "ersättning för det. Två system får inte styra samma enhet samtidigt: "
               "Tibbers villkor kräver att deras styrning är ensam om enheten.",
        "until": "Tills du tar tillbaka styrningen, stänger av opt-in, eller tidsgränsen "
                 "du satt passerar — då går ägarskapet tillbaka av sig själv. Manuell "
                 "övertagning gäller alltid direkt och löper ut av sig själv.",
        "premium": "Utan registrering lämnar EnergyWizard Tibber-enheten helt i fred och "
                   "säkringsskyddet räknar ändå med dess uppmätta effekt. Med registrering "
                   "samordnar EnergyWizard resten av huset runt Grid Rewards, bevakar att "
                   "bilen hinner laddas till avfärd (sista timmen vinner EnergyWizard) och "
                   "bokför ersättningen som egen post i total nytta.",
        "likely_label": "Utan Home Assistant-sensorn nedan ser EnergyWizard bara att "
                        "laddningen avviker från det förväntade. Det märks alltid "
                        "'sannolikt extern styrning' — aldrig som bekräftat.",
        "no_password": "EnergyWizard lagrar aldrig ditt Tibber-lösenord.",
        "hacs_link": HACS_LINK,
        "guide": [
            "Standard utan installation: EnergyWizard upptäcker sannolik extern styrning "
            "ur laddningens avvikelse. Det räcker för samordning och avfärdsgaranti.",
            "För exakta siffror (bekräftad status och ersättning): installera "
            "homeassistant-tibber_grid_rewards i Home Assistant via HACS. Den finns inte "
            "i HACS standardkatalog, så länken lägger till den som custom repository.",
            "Starta om Home Assistant, lägg till integrationen och logga in hos Tibber "
            "där (inloggning + API-token sker i Home Assistant, aldrig i EnergyWizard).",
            "Peka sedan ut sensorerna för status och ersättning här, eller låt "
            "EnergyWizard föreslå dem ur entitetsnamnen.",
        ],
        "auto_booking": ("Ersättningen från Home Assistant-sensorn bokförs automatiskt "
                         "först när du uttryckligen slår på det. Tills dess kör den i "
                         "skuggläge: EnergyWizard räknar och visar vad som skulle "
                         "bokföras, utan att det påverkar total nytta. En manuell "
                         "bokföring för samma månad vinner alltid över automatiken."),
        "entitled": bool(is_entitled),
        "opt_in": bool((config or {}).get("opt_in")),
    }


def status(config, now_ts, is_entitled=False, detectors=None, ha=None) -> dict:
    """Status per enhet för webben/appen: ägare, varningar, detektion (premium),
    bekräftad HA-status (premium). Utan premium läses ingenting om Grid Rewards."""
    out = []
    conflicts = booking_sensor_conflicts(config, now_ts=now_ts)
    for d in (config or {}).get("devices") or []:
        owner = effective_owner(config, d["id"], now_ts)
        warning = homevolt_warning(d)
        if d["id"] in conflicts:
            warning = (warning + " " if warning else "") + (
                "Samma Tibber-sensor är vald för en annan enhet också: "
                "ersättningen bokförs bara för en enhet. Välj rätt sensor "
                "per enhet.")
        row = {"id": d["id"], "kind": d["kind"], "label": d["label"], "owner": owner,
               "until_ts": d.get("until_ts") if owner == d["owner"] else None,
               "may_write": owner in ("ew", "manual"),
               "warning": warning,
               # Överlämningstaket som skrevs vid senaste ägarskapsbyte (säkerhet,
               # visas även utan premium; None = inget tak skrivet än).
               "handover_cap_a": (handover_state().get(d["id"]) or {}).get("cap_a")}
        if is_entitled and owner == "tibber":
            det = (detectors or {}).get(d["id"])
            row["detection"] = det.status(now_ts) if det else {
                "active": False, "label": None, "since_ts": None, "confirmed": False}
            row["ha"] = (ha or {}).get(d["id"]) or {"active": None, "compensation_kr": None,
                                                    "power_w": None, "confirmed": False}
        out.append(row)
    mode = (config or {}).get("auto_booking")
    auto = {"mode": mode if mode in AUTO_MODES else AUTO_DEFAULT,
            "shadow": (mode if mode in AUTO_MODES else AUTO_DEFAULT) == "shadow",
            "devices": auto_state() if is_entitled else {}}
    return {"opt_in": bool((config or {}).get("opt_in")), "entitled": bool(is_entitled),
            "devices": out, "auto_booking": auto,
            "ledger_total_kr": ledger_total_kr() if is_entitled else None}
