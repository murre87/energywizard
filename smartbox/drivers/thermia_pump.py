import os
import re
import threading
import time

from drivers.host import homeassistant, shadow
_READ_TRANSPORT_ERRORS = (OSError,)
try:                                # finns i motorns bild men inte i mobilappens (som bara läser installationen)
    from pymodbus.client import ModbusTcpClient
    from pymodbus.exceptions import ConnectionException, ModbusIOException
    _READ_TRANSPORT_ERRORS += (ConnectionException, ModbusIOException)
except ImportError:                 # pragma: no cover
    ModbusTcpClient = None
 
# --- INSTÄLLNINGAR FÖR Thermia Diplomat Optimum G3 via Husdata H66 ---
# Adressen kommer från installationen: PUMP_IP (+ PUMP_IP_FALLBACK) i miljön eller heat_pump.connection.modbus_host
# i house_config.yaml (configure()). Inga inbyggda standardadresser - de var ett enskilt hus adresser, och en
# NIBE-ägare som råkat välja Husdata fick "kunde inte ansluta" mot det huset varje minut (#165, 2026-11-06).
PUMP_IPS = list(dict.fromkeys(ip for ip in (os.environ.get("PUMP_IP", "").strip(), os.environ.get("PUMP_IP_FALLBACK", "").strip()) if ip))
_no_ip_warned = False


def configure(hosts) -> None:
    """Pumpens adress(er) ur installationen (heat_pump.connection.modbus_host, sträng eller lista). Miljön går före."""
    global PUMP_IPS
    if PUMP_IPS:
        return
    hs = [hosts] if isinstance(hosts, str) else list(hosts or [])
    PUMP_IPS = list(dict.fromkeys(str(h).strip() for h in hs if str(h or "").strip() and "XXX" not in str(h)))
PORT = 502
TIMEOUT = int(os.environ.get("PUMP_TIMEOUT", 5))
DEVICE_ID = 1

_active_ip_index = 0

# H66 tar bara EN Modbus-klient åt gången (Husdatas biblioteksdokumentation, och mätt mot en riktig H66 2026-11-20:
# en andra samtidig klient får TCP-anslutning men aldrig något svar, 3 försök och timeout). Därför får inte två
# trådar i motorn prata med gatewayen samtidigt - låset serialiserar all Modbus-trafik i den här processen (#466).
_io_lock = threading.RLock()

# En ej inkopplad temperaturgivare ger ett fast skenvärde. Uppmätt på en Thermia Diplomat via H66: -40,0 °C
# (Cooling-givaren som saknas); Husdatas bibliotek för Rego 600 anger -48,3 °C. Båda blir None så att loggar och
# styrning inte räknar med en temperatur som inte finns (#466). Utetemperaturen får vara -40,0 (kan hända i norr).
_NO_SENSOR_RAW = (-483, -400)


def _serialized(fn):
    """All Modbus-trafik mot pumpen går en i taget (se _io_lock)."""
    import functools

    @functools.wraps(fn)
    def wrapper(*a, **kw):
        with _io_lock:
            return fn(*a, **kw)
    return wrapper

def _close_client(client) -> None:
    try:
        client.close()
    except Exception:
        pass


def _connect_client(ip):
    """Ansluten klient eller None. pymodbus connect() kan kasta (ConnectionException) i stället för att returnera
    False; det får aldrig propagera till anroparen (#660: _write_holding anropar _get_client utanför sin try, så ett
    anslutningsfel blev ett programfel i loggen i stället för drift-⚠️)."""
    try:
        client = ModbusTcpClient(ip, port=PORT, timeout=TIMEOUT)
    except Exception:
        return None
    try:
        if client.connect():
            return client
    except Exception:
        pass
    _close_client(client)
    return None

def _get_client():
    """Försöker ansluta till Husdata. Byter automatiskt IP om den primära är nere."""
    global _active_ip_index
    if not PUMP_IPS:
        return None
    _active_ip_index = min(_active_ip_index, len(PUMP_IPS) - 1)
    client = _connect_client(PUMP_IPS[_active_ip_index])
    if client:
        return client
    
    # Om den aktiva IP:n misslyckades, testa de andra
    for i, ip in enumerate(PUMP_IPS):
        if i == _active_ip_index:
            continue
        client = _connect_client(ip)
        if client:
            _active_ip_index = i
            print(f"🔄 Husdata: Bytte aktiv IP-adress till {ip}")
            return client
    return None

def _to_signed(val):
    """
    Konverterar Unsigned 16-bit till Signed 16-bit.
    Krävs för minustemperaturer (t.ex. Brine Out på vintern).
    """
    return val - 65536 if val > 32767 else val

_last_read = {"transport_error": False}
_RETRY_PAUSE_S = 1.5
_READ_RETRY = True


@_serialized
def read_sensors():
    """Läser pumpen; vid ett nätverksfel (anslutningen återställd, inget svar) ett enda nytt försök efter en kort paus.
    Gatewayen tar en klient åt gången, så en annan läsare (Home Assistants egen Modbus-anslutning, mobilappen) som
    råkar vara inne samtidigt ger ett sådant fel som försvinner av sig självt (mätt mot en riktig H66, #466). Är
    gatewayen helt nere (kan inte ansluta) görs inget omförsök."""
    _last_read["transport_error"] = False
    res = _read_sensors_once()
    if res is None and _READ_RETRY and _last_read["transport_error"]:
        time.sleep(_RETRY_PAUSE_S)
        res = _read_sensors_once()
    return res


