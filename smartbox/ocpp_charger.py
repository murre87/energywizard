"""OcppChargerDriver: laddbox direkt via EnergyWizards inbyggda OCPP-server.

Bor i core (inte vendored drivers/), som manual_car.py. Laddboxen kopplar upp
sig mot ocpp_server.py; drivrutinen läser status/mätvärden ur registret och
skickar kommandon tillbaka samma väg:

  - Strömgräns: SetChargingProfile. Pågående session -> TxProfile på
    transaktionen; annars ChargePointMaxProfile (laddboxens tak tills vidare).
    Enheten är ampere (chargingRateUnit "A"), som generiska OCPP-drivrutinen
    via HA lärde oss: 0 A betyder pausa (SuspendedEVSE), sessionen lever kvar
    och laddningen fortsätter när gränsen höjs - till skillnad från
    RemoteStop som avslutar sessionen och bilen kanske inte startar om.
  - 1-5 A höjs till 6 A (IEC 61851 levererar inte under 6 A).
  - turn_on: RemoteStartTransaction (om bilen är inkopplad men sessionen
    inte startat). turn_off: gräns 0 A.
  - Högst en skrivning per 10 s per laddbox, samma takt som generiska
    drivrutinen; samma gräns skrivs inte om.

Skuggläge: drivrutinen byggs genom house_config._shadow_guard_charger som
alla andra laddboxar, så i skuggläge skickas ingenting. En laddbox som bara
kopplat upp sig men inte lagts till i installationen får inga kommandon
alls (se ocpp_server.py).

ALDRIG verifierad mot riktig hårdvara ännu - skuggläge först, sedan skarp
med verifiering som vanligt.
"""
from __future__ import annotations

import time

import ocpp_server
from drivers.charger import ChargerDriver
from drivers.charger_generic import MIN_CHARGE_A, MIN_WRITE_INTERVAL_S, normalize_status

DRIVER = "ocpp"
ID_TAG = "EnergyWizard"


def _profile_payload(station, amps: float, phases: int | None) -> dict:
    period = {"startPeriod": 0, "limit": float(amps)}
    if phases in (1, 3):
        period["numberPhases"] = phases
    schedule = {"chargingRateUnit": "A", "chargingSchedulePeriod": [period]}
    if station is not None and station.transaction_id is not None:
        profile = {"chargingProfileId": 2, "stackLevel": 2,
                   "chargingProfilePurpose": "TxProfile",
                   "chargingProfileKind": "Absolute",
                   "transactionId": station.transaction_id,
                   "chargingSchedule": schedule}
        return {"connectorId": 1, "csChargingProfiles": profile}
    profile = {"chargingProfileId": 1, "stackLevel": 1,
               "chargingProfilePurpose": "ChargePointMaxProfile",
               "chargingProfileKind": "Absolute",
               "chargingSchedule": schedule}
    return {"connectorId": 0, "csChargingProfiles": profile}


