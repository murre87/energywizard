"""HaEntitiesHeatPumpDriver: värmepump som redan finns i Home Assistant via en integration (t.ex. HA:s egen myUplink-
integration för NIBE, eller nibe_heatpump), läst via dess entiteter.

Issue #158 (2026-11-06): en NIBE F750 via HA:s myUplink-integration hittades inte. Vår drivrutin "myuplink" pratar
direkt med molnet (eget OAuth-konto), så den kunde inte använda integrationen som redan fanns. Den här drivrutinen
läser i stället de entiteter installationsguiden kopplat (heat_pump.entities i house_config.yaml):

  indoor_temp, outdoor_temp, forward_temp, return_temp, water_temp, degree_minutes  (sensor-/number-entiteter)
  water_temp_top (valfri, #938: BT7 varmvatten topp - det tillgängliga varmvattnet), water_temp_mid
               (valfri, #938: BT6 varmvatten laddning - känsligast för tappning, loggas separat för
               tappningsinlärning) och water_temp_start (valfri, #945: BT5 startgivare på S-serien,
               t.ex. S1256 sensor.hot_water_start_bt5_32015 - en temperaturgivare, INTE startbörvärdet).
               water_temp är fortsatt huvudgivaren; saknas den används topp, annars laddning, annars BT5.
  water_start / water_stop (valfria, #938: number-entiteter för varmvattnets start-/stopptemperatur,
               NIBE F-serien Normal 47044/47048). Med dem styr EnergyWizard varmvattnet som på andra
               pumpar (water_setpoints: stopp = mål, start = mål - 5). Utan dem skrivs ingenting.
  water_start_economy / water_stop_economy, water_start_luxury / water_stop_luxury (valfria, #938:
               NIBE 47045/47049 resp. 47043/47047). NIBE F har ett start/stopp-par per komfortläge;
               mappas flera par skrivs SAMMA värden till alla, så styrningen gäller oavsett vilket
               komfortläge pumpen står i (och ett manuellt lägesbyte kan inte tyst upphäva den).
               Mappas bara Normal-paret lämnas Economy/Luxury orörda - då ska pumpen stå i Normal.
  water_comfort_mode (valfri, #938: select-entiteten för komfortläget, NIBE 47041). Läses bara:
               står pumpen i Economy/Luxury utan att det paret är mappat varnar loggen, eftersom
               Normal-parets värden då inte är de som gäller. Läget byts aldrig av EnergyWizard.
               Periodisk temperaturhöjning (47046/47050/47051, legionella) rörs aldrig.
  compressor   (valfri, binary_sensor/sensor: på/av eller frekvens > 0 = går)
  room_target  (valfri, number- eller climate-entitet för rumsbörvärdet; climate skrivs med
               climate.set_temperature via värdens set_climate_temperature, aldrig number.set_value)
  water_heater (valfri, #1047/#1048: water_heater-entitet för varmvattnet, t.ex. Thermia
               Sigrin/Qvantum QE6 via HA). Bara STOPP/mål kan sättas på den
               (water_heater.set_temperature); någon starttemperatur finns inte att skriva,
               så set_water_start_temp svarar ärligt False när bara den är mappad - den
               skrivs aldrig som om den vore startvärdet. Mappade water_start/water_stop-
               number-entiteter går före. Samma skugggrind som övrig varmvattenstyrning.
  water_comfort_mode kan också vara Thermias varmvattenläge Smart/Extra/Off (#1047):
               läses bara och varnas för - EnergyWizard byter aldrig läge, och i Off
               värms inget varmvatten oavsett start/stopp.
  Kalibrering (#1047, Thermia komfortratt): ratten är inte rumstemperatur.
               cfg target_offset_c: skriven ratt = planens mål + offset, tillbakaläsning
               (read_room_target/room_temp_setpoint) = ratt - offset, så plan och logg
               ser samma skala. cfg wheel_normal: rattens normalvärde; skrivningen kläms
               till wheel_normal ±3 °C så prisstyrningen aldrig vrider ratten längre.
  power_w      (valfri, #404: en eller flera effektgivare för pumpens el, t.ex. värme och varmvatten var för sig - summeras;
               W eller kW enligt givarens enhet. Utan den uppskattas eleffekten ur framledningen.
               #644: en ensam givare, till exempel NIBE 22130 "momentan använd effekt", tillsammans med duty)
  duty         (valfri, #644: NIBE 14950 driftprioritering, texten Värme eller Varmvatten. Tillsammans med en
               enda effektgivare loggas pump_duty. Flera effektgivare är redan uppdelade och summeras bara.)
  curve_offset (valfri, number-entitet för värmekurvans förskjutning, t.ex. NIBE 47011 "Heating offset climate system 1",
               #200 Jonas: F730 via nibegw). Används när rumsbörvärde saknas: önskad innetemp -> förskjutning med
               offset_steps_per_c steg per grad kring offset_base_c (standard 2 steg/°C kring 20,5 °C), räknat från
               husets vanliga förskjutning offset_normal (standard 0), inom offset_min..offset_max (standard -5..+5).
               Generell för NIBE F-serien (F730/F370-preset i guiden, #900).

#900: effektgivarna valideras strikt (pump_power): energiräknare avvisas, faser summeras
bara komplett, uppmätta 0 W är giltiga, och källan märks ut. Overifierade pumpar
(unverified/preset) styrs skarpt först efter uttrycklig bekräftelse (pump_shadow);
skuggjournalen visar exakt samma omräknade kommando som hade skickats.

Guiden kopplar NIBE:s givarkoder i entiteternas namn/id (BT1 ute, BT2 framledning, BT3 retur, BT7/BT6/BT5 varmvatten, BT50
rum), som är desamma på alla språk (discovery.py, _nibe_bt_entities). room_target kopplas aldrig automatiskt: vilket
börvärde som är rätt skiljer mellan modeller, och myUplink kräver premiumabonnemang för att skriva. Utan den läser
drivrutinen bara, och styrningen svarar ärligt False.
"""
import math
import re