def _read_sensors_once():
    """
    Läser in sensordata direkt från Husdata via Modbus TCP.
    Returnerar en dict med alla värden, eller None vid fel.
    """
    global _no_ip_warned
    if not PUMP_IPS:
        if not _no_ip_warned:
            print("⚠️ Husdata: ingen adress till värmepumpen angiven (PUMP_IP eller heat_pump.connection.modbus_host) - "
                  "läser inte pumpen. Har du inte Thermia/Husdata: välj din värmepump i installationsguiden.")
            _no_ip_warned = True
        return None
    try:
        client = _get_client()
        if not client:
            # Tillfällig nätverks-/anslutningsstörning — ⚠️ (grå i Admin), inte programfel (#299).
            print(f"⚠️ Husdata: Kunde inte ansluta via Modbus TCP på någon IP: {PUMP_IPS}")
            return None

        regmap = _register_map()
        in_count = max(i for f, i in regmap.items() if _FIELDS[f][0] == "Input") + 1
        hold_lo = min(i for f, i in regmap.items() if _FIELDS[f][0] == "Hold")
        hold_count = max(i for f, i in regmap.items() if _FIELDS[f][0] == "Hold") - hold_lo + 1
        res_in = None
        res_hold = None
        try:
            try:
                # FIX #18: pymodbus 3.9+/3.12 använder device_id= (verifierat 3.12.1).
                # Provas FÖRST så rätt enhets-id alltid skickas (inte bara default 1).
                res_in = client.read_input_registers(address=0, count=in_count, device_id=DEVICE_ID)
                res_hold = client.read_holding_registers(address=hold_lo, count=hold_count, device_id=DEVICE_ID)
            except TypeError:
                try:
                    # Nyare/mellanvarianter av pymodbus (3.x)
                    res_in = client.read_input_registers(address=0, count=in_count, slave=DEVICE_ID)
                    res_hold = client.read_holding_registers(address=hold_lo, count=hold_count, slave=DEVICE_ID)
                except TypeError:
                    try:
                        # Äldre pymodbus (2.x)
                        res_in = client.read_input_registers(address=0, count=in_count, unit=DEVICE_ID)
                        res_hold = client.read_holding_registers(address=hold_lo, count=hold_count, unit=DEVICE_ID)
                    except TypeError:
                        # Sista fallback: Vissa versioner accepterar inga keywords alls.
                        # OBS: tappar enhets-id (förlitar oss på bibliotekets default).
                        res_in = client.read_input_registers(address=0, count=in_count)
                        res_hold = client.read_holding_registers(address=hold_lo, count=hold_count)
        finally:
            _close_client(client)

        # FIX: Skydda mot None-svar (t.ex. om biblioteket returnerar None) innan isError()
        if res_in is None or res_hold is None:
            print("⚠️ Husdata: Fick inget svar (None) vid läsning av Modbus-register")
            return None

        if res_in.isError() or res_hold.isError():
            print("⚠️ Husdata: Fick felsvar vid läsning av Modbus-register")
            return None

        reg = res_in.registers
        _verify_register_map_once(PUMP_IPS[min(_active_ip_index, len(PUMP_IPS) - 1)])
        hold = res_hold.registers
        regmap = _register_map()   # verifieringen kan ha valt kartan; använd den

        def raw(field):
            idx = regmap[field]
            seq = reg if _FIELDS[field][0] == "Input" else hold
            pos = idx if _FIELDS[field][0] == "Input" else idx - hold_lo
            return seq[pos] if 0 <= pos < len(seq) else 0

        def get_temp(field, allow_minus_40=False):
            """Temperaturer från Husdata är oftast heltal multiplicerat med 10. None för en givare som inte är
            inkopplad (fast skenvärde, se _NO_SENSOR_RAW)."""
            val = _to_signed(raw(field))
            if val in _NO_SENSOR_RAW and not (allow_minus_40 and val == -400):
                return None
            return val / 10.0

        water_temp_top = get_temp("water_temp_top")
        hot_gas_temp = get_temp("hot_gas_temp")

        return {
            # Temperaturer (Input Registers)
            "return_temp":        get_temp("return_temp"),      # 0: Radiator Return
            "forward_temp":       get_temp("forward_temp"),      # 1: Radiator Forward
            "brine_in_temp":      get_temp("brine_in_temp"),      # 2: Brine in
            "brine_out_temp":     get_temp("brine_out_temp"),      # 3: Brine out
            "outdoor_temp":       get_temp("outdoor_temp", allow_minus_40=True),      # 4: Outdoor
            "indoor_temp":        get_temp("indoor_temp"),      # 5: Indoor
            "water_temp_top":     water_temp_top,   # 6: Warm water 1 / Top
            "hot_gas_temp":       hot_gas_temp,     # 7: Pressure tube / Hot gas
            "cooling_temp":       get_temp("cooling_temp"),      # 8: Cooling
            "degree_minutes":     _to_signed(raw("degree_minutes")), # 9: Degree min/integral
            "calc_forward_temp":  get_temp("calc_forward_temp"),     # 10: Heating setpoint
            "circ_pump_speed":    raw("circ_pump_speed") / 10.0,   # 11: Circ pump speed %
            "brine_pump_speed":   raw("brine_pump_speed") / 10.0,   # 12: Brine pump speed %

            # Kompatibilitetsfält (saknas, men skickas som None så logger inte kraschar)
            "water_temp_mid":     None, "suction_gas_temp": None, 
            "compressor_temp": None, "drain_pan_temp": None, "hc_forward_temp": None,
            
            # Inställningar (Holding Registers) offset 0 = register 13. Hela namngivna kartan
            # (Husdata H66 / Thermia Diplomat) exponeras nu så GPM/dashboard kan samverka med
            # pumpens egna inställningar i stället för att gissa/kringgå.
            "water_setpoint":      _to_signed(raw("water_setpoint")) / 10.0, # 13 (0208): Warm Water stop temp
            # Husdata har ofta Operating Mode inställt som "Temp" (typ 0), vilket gör att 1 blir 10.
            "operating_mode":      int(raw("operating_mode") / 10) if raw("operating_mode") >= 10 else int(raw("operating_mode")),  # 14 (2201)
            "room_temp_setpoint":  _to_signed(raw("room_temp_setpoint")) / 10.0, # 15 (0203): Room temp setpoint
            "room_sensor_influence": _to_signed(raw("room_sensor_influence")) / 10.0, # 16 (2204): Room sensor influence
            "heat_curve_left":     _to_signed(raw("heat_curve_left")) / 10.0, # 17 (0205): Heat set 1, CurveL
            "heat_curve_right":    _to_signed(raw("heat_curve_right")) / 10.0, # 18 (0206): Heat set 2, CurveR
            # 19 (0211) "Heating setpnt./start" = utetemp-tröskel där värmesäsongen startar/stoppar
            # (i praktiken VÄRMESTOPP: över denna utetemp slutar pumpen värma huset i auto-läge).
            "heating_setpnt_start": _to_signed(raw("heating_setpnt_start")) / 10.0,
            "heat_stop_outdoor":   _to_signed(raw("heating_setpnt_start")) / 10.0, # alias: tydligare namn för värmestoppet
            "water_start_temp":    _to_signed(raw("water_start_temp")) / 10.0, # 20 (0212): Warm Water start temp
            "cooling_temp_setpoint": _to_signed(raw("cooling_temp_setpoint")) / 10.0, # 21 (0214): Cooling temp setpoint
            "outdoor_temp_offset": _to_signed(raw("outdoor_temp_offset")) / 10.0, # 22 (0217): Outdoor temp offset
            "external_control":    _to_signed(raw("external_control")) / 10.0, # 23 (0233): External control

            # Historik och Kompressor (Input Registers)
            "compressor_power_kw":  0.0,  # Beräknas via elmätare i main.py ändå
            "compressor_speed_pct": 0.0,
            "compressor_running":   raw("compressor_running"),        # 25: Compressor
            "pump_heat_running":    raw("pump_radiator_running"),        # 29: Pump Radiator
            "pump_radiator_running":raw("pump_radiator_running"),
            "add_heat_1":           raw("add_heat_1"),        # 26 (1A02): Add heat step 1 (0/1), elpatron steg 1
            "add_heat_2":           raw("add_heat_2"),        # 27 (1A03): Add heat step 2 (0/1)
            "add_heat_pct":         raw("add_heat_pct") / 10.0, # 31 (3104): Add heat status, procent
            "hotwater_valve":       raw("hotwater_valve"),        # 30: Switch valve 1 (1A07): 0 = husvärme, 1 = varmvatten
            "hgw_running":          None,           # Husdata H66 saknar HGW-register; 1 °C-stigning i water_temp_top falsktriggade på vanlig avrundning

            # Larm & Historik
            "alarm_active":         raw("alarm_active"),        # 32: Alarm
            "alarm_code":           raw("alarm_code"),        # 33: Alarm Code
            "compressor_runtime_h": raw("compressor_runtime_h"),        # 34: Compr. Runtime
            "compr_kwh_total":      0.0,            # Du mäter VP separat via meter.py ändå
            "aux_runtime_h":        raw("aux_runtime_h"),        # 35: Aux runtime
            "aux_runtime_2_h":      raw("aux_runtime_2_h"),        # 36: Aux runtime 2
            "warm_water_runtime_h": raw("warm_water_runtime_h"),        # 37: Warm water runtime
            "power_consumption_w":  raw("power_consumption_w"),        # 38: Power consumption
            # H66:ans egen summa av de watt man angett per statusvariabel (kompressor, tillsats, pumpar). 0 = inga watt
            # inställda: då är det inget mätvärde, och motorn använder sin uppskattning ur framledningen (#466).
            "compressor_power_w":   float(raw("power_consumption_w")) if raw("power_consumption_w") > 0 else None,
            "accumulated_consumption_kwh": raw("accumulated_consumption_kwh") / 10.0, # 39: Accumulated consumption
        }

    except _READ_TRANSPORT_ERRORS as e:
        # Tillfälliga nätverksfel — ⚠️ så Admin räknar dem gråa (#299).
        print(f"⚠️ Husdata: Nätverksfel vid läsning (Modbus): {e}")
        _last_read["transport_error"] = True
        return None
    except Exception as e:
        print(f"❌ Husdata: Oväntat fel vid läsning (Modbus): {e}")
        return None

