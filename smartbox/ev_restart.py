"""Minsta tid mellan laddstopp och ny start (#1274).

Zaptec Go låste sig med "Laddningen har stoppats för många gånger" när
EnergyWizard startade och stoppade ungefär varannan minut. Säkringsskyddet
får fortfarande stoppa direkt. En ny start efter ett stopp väntar
MIN_RESTART_S, så boxen inte hinner räkna upp samma låsning.

Fasbyte har redan en egen paus och räknas inte som ett sådant stopp.
Urkoppling och övergång från skugga till skarp styrning nollställer väntan.
"""

MIN_RESTART_S = 300.0  # fem minuter, samma hålltid som +1 A-ökningen


class RestartHold:
    def __init__(self, min_s=MIN_RESTART_S):
        self.min_s = float(min_s)
        self._sent = {}
        self._stopped_at = {}

    def clear(self, car_id=None):
        if car_id is None:
            self._sent.clear()
            self._stopped_at.clear()
            return
        self._sent.pop(car_id, None)
        self._stopped_at.pop(car_id, None)

    def note_sent(self, car_id, amps, now, *, phase_switch=False):
        """Spara en skickad gräns. Stopptiden sätts bara när laddningen går från på till 0."""
        try:
            amps = int(amps or 0)
        except (TypeError, ValueError):
            amps = 0
        prev = self._sent.get(car_id)
        if (prev is not None and prev > 0 and amps <= 0 and not phase_switch):
            self._stopped_at[car_id] = float(now)
        if amps > 0:
            self._stopped_at.pop(car_id, None)
        self._sent[car_id] = amps

    def hold(self, car_id, wanted_a, now):
        """(amps, sekunder_kvar). Stopp och strömändring går direkt. Start efter stopp väntar."""
        try:
            wanted = int(wanted_a or 0)
        except (TypeError, ValueError):
            wanted = 0
        if wanted <= 0:
            return 0, None
        stopped = self._stopped_at.get(car_id)
        if stopped is None:
            return wanted, None
        left = self.min_s - (float(now) - float(stopped))
        if left > 0:
            return 0, left
        return wanted, None

    def reason(self, left_s):
        minutes = max(1, int(round(float(left_s) / 60.0)))
        return (f"Laddningen väntar {minutes} min efter senaste stopp, "
                "så laddboxen inte låser sig av täta starter.")