from drivers import pump_power
from drivers.host import homeassistant, pump_shadow
from drivers import pump_duty
from drivers.heatpump import HeatPumpDriver

_READ = ("indoor_temp", "outdoor_temp", "forward_temp", "return_temp", "water_temp", "degree_minutes",
         "water_temp_top", "water_temp_mid", "water_temp_start")
# #938: ett start/stopp-par per komfortläge på NIBE F-serien. Tomt suffix = Normal (47044/47048),
# _economy = 47045/47049, _luxury = 47043/47047. Alla mappade par får samma värden.
_WATER_PAIRS = ("", "_economy", "_luxury")


class HaEntitiesHeatPumpDriver(HeatPumpDriver):
    def __init__(self, entities: dict | None = None, cfg: dict | None = None):
        self._e = {k: v for k, v in (entities or {}).items() if isinstance(v, str) and "." in v}
        pw = (entities or {}).get("power_w")                # #404: en sträng eller en lista med effektgivare
        self._power = [x.strip() for x in (pw if isinstance(pw, list) else str(pw or "").split(",")) if "." in str(x)]
        self._cfg = cfg or {}                     # offset_steps_per_c, offset_base_c, offset_min, offset_max (#200)
        self._warned = set()

    def _num(self, key):
        ent = self._e.get(key)
        if not ent:
            return None
        v = homeassistant._get_numeric_state(ent)
        return float(v) if isinstance(v, (int, float)) else None

    def _cfg_num(self, *keys):
        """Första giltiga talet bland cfg-nycklarna, annars None (aldrig gissat)."""
        for k in keys:
            v = self._cfg.get(k)
            if isinstance(v, bool):
                continue
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            if math.isfinite(v):
                return v
        return None

    def _target_offset(self):
        return self._cfg_num("target_offset_c") or 0.0

    def read_room_target(self):
        """Rumsbörvärdet i planens skala: room_target som number-entitet (tillståndet) eller
        climate-entitet (attributet temperature), minus kalibreringen target_offset_c
        (#1047: komfortratten läses tillbaka kalibrerad, samma skala som skrivningen)."""
        ent = self._e.get("room_target")
        if not ent:
            return None
        if ent.split(".", 1)[0] == "climate":
            v = homeassistant._get_numeric_attribute(ent, "temperature")
        else:
            v = homeassistant._get_numeric_state(ent)
        if not (isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)):
            return None
        return round(float(v) - self._target_offset(), 2)

    def _warn_once(self, key, msg):
        if key not in self._warned:
            print(msg)
            self._warned.add(key)

    def read_sensors(self) -> dict:
        if not self._e and not self._power:
            return {}
        out = {k: self._num(k) for k in _READ}
        out["compressor_running"] = compressor_running(self._e.get("compressor"), self._num("compressor"),
                                                       lambda: homeassistant._get_raw_state(self._e["compressor"]))
        out["compressor_power_kw"] = None
        out["compressor_power_w"] = self._power_w()
        out["compressor_power_source"] = "elmätare" if out["compressor_power_w"] is not None else "okänd"
        out["pump_duty"] = self._duty(out["compressor_power_w"])
        # #938/#945: BT7 (topp) är det tillgängliga varmvattnet, BT6 (laddning) tappningskänsligast,
        # BT5 startgivare. Huvudgivaren water_temp faller tillbaka på topp, annars laddning, annars
        # BT5, om den inte mappats separat (gamla konfigurationer med bara water_temp rörs inte).
        if out.get("water_temp") is None:
            out["water_temp"] = next((out.get(k) for k in ("water_temp_top", "water_temp_mid", "water_temp_start")
                                      if out.get(k) is not None), None)
        # #1047/#1048: water_heater-entitetens egna attribut när separata givare saknas -
        # current_temperature är vattnet, temperature är stopp/mål (aldrig start).
        wh = self._e.get("water_heater")
        if wh and wh.split(".", 1)[0] == "water_heater":
            if out.get("water_temp") is None:
                v = homeassistant._get_numeric_attribute(wh, "current_temperature")
                out["water_temp"] = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        out["water_start_temp"] = self._num("water_start")     # loggens kolumner (#938)
        out["water_setpoint"] = self._num("water_stop")
        if out["water_setpoint"] is None and wh and wh.split(".", 1)[0] == "water_heater":
            v = homeassistant._get_numeric_attribute(wh, "temperature")
            out["water_setpoint"] = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        # Rumsbörvärdet i planens skala (kalibrerat, #1047) - logg/plan ser samma värde
        # som set_room_temp skrev, oavsett rattens egen skala.
        out["room_temp_setpoint"] = self.read_room_target()
        if out.get("indoor_temp") is None:
            rt = self._e.get("room_target")
            if rt and rt.split(".", 1)[0] == "climate":
                v = homeassistant._get_numeric_attribute(rt, "current_temperature")
                out["indoor_temp"] = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        out["water_comfort_mode"] = self._comfort_mode()
        from drivers.host import temperature
        obs_ent = next((self._e[k] for k in ("water_temp", "water_temp_top", "water_temp_mid", "water_temp_start") if self._e.get(k)), None)
        raw = homeassistant._states_cache.get(obs_ent) or {}
        out["water_temp_observation"] = temperature(
            out.get("water_temp"), raw.get("last_reported") or raw.get("last_updated"), "ha_report")
        return out

    def _power_w(self):
        """Effektgivarna i W (#404/#900): strikt validerade, faser bara komplett.

        En energiräknare (kWh) eller en tyst fas ger None - hellre okänd effekt
        än en påhittad. Uppmätta 0 W returneras som 0."""
        readings = []
        for ent in self._power:
            attrs = ((homeassistant._states_cache.get(ent) or {}).get("attributes") or {})
            readings.append((homeassistant._get_numeric_state(ent),
                             attrs.get("unit_of_measurement"), attrs.get("device_class"),
                             attrs.get("state_class")))
        return pump_power.sum_w(readings)

    def _duty(self, watts):
        """#644: en ensam effektgivare och driftprioritering. Flera givare summeras som förut, utan gissad fördelning."""
        if len(self._power) != 1 or not self._e.get("duty"):
            return None
        return pump_duty.assign(pump_duty.classify(homeassistant._get_raw_state(self._e["duty"])), watts)

    def set_room_temp(self, target_c: float) -> bool:
        if isinstance(target_c, bool) or not isinstance(target_c, (int, float)) \
                or not math.isfinite(target_c):
            return False
        ent = self._e.get("room_target")
        if not ent and self._e.get("curve_offset"):
            return self._set_offset_for(target_c)
        if not ent:
            self._warn_once("room", "ℹ️ Värmepumpen (Home Assistant-entiteter): inget rumsbörvärde valt "
                                    "(heat_pump.entities.room_target) - läser bara, styr inte.")
            return False
        # #1047 kalibrering: skriven ratt/börvärde = planens mål + target_offset_c.
        # Med wheel_normal satt kläms ratten till normalvärdet ±3 °C - längre vrider
        # prisstyrningen aldrig, oavsett vad planen ber om.
        v = min(max(float(target_c), 5.0), 30.0) + self._target_offset()
        wheel_normal = self._cfg_num("wheel_normal", "wheel_normal_c")
        if wheel_normal is not None:
            v = min(max(v, wheel_normal - 3.0), wheel_normal + 3.0)
        v = round(v, 1)
        from drivers.host import shadow
        if shadow.active() or not pump_shadow.allowed({**self._cfg, "enabled": True}):
            shadow.record("Värmepump (HA)", f"{ent}={v}")
            return True
        if ent.split(".", 1)[0] == "climate":
            # Climate-entitet skrivs med climate.set_temperature (värdens
            # set_climate_temperature), aldrig number.set_value (#1047/#1048).
            return homeassistant.set_climate_temperature(ent, v)
        return homeassistant.set_number(ent, v)

    def _set_offset_for(self, target_c: float) -> bool:
        def num(k, d):
            try:
                return float(self._cfg.get(k, d))
            except (TypeError, ValueError):
                return d
        # offset_normal: husets vanliga förskjutning (t.ex. +1), som offset_base_c motsvarar; offset_min/max är absoluta
        steps = num("offset_normal", 0.0) + num("offset_steps_per_c", 2.0) * (float(target_c) - num("offset_base_c", 20.5))
        off = int(round(min(max(steps, num("offset_min", -5.0)), num("offset_max", 5.0))))
        ent = self._e["curve_offset"]
        from drivers.host import shadow
        if shadow.active() or not pump_shadow.allowed({**self._cfg, "enabled": True}):
            # Samma omräkning som det verkliga kommandot - journalen visar exakt
            # den förskjutning som hade skickats (#900).
            shadow.record("Värmepump (HA, kurva)", f"{ent}={off}")
            return True
        return homeassistant.set_number(ent, off)

    # --- Varmvatten (#938) ---------------------------------------------------------------------
    def _water_entities(self, kind):
        """Mappade number-entiteter för 'start'/'stop', ett per komfortläge, i parordning."""
        return [(suffix, self._e[f"water_{kind}{suffix}"]) for suffix in _WATER_PAIRS
                if self._e.get(f"water_{kind}{suffix}")]

    def _entity_bounds(self, ent):
        """Entitetens egna min/max/step ur HA-cachen, inom rimliga varmvatten-gränser (5-70 °C).
        Ingen gissad registergräns: saknas attributen gäller bara de rimliga gränserna."""
        attrs = ((homeassistant._states_cache.get(ent) or {}).get("attributes") or {})
        def num(k):
            v = attrs.get(k)
            return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None
        lo, hi, step = num("min"), num("max"), num("step")
        return (max(5.0, lo) if lo is not None else 5.0,
                min(70.0, hi) if hi is not None else 70.0,
                step if step and 0 < step <= 5 else None)

    def _water_range(self, kind):
        """Snittet av de mappade entiteternas intervall, så planerat värde är giltigt för alla par.
        None när ingen entitet anger min/max (då klämmer skrivningen per entitet i stället)."""
        ents = self._water_entities(kind)
        if not ents or not any(((homeassistant._states_cache.get(e) or {}).get("attributes") or {}).get("min") is not None
                               or ((homeassistant._states_cache.get(e) or {}).get("attributes") or {}).get("max") is not None
                               for _, e in ents):
            return None
        bounds = [self._entity_bounds(e) for _, e in ents]
        lo, hi = max(b[0] for b in bounds), min(b[1] for b in bounds)
        return (lo, hi) if lo <= hi else None

    @property
    def WATER_START_RANGE(self):
        return self._water_range("start")

    @property
    def WATER_STOP_RANGE(self):
        rng = self._water_range("stop")
        if rng is not None:
            return rng
        ent = self._water_heater() if hasattr(self, "_e") else None
        if ent:
            attrs = ((homeassistant._states_cache.get(ent) or {}).get("attributes") or {})
            lo, hi = attrs.get("min_temp"), attrs.get("max_temp")
            if isinstance(lo, (int, float)) or isinstance(hi, (int, float)):
                lo = max(5.0, float(lo)) if isinstance(lo, (int, float)) and not isinstance(lo, bool) else 5.0
                hi = min(70.0, float(hi)) if isinstance(hi, (int, float)) and not isinstance(hi, bool) else 70.0
                return (lo, hi) if lo <= hi else None
        return None

    def _comfort_mode(self):
        """Komfortläget som 'economy'/'normal'/'luxury' ur select-entiteten (47041), annars None.
        Både text (Economy/Normal/Luxury, Ekonomi/Lyx) och NIBE:s koder 0/1/2 läses.
        #1047: Thermias varmvattenläge Smart/Extra/Off läses som 'smart'/'extra'/'off'."""
        ent = self._e.get("water_comfort_mode")
        if not ent:
            return None
        raw = str(homeassistant._get_raw_state(ent) or "").strip().lower()
        if raw in ("0", "economy", "ekonomi", "eco"):
            return "economy"
        if raw in ("1", "normal"):
            return "normal"
        if raw in ("2", "luxury", "lyx"):
            return "luxury"
        if raw in ("smart", "extra", "off", "av"):
            return "off" if raw == "av" else raw
        return None

    def _warn_comfort_mismatch(self):
        mode = self._comfort_mode()
        if mode in ("smart", "extra", "off"):
            # #1047: läget byts ALDRIG av EnergyWizard - varna i stället för att
            # tyst skriva start/stopp som läget kan upphäva (Off = ingen värme alls).
            self._warn_once(f"comfort:{mode}",
                            f"⚠️ Varmvatten (Home Assistant-entiteter): pumpen står i varmvattenläge "
                            f"{mode.capitalize()}. EnergyWizard byter aldrig läge (Smart/Extra/Off rörs inte)"
                            + (" - i Off värms inget varmvatten oavsett start/stopp, ställ pumpen i Smart eller Extra för styrning."
                               if mode == "off" else
                               " - start/stopp skrivs som vanligt, men läget kan styra när laddningen faktiskt körs."))
            return
        if mode and mode != "normal" and not self._e.get(f"water_start_{mode}") \
                and not self._e.get(f"water_stop_{mode}"):
            self._warn_once(f"comfort:{mode}",
                            f"⚠️ Varmvatten (Home Assistant-entiteter): pumpen står i komfortläge {mode}, men bara "
                            f"Normal-parets start/stopp är mappade - de värdena gäller inte just nu. Mappa även "
                            f"water_start_{mode}/water_stop_{mode} eller ställ pumpen i Normal.")

    def _clamp_water(self, ent, target_c):
        lo, hi, step = self._entity_bounds(ent)
        v = min(max(float(target_c), lo), hi)
        if step:
            v = round(round(v / step) * step, 4)
            v = min(max(v, lo), hi)
        return round(v, 1) if step is None or step >= 0.1 else v

    def _write_water(self, kind, target_c, guard=True):
        ents = self._water_entities(kind)
        if not ents:
            return False
        if isinstance(target_c, bool) or not isinstance(target_c, (int, float)) or not math.isfinite(target_c):
            return False
        self._warn_comfort_mismatch()
        from drivers.host import shadow
        shadowed = shadow.active() or not pump_shadow.allowed({**self._cfg, "enabled": True})
        ok = True
        for suffix, ent in ents:
            v = self._clamp_water(ent, target_c)
            # Start måste ligga under stopp i pumpen: skulle skrivningen korsa motpartens
            # nuvarande värde (sänkning av stopp under gammal start, eller höjning av start
            # över gammalt stopp) flyttas motparten först, 5 °C på rätt sida (samma avstånd
            # som water_setpoints planerar), annars avvisar pumpen värdet.
            other_kind = "stop" if kind == "start" else "start"
            other_ent = self._e.get(f"water_{other_kind}{suffix}")
            if guard and other_ent:
                cur = self._num(f"water_{other_kind}{suffix}")
                if cur is not None and ((kind == "start" and v >= cur) or (kind == "stop" and v <= cur)):
                    self._write_water(other_kind, v + 5.0 if kind == "start" else v - 5.0, guard=False)
            if shadowed:
                shadow.record("Värmepump (HA, varmvatten)", f"{ent}={v}")
            elif not homeassistant.set_number(ent, v):
                ok = False
        return ok

    def _water_heater(self):
        ent = self._e.get("water_heater")
        return ent if ent and ent.split(".", 1)[0] == "water_heater" else None

    def _write_water_heater_stop(self, target_c) -> bool:
        """#1047/#1048: water_heater-entiteten tar bara ett mål (stopp) via
        water_heater.set_temperature - samma skugggrind och ärliga gränser
        (entitetens min_temp/max_temp inom 5-70 °C) som number-skrivningen."""
        ent = self._water_heater()
        if not ent:
            return False
        if isinstance(target_c, bool) or not isinstance(target_c, (int, float)) \
                or not math.isfinite(target_c):
            return False
        self._warn_comfort_mismatch()
        attrs = ((homeassistant._states_cache.get(ent) or {}).get("attributes") or {})
        feat = attrs.get("supported_features")
        # Nibe Heat Pump water_heater har bara OPERATION_MODE, inte måltemperatur.
        # Skriv aldrig set_temperature dit; start/stopp-number går före när de finns.
        if isinstance(feat, int) and not isinstance(feat, bool) and (feat & 1) == 0:
            self._warn_once("water_heater_no_temp",
                            "ℹ️ Varmvatten (Home Assistant-entiteter): water_heater kan inte sätta "
                            "måltemperatur, så varmvattnet styrs bara via start/stopp-number.")
            return False
        def num(k):
            v = attrs.get(k)
            return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None
        lo = max(5.0, num("min_temp")) if num("min_temp") is not None else 5.0
        hi = min(70.0, num("max_temp")) if num("max_temp") is not None else 70.0
        v = round(min(max(float(target_c), lo), hi), 1)
        from drivers.host import shadow
        if shadow.active() or not pump_shadow.allowed({**self._cfg, "enabled": True}):
            shadow.record("Värmepump (HA, varmvatten)", f"{ent}={v}")
            return True
        return bool(homeassistant.call_service(
            "water_heater", "set_temperature", {"entity_id": ent, "temperature": v}))

    def read_aux(self):
        """Nibe S-seriens AUX via HA (nibe_heatpump: aux_from_modbus
        42740 = funktion, 42741 = på/av). Bara när båda entiteterna är
        mappade och svarar med heltal; annars None (ingen verifierad spärr)."""
        fn = self._num("aux_function")
        ctl = self._num("aux_control")
        if fn is None or ctl is None or fn != int(fn) or ctl not in (0, 1):
            return None
        return int(fn), bool(ctl)

    def write_aux(self, function=None, on=None) -> bool:
        if not self._e.get("aux_function") or not self._e.get("aux_control"):
            return False
        from drivers.host import shadow
        # Hävning är återställning och går igenom skarpt även i skugga;
        # att sätta spärren kräver skarp styrning + bekräftad pump.
        releasing = function is None and on is False
        if not releasing and (shadow.active()
                              or not pump_shadow.allowed({**self._cfg, "enabled": True})):
            shadow.record("Värmepump (HA, AUX-spärr)",
                          f"funktion={function} på={on}")
            return False
        if function is not None:
            if function != 34 or not homeassistant.set_number(self._e["aux_function"], 34):
                return False
        if on is not None:
            if type(on) is not bool:
                return False
            if not homeassistant.set_number(self._e["aux_control"], 1 if on else 0):
                return False
        # Bekräfta med återläsning ur HA:s tillstånd; set_number-svar räcker inte.
        got = self.read_aux()
        if got is None:
            return False
        if function is not None and got[0] != function:
            return False
        if on is not None and got[1] is not on:
            return False
        return True

    def set_water_stop_temp(self, target_c: float) -> bool:
        if self._water_entities("stop"):
            return self._write_water("stop", target_c)
        return self._write_water_heater_stop(target_c)

    def set_water_start_temp(self, target_c: float) -> bool:
        if self._water_entities("start"):
            return self._write_water("start", target_c)
        if self._water_heater():
            # Ärligt False: en water_heater har ingen starttemperatur att sätta.
            # Målet skrivs aldrig som om det vore starten, och läget byts aldrig.
            self._warn_comfort_mismatch()
            self._warn_once("water_heater_start",
                            "ℹ️ Varmvatten (Home Assistant-entiteter): bara en water_heater-entitet är mappad - "
                            "den kan sätta stopp/mål men ingen starttemperatur, så starten styrs inte.")
            return False
        return False

    def read_water_setpoints(self):
        """[(stopp, start), ...] för varje komplett mappat par, för water_setpoints kontroll
        nästa kvart. None = kan inte kontrolleras (inget komplett par, eller en entitet
        svarar inte just nu) - då litar kontrollen på skrivningen, som för andra pumpar."""
        pairs = []
        for suffix in _WATER_PAIRS:
            if not (self._e.get(f"water_start{suffix}") and self._e.get(f"water_stop{suffix}")):
                continue
            stop, start = self._num(f"water_stop{suffix}"), self._num(f"water_start{suffix}")
            if stop is None or start is None:
                return None
            pairs.append((stop, start))
        return pairs or None

    def set_heating_start_temp(self, target_c: float) -> bool:
        return False

    def set_operating_mode(self, mode) -> bool:
        return False


_ON = ("on", "true", "running", "runs", "run", "drift", "går", "kör", "körs", "startar", "starting", "heating", "värme",
       "hot water", "varmvatten")
_OFF = ("off", "false", "idle", "stopped", "stoppad", "stopping", "stoppar", "av", "vilar", "standby", "från")
_NIBE_STATUS = {20: False, 40: True, 60: True, 100: False}     # NIBE 43427 "Status kompressor": stoppad/startar/går/stoppar


def compressor_running(entity, num, raw_fn):
    """Går kompressorn? Frekvens > 0 = går. NIBE:s statusgivare 43427 (#184) ger koder i stället för frekvens:
    20 stoppad, 40 startar, 60 går, 100 stoppar - och i HA ibland som text ("Running", "Stopped"). None = vet inte."""
    if not entity:
        return None
    is_status = bool(re.search(r"43427|status", str(entity), re.I))
    if num is not None:
        if is_status and int(num) in _NIBE_STATUS and float(num) == int(num):
            return _NIBE_STATUS[int(num)]
        return num > 0
    raw = str(raw_fn() or "").strip().lower()
    return True if raw in _ON else False if raw in _OFF else None
