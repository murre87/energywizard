"""
fuse_guard.py - termisk säkringsmodell för effektvakten (elbilsladdning mot huvudsäkringen).

Ersätter den tidigare regeln "ledig ström = säkring - husets minutsnitt (värsta fasen)", som
strypte bilen varje gång en kort topp (vattenkokare, ugn) syntes i minutsnittet - trots att en
riktig säkring tål korta toppar. En säkring löser ut av VÄRME, inte av en enskild avläsning.

Byggd mot FTW:s dokumenterade säkerhetsmodell (github.com/srcfl/ftw, docs/safety.md,
"The EV hard limit treats the main fuse as heat, not as one reading"):

  - Varje fas I² lågpassfiltreras med 60 s tidskonstant ("värmen" i säkringen).
  - Arbetsgräns per fas = säkringens märkvärde - valfri säkerhetsmarginal.
  - STRYPNING: när den filtrerade strömmen går över gränsen, eller OMEDELBART när en
    enskild avläsning går över 1,2 × märkvärdet.
  - ÖKNING för en bil som redan laddar: bara om ökningen ryms under gränsen, räknat på det
    högsta av avläsningen och den filtrerade strömmen - och aldrig inom 20 s efter en strypning.
  - START av en bil som står still: räknar på avläsningen som den är (+ den nya strömmen); den
    filtrerade strömmen spärrar bara medan den själv ligger över gränsen.
  - En fas som EXPORTERAR (negativ ström från Tibber) stryps aldrig för - mindre bil-last
    skulle bara öka exporten. Den räknas utan sin värme vid ökning/start. Export över
    säkringen rapporteras ändå separat av check() ("export_overload"), så den syns utan
    att ge EV-trip eller strypning.

Avsteg från FTW, medvetet: FTW ser gammal mätardata som ett skäl att stoppa all laddning. Här
laddar bilen vidare, så att ett Tibber-avbrott inte stoppar nattens laddning - men försiktigt
(stale_ev_cap_a): högst STALE_EV_MAX_A, och husets last uppskattas ur den inlärda förbrukningen
med marginal. Förut räknades okänd husström som 0 A, och bilen fick då hela säkringen (2026-11-03).

Rena funktioner/klass utan I/O - testas i tests/test_fuse_guard.py.
"""

import math
import time

TAU_S = 60.0               # tidskonstant för I²-filtret
TRIP_FACTOR = 1.2          # en enskild avläsning över 1,2 × märkvärdet stryper omedelbart
RECOVERY_S = 20.0          # ingen ökning inom så här lång tid efter en strypning
STALE_S = 60.0             # äldre mätdata än så här = modellen svarar inte (None)
EV_RUNNING_A = 1.0         # bilen räknas som laddande om den drar minst så här på någon fas
STALE_EV_MAX_A = 10        # utan färsk mätdata: aldrig mer än så här per fas till bilarna
STALE_PHASE_SHARE = 0.5    # ... och värsta fasen antas bära hälften av husets uppskattade last
STALE_MARGIN_A = 3.0       # ... plus en fast marginal


def stale_ev_cap_a(fuse_a, base_load_kw, margin_a=0.0, volt=230.0):
    """Tak för bilarna när elmätaren inte svarar: säkringen minus en försiktig uppskattning av husets värsta
    fas (inlärd baslast, STALE_PHASE_SHARE av den på en fas, + STALE_MARGIN_A), och aldrig över STALE_EV_MAX_A."""
    house_a = max(0.0, float(base_load_kw or 0.0)) * 1000.0 / float(volt) * STALE_PHASE_SHARE + STALE_MARGIN_A
    room = float(fuse_a) - max(0.0, float(margin_a or 0.0)) - house_a
    return int(max(0, min(STALE_EV_MAX_A, math.floor(room))))


