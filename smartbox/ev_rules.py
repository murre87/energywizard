"""Per bil: får den ladda från köpt el, och finns det ett maxpris? (#427, #429, del av Emlbens förslag #420)

Sparas i ew_settings som ev_rules = {bil-id: {"grid": true/false, "max_price": kr/kWh eller null}}.
  - grid = false ("bara sol"): ingen planerad laddning från nätet, inte heller morgongolvet. Solladdning och
    "Ladda nu" (ett uttryckligt val) fungerar som vanligt.
  - max_price: planerade kvartar dyrare än så tas bort. Morgongolvet (50 % kl 06, en säkerhet) undantas.
Priset jämförs med spotpriset i samma skala som EnergyWizards prisgraf (elpriser-tabellen).

#426 (också #420): mål utan klar-tid.
  - open_soc: laddmål i % utan klar-tid. Gäller när veckoschemat inte har något påslaget mål. Planen räknar över alla
    kända priser (även morgondagens när de publicerats) men högst max_wait_h timmar framåt.
  - floor_soc: morgongolvet för bilen (standard 50 % kl 06, 0 = av). Med ett mål på 50 % och golvet på 50 % blir det
    alltid laddning före 06 - därför går golvet att sänka eller stänga av per bil.

#428 (också #420): solladdning per bil.
  - solar_soc: solladdningen slutar vid detta mål (t.ex. 80 %). Utan värde laddar solen upp till bilens egen
    laddgräns. Bilens laddgräns måste vara minst lika hög för att målet ska nås.
  - solar_start_kw: solladdningen startar först vid så stort överskott (kW ut på nätet), lägst 1,4 kW.
  - solar_balance_w: balanspunkt över mätaren under solladdning. 0 = noll export, +300 = tillåt 300 W köp,
    -300 = behåll 300 W export.

Ready-by (planner-lärdom 4, 2026-12-23): avgångstiden är standardfrågan
för en bil. Utan den gissade planeraren tyst (mål utan klar-tid inom
max_wait_h, morgongolv kl 06) och ett golv på 100 % gjorde att bilen
laddade direkt oavsett pris, utan att någon sade det.
  - ready_by: "TT:MM" ägaren svarat på frågan "När åker bilen oftast?",
    eller None. ready_asked: frågan har ställts en gång (svarat tid
    eller "ingen fast tid") - den ställs aldrig igen som tjat.
  - Utan svar gissar planeraren GUESS_READY_BY och märker det gissning
    överallt det visas (ready_source="guess"), aldrig som fakta.
  - Golv 100 % varnas: bilen laddar alltid direkt till fullt före
    morgonen, maxpris och billiga timmar hinner aldrig verka. Varningen
    har ett-trycksrättelse (golv 50 %) i UI; värdet ändras aldrig tyst.
"""
from local_sql import local_sql
from datetime import timedelta

FLOOR_DEFAULT = 50
GUESS_READY_BY = "07:00"   # gissning när ägaren inte svarat - märks alltid gissning
DEFAULT = {"grid": True, "max_price": None, "open_soc": None, "max_wait_h": 36, "floor_soc": FLOOR_DEFAULT,
           "solar_soc": None, "solar_start_kw": None, "solar_balance_w": 0,
           "ready_by": None, "ready_asked": False}


def _clean(rule) -> dict:
    out = dict(DEFAULT)
    if isinstance(rule, dict):
        if "grid" in rule:
            out["grid"] = bool(rule["grid"])
        mp = rule.get("max_price")
        try:
            mp = None if mp in (None, "") else float(mp)
        except (TypeError, ValueError):
            mp = None
        out["max_price"] = mp if mp is None or mp >= 0 else None
        out["open_soc"] = _num(rule.get("open_soc"), None, 20, 100)
        out["max_wait_h"] = _num(rule.get("max_wait_h"), 36, 6, 72)
        out["floor_soc"] = _num(rule.get("floor_soc"), FLOOR_DEFAULT, 0, 100)
        out["solar_soc"] = _num(rule.get("solar_soc"), None, 20, 100)
        out["solar_start_kw"] = _num(rule.get("solar_start_kw"), None, 1.4, 11)
        out["solar_balance_w"] = _num(rule.get("solar_balance_w"), 0, -2000, 2000)
        out["ready_by"] = _ready_by(rule.get("ready_by"))
        out["ready_asked"] = bool(rule.get("ready_asked")) or out["ready_by"] is not None
    return out


def _ready_by(v):
    """'7:05'/'07:05' -> '07:05', annars None. Ingen gissning här:
    ogiltigt eller tomt är inget svar."""
    try:
        h, m = str(v or "").strip().split(":")
        h, m = int(h), int(m)
    except (TypeError, ValueError):
        return None
    return f"{h:02d}:{m:02d}" if 0 <= h <= 23 and 0 <= m <= 59 else None


