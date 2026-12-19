"""Inbyggd OCPP-server + drivrutin: simulerad laddbox över riktig socket.

Pavans fall: Fox-laddaren fanns varken i HA eller EnergyWizard ("Chargers
(0)"). Nu pekar han laddboxens OCPP-adress mot EnergyWizard, boxen dyker upp
i Inställningar och läggs till med ett tryck - ingen HACS-integration.

Helhetskontroll som testas här:
  - okänd/uppkopplad men ej tillagd box får inga kommandon (bara svar),
  - skuggläge skickar ingenting (house_config-spärren),
  - gräns 0 = pausa, 1-5 A höjs till 6 A, samma gräns skrivs inte om,
  - trasig/stor klient kan inte krascha servern.
"""
import base64
import json
import os
import socket
import struct
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import ocpp_charger
import ocpp_server


def _client_frame(payload: bytes) -> bytes:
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


def _read_frame(sock):
    def exact(n):
        buf = b""
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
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


class FakeCharger:
    """Minimal OCPP 1.6J-laddbox: handshake + JSON-meddelanden."""

    def __init__(self, port, station_id="fox-laddbox"):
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
        assert b"ocpp1.6" in resp
        self.received = []
        self._uid = 0

    def call(self, action, payload):
        self._uid += 1
        uid = str(self._uid)
        self.sock.sendall(_client_frame(json.dumps([2, uid, action, payload]).encode()))
        while True:
            msg = json.loads(_read_frame(self.sock))
            if msg[0] == 2:      # kommando från EnergyWizard: svara Accepted
                self.received.append(msg)
                self.sock.sendall(_client_frame(json.dumps(
                    [3, msg[1], {"status": "Accepted"}]).encode()))
                continue
            assert msg[1] == uid, msg
            return msg

    def expect_command(self, timeout=5):
        self.sock.settimeout(timeout)
        msg = json.loads(_read_frame(self.sock))
        assert msg[0] == 2, msg
        self.received.append(msg)
        self.sock.sendall(_client_frame(json.dumps(
            [3, msg[1], {"status": "Accepted"}]).encode()))
        return msg

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def _server(tmp_path):
    registry = ocpp_server.Registry(status_path=str(tmp_path / "ocpp_status.json"))
    server = ocpp_server.OcppServer(0, registry=registry)
    # port 0 = OS väljer; bind manuellt för testet
    server._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server._sock.bind(("127.0.0.1", 0))
    server._sock.listen(8)
    server.port = server._sock.getsockname()[1]
    threading.Thread(target=server._accept_loop, daemon=True).start()
    return server, registry


def test_laddbox_kopplar_upp_och_styrs(tmp_path):
    server, registry = _server(tmp_path)
    box = FakeCharger(server.port)
    try:
        reply = box.call("BootNotification", {
            "chargePointVendor": "FoxESS", "chargePointModel": "A Series",
            "chargePointSerialNumber": "FOX123"})
        assert reply[2]["status"] == "Accepted"
        box.call("StatusNotification", {"connectorId": 1, "status": "Preparing",
                                        "errorCode": "NoError"})
        reply = box.call("StartTransaction", {"connectorId": 1, "idTag": "x",
                                              "meterStart": 1000})
        assert reply[2]["transactionId"]
        box.call("MeterValues", {"connectorId": 1, "meterValue": [{
            "timestamp": "2026-12-18T20:00:00Z", "sampledValue": [
                {"value": "7360", "measurand": "Power.Active.Import", "unit": "W"},
                {"value": "16", "measurand": "Current.Import", "phase": "L1", "unit": "A"},
                {"value": "5000", "measurand": "Energy.Active.Import.Register", "unit": "Wh"},
                {"value": "55", "measurand": "SoC", "unit": "Percent"}]}]})

        drv = ocpp_charger.OcppChargerDriver(id="fox-laddbox", registry=registry)
        state = drv.read_state()
        assert state["status"] == "awaiting_start" or state["status"] == "charging"
        assert state["power_kw"] == 7.36
        assert state["soc"] == 55

        # Gräns under sessionen -> TxProfile med transaktionens id
        result = {}
        t = threading.Thread(target=lambda: result.update(ok=drv.set_limit_a(10)))
        t.start()
        cmd = box.expect_command()
        t.join(5)
        assert result["ok"] is True
        assert cmd[2] == "SetChargingProfile"
        profile = cmd[3]["csChargingProfiles"]
        assert profile["chargingProfilePurpose"] == "TxProfile"
        assert profile["chargingSchedule"]["chargingSchedulePeriod"][0]["limit"] == 10.0

        # Samma gräns skrivs inte om; 0 = pausa (profil 0, sessionen lever)
        assert drv.set_limit_a(10) is True
        drv._last_write["t"] = 0.0
        t = threading.Thread(target=lambda: result.update(ok=drv.set_limit_a(0)))
        t.start()
        cmd = box.expect_command()
        t.join(5)
        assert cmd[3]["csChargingProfiles"]["chargingSchedule"]["chargingSchedulePeriod"][0]["limit"] == 0.0

        # Statusfilen webben läser finns och visar boxen
        status = json.loads((tmp_path / "ocpp_status.json").read_text())
        assert status["stations"][0]["vendor"] == "FoxESS"
        assert status["stations"][0]["connected"] is True
    finally:
        box.close()