class FuseThermalModel:
    def __init__(self, tau_s=TAU_S, trip_factor=TRIP_FACTOR, recovery_s=RECOVERY_S, stale_s=STALE_S):
        self.tau_s = float(tau_s)
        self.trip_factor = float(trip_factor)
        self.recovery_s = float(recovery_s)
        self.stale_s = float(stale_s)
        self._heat = None          # filtrerat I² per fas
        self._last = None          # senaste avläsning per fas (signerad, A)
        self._last_ts = None
        self._last_cut_ts = None

    # ---------- mätning ----------

    def update(self, phase_currents, ts=None):
        """Matar in en avläsning (A per fas, negativ = export). Anropas var 10:e sekund."""
        if not phase_currents or any(c is None for c in phase_currents):
            return
        ts = time.time() if ts is None else float(ts)
        cur = [float(c) for c in phase_currents]
        sq = [c * c for c in cur]
        if self._heat is None or len(self._heat) != len(cur) or self._last_ts is None:
            self._heat = sq   # första avläsningen: utgå från att den har legat så ett tag
        else:
            dt = max(0.0, ts - self._last_ts)
            alpha = 1.0 - math.exp(-dt / self.tau_s) if self.tau_s > 0 else 1.0
            self._heat = [h + (s - h) * alpha for h, s in zip(self._heat, sq)]
        self._last = cur
        self._last_ts = ts

    def is_fresh(self, ts=None):
        ts = time.time() if ts is None else float(ts)
        return self._last_ts is not None and (ts - self._last_ts) <= self.stale_s

    def filtered_a(self):
        """Filtrerad ("termisk") ström per fas, A RMS. Alltid >= 0."""
        return [math.sqrt(max(0.0, h)) for h in self._heat] if self._heat else []

    def last_a(self):
        return list(self._last) if self._last else []

    # ---------- beslut ----------

    def _limit(self, fuse_a, margin_a):
        return float(fuse_a) - max(0.0, float(margin_a or 0.0))

    def check(self, fuse_a, margin_a=0.0, ts=None):
        """('ok'|'overload'|'trip'|'export_overload'|'unknown', överskott i A).
        trip = enskild IMPORTERANDE avläsning över 1,2 × märkvärdet (agera
        direkt i 10-sekundersloopen). overload = filtrerad importström över
        arbetsgränsen. export_overload = samma överskott åt exporthållet
        (enskild avläsning över 1,2 × märkvärdet, eller filtrerad ström över
        arbetsgränsen medan fasen exporterar): rapporteras separat och ger
        aldrig EV-trip eller strypning - mindre bil-last skulle bara öka
        exporten. Import går före export när båda finns. Ingen färsk
        mätdata är "unknown", aldrig "ok"."""
        if not self._last or not self.is_fresh(ts):
            return ("unknown", 0.0)
        limit = self._limit(fuse_a, margin_a)
        trip_level = self.trip_factor * float(fuse_a)
        trip_excess = 0.0
        over_excess = 0.0
        export_excess = 0.0
        for inst, filt in zip(self._last, self.filtered_a()):
            if inst > 0:
                if inst > trip_level:
                    trip_excess = max(trip_excess, inst - limit)
                if filt > limit:
                    over_excess = max(over_excess, filt - limit)
            elif inst < 0:
                if inst < -trip_level:
                    export_excess = max(export_excess, -inst - limit)
                elif filt > limit:
                    export_excess = max(export_excess, filt - limit)
        if trip_excess > 0:
            return ("trip", trip_excess)
        if over_excess > 0:
            return ("overload", over_excess)
        if export_excess > 0:
            return ("export_overload", export_excess)
        return ("ok", 0.0)

    def mark_cut(self, ts=None):
        self._last_cut_ts = time.time() if ts is None else float(ts)

    def instant_over(self, fuse_a, margin_a=0.0, ts=None):
        """Ligger någon fas just nu (senaste avläsningen, ofiltrerad) över arbetsgränsen? Oklart (ingen färsk mätdata) räknas som ja."""
        ts = time.time() if ts is None else float(ts)
        if not self.is_fresh(ts) or not self._last:
            return True
        limit = self._limit(fuse_a, margin_a)
        return any(float(x) > limit for x in self._last)

    def in_recovery(self, ts=None):
        ts = time.time() if ts is None else float(ts)
        return self._last_cut_ts is not None and (ts - self._last_cut_ts) < self.recovery_s

    def ev_cap_a(self, fuse_a, ev_phase_a, margin_a=0.0, ts=None, pending_a=0.0):
        """Högsta tillåtna totala bilström (A per fas, samma enhet som laddargränserna) just nu.

        ev_phase_a = vad bilarna faktiskt drar per fas (summa av alla laddare).
        pending_a = en annan lasts beviljade ökning som ännu inte syns i mätningen (husbatteriets
        nätladdning, ramp_budget.py, #399). Den räknas mot det lediga utrymmet så att bil och batteri
        inte båda får samma utrymme. Minskningar och strypningar påverkas inte.
        None = modellen har ingen färsk mätdata - anroparen använder sin gamla formel.
        En strypning registreras automatiskt (startar 20 s-spärren mot ny ökning)."""
        ts = time.time() if ts is None else float(ts)
        if not self.is_fresh(ts) or not self._last:
            return None
        n = len(self._last)
        ev = [float(x or 0.0) for x in (list(ev_phase_a or []) + [0.0] * n)[:n]]
        limit = self._limit(fuse_a, margin_a)
        trip_level = self.trip_factor * float(fuse_a)
        filt = self.filtered_a()
        ev_now = max(ev) if ev else 0.0
        running = ev_now >= EV_RUNNING_A
        recovering = self.in_recovery(ts)

        caps = []
        cut = False
        for inst, f, e in zip(self._last, filt, ev):
            exporting = inst <= 0
            if running:
                if not exporting and inst > trip_level:
                    caps.append(e - (inst - limit)); cut = True          # omedelbar strypning
                elif not exporting and f > limit:
                    caps.append(e - (f - limit)); cut = True             # termisk överlast
                else:
                    reading = inst if exporting else max(inst, f)
                    room = 0.0 if recovering else max(0.0, limit - reading - max(0.0, float(pending_a or 0.0)))
                    caps.append(e + room)                                # håll, öka bara det som ryms
            else:
                if not exporting and f > limit:
                    caps.append(0.0)                                     # fasen är redan varm: ingen start
                else:
                    caps.append(limit - (inst - e) - max(0.0, float(pending_a or 0.0)))   # start: avläsningen som den är
        if cut:
            self.mark_cut(ts)
        cap = min(caps) if caps else 0.0
        return max(0, int(math.floor(cap)))


    def battery_charge_cap_w(self, fuse_a, battery_w, phases=3, margin_a=0.0, reserved_a=0.0, volt=230.0, ts=None):
        """Högsta laddeffekt (W) för husbatteriet just nu utan att säkringen överskrids (#399).

        battery_w = batteriets uppmätta effekt (+ = laddar). Den laddning som redan pågår syns i mätningen
        och räknas därför tillbaka. reserved_a = en annan lasts beviljade ökning som ännu inte syns (elbilen).
        phases = växelriktarens faser (battery.phases). Enfasig: räknas på den värsta fasen. Exporterande
        faser räknas utan värme, som för bilen. None = ingen färsk mätdata (anroparen behåller sitt tak)."""
        ts = time.time() if ts is None else float(ts)
        if not self.is_fresh(ts) or not self._last:
            return None
        phases = 1 if int(phases or 3) == 1 else 3
        limit = self._limit(fuse_a, margin_a)
        own_a = max(0.0, float(battery_w or 0.0)) / volt / phases     # pågående laddning per fas
        rooms = []
        for inst, f in zip(self._last, self.filtered_a()):
            reading = inst if inst <= 0 else max(inst, f)
            rooms.append(limit - reading + own_a - max(0.0, float(reserved_a or 0.0)))
        room = min(rooms) if rooms else 0.0
        if self.in_recovery(ts):
            room = min(room, own_a)                    # nyss strypt: ingen ökning
        return max(0.0, room) * volt * phases

    def battery_discharge_cap_w(self, fuse_a, battery_w, phases=3, margin_a=0.0, volt=230.0, ts=None):
        """Högsta urladdningseffekt (W) mot nätet utan att exporten passerar säkringen (nattens batteriprov, battery_power_test.py).
        battery_w = batteriets uppmätta effekt (+ = laddar); pågående urladdning syns redan i fasströmmarna (negativ = export).
        Utrymmet per fas är säkring - marginal + fasström (import minskar exporten). None = ingen färsk mätdata."""
        ts = time.time() if ts is None else float(ts)
        if not self.is_fresh(ts) or not self._last:
            return None
        phases = 1 if int(phases or 3) == 1 else 3
        limit = self._limit(fuse_a, margin_a)
        room = min(limit + float(inst) for inst in self._last)
        own_w = max(0.0, -float(battery_w or 0.0))
        return own_w + max(0.0, room) * volt * phases