@_serialized
def _write_holding(reg_addr, value, retries=3, field=None):
    """Hjälpfunktion för att skriva till ett Modbus Holding-register med retries."""
    if not PUMP_IPS:                          # ingen pump angiven (#172: skuggläget visade skrivningar till en pump som inte finns)
        return False
    try:
        value = int(value)
    except (TypeError, ValueError):
        print(f"❌ Husdata: vägrar skriva '{value}' till register {reg_addr} (inte ett heltal).")
        return False
    if not (_write_value_ok(reg_addr, value, field) if field else _write_value_ok(reg_addr, value)):
        return False
    if shadow.active():                       # skuggläge: pumpen rörs inte, åtgärden loggas
        shadow.record("Thermia (Husdata) register", f"{reg_addr} = {value}")
        return True
    rejected = None                           # sista försökets felsvar från pumpen, om det var ett sådant
    attempts = 0
    for attempt in range(retries):
        attempts = attempt + 1
        rejected = None
        client = _get_client()
        if client:
            try:
                try:
                    # FIX #18: device_id= provas FÖRST (pymodbus 3.9+/3.12) så rätt enhets-id skrivs.
                    res = client.write_register(address=reg_addr, value=int(value), device_id=DEVICE_ID)
                except TypeError:
                    try:
                        res = client.write_register(address=reg_addr, value=int(value), slave=DEVICE_ID)
                    except TypeError:
                        try:
                            res = client.write_register(address=reg_addr, value=int(value), unit=DEVICE_ID)
                        except TypeError:
                            # Sista fallback utan keywords (tappar enhets-id).
                            res = client.write_register(address=reg_addr, value=int(value))
                if res is None:
                    print(f"⚠️ Husdata: Fick inget svar (None) vid skrivning till register {reg_addr} (Försök {attempt+1})")
                elif not res.isError():
                    return True
                else:
                    # Upptagen (6) är transient drift som nätverksfel, inte en avvisning (#660).
                    rejected = None if _error_code(res) == 6 else _describe_error(res)
                    print(f"⚠️ Husdata: Fick fel från värmepumpen vid skrivning till register {reg_addr}: "
                          f"{_describe_error(res)} (Försök {attempt+1})")
                    if _error_code(res) in (1, 2, 3):
                        break                 # otillåten funktion/register/värde: samma svar varje försök, retrya inte (#660)
            except _READ_TRANSPORT_ERRORS as e:
                print(f"⚠️ Husdata: Nätverksfel vid skrivning till {reg_addr} (Modbus): {e} (Försök {attempt+1})")
            except Exception as e:
                print(f"⚠️ Husdata: Oväntat fel vid skrivning till {reg_addr} (Modbus): {e} (Försök {attempt+1})")
            finally:
                _close_client(client)
        else:
            print(f"⚠️ Husdata: Kunde inte ansluta via Modbus för att skriva till {reg_addr} (Försök {attempt+1})")
        
        if attempt < retries - 1:
            time.sleep(_WRITE_RETRY_PAUSE_S)
    # #660: pumpen eller H66:an gick inte att nå (nätverk, inget svar, upptagen) är drift och blir ⚠️, inte ett
    # programfel. Bara ett felsvar från pumpen själv i sista försöket (avvisat värde eller register) är ❌, och då med
    # pumpens felkod så att det går att rätta. Ett tidigare felsvar följt av nätverksfel klassas efter sista försöket.
    if rejected is None:
        print(f"⚠️ Husdata: Kunde inte skriva till register {reg_addr} efter {attempts} försök: värmepumpen svarade inte "
              f"(nätverk eller H66).")
    else:
        print(f"❌ Husdata: Värmepumpen avvisade skrivningen av {value} till register {reg_addr} ({rejected}).")
    return False