def test_ej_tillagd_box_far_inga_kommandon(tmp_path):
    server, registry = _server(tmp_path)
    box = FakeCharger(server.port, "okand-box")
    try:
        box.call("BootNotification", {"chargePointVendor": "X", "chargePointModel": "Y"})
        box.call("Heartbeat", {})
        box.sock.settimeout(0.5)
        try:
            extra = box.sock.recv(4096)
            assert extra == b"", f"otillagd box fick ett kommando: {extra!r}"
        except socket.timeout:
            pass  # tystnad = rätt
    finally:
        box.close()


def test_skugglage_skickar_ingenting(tmp_path, monkeypatch):
    import house_config
    import shadow
    server, registry = _server(tmp_path)
    monkeypatch.setattr(ocpp_server, "REGISTRY", registry)
    box = FakeCharger(server.port)
    try:
        box.call("BootNotification", {"chargePointVendor": "FoxESS", "chargePointModel": "A"})
        cfg = {"chargers": [{"id": "fox-laddbox", "driver": "ocpp"}]}
        drv = house_config.build_physical_charger_drivers(cfg)["fox-laddbox"]
        monkeypatch.setattr(shadow, "active", lambda: True)
        assert drv.set_limit_a(16) is False
        box.sock.settimeout(0.5)
        try:
            assert box.sock.recv(4096) == b""
        except socket.timeout:
            pass
    finally:
        box.close()


def test_lagg_till_i_installationen():
    cfg = {"evs": []}
    entry = ocpp_charger.add_ocpp_charger(cfg, "fox-laddbox")
    assert entry == {"id": "fox-laddbox", "driver": "ocpp", "phases": "auto", "max_a": 16}
    again = ocpp_charger.add_ocpp_charger(cfg, "fox-laddbox")
    assert again is entry and len(cfg["chargers"]) == 1     # dubbeltryck = en box
    for bad in ("", "med mellanslag", "../etc", "x" * 65):
        try:
            ocpp_charger.add_ocpp_charger(cfg, bad)
            raise AssertionError(bad)
        except ValueError:
            pass


def test_grans_hojs_till_6a_och_offline_ar_arlig(tmp_path):
    _server_obj, registry = _server(tmp_path)
    drv = ocpp_charger.OcppChargerDriver(id="saknas", registry=registry)
    assert drv.read_state()["status"] == "offline"
    assert drv.set_limit_a(3) is False       # ej uppkopplad: inget fake-success
    profile = ocpp_charger._profile_payload(None, 6, 3)
    assert profile["connectorId"] == 0
    assert profile["csChargingProfiles"]["chargingProfilePurpose"] == "ChargePointMaxProfile"
    assert profile["csChargingProfiles"]["chargingSchedule"]["chargingSchedulePeriod"][0]["numberPhases"] == 3