LIMIT_INCREASE_HOLD_S = 300.0   # en +1 A-ökning som består så här länge skrivs ändå


def damp_limit_increase(sent_a, wanted_a, pending_since=None, ts=None,
                        hold_s=LIMIT_INCREASE_HOLD_S):
    """Hysteres mot att laddboxgränsen flappar (Anton/odlan 2026-12-17:
    14->13->12->13->16 A på några minuter vid 0 A dragning, för att taket
    för en stillastående bil räknas på värsta fasens ögonblicksvärde och
    huslasten svänger). Returnerar (amps_att_skicka, pending_since).

    Bara en ökning på exakt 1 A hålls, och högst hold_s: den lägre gränsen
    är alltid säkrare för säkringen, så skyddet försvagas aldrig. En
    sänkning (skydd), en start från 0/okänd och en ökning på 2 A eller mer
    skrivs direkt. Pendlar taket tillbaka ner nollställs väntan, så
    12->13->12->13 aldrig skriver 13; ligger taket kvar på 13 skrivs den
    efter hold_s, så bilen inte fastnar 1 A under taket för gott."""
    ts = time.time() if ts is None else float(ts)
    wanted = int(wanted_a)
    if sent_a is None or int(sent_a) <= 0 or wanted != int(sent_a) + 1:
        return wanted, None
    if pending_since is None:
        return int(sent_a), ts
    if ts - float(pending_since) >= float(hold_s):
        return wanted, None
    return int(sent_a), float(pending_since)