_WRITE_RETRY_PAUSE_S = 2


def _error_code(res) -> int | None:
    try:
        code = getattr(res, "exception_code", None)
        return int(code) if code is not None else None
    except (TypeError, ValueError):
        return None


def _describe_error(res) -> str:
    """Pumpens felsvar som text: Modbus-undantagets kod (1 = otillåten funktion, 2 = otillåtet register, 3 = otillåtet
    värde, 4 = enhetsfel, 6 = upptagen). Aldrig ett fel i sig."""
    code = getattr(res, "exception_code", None)
    names = {1: "otillåten funktion", 2: "otillåtet register", 3: "otillåtet värde", 4: "fel i enheten", 6: "upptagen"}
    try:
        if code is not None:
            return f"Modbus-undantag {int(code)}: {names.get(int(code), 'okänt')}"
    except (TypeError, ValueError):
        pass
    return str(res)[:120]

# Gränser per skrivbart register (råvärde = värde x 10). Pumpen anger dem själv på H66:ans startsida
# ("Setting between: 30 and 65"); de läses därifrån (_live_limits). Tabellen är reserv när sidan inte går att läsa och
# är avläst på en Thermia Diplomat via H66 (firmware 360301, 2026-11-20). Ett värde utanför går aldrig till pumpen:
# ett fel längre upp (fel enhet, NaN, 0 i stället för 20) ska stoppas här, med en tydlig logg. Husdatas bibliotek
# kontrollerar också intervall före varje skrivning (#466).
_WRITE_LIMITS = {
    13: (300, 650),     # Warm Water stop temp, 30-65 °C
    14: (0, 40),        # Operating mode (x10), 0-4
    15: (100, 290),     # Room temp setpoint, 10-29 °C
    16: (0, 100),       # Room sensor influence, 0-10
    17: (220, 560),     # Heat set 1, CurveL, 22-56 °C
    18: (400, 850),     # Heat set 2, CurveR, 40-85 °C
    19: (0, 410),       # Heating setpnt./start, 0-41 °C
    20: (290, 550),     # Warm Water start temp, 29-55 °C
}
_LIMITS_TTL_S = 3600
_limits_cache = {"at": 0.0, "ip": None, "limits": {}}


def _write_value_ok(reg_addr, value, field=None) -> bool:
    fallback = _WRITE_LIMITS.get(_FIELDS[field][2] if field in _FIELDS else reg_addr, (-32768, 32767))
    lo, hi = _live_limits().get(reg_addr) or fallback
    if not lo <= value <= hi:
        print(f"❌ Husdata: vägrar skriva {value} till register {reg_addr} (pumpen tillåter {lo}-{hi}, råvärde x10). "
              f"Pumpen rörs inte.")
        return False
    return True


