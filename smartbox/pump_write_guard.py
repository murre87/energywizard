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
- Lyckad skrivning nollställer skyddet.
"""
from __future__ import annotations

RETRY_S = 900.0


class PumpWriteGuard:
    def __init__(self, retry_s: float = RETRY_S):
        self.retry_s = retry_s
        self._failed_target = None
        self._failed_at = None

    def should_attempt(self, target, now: float, *, has_pump: bool) -> bool:
        if not has_pump:
            return False
        if self._failed_at is None or target != self._failed_target:
            return True
        return (now - self._failed_at) >= self.retry_s

    def record(self, target, ok: bool, now: float) -> None:
        if ok:
            self._failed_target = None
            self._failed_at = None
        else:
            self._failed_target = target
            self._failed_at = now
