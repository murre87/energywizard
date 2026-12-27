"""Känd last för vitvaror utan effektsensor (Miele/Bosch/Siemens i HA).

Miele-integrationen ger status (sensor.tvattmaskin = in_use) och en
energiräknare per program (kWh, 0,1-steg) men ingen effekt. Utan den
räknas tvättmaskinens ~2 kW värmeelement som OFÖRKLARAD last och
notisen larmar falskt (Emil 2026-12-27).

Effekten räknas ur räknarens ökning: 0,1 kWh på ~3 min = ~2 kW.
Uppskattningen hålls kvar i HOLD_S efter senaste ökning (stegen är
grova) och nollas när statusen säger att programmet inte kör eller
räknaren nollställs till nästa program. Det är en beräknad effekt,
inte en mätning - den används bara för att förklara last, aldrig
för styrning eller besparing.
"""

RUNNING_STATES = {"in_use", "running", "on", "washing", "drying", "program_running"}
HOLD_S = 360.0          # håll senaste uppskattning 6 min efter senaste energisteg
MAX_W = 4000.0          # tak: ett steg på kort tid ska inte ge orimlig effekt


class EnergyPowerEstimator:
    """En vitvara: mata in (tid, energiräknare kWh, status) -> beräknad effekt W."""

    def __init__(self):
        self._last_ts = None
        self._last_kwh = None
        self._est_w = 0.0
        self._est_ts = None

    def update(self, now_ts, energy_kwh, status=None):
        running = None if status is None else str(status).strip().lower() in RUNNING_STATES
        if running is False:
            self._last_ts = self._last_kwh = self._est_ts = None
            self._est_w = 0.0
            return 0.0
        if energy_kwh is None:
            return self._held(now_ts)
        try:
            kwh = float(energy_kwh)
        except (TypeError, ValueError):
            return self._held(now_ts)
        if self._last_kwh is not None and kwh < self._last_kwh - 1e-9:
            # Räknaren nollställd = nytt program. Börja om, gissa ingen effekt än.
            self._last_ts, self._last_kwh, self._est_w, self._est_ts = now_ts, kwh, 0.0, None
            return 0.0
        if self._last_kwh is not None and kwh > self._last_kwh + 1e-9 and now_ts > self._last_ts:
            dt = now_ts - self._last_ts
            self._est_w = min(MAX_W, (kwh - self._last_kwh) * 3_600_000.0 / dt)
            self._est_ts = now_ts
            self._last_ts, self._last_kwh = now_ts, kwh
        elif self._last_kwh is None:
            self._last_ts, self._last_kwh = now_ts, kwh
        return self._held(now_ts)

    def _held(self, now_ts):
        if self._est_ts is None or now_ts - self._est_ts > HOLD_S:
            return 0.0
        return self._est_w