# --- H66:ans startsida: styrenhet, firmware, registerlista och tillåtna intervall ---
# Biblioteket husdata-h66-modbus läser registerkartan härifrån i stället för att anta den (#466).

_ROW_RE = re.compile(r"<tr[^>]*><td>(.*?)</td><td>(\d+)&nbsp;(Input|Hold)</td><td>(.*?)</td><td>(.*?)</td></tr>", re.S)
_RANGE_RE = re.compile(r"Setting between: (-?[\d.]+) and (-?[\d.]+)")
_TAG_RE = re.compile(r"<[^>]+>")


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", _TAG_RE.sub("", html).replace("&nbsp;", " ")).strip()


def parse_home_page(html: str) -> dict:
    """{"controller", "firmware", "registers": {index: {"kind", "var_id", "name", "range": (lo, hi)|None}}}. Intervallet
    är i pumpens egen enhet (°C); skrivna råvärden är x10."""
    out = {"controller": None, "firmware": None, "registers": {}}
    m = re.search(r"<td>&nbsp;Controller</td><td>(.*?)</td>", html)
    if m:
        out["controller"] = _text(m.group(1))
    m = re.search(r"<td>&nbsp;Version</td><td>(.*?)</td>", html)
    if m:
        out["firmware"] = _text(m.group(1))
    for first, idx, kind, name, value in _ROW_RE.findall(html):
        rng = _RANGE_RE.search(first)
        out["registers"][int(idx)] = {
            "kind": kind, "var_id": _text(first), "name": _text(name),
            "value": _text(value),
            "range": (float(rng.group(1)), float(rng.group(2))) if rng else None,
        }
    return out


# Registren löses efter NAMN i H66:ans egen registerlista, inte efter fasta index. Äldre/andra Thermia-modeller
# (uppmätt: Atria Optimum 8 kW luft/vatten 2008 via H66 firmware 360801, 2026-12-16) har extra register (Pool,
# Pool temp setpoint) som förskjuter allt efter dem +1/+2 mot Diplomat Optimum G3 - med fasta index lästes då
# fel värden och skrivningar hade gått till fel register. Fält -> (kind, namn-del i listan, G3-index som reserv
# när startsidan inte går att läsa). G3-kartan är oförändrad: stämmer listan med den blir indexen exakt de gamla.
_FIELDS = {
    "return_temp": ("Input", "radiator return", 0), "forward_temp": ("Input", "radiator forward", 1),
    "brine_in_temp": ("Input", "brine in", 2), "brine_out_temp": ("Input", "brine out", 3),
    "outdoor_temp": ("Input", "outdoor", 4), "indoor_temp": ("Input", "indoor", 5),
    "water_temp_top": ("Input", "warm water 1", 6), "hot_gas_temp": ("Input", "pressure tube", 7),
    "cooling_temp": ("Input", "cooling", 8), "degree_minutes": ("Input", "degree min", 9),
    "calc_forward_temp": ("Input", "heating setpoint", 10), "circ_pump_speed": ("Input", "circ pump speed", 11),
    "brine_pump_speed": ("Input", "brine pump speed", 12),
    "water_setpoint": ("Hold", "warm water stop", 13), "operating_mode": ("Hold", "operating mode", 14),
    "room_temp_setpoint": ("Hold", "room temp setpoint", 15),
    "room_sensor_influence": ("Hold", "room sensor", 16), "heat_curve_left": ("Hold", "curvel", 17),
    "heat_curve_right": ("Hold", "curver", 18), "heating_setpnt_start": ("Hold", "heating setpnt", 19),
    "water_start_temp": ("Hold", "warm water start", 20), "cooling_temp_setpoint": ("Hold", "cooling temp setpoint", 21),
    "outdoor_temp_offset": ("Hold", "outdoor temp offset", 22), "external_control": ("Hold", "external control", 23),
    "compressor_running": ("Input", "compressor", 25), "add_heat_1": ("Input", "add heat step 1", 26),
    "add_heat_2": ("Input", "add heat step 2", 27), "pump_radiator_running": ("Input", "pump radiator", 29),
    "hotwater_valve": ("Input", "switch valve", 30), "add_heat_pct": ("Input", "add heat status", 31),
    "alarm_active": ("Input", "alarm", 32), "alarm_code": ("Input", "alarm code", 33),
    "compressor_runtime_h": ("Input", "compr. runtime", 34), "aux_runtime_h": ("Input", "aux runtime", 35),
    "aux_runtime_2_h": ("Input", "aux runtime 2", 36), "warm_water_runtime_h": ("Input", "warm water runtime", 37),
    "power_consumption_w": ("Input", "power consumption", 38),
    "accumulated_consumption_kwh": ("Input", "accumulated consumption", 39),
}
# Fält som måste hittas i listan för att kartan ska litas på (läsning + skrivning). Saknas något är det en annan
# styrenhet (t.ex. IVT/Bosch Rego 600) och motorn ska varna i stället för att gissa.
_ESSENTIAL_FIELDS = ("forward_temp", "brine_in_temp", "outdoor_temp", "water_temp_top", "calc_forward_temp",
                     "water_setpoint", "operating_mode", "room_temp_setpoint",
                     "compressor_running", "hotwater_valve", "alarm_active", "compressor_runtime_h")
_map_cache = {}   # ip -> {fält: index} vald efter gatewayens lista
_page_cache = {}  # ip -> senast lästa startsida (så verifieringen inte hämtar den igen)


def _norm_name(name: str) -> str:
    return re.sub(r"\s+0w$", "", (name or "").strip().lower())


