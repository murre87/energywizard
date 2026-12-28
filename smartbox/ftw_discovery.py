"""Auto-upptäckt av FTW-drivrutiner (#1012, FTW-paritet).

FTW:s guide söker på nätverket, testar varje enhet och säger vad som ska
slås på. EnergyWizard buntade redan 98 FTW Lua-drivrutiner, men användaren
måste själv välja drivrutin och fylla i IP — bara fyra märken fick ett
förslag ur HA-skanningen. Den här modulen gör samma sak som FTW:s guide:

1. Katalog: metadata (protokoll, port, enhets-id, förmågor, setup-hint,
   verifieringsstatus) läses ur varje .lua-fil utan att köra den.
2. Sök: TCP-portarna som de lokalt testbara drivrutinerna använder probas
   på husets privata /24 (härlett ur en känd LAN-adress, aldrig gissat
   publikt nät). Bara läsning, bara efter användarens samtycke i webben.
3. Testa: mot varje svarande värd provkörs matchande drivrutiner
   read-only (allow_write=False — skrivningar stoppas i lua_host) och
   det de rapporterar (host.emit) betygssätts på rimlighet. En drivrutin
   som rapporterar nollor på fel enhet är ingen träff.
4. Föreslå: bästa träffen per värd blir ett förslag med drivrutin, IP,
   port, enhets-id, uppmätta värden och vad som ska slås på (setup_hint).
   Styrning föreslås aldrig: förslaget är läsning i skuggläge, och
   overifierad drivrutin namnges ärligt.

Takt: en Modbus-enhet tål en klient i taget, så drivrutinerna provas
sekventiellt per värd (parallellt mellan värdar, begränsat), märkesledtråd
från HA/mDNS går först, och en stark träff stoppar provningen av den
värden i stället för att hamra den med resten av katalogen. Tidsbudgeten
är hård; det som inte hann provas sägs rakt ut i resultatet.

SunSpec-familjen (Fronius, Pixii, SolarEdge, Kostal, SMA) läser alla
samma common block på 40000 för att identifiera enheten. Mot en långsam
wifi-logger med en anslutning i taget är det slöseri och timeout-risk
att låta varje drivrutin läsa det igen (FTW #2515). Därför läses
blocket en gång per värd/port/unit före provningen: är tillverkaren
känd provas bara matchande SunSpec-drivrutiner, övriga hoppas över.
Svarar enheten inte med SunS-markören faller provningen tillbaka på
vanlig ordning — okänt är inte ett nej.

MQTT-, moln-, serieports- och inloggningsdrivrutiner kan inte nätverks-
testas så här (de behöver broker, konto eller P1-port). De listas med
orsak i stället för att låtsas vara provade.

Portfilter (FTW #2516): varje drivrutin deklarerar sina portar
(connection_defaults.ports, eller port) och sina enhets-id
(connection_defaults.unit_ids, eller unit_id). Filens deklaration
vinner alltid över tabellerna nedan; de är bara fallback för filer
som ännu inte deklarerar (FTW v0.205.1). Skanningen probar bara portar
som någon testbar drivrutin deklarerar — ingen onödig port som 503 —
och på en värd provas bara drivrutiner som deklarerar en öppen port.
En Huawei på SDongle-porten 6607 får alltså bara Huawei-drivrutinen
provad, och en SolarEdge på 1502 bara SolarEdge/Kostal/Konja, inte
hela Modbus-katalogen.

Långsamma loggers: en identifierad drivrutin (märkesledtråd eller
SunSpec-tillverkare) provkörs tålmodigt på en enda anslutning —
poll efter poll i upp till tolv sekunder, så första värden som kommer
efter mer än åtta sekunder accepteras i stället för att enheten döms
ut som tyst. Hittas ingen stark träff i snabba varvet får övriga
kandidater samma tålmodiga chans i popularitetsordning tills
tidsbudgeten tar slut; det som inte hann provas sägs ärligt.
"""
from __future__ import annotations

import ipaddress
import os
import re
import socket
import time
from concurrent.futures import ThreadPoolExecutor

FTW_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ftw_drivers")

# Protokoll som går att prova direkt mot en värd på LAN:et.
_TESTABLE = ("modbus", "http", "tcp")
_DEFAULT_PORT = {"modbus": 502, "http": 80, "tcp": 23}
# Kända enhets-id som avviker från drivrutinsfilens connection_defaults.
# Lua-filerna synkas veckovis från FTW, så rättelsen bor här, inte i dem:
# Victron GX svarar på unit 100 (systemaggregatet, står i filens egen
# kommentar men defaults säger 1) och FoxESS H3-Smart på 247.
_KNOWN_UNIT = {"sigenergy": 247, "solis": 1, "victron": 100,
               "foxess_h3_smart": 247}
# Portar drivrutinen verkligen kan svara på, när filen bara deklarerar
# en. Huawei via SDongle lyssnar ofta på 6607 i stället för 502,
# SolarEdge ofta på 1502, och Kostal-drivrutinen säger själv i sin
# setup_hint att Kostal använder 1502 fast defaults säger 502.
# Första porten är förstahandsvalet när flera är öppna.
_KNOWN_PORTS = {
    "huawei": (502, 6607),
    "solaredge": (502, 1502),
    "solaredge_pv": (502, 1502),
    "solaredge_legacy": (502, 1502),
    "kostal": (1502, 502),
}
# Varianter av samma märke: den som läser mest först, legacy sist.
# SolarEdge väljs alltså på vad enheten rapporterar, inte på att
# användaren ska veta rätt Unit ID eller variant i förväg.
_VARIANT_RANK = {"solaredge": 0, "solaredge_pv": 1,
                 "solaredge_legacy": 2, "fronius": 0,
                 "fronius_smart_meter": 1, "sma": 0, "sma_pv": 1,
                 "solis": 0, "solis_string": 1, "deye": 0,
                 "deye_micro": 1}

# SvK-varianterna är för kommersiella anläggningar / snabb frekvens-
# styrning (50-125k-svk = Solis S6 50-125 kW C&I, konja-261-svk =
# 261 kWh-skåp, deye-svk = lean fast-poll). Karlskrona 8741750c:
# märkesledtråden "Solis" gav alla Solis-drivrutiner samma rang och
# alfabetet provade 50-125k-svk före solis mot ett 10-15 kWh
# hembatteri, som sedan sparades med en drivrutin som aldrig svarar
# (serial number INIT FAIL). SvK provas därför alltid sist och får
# aldrig stark träff utan att enhetens egen modell bevisar den.
_SVK_MARK = "-svk"


def is_svk_driver(driver: str) -> bool:
    return _SVK_MARK in str(driver or "")


def is_ci_svk_driver(driver: str) -> bool:
    """C&I-storlek (50-125 kW / 261 kWh), aldrig ett hembatteri."""
    return str(driver or "").startswith(("50-125k-svk", "konja-261-svk"))


def svk_model_proven(meta: dict, model) -> bool:
    """Enhetens egen modell matchar drivrutins testade modeller."""
    model = re.sub(r"[^a-z0-9]", "", str(model or "").lower())
    if not model:
        return False
    for tested in meta.get("tested_models") or []:
        t = re.sub(r"[^a-z0-9]", "", str(tested).lower())
        if t and (model.startswith(t) or t.startswith(model)):
            return True
    return False
# Tålmodig provning av långsam logger: första värden efter >8 s ska
# accepteras. Snabba varvet ger varje kandidat en kort chans först.
_PATIENT_WAIT_S = 12.0
_QUICK_WAIT_S = 2.5
# Populära märken i svenska hus provas först när ingen ledtråd finns.
_POPULAR = ("sungrow", "huawei", "growatt", "saj", "solax", "solis",
            "foxess_h3_smart", "sigenergy", "ferroamp_modbus", "deye",
            "goodwe", "kostal", "fronius", "sma", "alphaess", "sofar",
            "solaredge", "victron", "pixii", "zap", "sonnen", "easee",
            "zaptec", "garo", "wallbox", "goe", "keba", "alfen", "ctek",
            "abb", "mennekes", "shelly", "heishamon", "ctc", "nibe")

# Drivrutiner som identifierar enheten via SunSpec common block (40000).
# SMA läser sin karta från 30000, men en enhet som svarar med en annan
# tillverkare på 40000 är ändå inte en SMA — den hoppas över då.
_SUNSPEC_DRIVERS = frozenset({
    "fronius", "fronius_smart_meter", "kostal", "pixii", "sma", "sma_pv",
    "solaredge", "solaredge_legacy", "solaredge_pv",
})

_STR = r'"([^"]*)"'


def _field(src: str, name: str):
    m = re.search(rf"\b{name}\s*=\s*{_STR}", src)
    return m.group(1) if m else None


def _list_field(src: str, name: str) -> list:
    m = re.search(rf"\b{name}\s*=\s*\{{([^}}]*)\}}", src)
    if not m:
        return []
    return re.findall(_STR, m.group(1))


def parse_driver(name: str, src: str) -> dict:
    """Metadata ur en .lua-fil, utan att köra den."""
    proto = _field(src, "PROTOCOL") or (_list_field(src, "protocols") or [""])[0]
    # connection_defaults kan innehålla ports = {502, 1502} (FTW #2516:
    # drivrutinen deklarerar sina portar), så blocket läses som ett
    # textfönster i stället för fram till första }.
    at = src.find("connection_defaults")
    window = src[at:at + 400] if at >= 0 else ""
    pm = re.search(r"\bport\s*=\s*(\d+)", window)
    um = re.search(r"\bunit_id\s*=\s*(\d+)", window)
    port = int(pm.group(1)) if pm else None
    unit = int(um.group(1)) if um else None
    # FTW v0.205.1: filen deklarerar ports/unit_ids i plural. Den
    # deklarationen vinner alltid — annars syns en ändrad deklaration
    # vid drivrutinsynk aldrig här. Tabellerna är bara fallback.
    ports = []
    lm = re.search(r"\bports\s*=\s*\{([\d,\s]+)\}", window) \
        or re.search(r"\bports\s*=\s*\{([\d,\s]+)\}", src)
    if lm:
        ports = [int(p) for p in re.findall(r"\d+", lm.group(1))]
    elif name in _KNOWN_PORTS:
        ports = list(_KNOWN_PORTS[name])
    elif port:
        ports = [port]
    if not ports:
        default = _DEFAULT_PORT.get((proto or "").lower())
        ports = [default] if default else []
    units = []
    um_list = re.search(r"\bunit_ids\s*=\s*\{([\d,\s]+)\}", window) \
        or re.search(r"\bunit_ids\s*=\s*\{([\d,\s]+)\}", src)
    if um_list:
        units = [int(u) for u in re.findall(r"\d+", um_list.group(1))]
    if not units:
        units = [unit or 1]
    known_unit = _KNOWN_UNIT.get(name)
    if known_unit is not None and known_unit not in units:
        # Känd rättelse (Victron GX 100, FoxESS 247) provas först,
        # filens deklarerade id efteråt — inget tappas.
        units = [known_unit] + units
    units = list(dict.fromkeys(units))
    if unit is not None and unit in units:
        # connection_defaults.unit_id är fabriksvärdet (SMA 3) och
        # standardvalet; unit_ids är alla id en sökning ska prova.
        units = [unit] + [u for u in units if u != unit]
    caps = _list_field(src, "capabilities")
    return {
        "driver": name,
        "name": _field(src, "name") or name,
        "manufacturer": _field(src, "manufacturer") or "",
        "protocol": (proto or "").lower(),
        "capabilities": caps,
        "port": ports[0] if ports else None,
        "ports": ports,
        "unit_id": units[0],
        "unit_ids": units,
        "setup_hint": _field(src, "setup_hint") or "",
        "verification": _field(src, "verification_status") or "experimental",
        "description": _field(src, "description") or "",
        "tested_models": _list_field(src, "tested_models"),
        # #1049: läs-stubbar (t.ex. ferroamp_modbus.lua) ska aldrig se ut som
        # styrning. Namnkrocken är verklig: EnergyWizards egen ferroamp_modbus
        # styr, FTW-filmen med samma namn läser bara.
        "read_only": bool(re.search(r"\bread_only\s*=\s*true\b", src)),
    }


def not_testable_reason(meta: dict) -> str | None:
    """Varför drivrutinen inte nätverkstestas, eller None om den kan det."""
    name, proto, caps = meta["driver"], meta["protocol"], meta["capabilities"]
    if name == "hello":
        return "exempeldrivrutin"
    if "apicreds" in caps or name.endswith("_cloud"):
        return "kräver konto/inloggning"
    if "vehicle" in caps:
        return "bil via moln/app, inte LAN-enhet"
    if proto == "mqtt":
        return "pratar MQTT via broker, provas via MQTT-sökningen"
    if proto in ("serial", "standalone", "websocket", ""):
        return f"protokollet {proto or 'okänt'} nås inte med en LAN-probe"
    if proto not in _TESTABLE:
        return f"protokollet {proto} nås inte med en LAN-probe"
    if not meta.get("port"):
        return "ingen känd port"
    return None


def catalog(folder: str | None = None) -> list[dict]:
    """Alla buntade drivrutiner med metadata + testbarhet."""
    folder = folder or FTW_DIR
    out = []
    try:
        names = sorted(f[:-4] for f in os.listdir(folder) if f.endswith(".lua"))
    except OSError:
        return out
    for name in names:
        try:
            with open(os.path.join(folder, name + ".lua"), encoding="utf-8",
                      errors="replace") as fh:
                meta = parse_driver(name, fh.read())
        except OSError:
            continue
        meta["not_testable"] = not_testable_reason(meta)
        out.append(meta)
    return out


# --------------------------------------------------------------- rimlighet
# FTW:s datamodell: pv.w negativ = produktion, battery.w + = laddar,
# meter.w + = import. En felaktig drivrutin på fel enhet rapporterar
# typiskt nollor, tomt eller fysiskt orimliga tal — det är ingen träff.

def _num(value):
    return float(value) if isinstance(value, (int, float)) \
        and not isinstance(value, bool) else None


def score_emits(emits: dict, meta: dict, info: dict | None = None) -> dict:
    """Betyg på det en provkörd drivrutin rapporterade.

    Returnerar {score, strong, values, found}: score 0 = ingen träff,
    strong = tillräckligt för att sluta prova andra drivrutiner på värden.
    """
    emits = emits or {}
    values, found, score = {}, [], 0
    pv = emits.get("pv") or {}
    bat = emits.get("battery") or {}
    meter = emits.get("meter") or {}
    ev = emits.get("ev") or emits.get("v2x_charger") or {}
    heat = emits.get("heatpump") or {}

    w = _num(pv.get("w", pv.get("W")))
    if w is not None and -100_000 <= w <= 100_000:
        values["pv_w"] = round(abs(w))
        if w != 0:
            score += 30
            found.append("pv")
    soc = _num(bat.get("soc"))
    frac = _num(bat.get("SoC_nom_fract"))
    if soc is not None and 0 < soc <= 1:
        soc = soc * 100
    if soc is None and frac is not None and 0 <= frac <= 1:
        soc = frac * 100
    if soc is not None and 0 <= soc <= 100:
        values["battery_soc_pct"] = round(soc)
        if soc > 0:      # 0 % på fel enhet är nollor, inte ett batteri
            score += 35
            found.append("battery")
    bw = _num(bat.get("w", bat.get("W")))
    if bw is not None and -50_000 <= bw <= 50_000:
        values["battery_w"] = round(bw)
        if bw != 0:
            score += 20
            if "battery" not in found:
                found.append("battery")
    mw = _num(meter.get("w", meter.get("W")))
    if mw is not None and -100_000 <= mw <= 100_000 and mw != 0:
        values["meter_w"] = round(mw)
        score += 25
        found.append("meter")
    ew = _num(ev.get("w", ev.get("W", ev.get("power_w"))))
    if ew is not None and 0 <= ew <= 50_000:
        values["ev_w"] = round(ew)
        if ew != 0:
            score += 25
            found.append("ev")
    if ev.get("status") or ev.get("state"):
        values["ev_status"] = str(ev.get("status") or ev.get("state"))[:40]
        score += 10
        if "ev" not in found:
            found.append("ev")
    temp = _num(heat.get("outdoor_c", heat.get("outdoor_temp")))
    if temp is not None and -40 <= temp <= 50:
        values["outdoor_c"] = temp
        score += 20
        found.append("heatpump")
    # Identitet som drivrutinen själv läst ur enheten väger tungt.
    info = info or {}
    maker = str(info.get("make") or "").lower()
    # Identitet räknas bara med riktiga värden: flera drivrutiner sätter
    # make innan första läsningen lyckats, även mot en död värd.
    if found and maker and meta.get("manufacturer") \
            and maker in meta["manufacturer"].lower():
        score += 40
        values["make"] = str(info["make"])[:40]
    if found and info.get("model"):
        values["model"] = str(info["model"])[:40]
        score += 10
    # Förmågor som faktiskt gav värden, inte bara utlovades i metadata.
    caps = set(meta.get("capabilities") or [])
    matched = [c for c in found if c in caps or (c == "pv" and "pv" in caps)]
    if found and matched:
        score += 5 * len(matched)
    strong = score >= 45 and bool(found)
    if is_svk_driver(meta.get("driver")) and not svk_model_proven(
            meta, info.get("model")):
        # SvK/C&I utan modellbevis: värdena kan vara en vanlig
        # hembatteriväxelriktare som råkar svara på samma register.
        # Aldrig stark — provningen fortsätter till hembatteri-
        # drivrutinen, och förslaget märks osäkert.
        strong = False
        score = min(score, 44)
    return {"score": score, "strong": strong,
            "values": values, "found": found}


# ------------------------------------------------------------------- sök

def private_subnet(base_ip: str | None) -> ipaddress.IPv4Network | None:
    """Husets /24 ur en känd LAN-adress. Publika nät skannas aldrig."""
    if not base_ip:
        return None
    try:
        ip = ipaddress.ip_address(str(base_ip).strip())
    except ValueError:
        return None
    if not isinstance(ip, ipaddress.IPv4Address) or not ip.is_private \
            or ip.is_loopback or ip.is_link_local:
        return None
    return ipaddress.ip_network(f"{ip}/24", strict=False)


def _tcp_open(ip: str, port: int, timeout: float = 0.35) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def scan_ports(subnet, ports, timeout=0.35, max_workers=96,
               probe=None) -> dict:
    """{ip: [öppna portar]} på nätet. Bara TCP-connect, ingen data skickas."""
    probe = probe or _tcp_open
    hosts = [str(ip) for ip in subnet.hosts()]
    jobs = [(ip, port) for ip in hosts for port in ports]
    open_map: dict[str, list[int]] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        for (ip, port), is_open in zip(
                jobs, pool.map(lambda j: probe(j[0], j[1], timeout), jobs)):
            if is_open:
                open_map.setdefault(ip, []).append(port)
    return open_map


def _hint_rank(meta: dict, hints: list[str]) -> int:
    """0 = märket nämns i ledtrådarna (HA/mDNS), annars popularitetsordning."""
    blob = " ".join(hints).lower()
    maker = (meta.get("manufacturer") or "").lower()
    name = meta["driver"].lower()
    if blob and ((maker and maker in blob) or name.split("_")[0] in blob):
        return 0
    for i, popular in enumerate(_POPULAR):
        if name.startswith(popular):
            return 1 + i
    return 100