def ready_state(rule) -> dict:
    """Avgångstiden planeraren använder, med källa: ägarens svar
    ("user"), gissning ("guess") och om frågan återstår att ställa
    en gång ("ask": True bara tills ägaren svarat något)."""
    r = _clean(rule)
    if r["ready_by"]:
        return {"ready_by": r["ready_by"], "ready_source": "user", "ask": False}
    return {"ready_by": GUESS_READY_BY, "ready_source": "guess",
            "ask": not r["ready_asked"]}


def next_ready_dt(now, rule):
    """Nästa avgång (datetime) ur ready_state: ägarens tid eller
    gissningen, i morgon om dagens tid passerat. Returnerar
    (datetime, source) så anroparen kan märka en gissning som
    gissning i plan och UI."""
    from datetime import timedelta
    state = ready_state(rule)
    h, m = map(int, state["ready_by"].split(":"))
    dt = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if dt <= now:
        dt += timedelta(days=1)
    return dt, state["ready_source"]


def warnings(rule) -> list:
    """Varningar med ett-trycksrättelse, aldrig tysta ändringar.

    Golv 100 %: morgongolvet är en säkerhet som undantas maxpriset och
    planeras klart kl 06 - bilen laddar i praktiken alltid direkt till
    fullt, och billiga timmar/maxpris hinner aldrig verka. Rättelsen
    (golv 50 %) föreslås, ägaren trycker."""
    r = _clean(rule)
    out = []
    if r["floor_soc"] is not None and r["floor_soc"] >= 100 and r["grid"]:
        out.append({"code": "floor_100_charges_directly",
                    "fix": {"floor_soc": FLOOR_DEFAULT}})
    return out


def _num(v, default, lo, hi):
    try:
        v = None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return default
    if v is None:
        return default
    return min(max(v, lo), hi)


def open_until(now, max_wait_h, last_price_end=None):
    """Hur långt fram ett mål utan klar-tid planeras: till sista kända priset, högst max_wait_h timmar fram."""
    cap = now + timedelta(hours=float(max_wait_h or 36))
    if last_price_end is None:
        last_price_end = _last_price_end(now)
    if last_price_end is None:
        return cap
    return min(cap, last_price_end)


def _last_price_end(now):
    try:
        import logger
        with logger.get_db() as conn, conn.cursor() as cur:
            cur.execute(local_sql("SELECT MAX(time_start) AT TIME ZONE __EW_TIMEZONE__ FROM elpriser WHERE time_start > now()"))
            r = cur.fetchone()
        if r and r[0]:
            t = r[0] + timedelta(minutes=15)
            if now.tzinfo:
                from local_sql import installation_timezone
                return t.replace(tzinfo=installation_timezone()).astimezone(now.tzinfo)
            return t
    except Exception:
        pass
    return None


def get(car_id, settings=None) -> dict:
    """Regeln för en bil (standard: får ladda från nätet, inget maxpris)."""
    if settings is None:
        try:
            import ew_settings
            settings = ew_settings.load()
        except Exception:
            settings = {}
    return _clean((settings.get("ev_rules") or {}).get(car_id))


def all_rules(car_ids, settings=None) -> dict:
    return {c: get(c, settings) for c in car_ids}


def validate(rule) -> tuple[dict | None, str | None]:
    """För API:t: (ren regel, None) eller (None, felmeddelande)."""
    if not isinstance(rule, dict):
        return None, "Ogiltig regel"
    mp = rule.get("max_price")
    if mp not in (None, ""):
        try:
            mp = float(mp)
        except (TypeError, ValueError):
            return None, "Maxpriset ska vara ett tal"
        if not 0 <= mp <= 20:
            return None, "Maxpriset ska vara 0–20 kr/kWh"
    for key, lo, hi, msg in (("open_soc", 20, 100, "Laddmålet ska vara 20–100 %"), ("max_wait_h", 6, 72, "Väntetiden ska vara 6–72 timmar"),
                             ("floor_soc", 0, 100, "Morgongolvet ska vara 0–100 %"), ("solar_soc", 20, 100, "Solmålet ska vara 20–100 %"),
                             ("solar_start_kw", 1.4, 11, "Starttröskeln ska vara 1,4–11 kW"),
                             ("solar_balance_w", -2000, 2000, "Balanspunkten ska vara -2000–2000 W")):
        v = rule.get(key)
        if v in (None, ""):
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            return None, msg
        if not lo <= v <= hi:
            return None, msg
    if rule.get("ready_by") not in (None, "") and _ready_by(rule.get("ready_by")) is None:
        return None, "Avgångstiden ska skrivas TT:MM"
    return _clean(rule), None