def resolve_register_map(page: dict) -> dict:
    """{fält: index} efter namnen i H66:ans registerlista. Tom dict om ett väsentligt fält saknas."""
    regs = (page or {}).get("registers") or {}
    out = {}
    for field, (kind, want, _g3) in _FIELDS.items():
        for idx in sorted(regs):
            r = regs[idx]
            name = _norm_name(r.get("name"))
            if r.get("kind") != kind:
                continue
            # Namndelen får stå var som helst ("Heat set 1, CurveL"), men "alarm" får inte
            # träffa "alarm code" eller "aux runtime" träffa "aux runtime 2": ett längre
            # fältnamn som också passar vinner.
            if want in name:
                if any(other != field and _FIELDS[other][0] == kind and _FIELDS[other][1] in name
                       and len(_FIELDS[other][1]) > len(want) for other in _FIELDS):
                    continue
                out[field] = idx
                break
    if any(f not in out for f in _ESSENTIAL_FIELDS):
        return {}
    # Fält som saknas i listan (t.ex. brine på en luft/vatten utan den givaren) får G3-indexet
    # som reserv så läsningen aldrig kraschar; check_register_map rapporterar dem som avvikelse.
    return {field: out.get(field, g3) for field, (_k, _w, g3) in _FIELDS.items()}


def _register_map(ip: str | None = None) -> dict:
    """Vald karta för pumpen: gatewayens lista om den går att läsa, annars G3-reserven. Cachas per adress;
    en misslyckad sidläsning cachas inte, så kartan kan väljas rätt vid nästa försök."""
    if not PUMP_IPS:
        return {}
    ip = ip or PUMP_IPS[min(_active_ip_index, len(PUMP_IPS) - 1)]
    if ip in _map_cache and ip in _map_checked:
        return _map_cache[ip]
    page = fetch_home_page(ip)
    if page:
        _page_cache[ip] = page
    resolved = resolve_register_map(page) if page else {}
    if resolved:
        _map_cache[ip] = resolved
        return resolved
    return {field: g3 for field, (_k, _w, g3) in _FIELDS.items()}


def _reg(field: str) -> int:
    """Aktuellt registerindex för ett fält på den anslutna pumpen."""
    return _register_map().get(field, _FIELDS[field][2])


def check_register_map(page: dict) -> list:
    """Avvikelser mellan H66:ans registerlista och det motorn behöver. Tom lista = kartan kan väljas efter
    namnen (G3 eller förskjuten variant som Atria Optimum). Saknas väsentliga fält är det en annan styrenhet."""
    regs = (page or {}).get("registers") or {}
    if not regs:
        return ["kunde inte läsa registerlistan på H66:ans startsida"]
    names = [_norm_name(r.get("name")) for r in regs.values() if r.get("kind")]
    missing = [f for f, (kind, want, _g) in _FIELDS.items()
               if not any(want in _norm_name(r.get("name")) for r in regs.values() if r.get("kind") == kind)]
    return [f"register {_FIELDS[f][2]}: motorn förväntar '{_FIELDS[f][1]}', gatewayen saknar det"
            for f in missing]


def fetch_home_page(ip: str, timeout: float = 3.0) -> dict | None:
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://{ip}/", timeout=timeout) as r:
            return parse_home_page(r.read().decode("utf-8", "replace"))
    except Exception:
        return None


# Vad verifieringen visar innan skarp styrning (#977). Läser bara startsidans text.
# Ändrar inte vilken karta motorn läser och skriver med.
_CONFIRM_READINGS = (
    ("forward_temp", "framledning"), ("outdoor_temp", "ute"), ("indoor_temp", "inne"),
    ("water_temp_top", "varmvatten"), ("calc_forward_temp", "värmesetpoint"),
    ("brine_in_temp", "köldbärare in"), ("brine_out_temp", "köldbärare ut"),
)
_confirm_cache = {}   # ip -> (unix, text)


def _indexes_by_name(page: dict) -> dict:
    """{fält: index} för namn som står i H66:ans lista. Bara för texten i verifieringen."""
    regs = (page or {}).get("registers") or {}
    out = {}
    for field, (kind, want, _g3) in _FIELDS.items():
        for idx in sorted(regs):
            row = regs[idx]
            name = _norm_name(row.get("name"))
            if row.get("kind") != kind or want not in name:
                continue
            if any(other != field and _FIELDS[other][0] == kind and _FIELDS[other][1] in name
                   and len(_FIELDS[other][1]) > len(want) for other in _FIELDS):
                continue
            out[field] = idx
            break
    return out


def _confirm_reading(page: dict, field: str, label: str, found: dict) -> str:
    if field not in found:
        return f"{label} saknas"
    value = str((page.get("registers") or {}).get(found[field], {}).get("value") or "").strip()
    if field != "outdoor_temp" and value.startswith(("-40.0", "-48.3")):
        return f"{label} saknas"
    return f"{label} {value}" if value else f"{label} saknas"


def confirmation_text(page: dict) -> str:
    """Styrenhet, firmware, vald karta och gatewayens egna värden (#977)."""
    ctrl = (page or {}).get("controller") or "okänd styrenhet"
    fw = (page or {}).get("firmware") or "okänd"
    if not (page or {}).get("registers"):
        return "Husdata: registerlistan gick inte att läsa. Framledning, ute och varmvatten behöver synas."
    found = _indexes_by_name(page)
    if any(f not in found for f in _ESSENTIAL_FIELDS):
        missing = [_FIELDS[f][1] for f in _ESSENTIAL_FIELDS if f not in found]
        return (f"Husdata {ctrl}, firmware {fw}. Kartan kunde inte väljas efter namn, "
                f"gatewayen saknar {', '.join(missing[:4])}.")
    shifted = [f for f, idx in found.items() if idx != _FIELDS[f][2]]
    variant = (f"förskjuten karta ({len(shifted)} register har annat index än Diplomat Optimum G3)"
               if shifted else "Diplomat Optimum G3")
    readings = ", ".join(_confirm_reading(page, field, label, found) for field, label in _CONFIRM_READINGS)
    pool = any("pool" in _norm_name(r.get("name")) for r in page["registers"].values())
    pool_note = " Pool står i listan och styrs inte." if pool else ""
    return (f"Husdata {ctrl}, firmware {fw}, kartan {variant}. "
            f"Avläst på gatewayen: {readings}.{pool_note}")