def _svk_rank(meta: dict, hints: list[str]) -> int:
    """0 för vanliga drivrutiner; SvK sist om inte ledtråden namnger
    exakt drivrutinen eller en av dess testade modeller."""
    if not is_svk_driver(meta.get("driver")):
        return 0
    blob = " ".join(hints or []).lower()
    if meta["driver"].lower() in blob:
        return 0
    if any(str(t).lower() in blob for t in meta.get("tested_models") or []):
        return 0
    return 1


def order_drivers(metas: list[dict], hints: list[str]) -> list[dict]:
    return sorted(metas, key=lambda m: (_svk_rank(m, hints),
                                        _hint_rank(m, hints),
                                        0 if m["verification"] in
                                        ("production", "tested") else 1,
                                        _VARIANT_RANK.get(m["driver"], 0),
                                        m["driver"],
                                        m.get("_port_rank", 0),
                                        m.get("_unit_rank", 0)))


def candidates_for(open_ports: list[int], metas: list[dict]) -> list[dict]:
    """En kandidat per (drivrutin, deklarerad port som är öppen, unit).

    Portfilter (FTW #2516): på 6607 blir bara Huawei kandidat, på 1502
    bara de som deklarerar 1502 — aldrig hela Modbus-katalogen mot en
    port den inte hör hemma på. Kandidatens port är den öppna porten,
    så förslaget och configen pekar på porten som faktiskt svarade.
    """
    out = []
    for meta in metas:
        if meta["not_testable"]:
            continue
        declared = meta.get("ports") or [meta["port"]]
        units = meta.get("unit_ids") or [meta["unit_id"]]
        for rank, port in enumerate(declared):
            if port is None or int(port) not in open_ports:
                continue
            for urank, unit in enumerate(units):
                out.append({**meta, "port": int(port),
                            "unit_id": int(unit),
                            "_port_rank": rank, "_unit_rank": urank})
    return out


def test_driver(meta: dict, host: str, timeout: float = 2.0,
                wait_s: float = _QUICK_WAIT_S, cache: dict | None = None) -> dict:
    """Provkör en drivrutin read-only mot värden. Skriver aldrig.

    En enda drivrutin-instans = en enda anslutning mot enheten, pollad
    om och om igen tills den rapporterar värden eller wait_s gått.
    Långsamma wifi-loggers kan behöva mer än åtta sekunder innan
    första värdena kommer; de accepteras så länge de kommer inom
    väntan, i stället för att enheten döms ut efter två snabba poll.
    """
    from drivers import lua_host
    path = os.path.join(FTW_DIR, meta["driver"] + ".lua")
    drv = lua_host.LuaDriver(path, host=host, port=int(meta["port"]),
                             unit_id=int(meta["unit_id"]), config={},
                             allow_write=False, timeout=timeout,
                             log=lambda *a: None, read_cache=cache)
    try:
        deadline = time.monotonic() + max(wait_s, 0.0)
        # Snabba varvet: två poll som förut, ingen extra hamring av fel
        # enhet. Tålmodiga varvet: polla tills värden eller väntan slut.
        max_polls = 2 if wait_s <= _QUICK_WAIT_S else 40
        emits = {}
        for _ in range(max_polls):
            emits, _nxt = drv.poll()
            if emits or time.monotonic() >= deadline:
                break
            # Flera drivrutiner rapporterar först när svaret från
            # första läsningen landat; långsamma loggers behöver
            # flera varv på samma anslutning.
            time.sleep(0.4)
        return {"emits": emits or {}, "info": dict(drv.info or {})}
    finally:
        try:
            drv.close()
        except Exception:
            pass


def read_sunspec_identity(host: str, port: int, unit_id: int,
                          timeout: float = 2.0) -> dict | None:
    """Tillverkare + modellkedja ur SunSpec, läst en gång. Bara läsning.

    Följer kedjan från common block (40000) modell för modell till
    slutet (0xFFFF), så mätarmodellen 201-204 hittas om den finns
    (FTW v0.205.1: SolarEdge-varianten väljs på om enheten har en
    mätare i kedjan, inte på provkörningspoäng). Holding först
    (Fronius/Pixii/Kostal), input om holding inte gav SunS-markören
    (SolarEdge speglar blocket på input). None = enheten svarade
    inte som SunSpec på 40000, eller gick inte att läsa — okänt är
    inte ett nej. {"maker", "models", "chain_complete"}: kedjan är
    komplett bara när 0xFFFF nåddes; en avbruten kedja bevisar
    aldrig att mätare saknas.
    """
    try:
        from pymodbus.client import ModbusTcpClient
    except ImportError:
        return None
    try:
        import sunspec
    except ImportError:                      # paketimport i stället för platt
        from smartbox import sunspec         # type: ignore
    client = None
    try:
        try:
            client = ModbusTcpClient(host, port=int(port),
                                     timeout=timeout, retries=0)
        except TypeError:                    # äldre pymodbus
            client = ModbusTcpClient(host, port=int(port), timeout=timeout)
        if not client.connect():
            return None

        def read(fn, addr, count):
            try:
                try:
                    r = fn(addr, count=count, device_id=int(unit_id))
                except TypeError:
                    r = fn(addr, count=count, slave=int(unit_id))
            except Exception:
                return None
            if r is None or r.isError():
                return None
            return list(r.registers)

        for fn in (client.read_holding_registers,
                   client.read_input_registers):
            head = read(fn, 40000, 20)
            if not head:
                continue
            maker = sunspec.parse_common_block(head)
            if not maker:
                continue
            models, complete = [], False
            addr = 40000 + 2
            for _ in range(16):              # kedjan är kort; tak mot loop
                hdr = read(fn, addr, 2)
                if not hdr or len(hdr) < 2:
                    break
                model, length = int(hdr[0]), int(hdr[1])
                if model == 0xFFFF:
                    complete = True
                    break
                models.append(model)
                if length <= 0 or length > 1000:
                    break
                addr += 2 + length
            return {"maker": maker, "models": models,
                    "chain_complete": complete}
        return None
    except Exception:
        return None
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