def fast_trip_limits(model, fuse_a, sent_limits, margin_a=0.0, min_charge_a=6, ts=None):
    """10-sekundersloopens nödbroms. Returnerar {car_id: ny_gräns} för de bilar som ska strypas
    NU (en avläsning över 1,2 × säkringen), annars {}. Varje laddande bil sänks med hela
    överskottet - försiktigt om flera bilar delar fas, men det är en nödbroms, inte fördelning;
    minutloopen fördelar om när 20 s-spärren släppt."""
    state, excess = model.check(fuse_a, margin_a, ts=ts)
    if state != "trip":
        return {}
    need = int(math.ceil(excess))
    out = {}
    for car_id, sent in (sent_limits or {}).items():
        if sent and sent > 0:
            new = int(sent) - need
            out[car_id] = new if new >= min_charge_a else 0
    if out:
        model.mark_cut(ts)
    return out


# ---------- flera mätpunkter (valfri lastsida, se house_config.example.yaml: load_meter) ----------

def clamp_ev_limits(limits, cap_a, min_charge_a=6):
    """Sista klampen mot säkringstaket för bilarnas SAMMANLAGDA gräns (A per
    fas). Gäller alla vägar - plan, manuell tvångsladdning och Grid Rewards-
    garantin - så ingen av dem kan beordra mer än taket tillsammans.
    Överskott skalas ned proportionellt; en bil som hamnar under minsta
    laddström får 0 hellre än en gräns laddboxen ändå inte kan hålla.
    cap_a None (okänt tak) ändrar ingenting - okänt påstås inte vara 0."""
    out = {k: max(0, int(v or 0)) for k, v in (limits or {}).items()}
    if cap_a is None:
        return out
    cap = max(0, int(cap_a))
    total = sum(out.values())
    if total <= cap:
        return out
    scaled = {}
    for k, v in out.items():
        share = int(v * cap / total) if total else 0
        scaled[k] = share if share >= min_charge_a else 0
    return scaled


def combine_caps(*caps):
    """Lägsta av flera tak för bilarnas ström. None (ingen färsk data) hoppas över; None om alla är None."""
    known = [c for c in caps if c is not None]
    return min(known) if known else None


def merge_trip_limits(*trips):
    """Slår ihop nödbromsresultat från flera mätpunkter: per bil gäller den LÄGSTA nya gränsen
    (inte summan av avdragen - båda mätpunkterna ser samma överlast)."""
    out = {}
    for trip in trips:
        for car_id, limit in (trip or {}).items():
            out[car_id] = limit if car_id not in out else min(out[car_id], limit)
    return out


# ---------- switch-only-laddare (#876) ----------

