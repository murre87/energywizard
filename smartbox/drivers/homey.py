"""Homey-drivrutiner (#1046, fas 1): värmepump, laddbox, bil, sol, batteri och spa
via Homeys lokala API - för hus där enheterna redan finns i Homey i stället för
Home Assistant.

Anslutning: BARA miljövariablerna HOMEY_URL (t.ex. http://192.168.1.50) och
HOMEY_API_KEY (Homeys API-nyckel). Nyckeln står aldrig i house_config.yaml och
loggas aldrig. I house_config.yaml anges bara driver: homey + device_id (Homeys
enhets-id) per sektion, se config/house_config.example.yaml.

API (Homeys dokumenterade lokala API):
  GET /api/manager/devices/device/                              -> {device_id: enhet, ...}
  PUT /api/manager/devices/device/{id}/capability/{capability}  {"value": ...}
med Authorization: Bearer <HOMEY_API_KEY>. Enhetens capabilitiesObj ger värde,
setable och min/max per capability.

Säkerhet, fas 1 (ALDRIG provad mot en riktig Homey):
  - Allowlist: bara energirelevanta enhetsklasser och capabilities nedan läses
    eller skrivs. locked/homealarm/garagedoor (och lås-/larmklasser) rörs
    ALDRIG, hur enheten än är konfigurerad.
  - Skrivning kräver control_unverified: true i installationen (samma mönster
    som FTW-drivrutinerna, ftw_device.py). Utan den läses allt som vanligt men
    varje skrivning blockeras och loggas ärligt som ej skickad.
  - Skuggläge (drivers.host.shadow, som HeishaMon/FTW): skrivningen loggas i
    skuggloggen och ingenting skickas, oavsett control_unverified.
  - Det en capability inte kan göra svarar ärligt False/None (värmekurva,
    varmvatten, spa-eco, batteri-auto utan lägescapability) - aldrig en gissning.
"""
import math
import os
import threading
import time
from datetime import datetime
from urllib.parse import quote

import requests

from drivers.battery import BatteryDriver
from drivers.car import CarDriver
from drivers.charger import ChargerDriver
from drivers.heatpump import HeatPumpDriver
from drivers.solar import SolarDriver
from drivers.spa import SpaDriver

_TIMEOUT = 5
_CACHE_TTL_S = 30.0

# Bara de här enhetsklasserna får läsas/skrivas. En enhet utan klass i svaret
# bedöms på capability-allowlisten ensam; en enhet med annan klass blockeras.
ALLOWED_CLASSES = frozenset({
    "thermostat", "heater", "evcharger", "electricvehicle",
    "solarpanel", "battery", "sensor", "socket",
})
# Aldrig, oavsett allt annat: lås, larm och garageport är inte energistyrning.
DENIED_CLASSES = frozenset({"lock", "homealarm", "garagedoor", "security"})
ALLOWED_CAPABILITIES = frozenset({
    "target_temperature", "measure_temperature",
    "measure_power", "meter_power", "measure_battery",
    "target_power", "target_power_mode",
    "evcharger_charging", "ev_charging_state",
})
DENIED_CAPABILITY_PREFIXES = ("locked", "homealarm", "garagedoor")


