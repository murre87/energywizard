"""Inbyggd OCPP 1.6J-server (central system) i EnergyWizard.

Varför: en laddbox som pratar OCPP (Fox, Wallbox, go-e, GARO, DEFA, NexBlue,
Charge Amps m.fl.) ska kunna kopplas direkt till EnergyWizard utan att först
behöva en Home Assistant-integration (lbbrhzn/ocpp) som hittas och kryssas i.
Användaren pekar laddboxens OCPP-adress mot EnergyWizard:

    ws://<EnergyWizards adress>:9000/<laddboxens id>

och laddboxen dyker upp i Inställningar, där den läggs till med ett tryck.
Det var Pavans fall (Perth, Fox-laddare): laddaren fanns varken i HA eller i
EnergyWizard ("Chargers (0)"), och vägen via HACS-integration var för lång.

Bara standardbiblioteket: en liten RFC 6455-websocketserver (OCPP-J är
text-JSON över websocket) så ingen ny beroendekedja behövs i imagen.

Säkerhet/helhetskontroll:
  - Servern lyssnar på det lokala nätverket (port 9000, EW_OCPP_PORT=0 stänger
    av). OCPP 1.6 utan TLS har ingen inloggning; samma förtroende som resten
    av det lokala nätet. Öppna aldrig porten mot internet.
  - En laddbox som kopplar upp sig men INTE är tillagd i installationen får
    bara svar på sina egna meddelanden (boot/status/mätvärden). Inga kommandon
    skickas till den förrän ägaren lagt till den som laddbox - då byggs en
    OcppChargerDriver (ocpp_charger.py) och skuggspärren i house_config
    gäller som för alla andra laddboxar.
  - Storleks- och antalsgränser så en trasig/fientlig klient inte kan fylla
    minnet: max 256 kB per meddelande, max 8 samtidiga laddboxar.
  - Status skrivs till /data/ocpp_status.json (delad datamapp) så webben kan
    visa anslutna laddboxar utan att prata med motorn direkt.

ALDRIG verifierad mot en riktig laddbox ännu (första hus: Pavan/Fox, skuggläge
först). Protokollet följer OCPP 1.6J-specen och är testat mot en simulerad
laddbox i tests/test_ocpp_laddbox.py.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import socket
import struct
import threading
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import unquote, urlparse

DEFAULT_PORT = 9000
MAX_FRAME = 256 * 1024
MAX_STATIONS = 8
CALL_TIMEOUT_S = 30.0
HEARTBEAT_INTERVAL_S = 300
# En tyst död anslutning (NAT/brandvägg) ska inte räknas som uppkopplad för
# evigt: ingen trafik på drygt två heartbeat-intervall = stäng och låt boxen
# koppla upp sig på nytt. Generöst så långsamma boxar inte flaxar offline.
SILENCE_TIMEOUT_S = 660.0
BIND_RETRY_S = 15.0
STATUS_PATH = os.environ.get("EW_OCPP_STATUS_PATH", "/data/ocpp_status.json")
_ID_OK = re.compile(r"^[A-Za-z0-9._\-]{1,64}$")


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def port_from_env() -> int:
    try:
        return int(os.environ.get("EW_OCPP_PORT", DEFAULT_PORT))
    except (TypeError, ValueError):
        return DEFAULT_PORT


class Station:
    """En uppkopplad (eller tidigare sedd) laddbox."""

    def __init__(self, station_id: str):
        self.id = station_id
        self.connected = False
        self.vendor = ""
        self.model = ""
        self.serial = ""
        self.firmware = ""
        self.status = None            # OCPP connector-status, t.ex. "Charging"
        self.error_code = ""
        self.power_w = None
        self.current_a = None         # uppmätt, största fasen
        self.phases_seen = None
        self.energy_wh = None
        self.soc = None
        self.transaction_id = None
        self.last_seen = 0.0
        self.limit_a = None           # senast skickade gräns (None = okänd)
        self.generation = 0           # ökar vid varje ny anslutning (drivrutinen ogiltigförklarar gamla skrivningar)
        self._conn = None             # _Connection när uppkopplad
        self._lock = threading.Lock()

    def reset_session(self) -> None:
        """Glöm förra anslutningens session: status/transaktion/gräns från en
        död anslutning är inte sanning efter återanslutning (Pavan 2026-12-19:
        gammal transaction_id/gräns gav fake-success). Identitet (vendor/
        modell/serie) och energiregister behålls."""
        self.status = None
        self.error_code = ""
        self.power_w = None
        self.current_a = None
        self.soc = None
        self.transaction_id = None
        self.limit_a = None

    def snapshot(self) -> dict:
        return {
            "id": self.id, "connected": self.connected,
            "vendor": self.vendor, "model": self.model, "serial": self.serial,
            "firmware": self.firmware, "status": self.status,
            "error_code": self.error_code, "power_w": self.power_w,
            "current_a": self.current_a, "phases": self.phases_seen,
            "energy_wh": self.energy_wh, "soc": self.soc,
            "transaction_id": self.transaction_id,
            "last_seen": self.last_seen, "limit_a": self.limit_a,
        }


class Registry:
    """Alla laddboxar motorn sett. Trådsäker; drivrutinen läser härifrån."""

    def __init__(self, status_path: str | None = None):
        self._stations: dict[str, Station] = {}
        self._lock = threading.Lock()
        self._status_path = status_path
        self._next_tx = int(time.time()) % 1_000_000
        # Boxar ägaren lagt till i installationen (drivrutinen registrerar
        # sig). Bara de får kommandon/triggers; okända boxar får bara svar.
        self.configured_ids: set[str] = set()
        self._load_status()

    def _load_status(self) -> None:
        """Läs förra körningens statusfil: en känd box ska synas som offline
        med last_seen efter omstart, inte som 'aldrig sedd' (och filen ska
        inte skrivas över tom). Anslutna markeras aldrig ur filen."""
        if not self._status_path:
            return
        try:
            with open(self._status_path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        for snap in (data or {}).get("stations") or []:
            if not isinstance(snap, dict) or not _ID_OK.match(str(snap.get("id") or "")):
                continue
            st = Station(str(snap["id"]))
            st.vendor = str(snap.get("vendor") or "")[:64]
            st.model = str(snap.get("model") or "")[:64]
            st.serial = str(snap.get("serial") or "")[:64]
            st.firmware = str(snap.get("firmware") or "")[:64]
            st.energy_wh = snap.get("energy_wh") if isinstance(snap.get("energy_wh"), (int, float)) else None
            st.last_seen = float(snap.get("last_seen") or 0) if isinstance(snap.get("last_seen"), (int, float)) else 0.0
            st.connected = False
            self._stations[st.id] = st

    def mark_configured(self, station_id: str) -> None:
        if station_id:
            self.configured_ids.add(str(station_id))

    def station(self, station_id: str) -> Station:
        with self._lock:
            st = self._stations.get(station_id)
            if st is None:
                st = Station(station_id)
                self._stations[station_id] = st
            return st

    def get(self, station_id: str) -> Station | None:
        with self._lock:
            return self._stations.get(station_id)

    def all(self) -> list[dict]:
        with self._lock:
            return [s.snapshot() for s in self._stations.values()]

    def next_transaction_id(self) -> int:
        with self._lock:
            self._next_tx += 1
            return self._next_tx

    def publish_status(self, port: int) -> None:
        """Skriv statusfilen webben läser. Atomisk; fel sväljs (webben visar
        då bara 'ingen laddbox sedd ännu', motorn påverkas aldrig)."""
        if not self._status_path:
            return
        try:
            data = {"port": port, "updated_at": time.time(), "stations": self.all()}
            tmp = self._status_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(tmp, self._status_path)
        except OSError:
            pass


REGISTRY = Registry(status_path=STATUS_PATH)


# ---------------------------------------------------------------- websocket

def _accept_key(key: str) -> str:
    digest = hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
    return base64.b64encode(digest).decode()


def _encode_frame(payload: bytes, opcode: int = 0x1) -> bytes:
    head = bytearray([0x80 | opcode])
    n = len(payload)
    if n < 126:
        head.append(n)
    elif n < 65536:
        head.append(126)
        head += struct.pack(">H", n)
    else:
        head.append(127)
        head += struct.pack(">Q", n)
    return bytes(head) + payload


class _Connection:
    """En laddbox-anslutning: läser OCPP-J, svarar, skickar kommandon."""

    def __init__(self, sock: socket.socket, station: Station, registry: Registry, port: int):
        self.sock = sock
        self.station = station
        self.registry = registry
        self.port = port
        self._send_lock = threading.Lock()
        self._pending: dict[str, tuple[threading.Event, dict]] = {}
        self._pending_lock = threading.Lock()
        self.alive = True

    # -- transport ------------------------------------------------------
    def _send_raw(self, payload: bytes, opcode: int = 0x1) -> bool:
        try:
            with self._send_lock:
                self.sock.sendall(_encode_frame(payload, opcode))
            return True
        except OSError:
            self.alive = False
            return False

    def _send_json(self, msg) -> bool:
        return self._send_raw(json.dumps(msg).encode())

    def _recv_exact(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("stängd")
            buf += chunk
        return buf

    def _read_message(self) -> str | None:
        """Nästa hela textmeddelande, eller None vid stängning."""
        payload = b""
        while True:
            head = self._recv_exact(2)
            fin, opcode = head[0] & 0x80, head[0] & 0x0F
            masked, length = head[1] & 0x80, head[1] & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._recv_exact(8))[0]
            if length > MAX_FRAME:
                raise ConnectionError("för stort meddelande")
            mask = self._recv_exact(4) if masked else b""
            data = self._recv_exact(length) if length else b""
            if masked:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if opcode == 0x8:                       # close
                self._send_raw(b"", 0x8)
                return None
            if opcode == 0x9:                       # ping -> pong
                self._send_raw(data, 0xA)
                continue
            if opcode == 0xA:                       # pong
                continue
            payload += data
            if len(payload) > MAX_FRAME:
                raise ConnectionError("för stort meddelande")
            if fin:
                return payload.decode("utf-8", "replace")

    # -- OCPP -----------------------------------------------------------
    def call(self, action: str, payload: dict, timeout: float = CALL_TIMEOUT_S) -> dict | None:
        """Kommando till laddboxen. Svarsdict, eller None vid fel/timeout."""
        if not self.alive:
            return None
        uid = uuid.uuid4().hex[:16]
        event = threading.Event()
        box: dict = {}
        with self._pending_lock:
            self._pending[uid] = (event, box)
        if not self._send_json([2, uid, action, payload]):
            with self._pending_lock:
                self._pending.pop(uid, None)
            return None
        if not event.wait(timeout):
            with self._pending_lock:
                self._pending.pop(uid, None)
            print(f"⚠️ OCPP {self.station.id}: inget svar på {action} inom {timeout:.0f} s")
            return None
        return box.get("payload")

    def _touch(self):
        self.station.last_seen = time.time()
        self.registry.publish_status(self.port)

    def _trigger_fresh(self) -> None:
        for requested in ("StatusNotification", "MeterValues"):
            try:
                self.call("TriggerMessage",
                          {"requestedMessage": requested, "connectorId": 1},
                          timeout=10.0)
            except Exception:
                pass        # boxar utan TriggerMessage-stöd: tyst, aldrig krasch

    def handle(self, raw: str) -> None:
        try:
            msg = json.loads(raw)
        except (ValueError, TypeError):
            return
        if not isinstance(msg, list) or len(msg) < 3:
            return
        kind, uid = msg[0], str(msg[1])
        if kind in (3, 4):                          # svar på vårt kommando
            with self._pending_lock:
                pending = self._pending.pop(uid, None)
            if pending:
                event, box = pending
                box["payload"] = msg[2] if kind == 3 and isinstance(msg[2], dict) else None
                event.set()
            return
        if kind != 2 or len(msg) < 4:
            return
        action, payload = str(msg[2]), msg[3] if isinstance(msg[3], dict) else {}
        st = self.station
        reply = None
        if action == "BootNotification":
            st.reset_session()
            st.vendor = str(payload.get("chargePointVendor") or "")[:64]
            st.model = str(payload.get("chargePointModel") or "")[:64]
            st.serial = str(payload.get("chargePointSerialNumber") or "")[:64]
            st.firmware = str(payload.get("firmwareVersion") or "")[:64]
            print(f"🔌 OCPP: laddbox {st.id} kopplade upp sig ({st.vendor} {st.model})")
            reply = {"status": "Accepted", "currentTime": _now_iso(),
                     "interval": HEARTBEAT_INTERVAL_S}
            if st.id in self.registry.configured_ids:
                # Tillagd box: be om färsk status/mätvärden direkt, annars kan
                # status stå på None tills boxen själv skickar (och motorn
                # tror att ingen bil är inkopplad). Läsning, i egen tråd så
                # svarsläsningen inte låser sig. Otillagd box: tystnad.
                threading.Thread(target=self._trigger_fresh, daemon=True,
                                 name=f"ocpp-trigger-{st.id}").start()
        elif action == "Heartbeat":
            reply = {"currentTime": _now_iso()}
        elif action == "StatusNotification":
            try:
                connector = int(payload.get("connectorId") or 0)
            except (TypeError, ValueError):
                connector = 0
            if connector >= 1 or st.status is None:
                st.status = str(payload.get("status") or "")[:32] or st.status
                st.error_code = str(payload.get("errorCode") or "")[:32]
            reply = {}
        elif action == "Authorize":
            reply = {"idTagInfo": {"status": "Accepted"}}
        elif action == "StartTransaction":
            st.transaction_id = self.registry.next_transaction_id()
            if payload.get("meterStart") is not None:
                st.energy_wh = _num(payload.get("meterStart"))
            st.status = st.status or "Charging"
            reply = {"transactionId": st.transaction_id, "idTagInfo": {"status": "Accepted"}}
        elif action == "StopTransaction":
            if payload.get("meterStop") is not None:
                st.energy_wh = _num(payload.get("meterStop"))
            st.transaction_id = None
            st.power_w = 0.0
            reply = {"idTagInfo": {"status": "Accepted"}}
        elif action == "MeterValues":
            _apply_meter_values(st, payload)
            reply = {}
        elif action == "DataTransfer":
            reply = {"status": "Accepted"}
        elif action == "DiagnosticsStatusNotification" or action == "FirmwareStatusNotification":
            reply = {}
        if reply is None:
            self._send_json([4, uid, "NotSupported", f"{action} stöds inte", {}])
        else:
            self._send_json([3, uid, reply])
        self._touch()

    def run(self) -> None:
        st = self.station
        with st._lock:
            old = st._conn
            st._conn = self
            st.connected = True
            st.generation += 1
            st.reset_session()
        if old is not None and old is not self:
            old.close()
        self._touch()
        try:
            while self.alive:
                raw = self._read_message()
                if raw is None:
                    break
                self.handle(raw)
        except (ConnectionError, OSError):
            pass
        finally:
            self.alive = False
            with st._lock:
                if st._conn is self:
                    st._conn = None
                    st.connected = False
                    st.reset_session()
            with self._pending_lock:
                for event, _box in self._pending.values():
                    event.set()
                self._pending.clear()
            self._touch()
            try:
                self.sock.close()
            except OSError:
                pass

    def close(self) -> None:
        self.alive = False
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _apply_meter_values(st: Station, payload: dict) -> None:
    for mv in payload.get("meterValue") or []:
        if not isinstance(mv, dict):
            continue
        currents = {}
        for sv in mv.get("sampledValue") or []:
            if not isinstance(sv, dict):
                continue
            measurand = str(sv.get("measurand") or "Energy.Active.Import.Register")
            value = _num(sv.get("value"))
            if value is None:
                continue
            unit = str(sv.get("unit") or "")
            phase = str(sv.get("phase") or "")
            if measurand == "Power.Active.Import":
                st.power_w = value * 1000.0 if unit == "kW" else value
            elif measurand == "Current.Import":
                currents[phase or "L1"] = value
            elif measurand == "Energy.Active.Import.Register":
                st.energy_wh = value * 1000.0 if unit == "kWh" else value
            elif measurand == "SoC":
                st.soc = value
        if currents:
            st.current_a = max(currents.values())
            named = [p for p in currents if p.startswith("L")]
            if named:
                st.phases_seen = len(named)


# ------------------------------------------------------------------- server

class OcppServer:
    def __init__(self, port: int, registry: Registry = REGISTRY,
                 bind_retry_s: float = BIND_RETRY_S):
        self.port = port
        self.registry = registry
        self._sock = None
        self._thread = None
        self._bind_retry_s = bind_retry_s
        self.listening = False

    def _bind(self) -> bool:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("0.0.0.0", self.port))
            sock.listen(8)
        except OSError as e:
            print(f"⚠️ OCPP-servern kunde inte lyssna på port {self.port}: {e} "
                  f"— försöker igen om {self._bind_retry_s:.0f} s")
            return False
        self._sock = sock
        self.listening = True
        self._thread = threading.Thread(target=self._accept_loop, daemon=True,
                                        name="ocpp-server")
        self._thread.start()
        self.registry.publish_status(self.port)
        print(f"🔌 OCPP-server lyssnar på port {self.port} "
              f"(laddboxen pekas mot ws://<denna dator>:{self.port}/<laddboxens id>)")
        return True

    def start(self) -> bool:
        if self.port <= 0:
            print("🔌 OCPP-servern är avstängd (EW_OCPP_PORT=0)")
            return False
        if self._bind():
            return True
        # Porten kan hållas av förra containern under en uppdateringsomstart.
        # Förut gav servern upp för alltid och laddboxen kom aldrig tillbaka;
        # nu försöker den igen i bakgrunden tills porten släpps.
        def retry():
            while not self.listening:
                time.sleep(self._bind_retry_s)
                if self._bind():
                    return
        threading.Thread(target=retry, daemon=True, name="ocpp-bind-retry").start()
        return False

    def _accept_loop(self):
        while True:
            try:
                conn, _addr = self._sock.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn: socket.socket):
        try:
            conn.settimeout(30)
            request = b""
            while b"\r\n\r\n" not in request and len(request) < 16384:
                chunk = conn.recv(4096)
                if not chunk:
                    conn.close()
                    return
                request += chunk
            head = request.decode("latin-1", "replace")
            lines = head.split("\r\n")
            path = lines[0].split(" ")[1] if len(lines[0].split(" ")) > 1 else "/"
            headers = {}
            for line in lines[1:]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    headers[k.strip().lower()] = v.strip()
            station_id = unquote(urlparse(path).path.strip("/").split("/")[0])
            key = headers.get("sec-websocket-key", "")
            if not key or not _ID_OK.match(station_id or ""):
                # Logga försöket: annars syns det aldrig om boxen ens försöker
                # koppla upp sig med fel id/adress (Pavan 2026-12-19).
                print(f"⚠️ OCPP: avvisade anslutning mot {path[:80]!r} "
                      f"({'saknar websocket-nyckel' if not key else 'ogiltigt laddbox-id'})")
                conn.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")
                conn.close()
                return
            connected = sum(1 for s in self.registry.all() if s["connected"])
            station = self.registry.station(station_id)
            if not station.connected and connected >= MAX_STATIONS:
                print(f"⚠️ OCPP: avvisade {station_id}, redan {MAX_STATIONS} laddboxar uppkopplade")
                conn.sendall(b"HTTP/1.1 503 Service Unavailable\r\n\r\n")
                conn.close()
                return
            protocols = [p.strip() for p in headers.get("sec-websocket-protocol", "").split(",")]
            proto = "ocpp1.6" if "ocpp1.6" in protocols else (protocols[0] if protocols else "")
            response = (
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {_accept_key(key)}\r\n"
                + (f"Sec-WebSocket-Protocol: {proto}\r\n" if proto else "")
                + "\r\n")
            conn.sendall(response.encode())
            conn.settimeout(SILENCE_TIMEOUT_S)
            _Connection(conn, station, self.registry, self.port).run()
        except (OSError, IndexError):
            try:
                conn.close()
            except OSError:
                pass


_SERVER = None


def start_server(port: int | None = None) -> bool:
    """Starta servern en gång (motorn). False om avstängd/upptagen port."""
    global _SERVER
    if _SERVER is not None:
        return True
    _SERVER = OcppServer(port_from_env() if port is None else port)
    return _SERVER.start()