def read_sunspec_common(host: str, port: int, unit_id: int,
                        timeout: float = 2.0) -> str | None:
    """Tillverkare ur SunSpec common block, läst en gång. Bara läsning."""
    identity = read_sunspec_identity(host, port, unit_id, timeout)
    return identity["maker"] if identity else None


def _maker_matches(maker: str, meta: dict) -> bool:
    norm = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())  # noqa: E731
    a, b = norm(maker), norm(meta.get("manufacturer") or "")
    return bool(a and b and (a.startswith(b) or b.startswith(a)))


def _variant_preference(driver: str, identity: dict | None) -> int:
    """SolarEdge-variant ur modellkedjan (FTW v0.205.1).

    Mätarmodell 201-204 i kedjan: solaredge (inverter + meter) först.
    Komplett kedja utan mätare: solaredge_pv först, solaredge sist
    (den skulle läsa en mätare som inte finns). Okänd/avbruten kedja
    bevisar ingenting: vanlig variantordning gäller.
    """
    if not identity or not _maker_matches(identity.get("maker") or "",
                                          {"manufacturer": "SolarEdge"}):
        return _VARIANT_RANK.get(driver, 0)
    models = identity.get("models") or []
    has_meter = any(int(m) in (201, 202, 203, 204) for m in models)
    if has_meter:
        return {"solaredge": 0, "solaredge_pv": 1,
                "solaredge_legacy": 2}.get(driver, _VARIANT_RANK.get(driver, 0))
    if identity.get("chain_complete"):
        return {"solaredge_pv": 0, "solaredge_legacy": 1,
                "solaredge": 2}.get(driver, _VARIANT_RANK.get(driver, 0))
    return _VARIANT_RANK.get(driver, 0)


def _sunspec_order(candidates: list[dict], host: str, deadline: float,
                   reader, cache: dict | None = None) -> tuple[list[dict], dict]:
    """Läs identitet en gång per (port, unit) med ≥2 SunSpec-kandidater.

    Känd tillverkare: matchande SunSpec-drivrutiner först (SolarEdge-
    varianten vald på modellkedjans mätarmodell), övriga SunSpec-
    drivrutiner bort (de skulle bara läsa samma block och få fel
    märke). Okänd: kandidaterna orörda. Returnerar (ordning,
    {(port, unit): tillverkare}). Svaret cachas i cache (delad med
    provkörningen), så identiteten läses aldrig två gånger mot
    samma enhet i samma sökvarv. reader får returnera tillverkare
    som sträng (äldre tester) eller identitets-dict.
    """
    cache = cache if cache is not None else {}
    groups: dict[tuple[int, int], list[dict]] = {}
    for m in candidates:
        if m["driver"] in _SUNSPEC_DRIVERS and m["protocol"] == "modbus":
            groups.setdefault((int(m["port"]), int(m["unit_id"])),
                              []).append(m)
    makers, identities = {}, {}
    for (port, unit), group in groups.items():
        if len(group) < 2:
            continue
        key = ("sunspec_identity", host, port, unit)
        if key in cache:
            identity = cache[key]
        else:
            remaining = deadline - time.monotonic()
            if remaining < 0.5:
                break
            try:
                # Långsam logger: identitetsläsningen får fyra sekunder,
                # inte två, annars döms den ut innan den hunnit svara.
                identity = reader(host, port, unit, min(4.0, remaining))
            except Exception:
                identity = None
            if isinstance(identity, str):
                identity = {"maker": identity, "models": [],
                            "chain_complete": False}
            cache[key] = identity
        if identity and identity.get("maker"):
            makers[(port, unit)] = identity["maker"]
            identities[(port, unit)] = identity
    if not makers:
        return candidates, makers
    matching, rest = [], []
    for m in candidates:
        key = (int(m["port"]), int(m["unit_id"]))
        if m["driver"] in _SUNSPEC_DRIVERS and key in makers:
            if _maker_matches(makers[key], m):
                matching.append(m)
            # Annars: fel märke på samma block — prova inte alls.
        else:
            rest.append(m)
    matching.sort(key=lambda m: (
        _variant_preference(m["driver"],
                            identities.get((int(m["port"]),
                                            int(m["unit_id"])))),
        m.get("_port_rank", 0), m.get("_unit_rank", 0), m["driver"]))
    return matching + rest, makers


