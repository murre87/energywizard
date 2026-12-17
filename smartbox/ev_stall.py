"""Stalled-charging-vaktens tidlogik: beordrad ström men ~0 A uppmätt.

Anton/odlan 2026-12-16/17: en full Kia utan SOC (status ready_to_charge,
0 kW) tvingades med turn_on var ~9:e minut, 58 gånger på en natt.
Backoff-formeln i main.py satte om klockan så att nästa försök kom efter
8 minuter igen, och 25-minuterslarmet kunde aldrig nås eftersom den
uppmätta stall-tiden nollställdes vid varje försök.

Här: första försöket efter 8 minuter (Leaf-incidenten 2026-10-30: en
fastnad bil ska väckas snabbt), därefter högst var 15:e minut, och larm
en gång när bilen stått stilla i 25 minuter sammanlagt - oavsett
försök. En bil laddboxen sagt completed om når aldrig hit (main.py
nollställer vakten då); utan completed-bevis påstår vi aldrig att bilen
är full, vi bara slutar hamra på den.
"""

FIRST_RETRY_MIN = 8.0
RETRY_EVERY_MIN = 15.0
ALERT_MIN = 25.0


class StallWatch:
    """En bil: check(now_ts) -> (tvinga turn_on nu, larma nu)."""

    def __init__(self):
        self.first_seen = None
        self.last_retry = None
        self.alerted = False

    def reset(self):
        self.first_seen = None
        self.last_retry = None
        self.alerted = False

    def stalled_min(self, now_ts):
        if self.first_seen is None:
            return 0.0
        return max(0.0, (float(now_ts) - self.first_seen) / 60.0)

    def check(self, now_ts):
        now_ts = float(now_ts)
        if self.first_seen is None:
            self.first_seen = now_ts
            return (False, False)
        stalled = self.stalled_min(now_ts)
        alert = stalled >= ALERT_MIN and not self.alerted
        if alert:
            self.alerted = True
        retry = stalled >= FIRST_RETRY_MIN and (
            self.last_retry is None
            or (now_ts - self.last_retry) / 60.0 >= RETRY_EVERY_MIN)
        if retry:
            self.last_retry = now_ts
        return (retry, alert)