def confirmation_for_host(ip: str, timeout: float = 2.0, ttl: float = 300.0) -> str:
    """Bekräftelsetexten för en gateway. En misslyckad läsning cachas en minut, en läst sida i ttl sekunder."""
    now = time.time()
    hit = _confirm_cache.get(ip)
    if hit and now - hit[0] < ttl:
        return hit[1]
    page = fetch_home_page(ip, timeout=timeout)
    if not page or not page.get("registers"):
        text = ("Husdata-kartan kunde inte läsas från gatewayen. "
                "Framledning, ute och varmvatten behöver synas innan skarp styrning.")
        _confirm_cache[ip] = (now - (ttl - 60.0), text)
        return text
    text = confirmation_text(page)
    _confirm_cache[ip] = (now, text)
    return text


def _live_limits() -> dict:
    """Pumpens egna intervall som råvärden (x10) per register, en timmes cache. Tom dict om sidan inte går att läsa."""
    if not PUMP_IPS:
        return {}
    ip = PUMP_IPS[min(_active_ip_index, len(PUMP_IPS) - 1)]
    c = _limits_cache
    if c["ip"] == ip and time.time() - c["at"] < _LIMITS_TTL_S:
        return c["limits"]
    page = fetch_home_page(ip)
    limits = {}
    if page:
        for idx, r in page["registers"].items():
            if r["kind"] == "Hold" and r["range"]:
                limits[idx] = (int(round(r["range"][0] * 10)), int(round(r["range"][1] * 10)))
    c.update(at=time.time(), ip=ip, limits=limits)
    return limits


_map_checked = set()


def _verify_register_map_once(ip: str) -> None:
    """Efter första lyckade läsningen mot en adress: stämmer H66:ans registerlista med det motorn förutsätter?"""
    if ip in _map_checked:
        return
    _map_checked.add(ip)
    page = _page_cache.get(ip) or fetch_home_page(ip)
    if not page:
        _map_checked.discard(ip)           # försök igen nästa gång
        return
    bad = check_register_map(page)
    ctrl = page.get("controller") or "okänd"
    if resolve_register_map(page):
        _map_cache[ip] = resolve_register_map(page)
    if not bad:
        resolved = resolve_register_map(page)
        _map_cache[ip] = resolved
        shifted = [f for f, idx in resolved.items() if idx != _FIELDS[f][2]]
        variant = (f"förskjuten variant vald efter gatewayens lista ({len(shifted)} register flyttade, "
                   f"t.ex. {shifted[0]} på {resolved[shifted[0]]})" if shifted else "Diplomat Optimum G3")
        print(f"✅ Husdata: registerkartan stämmer ({variant}, styrenhet: {ctrl}, firmware {page.get('firmware')}).")
    else:
        print(f"⚠️ Husdata: styrenhet '{ctrl}' har en annan registerkarta än Thermia Diplomat som motorn förutsätter - "
              f"värdena kan vara fel. {'; '.join(bad[:4])}")


def set_room_temp(target_temp):
    """
    Skriver ny måltemperatur för rummet.
    (target_temp skickas in som int multiplicerat med 10 från main.py).
    Register 15 (0203) är Room temp setpoint.
    """
    return _write_holding(_reg("room_temp_setpoint"), target_temp, field="room_temp_setpoint")

@_serialized
def _read_holding(reg_addr, count=1):
    """Läser holding-register (råvärden) eller None."""
    client = _get_client()
    if not client:
        return None
    try:
        try:
            res = client.read_holding_registers(address=reg_addr, count=count, device_id=DEVICE_ID)
        except TypeError:
            try:
                res = client.read_holding_registers(address=reg_addr, count=count, slave=DEVICE_ID)
            except TypeError:
                try:
                    res = client.read_holding_registers(address=reg_addr, count=count, unit=DEVICE_ID)
                except TypeError:
                    res = client.read_holding_registers(address=reg_addr, count=count)
        if res is None or res.isError():
            return None
        return list(res.registers)
    except Exception:
        return None
    finally:
        try:
            client.close()
        except Exception:
            pass

def read_water_setpoints():
    """(stopp, start) för varmvattnet i °C som pumpen faktiskt har, eller None."""
    if not PUMP_IPS:
        return None
    if shadow.active():                       # skuggläge: inget skrivs, alltså inget att kontrollera
        return None
    for attempt in range(2):                  # gatewayen släpper ibland anslutningen direkt efter en skrivning
        stop, start = _reg("water_setpoint"), _reg("water_start_temp")
        regs = _read_holding(stop, count=start - stop + 1)
        if regs and len(regs) >= start - stop + 1:
            return _to_signed(regs[0]) / 10.0, _to_signed(regs[start - stop]) / 10.0
        time.sleep(1)
    return None

def read_room_setpoint():
    """Rumsbörvärdet (Holding 15) i °C, eller None. Läser bara det enda registret, inte hela kartan: systemtestet frågar
    var tionde sekund medan motorn själv läser pumpen, och H66-gatewayen tål bara en klient åt gången."""
    if not PUMP_IPS:
        return None
    if shadow.active():
        return None
    for attempt in range(2):
        regs = _read_holding(_reg("room_temp_setpoint"), count=1)
        if regs:
            return _to_signed(regs[0]) / 10.0
        time.sleep(1)
    return None


