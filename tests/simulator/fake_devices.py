"""EnergyWizards egna enhetssimulatorer för drivrutinstest utan hårdvara.

Ingen FTW-kod: minimala protokollservrar skrivna för testerna här, så att våra
egna Python-drivrutiner kan provas över riktiga socketar i vanlig CI:

- ``ModbusDevice``: Modbus TCP (MBAP) med holding-/inputregister, FC3/4/6/16,
  felinjektion (exception-svar, tystnad, fel enhets-id) och skrivlogg. Register
  sätts som råa ord, signerade heltal eller float32 i valfri ordordning - det
  är så tecken- och registerfel (lågt ord först vs högt, kW vs W, minusgrader
  som 65536-komplement) fångas.
- ``MqttBroker``: minimal MQTT 3.1.1-broker (CONNECT/SUBSCRIBE/PUBLISH QoS 0-1/
  PING) med en simulerad Ferroamp extapi-sida som svarar ack+result med samma
  transId, eller nak när testet ber om det.
- ``OcppCharger``: minimal OCPP 1.6J-laddbox som kopplar upp mot vår
  ocpp_server, svarar på kommandon och skickar MeterValues med fasströmmar.

FTW:s egen simulator (srcfl/device-simulator, MIT, Sourceful Labs AB) används
separat i GitHub Actions för FTW:s Lua-drivrutiner och OCPP-laddboxen - se
README.md i den här mappen.
"""
import base64
import json
import socket
import struct
import threading


# --------------------------------------------------------------------- Modbus
class ModbusDevice:
    """En simulerad Modbus TCP-enhet. Registerbanker: dict adress -> 16-bitars ord."""

    def __init__(self, unit_id=1):
        self.unit_id = unit_id
        self.holding = {}
        self.input = {}
        self.writes = []            # [(funktion, adress, [ord...])]
        self.reads = []             # [(funktion, adress, antal)]
        self.exception_on = set()   # adresser som svarar med Modbus-exception 0x02
        self.silent = False         # True: tar emot men svarar aldrig (timeout-felklass)
        self.on_write = None        # callable(funktion, adress, ord) efter skrivning
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(8)
        self.port = self._sock.getsockname()[1]
        self._closed = False
        threading.Thread(target=self._accept, daemon=True).start()

    # -- registerhjälpare -------------------------------------------------
    def set_word(self, bank, address, value):
        getattr(self, bank)[address] = value & 0xFFFF

    def set_signed(self, bank, address, value):
        self.set_word(bank, address, value)

    def set_float(self, bank, address, value, low_first=True):
        high, low = struct.unpack(">HH", struct.pack(">f", value))
        words = [low, high] if low_first else [high, low]
        for i, w in enumerate(words):
            self.set_word(bank, address + i, w)

    def get_float(self, bank, address, low_first=True):
        regs = getattr(self, bank)
        a, b = regs.get(address, 0), regs.get(address + 1, 0)
        high, low = (b, a) if low_first else (a, b)
        return struct.unpack(">f", struct.pack(">HH", high, low))[0]

    def close(self):
        self._closed = True
        try:
            self._sock.close()
        except OSError:
            pass

    # -- server ------------------------------------------------------------
    def _accept(self):
        while not self._closed:
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    @staticmethod
    def _exact(conn, n):
        buf = b""
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                raise ConnectionError
            buf += chunk
        return buf

    def _serve(self, conn):
        try:
            while True:
                head = self._exact(conn, 7)                 # MBAP: transaktion, protokoll, längd, unit
                tid, _proto, length, unit = struct.unpack(">HHHB", head)
                pdu = self._exact(conn, length - 1)
                if self.silent:
                    continue
                reply = self._handle(unit, pdu)
                if reply is None:                           # fel enhets-id: riktig enhet svarar inte alls
                    continue
                conn.sendall(struct.pack(">HHHB", tid, 0, len(reply) + 1, unit) + reply)
        except (ConnectionError, OSError):
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _handle(self, unit, pdu):
        if unit != self.unit_id or not pdu:
            return None
        func = pdu[0]
        if func in (3, 4) and len(pdu) >= 5:
            address, count = struct.unpack(">HH", pdu[1:5])
            self.reads.append((func, address, count))
            if address in self.exception_on:
                return bytes([func | 0x80, 0x02])           # illegal data address
            bank = self.holding if func == 3 else self.input
            words = [bank.get(address + i, 0) for i in range(count)]
            return bytes([func, count * 2]) + b"".join(struct.pack(">H", w) for w in words)
        if func == 6 and len(pdu) >= 5:
            address, value = struct.unpack(">HH", pdu[1:5])
            if address in self.exception_on:
                return bytes([func | 0x80, 0x02])
            self.holding[address] = value
            self.writes.append((func, address, [value]))
            if self.on_write:
                self.on_write(func, address, [value])
            return pdu[:5]
        if func == 16 and len(pdu) >= 6:
            address, count = struct.unpack(">HH", pdu[1:5])
            if address in self.exception_on:
                return bytes([func | 0x80, 0x02])
            words = [struct.unpack(">H", pdu[6 + 2 * i:8 + 2 * i])[0] for i in range(count)]
            for i, w in enumerate(words):
                self.holding[address + i] = w
            self.writes.append((func, address, words))
            if self.on_write:
                self.on_write(func, address, words)
            return bytes([func]) + struct.pack(">HH", address, count)
        return bytes([func | 0x80, 0x01])                   # illegal function