def probe_host(host: str, open_ports: list[int], metas: list[dict],
               hints: list[str], deadline: float, tester=None,
               sunspec_reader=None) -> dict:
    """Prova drivrutiner sekventiellt mot en värd tills stark träff/budget."""
    # Riktig common-block-läsning bara i riktig provning; injicerad
    # tester (tester) ska aldrig utlösa nätverkstrafik av sig själv.
    reader = sunspec_reader or (read_sunspec_identity if tester is None
                                else lambda *a: None)
    # Svarscache för hela provkörningen av värden: identitet och
    # common-block-läsningar görs en gång per enhet, inte en gång
    # per kandidat mot en långsam logger.
    cache: dict = {}
    tester = tester or test_driver
    ordered = order_drivers(candidates_for(open_ports, metas), hints)
    ordered, makers = _sunspec_order(ordered, host, deadline, reader, cache)

    def identified(meta) -> bool:
        """Märket är känt (ledtråd eller SunSpec-block): värd att vänta på."""
        if _svk_rank(meta, hints):
            return False      # SvK/C&I: märket ensamt identifierar inte
        if _hint_rank(meta, hints) == 0:
            return True
        maker = makers.get((int(meta["port"]), int(meta["unit_id"])))
        return bool(maker and _maker_matches(maker, meta))

    def run(meta, wait_s):
        # Injicerad tester i tester tar (meta, host); riktig test_driver
        # tar också wait_s. Båda ska fungera utan nätverk i enhetstester.
        if "cache" in tester.__code__.co_varnames:
            return tester(meta, host, wait_s=wait_s, cache=cache)
        if "wait_s" in tester.__code__.co_varnames:
            return tester(meta, host, wait_s=wait_s)
        return tester(meta, host)

    tried, best, patient_tried = 0, None, set()
    # Varv 1: identifierade kandidater provkörs tålmodigt direkt (en
    # anslutning, första värden efter >8 s accepteras), övriga snabbt.
    # Varv 2, bara utan stark träff: övriga får samma tålmodiga chans
    # i samma ordning tills budgeten tar slut — en långsam logger utan
    # ledtråd ska inte dömas ut på snabba varvet. Stark träff stoppar
    # alltid provningen av värden.
    for patient_pass in (False, True):
        if best and best["strong"]:
            break
        for meta in ordered:
            if time.monotonic() >= deadline:
                break
            key = (meta["driver"], int(meta["port"]), int(meta["unit_id"]))
            patient = identified(meta) or patient_pass
            if patient_pass and (key in patient_tried or identified(meta)):
                continue
            if patient:
                patient_tried.add(key)
            wait_s = min(_PATIENT_WAIT_S if patient else _QUICK_WAIT_S,
                         max(deadline - time.monotonic(), 0.0))
            tried += 1
            try:
                result = run(meta, wait_s)
            except Exception:
                continue
            scored = score_emits(result.get("emits"), meta,
                                 result.get("info"))
            if scored["score"] <= 0 or not scored["found"]:
                continue
            hit = {**meta, "host": host, **scored}
            if best is None or scored["score"] > best["score"]:
                best = hit
            if scored["strong"]:
                break
    return {"host": host, "open_ports": open_ports, "tried": tried,
            "candidates": len(ordered), "best": best,
            "patient_tried": len(patient_tried),
            "sunspec_makers": {f"{p}/{u}": maker
                               for (p, u), maker in makers.items()}}