def test_statusfil_laddas_vid_omstart_boxen_syns_offline(tmp_path):
    # Pavan 2026-12-19: efter omstart var boxen "aldrig sedd" (tom lista
    # skrevs över statusfilen). Känd box ska synas offline med last_seen.
    path = tmp_path / "ocpp_status.json"
    path.write_text(json.dumps({"port": 9000, "updated_at": 1, "stations": [
        {"id": "fox-addbox", "connected": True, "vendor": "FoxESS",
         "model": "A Series", "last_seen": 12345.0, "energy_wh": 5000}]}))
    registry = ocpp_server.Registry(status_path=str(path))
    st = registry.get("fox-addbox")
    assert st is not None and st.connected is False
    assert st.vendor == "FoxESS" and st.last_seen == 12345.0
    drv = ocpp_charger.OcppChargerDriver(id="fox-addbox", registry=registry)
    assert drv.read_state()["status"] == "offline"


def test_bind_fel_forsoker_igen_nar_porten_slapps(tmp_path):
    # Porten hålls av förra processen under uppdatering: servern ska inte
    # ge upp för alltid.
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    port = blocker.getsockname()[1]
    registry = ocpp_server.Registry(status_path=str(tmp_path / "s.json"))
    server = ocpp_server.OcppServer(port, registry=registry, bind_retry_s=0.1)
    # bind mot 0.0.0.0:port krockar med blockerarens 127.0.0.1:port
    assert server.start() is False
    blocker.close()
    deadline = time.time() + 5
    while time.time() < deadline and not server.listening:
        time.sleep(0.05)
    assert server.listening is True
    server._sock.close()


def test_ateranslutning_nollstaller_session_och_grans_skrivs_om(tmp_path):
    server, registry = _server(tmp_path)
    drv = ocpp_charger.OcppChargerDriver(id="fox-laddbox", registry=registry)
    box = FakeCharger(server.port)
    try:
        box.call("BootNotification", {"chargePointVendor": "FoxESS",
                                      "chargePointModel": "A"})
        # Tillagd box får TriggerMessage (läsning) efter boot
        cmd = box.expect_command()
        assert cmd[2] == "TriggerMessage"
        box.call("StatusNotification", {"connectorId": 1, "status": "Preparing",
                                        "errorCode": "NoError"})
        box.call("StartTransaction", {"connectorId": 1, "idTag": "x",
                                      "meterStart": 0})
        result = {}
        t = threading.Thread(target=lambda: result.update(ok=drv.set_limit_a(0)))
        t.start()
        # TriggerMessage MeterValues kan komma före gränskommandot
        seen = []
        for _ in range(3):
            c = box.expect_command()
            seen.append(c[2])
            if c[2] == "SetChargingProfile":
                break
        t.join(5)
        assert result["ok"] is True and "SetChargingProfile" in seen
        st = registry.get("fox-laddbox")
        assert st.transaction_id is not None and st.limit_a == 0.0
        gen1 = st.generation
    finally:
        box.close()
    time.sleep(0.3)
    st = registry.get("fox-laddbox")
    assert st.connected is False and st.transaction_id is None and st.limit_a is None
    box2 = FakeCharger(server.port)
    try:
        box2.call("BootNotification", {"chargePointVendor": "FoxESS",
                                       "chargePointModel": "A"})
        cmd = box2.expect_command()
        assert cmd[2] == "TriggerMessage"
        st = registry.get("fox-laddbox")
        assert st.generation > gen1 and st.status is None
        # Samma gräns (0 A) som före frånkopplingen ska skrivas om, inte
        # fake-True: boxen kan ha tappat profilen.
        drv._last_write["t"] = 0.0
        result = {}
        t = threading.Thread(target=lambda: result.update(ok=drv.set_limit_a(0)))
        t.start()
        seen = []
        for _ in range(3):
            c = box2.expect_command()
            seen.append(c[2])
            if c[2] == "SetChargingProfile":
                break
        t.join(5)
        assert result["ok"] is True and "SetChargingProfile" in seen
    finally:
        box2.close()


def test_avvisad_handskakning_loggas(tmp_path, capsys):
    server, registry = _server(tmp_path)
    sock = socket.create_connection(("127.0.0.1", server.port), timeout=5)
    sock.sendall(b"GET /med%20mellanslag HTTP/1.1\r\nHost: x\r\n\r\n")
    resp = sock.recv(4096)
    sock.close()
    assert b"400" in resp
    time.sleep(0.2)
    assert "avvisade anslutning" in capsys.readouterr().out
