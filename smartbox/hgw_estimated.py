"""Beräknad HGW för Husdata (#587) - EnergyWizards egen kod, inte vendored driver.

Husdata saknar HGW-register; signaturen verifierades mot pumpdisplayen hos Emil
2026-12-19. Märks alltid beräknad i UI:t.

Två vägar till aktiv HGW under husvärme (kompressor på, växelventil mot hus,
ingen tillsats, hetgas > 65 °C):
1. Tanktoppen stiger >= 2 °C inom 60 min (HGW-växlaren laddar tanken).
2. Mättad tank: tanktoppen redan hög och stabil (Emils livevärden 2026-12-24:
   58 °C platt, hetgas 72 °C, displayen visade HGW). En mättad tank kan inte
   stiga mer, så stigningskravet i väg 1 missar den alltid. Stabil hög topp
   under pågående husvärme med varm hetgas räknas därför som HGW — men bara
   när toppen ligger minst 2 °C UNDER varmvattenmålet (water_setpoint). Ligger toppen på
   eller över målet är tanken redan nöjd och står bara stilla; det falsktriggade
   hos Emil 2026-12-27 (60 °C platt, mål 60 °C, hetgas 73 °C, ingen HGW).
   Även 1 °C under målet räcker inte: en välisolerad tank står stilla av sig
   själv där (Emil 2026-12-28: 59 °C platt efter timmars avkylning 64 -> 59 °C,
   mål 60 °C, hetgas 73 °C, ingen HGW). Det äkta fallet 2026-12-24 låg 2-3 °C
   under målet.
"""
import time

POST_VV_GRACE_S = 600.0      # 10 min karenstid efter hotwater_valve == 1 (undvik eftervärme)
MAX_GAP_S = 300.0            # glapp > 5 min återställer pågående husvärmepass
WINDOW_S = 3600.0            # 60 min rullande fönster för >= 2 °C-stigningen
MIN_RISE_C = 2.0             # minsta ökning i tanktoppen (1 °C falsktriggade på avrundning)
MIN_HOT_GAS_C = 65.0        # hetgasen måste vara varm nog för HGW-växlaren
SATURATED_MIN_C = 56.0       # tanktopp så här hög räknas som mättad (Emil: 58 °C platt)
SATURATED_RANGE_C = 1.0      # toppen får variera högst så här mycket = stabil
SATURATED_HOLD_S = 1200.0    # stabil hög topp så här länge under husvärme = HGW
SATURATED_BELOW_SETPOINT_C = 2.0  # toppen måste ligga minst så här långt under varmvattenmålet


def _num(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


class HgwDetector:
    """Tillståndsfull HGW-detektor för Husdata H66 (helt ren logik, ingen I/O)."""

    def __init__(self):
        self.reset()

    def reset(self):
        self._last_vv_ts = None
        self._pts = []
        self._active = False
        self._sat_since = None
        self._sat_min = None
        self._sat_max = None

    def _sat_reset(self):
        self._sat_since = None
        self._sat_min = None
        self._sat_max = None

    def update(self, compressor_running, hotwater_valve, water_temp, hot_gas_temp=None, now_ts=None, aux_heat=False, water_setpoint=None):
        """Returnerar 1 (HGW aktiv), 0 (ej aktiv) eller None (saknad grunddata)."""
        if compressor_running is None:
            return None
        ts = float(time.time() if now_ts is None else now_ts)
        comp = bool(compressor_running)
        vv = bool(hotwater_valve) if hotwater_valve is not None else False
        w = _num(water_temp)
        hg = _num(hot_gas_temp)
        wsp = _num(water_setpoint)

        if vv:
            self._last_vv_ts = ts
            self._pts.clear()
            self._active = False
            self._sat_reset()
            return 0

        if aux_heat:
            # Tillsats i fönstret: stigningen kan komma från elpatronen, inte HGW.
            self._pts.clear()
            self._active = False
            self._sat_reset()
            return 0

        if not comp:
            self._pts.clear()
            self._active = False
            self._sat_reset()
            return 0

        if w is None:
            return None

        if self._last_vv_ts is not None and (ts - self._last_vv_ts) < POST_VV_GRACE_S:
            self._pts.clear()
            self._active = False
            self._sat_reset()
            return 0

        if self._pts and (ts - self._pts[-1][0]) > MAX_GAP_S:
            self._pts.clear()
            self._active = False
            self._sat_reset()

        cutoff = ts - WINDOW_S
        self._pts = [(t, wt) for (t, wt) in self._pts if t >= cutoff]
        min_w = min((wt for _, wt in self._pts), default=w)

        if not self._active:
            hg_ok = hg is not None and hg > MIN_HOT_GAS_C
            if hg_ok and w >= min_w + MIN_RISE_C and len(self._pts) >= 2:
                self._active = True
            elif hg_ok and w >= SATURATED_MIN_C and (wsp is None or w <= wsp - SATURATED_BELOW_SETPOINT_C):
                # Mättad tank: stabil hög topp, ingen stigning att se.
                if self._sat_since is None:
                    self._sat_since, self._sat_min, self._sat_max = ts, w, w
                else:
                    self._sat_min = min(self._sat_min, w)
                    self._sat_max = max(self._sat_max, w)
                    if self._sat_max - self._sat_min > SATURATED_RANGE_C:
                        # Toppen rör sig: börja om stabilitetsfönstret härifrån.
                        self._sat_since, self._sat_min, self._sat_max = ts, w, w
                if ts - self._sat_since >= SATURATED_HOLD_S:
                    self._active = True
            else:
                self._sat_reset()

        self._pts.append((ts, w))
        return 1 if self._active else 0