class OcppChargerDriver(ChargerDriver):
    supports_phase_switch = False
    switch_only = False
    own_load_balancing = False
    grid_limit_a = None

    def __init__(self, id: str = "", phases=None, registry=None):
        self.id = str(id or "")
        try:
            self._phases = int(phases) if str(phases) in ("1", "3") else None
        except (TypeError, ValueError):
            self._phases = None
        self._registry = registry or ocpp_server.REGISTRY
        self._registry.mark_configured(self.id)
        self._last_write = {"amps": None, "t": 0.0, "generation": None}

    @property
    def has_current_limit(self) -> bool:
        return True

    def _station(self):
        return self._registry.get(self.id)

    def read_state(self) -> dict:
        st = self._station()
        if st is None or not st.connected:
            return {"status": "offline", "current_a": None, "phases": self._phases,
                    "power_kw": None, "connected": False}
        return {
            "status": normalize_status(st.status),
            "current_a": st.limit_a if st.limit_a is not None else st.current_a,
            "phases": st.phases_seen or self._phases,
            "power_kw": (st.power_w / 1000.0) if st.power_w is not None else None,
            "connected": True,
            "soc": st.soc,
            "energy_wh": st.energy_wh,
        }

    def _call(self, action: str, payload: dict) -> dict | None:
        st = self._station()
        if st is None or not st.connected or st._conn is None:
            print(f"⚠️ OCPP-laddbox {self.id}: inte uppkopplad, {action} skickades inte")
            return None
        return st._conn.call(action, payload)

    def set_limit_a(self, amps: int, reason: str | None = None) -> bool:
        amps = int(amps)
        if 0 < amps < MIN_CHARGE_A:
            amps = MIN_CHARGE_A
        now = time.monotonic()
        st = self._station()
        generation = st.generation if st is not None else None
        # Samma gräns skrivs inte om — men bara på samma anslutning. Efter
        # återanslutning kan boxen ha tappat profilen; att svara True utan
        # att skicka vore fake-success (Pavan 2026-12-19).
        if (self._last_write["amps"] == amps
                and self._last_write.get("generation") == generation
                and st is not None and st.connected):
            return True
        if now - self._last_write["t"] < MIN_WRITE_INTERVAL_S and self._last_write["amps"] is not None:
            return False
        reply = self._call("SetChargingProfile", _profile_payload(st, amps, self._phases))
        ok = bool(reply) and str(reply.get("status") or "").lower() == "accepted"
        if ok:
            self._last_write = {"amps": amps, "t": now, "generation": generation}
            if st is not None:
                st.limit_a = float(amps)
                self._registry.publish_status(ocpp_server.port_from_env())
            print(f"🔌 OCPP-laddbox {self.id}: strömgräns {amps} A"
                  + (f" ({reason})" if reason else ""))
        else:
            print(f"⚠️ OCPP-laddbox {self.id}: laddboxen tog inte emot gränsen {amps} A ({reply})")
        return ok

    def set_phases(self, phases: int) -> None:
        # Fasbyte via OCPP är numberPhases i profilen; motorn sätter det via
        # bilens fasval i profilen i stället för ett separat kommando.
        if phases in (1, 3):
            self._phases = phases

    def turn_on(self) -> None:
        st = self._station()
        if st is not None and st.transaction_id is not None:
            # Session pågår: höj gränsen från paus i stället för ny start.
            if self._last_write["amps"] == 0:
                self._last_write = {"amps": None, "t": 0.0, "generation": None}
                self.set_limit_a(MIN_CHARGE_A, reason="starta igen")
            return
        reply = self._call("RemoteStartTransaction",
                           {"connectorId": 1, "idTag": ID_TAG})
        if not reply or str(reply.get("status") or "").lower() != "accepted":
            print(f"⚠️ OCPP-laddbox {self.id}: RemoteStart avvisades ({reply})")

    def turn_off(self) -> None:
        self._last_write = {"amps": None, "t": 0.0, "generation": None}
        self.set_limit_a(0, reason="stäng av")


def add_ocpp_charger(cfg: dict, station_id, phases=None) -> dict:
    """Lägg till en uppkopplad OCPP-laddbox i installationen (chargers[]).

    Samma form som en laddare utan bil från skanningen: den går sedan att
    välja till en manuell bil eller kopplas av handskakningen. Finns den
    redan (samma id) ändras inget - dubbeltryck ska inte ge dubbla boxar.
    """
    sid = str(station_id or "").strip()
    if not ocpp_server._ID_OK.match(sid):
        raise ValueError("Ogiltigt laddbox-id.")
    chargers = cfg.setdefault("chargers", [])
    if not isinstance(chargers, list):
        raise ValueError("chargers måste vara en lista.")
    for ch in chargers:
        if isinstance(ch, dict) and str(ch.get("id")) == sid:
            if ch.get("driver") != DRIVER:
                raise ValueError("En annan laddbox med samma id finns redan.")
            return ch
    for ev in cfg.get("evs") or []:
        ch = (ev or {}).get("charger") if isinstance(ev, dict) else None
        if isinstance(ch, dict) and str(ch.get("id")) == sid and ch.get("driver") == DRIVER:
            return ch
    entry = {"id": sid, "driver": DRIVER, "phases": int(phases) if str(phases) in ("1", "3") else "auto",
             "max_a": 16}
    chargers.append(entry)
    return entry