def set_water_stop_temp(target_temp):
    """Sätter maxtemperatur för Varmvatten (Holding 13)."""
    return _write_holding(_reg("water_setpoint"), int(target_temp * 10), field="water_setpoint")

def set_water_start_temp(target_temp):
    """Sätter starttemperatur för Varmvatten (Holding 20)."""
    return _write_holding(_reg("water_start_temp"), int(target_temp * 10), field="water_start_temp")

def set_operating_mode(mode_value: int):
    """Sätter pumpens övergripande driftläge (Holding register 14)."""
    mode_val = int(mode_value)
    if mode_val == 0:
        print("🛑 SÄKERHETSSPÄRR: Vägrar sätta pumpen i läge 0 (Av). Tvingar till 1 (Auto).")
        mode_val = 1

    # Eftersom Husdata H66 tror att registret är en Temperatur, multiplicerar vi med 10
    return _write_holding(_reg("operating_mode"), mode_val * 10, field="operating_mode")

# --- Justerbara Thermia/Husdata-inställningar (skriv med sanity-gränser) ---
# OBS: dessa anropas inte automatiskt; de finns för manuell/framtida styrning. Värden lagras ×10.

def set_heating_start_temp(celsius):
    """Värmestopp / värmesäsong-tröskel (utetemp, reg 19/0211). Över denna utetemp slutar pumpen
    värma huset i auto-läge. Sanity 5–25°C."""
    return _write_holding(_reg("heating_setpnt_start"), int(max(5.0, min(25.0, float(celsius))) * 10), field="heating_setpnt_start")

def set_heat_curve(left_c=None, right_c=None):
    """Värmekurva: CurveL (reg 17/0205, mild ute) / CurveR (reg 18/0206, kallt ute). Sanity 20–60°C."""
    ok = True
    if left_c is not None:
        ok = _write_holding(_reg("heat_curve_left"), int(max(20.0, min(60.0, float(left_c))) * 10), field="heat_curve_left") and ok
    if right_c is not None:
        ok = _write_holding(_reg("heat_curve_right"), int(max(20.0, min(60.0, float(right_c))) * 10), field="heat_curve_right") and ok
    return ok

def set_room_sensor_influence(value):
    """Rumsgivarens inflytande på värmekurvan (reg 16/2204). Sanity 0–10."""
    return _write_holding(_reg("room_sensor_influence"), int(max(0.0, min(10.0, float(value))) * 10), field="room_sensor_influence")


# --- Nätverksskanning efter en okonfigurerad Husdata-pump (entitetsväljaren, opt-in) ---
# Läser bara - skriver aldrig något. Eget, valfritt steg i wizardern, ALDRIG en del av
# den vanliga HA-skanningen eftersom detta faktiskt probear andra enheter på
# användarens LAN (till skillnad från resten av discovery.py, som bara pratar med HA).

import socket
from concurrent.futures import ThreadPoolExecutor


def _probe_modbus_port(ip: str, timeout: float = 0.3) -> bool:
    try:
        with socket.create_connection((ip, PORT), timeout=timeout):
            return True
    except OSError:
        return False


def _confirm_husdata(ip: str, timeout: float = 3.0) -> bool:
    """Läser en liten, ofarlig delmängd av Husdatas kända inputregister (samma tolkning
    som read_sensors()) och kontrollerar att utomhus-/inomhustemp ligger i ett fysiskt
    rimligt intervall - skiljer en riktig Husdata-pump från vilken Modbus-enhet som helst
    som råkar svara på port 502."""
    try:
        client = ModbusTcpClient(ip, port=PORT, timeout=timeout)
    except Exception:
        return False
    try:
        if not client.connect():
            return False
        try:
            res = client.read_input_registers(address=0, count=6, device_id=DEVICE_ID)
        except TypeError:
            try:
                res = client.read_input_registers(address=0, count=6, slave=DEVICE_ID)
            except TypeError:
                res = client.read_input_registers(address=0, count=6)
        if res is None or res.isError():
            return False
        reg = res.registers
        outdoor = _to_signed(reg[4]) / 10.0
        indoor = _to_signed(reg[5]) / 10.0
        return -40.0 <= outdoor <= 50.0 and 5.0 <= indoor <= 35.0
    except Exception:
        return False
    finally:
        client.close()


def _local_subnet() -> str:
    """Härleder husets /24 från en redan känd, riktig LAN-adress (PUMP_IP om satt, annars
    HA_IP) - ingen gissning om användarens nätverk."""
    base = os.environ.get("PUMP_IP") or homeassistant.HA_IP or "192.168.1.1"
    return ".".join(base.split(".")[:3])


def scan_for_husdata(subnet: str | None = None) -> list[dict]:
    """Söker efter en Husdata-värmepump på det lokala nätverket, för installationer som
    inte har PUMP_IP satt alls. Hela skanningen (254 adresser, port 502) tar normalt
    under en minut. Returnerar kandidat-IP(er) utan att skriva något."""
    subnet = subnet or _local_subnet()
    candidates = [f"{subnet}.{i}" for i in range(1, 255)]

    with ThreadPoolExecutor(max_workers=64) as pool:
        open_ips = [ip for ip, is_open in zip(candidates, pool.map(_probe_modbus_port, candidates)) if is_open]

    return [{"ip": ip, "driver": "thermia_husdata"} for ip in open_ips if _confirm_husdata(ip)]
