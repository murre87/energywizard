"""OhmigoHeatPumpDriver: styr värmepump via falsk utetemperatur i Home Assistant (#600).

Stöder Ohmigo (OhmOnWiFi, Ohmigo-USB via t.ex. nsg/ohmigon, ESPHome-brygga eller
annan HA number-entitet som skriver en virtuell utetemperatur till värmepumpens
utegivaringång). Inspiration från principen med virtuell utetemperatur i
JohanAlvedal/PumpSteer (AGPL-3.0); helt egen implementation för EnergyWizards
HeatPumpDriver-gränssnitt.

Säkerhetsinvarianter:
  - Skriver ALDRIG om verklig utetemperatur (outdoor_temp) saknas (fail-safe).
  - Elpatron-skydd: tillåter högst max_boost_c (standard 5,0 °C) kallare än verklig
    utetemperatur och aldrig under min_fake_temp (standard -15,0 °C), så pumpen inte
    luras att starta elpatron.
  - Broms-tak: högst max_brake_c (standard 12,0 °C) varmare än verklig utetemperatur
    och aldrig över max_fake_temp (standard 25,0 °C).
  - Avrundning till 0,5 °C samt minsta skrivintervall (standard 5 min) så hårdvaran
    inte spammas. Alla skrivningar går via homeassistant.call_service (respekterar
    automatiskt skuggläget).
"""
import time

from drivers.heatpump import HeatPumpDriver
from drivers.host import homeassistant


class OhmigoHeatPumpDriver(HeatPumpDriver):
    """Värmepumpsstyrning via falsk utetemperatur (number-entitet i Home Assistant)."""

    _EXTRA = ("indoor_temp", "outdoor_temp", "forward_temp", "return_temp", "water_temp")

    def __init__(
        self,
        entity_id: str | None = None,
        entities: dict | None = None,
        neutral_room_temp: float = 21.0,
        gain: float = 2.5,
        max_boost_c: float = 5.0,
        max_brake_c: float = 12.0,
        min_fake_temp: float = -15.0,
        max_fake_temp: float = 25.0,
        min_interval_s: float = 300.0,
        keepalive_s: float = 1800.0,
    ):
        e = {k: v for k, v in (entities or {}).items() if isinstance(v, str) and "." in v}
        self._entity = entity_id or e.get("fake_outdoor_temp") or e.get("ohmigo")
        self._extra = {k: e[k] for k in self._EXTRA if k in e}
        pw = (entities or {}).get("power_w")
        self._power = [x.strip() for x in (pw if isinstance(pw, list) else str(pw or "").split(",")) if "." in str(x)]
        self._neutral_room_temp = float(neutral_room_temp)
        self._gain = float(gain)
        self._max_boost_c = max(0.0, float(max_boost_c))
        self._max_brake_c = max(0.0, float(max_brake_c))
        self._min_fake_temp = float(min_fake_temp)
        self._max_fake_temp = float(max_fake_temp)
        self._min_interval_s = max(0.0, float(min_interval_s))
        self._keepalive_s = max(self._min_interval_s, float(keepalive_s))
        self._last_written: float | None = None
        self._last_write_at: float = 0.0
        self._last_room_target: float | None = None
        self._warned: set[str] = set()

    def _warn_once(self, key: str, msg: str) -> None:
        if key not in self._warned:
            print(msg)
            self._warned.add(key)

    def _num(self, key: str) -> float | None:
        ent = self._extra.get(key)
        if not ent:
            return None
        v = homeassistant._get_numeric_state(ent)
        return float(v) if isinstance(v, (int, float)) and v == v else None

    def _power_w(self) -> float | None:
        total, seen = 0.0, False
        for ent in self._power:
            v = homeassistant._get_numeric_state(ent)
            if not isinstance(v, (int, float)) or v != v:
                continue
            unit = str(((homeassistant._states_cache.get(ent) or {}).get("attributes") or {}).get("unit_of_measurement") or "").lower()
            total += v * 1000.0 if unit == "kw" else v
            seen = True
        return round(total, 1) if seen else None

    def read_room_target(self) -> float | None:
        return self._last_room_target

    def read_sensors(self) -> dict:
        out = {
            "indoor_temp": self._num("indoor_temp"),
            "outdoor_temp": self._num("outdoor_temp"),
            "forward_temp": self._num("forward_temp"),
            "return_temp": self._num("return_temp"),
            "water_temp": self._num("water_temp"),
            "degree_minutes": None,
            "compressor_running": None,
            "compressor_power_kw": None,
            "operating_mode": None,
        }
        pw = self._power_w()
        if pw is not None:
            out["compressor_power_kw"] = round(pw / 1000.0, 3)
            out["compressor_running"] = pw > 150.0
        return out

    def compute_fake_outdoor(self, target_room_c: float, real_outdoor_c: float) -> float:
        """Översätter EnergyWizards rumsbörvärde till en säker falsk utetemperatur (°C),
        avrundad till 0,5 °C och klampad mot elpatron-skyddet och broms-taket."""
        delta = float(target_room_c) - self._neutral_room_temp
        # Positivt rumsdelta (billig el -> värm mer) = lägre falsk utetemp (begränsat av max_boost_c)
        # Negativt rumsdelta (dyr el -> bromsa)      = högre falsk utetemp (begränsat av max_brake_c)
        shift = -delta * self._gain
        shift = max(-self._max_boost_c, min(self._max_brake_c, shift))
        fake = float(real_outdoor_c) + shift
        fake = max(self._min_fake_temp, min(self._max_fake_temp, fake))
        return round(fake * 2.0) / 2.0

    def set_room_temp(self, target_c: float, now: float | None = None) -> bool:
        if not self._entity:
            self._warn_once("no_ent", "⚠️ OhmigoHeatPumpDriver: ingen fake_outdoor_temp-entitet konfigurerad.")
            return False
        real_out = self._num("outdoor_temp")
        if real_out is None:
            self._warn_once("no_out", "⚠️ OhmigoHeatPumpDriver: verklig outdoor_temp saknas — avstår från att skriva falsk utetemperatur (fail-safe).")
            return False
        fake = self.compute_fake_outdoor(target_c, real_out)
        ts = time.monotonic() if now is None else float(now)
        if self._last_written is not None:
            elapsed = ts - self._last_write_at
            if elapsed < self._min_interval_s:
                self._last_room_target = float(target_c)
                return True
            if abs(fake - self._last_written) < 0.5 and elapsed < self._keepalive_s:
                self._last_room_target = float(target_c)
                return True
        domain = self._entity.split(".", 1)[0]
        if domain not in ("number", "input_number"):
            self._warn_once("bad_dom", f"⚠️ OhmigoHeatPumpDriver: oväntad domän för {self._entity} (väntar number/input_number).")
            return False
        ok = homeassistant.call_service(domain, "set_value", {"entity_id": self._entity, "value": fake})
        if ok:
            self._last_written = fake
            self._last_write_at = ts
            self._last_room_target = float(target_c)
        return bool(ok)

    def set_water_stop_temp(self, target_c: float) -> bool:
        return False

    def set_water_start_temp(self, target_c: float) -> bool:
        return False

    def set_heating_start_temp(self, target_c: float) -> bool:
        return False

    def set_operating_mode(self, mode) -> bool:
        return False
