"""Skydd mot börvärdes-spam till värmepumpen.

Pavan (Perth) 2026-12-19: huset har ingen läsbar värmepump, drivrutinen
svarade False på varje skrivning, och motorn loggade "Sätter pumpens
måltemp till 22.0°C..." varje minut för alltid — det såg ut som att
EnergyWizard värmde huset i 37 °C värme.

Regler:
- Ingen värmepump (Null-drivrutin) -> skriv aldrig, logga aldrig.
- Misslyckad skrivning -> vänta RETRY_S innan samma värde provas igen
  (ett nytt mål provas direkt). Logga misslyckandet en gång per försök,
  inte varje minut.
- Lyckad skrivning nollställer felskyddet, men samma mål skrivs inte om
  oftare än RETRY_S. Pavan EW-FY37S: drivrutinen svarade True (skuggläge/
  HA accepterade) men börvärdet gick inte att läsa tillbaka, så motorn
  loggade/skrev samma 15,0 °C varje minut i timmar. Ett nytt mål går direkt.
- Simulerad skrivning (skuggläge eller obekräftad overifierad pump,
  #1121) räknas för sig: samma simulerade mål journalförs högst en gång
  per RETRY_S, men den blockerar aldrig den första verkliga skrivningen
  efter att ägaren bekräftat aktiv styrning. Förr svarade drivrutinen
  True i skuggläge och vakten trodde värdet redan var skickat, så den
  riktiga skrivningen väntade i 15 minuter efter bekräftelsen.
"""
from __future__ import annotations

RETRY_S = 900.0


class PumpWriteGuard:
    def __init__(self, retry_s: float = RETRY_S, max_writes_per_day: int | None = None):
        self.retry_s = retry_s
        # Skrivtak per dygn (#1047 Thermia Sigrin: komfortratten ska inte
        # vridas oftare än ~12 gånger/dygn). Bara verkliga skrivningar
        # räknas, aldrig simulerade i skuggläge.
        self.max_writes_per_day = max_writes_per_day
        self._write_times: list[float] = []
        self._failed_target = None
        self._failed_at = None
        self._sent_target = None
        self._sent_at = None
        self._sim_target = None
        self._sim_at = None

    def should_attempt(self, target, now: float, *, has_pump: bool,
                       simulated: bool = False) -> bool:
        if not has_pump:
            return False
        if simulated:
            # Journalen ska inte fyllas med samma simulerade mål varje
            # minut, och ett mål som nyss skickats på riktigt behöver
            # inte simuleras om direkt efteråt.
            if (self._sim_at is not None and target == self._sim_target
                    and (now - self._sim_at) < self.retry_s):
                return False
            if (self._sent_at is not None and target == self._sent_target
                    and (now - self._sent_at) < self.retry_s):
                return False
            return True
        if self.max_writes_per_day:
            self._write_times = [t for t in self._write_times if now - t < 86400.0]
            if len(self._write_times) >= self.max_writes_per_day:
                return False
        # Verklig skrivning: bara verkliga försök blockerar. En simulerad
        # skrivning av samma mål säger ingenting om pumpen (#1121).
        if (self._sent_at is not None and target == self._sent_target
                and (now - self._sent_at) < self.retry_s):
            return False
        if self._failed_at is None or target != self._failed_target:
            return True
        return (now - self._failed_at) >= self.retry_s

    def record(self, target, ok: bool, now: float, *, simulated: bool = False) -> None:
        if simulated:
            self._sim_target = target
            self._sim_at = now
            return
        if self.max_writes_per_day:
            self._write_times.append(now)
        if ok:
            self._failed_target = None
            self._failed_at = None
            self._sent_target = target
            self._sent_at = now
        else:
            self._failed_target = target
            self._failed_at = now
