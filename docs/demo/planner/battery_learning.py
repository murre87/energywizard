"""
battery_learning.py - batteriplanen lär sig av hur DETTA batteri och DETTA hus faktiskt beter sig.

Planen (battery_plan.py) börjar med värdena i house_config.yaml. Ur historiken i sensor_log
lär sig EnergyWizard sedan, och skärper planen dag för dag:

  verkningsgrad + kapacitet  Hur många kWh som går IN per procent laddning (k_in) och kommer UT
                             per procent urladdning (k_out). Tur-och-retur-verkningsgraden är
                             k_out / k_in och den användbara kapaciteten 100 x sqrt(k_in x k_out).
  hållen effekt              75:e percentilen av kvartsmedel. Planen använder den som
                             reservvärde när riktningens effekt inte är konfigurerad.
  laddkurva nära fullt       Uppmätt laddeffekt i 5 %-steg från 80 % laddnivå, bara från
                             minuter då huset samtidigt exporterade - batteriet erbjöds mer
                             än det tog, så den låga effekten är batteriets egen avtrappning
                             och inte brist på sol. Planen kapas till kurvan nära fullt.
  evidensgrind               Kalibrerad verkningsgrad/kapacitet används först när passen
                             spänner över minst två dagar, är samstämmiga med varandra och
                             laddnivån rör sig åt samma håll som effekten. Annars gäller
                             konfigurerade värden och orsaken visas - fel entitet, tecken
                             eller klocka ska aldrig bli en tyst felkalibrering.
  solprognosens fel per timme  Faktisk solproduktion / prognos per timme på dygnet - rättar nästa
                             plans solprognos (molnig morgon pga. dalgång, skugga på eftermiddagen...).
  uppmätt besparing          Vad elen hade kostat UTAN batteriet minus vad den kostade, minut för minut
                             (nätet utan batteri = uppmätt nät - batteriets effekt).

Inlärt används bara när det finns tillräckligt med data och värdena är fysiskt rimliga
(FTW:s princip: inlärda modeller är råd, inte sanning - en ung eller drivande modell får aldrig
köra över mätning eller konfigurerade gränser). Annars används configens värden.

Rena funktioner testas i tests/test_battery_learning.py; learn_from_db() läser databasen.
"""

from local_sql import local_sql
import math
from datetime import datetime

MIN_SEGMENTS = 3            # minst så många laddnings- resp. urladdningspass innan verkningsgrad/kapacitet används
MIN_SEGMENT_SOC = 5.0       # ett pass räknas om laddnivån ändrats minst så här många procent
MIN_SOLAR_HOURS = 5         # minst så många mätta timmar per timme-på-dygnet för solrättningen
EFF_BOUNDS = (0.70, 0.98)
CAP_BOUNDS = (0.5, 1.3)     # inlärd kapacitet får vara 50-130 % av den konfigurerade
POWER_BOUNDS = (0.3, 1.5)   # kort historik: hållen effekt får vara 30-150 % av databladet
POWER_FLOOR_SOLID = 0.15    # med minst SOLID_POWER_QUARTERS kvartar får en verkligt lägre effekt igenom (#251)
QUARTER_S = 900.0
MIN_QUARTER_SAMPLES = 3     # en enstaka topp bildar ingen kvart
MIN_POWER_QUARTERS = 4      # minst en timmes laddkvartar innan effekten ens räknas
SOLID_POWER_QUARTERS = 8    # två timmar: då är 15 %-golvet tillåtet (Solis som håller 2,5 kW mot 11 kW i databladet)
POWER_PCTL = 75             # kvartar under den här percentilen får inte styra; toppar över den heller inte
SOLAR_BOUNDS = (0.3, 2.0)
CALIBRATION_MIN_DAYS = 2        # passen ska spänna över minst så många dagar (en enda dags felkalibrering räcker inte)
CALIBRATION_MAX_SPREAD = 0.35   # (övre-undre kvartil)/median per riktning; spretigare pass = inte samstämmiga
TAPER_BANDS = (80, 85, 90, 95)  # laddnivåband (%) där avtrappningen mäts
TAPER_MIN_SAMPLES = 5           # minuter med export i bandet innan kurvan används
TAPER_EXPORT_W = 200.0          # huset exporterar minst så här mycket: batteriet erbjöds mer än det tog
TAPER_MAX_RATIO = 0.85          # bara verklig avtrappning (under 85 % av normal laddeffekt) kapas i planen

# Mätningens betydelse, inte drivrutinsfilens innehåll (FTW #2088: 25 dagars lastinlärning
# nollställdes för att ett Lua-skript ändrats). Inlärningen nycklas på vad kolumnerna i
# sensor_log BETYDER: battery_power_w i watt med + = laddar, battery_soc i procent,
# pv_power_w/net_power i watt med + net = köper. En drivrutins- eller imageuppdatering som
# inte ändrar betydelsen ska aldrig nollställa inlärningen. Ändras betydelsen (tecken, enhet,
# kolumn) höjs revisionen här i samma PR, och merge_previous() loggar varför den gamla
# inlärningen då inte längre får fylla i luckor.
MEASUREMENT_REVISION = "battery-power-w-pos-charge/soc-pct/pv-w/net-w-pos-buy-v1"
SETTING_MODEL = "battery_learning_model"   # sista goda modellen i ew_settings (överlever omstart/uppdatering)
MODEL_MAX_AGE_DAYS = 30                    # äldre sparad modell återställs inte (batteribyte m.m.)


def _median(v):
    s = sorted(v)
    if not s:
        return None
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def _pct(v, p):
    s = sorted(v)
    return s[max(0, min(len(s) - 1, int(round(p / 100.0 * (len(s) - 1)))))] if s else None


def _positive_kw(configured, key):
    """W i config -> kW, eller None om nyckeln saknas, är 0 eller inte är ett tal."""
    try:
        v = float(configured.get(key))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or v <= 0:
        return None
    return v / 1000.0


def sustained_quarter_kw(samples, sign):
    """Medeleffekt per kvart där batteriet faktiskt laddar (sign > 0) eller laddar ur (sign < 0).

    En kvart räknas bara om minst MIN_QUARTER_SAMPLES prover ligger i den och medelvärdet
    är över 150 W. Enstaka toppar inuti kvarten drar upp medelvärdet lite, inte till toppen.
    Returnerar positiva kW. Historiken är rullande (learn_from_db, 21 dygn): några långsamma
    kvartar, till exempel tappade skrivningar, sänker inte percentilen så länge de flesta
    laddkvartarna var snabbare. Värdet räknas om, det sparas inte som en permanent sänkning.
    """
    buckets = {}
    for sample in samples or []:
        ts, p = sample[0], sample[2]
        if ts is None or p is None:
            continue
        try:
            ts, p = float(ts), float(p)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(ts) or not math.isfinite(p):
            continue
        buckets.setdefault(int(ts // QUARTER_S), []).append(p)
    out = []
    for powers in buckets.values():
        if len(powers) < MIN_QUARTER_SAMPLES:
            continue
        mean = sum(powers) / len(powers)
        if sign > 0 and mean > 150:
            out.append(mean / 1000.0)
        elif sign < 0 and mean < -150:
            out.append(-mean / 1000.0)
    return out


def _segments_detailed(samples, min_w=150.0, max_gap_s=300.0):
    """Som segments(), men varje pass bär dag och laddnivåer - evidensgrinden och
    motstridighetsdiagnostiken behöver dem. Pass där laddnivån rör sig MOT effekten
    (laddar men nivån sjunker) tas med här och räknas som varning, aldrig som kalibrering."""
    out, cur = [], None
    prev = None
    for sample in samples or []:
        ts, soc, p = sample[0], sample[1], sample[2]
        if soc is None or p is None:
            prev = None
            continue
        direction = "in" if p > min_w else "out" if p < -min_w else None
        if prev is not None:
            dt = ts - prev[0]
            if dt > max_gap_s or direction is None or (cur and cur["dir"] != direction):
                if cur:
                    out.append(cur)
                cur = None
            if direction and dt <= max_gap_s:
                if cur is None:
                    cur = {"dir": direction, "kwh": 0.0, "soc0": prev[1], "soc1": soc,
                           "day": int(prev[0] // 86400)}
                cur["kwh"] += abs(p) * dt / 3.6e6
                cur["soc1"] = soc
        prev = (ts, soc, p)
    if cur:
        out.append(cur)
    return [c for c in out if abs(c["soc1"] - c["soc0"]) >= MIN_SEGMENT_SOC and c["kwh"] > 0.05]


def segments(samples, min_w=150.0, max_gap_s=300.0):
    """samples = [(ts_sekunder, soc_pct, power_w)] i tidsordning (+ = laddar). Delar upp i sammanhängande
    laddnings- och urladdningspass och returnerar [(riktning, kWh_AC, delta_soc)]."""
    return [(c["dir"], c["kwh"], abs(c["soc1"] - c["soc0"]))
            for c in _segments_detailed(samples, min_w, max_gap_s)
            if (c["soc1"] - c["soc0"]) * (1 if c["dir"] == "in" else -1) > 0]


def _spread(values):
    """(övre-undre kvartil)/median - hur samstämmiga passen i en riktning är. None utan underlag."""
    if len(values) < 3:
        return None
    med = _median(values)
    if not med:
        return None
    return (_pct(values, 75) - _pct(values, 25)) / med


def charge_taper(samples, reference_kw):
    """Laddkurva nära fullt: {band_%: kW} ur minuter då huset exporterade samtidigt som
    batteriet laddade (samples = [(ts, soc, power_w, net_w)], net + = köper). Exporten är
    beviset att batteriet erbjöds mer än det tog - utan den kan låg effekt lika gärna vara
    lite sol eller en gräns någon annan satt, och då lär vi oss ingenting. Bara band med
    verklig avtrappning mot reference_kw tas med, och kurvan tvingas monotont fallande."""
    if not reference_kw or reference_kw <= 0:
        return {}
    by_band = {}
    for sample in samples or []:
        if len(sample) < 4:
            continue
        _ts, soc, p, net = sample[0], sample[1], sample[2], sample[3]
        if soc is None or p is None or net is None or p <= 150.0 or net >= -TAPER_EXPORT_W:
            continue
        band = int(soc // 5) * 5
        if band in TAPER_BANDS:
            by_band.setdefault(band, []).append(p / 1000.0)
    out, ceiling = {}, None
    for band in TAPER_BANDS:
        vals = by_band.get(band) or []
        if len(vals) < TAPER_MIN_SAMPLES:
            continue
        kw = _median(vals)
        if kw is None or kw >= TAPER_MAX_RATIO * reference_kw:
            continue
        ceiling = kw if ceiling is None else min(ceiling, kw)
        out[band] = round(ceiling, 2)
    return out


def learn(samples, solar_pairs, configured):
    """samples: se segments(). solar_pairs: [(timme_på_dygnet, prognos_W, faktisk_W)] per timme.
    configured: house_config.battery_settings(). Returnerar inlärt + vad som faktiskt får användas."""
    detailed = _segments_detailed(samples)
    against = [c for c in detailed
               if (c["soc1"] - c["soc0"]) * (1 if c["dir"] == "in" else -1) <= 0]
    good = [c for c in detailed
            if (c["soc1"] - c["soc0"]) * (1 if c["dir"] == "in" else -1) > 0]
    ks = {d: [c["kwh"] / abs(c["soc1"] - c["soc0"]) for c in good if c["dir"] == d]
          for d in ("in", "out")}
    k_in, k_out = _median(ks["in"]), _median(ks["out"])
    n_in, n_out = len(ks["in"]), len(ks["out"])
    days = len({c["day"] for c in good})
    learned = {"segments_in": n_in, "segments_out": n_out, "calibration_days": days,
               "segments_against_power": len(against)}
    use = {}
    if k_in and k_out and n_in >= MIN_SEGMENTS and n_out >= MIN_SEGMENTS:
        eff = k_out / k_in
        cap = 100.0 * math.sqrt(k_in * k_out)
        learned.update(efficiency=round(eff, 3), capacity_kwh=round(cap, 2))
        # Evidensgrind: uppmätt är inte samma som bevisat. Pass på en enda dag, spretiga
        # pass eller laddnivå som rör sig mot effekten (fel entitet/tecken/klocka) får
        # aldrig ersätta konfigurerade värden - orsaken sparas så den kan visas ärligt.
        reasons = []
        if days < CALIBRATION_MIN_DAYS:
            reasons.append("one_day")
        if any((_spread(v) or 0) > CALIBRATION_MAX_SPREAD for v in ks.values()):
            reasons.append("inconsistent")
        if against:
            reasons.append("soc_against_power")
        learned["calibration_reasons"] = reasons
        if not reasons:
            if EFF_BOUNDS[0] <= eff <= EFF_BOUNDS[1]:
                use["efficiency"] = round(eff, 3)
            cfg_cap = configured.get("capacity_kwh")
            if cfg_cap and CAP_BOUNDS[0] * cfg_cap <= cap <= CAP_BOUNDS[1] * cfg_cap:
                use["capacity_kwh"] = round(cap, 2)

    nameplate = _positive_kw(configured, "max_power_w") or 5.0
    for key, sign, cap_key in (("charge_kw", 1, "max_charge_w"), ("discharge_kw", -1, "max_discharge_w")):
        vals = sustained_quarter_kw(samples, sign)
        learned[f"{key}_quarters"] = len(vals)
        cap = _positive_kw(configured, cap_key)
        if len(vals) < MIN_POWER_QUARTERS:
            continue
        v = _pct(vals, POWER_PCTL)
        learned[key] = round(v, 2)
        floor = POWER_FLOOR_SOLID if len(vals) >= SOLID_POWER_QUARTERS else POWER_BOUNDS[0]
        if floor * nameplate <= v <= POWER_BOUNDS[1] * nameplate:
            use[key] = cap if cap is not None else round(v, 2)

    taper = charge_taper(samples, learned.get("charge_kw") or nameplate)
    if taper:
        learned["charge_taper_kw"] = taper
        use["charge_taper_kw"] = taper

    by_hour = {}
    for h, fc, act in solar_pairs or []:
        if fc is not None and act is not None and fc > 200:
            by_hour.setdefault(int(h), []).append((float(fc), float(act)))
    factors = {}
    for h, pairs in by_hour.items():
        if len(pairs) >= MIN_SOLAR_HOURS:
            f = sum(a for _, a in pairs) / sum(fc for fc, _ in pairs)
            factors[h] = round(max(SOLAR_BOUNDS[0], min(SOLAR_BOUNDS[1], f)), 2)
    learned["solar_factor"] = factors
    if factors:
        use["solar_factor"] = factors
    return {"learned": learned, "use": use, "measurement_revision": MEASUREMENT_REVISION}


def median_load_profile(rows, min_days=3):
    """rows = [(veckodag, timme, kW)] - en rad per timme och dag. Median per (veckodag, timme).
    Effektvaktens profil (learning.get_base_load_profile) är 85:e percentilen - medvetet försiktig för
    att inte slå i effekttaket. För batteriplanen överskattar den lasten; medianen ger en ärligare
    förväntan (samma erfarenhet som flera andra hemmabyggen rapporterat)."""
    by = {}
    for dow, hour, kw in rows or []:
        if kw is not None:
            by.setdefault((int(dow), int(hour)), []).append(float(kw))
    return {k: round(_median(v), 3) for k, v in by.items() if len(v) >= min_days}


def low_load_profile(rows, percentile=10, min_samples=7):
    """rows = [(veckodag, timme, kW)] hourly house load -> {hour: kW}.

    The empty-house load for away mode: a low percentile of what this house
    actually drew at that hour, never an invented zero. Only positive
    samples count (a zero hour is missing/export-covered data, not proof
    the house drew nothing), and an hour needs a week of samples before it
    is used. Hours without enough evidence are absent, not guessed.
    """
    by = {}
    for _dow, hour, kw in rows or []:
        try:
            hour, kw = int(hour), float(kw)
        except (TypeError, ValueError):
            continue
        if 0 <= hour <= 23 and math.isfinite(kw) and kw > 0:
            by.setdefault(hour, []).append(kw)
    return {h: round(_pct(v, percentile), 3)
            for h, v in by.items() if len(v) >= min_samples and _pct(v, percentile) > 0}


# Plan mot utfall: planens dygnsprognos för förbrukning och sol jämförs med det som sedan mättes.
# Ett systematiskt fel blir en rättningsfaktor - bara när det finns underlag nog, och inom gränser,
# så att en enstaka konstig vecka (semester, snö på panelerna) aldrig vänder planen helt.
OUTCOME_MIN_LOAD = 3 * 96          # minst tre dygns kvartar
OUTCOME_MIN_SOLAR = 40             # minst 40 soliga kvartar (prognos över 0,1 kW)
OUTCOME_BOUNDS = {"load": (0.8, 1.25), "solar": (0.7, 1.2)}


def outcome_bias(pairs, kind):
    """pairs = [(prognos_kW, uppmätt_kW)] per kvart. Kvot uppmätt/prognos (summor, inte snitt av kvoter -
    tål kvartar nära noll). None om underlaget är för litet. Returnerar (kvot, använd_kvot_eller_None, n)."""
    lo, hi = OUTCOME_BOUNDS[kind]
    floor = 0.1 if kind == "solar" else 0.0
    ok = [(float(p), float(a)) for p, a in pairs or [] if p is not None and a is not None and p > floor and a >= 0]
    need = OUTCOME_MIN_SOLAR if kind == "solar" else OUTCOME_MIN_LOAD
    if len(ok) < need or sum(p for p, _ in ok) <= 0:
        return None, None, len(ok)
    ratio = sum(a for _, a in ok) / sum(p for p, _ in ok)
    use = round(max(lo, min(hi, ratio)), 3)
    return round(ratio, 3), (use if abs(use - 1.0) >= 0.03 else None), len(ok)     # under 3 % fel: rör inget


def planning_kw(settings, direction):
    """Use configured directional power, then learned power, then nameplate."""
    key = "charge_kw" if direction == "charge" else "discharge_kw"
    cap_key = "max_charge_w" if direction == "charge" else "max_discharge_w"
    cap = _positive_kw(settings, cap_key)
    measured = settings.get("measured_" + key)         # nattens effekttest (battery_power_test.py), giltigt i 7 dygn
    if measured:
        return min(cap, float(measured)) if cap is not None else float(measured)
    if cap is not None:
        return cap
    learned = settings.get(key)
    if learned:
        return float(learned)
    return _positive_kw(settings, "max_power_w") or 5.0


def merge_previous(previous, new):
    """Ny inlärning + förra modellen -> (modell, loggrad eller None).

    Samma mätbetydelse (revision): värden den nya inlärningen saknar - för tunn historik
    efter en drivrutins-/imageuppdatering, en omdöpt entitet, en rensad historik - fylls i
    från förra modellen i stället för att tyst nollställas till configens värden. Ny data
    vinner alltid per nyckel. Ändrad revision: förra modellen får INTE fylla i (den lärdes
    på en annan betydelse) och orsaken loggas. Loggraden är för driftloggen, inte användartext.
    """
    prev_use = (previous or {}).get("use") or {}
    if not prev_use:
        return new, None
    prev_rev = (previous or {}).get("measurement_revision")
    if prev_rev != MEASUREMENT_REVISION:
        return new, (f"inlärningens mätbetydelse ändrad ({prev_rev or 'okänd'} -> "
                     f"{MEASUREMENT_REVISION}): förra modellen används inte, lär om från historiken")
    use = dict(new.get("use") or {})
    kept = [k for k in prev_use if k not in use]
    if (new.get("learned") or {}).get("calibration_reasons"):
        # Evidensgrinden sa nej till den nya kalibreringen (en dag, spretiga pass eller
        # laddnivå mot effekten). Då får förra modellens verkningsgrad/kapacitet inte
        # smyga tillbaka genom luckfyllningen - konfigurerade värden gäller tills bevisen håller.
        kept = [k for k in kept if k not in ("efficiency", "capacity_kwh")]
    if not kept:
        return new, None
    for k in kept:
        use[k] = prev_use[k]
    merged = dict(new, use=use, kept_from_previous=sorted(kept))
    return merged, (f"ny inlärning saknar {', '.join(sorted(kept))} (för tunn historik just nu): "
                    f"behåller förra modellens värden, samma mätbetydelse {MEASUREMENT_REVISION}")


def model_to_dict(model, now=None):
    """Modellen som JSON-säker dict för ew_settings, med revision och tidpunkt."""
    use = dict((model or {}).get("use") or {})
    if not use:
        return None
    if isinstance(use.get("solar_factor"), dict):
        use["solar_factor"] = {str(h): v for h, v in use["solar_factor"].items()}
    if isinstance(use.get("charge_taper_kw"), dict):
        use["charge_taper_kw"] = {str(b): v for b, v in use["charge_taper_kw"].items()}
    if isinstance(use.get("load_profile"), dict):
        use["load_profile"] = {f"{dow},{hour}": v for (dow, hour), v in use["load_profile"].items()}
    if isinstance(use.get("away_load_profile"), dict):
        use["away_load_profile"] = {str(h): v for h, v in use["away_load_profile"].items()}
    return {"measurement_revision": MEASUREMENT_REVISION,
            "saved_at": (now or datetime.now()).isoformat(),
            "use": use, "learned": (model or {}).get("learned") or {}}


def model_from_dict(data, now=None):
    """Sparad modell tillbaka, eller None: fel revision, för gammal eller trasig form
    återställs aldrig tyst - då lärs det om från historiken som förut."""
    if not isinstance(data, dict) or data.get("measurement_revision") != MEASUREMENT_REVISION:
        return None
    try:
        saved = datetime.fromisoformat(data["saved_at"])
        age_days = ((now or datetime.now()) - saved.replace(tzinfo=None)).total_seconds() / 86400.0
        if not 0 <= age_days <= MODEL_MAX_AGE_DAYS:
            return None
        use = dict(data.get("use") or {})
        if isinstance(use.get("solar_factor"), dict):
            use["solar_factor"] = {int(h): float(v) for h, v in use["solar_factor"].items()}
        if isinstance(use.get("charge_taper_kw"), dict):
            use["charge_taper_kw"] = {int(b): float(v) for b, v in use["charge_taper_kw"].items()
                                      if int(b) in TAPER_BANDS and float(v) > 0}
        if isinstance(use.get("load_profile"), dict):
            profile = {}
            for key, v in use["load_profile"].items():
                dow, hour = key.split(",")
                profile[(int(dow), int(hour))] = float(v)
            use["load_profile"] = profile
        if isinstance(use.get("away_load_profile"), dict):
            away_profile = {}
            for key, v in use["away_load_profile"].items():
                hour, kw = int(key), float(v)
                if 0 <= hour <= 23 and math.isfinite(kw) and kw > 0:
                    away_profile[hour] = kw
            use["away_load_profile"] = away_profile
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    if not use:
        return None
    return {"learned": data.get("learned") or {}, "use": use,
            "measurement_revision": MEASUREMENT_REVISION, "restored": True}


def apply(settings, model, power_test=None, now=None):
    """Configens batteriinställningar + det inlärda som klarat kontrollerna. power_test = senaste nattliga effekttestet
    (battery_power_test.SETTING_RESULT): ett giltigt uppmätt värde går före det inlärda, med
    PLANNING_FRACTION (90 %) som marginal - mätningen är ett ögonblick, planen ska hålla även en kall natt."""
    out = dict(settings)
    if power_test:
        import battery_power_test
        for direction, key in (("charge", "measured_charge_kw"), ("discharge", "measured_discharge_kw")):
            w = battery_power_test.measured_w(power_test, direction, now)
            if w:
                out[key] = w * battery_power_test.PLANNING_FRACTION / 1000.0
    use = (model or {}).get("use") or {}
    for k in ("efficiency", "capacity_kwh"):
        if k in use:
            out[k] = use[k]
    if "charge_kw" in use or "discharge_kw" in use:
        out["charge_kw"] = use.get("charge_kw")
        out["discharge_kw"] = use.get("discharge_kw")
    out["charge_taper_kw"] = use.get("charge_taper_kw") or {}
    out["solar_factor"] = use.get("solar_factor") or {}
    out["load_profile"] = use.get("load_profile") or {}
    out["away_load_profile"] = use.get("away_load_profile") or {}
    out["load_bias"] = use.get("load_bias") or 1.0
    out["solar_bias"] = use.get("solar_bias") or 1.0
    return out


def realized_saving(rows, buy_fn, sell_fn):
    """rows = [(dt_sekunder, net_power_w, battery_power_w, spot)] (+ net = köper, + batteri = laddar).
    Kostnad utan batteri minus kostnad med - uppmätt, inte planerat."""
    def cost(kw, h, spot):
        e = kw * h
        return e * buy_fn(spot) if e > 0 else e * sell_fn(spot)
    total = 0.0
    for dt, net, bat, spot in rows:
        if None in (net, bat, spot):
            continue
        h = min(dt, 300.0) / 3600.0
        total += cost((net - bat) / 1000.0, h, spot) - cost(net / 1000.0, h, spot)
    return round(total, 2)


def _power_phrase(use, learned, key, verb, unused):
    """'laddar med 2.5 kW', och både det använda och det inlärda när de skiljer sig (#251)."""
    used, got = use.get(key), learned.get(key)
    if used is None and got is None:
        return None
    if used is None:
        return f"{unused} {got:.1f} kW används inte"
    if got is not None and abs(float(used) - float(got)) >= 0.05:
        return f"{verb} {float(used):.1f} kW (inlärt {float(got):.1f})"
    return f"{verb} {float(used):.1f} kW"


def describe(model):
    """Kort mening om vad som lärts, för gränssnittet."""
    use = (model or {}).get("use") or {}
    lr = (model or {}).get("learned") or {}
    parts = []
    if "efficiency" in use:
        parts.append(f"verkningsgrad {use['efficiency'] * 100:.0f} %")
    if "capacity_kwh" in use:
        parts.append(f"användbar kapacitet {use['capacity_kwh']:.1f} kWh")
    charge = _power_phrase(use, lr, "charge_kw", "laddar med", "inlärt laddning")
    if charge:
        parts.append(charge)
    discharge = _power_phrase(use, lr, "discharge_kw", "laddar ur med", "inlärt urladdning")
    if discharge and ("(" in discharge or "används inte" in discharge):
        parts.append(discharge)
    taper = use.get("charge_taper_kw") or {}
    if taper:
        band = max(taper, key=lambda b: int(b))
        parts.append(f"laddar långsammare nära fullt ({float(taper[band]):.1f} kW vid {int(band)} %)")
    if use.get("solar_factor"):
        parts.append(f"solprognosen rättad för {len(use['solar_factor'])} timmar")
    if use.get("load_profile"):
        parts.append("husets förbrukning per timme (median)")
    for key, what in (("load_bias", "förbrukningen"), ("solar_bias", "solen")):
        if use.get(key):
            d = (use[key] - 1.0) * 100
            parts.append(f"planen mot utfallet: {what} blev {abs(d):.0f} % {'högre' if d > 0 else 'lägre'} än prognosen, "
                         f"planen räknar nu med det")
    need = max(0, MIN_SEGMENTS - min(lr.get("segments_in", 0), lr.get("segments_out", 0)))
    pending = f"Verkningsgraden lärs fortfarande - behöver {need} laddnings- och urladdningspass till." \
        if "efficiency" not in use and need else ""
    if not pending and "efficiency" not in use and lr.get("calibration_reasons"):
        pending = "Batterikalibreringen väntar på mer bevis innan uppmätta värden används."
    if not parts:
        return pending or "Lär sig fortfarande."
    return " · ".join(["Inlärt", *parts]) + "." + (" " + pending if pending else "")


# ---------------------------------------------------------------- databas (main.py)

def learn_from_db(engine, configured, days=21, *, as_of=None):
    """Läser historiken och lär. Returnerar {'learned', 'use', 'saving_yesterday_kr'}."""
    from sqlalchemy import text
    import nordpool
    if as_of is not None and (not isinstance(as_of, datetime) or as_of.utcoffset() is None):
        raise ValueError("History cutoff requires an offset-aware datetime")
    guard = " AND timestamp <= :cutoff" if as_of is not None else ""
    forecast_guard = " AND f.made_at <= :cutoff AND f.t_slot + interval '15 minutes' <= :cutoff" if as_of is not None else ""
    args = {"d": int(days), **({"cutoff": as_of} if as_of is not None else {})}
    with engine.connect() as c:
        rows = c.execute(text(f"""SELECT extract(epoch FROM timestamp), battery_soc, battery_power_w, net_power, price
                                 FROM sensor_log WHERE timestamp > now() - make_interval(days => :d)
                                   AND battery_soc IS NOT NULL {guard} ORDER BY timestamp"""), args).fetchall()
        solar = c.execute(text(local_sql(f"""SELECT extract(hour FROM timestamp AT TIME ZONE __EW_TIMEZONE__)::int,
                                         avg(solar_forecast_w), avg(pv_power_w)
                                  FROM sensor_log WHERE timestamp > now() - make_interval(days => :d)
                                    AND solar_forecast_w IS NOT NULL AND pv_power_w IS NOT NULL {guard}
                                  GROUP BY date_trunc('hour', timestamp), 1""")), args).fetchall()
        load = c.execute(text(local_sql(f"""SELECT extract(isodow FROM h)::int - 1, extract(hour FROM h)::int, kw FROM (
                                    SELECT date_trunc('hour', timestamp AT TIME ZONE __EW_TIMEZONE__) AS h,
                                           avg(GREATEST(0, COALESCE(house_consumption_w, net_power + COALESCE(pv_power_w, 0)
                                                - COALESCE(battery_power_w, 0))) / 1000.0
                                               - COALESCE(ev_power_kw, 0) - COALESCE(ev_carport_power_kw, 0)) AS kw
                                    FROM sensor_log WHERE timestamp > now() - interval '28 days' {guard} GROUP BY 1) t""")
                                 ), args).fetchall()
        y = c.execute(text(local_sql(f"""SELECT extract(epoch FROM timestamp), net_power, battery_power_w, price FROM sensor_log
                              WHERE timestamp >= (date_trunc('day', now() AT TIME ZONE __EW_TIMEZONE__) - interval '1 day') AT TIME ZONE __EW_TIMEZONE__
                                AND timestamp < date_trunc('day', now() AT TIME ZONE __EW_TIMEZONE__) AT TIME ZONE __EW_TIMEZONE__
                              {guard} ORDER BY timestamp""")), args).fetchall()
    f = lambda v: float(v) if v is not None else None
    samples = [(float(ts), f(soc), f(p), f(net)) for ts, soc, p, net, _ in rows]
    model = learn(samples, [(h, f(fc), f(a)) for h, fc, a in solar], configured)
    prof = median_load_profile([(d, h, max(0.0, f(kw) or 0.0)) for d, h, kw in load])
    model["learned"]["load_profile_hours"] = len(prof)
    if len(prof) >= 24:                     # minst ett dygns timmar täckta
        model["use"]["load_profile"] = prof
    # Bortalägets tomt-hus-last: låg percentil av samma uppmätta timmar.
    away_prof = low_load_profile([(d, h, f(kw)) for d, h, kw in load])
    model["learned"]["away_load_profile_hours"] = len(away_prof)
    if len(away_prof) >= 12:                # minst halva dygnet bevisat
        model["use"]["away_load_profile"] = away_prof
    yrows = []
    for i, (ts, net, bat, price) in enumerate(y):
        dt = (float(y[i + 1][0]) - float(ts)) if i + 1 < len(y) else 60.0
        yrows.append((dt, f(net), f(bat), f(price)))
    try:
        with engine.connect() as c:
            pairs = c.execute(text(f"""SELECT f.load_kw, f.solar_kw, a.load_kw, a.solar_kw FROM battery_plan_forecast f JOIN (
                    SELECT date_trunc('hour', timestamp) + floor(extract(minute FROM timestamp) / 15) * interval '15 minutes' AS q,
                           avg(GREATEST(0, COALESCE(house_consumption_w, net_power + COALESCE(pv_power_w, 0)
                                - COALESCE(battery_power_w, 0))) / 1000.0
                               - COALESCE(ev_power_kw, 0) - COALESCE(ev_carport_power_kw, 0)) AS load_kw,
                           avg(pv_power_w) / 1000.0 AS solar_kw
                    FROM sensor_log WHERE timestamp > now() - interval '14 days' {guard} GROUP BY 1) a ON a.q = f.t_slot
                WHERE f.t_slot > now() - interval '14 days' AND f.t_slot < now() - interval '15 minutes' {forecast_guard}"""), args).fetchall()
    except Exception:                      # tabellen finns först när en plan sparats
        pairs = []
    for kind, i in (("load", 0), ("solar", 1)):
        ratio, use_v, n = outcome_bias([(f(r[i]), f(r[i + 2])) for r in pairs], kind)
        model["learned"][f"{kind}_outcome_ratio"], model["learned"][f"{kind}_outcome_n"] = ratio, n
        if use_v is not None:
            model["use"][f"{kind}_bias"] = use_v
    # Igårs rader hör till samma dygn: nätnyttan räknas med det dygnets värde, inte dagens (#965).
    _yday = datetime.fromtimestamp(float(y[0][0]), nordpool.price_timezone()) if y else None
    model["saving_yesterday_kr"] = realized_saving(
        yrows, nordpool.full_buy_cost, lambda spot: nordpool.full_sell_income(spot, _yday)) if yrows else None
    return model