def proposal(hit: dict) -> dict:
    """Förslaget som visas för användaren: läsning, skuggläge, ärligt."""
    found = hit.get("found") or []
    kind = ("battery" if "battery" in found else
            "solar" if "pv" in found else
            "charger" if "ev" in found else
            "heat_pump" if "heatpump" in found else "meter")
    values = hit.get("values") or {}
    bits = []
    if "battery_soc_pct" in values:
        bits.append(f"batteri {values['battery_soc_pct']} %")
    if "pv_w" in values:
        bits.append(f"sol {values['pv_w']} W")
    if "meter_w" in values:
        bits.append(f"mätare {values['meter_w']} W")
    if "battery_w" in values:
        bits.append(f"batterieffekt {values['battery_w']} W")
    if "ev_w" in values:
        bits.append(f"laddbox {values['ev_w']} W")
    verified = hit.get("verification") in ("production", "tested")
    why = (f"{hit['name']} svarade på {hit['host']}:{hit['port']} och "
           f"rapporterade {', '.join(bits) or 'rimliga värden'} när "
           f"drivrutinen {hit['driver']} provkördes läsande. "
           + ("Drivrutinen är verifierad av FTW. " if verified else
              "Drivrutinen är inte verifierad på riktig hårdvara hos oss, "
              "så börja i skuggläge. ")
           + ("Den här drivrutinen läser bara och kan aldrig styra. "
              + ("Ferroamp-styrning sätts upp i Inställningar → Styrning "
                 "(Ferroamp-kortet), inte via den här läsdrivrutinen."
                 if hit["driver"] == "ferroamp_modbus" else
                 "Styrning kräver en annan väg för det här märket.")
              if hit.get("read_only") else
              "Styrning är av tills du själv slår på den.")
           + (" OBS: det här är en SvK-drivrutin för kommersiella "
              "anläggningar (50–125 kW / 261 kWh), inte ett vanligt "
              "hembatteri. Spara den bara om din anläggning verkligen "
              "är en sådan — annars sök igen så föreslås "
              "hembatteridrivrutinen."
              if is_ci_svk_driver(hit["driver"]) else ""))
    return {
        "driver": hit["driver"], "name": hit["name"],
        "read_only": bool(hit.get("read_only")),
        "control_label": "läser bara" if hit.get("read_only") else "kan styra i skuggläge",
        "manufacturer": hit.get("manufacturer") or "",
        "host": hit["host"], "port": int(hit["port"]),
        "unit_id": int(hit["unit_id"]), "kind": kind,
        "found": found, "values": values, "score": hit["score"],
        "strong": bool(hit.get("strong")),
        "verification": hit.get("verification") or "experimental",
        "setup_hint": hit.get("setup_hint") or "",
        "battery": "battery" in found or "battery" in
                   (hit.get("capabilities") or []),
        "solar": "pv" in found or "pv" in (hit.get("capabilities") or []),
        "why": why,
        "config": {"driver": "ftw",
                   "ftw": {"driver": hit["driver"], "host": hit["host"],
                           "port": int(hit["port"]),
                           "unit_id": int(hit["unit_id"])},
                   "control": "samarbete"},
    }


def discover(base_ip: str | None, hints: list[str] | None = None,
             budget_s: float = 75.0, metas: list[dict] | None = None,
             scanner=None, tester=None) -> dict:
    """Hela auto-upptäckten: sök nätverk, testa, föreslå.

    Returnerar {ok, why, proposals, hosts, tested_drivers,
    not_testable:[{driver, reason}]}. Skriver aldrig något.
    """
    metas = metas if metas is not None else catalog()
    not_testable = [{"driver": m["driver"], "reason": m["not_testable"]}
                    for m in metas if m["not_testable"]]
    subnet = private_subnet(base_ip)
    if subnet is None:
        return {"ok": False, "proposals": [], "hosts": [],
                "tested_drivers": 0, "not_testable": not_testable,
                "why": "Känner ingen privat LAN-adress att söka på ännu. "
                       "Fyll i Home Assistant- eller pumpadressen först, "
                       "så söker vi på samma nät."}
    testable = [m for m in metas if not m["not_testable"]]
    # Bara portar någon testbar drivrutin deklarerar (FTW #2516):
    # 502/1502/6607 för Modbus, aldrig onödiga portar som 503.
    ports = sorted({int(p) for m in testable
                    for p in (m.get("ports") or [m["port"]])
                    if p is not None})
    started = time.monotonic()
    open_map = (scanner or scan_ports)(subnet, ports)
    deadline = started + budget_s
    hints = hints or []
    hosts = sorted(open_map)
    results = []
    if hosts:
        with ThreadPoolExecutor(max_workers=min(8, len(hosts))) as pool:
            results = list(pool.map(
                lambda h: probe_host(h, open_map[h], metas, hints,
                                     deadline, tester=tester), hosts))
    proposals = [proposal(r["best"]) for r in results if r["best"]]
    proposals.sort(key=lambda p: -p["score"])
    tested = sum(r["tried"] for r in results)
    exhausted = any(r.get("patient_tried", r["tried"]) < r["candidates"]
                    and not (r["best"] and r["best"]["strong"])
                    for r in results)
    why = (f"Sökte {subnet} på portarna "
           f"{', '.join(str(p) for p in ports)}, {len(hosts)} värdar "
           f"svarade, {tested} drivrutiner provkördes läsande. "
           + (f"{len(proposals)} förslag hittades." if proposals else
              "Ingen drivrutin rapporterade rimliga värden. Kontrollera "
              "att Modbus TCP är påslaget i enheten (många tillverkare "
              "skickar det avstängt) och sök igen.")
           + (" Tidsbudgeten tog slut innan alla drivrutiner hann provas "
              "på alla värdar." if exhausted else ""))
    return {"ok": True, "why": why, "proposals": proposals,
            "hosts": [{"host": r["host"], "open_ports": r["open_ports"],
                       "tried": r["tried"]} for r in results],
            "tested_drivers": tested, "not_testable": not_testable,
            "subnet": str(subnet)}