def _num(value):
    """Ändligt tal som float, annars None. bool är inte ett tal här."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


class HomeyClient:
    """Homeys lokala API: enhetslista med cache + capability-skrivning bakom
    allowlist, skuggläge och control_unverified. base_url/api_key läses ur
    HOMEY_URL/HOMEY_API_KEY när de inte ges uttryckligen (tester)."""

    def __init__(self, base_url=None, api_key=None, session=None,
                 cache_ttl_s=_CACHE_TTL_S, clock=None):
        raw = (base_url if base_url is not None else os.environ.get("HOMEY_URL", "")).strip().rstrip("/")
        if raw and "://" not in raw:
            raw = f"http://{raw}"
        self._base = raw if raw.startswith(("http://", "https://")) else ""
        self._key = (api_key if api_key is not None else os.environ.get("HOMEY_API_KEY", "")).strip()
        self._http = session or requests
        self._ttl = float(cache_ttl_s)
        self._clock = clock or time.time
        self._cache = None            # (tidpunkt, {device_id: enhet})
        self._lock = threading.Lock()
        self._warned = set()

    def __repr__(self):
        return f"<HomeyClient {self._base or 'ej konfigurerad'}>"   # aldrig nyckeln

    @property
    def configured(self) -> bool:
        return bool(self._base and self._key)

    def _warn_once(self, key, msg):
        if key not in self._warned:
            print(msg)
            self._warned.add(key)

    def _sanitize(self, text) -> str:
        """Feltext får aldrig bära nyckeln (t.ex. om ett undantag ekar headers)."""
        text = str(text)
        return text.replace(self._key, "<nyckel>") if self._key else text

    def _headers(self):
        return {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}

    def devices(self) -> dict:
        """{device_id: enhet} ur GET /api/manager/devices/device/, cachad i
        cache_ttl_s så sex adaptrar delar en hämtning. {} när Homey inte svarar
        eller HOMEY_URL/HOMEY_API_KEY saknas - läsning blir då None, inte fel."""
        if not self.configured:
            self._warn_once("config", "⚠️ Homey: HOMEY_URL/HOMEY_API_KEY saknas - "
                                      "läsning avstängd (nyckeln sätts i miljön, aldrig i house_config.yaml).")
            return {}
        now = self._clock()
        with self._lock:
            if self._cache and now - self._cache[0] < self._ttl:
                return self._cache[1]
        try:
            r = self._http.get(f"{self._base}/api/manager/devices/device/",
                               headers=self._headers(), timeout=_TIMEOUT)
            if getattr(r, "status_code", 200) != 200:
                self._warn_once("get", f"⚠️ Homey: enhetslistan svarade {r.status_code} - läsning avstängd tills den svarar.")
                return {}
            data = r.json()
        except (requests.RequestException, ValueError, AttributeError) as e:
            self._warn_once("get", f"⚠️ Homey: kunde inte läsa enhetslistan ({self._sanitize(e)})")
            return {}
        if not isinstance(data, dict):
            return {}
        with self._lock:
            self._cache = (now, data)
        return data

    def device(self, device_id):
        """Enheten, eller None om den saknas eller dess klass inte är allowlistad."""
        if not device_id:
            return None
        dev = self.devices().get(str(device_id))
        if not isinstance(dev, dict):
            return None
        cls = str(dev.get("class") or "").strip().lower()
        if cls in DENIED_CLASSES or (cls and cls not in ALLOWED_CLASSES):
            self._warn_once(f"class:{device_id}",
                            f"⚠️ Homey: enheten {device_id} har klassen '{cls}' som inte är "
                            "allowlistad för energistyrning - rörs inte.")
            return None
        return dev

    def set_capability(self, device_id, capability, value, control_unverified=False) -> bool:
        """Skriv en capability. True bara om kommandot skickades - eller loggades
        i skuggläge (samma semantik som FTW/HeishaMon). Utan control_unverified
        blockeras skrivningen ärligt: False och ingenting skickat."""
        cap = str(capability or "")
        if cap not in ALLOWED_CAPABILITIES or cap.startswith(DENIED_CAPABILITY_PREFIXES):
            self._warn_once(f"cap:{cap}", f"⚠️ Homey: capability '{cap}' är inte allowlistad - skrivs aldrig.")
            return False
        dev = self.device(device_id)
        if dev is None:
            return False
        entry = (dev.get("capabilitiesObj") or {}).get(cap)
        if not isinstance(entry, dict) or entry.get("setable") is not True:
            self._warn_once(f"setable:{device_id}:{cap}",
                            f"⚠️ Homey: {device_id}/{cap} är inte skrivbar (setable) - ingenting skickat.")
            return False
        from drivers.host import shadow
        if shadow.active():
            shadow.record(f"Homey {device_id}", f"{cap}={value}")
            return True
        if not control_unverified:
            self._warn_once(f"unverified:{device_id}",
                            f"🕶️ Homey {device_id}: styrning är overifierad och control_unverified "
                            f"är inte påslaget - '{cap}={value}' skickades INTE. "
                            "Sätt control_unverified: true för att prova på egen risk.")
            return False
        url = (f"{self._base}/api/manager/devices/device/{quote(str(device_id), safe='')}"
               f"/capability/{quote(cap, safe='')}")
        try:
            r = self._http.put(url, json={"value": value}, headers=self._headers(), timeout=_TIMEOUT)
        except requests.RequestException as e:
            print(f"⚠️ Homey: {device_id}/{cap}={value} misslyckades ({self._sanitize(e)})")
            return False
        if getattr(r, "status_code", 200) not in (200, 204):
            print(f"⚠️ Homey: {device_id}/{cap}={value} avvisades ({r.status_code})")
            return False
        with self._lock:
            self._cache = None        # nästa läsning hämtar färskt, ingen optimistisk gissning
        return True


_shared = None
_shared_lock = threading.Lock()


def shared_client() -> HomeyClient:
    """En delad klient (och enhetscache) för alla Homey-adaptrar i huset.
    Skapas först vid första användningen, så drivrutiner kan byggas utan miljö/nät."""
    global _shared
    with _shared_lock:
        if _shared is None:
            _shared = HomeyClient()
        return _shared


class _HomeyAdapter:
    """Gemensamt för adaptrarna: enhet/capability-läsning och skrivvägen."""

    def __init__(self, device_id=None, client=None, control_unverified=False):
        self.device_id = str(device_id) if device_id else None
        self._client = client
        self._control_unverified = bool(control_unverified)
        self._warned = set()

    @property
    def _homey(self) -> HomeyClient:
        return self._client if self._client is not None else shared_client()

    def _device(self):
        return self._homey.device(self.device_id)

    def _cap(self, name):
        dev = self._device()
        entry = (dev.get("capabilitiesObj") or {}).get(name) if dev else None
        return entry if isinstance(entry, dict) else None

    def _value(self, name):
        entry = self._cap(name)
        return entry.get("value") if entry else None

    def _num_value(self, name):
        return _num(self._value(name))

    def _setable(self, name) -> bool:
        entry = self._cap(name)
        return bool(entry) and entry.get("setable") is True

    def _write(self, name, value) -> bool:
        return self._homey.set_capability(self.device_id, name, value,
                                          control_unverified=self._control_unverified)

    def _warn_once(self, key, msg):
        if key not in self._warned:
            print(msg)
            self._warned.add(key)

    def _clamped(self, name, value, hard_min, hard_max):
        """Värdet begränsat till capabilityns egna min/max när Homey anger dem,
        annars till de hårda gränserna. Steg (step) avrundas när det finns."""
        entry = self._cap(name) or {}
        lo = _num(entry.get("min"))
        hi = _num(entry.get("max"))
        lo = hard_min if lo is None else max(hard_min, lo)
        hi = hard_max if hi is None else min(hard_max, hi)
        out = max(lo, min(hi, float(value)))
        step = _num(entry.get("step"))
        if step and step > 0:
            out = max(lo, min(hi, round(out / step) * step))
        return round(out, 2)


class HomeyHeatPumpDriver(_HomeyAdapter, HeatPumpDriver):
    """Värmepump/termostat i Homey: rumsbörvärde via target_temperature,
    innetemperatur via measure_temperature. Värmekurva och varmvatten har ingen
    generisk Homey-capability - de svarar ärligt False (som generic_climate)."""

    # Deklarerat ostött: water_setpoints skriver/varnar då aldrig för varmvatten här.
    WATER_STOP_SUPPORTED = False
    WATER_START_SUPPORTED = False

    def read_sensors(self) -> dict:
        if self._device() is None:
            return {}
        power_w = self._num_value("measure_power")
        return {
            "indoor_temp": self._num_value("measure_temperature"),
            "outdoor_temp": None,
            "forward_temp": None,
            "return_temp": None,
            "water_temp": None,
            "degree_minutes": None,
            "compressor_running": None,
            "compressor_power_kw": round(power_w / 1000.0, 3) if power_w is not None else None,
            "compressor_power_w": power_w,
            "operating_mode": None,
            # Rumsbörvärdet pumpen/termostaten har nu: main.py:s fördröjda
            # kontroll verifierar set_room_temp-skrivningen mot det här värdet.
            "room_temp_setpoint": self.read_room_target(),
        }

    def read_room_target(self):
        return self._num_value("target_temperature")

    def set_room_temp(self, target_c: float) -> bool:
        value = self._clamped("target_temperature", target_c, 5.0, 35.0)
        return self._write("target_temperature", value)

    def _unsupported(self, method):
        self._warn_once(method, f"⚠️ Homey-värmepump: {method} stöds inte via Homeys "
                                "generiska capabilities - ignoreras.")
        return False

    def set_water_stop_temp(self, target_c: float) -> bool:
        return self._unsupported("set_water_stop_temp")

    def set_water_start_temp(self, target_c: float) -> bool:
        return self._unsupported("set_water_start_temp")

    def set_heating_start_temp(self, target_c: float) -> bool:
        return self._unsupported("set_heating_start_temp")

    def set_operating_mode(self, mode) -> bool:
        return self._unsupported("set_operating_mode")


MIN_CHARGE_A = 6          # IEC 61851: under 6 A laddar bilen inte (som generic-laddaren)
VOLTAGE = 230.0


class HomeyChargerDriver(_HomeyAdapter, ChargerDriver):
    """Laddbox i Homey: på/av via evcharger_charging, strömgräns som
    target_power i watt (A x 230 x faser, 6 A golv, 0 = stopp) när den
    capabilityn är skrivbar. Utan skrivbar target_power kan gränsen inte
    sättas - set_limit_a svarar då ärligt False och bara på/av fungerar.
    Fasväxling finns ingen generisk capability för: phases i installationen
    (1/3, auto räknas som 3) används bara för wattomräkningen."""
    supports_phase_switch = False

    def __init__(self, id: str = "", device_id=None, phases=3, client=None,
                 control_unverified=False):
        super().__init__(device_id=device_id, client=client, control_unverified=control_unverified)
        self.id = id or (str(device_id) if device_id else "")
        self._phases = 1 if str(phases).strip() == "1" else 3

    @property
    def has_current_limit(self) -> bool:
        return self._setable("target_power")

    def read_state(self) -> dict:
        power_w = self._num_value("measure_power")
        target_w = self._num_value("target_power")
        raw_state = self._value("ev_charging_state")
        charging = self._value("evcharger_charging")
        status = None
        if isinstance(raw_state, str) and raw_state.strip():
            status = {"charging": "charging", "plugged_in": "awaiting_start",
                      "plugged_out": "disconnected", "disconnected": "disconnected",
                      "paused": "paused", "completed": "completed"}.get(
                          raw_state.strip().lower(), raw_state.strip().lower())
        elif charging is True:
            status = "charging"
        current_w = power_w if power_w is not None else target_w
        return {
            "status": status,
            "status_raw": raw_state,
            "current_a": round(current_w / (VOLTAGE * self._phases), 2) if current_w is not None else None,
            "current_is_limit": power_w is None and target_w is not None,
            "power_kw": round(power_w / 1000.0, 3) if power_w is not None else None,
            "phases": self._phases,
        }

    def set_limit_a(self, amps: int, reason: str | None = None) -> bool:
        amps = int(amps or 0)
        if amps <= 0:
            return self._stop()
        amps = max(MIN_CHARGE_A, amps)
        if not self._setable("target_power"):
            self._warn_once("no-target-power",
                            f"⚠️ Homey-laddbox {self.id}: target_power är inte skrivbar - "
                            "strömgränsen kan inte sättas, bara på/av (turn_on/turn_off).")
            return False
        watts = self._clamped("target_power", amps * VOLTAGE * self._phases, 0.0, 100_000.0)
        ok = self._write("target_power", watts)
        if ok and self._setable("evcharger_charging") and self._value("evcharger_charging") is not True:
            ok = self._write("evcharger_charging", True) and ok
        return ok

    def _stop(self) -> bool:
        """0 A = stopp: target_power 0 och/eller evcharger_charging av, det som är skrivbart."""
        attempted = []
        if self._setable("target_power"):
            attempted.append(self._write("target_power", 0))
        if self._setable("evcharger_charging"):
            attempted.append(self._write("evcharger_charging", False))
        return bool(attempted) and all(attempted)

    def set_phases(self, phases: int) -> None:
        pass    # ingen generisk Homey-capability; phases i installationen gäller

    def turn_on(self) -> bool:
        if self._setable("evcharger_charging"):
            return self._write("evcharger_charging", True)
        self._warn_once("no-onoff", f"⚠️ Homey-laddbox {self.id}: evcharger_charging är inte skrivbar - kan inte starta.")
        return False

    def turn_off(self) -> bool:
        return self._stop()


class HomeyCarDriver(_HomeyAdapter, CarDriver):
    """Bil i Homey: laddnivå via measure_battery (%), kabel via
    ev_charging_state. Kupévärme har ingen allowlistad capability - no-op."""

    _PLUGGED = {"plugged_in", "charging", "paused", "completed", "connected"}
    _UNPLUGGED = {"plugged_out", "disconnected", "unplugged"}

    def __init__(self, id: str = "", battery_kwh: float = 0.0, device_id=None,
                 client=None, control_unverified=False, entities: dict | None = None):
        super().__init__(device_id=device_id, client=client, control_unverified=control_unverified)
        self.id = id
        self.battery_kwh = battery_kwh

    def read_state(self) -> dict:
        soc = self._num_value("measure_battery")
        raw = self._value("ev_charging_state")
        state = raw.strip().lower() if isinstance(raw, str) and raw.strip() else None
        plugged = 1.0 if state in self._PLUGGED else 0.0 if state in self._UNPLUGGED else None
        return {
            "soc": max(0.0, min(100.0, soc)) if soc is not None else None,
            "plugged_in": plugged,
            "climate_temp": None,
            "climate_state": None,
            "charging_state": state,
        }

    def set_climate(self, hvac_mode: str, temperature: float | None = None) -> None:
        self._warn_once("climate", "⚠️ Homey-bil: kupévärme stöds inte via allowlistade capabilities - ignoreras.")


class HomeySolarDriver(_HomeyAdapter, SolarDriver):
    """Solceller i Homey: effekt via measure_power, dagens energi som delta på
    meter_power (kumulativ kWh) sedan midnatt. Exportstrypning bara när
    target_power är skrivbar, control_unverified är påslaget och märkeffekten
    (max_export_w/nominal_w i installationen) är känd - procent räknas om till
    watt mot den, aldrig gissad."""

    def __init__(self, device_id=None, max_export_w=None, client=None,
                 control_unverified=False, now_fn=None):
        super().__init__(device_id=device_id, client=client, control_unverified=control_unverified)
        self._max_w = _num(max_export_w)
        if self._max_w is not None and self._max_w <= 0:
            self._max_w = None
        self._now = now_fn or datetime.now
        self._meter = None        # (datum, baslinje kWh, senast lästa kWh)
        self._limit_pct = None

    def _today_kwh(self, meter_kwh):
        if meter_kwh is None:
            return None
        today = self._now().date()
        if self._meter is None or self._meter[0] != today:
            # Ny dag: baslinjen är gårdagens sista värde om vi såg det, annars
            # nuvarande (dagens produktion före start syns då inte - ärligt
            # underskattat hellre än påhittat).
            baseline = self._meter[2] if self._meter and meter_kwh >= self._meter[2] else meter_kwh
            self._meter = (today, baseline, meter_kwh)
        _, baseline, _last = self._meter
        if meter_kwh < baseline:      # mätaren nollställd/utbytt
            baseline = meter_kwh
        self._meter = (today, baseline, meter_kwh)
        return round(meter_kwh - baseline, 3)

    def read_production(self) -> dict:
        dev = self._device()
        power_w = self._num_value("measure_power")
        return {
            "pv_power_w": max(0.0, power_w) if power_w is not None else None,
            "today_kwh": self._today_kwh(self._num_value("meter_power")),
            "status": None if dev is None else ("offline" if dev.get("available") is False else "online"),
        }

    def supports_curtailment(self) -> bool:
        return bool(self._control_unverified and self._max_w and self._setable("target_power"))

    def set_export_limit_pct(self, pct: int) -> bool:
        if not self.supports_curtailment():
            return False
        pct = max(0.0, min(100.0, float(pct)))
        watts = self._clamped("target_power", self._max_w * pct / 100.0, 0.0, self._max_w)
        ok = self._write("target_power", watts)
        if ok:
            from drivers.host import shadow
            self._limit_pct = None if shadow.active() else pct   # simulerat är inte satt
        return ok

    def get_export_limit_pct(self) -> float | None:
        if not self.supports_curtailment():
            return None
        watts = self._num_value("target_power")
        if watts is not None:
            return max(0.0, min(100.0, round(100.0 * watts / self._max_w, 1)))
        return self._limit_pct


class HomeyBatteryDriver(_HomeyAdapter, BatteryDriver):
    """Husbatteri i Homey: laddnivå/effekt via measure_battery/measure_power,
    avsikter via target_power (watt). Tecken: EnergyWizard + = laddar.
    power_invert: true om enheten visar + vid urladdning (samma betydelse som
    generic-batteriet) - gäller både läsning och target_power. Standardtecknet
    är overifierat, därför kräver all styrning control_unverified: true.

    auto släpper batteriet till Homeys egen styrning och går BARA via en
    skrivbar target_power_mode vars värde är känt (installationens
    homey_auto_mode, eller ett enum-värde enheten själv annonserar:
    homey/auto/automatic/self_consumption). Saknas den stöds auto inte -
    target_power 0 är hold, inte auto, och låtsas aldrig vara en släppning."""

    _AUTO_VALUES = ("homey", "auto", "automatic", "self_consumption", "self")

    def __init__(self, device_id=None, capacity_kwh=None, max_power_w=5000,
                 power_invert=False, auto_mode_value=None, client=None,
                 control_unverified=False):
        super().__init__(device_id=device_id, client=client, control_unverified=control_unverified)
        self.capacity_kwh = capacity_kwh
        self._max_w = _num(max_power_w) or 5000.0
        self._invert = bool(power_invert)
        self._auto_value = str(auto_mode_value).strip() if auto_mode_value else None

    def read_state(self) -> dict:
        soc = self._num_value("measure_battery")
        power_w = self._num_value("measure_power")
        mode = self._value("target_power_mode")
        return {
            "soc_pct": max(0.0, min(100.0, soc)) if soc is not None else None,
            "power_w": (-power_w if self._invert else power_w) if power_w is not None else None,
            "capacity_kwh": self.capacity_kwh,
            "mode": mode if isinstance(mode, str) else None,
        }

    def _auto_mode_value(self):
        """Värdet som släpper till Homeys egen styrning, eller None om okänt."""
        if not self._setable("target_power_mode"):
            return None
        if self._auto_value:
            return self._auto_value
        entry = self._cap("target_power_mode") or {}
        advertised = []
        for item in entry.get("values") or []:
            advertised.append(str(item.get("id")) if isinstance(item, dict) else str(item))
        for candidate in self._AUTO_VALUES:
            if candidate in advertised:
                return candidate
        return None

    def supports_control(self) -> bool:
        return bool(self._control_unverified
                    and (self._setable("target_power") or self._auto_mode_value()))

    def supported_intents(self) -> set:
        if not self._control_unverified:
            return set()
        intents = set()
        if self._setable("target_power"):
            intents |= {"charge", "discharge", "hold", "idle"}
        if self._auto_mode_value():
            intents.add("auto")
        return intents

    def set_mode(self, mode: str) -> bool:
        return False    # ingen fri lägessträng; avsikterna är vägen

    def apply_intent(self, intent: str, power_w: float | None = None) -> bool:
        if intent not in self.supported_intents():
            return False
        if intent == "auto":
            return self._write("target_power_mode", self._auto_mode_value())
        watts = abs(_num(power_w)) if _num(power_w) is not None else self._max_w
        watts = min(watts, self._max_w)
        signed = {"charge": watts, "discharge": -watts, "hold": 0.0, "idle": 0.0}[intent]
        if self._invert:
            signed = -signed
        signed = self._clamped("target_power", signed, -self._max_w, self._max_w)
        return self._write("target_power", signed)


class HomeySpaDriver(_HomeyAdapter, SpaDriver):
    """Spa i Homey: måltemperatur via target_temperature, aldrig över 40 °C.
    Ett mål under enhetens eget min skrivs INTE upp till min (det skulle värma
    badet mot ett vintermål på 10 °C) - det loggas och ingenting skickas, som
    Balboa-skyddet. Eco-läge/plugg har ingen allowlistad capability: False."""

    MAX_TEMP_C = 40.0

    def read_state(self) -> dict:
        return {
            "current_temp": self._num_value("measure_temperature"),
            "target_temp": self._num_value("target_temperature"),
            "heater_state": None,
            "economy_mode": None,
        }

    def set_target_temp(self, temp_c: float) -> bool:
        entry = self._cap("target_temperature") or {}
        lo = _num(entry.get("min"))
        if lo is not None and float(temp_c) < lo:
            self._warn_once("below-min",
                            f"🛁 Homey-spa: mål {temp_c} °C under enhetens min {lo} °C - "
                            "skickar ingenting i stället för att värma upp till min.")
            return False
        value = self._clamped("target_temperature", temp_c, 5.0, self.MAX_TEMP_C)
        return self._write("target_temperature", value)

    def set_economy(self, enable: bool) -> bool:
        self._warn_once("economy", "⚠️ Homey-spa: eco-läge stöds inte via allowlistade capabilities - ignoreras.")
        return False

    def read_power_w(self) -> float | None:
        return self._num_value("measure_power")

    def read_activities(self) -> dict:
        return {}

    def set_plug_power(self, on: bool) -> bool:
        return False