def switch_only_decision(full_a, cap_a, own_load_balancing=False, grid_limit_a=None, fuse_a=None,
                         over_fuse_allowed=False):
    """Får en laddare som bara kan slås på/av (ingen strömgräns att strypa med) startas?

    En sådan laddare drar sin fulla ström (full_a, laddboxens/bilens max) så fort den slås på.
    Den får därför bara starta när hela strömmen ryms inom säkringstaket (cap_a = ledig ström
    för just den här bilen, efter andra bilars andel). Undantag, FTW-modellen: laddaren har egen
    lastbalansering med strömtång på huvudmatningen OCH en nätgräns minst 1 A under
    huvudsäkringen - då stryper laddaren själv och får starta ändå. En flagga utan giltig
    nätgräns räcker inte. Okänt tak (cap_a None) = ingen start: okänt är inte ledigt.
    Returnerar (tillåten, orsakskod)."""
    try:
        full = float(full_a)
    except (TypeError, ValueError):
        return (False, "unknown_full_current")
    if full <= 0:
        return (False, "unknown_full_current")
    # Full ström ÖVER huvudsäkringen (t.ex. 32 A box på 21 A säkring) får
    # bara starta med grinden uppfylld (verifierad fallback, over_fuse_gate)
    # eller egen lastbalansering nedan - nettotaket just nu räcker inte,
    # för ordern ligger kvar om styrningen dör (FTW #2545).
    try:
        _over_fuse = fuse_a is not None and full > float(fuse_a)
    except (TypeError, ValueError):
        _over_fuse = False
    if cap_a is not None and full <= float(cap_a) and (not _over_fuse or over_fuse_allowed):
        return (True, "fits")
    if own_load_balancing:
        try:
            grid = float(grid_limit_a)
            fuse = float(fuse_a)
        except (TypeError, ValueError):
            return (False, "own_load_balancing_invalid")
        if 0 < grid <= fuse - 1.0:
            return (True, "own_load_balancing")
        return (False, "own_load_balancing_invalid")
    if _over_fuse and not over_fuse_allowed:
        return (False, "over_fuse_gate")
    return (False, "full_current_exceeds_cap")


# ---------- laddning över huvudsäkringen (FTW srcfl/ftw#2545-mönstret) ----------
# Nettotaket ovan (ev_cap_a) räknar redan fasvis vid huvudsäkringen inkl.
# sol/batteri: 21 A säkring och -11 A export/fas ger starttak 32 A. Men en
# order över säkringen är bara säker om laddaren SJÄLV faller tillbaka till
# en ström säkringen tål när EnergyWizard dör eller tappar kontakten -
# annars ligger 32 A-ordern kvar och säkringen kan gå när solen försvinner
# (FTW:s simulering: ~14 min). EW har ingen egen fallback/expiry att sätta i
# laddaren (OCPP via HA, ingen TxDefaultProfile-validTo), så över-säkring
# kräver ALLT av:
#   1. charger.max_a explicit i installationen (inte default 16/inlärt),
#   2. charger.fallback_verified: true - ägaren har verifierat i laddarens
#      egen app/inställningar att den faller tillbaka utan styrning,
#   3. charger.fallback_a <= säkring - säkerhetsmarginal,
#   4. färsk fasvis mätdata (ev_cap_a är inte None) vid ordern.
# Saknas något gäller exakt de gamla bruttotaken (plan/sol/slutklamp), och
# orsaken ska sägas ärligt där taket binder. own_load_balancing täcker INTE
# detta: den är switch-only-laddarens egen lastbalansering med strömtång
# (laddaren stryper själv mot nätet), inte en verifierad fallback-ström för
# en strömstyrd laddare som tappat sin styrning.

def over_fuse_gate(spec, fuse_a, margin_a=0.0, meter_fresh=True):
    """(tillåten, orsakskod) för att beordra EN bil över huvudsäkringen.
    spec = bilens car_specs-post (house_config.car_specs). meter_fresh=False
    vid stale mätare; planeringen (decisions.py) frågar utan den eftersom
    planen gäller framtiden - slutklampen i main.py avgör med färsk data."""
    spec = spec or {}
    try:
        fuse = float(fuse_a)
        margin = max(0.0, float(margin_a or 0.0))
    except (TypeError, ValueError):
        return (False, "fuse_unknown")
    if not spec.get("max_a_explicit"):
        return (False, "max_a_not_explicit")
    if not spec.get("fallback_verified"):
        return (False, "fallback_not_verified")
    try:
        fallback = float(spec.get("fallback_a"))
    except (TypeError, ValueError):
        return (False, "fallback_missing")
    if fallback < 0 or fallback > fuse - margin:
        return (False, "fallback_over_fuse")
    if not meter_fresh:
        return (False, "meter_stale")
    return (True, "ok")


