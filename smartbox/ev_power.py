"""ev_power.py - bilens maxeffekt (evs[].max_charge_kw) <-> laddström.

Planeraren och motorn räknade tidigare kW <-> A som 230 V x antal faser (1 eller 3). Det stämmer inte för en bil som
drar två faser (t.ex. ID.4 med tvåfasig ombordladdare: 16 A ger ~7,4 kW, inte 11 kW) eller en som själv begränsar sig.

max_charge_kw = den effekt bilen faktiskt drar när laddaren erbjuder max_a ampere. Då är kW per ampere
max_charge_kw / max_a, oavsett hur många faser bilen drar - och samma tal används åt båda hållen (plan: kW per kvart,
motor: kW -> ampere till laddaren), så planen och laddgränsen hänger ihop.
Utan max_charge_kw är beteendet exakt som förut (230 V x faser).

Rena funktioner utan I/O - testas i tests/test_ev_power.py.
"""

V_PHASE = 230.0


def charger_phase_currents(state, house_a=None):
    """Laddboxens ström per fas för säkringsskyddet (#1274).

    Uppmätta current_l1/l2/l3 vinner. Saknas de uppskattas strömmen ur
    uppmätt current_a eller laddeffekt. En inställd gräns (current_is_limit)
    räknas inte som verklig ström. 3-fas läggs på alla faser; 1-fas eller
    okänt lågt effektläge läggs på den mest belastade husfasen.
    """
    if not state:
        return [0.0, 0.0, 0.0]
    measured = [state.get(f"current_l{i}") for i in (1, 2, 3)]
    if any(v is not None for v in measured):
        out = []
        for v in measured:
            try:
                out.append(max(0.0, float(v or 0.0)))
            except (TypeError, ValueError):
                out.append(0.0)
        return out
    amps = None
    if not state.get("current_is_limit"):
        try:
            if state.get("current_a") is not None:
                amps = float(state["current_a"])
        except (TypeError, ValueError):
            amps = None
    power = None
    try:
        if state.get("power_kw") is not None:
            power = float(state["power_kw"])
    except (TypeError, ValueError):
        power = None
    phases = phase_count(state.get("phases"))
    if (amps is None or amps <= 0) and power and power > 0:
        if phases == 1 or (phases is None and power < 4.0):
            amps = power * 1000.0 / V_PHASE
            phases = 1
        else:
            amps = power * 1000.0 / (3.0 * V_PHASE)
            phases = 3 if phases is None else phases
    if amps is None or amps < 0.3:
        return [0.0, 0.0, 0.0]
    if phases == 3 or (phases is None and (power or 0) >= 4.0):
        return [amps, amps, amps]
    idx = 0
    if house_a and len(house_a) >= 3 and all(x is not None for x in house_a[:3]):
        idx = max(range(3), key=lambda i: float(house_a[i] or 0.0))
    out = [0.0, 0.0, 0.0]
    out[idx] = amps
    return out


def _pos(value):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    return v if v > 0 else 0.0


def phase_count(value):
    """Laddboxens fasläge som 1, 3 eller None (okänt).

    Tar allt som förekommer: heltal, "1"/"3", drivrutinens minne "SinglePhase"/"ThreePhase" och Easee-sensorns
    (sensor.*_faslage) "single"/"three"/"auto" - oavsett versaler. "auto" = laddboxen får välja själv och räknas som 3.
    2026-12-13: jämförelsen var skiftlägeskänslig ('Single' in ...), så sensorns "single" lästes aldrig som 1-fas."""
    if value is None:
        return None
    s = str(value).strip().lower()
    if s in ("1", "1.0") or "single" in s or s.startswith(("1_", "1-", "1 ")):
        return 1
    if s in ("3", "3.0") or "three" in s or "auto" in s or s.startswith(("3_", "3-", "3 ")):
        return 3
    return None


def kw_per_amp(max_charge_kw, max_a, phases):
    """kW per ampere (laddarens gräns per fas)."""
    p, a = _pos(max_charge_kw), _pos(max_a)
    if p > 0 and a > 0:
        return p / a
    return V_PHASE * phases / 1000.0


def amps_for_kw(kw, max_charge_kw, max_a, phases):
    """Heltalsampere som motsvarar kw (0 om kw <= 0)."""
    if kw is None or kw <= 0:
        return 0
    return int(round(kw / kw_per_amp(max_charge_kw, max_a, phases)))


class PhaseSwitchGate:
    """Spärr mot fasbytesloop (EW-A2R4B, Pavan/Perth 2026-12-23).

    En OCPP-box som lästes som 1-fas (mätvärden visar bara L1, eller boxen
    är enfasigt kopplad) fick återställning till 3-fas begärd varje minut i
    298 minuter. Varje försök sätter gränsen 0 A och blockerar motorns
    EV-block (gräns + start) den minuten, så i skarpt läge hade laddaren
    aldrig startat. Samma mål får därför bara försökas med växande paus
    (15, 30, 60, 120 min, högst 4 h); mellan försöken laddar bilen på de
    faser boxen faktiskt kör. Ett annat mål är ett nytt beslut och går
    direkt. Når fasläget målet, bilen kopplas ur eller läget går
    skugga->skarp rensas spärren (clear/note_current)."""

    BASE_PAUSE_S = 15 * 60
    MAX_PAUSE_S = 4 * 3600

    def __init__(self):
        self._attempts = {}  # car_id -> (mål, senaste försök ts, antal försök)

    def should_attempt(self, car_id, target, now_ts):
        if target not in (1, 3):
            return False
        prev = self._attempts.get(car_id)
        if prev and prev[0] == target:
            pause = min(self.BASE_PAUSE_S * 2 ** (prev[2] - 1), self.MAX_PAUSE_S)
            if now_ts - prev[1] < pause:
                return False
            self._attempts[car_id] = (target, now_ts, prev[2] + 1)
        else:
            self._attempts[car_id] = (target, now_ts, 1)
        return True

    def note_current(self, car_id, current):
        prev = self._attempts.get(car_id)
        if prev and prev[0] == current:
            self._attempts.pop(car_id, None)

    def clear(self, car_id=None):
        if car_id is None:
            self._attempts.clear()
        else:
            self._attempts.pop(car_id, None)
