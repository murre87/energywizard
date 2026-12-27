"""
battery_plan.py - husbatteriets plan över dygnet (steg 3): när det lönar sig att ladda, spara
och ladda ur, givet elpriset, husets förväntade last, solprognosen och elbilens laddplan.

Dynamisk programmering över batteriets energi, kvart för kvart. För varje kvart prövas de
avsikter batteriet stöder:

  auto       självförbrukning: täcker husets underskott, tar upp solöverskott
  hold       tar upp solöverskott, laddar inte ur
  idle       varken laddar eller laddar ur
  charge     laddar med full effekt (även från nätet)
  discharge  laddar ur med full effekt (överskott säljs)

Kostnaden per kvart är nätköp × fullt köppris - försäljning × säljintäkt (nordpool.full_buy_cost /
full_sell_income, samma som resten av motorn). I en månad med elstöd är köppriset det fulla
köppriset minus stödet per kWh. Säljintäkten är oförändrad, så det lönar sig oftare att köpa på
en billig timme och sälja på en dyr. Timpriserna som värme, spabad och elbil rangordnar rörs inte.
Verkningsgraden räknas på vägen in och ut.
Energi kvar vid horisontens slut värderas till nästa laddnings kostnad (stilens percentil av
senaste veckans köppriser × urladdningsverkningsgrad, plan_from_db skickar den som
terminal_next_charge_buy) - annars skulle planen tömma batteriet bara för att horisonten tar slut.
Percentilen av bara de kvarvarande kvartarna duger inte: en kväll när morgondagens priser ännu
inte publicerats (~13:00) eller hämtningen misslyckats är alla kvarvarande timmar dyra, slutvärdet
blir dyrt och batteriet hamstrar i stället för att ladda ur på kvällens dyra timmar (FTW-lärdom).

Gränser: aldrig under reservnivån, aldrig över maxnivån, och aldrig urladdning medan elbilen är
planerad att ladda (töm inte batteriet i bilen - samma regel som battery_control.py).

Ren modul utan I/O, testas i tests/test_battery_plan.py. main.py bygger indata och sparar planen.
"""

import math
from battery_efficiency import resolve as resolve_efficiencies

import battery_learning

DT_H = 0.25                 # kvart

# Mjukt toppstraff (#781): kr per kWh nätimport över effekttariffens gräns i en kvart.
# En ny månadstopp kostar typiskt hundratals kr i trappsteget, så straffet ska slå
# arbitragevinster inom dygnet (~1 kr/kWh) med marginal, men aldrig vara en hård vägg:
# last som ändå spränger gränsen ska fortfarande kunna täckas så långt batteriet räcker.
DEFAULT_PEAK_PENALTY_SEK_PER_KWH = 5.0

# Planeringsstil (som FTW:s "planning style"): hur mycket planen litar på prognosen.
# Försiktig = räkna med mindre sol och mer förbrukning, och värdera energi kvar vid slutet högre
# (behåller mer i batteriet). Djärv = planera på prognosen som den är (tjänar mest när den stämmer).
# Säkerhetsgränserna (reservnivå, säkringsskydd, effekttak) är desamma i alla stilar.
PLAN_STYLES = {
    #               sol ×  last ×  percentil för slutvärdet
    "very_careful": (0.60, 1.25, 50),
    "careful":      (0.80, 1.10, 35),
    "balanced":     (1.00, 1.00, 25),
    "bold":         (1.00, 1.00, 15),
    "very_bold":    (1.05, 0.95, 5),
}
# Standard för nya hus och hus utan aktivt val (Emil 2026-12-24): prognoser slår fel åt
# båda håll, så planen räknar med lite mindre sol (x0,80) och lite mer last (x1,10).
# Ett aktivt val i webben (battery_plan_style) eller yaml (plan_style) rörs aldrig.
DEFAULT_STYLE = "careful"


def style_params(style):
    return PLAN_STYLES.get(style or DEFAULT_STYLE, PLAN_STYLES[DEFAULT_STYLE])
ACTIONS = ("auto", "hold", "idle", "charge", "discharge")

# Pågående laddning som ligger långt under det planen räknar med (#251, punkt 4).
# Schemat för resten av dygnet använder den uppmätta takten. Beställningen till
# batteriet sänks inte: en tillfällig begränsning ska inte bli det vi ber om.
LIVE_CHARGE_RATIO = 0.60
LIVE_CHARGE_MIN_SAMPLES = 3
LIVE_CHARGE_MIN_SPAN_S = 300.0
LIVE_CHARGE_MIN_W = 400.0
LIVE_CHARGE_ON_W = 150.0

# Marginal i planen: planera laddningen i en lägre takt än batteriet kan ta (säkringen, bilen och
# batteriets egen avtrappning gör att fulla effekten sällan håller), och föredra tidigare timmar när
# priserna är nästan lika. Planen blir då klar i god tid i stället för att räkna med att allt går perfekt.
# Beställningen till batteriet påverkas inte: den är fortfarande full effekt.
DEFAULT_CHARGE_MARGIN = 0.80          # planera med 80 % av laddeffekten
DEFAULT_EARLY_BIAS = 0.005            # kr per kWh och timme som laddning från nätet skjuts framåt


def _clamped(value, default, lo, hi):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return min(hi, max(lo, v)) if math.isfinite(v) else default


def live_charge_kw(planned_kw, samples):
    """kW som dygnets schema ska räkna med när en pågående laddning är långsammare än planen.

    samples = [(ts_sekunder, power_w)] med + som laddning, från ett fönster där planen redan
    laddar. Kräver minst tre prover över 150 W utspridda på fem minuter, och ett medel som
    ligger under 60 % av planned_kw men minst 400 W. Annars planned_kw, oförändrat.
    Höjer aldrig effekten och sparar inget: nästa plan räknar om från nya prover.
    """
    try:
        planned = float(planned_kw)
    except (TypeError, ValueError):
        return planned_kw
    if not math.isfinite(planned) or planned <= 0:
        return planned_kw
    pts = []
    for ts, power in samples or []:
        try:
            ts, power = float(ts), float(power)
        except (TypeError, ValueError):
            continue
        if math.isfinite(ts) and math.isfinite(power) and power > LIVE_CHARGE_ON_W:
            pts.append((ts, power))
    if len(pts) < LIVE_CHARGE_MIN_SAMPLES:
        return planned
    if max(t for t, _ in pts) - min(t for t, _ in pts) < LIVE_CHARGE_MIN_SPAN_S:
        return planned
    mean_w = sum(p for _, p in pts) / len(pts)
    if mean_w < LIVE_CHARGE_MIN_W or mean_w >= LIVE_CHARGE_RATIO * planned * 1000.0:
        return planned
    return round(min(planned, mean_w / 1000.0), 2)


def command_power_w(action, simulated_kw, command_kw, schedule_kw):
    """Watt att beställa nu. Schemat får räkna med en lägre hållen laddeffekt, men
    beställningen stannar på den inlärda eller konfigurerade effekten."""
    try:
        command, schedule = float(command_kw), float(schedule_kw)
    except (TypeError, ValueError):
        command = schedule = None
    if (action == "charge" and command and schedule and math.isfinite(command) and math.isfinite(schedule)
            and schedule + 0.05 < command):
        return command * 1000.0
    if simulated_kw is None:
        return None
    try:
        return abs(float(simulated_kw)) * 1000.0
    except (TypeError, ValueError):
        return None


def _battery_power(action, net_kw, pc, pd, standby_kw=0.01):
    """Batteriets AC-effekt (kW, + laddar) för en avsikt, före laddnivågränser."""
    if action == "auto":
        return max(-pd, min(pc, -net_kw))
    if action == "hold":
        return max(0.0, min(pc, -net_kw))
    if action == "idle":
        return 0.0
    if action == 'standby':
        return -standby_kw
    if action == "charge":
        return pc
    return -pd


def _step(soc, b_kw, lo, hi, eff_c, eff_d):
    """Ny energi (kWh) och faktisk batterieffekt efter att gränserna klippt den."""
    if b_kw >= 0:
        de = b_kw * DT_H * eff_c
        if soc + de > hi:
            de = max(0.0, hi - soc)
            b_kw = de / (DT_H * eff_c) if eff_c else 0.0
    else:
        de = b_kw * DT_H / eff_d
        if soc + de < lo:
            de = min(0.0, lo - soc)
            b_kw = de * eff_d / DT_H
    return soc + de, b_kw


def _cost(grid_kw, buy, sell):
    e = grid_kw * DT_H
    return e * buy if e > 0 else e * sell


def _peak_penalty(grid_kw, slot, rate):
    """Straff (kr) för nätimport över kvartens effekttariff-gräns (#781).

    slot["peak_limit_kw"] saknas/None/inf = ingen gräns den kvarten (effekttariff av),
    och då är straffet exakt 0 - befintligt beteende. Gränsen är redan nattviktad
    (capacity_tariff.slot_limit_kw) när den sätts i plan_from_db.
    """
    limit = slot.get("peak_limit_kw")
    if limit is None or not rate:
        return 0.0
    return rate * max(0.0, grid_kw - limit) * DT_H


def apply_import_discount(slots, now, rate):
    """Köppris minus elstödet per kWh, samma avdrag hela månaden. Säljpriset är orört.
    Kvartar i en annan månad behåller sitt köppris: den månadens snitt är inte det här."""
    try:
        rate = float(rate)
    except (TypeError, ValueError):
        return slots
    if not math.isfinite(rate) or rate <= 0:
        return slots
    from electricity_support import STOCKHOLM
    try:
        month = now.astimezone(STOCKHOLM).date().replace(day=1)
    except Exception:
        return slots
    out = []
    for slot in slots:
        buy = slot.get("buy")
        try:
            same = slot["t"].astimezone(STOCKHOLM).date().replace(day=1) == month
            adjusted = float(buy) - rate
        except (AttributeError, KeyError, TypeError, ValueError):
            same, adjusted = False, None
        if same and adjusted is not None and math.isfinite(adjusted):
            out.append({**slot, "buy": adjusted})
        else:
            out.append(slot)
    return out


def _taper_cap_kw(taper, soc_kwh, capacity_kwh):
    """Uppmätt laddkurva nära fullt (battery_learning.charge_taper): tak i kW vid den
    laddnivå kvarten börjar på, eller None. Bandnycklar kan vara int eller str (JSON)."""
    if not taper or not capacity_kwh:
        return None
    band = int((soc_kwh / capacity_kwh * 100.0) // 5) * 5
    value = taper.get(band, taper.get(str(band))) if isinstance(taper, dict) else None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value > 0 else None


def simulate(slots, soc0, actions, capacity, reserve, max_kwh, pc, pd, eff, cycle_cost=0.0,
             charge_wear_cost_sek_per_kwh=0.0, discharge_wear_cost_sek_per_kwh=0.0, *,
             charge_efficiency=None, discharge_efficiency=None, wear_ore_per_kwh=0.0,
             peak_penalty_sek_per_kwh=DEFAULT_PEAK_PENALTY_SEK_PER_KWH, charge_taper_kw=None):
    """Kör en given avsiktsserie och returnerar (kostnad, rader). Används för baslinjen."""
    eff_c, eff_d = resolve_efficiencies(eff, charge_efficiency, discharge_efficiency)
    soc, cost, rows = soc0, 0.0, []
    for s, a in zip(slots, actions):
        net = s["load_kw"] + s.get("ev_kw", 0.0) - s.get("solar_kw", 0.0)
        b = _battery_power(a, net, pc, pd)
        cap_kw = _taper_cap_kw(charge_taper_kw, soc, capacity)
        if cap_kw is not None and b > cap_kw:
            b = cap_kw
        if s.get("ev_kw", 0.0) > 0.1 and b < 0:
            b = 0.0
        previous_soc = soc
        soc, b = _step(soc, b, reserve, max_kwh, eff_c, eff_d)
        grid = net + b
        c = _cost(grid, s["buy"], s["sell"]) + cycle_cost * max(0.0, -b) * DT_H
        # Genomströmningsslitage (#801): öre per lagrad kWh som passerar, båda riktningarna.
        wear_rate = wear_ore_per_kwh / 100.0
        if charge_wear_cost_sek_per_kwh or wear_rate:
            c += max(0.0, soc - previous_soc) * (charge_wear_cost_sek_per_kwh + wear_rate)
        if discharge_wear_cost_sek_per_kwh or wear_rate:
            c += max(0.0, previous_soc - soc) * (discharge_wear_cost_sek_per_kwh + wear_rate)
        peak = _peak_penalty(grid, s, peak_penalty_sek_per_kwh)
        c += peak
        cost += c
        row = {"t": s["t"], "action": a, "soc_kwh": soc, "battery_kw": b, "grid_kw": grid, "cost": c}
        if s.get("peak_limit_kw") is not None and math.isfinite(s["peak_limit_kw"]):
            row["peak_limit_kw"] = s["peak_limit_kw"]
            row["peak_penalty_sek"] = peak
        rows.append(row)
    return cost, rows


def optimize(slots, soc0_kwh, capacity_kwh, reserve_kwh, max_kwh, charge_kw, discharge_kw,
             eff=0.9, allowed=ACTIONS, step_kwh=None, switch_cost=0.10, cycle_cost=0.0,
             terminal_pct=25, allow_export=True, charge_wear_cost_sek_per_kwh=0.0,
             discharge_wear_cost_sek_per_kwh=0.0, reversal_cost_sek=0.0, ev_mode="block",
             balance_target_kwh=0.0, balance_hold_slots=0, balance_deadline_slots=0,
             charge_efficiency=None, discharge_efficiency=None, standby_kw=0.01, balance_standby=False,
             grid_limit_kw=None, wear_ore_per_kwh=0.0,
             peak_penalty_sek_per_kwh=DEFAULT_PEAK_PENALTY_SEK_PER_KWH, early_bias=0.0,
             terminal_next_charge_buy=None, charge_taper_kw=None):
    """early_bias: kr per kWh och timme som laddning från nätet kostar extra för varje timme bort från nu.
    Bryter oavgjort mellan nästan lika billiga timmar till förmån för de tidigare, så planen börjar ladda
    så snart priset gått ner. Räknas bara i valet, aldrig i den redovisade kostnaden eller besparingen.
    ev_mode: vad batteriet får göra medan elbilen laddar - "block" (ladda inte ur alls, som förut),
    "offload" (Martins förslag 2026-11-07: täck bara husets egen förbrukning, aldrig bilen) eller "free" (även bilen).
    slots: [{'t', 'buy', 'sell', 'load_kw', 'solar_kw', 'ev_kw'}] (kvartar, i tidsordning).
    cycle_cost: kr per urladdad kWh - batteriets slitage (cellernas pris / livslängd i kWh). Planen
    laddar då bara ur när prisskillnaden täcker förluster OCH slitage.
    switch_cost: kr per lägesbyte - håller planen sammanhängande (färre skrivningar till
    växelriktarens flashminne) i stället för att jaga varje öre mellan kvartspriserna.
    Wear rates are SEK per stored kWh added/removed; reversal_cost_sek prices physical
    direction changes, including through idle. New wear rates are additive to cycle_cost;
    cost includes wear, as before. cycle_cost remains per discharged AC kWh.
    grid_limit_kw: högsta nätimport (kW) som huvudsäkringen tillåter (None = ingen gräns, som förut). Laddning från nätet
    kapas till det som blir över när husets last och elbilens planerade kvartar är avräknade, så planen aldrig räknar
    med laddning som säkringen inte ger plats för.
    wear_ore_per_kwh (#801): valfri slitagekostnad i öre per lagrad kWh genomströmning - räknas både vid
    laddning och urladdning, utöver cycle_cost/charge_/discharge_wear. 0 = av, exakt befintligt beteende.
    peak_penalty_sek_per_kwh (#781): mjukt straff per kWh nätimport över slot["peak_limit_kw"] (månadens
    effekttariff-gräns, redan nattviktad per kvart). Kvartar utan peak_limit_kw straffas aldrig, så med
    effekttariffen av är beteendet exakt som förut. Straffet gör att planen sparar reserv-SoC inför en
    förväntad höglasttopp i stället för att tömma batteriet på arbitrage före den.
    Returnerar {'rows': [...], 'cost': kr, 'baseline_cost': kr (bara auto), 'saving_kr': kr}."""
    if not slots or not capacity_kwh or capacity_kwh <= 0:
        return {"rows": [], "cost": 0.0, "baseline_cost": 0.0, "saving_kr": 0.0}
    for value in (cycle_cost, charge_wear_cost_sek_per_kwh, discharge_wear_cost_sek_per_kwh, reversal_cost_sek,
                  wear_ore_per_kwh, peak_penalty_sek_per_kwh):
        if not math.isfinite(value) or value < 0:
            raise ValueError("Battery wear and reversal costs must be finite and nonnegative")
    # Genomströmningsslitage är samma pris i båda riktningarna (#801).
    charge_wear_cost_sek_per_kwh += wear_ore_per_kwh / 100.0
    discharge_wear_cost_sek_per_kwh += wear_ore_per_kwh / 100.0
    peak_active = False
    for slot in slots:
        limit = slot.get("peak_limit_kw")
        if limit is None:
            continue
        if isinstance(limit, bool) or not isinstance(limit, (int, float)) or math.isnan(limit) or limit < 0:
            raise ValueError("peak_limit_kw must be a nonnegative number, inf or None")
        peak_active = peak_active or math.isfinite(limit)
    allowed = set(allowed)
    if 'standby' in allowed and (type(standby_kw) not in (int,float) or not math.isfinite(standby_kw) or not 0 < standby_kw <= .05):
        raise ValueError('Explicit standby power must be within (0, 0.05] kW')
    acts = [a for a in (*ACTIONS, 'standby') if a in allowed | {"auto"}]
    A = len(acts)
    # Previous mode and last physical direction (0=none, 1=charge, 2=discharge).
    # Idle/hold must not erase a reversal; auto can reverse without a mode change.
    # Keep the original A-state recurrence when reversal pricing is disabled.
    track_direction = reversal_cost_sek > 0
    direction_states = 3 if track_direction else 1
    P = A * direction_states
    # Optional maintenance automaton: pending, consecutive full quarters, done.
    # It is a requirement, not an arbitrage reward. The ordinary recurrence is
    # unchanged when disabled. A complete quarter must START and END at target.
    balancing = balance_target_kwh > 0
    if balancing and (not math.isfinite(balance_target_kwh) or
                      not reserve_kwh < balance_target_kwh <= capacity_kwh or
                      not isinstance(balance_hold_slots, int) or not 1 <= balance_hold_slots <= 16):
        raise ValueError("Invalid battery balancing target or hold duration")
    Q = balance_hold_slots + 1 if balancing else 1
    done = Q - 1
    deadline = min(len(slots), balance_deadline_slots or len(slots))
    if balancing and (not isinstance(deadline, int) or deadline < 1):
        raise ValueError("Invalid balancing deadline")
    P *= Q
    eff_c, eff_d = resolve_efficiencies(eff, charge_efficiency, discharge_efficiency)
    if type(balance_standby) is not bool:
        raise ValueError('Explicit standby dwell qualification required')
    standby_margin = standby_kw * balance_hold_slots * DT_H / eff_d if balancing and balance_standby else 0
    if balancing and balance_standby and ('standby' not in acts or standby_margin > capacity_kwh*.005):
        return {"rows": [], "cost": 0.0, "baseline_cost": 0.0, "saving_kr": 0.0, "balance_feasible": False}

    def dwell(energy, next_energy, power, action, phase):
        if balance_standby:
            floor = balance_target_kwh-standby_margin
            return (energy >= (floor if phase else balance_target_kwh)-1e-9
                    and next_energy >= floor-1e-9
                    and (action == 'standby' or power > 1e-9))
        return energy >= balance_target_kwh-1e-9 and next_energy >= balance_target_kwh-1e-9 and power >= -1e-9
    step = step_kwh or max(0.05, capacity_kwh / 100.0)
    lo, hi = max(0.0, reserve_kwh), min(capacity_kwh, max_kwh)
    # Stegen ska täcka hela kapaciteten, även när steget inte delar den jämnt
    # (litet batteri med 0,05-steget): annars saknar interpolationen nedan ett
    # övre steg att värdera den sista biten energi mot.
    n_states = int(math.ceil(capacity_kwh / step - 1e-9)) + 1
    idx = lambda e: max(0, min(n_states - 1, int(round(e / step))))

    def pos(e):
        """Exakt energi som (nedre stegindex, vikt mot steget ovanför), för interpolation."""
        x = max(0.0, min(n_states - 1.0, e / step))
        lower = int(math.floor(x))
        if lower >= n_states - 1:
            return n_states - 1, 0.0
        return lower, x - lower

    def future_value(future, e_pos, rounded_idx, fidx):
        """Framtidskostnaden för exakt energi, linjärt interpolerad mellan stegen (#749).

        Tillståndet som planen går vidare från är fortfarande det avrundade steget
        (radernas SOC visas så), men energin mellan stegen värderas i stället för
        att bli gratis eller försvinna vid avrundningen. Returnerar (värde, drift),
        där drift är skillnaden mot det avrundade stegets värde - den summeras längs
        den valda vägen så att saving_kr räknar med samma energi som valet gjorde.
        Är ett av stegen oändligt (balansering som inte hinner klart därifrån) går
        det inte att interpolera meningsfullt; då gäller det avrundade steget som
        förut, så balanseringens genomförbarhet ändras inte av värderingen.
        """
        lower, weight = e_pos
        rounded = future[rounded_idx][fidx]
        if not weight:
            return future[lower][fidx], 0.0
        vlo, vhi = future[lower][fidx], future[lower + 1][fidx]
        if not (math.isfinite(vlo) and math.isfinite(vhi)):
            return rounded, 0.0
        value = vlo + weight * (vhi - vlo)
        return value, value - rounded if math.isfinite(rounded) else 0.0

    # Energi kvar vid slutet värderas till NÄSTA LADDNINGS kostnad, inte till de kvarvarande
    # timmarnas pris: terminal_next_charge_buy är stilens percentil av senaste veckans köppriser
    # (plan_from_db), så en kvällshorisont med bara dyra timmar kvar (morgondagens priser ännu
    # inte publicerade) inte gör slutvärdet dyrt och batteriet hamstrande. Saknas den (äldre
    # anrop/tester) gäller som förut stilens percentil av horisontens köppriser - med medianen
    # blev värdet så högt en dag med dyr kväll att planen hellre hamstrade än använde batteriet.
    buys = sorted(s["buy"] for s in slots)
    horizon_buy = buys[min(len(buys) - 1, int(len(buys) * terminal_pct / 100))]
    if terminal_next_charge_buy is not None and math.isfinite(terminal_next_charge_buy):
        terminal_buy = max(0.0, float(terminal_next_charge_buy))
        terminal_source = "next_charge_history"
    else:
        terminal_buy = horizon_buy
        terminal_source = "horizon_percentile"
    terminal_value = terminal_buy * eff_d   # kr per kWh kvar vid slutet

    INF = float("inf")
    # State: energy index, previous mode and last nonzero physical direction.
    term = [-(i * step) * terminal_value for i in range(n_states)]
    future = [[term[i] if p % Q == done else INF for p in range(P)] for i in range(n_states)]
    choice = []
    for slot_index in range(len(slots) - 1, -1, -1):
        s = slots[slot_index]
        net = s["load_kw"] + s.get("ev_kw", 0.0) - s.get("solar_kw", 0.0)
        ev_on = s.get("ev_kw", 0.0) > 0.1
        # utfall per (energinivå, avsikt) är oberoende av förra avsikten - räkna en gång
        trans = []
        for i in range(n_states):
            soc = i * step
            row = []
            for a in acts:
                b = _battery_power(a, net, charge_kw, discharge_kw, standby_kw)
                cap_kw = _taper_cap_kw(charge_taper_kw, soc, capacity_kwh)
                if cap_kw is not None and b > cap_kw:
                    b = cap_kw
                if not allow_export and b < 0:
                    b = max(b, -max(0.0, net))        # bara husets egen förbrukning, ingen försäljning
                if grid_limit_kw is not None and b > 0 and net + b > grid_limit_kw:
                    b = max(0.0, grid_limit_kw - net)     # säkringen ger bara plats för det som blir över
                if ev_on and b < 0 and a != 'standby':
                    if ev_mode == "offload":
                        b = max(b, -max(0.0, s["load_kw"] - s.get("solar_kw", 0.0)))   # huset, inte bilen
                    elif ev_mode != "free":
                        if a == "discharge":
                            row.append(None)
                            continue
                        b = 0.0
                upper = max(hi, balance_target_kwh) if balancing else hi
                new, b = _step(soc, b, min(lo, soc), upper if soc <= upper else soc, eff_c, eff_d)
                if balancing and balance_standby and a == 'charge' and abs(b) < 1e-9:
                    row.append(None)  # Native charge at its ceiling cannot be an imaginary hold.
                    continue
                if a == 'standby' and abs(b + standby_kw) > 1e-9:
                    row.append(None)  # A fixed native reference cannot be clipped into imaginary zero power.
                    continue
                wear = cycle_cost * max(0.0, -b) * DT_H
                if charge_wear_cost_sek_per_kwh:
                    wear += max(0.0, new - soc) * charge_wear_cost_sek_per_kwh
                if discharge_wear_cost_sek_per_kwh:
                    wear += max(0.0, soc - new) * discharge_wear_cost_sek_per_kwh
                peak = _peak_penalty(net + b, s, peak_penalty_sek_per_kwh) if peak_active else 0.0
                x = new / step
                lower, weight = (0, 0.0) if x <= 0 else (n_states - 1, 0.0) if x >= n_states - 1 else (int(x), x - int(x))
                row.append((idx(new), b, net + b, _cost(net + b, s["buy"], s["sell"]) + wear + peak, wear, lower, weight, peak))
            trans.append(row)
        normal_trans = trans
        if balancing:
            # Once finished, use the ordinary clipped transitions, including
            # partial charging up to the daily ceiling (rather than dropping
            # a charge action simply because maintenance allowed a higher SOC).
            normal_trans = []
            for i, row in enumerate(trans):
                soc, normal_row = i * step, []
                for t in row:
                    if t is None:
                        normal_row.append(None)
                        continue
                    new, b = _step(soc, t[1], min(lo, soc), hi if soc <= hi else soc, eff_c, eff_d)
                    wear = (cycle_cost * max(0.0, -b) * DT_H + max(0.0, new - soc) * charge_wear_cost_sek_per_kwh
                            + max(0.0, soc - new) * discharge_wear_cost_sek_per_kwh)
                    peak = _peak_penalty(net + b, s, peak_penalty_sek_per_kwh) if peak_active else 0.0
                    x = new / step
                    lower, weight = (0, 0.0) if x <= 0 else (n_states - 1, 0.0) if x >= n_states - 1 else (int(x), x - int(x))
                    normal_row.append((idx(new), b, net + b, _cost(net + b, s["buy"], s["sell"]) + wear + peak, wear, lower, weight, peak))
                normal_trans.append(normal_row)
        hours_ahead = slot_index * DT_H
        surplus_kw = max(0.0, -net)

        def early(b):
            return early_bias * hours_ahead * max(0.0, b - surplus_kw) * DT_H if early_bias else 0.0
        # Utan balansering och riktningsprissättning beror framtidsindexet bara på
        # åtgärden, så interpolationen per (nivå, åtgärd) räknas en gång per kvart
        # i stället för en gång per föregående läge.
        interp = None
        if Q == 1 and not track_direction:
            interp = [[None if t is None else future_value(future, (t[5], t[6]), t[0], k)
                       for k, t in enumerate(row)] for row in trans]
        cur = [[INF] * P for _ in range(n_states)]
        ch = [[None] * P for _ in range(n_states)]
        ch_drift = [[0.0] * P for _ in range(n_states)]
        for i in range(n_states):
            for prev in range(P):
                mode_prev, phase = divmod(prev, Q)
                if balancing and slot_index >= deadline and phase != done:
                    continue
                best, arg, arg_drift = INF, None, 0.0
                for k in range(A):
                    t = (normal_trans if phase == done else trans)[i][k]
                    if t is None:
                        continue
                    next_phase = phase
                    if balancing:
                        at_target = dwell(i*step,t[0]*step,t[1],acts[k],phase)
                        next_phase = done if phase == done else min(done, phase + 1) if at_target else 0
                    if track_direction:
                        direction = 1 if t[1] > 1e-9 else 2 if t[1] < -1e-9 else 0
                        last_direction = mode_prev % 3
                        reversal = bool(direction and last_direction and direction != last_direction)
                        nxt_prev = k * 3 + (direction or last_direction)
                        fidx = nxt_prev * Q + next_phase
                        extra = (switch_cost if k != mode_prev // 3 else 0.0) + (reversal_cost_sek if reversal else 0.0)
                    else:
                        fidx = k * Q + next_phase
                        extra = switch_cost if k != mode_prev else 0.0
                    if interp is not None:
                        value, drift = interp[i][k]
                        c = t[3] + early(t[1]) + value + extra
                        if c < best - 1e-12:
                            best, arg, arg_drift = c, k, drift
                        continue
                    # future_value inlinad: det här är planerarens innersta loop.
                    lower, weight = t[5], t[6]
                    if weight:
                        vlo, vhi = future[lower][fidx], future[lower + 1][fidx]
                        if math.isfinite(vlo) and math.isfinite(vhi):
                            value = vlo + weight * (vhi - vlo)
                            rounded = future[t[0]][fidx]
                            drift = value - rounded if math.isfinite(rounded) else 0.0
                        else:
                            value, drift = future[t[0]][fidx], 0.0
                    else:
                        value, drift = future[lower][fidx], 0.0
                    c = t[3] + early(t[1]) + value + extra
                    if c < best - 1e-12:
                        best, arg, arg_drift = c, k, drift
                cur[i][prev], ch[i][prev], ch_drift[i][prev] = best, arg, arg_drift
        future = cur
        choice.append((ch, trans, normal_trans, ch_drift))
    choice.reverse()

    rows, i, prev = [], idx(soc0_kwh), acts.index("auto") * direction_states * Q
    if balancing and not math.isfinite(future[i][prev]):
        return {"rows": [], "cost": 0.0, "baseline_cost": 0.0, "saving_kr": 0.0, "balance_feasible": False}
    # Startenergin ligger också mellan steg: värdera den exakta, annars jämförs
    # planen (avrundad start) med baslinjen (exakt start i simulate) på olika energi.
    _, drift_total = future_value(future, pos(soc0_kwh), i, prev)
    last_direction = 0
    total = wear_total = reversal_total = peak_total = 0.0
    for s, (ch, trans, normal_trans, ch_drift) in zip(slots, choice):
        k = ch[i][prev]
        drift_total += ch_drift[i][prev]
        phase = prev % Q
        nxt, b, grid, c, wear, _lower, _weight, peak = (normal_trans if phase == done else trans)[i][k]
        peak_total += peak
        direction = 1 if b > 1e-9 else 2 if b < -1e-9 else 0
        reversal = bool(direction and last_direction and direction != last_direction)
        wear_total += wear
        reversal_total += reversal_cost_sek if reversal else 0.0
        total += c
        a = acts[k]
        maintenance = balancing and phase != done
        next_phase = (min(done, phase + 1) if dwell(i*step,nxt*step,b,acts[k],phase) else 0) if maintenance else phase
        # Ladda med fullt batteri / ladda ur vid reservnivån gör i praktiken ingenting - visa och
        # skicka det som "håll", så planen inte ser ut att ladda i timmar.
        if a in ("charge", "discharge") and abs(b) < 0.05 and "hold" in acts:
            a = "hold"
        holding = maintenance and dwell(i*step,nxt*step,b,acts[k],phase)
        if holding and abs(b) < 0.05 and "hold" in acts:
            a = "hold"  # Do not release to self-consumption during the dwell.
        rows.append({"t": s["t"], "action": a, "soc_kwh": nxt * step, "battery_kw": round(b, 3),
                     "grid_kw": round(grid, 3), "cost": c, "buy": s["buy"],
                     "wear_cost_sek": wear, "direction_reversal": reversal})
        if peak_active and s.get("peak_limit_kw") is not None and math.isfinite(s["peak_limit_kw"]):
            rows[-1]["peak_limit_kw"] = s["peak_limit_kw"]
            rows[-1]["peak_penalty_sek"] = peak
        if balancing:
            rows[-1]["balance"] = maintenance and (b > 0 or holding if balance_standby else b > 0 or i * step >= balance_target_kwh-1e-9)
            rows[-1]["balance_ceiling"] = maintenance
            rows[-1]["balance_hold"] = holding
        last_direction = direction or last_direction
        i, prev = nxt, (k * 3 + last_direction if track_direction else k) * Q + next_phase
    base_cost, base_rows = simulate(slots, soc0_kwh, ["auto"] * len(slots), capacity_kwh, lo, hi, charge_kw, discharge_kw, eff, cycle_cost,
                                    charge_wear_cost_sek_per_kwh, discharge_wear_cost_sek_per_kwh,
                                    charge_efficiency=charge_efficiency, discharge_efficiency=discharge_efficiency,
                                    peak_penalty_sek_per_kwh=peak_penalty_sek_per_kwh,
                                    charge_taper_kw=charge_taper_kw)
    # Rättvis jämförelse: värdera energin kvar vid slutet lika i båda.
    end_plan = rows[-1]["soc_kwh"] if rows else soc0_kwh
    end_base = base_rows[-1]["soc_kwh"] if base_rows else soc0_kwh
    base_reversals, last_direction = 0, 0
    for row in base_rows:
        b = row["battery_kw"]
        direction = 1 if b > 1e-9 else 2 if b < -1e-9 else 0
        base_reversals += int(bool(direction and last_direction and direction != last_direction))
        last_direction = direction or last_direction
    # drift_total värderar energin mellan stegen längs vägen (och vid starten);
    # cost och radkostnaderna är fortfarande bara energi + slitage, som förut.
    saving = (base_cost + base_reversals * reversal_cost_sek - end_base * terminal_value) - (total + reversal_total + drift_total - end_plan * terminal_value)
    result = {"rows": rows, "cost": total, "baseline_cost": base_cost, "saving_kr": round(saving, 2),
              "wear_cost_sek": wear_total, "reversal_cost_sek": reversal_total,
              "terminal_value_sek_per_kwh": round(terminal_value, 4),
              "terminal_value_source": terminal_source}
    if peak_active:
        result["peak_penalty_sek"] = peak_total
    return result


REASON = {
    "charge": "Planen: laddar nu på billig el inför dyrare timmar",
    "discharge": "Planen: laddar ur nu – dyr timme",
    "hold": "Planen: sparar batteriet till dyrare timmar",
    "idle": "Planen: batteriet vilar",
    "auto": "Planen: självförbrukning",
    "standby": "Planen: standby med liten urladdning",
}


def blocks(rows):
    """Slår ihop kvartar med samma avsikt (utom auto) till sammanhängande pass för planvyn.
    'end' är sista kvartens start; passet slutar 15 min senare."""
    out = []
    for i, r in enumerate(rows):
        if out and out[-1]["action"] == r["action"] and out[-1]["_last"] == i - 1:
            out[-1].update(_last=i, end=r["t"], soc_end=r["soc_kwh"])
        else:
            out.append({"action": r["action"], "start": r["t"], "end": r["t"], "_last": i, "soc_end": r["soc_kwh"]})
    return [{k: v for k, v in b.items() if k != "_last"} for b in out if b["action"] != "auto"]


# ---------------------------------------------------------------- databas (main.py)

def _charge_samples(engine, now):
    """(ts, W) de senaste 20 minuterna, bara när den sparade planen redan laddar. Tomt vid fel."""
    from datetime import timedelta
    from sqlalchemy import text
    start = now - timedelta(minutes=20)
    try:
        with engine.connect() as c:
            try:
                charging = c.execute(text(
                    "SELECT 1 FROM battery_plan_slots WHERE action = 'charge' "
                    "AND t_slot >= :a AND t_slot <= :b LIMIT 1"
                ), {"a": start, "b": now}).scalar()
                if not charging:
                    return []
                rows = c.execute(text(
                    "SELECT EXTRACT(EPOCH FROM timestamp), battery_power_w FROM sensor_log "
                    "WHERE timestamp >= :a AND timestamp <= :b AND battery_power_w IS NOT NULL"
                ), {"a": start, "b": now}).fetchall()
            except Exception:
                c.rollback()
                return []
    except Exception:
        return []
    return [(float(t), float(p)) for t, p in rows if t is not None and p is not None]


def _next_charge_buy(history_prices, terminal_pct, tz, tariff_model=None):
    """Nästa laddnings kostnad (kr/kWh, fullt köppris): stilens percentil av senaste veckans
    köppriser. Det är vad energin kvar vid horisontens slut ersätter - nästa billiga laddning -
    inte kvällens dyra timmar. None när historiken är för tunn (< ett dygn kvartar / fyra dygn
    timmar), då faller optimize() tillbaka på horisontens percentil som förut. Jämförelseplanen
    (comparison) använder samma historik och samma tariffmodell som resten av planen."""
    import nordpool
    buys = []
    for t, p in history_prices or []:
        if p is None:
            continue
        ts = t.replace(tzinfo=tz) if t.tzinfo is None else t.astimezone(tz)
        if tariff_model is not None:
            import comparison_tariff
            buys.append(comparison_tariff.prices(tariff_model, float(p))[0])
        else:
            buys.append(nordpool.full_buy_cost(float(p), ts))
    if len(buys) < 96:
        return None
    buys.sort()
    return max(0.0, buys[min(len(buys) - 1, int(len(buys) * terminal_pct / 100))])


def _away_load_kw(settings, base_profile, when, raw_load):
    """Empty-house load (kW, source) for an away quarter, or (None, source).

    Learned evidence only, in order: the low-percentile away profile, the
    low end of the learned median profile for that hour, then the low end
    of the base-load profile. Never an invented zero: without evidence the
    ordinary forecast stands and the source says so. The away load never
    exceeds the ordinary expectation for the same quarter.
    """
    def positive(values):
        out = []
        for v in values or []:
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            if math.isfinite(v) and v > 0:
                out.append(v)
        return sorted(out)

    def low(values):
        vals = positive(values)
        if not vals:
            return None
        return vals[max(0, min(len(vals) - 1, int(round(0.10 * (len(vals) - 1)))))]

    away_profile = settings.get("away_load_profile") or {}
    if isinstance(away_profile, dict):
        kw = low([away_profile.get(when.hour, away_profile.get(str(when.hour)))])
        if kw is not None:
            return (min(kw, raw_load) if raw_load > 0 else kw), "learned_low_percentile"
    for profile, source in ((settings.get("load_profile") or {}, "learned_profile_low"),
                            (base_profile or {}, "base_profile_low")):
        if isinstance(profile, dict):
            kw = low([v for (dow, hour), v in profile.items()
                      if isinstance(dow, int) and hour == when.hour])
            if kw is not None:
                return (min(kw, raw_load) if raw_load > 0 else kw), source
    return None, "unavailable"


def plan_from_db(engine, now, soc_pct, settings, base_profile, supported, *, soc_evidence=None, comparison=False, pv_forecast=None, tariff_model=None, hot_water=None, support_fuse_a=None, flex_rows=None):
    """Bygger kvartarna från nu till slutet av kända elpriser och kör optimize(). Sparar planen i
    battery_plan_slots. Returnerar resultatet + 'action_now' för pågående kvart.
    comparison=True only captures a labelled candidate; no active/learning writes or dispatch fields."""
    from datetime import timedelta
    from sqlalchemy import text
    from drivers.battery import soc_input_quality
    import learning
    import nordpool
    import weather
    if settings.get('comparison_battery_model') is True and not comparison:
        raise ValueError('Comparison battery model cannot feed active planning')
    if tariff_model is not None:
        if not comparison:
            raise ValueError('Comparison tariff model cannot feed active planning')
        import comparison_tariff
        tariff_model = comparison_tariff.validate(tariff_model)
        if (tariff_model['currency'] != nordpool.cost_settings()['currency']
                or tariff_model['spot_includes_vat'] is not nordpool.prices_include_vat()):
            raise ValueError('Comparison tariff basis differs from configured input')
    if pv_forecast is not None and not comparison:
        raise ValueError("PV comparison model cannot feed active planning")

    import battery_limits
    import ew_settings
    settings = battery_limits.resolve(settings, ew_settings.load() if not comparison else {})
    cap = settings.get("capacity_kwh")
    if not cap or soc_pct is None:
        return None
    try:                                  # valt i webben går före house_config.yaml
        import ew_settings
        _st = ew_settings.load()
    except Exception:
        _st = {}
    style = _st.get("battery_plan_style") or settings.get("plan_style") or DEFAULT_STYLE
    allow_export = _st.get("battery_allow_export", settings.get("allow_export", True)) is not False
    solar_mult, load_mult, terminal_pct = style_params(style)
    q0 = now.replace(minute=(now.minute // 15) * 15, second=0, microsecond=0)
    use_lab_support = not comparison and _st.get("battery_support_arbitrage") is True
    support_rate = 0.0
    with engine.connect() as c:
        prices = c.execute(text("SELECT time_start, sek_per_kwh FROM elpriser WHERE time_start >= :a AND time_start < :b "
                                "ORDER BY time_start"), {"a": q0, "b": q0 + timedelta(hours=36)}).fetchall()
        try:
            # Nästa laddnings kostnad för slutvärdet: senaste veckans priser (se optimize()).
            history_prices = c.execute(text("SELECT time_start, sek_per_kwh FROM elpriser WHERE time_start >= :a AND time_start < :b "
                                            "ORDER BY time_start"), {"a": q0 - timedelta(days=7), "b": q0}).fetchall()
        except Exception:
            c.rollback()
            history_prices = []
        try:
            ev = c.execute(text("SELECT t_slot, SUM(kw) FROM ev_plan_slots GROUP BY t_slot")).fetchall()
        except Exception:
            c.rollback()
            ev = []
        if flex_rows is None:   # #782: spabadets/varmvattnets planerade kvartar (flex_plan_slots)
            try:
                flex_rows = c.execute(text("SELECT kind, t_slot, kw FROM flex_plan_slots")).fetchall()
            except Exception:
                c.rollback()
                flex_rows = []
        if not use_lab_support:
            try:
                import electricity_support
                support_rate = electricity_support.discount_kr_per_kwh(c, now)
            except Exception:
                c.rollback()
                support_rate = 0.0
    ev_kw = {t.replace(tzinfo=now.tzinfo) if t.tzinfo is None else t.astimezone(now.tzinfo): float(kw or 0) for t, kw in ev}
    hourly_price = {}
    for t, p in prices:
        if p is not None:
            hourly_price[t.astimezone(now.tzinfo)] = float(p)
    if not hourly_price:
        return None
    # Kvartspriser; timpriser (äldre dagar) delas upp i fyra kvartar.
    quarters, t = {}, q0
    for ts, p in sorted(hourly_price.items()):
        quarters[ts] = p
    solar_cache = {}

    factor = settings.get("solar_factor") or {}          # inlärd rättning per timme (battery_learning.py)

    src_count = {"solar_ha": 0, "solar_open_meteo": 0, "solar_model": 0, "price_filled": 0, "load_profile": 0, "load_model": 0}   # #389

    # Snötäckta paneler: ingen sol i planen oavsett prognoskälla, så
    # batteriet inte väntar på sol som aldrig kommer (solar_snow.py).
    # En kontroll per plan; inlärningen rörs inte (nollor lärs inte in).
    try:
        import solar_snow
        _snow_covered = solar_snow.covered()
    except Exception:
        _snow_covered = False

    def solar_at(ts):
        if settings.get("has_solar") is False or _snow_covered:
            return 0.0          # inga solceller (#734) eller snö på panelerna
        import ha_solar_forecast
        if pv_forecast is not None:
            external = ha_solar_forecast.average_w(pv_forecast.get("periods", []), ts, ts+timedelta(minutes=15))
            if external is not None:
                src_count["solar_open_meteo"] += 1
                return external / 1000.0 * factor.get(ts.hour, 1.0)
        external = ha_solar_forecast.power_at(ts)
        if external is not None:
            src_count["solar_ha"] += 1
            return external / 1000.0 * factor.get(ts.hour, 1.0)
        src_count["solar_model"] += 1
        # Keep the existing hourly internal model for uncovered periods.
        h = ts.replace(minute=0)
        if h not in solar_cache:
            try:
                cloud, _, _, _ = weather.get_weather_at(h)
                solar_cache[h] = (weather.get_smart_solar_w(cloud, h, use_external=False) or 0.0) / 1000.0 * factor.get(h.hour, 1.0)
            except Exception:
                solar_cache[h] = 0.0
        return solar_cache[h]

    slots, last_p, forecast = [], None, []
    import away_recovery
    away_view = settings.get("away") if isinstance(settings.get("away"), dict) else None
    away_slots, away_sources = 0, set()
    load_bias = float(settings.get("load_bias") or 1.0)        # plan mot utfall (battery_learning.outcome_bias)
    solar_bias = float(settings.get("solar_bias") or 1.0)
    end = max(quarters) + timedelta(minutes=15)
    balance_requested = bool((settings.get("balance_request") or {}).get("request"))
    quarter_prices = any(ts.minute != 0 for ts in quarters)
    complete_prices = True
    while t < end:
        p = quarters.get(t, quarters.get(t.replace(minute=0), last_p))
        if balance_requested:
            # Maintenance may not cross unknown prices using the ordinary
            # plan's historical forward-fill fallback.
            p = quarters.get(t if quarter_prices else t.replace(minute=0))
        if p is None:
            break
        complete_prices &= (t if quarter_prices else t.replace(minute=0)) in quarters
        if quarters.get(t) is None and quarters.get(t.replace(minute=0)) is None:
            src_count["price_filled"] += 1              # framfyllt från förra kvarten
        last_p = p
        _prof = (settings.get("load_profile") or {}).get((t.weekday(), t.hour))
        src_count["load_profile" if _prof else "load_model"] += 1
        raw_load = _prof or learning.predict_base_load(t, base_profile)
        # Bortaläge når planen (FTW 0.207-klassen): före uppvärmning/hemkomst
        # förväntar sig planen ett tomt hus (inlärd låg last), från uppvärmning
        # gäller den vanliga profilen igen. Utan inlärd låg last står den
        # vanliga prognosen kvar - ingen påhittad nolla.
        away_mode = away_recovery.plan_mode_at(t, away_view) if away_view else None
        slot_load_bias = load_bias
        if away_mode == "AWAY":
            away_slots += 1
            away_kw, away_source = _away_load_kw(settings, base_profile, t, raw_load)
            away_sources.add(away_source)
            if away_kw is not None:
                raw_load = away_kw
                slot_load_bias = 1.0   # utfallsbiasen är inlärd på bebott hus
        raw_solar = solar_at(t)
        forecast.append((t, raw_load, raw_solar, away_mode))  # prognosen som den är, före stil och utfallsrättning
        buy, sell = comparison_tariff.prices(tariff_model, p) if tariff_model is not None else (nordpool.full_buy_cost(p, t), nordpool.full_sell_income(p, t))
        slots.append({"t": t, "buy": buy, "sell": sell, "spot": p, "away_mode": away_mode,
                      "load_kw": raw_load * slot_load_bias * load_mult, "solar_kw": raw_solar * solar_bias * solar_mult,
                      "ev_kw": ev_kw.get(t, 0.0)})
        t += timedelta(minutes=15)
    if not slots:
        return None
    if hot_water is not None:
        if comparison:
            raise ValueError('Live hot-water reservations cannot feed comparison models implicitly')
        import hot_water_reservations
        water_background = hot_water_reservations.off_profile(engine, now)
        _away_loads = {slot["t"]: slot["load_kw"] for slot in slots if slot.get("away_mode") == "AWAY"}
        slots = hot_water_reservations.apply(slots, hot_water, water_background, now.timestamp())
        for slot in slots:
            if slot["t"] in _away_loads:
                slot["load_kw"] = _away_loads[slot["t"]]
                slot["hot_water_kw"] = 0.0
                slot["background_load_kw"] = _away_loads[slot["t"]]
        forecast = [(t, slots[i]['load_kw'], solar, mode) for i, (t, _, solar, mode) in enumerate(forecast)]
    # Gemensam flexlastprognos (#782): spabadets planerade värmekvartar läggs på lastprognosen
    # (profilen smetar annars ut dem över dygnet). Varmvatten bara när reservationen ovan inte
    # redan lagt boostfönstret - annars dubbelräknas det. Prognosen som sparas för
    # plan-mot-utfall (forecast) rörs inte: den är baslastprofilen som den är.
    _flex_forecast = []
    if flex_rows:
        import flex_load_forecast
        _flex_entries = flex_load_forecast.from_rows(flex_rows)
        if away_view:
            _flex_entries = flex_load_forecast.filter_away(_flex_entries, away_view, tz=now.tzinfo)
        _flex_forecast = flex_load_forecast.merge(_flex_entries)
        slots = flex_load_forecast.apply_to_battery_slots(
            slots, _flex_forecast, include_hot_water=hot_water is None)
    slots = apply_import_discount(slots, now, support_rate)
    # Effekttariff i planen (#781): main skickar månadens viktade gräns (idag/kommande dygn)
    # och nattvikten i settings. Varje kvart får sin nattviktade gräns som peak_limit_kw;
    # saknas gränsen (tariffen av) sätts ingenting och planen är exakt som förut.
    _peak_today = settings.get("capacity_peak_limit_today_weighted_kw")
    _peak_future = settings.get("capacity_peak_limit_weighted_kw", _peak_today)
    if _peak_today is not None or _peak_future is not None:
        import capacity_tariff
        try:
            from local_sql import installation_timezone
            _tz = installation_timezone()
        except Exception:
            _tz = now.tzinfo
        _today = now.astimezone(_tz).date() if now.tzinfo else now.date()
        _night_weight = settings.get("capacity_peak_night_weight", 1.0)
        for slot in slots:
            local = slot["t"].astimezone(_tz) if slot["t"].tzinfo else slot["t"]
            weighted = _peak_today if local.date() == _today else _peak_future
            limit = capacity_tariff.slot_limit_kw(weighted, local.hour, _night_weight)
            if math.isfinite(limit):
                slot["peak_limit_kw"] = limit
    # Slitage i öre/kWh genomströmning (#801): webbinställningen går före house_config.
    # Satt värde ersätter cycle_cost i planen (annars dubbelräknas slitaget); tomt/ogiltigt
    # behåller cycle_cost (standard 0,30 kr per urladdad kWh) exakt som förut. 0 = av.
    _wear_ore = _st.get("battery_wear_ore_per_kwh")
    if _wear_ore is None:
        _wear_ore = settings.get("wear_ore_per_kwh")
    try:
        _wear_ore = float(_wear_ore) if _wear_ore is not None and not isinstance(_wear_ore, bool) else None
    except (TypeError, ValueError):
        _wear_ore = None
    if _wear_ore is not None and not (math.isfinite(_wear_ore) and 0.0 <= _wear_ore <= 500.0):
        _wear_ore = None
    command_kw = battery_learning.planning_kw(settings, "charge")
    live_kw = command_kw if comparison else live_charge_kw(command_kw, _charge_samples(engine, now))
    margin = 1.0 if comparison else _clamped(_st.get("battery_plan_charge_margin"), DEFAULT_CHARGE_MARGIN, 0.5, 1.0)
    early_bias = 0.0 if comparison else _clamped(_st.get("battery_plan_early_bias"), DEFAULT_EARLY_BIAS, 0.0, 0.2)
    schedule_kw = min(live_kw, round(command_kw * margin, 2))
    params = dict(soc0_kwh=soc_pct / 100.0 * cap, capacity_kwh=cap,
                  reserve_kwh=settings["discharge_floor_soc"] / 100.0 * cap,
                  max_kwh=settings["normal_max_soc"] / 100.0 * cap,
                  charge_kw=schedule_kw,
                  discharge_kw=battery_learning.planning_kw(settings, "discharge"),
                  eff=settings.get("efficiency", 0.9), allowed=tuple(supported),
                  charge_efficiency=settings.get("charge_efficiency"), discharge_efficiency=settings.get("discharge_efficiency"),
                  cycle_cost=0.0 if _wear_ore is not None else settings.get("cycle_cost", 0.30),
                  wear_ore_per_kwh=_wear_ore or 0.0,
                  peak_penalty_sek_per_kwh=settings.get("capacity_peak_penalty_sek_per_kwh",
                                                        DEFAULT_PEAK_PENALTY_SEK_PER_KWH),
                  terminal_pct=terminal_pct,
                  terminal_next_charge_buy=_next_charge_buy(history_prices, terminal_pct, now.tzinfo, tariff_model),
                  allow_export=allow_export,
                  charge_wear_cost_sek_per_kwh=settings.get("charge_wear_cost_sek_per_kwh", 0.0),
                  discharge_wear_cost_sek_per_kwh=settings.get("discharge_wear_cost_sek_per_kwh", 0.0),
                  reversal_cost_sek=settings.get("reversal_cost_sek", 0.0),
                  grid_limit_kw=settings.get("grid_limit_kw"), early_bias=early_bias,
                  charge_taper_kw=settings.get("charge_taper_kw") or None)
    balance = settings.get("balance_request") or {}
    support_credit = 0.0
    if use_lab_support and allow_export and complete_prices and not balance.get("request"):
        import battery_support
        quote = battery_support.estimated_quote(engine, nordpool.cost_settings(), now)
        slots, support_credit = battery_support.apply_credit(slots, quote, now, command_kw, support_fuse_a)
    if 'standby' in supported:
        params['standby_kw'] = settings.get('standby_reference_w', 10.0) / 1000
    if balance.get("request"):
        params.update(balance_target_kwh=balance["target_soc"] / 100.0 * cap,
                      balance_hold_slots=balance["hold_slots"],
                      balance_deadline_slots=balance["deadline_slots"])
        if (settings.get('balance') or {}).get('standby_dwell_verified') is True and 'hold' not in supported:
            params['balance_standby'] = True
    r = optimize(slots, **params)
    deferred = r.get("balance_feasible") is False
    if deferred:
        # Insufficient horizon/power: keep the ordinary safe plan, never force
        # an immediate charge or pretend maintenance has completed.
        for key in ("balance_target_kwh", "balance_hold_slots", "balance_deadline_slots", "balance_standby"):
            params.pop(key, None)
        r = optimize(slots, **params)
    r["balance_deferred"] = deferred
    if support_credit:
        r["support_credit_kr_per_kwh"] = support_credit
    import plan_snapshot
    n = len(slots)
    try:
        _psrc = nordpool.price_source()
    except Exception:
        _psrc = None
    quality = {   # #389: hur färska och kompletta indata var - rapporteras bara, styr ingenting
        "prices": {"source": _psrc, "coverage": round((n - src_count["price_filled"]) / n, 3), "missing": src_count["price_filled"],
                   "horizon_h": round(n / 4.0, 2)},
        "solar": {"source": "ha_forecast" if src_count["solar_ha"] and not src_count["solar_model"] else
                  "weather_model" if not src_count["solar_ha"] else "mixed",
                  "coverage": round(src_count["solar_ha"] / n, 3)},
        "load": {"source": "profile" if src_count["load_profile"] == n else "model" if not src_count["load_profile"] else "mixed",
                 "coverage": round(src_count["load_profile"] / n, 3)},
        "soc": soc_input_quality(soc_pct, soc_evidence, now.timestamp()),
    }
    if away_view:
        quality["away"] = {"enabled": True,
                           "return_at": away_view["return_at"].isoformat() if away_view.get("return_at") else None,
                           "warmup_start": away_view["warmup_start"].isoformat() if away_view.get("warmup_start") else None,
                           "away_slots": away_slots,
                           "load_source": sorted(away_sources)}
    r["away_slots"] = away_slots
    r["away_load_source"] = sorted(away_sources)
    r["input_quality"] = quality
    if _flex_forecast:
        quality['flex_load'] = {'source': 'flex_plan_slots',
                                'spa_quarters': sum(1 for r in _flex_forecast if r['spa_kw'] > 0),
                                'hot_water_quarters': sum(1 for r in _flex_forecast if r['hot_water_kw'] > 0)}
    if hot_water is not None:
        coverage = sum((s['t'].weekday(), s['t'].hour) in water_background for s in slots) / n
        quality['load'] = {'source': 'boost_excluded_profile' if coverage == 1 else
                          'boost_excluded_model' if coverage == 0 else 'mixed_boost_excluded', 'coverage': coverage}
        quality['hot_water'] = {'source': 'scheduled_boost_model',
                               'power_kw': hot_water['window']['power_kw'] if hot_water['window'] else 0,
                               'background_kw': hot_water['background_kw']}
    if tariff_model is not None:
        quality['tariff_model'] = {'source': 'explicit_comparison', **tariff_model}
    if support_credit:
        quality["electricity_support"] = {"estimated_credit_kr_per_kwh": support_credit}
    if pv_forecast is not None:
        count = src_count["solar_open_meteo"]
        quality["solar"]["source"] = "open_meteo_pv" if count==n else "mixed" if count else quality["solar"]["source"]
        quality["solar"]["coverage"] = round((count+src_count["solar_ha"])/n, 3)
        state = pv_forecast.get("state")
        quality["pv_model"] = {"source": "open_meteo_pv", "state": state if state in {"ready","partial","unavailable","invalid_config"} else "unavailable",
                               "coverage": round(count/n,3), "fetched_at": pv_forecast.get("fetched_at"), "timestamp_basis": "host_receipt"}
    if comparison:
        if settings.get('comparison_battery_model') is True:
            quality['battery_model'] = {'source': 'explicit_comparison'}
        evidence = settings.get("comparison_learning") or {}
        if evidence.get("state") in {"learned", "insufficient", "unavailable"}:
            quality["learning"] = {"source": "ew_history", "state": evidence["state"], "age_s": evidence.get("age_s")}
    if comparison:
        r["plan_id"] = plan_snapshot.capture(slots, params, r, now, quality=quality, purpose="cooperative_shadow")
    else:
        r["plan_id"] = plan_snapshot.capture(slots, params, r, now, quality=quality)
    r["style"], r["allow_export"] = style, allow_export
    if comparison:
        # No active plan/forecast writes, current-action fields or dispatch authority.
        return {**r, "simulation_only": True, "control_ready": False}
    try:
        with engine.begin() as c:
            c.execute(text("CREATE TABLE IF NOT EXISTS battery_plan_slots (t_slot TIMESTAMPTZ PRIMARY KEY, action TEXT, "
                           "soc_pct NUMERIC, battery_kw NUMERIC, spot NUMERIC, saving_kr NUMERIC, updated_at TIMESTAMPTZ DEFAULT now())"))
            # En äldre/smalt skapad tabell får alla kolumner INSERT:en nedan använder; annars rullar hela
            # transaktionen tillbaka och varken planen eller prognosen sparas (saving_kr saknades så).
            c.execute(text("ALTER TABLE battery_plan_slots "
                           "ADD COLUMN IF NOT EXISTS t_slot TIMESTAMPTZ, "
                           "ADD COLUMN IF NOT EXISTS action TEXT, "
                           "ADD COLUMN IF NOT EXISTS soc_pct NUMERIC, "
                           "ADD COLUMN IF NOT EXISTS battery_kw NUMERIC, "
                           "ADD COLUMN IF NOT EXISTS spot NUMERIC, "
                           "ADD COLUMN IF NOT EXISTS saving_kr NUMERIC, "
                           "ADD COLUMN IF NOT EXISTS grid_kw NUMERIC, "   # - = säljer (exportfärg)
                           "ADD COLUMN IF NOT EXISTS balance BOOLEAN NOT NULL DEFAULT false, "
                           "ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT now()"))
            c.execute(text("DELETE FROM battery_plan_slots"))
            # Plan mot utfall: den FÖRSTA prognosen per kvart sparas (ungefär ett dygn i förväg) och jämförs sedan
            # med det uppmätta i battery_learning.learn_from_db.
            c.execute(text("CREATE TABLE IF NOT EXISTS battery_plan_forecast (t_slot TIMESTAMPTZ PRIMARY KEY, "
                           "load_kw NUMERIC, solar_kw NUMERIC, made_at TIMESTAMPTZ DEFAULT now())"))
            c.execute(text("ALTER TABLE battery_plan_forecast "
                           "ADD COLUMN IF NOT EXISTS t_slot TIMESTAMPTZ, "
                           "ADD COLUMN IF NOT EXISTS load_kw NUMERIC, "
                           "ADD COLUMN IF NOT EXISTS solar_kw NUMERIC, "
                           "ADD COLUMN IF NOT EXISTS made_at TIMESTAMPTZ DEFAULT now()"))
            c.execute(text("INSERT INTO battery_plan_forecast (t_slot, load_kw, solar_kw) VALUES (:t, :l, :s) "
                           "ON CONFLICT (t_slot) DO NOTHING"),
                      [{"t": t_, "l": round(l_, 4), "s": round(s_, 4)}
                       for t_, l_, s_, mode_ in forecast if mode_ != "AWAY"])
            c.execute(text("DELETE FROM battery_plan_forecast WHERE t_slot < now() - interval '30 days'"))
            c.execute(text("INSERT INTO battery_plan_slots (t_slot, action, soc_pct, battery_kw, spot, saving_kr, grid_kw, balance) "
                           "VALUES (:t, :a, :s, :b, :p, :sv, :g, :balance)"),
                      [{"t": row["t"], "a": row["action"], "s": round(100.0 * row["soc_kwh"] / cap, 1), "b": row["battery_kw"],
                        "g": row.get("grid_kw"),
                        "balance": row.get("balance", False),
                        "p": sl["spot"], "sv": r["saving_kr"]} for row, sl in zip(r["rows"], slots)])
    except Exception as e:
        print(f"⚠️ Batteriplanen kunde inte sparas: {e}")
    r["action_now"] = r["rows"][0]["action"] if r["rows"] else None
    r["balance_now"] = bool(r["rows"] and r["rows"][0].get("balance"))
    r["balance_target_soc"] = balance.get("target_soc") if r["balance_now"] else None
    r["balance_hold_now"] = bool(r["rows"] and r["rows"][0].get("balance_hold"))
    sim_kw = r["rows"][0]["battery_kw"] if r["rows"] else None
    r["power_now_w"] = command_power_w(r["action_now"], sim_kw, command_kw, schedule_kw)
    if live_kw + 0.05 < command_kw:
        r["live_charge_note"] = (
            f"Pågående laddning håller {live_kw:.1f} kW, så resten av dygnet planeras i den takten. "
            f"Beställningen är fortfarande upp till {command_kw:.1f} kW."
        )
        print(f"🔋 {r['live_charge_note']}")
    if not allow_export and r["action_now"] == "discharge":
        r["action_now"] = "auto"        # självförbrukning täcker huset exakt och säljer aldrig från batteriet
    r["spot_now"] = slots[0]["spot"]
    return r