def per_car_ceiling_a(spec, fuse_a, margin_a=0.0, meter_fresh=True):
    """Bruttotak per bil (A): laddarens max_a när grinden är uppfylld, annars
    högst huvudsäkringen - exakt dagens tak. Nettotaket (ev_cap_a) och
    lastsidans tak gäller alltid ovanpå detta."""
    spec = spec or {}
    try:
        max_a = int(spec.get("max_a") or 16)
    except (TypeError, ValueError):
        max_a = 16
    allowed, _why = over_fuse_gate(spec, fuse_a, margin_a, meter_fresh)
    if allowed:
        return max_a
    try:
        return max(0, min(max_a, int(float(fuse_a))))
    except (TypeError, ValueError):
        return max_a


def clamp_ev_limits_gated(limits, cap_a, ceilings, min_charge_a=6):
    """Slutklampen: först per bil mot sitt bruttotak (ceilings, se
    per_car_ceiling_a), sedan summan mot nettotaket cap_a. Gäller alla
    vägar - plan, force, sol, Grid Rewards, gäst, switch-only - så ingen
    av dem kan beordra en bil över säkringen utan grinden, och summan
    aldrig över det fasvisa nettotaket. cap_a None ändrar inte summan
    (okänt påstås inte vara 0), men bruttotaket per bil gäller ändå."""
    out = {}
    for k, v in (limits or {}).items():
        a = max(0, int(v or 0))
        ceil = (ceilings or {}).get(k)
        if ceil is not None:
            a = min(a, max(0, int(ceil)))
        out[k] = a
    return clamp_ev_limits(out, cap_a, min_charge_a=min_charge_a)


# Ärlig förklaring där bruttotaket binder (logg + appens limit_note).
# Siffrorna blir # i i18n-nycklarna; texterna finns på alla 15 språk.
OVER_FUSE_WHY = {
    "max_a_not_explicit": "Laddningen hålls inom huvudsäkringen (# A) trots solöverskott: laddarens maxström är inte angiven i installationen, så en högre order är inte verifierat säker om styrningen dör.",
    "fallback_not_verified": "Laddningen hålls inom huvudsäkringen (# A) trots solöverskott: laddarens fallback-ström är inte verifierad. Verifiera i laddarens app att den själv faller tillbaka till högst säkringen utan styrning och sätt fallback_a och fallback_verified i installationen för att ladda snabbare på sol.",
    "fallback_missing": "Laddningen hålls inom huvudsäkringen (# A) trots solöverskott: laddarens fallback-ström (fallback_a) saknas i installationen.",
    "fallback_over_fuse": "Laddningen hålls inom huvudsäkringen (# A) trots solöverskott: laddarens angivna fallback-ström ligger över huvudsäkringen minus säkerhetsmarginalen.",
    "meter_stale": "Laddningen hålls inom huvudsäkringen (# A): elmätaren svarar inte, så laddning över säkringen är inte verifierat säker just nu.",
    "fuse_unknown": "Laddningen hålls inom huvudsäkringen trots solöverskott: huvudsäkringens storlek är okänd.",
}


def over_fuse_explanation(spec, fuse_a, margin_a=0.0, meter_fresh=True):
    """Förklaringstext när bilen KUNDE ha laddat över säkringen (max_a över
    säkringen) men grinden stoppar det; annars "". Bara då taket binder -
    en vanlig 16 A-box på 25 A säkring ska inte få en varning den inte bett om."""
    spec = spec or {}
    try:
        max_a = int(spec.get("max_a") or 16)
        fuse = float(fuse_a)
    except (TypeError, ValueError):
        return ""
    if max_a <= fuse:
        return ""
    allowed, why = over_fuse_gate(spec, fuse_a, margin_a, meter_fresh)
    if allowed:
        return ""
    text = OVER_FUSE_WHY.get(why, "")
    return text.replace("#", f"{fuse:g}", 1) if text else ""