# ----------------------------------------------------------------------- MQTT
def _mqtt_packet(ptype, payload):
    out = bytes([ptype])
    n = len(payload)
    while True:
        b = n % 128
        n //= 128
        if n:
            out += bytes([b | 0x80])
        else:
            out += bytes([b])
            break
    return out + payload


def _mqtt_str(s):
    b = s.encode()
    return struct.pack(">H", len(b)) + b


class MqttBroker:
    """Minimal MQTT 3.1.1-broker + simulerad Ferroamp extapi.

    ``answer``: "ack" (response+result ack med samma transId), "nak" eller
    "silent" (inget svar - drivrutinen ska inte rapportera fake-success).
    ``requests`` samlar (topic, payload-dict) som drivrutinen publicerat.
    """

    def __init__(self, answer="ack"):
        self.answer = answer
        self.requests = []
        self.subscriptions = []
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(4)
        self.port = self._sock.getsockname()[1]
        self._closed = False
        threading.Thread(target=self._accept, daemon=True).start()

    def close(self):
        self._closed = True
        try:
            self._sock.close()
        except OSError:
            pass

    def _accept(self):
        while not self._closed:
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    @staticmethod
    def _read_packet(conn):
        first = conn.recv(1)
        if not first:
            raise ConnectionError
        mult, length = 1, 0
        while True:
            b = conn.recv(1)
            if not b:
                raise ConnectionError
            length += (b[0] & 0x7F) * mult
            mult *= 128
            if not b[0] & 0x80:
                break
        payload = b""
        while len(payload) < length:
            chunk = conn.recv(length - len(payload))
            if not chunk:
                raise ConnectionError
            payload += chunk
        return first[0], payload

    def _serve(self, conn):
        subs = []
        try:
            while True:
                ptype, payload = self._read_packet(conn)
                kind = ptype & 0xF0
                if kind == 0x10:                            # CONNECT
                    conn.sendall(_mqtt_packet(0x20, b"\x00\x00"))
                elif kind == 0x80:                          # SUBSCRIBE
                    mid = payload[:2]
                    rest, granted = payload[2:], []
                    while rest:
                        tlen = struct.unpack(">H", rest[:2])[0]
                        topic = rest[2:2 + tlen].decode()
                        subs.append(topic)
                        self.subscriptions.append(topic)
                        granted.append(0)
                        rest = rest[2 + tlen + 1:]
                    conn.sendall(_mqtt_packet(0x90, mid + bytes(granted)))
                elif kind == 0x30:                          # PUBLISH
                    qos = (ptype >> 1) & 0x3
                    tlen = struct.unpack(">H", payload[:2])[0]
                    topic = payload[2:2 + tlen].decode()
                    rest = payload[2 + tlen:]
                    if qos:
                        conn.sendall(_mqtt_packet(0x40, rest[:2]))   # PUBACK
                        rest = rest[2:]
                    try:
                        data = json.loads(rest)
                    except ValueError:
                        data = {}
                    self.requests.append((topic, data))
                    if topic == "extapi/control/request" and self.answer != "silent":
                        status = "ack" if self.answer == "ack" else "nak"
                        for resp_topic in ("extapi/control/response", "extapi/control/result"):
                            if resp_topic in subs:
                                body = json.dumps({"transId": data.get("transId"),
                                                   "status": status}).encode()
                                conn.sendall(_mqtt_packet(0x30, _mqtt_str(resp_topic) + body))
                elif kind == 0xC0:                          # PINGREQ
                    conn.sendall(_mqtt_packet(0xD0, b""))
                elif kind == 0xE0:                          # DISCONNECT
                    return
        except (ConnectionError, OSError):
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass


# ----------------------------------------------------------------------- OCPP
def _ws_frame(payload: bytes) -> bytes:
    mask = b"\x01\x02\x03\x04"
    head = bytearray([0x81])
    n = len(payload)
    if n < 126:
        head.append(0x80 | n)
    elif n < 65536:
        head.append(0x80 | 126)
        head += struct.pack(">H", n)
    else:
        head.append(0x80 | 127)
        head += struct.pack(">Q", n)
    return bytes(head) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload))


class OcppCharger:
    """Minimal OCPP 1.6J-laddbox mot vår ocpp_server.

    ``reject_phase_profiles``: avvisar SetChargingProfile med numberPhases
    (box som inte kan växla fas) så drivrutins omräkning kan provas.
    """

    def __init__(self, port, station_id="sim-box", reject_phase_profiles=False,
                 config_keys=None):
        self.reject_phase_profiles = reject_phase_profiles
        self.config_keys = config_keys or []
        self.received = []
        self._uid = 0
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        key = base64.b64encode(b"0123456789abcdef").decode()
        self.sock.sendall((
            f"GET /{station_id} HTTP/1.1\r\nHost: localhost\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Protocol: ocpp1.6\r\n\r\n").encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            resp += self.sock.recv(4096)
        assert b"101" in resp.split(b"\r\n")[0], resp

    def _read_frame(self):
        def exact(n):
            buf = b""
            while len(buf) < n:
                chunk = self.sock.recv(n - len(buf))
                assert chunk, "servern stängde"
                buf += chunk
            return buf
        head = exact(2)
        length = head[1] & 0x7F
        if length == 126:
            length = struct.unpack(">H", exact(2))[0]
        elif length == 127:
            length = struct.unpack(">Q", exact(8))[0]
        return exact(length) if length else b""

    def _answer(self, msg):
        self.received.append(msg)
        reply = {"status": "Accepted"}
        if msg[2] == "GetConfiguration":
            reply = {"configurationKey": self.config_keys}
        elif msg[2] == "SetChargingProfile" and self.reject_phase_profiles:
            period = (msg[3]["csChargingProfiles"]["chargingSchedule"]
                      ["chargingSchedulePeriod"][0])
            if period.get("numberPhases") is not None:
                reply = {"status": "Rejected"}
        self.sock.sendall(_ws_frame(json.dumps([3, msg[1], reply]).encode()))

    def call(self, action, payload):
        self._uid += 1
        uid = str(self._uid)
        self.sock.sendall(_ws_frame(json.dumps([2, uid, action, payload]).encode()))
        while True:
            msg = json.loads(self._read_frame())
            if msg[0] == 2:
                self._answer(msg)
                continue
            assert msg[1] == uid, msg
            return msg

    def expect_command(self, timeout=5):
        """Nästa styrkommando; GetConfiguration/TriggerMessage besvaras tyst."""
        while True:
            self.sock.settimeout(timeout)
            msg = json.loads(self._read_frame())
            assert msg[0] == 2, msg
            self._answer(msg)
            if msg[2] not in ("GetConfiguration", "TriggerMessage"):
                return msg

    def meter_values(self, currents, power_w=None):
        """MeterValues med fasströmmar {\"L1\": A, ...}; effekt räknas 230 V/fas om ej given."""
        sampled = [{"value": str(a), "measurand": "Current.Import",
                    "phase": phase, "unit": "A"} for phase, a in currents.items()]
        watts = power_w if power_w is not None else sum(currents.values()) * 230.0
        sampled.append({"value": str(watts), "measurand": "Power.Active.Import",
                        "unit": "W"})
        return self.call("MeterValues", {"connectorId": 1, "meterValue": [
            {"timestamp": "2026-12-31T12:00:00Z", "sampledValue": sampled}]})

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass
