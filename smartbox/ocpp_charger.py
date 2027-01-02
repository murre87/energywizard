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

Faser (FTW-lärdom): en order på 6 A enfas får aldrig bli 6 A på tre faser
(4,1 kW mot huvudsäkringen i stället för 1,4 kW). Kan boxen växla läses ur
GetConfiguration-nyckeln ConnectorSwitch3to1PhaseSupported (ocpp_server.py);
saknas den lär sig drivrutinen av profilavslag med numberPhases och av
mätvärden som visar tre faser trots enfasorder. En box som bevisligen inte
kan växla får ordern omräknad till de faser den är kopplad på (installerad
fasuppgift, annars flesta faser mätvärden visat, annars 3 som värsta fall):
samma totala effekt eller mindre, och under 6 A per fas pausas det i
stället för att överskrida. Okänd förmåga gissas aldrig till "kan växla"
i loggen - den står som okänd tills boxen svarat eller bevisat det.

Boot (FTW #1940): efter omstart kan boxen stå på 0 A trots pågående
laddning, eller ha tappat vår profil helt. BootNotification höjer
generationen (ocpp_server.py) så motorns nästa order skickas om på riktigt
i stället för att dedupe svarar fake-True - åt båda hållen, även en
0 A-paus som annars hade tappats.

Skuggläge: drivrutinen byggs genom house_config._shadow_guard_charger som
alla andra laddboxar, så i skuggläge skickas ingenting. En laddbox som bara
kopplat upp sig men inte lagts till i installationen får inga kommandon
alls (se ocpp_server.py).

ALDRIG verifierad mot riktig hårdvara ännu - skuggläge först, sedan skarp
med verifiering som vanligt.
"""
from __future__ import annotations

import datetime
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
    # Absolute-profiler kräver startSchedule i OCPP 1.6; utan den accepterar
    # boxen profilen men tillämpar den aldrig (upptäckt mot Sourcefuls
    # enhetssimulator 2026-12-31: 10 A-gräns svarade Accepted, bilen drog
    # ändå 16 A). En minut bakåt så boxens klocka inte gör den framtida.
    start = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=1)
    schedule = {"chargingRateUnit": "A",
                "startSchedule": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "chargingSchedulePeriod": [period]}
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

    def __init__(self, id: str = "", phases=None, registry=None, phase_switch=None):
        self.id = str(id or "")
        try:
            self._phases = int(phases) if str(phases) in ("1", "3") else None
        except (TypeError, ValueError):
            self._phases = None
        # Installationens fasuppgift = kopplingen. _phases nedan är motorns
        # senaste fasval; de två får inte blandas ihop vid omräkning.
        self._wired_phases = self._phases
        # phase_switch i installationen (true/false) vinner över avläsning;
        # None = läs av boxen / lär av beteendet.
        self._phase_switch_cfg = phase_switch if isinstance(phase_switch, bool) else None
        self._intended = None      # (amps, phases) motorn senast bad om
        self._registry = registry or ocpp_server.REGISTRY
        self._registry.mark_configured(self.id)
        self._last_write = {"amps": None, "t": 0.0, "generation": None}
        self._shadow_released_generation = None  # EW-A2R4B: profilsläpp en gång per anslutning
        self._shadow_release_attempt = (None, 0.0)  # (generation, monotonic)

    @property
    def has_current_limit(self) -> bool:
        return True

    def _station(self):
        return self._registry.get(self.id)

    def read_state(self) -> dict:
        st = self._station()
        if st is None or not st.connected:
            return {"status": "offline", "current_a": None, "phases": self._phases,
                    "power_kw": None, "connected": False,
                    "phase_switch_supported": self.phase_switch_supported()}
        return {
            "status": normalize_status(st.status),
            "current_a": st.limit_a if st.limit_a is not None else st.current_a,
            "limit_a": st.limit_a,
            "phases": st.phases_seen or self._phases,
            "power_kw": (st.power_w / 1000.0) if st.power_w is not None else None,
            "phase_switch_supported": self.phase_switch_supported(),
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

    def phase_switch_supported(self):
        """True/False när det är känt, annars None (okänt - aldrig gissat)."""
        if self._phase_switch_cfg is not None:
            return self._phase_switch_cfg
        st = self._station()
        return st.phase_switch_supported if st is not None else None

    def _wired(self) -> int:
        """Faser boxen är kopplad på: installationen, annars flesta faser
        mätvärden visat, annars 3 (värsta fallet mot huvudsäkringen)."""
        if self._wired_phases in (1, 3):
            return self._wired_phases
        st = self._station()
        if st is not None and st.phases_seen_max in (1, 3):
            return st.phases_seen_max
        return 3

    def _learn_from_meter(self) -> None:
        """Enfasorder men mätvärden visar tre faser under laddning = boxen
        växlade inte, vad den än svarade på profilen. Markera det så nästa
        order räknas om i stället för att dra tredubbelt igen."""
        st = self._station()
        if st is None or self._intended is None:
            return
        amps, phases = self._intended
        if (phases == 1 and amps > 0 and st.phases_seen == 3
                and (st.power_w or 0) > amps * 230.0 * 1.5
                and self.phase_switch_supported() is not False):
            st.phase_switch_supported = False
            self._registry.publish_status(ocpp_server.port_from_env())
            print(f"⚠️ OCPP-laddbox {self.id}: enfasorder {amps} A men mätvärden "
                  f"visar 3 faser/{(st.power_w or 0) / 1000.0:.1f} kW - boxen kan "
                  "inte växla faser, order räknas om till kopplade faser")

    def _order_for_box(self, amps: int, phases) -> tuple[int, int | None]:
        """(amps, numberPhases) som faktiskt skickas. Kan boxen bevisligen
        inte växla och motorn bad om färre faser än kopplingen räknas
        strömmen om till samma totala effekt på kopplade faser; räcker det
        inte till 6 A per fas blir det paus (0), aldrig överskridande."""
        if amps <= 0 or phases not in (1, 3):
            return amps, phases
        if self.phase_switch_supported() is not False:
            return amps, phases
        wired = self._wired()
        if phases >= wired:
            return amps, wired
        per_phase = (amps * phases) // wired
        if per_phase < MIN_CHARGE_A:
            print(f"🔌 OCPP-laddbox {self.id}: {amps} A på {phases} fas går inte på "
                  f"{wired}-faskopplad box utan fasväxling (under {MIN_CHARGE_A} A/fas) "
                  "- pausar i stället för att dra mer än avsett")
            return 0, wired
        print(f"🔌 OCPP-laddbox {self.id}: {amps} A på {phases} fas räknas om till "
              f"{per_phase} A på {wired} faser (boxen kan inte växla)")
        return per_phase, wired

    def set_limit_a(self, amps: int, reason: str | None = None) -> bool:
        amps = int(amps)
        if 0 < amps < MIN_CHARGE_A:
            amps = MIN_CHARGE_A
        self._learn_from_meter()
        self._intended = (amps, self._phases)
        send_amps, send_phases = self._order_for_box(amps, self._phases)
        now = time.monotonic()
        st = self._station()
        generation = st.generation if st is not None else None
        # Samma gräns skrivs inte om — men bara på samma anslutning/boot.
        # Efter återanslutning/boot kan boxen ha tappat profilen eller stå
        # på 0 A trots laddning (FTW #1940); att svara True utan att skicka
        # vore fake-success (Pavan 2026-12-19).
        if (self._last_write["amps"] == send_amps
                and self._last_write.get("phases") == send_phases
                and self._last_write.get("generation") == generation
                and st is not None and st.connected):
            return True
        if now - self._last_write["t"] < MIN_WRITE_INTERVAL_S and self._last_write["amps"] is not None:
            return False
        reply = self._call("SetChargingProfile", _profile_payload(st, send_amps, send_phases))
        ok = bool(reply) and str(reply.get("status") or "").lower() == "accepted"
        if not ok and send_phases in (1, 3) and reply is not None:
            # Avslag på profil med numberPhases: boxen stöder inte fasval i
            # profilen. Lär det, och skicka omräknad order utan fasval i
            # stället för att lämna boxen på gammal (kanske 0 A) gräns.
            st2 = self._station()
            if st2 is not None and self._phase_switch_cfg is None:
                st2.phase_switch_supported = False
                self._registry.publish_status(ocpp_server.port_from_env())
            retry_amps, _ = self._order_for_box(amps, self._phases)
            print(f"⚠️ OCPP-laddbox {self.id}: profilen med numberPhases={send_phases} "
                  f"avvisades ({reply}) - boxen kan inte växla, skickar "
                  f"{retry_amps} A utan fasval")
            reply = self._call("SetChargingProfile", _profile_payload(st, retry_amps, None))
            ok = bool(reply) and str(reply.get("status") or "").lower() == "accepted"
            send_amps, send_phases = retry_amps, None
        if ok:
            self._last_write = {"amps": send_amps, "phases": send_phases,
                                "t": now, "generation": generation}
            if st is not None:
                st.limit_a = float(send_amps)
                self._registry.publish_status(ocpp_server.port_from_env())
            print(f"🔌 OCPP-laddbox {self.id}: strömgräns {send_amps} A"
                  + (f" ({reason})" if reason else ""))
        else:
            print(f"⚠️ OCPP-laddbox {self.id}: laddboxen tog inte emot gränsen {send_amps} A ({reply})")
        return ok

    def clear_limit(self) -> bool:
        """Ta bort EnergyWizards laddprofiler (ClearChargingProfile) så boxens egen gräns gäller igen.
        Systemtestet i skuggläge använder detta i stället för 0 A, som annars lämnar bilen pausad."""
        reply = self._call("ClearChargingProfile", {})
        ok = bool(reply) and str(reply.get("status") or "").lower() == "accepted"
        if ok:
            self._last_write = {"amps": None, "t": 0.0, "generation": None}
            st = self._station()
            if st is not None:
                st.limit_a = None
                self._registry.publish_status(ocpp_server.port_from_env())
            print(f"🔌 OCPP-laddbox {self.id}: laddprofilen borttagen, boxens egen gräns gäller")
        else:
            print(f"⚠️ OCPP-laddbox {self.id}: kunde inte ta bort laddprofilen ({reply})")
        return ok

    def release_for_shadow(self) -> bool:
        """Skuggläge ska släppa boxen till egen styrning (EW-A2R4B).

        En ChargePointMaxProfile på 0 A från en skarp paus (eller ett
        systemtest) ligger kvar i boxen över omstarter och blockerar start
        även när EnergyWizard gått tillbaka till skuggläge - skuggspärren
        blockerar ju även clear_limit. Motorn anropar detta under
        shadow.bypass() när skuggläget är på: ClearChargingProfile en gång
        per anslutning (generation), aldrig varje minut. Offline markeras
        inte som klart; avvisad rensning provas igen efter 15 min.
        Returnerar True bara när profilen faktiskt rensades nu."""
        st = self._station()
        if st is None or not st.connected or st._conn is None:
            return False
        if self._shadow_released_generation == st.generation:
            return False
        now = time.monotonic()
        gen, at = self._shadow_release_attempt
        if gen == st.generation and now - at < 900:
            return False
        self._shadow_release_attempt = (st.generation, now)
        if self.clear_limit():
            self._shadow_released_generation = st.generation
            return True
        return False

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
