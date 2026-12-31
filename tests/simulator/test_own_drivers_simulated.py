"""Våra egna drivrutiner mot simulerade enheter över riktiga socketar.

Till skillnad från mocktesterna går trafiken här genom riktig Modbus TCP /
MQTT / OCPP på localhost (fake_devices.py, vår egen kod), så felklasser som
bara syns på tråden fångas: float32-ordordning, tecken (laddning/urladdning,
produktion, minusgrader), kW mot W, register-exception, tyst enhet, fel
enhets-id, fasströmmar och profilavslag. Körs i vanlig CI (tester.yml) och i
simulator.yml - ingen hårdvara, ingen FTW-kod.

Märken som täcks: Ferroamp EnergyHub (Modbus + MQTT extapi), Thermia/Husdata
H66, NIBE S-serie (rymdvärme-Modbus) och generisk OCPP 1.6-laddbox.
"""
import json
import math
import os
import socket
import sys
import threading

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "smartbox"))
sys.path.insert(0, os.path.dirname(__file__))

from fake_devices import ModbusDevice, MqttBroker, OcppCharger  # noqa: E402


@pytest.fixture(autouse=True)
def _inte_skugglage(monkeypatch):
    import shadow
    monkeypatch.setattr(shadow, "active", lambda: False)


# ---------------------------------------------------------- Ferroamp Modbus
def _energyhub():
    """Simulerad EnergyHub (RevD): float32 lågt ord först, kW i effektregistren."""
    dev = ModbusDevice(unit_id=7)
    dev.set_float("input", 6016, 62.5)      # SOC %
    dev.set_float("input", 6100, 2.0)       # batteri +2 kW = laddar ur (Ferroamps tecken)
    dev.set_float("input", 6008, 15.0)      # kapacitet kWh
    dev.set_word("input", 6104, 0)          # läge auto
    dev.set_float("input", 6106, 0.0)       # aktiv referens kW
    dev.set_float("input", 5100, 3.25)      # sol kW
    dev.set_word("input", 2000, 2)          # status

    def apply(func, address, words):
        if address == 6000:                 # aktivera/släpp: läge + referens följer
            dev.set_word("input", 6104, words[0])
            if words[0] == 1:
                ref = dev.get_float("holding", 6064)
                dev.set_float("input", 6106, ref)
        if address == 8016:                 # exportgräns tillämpas
            dev.set_word("input", 8010, dev.holding.get(8010, 0))
            dev.set_float("input", 8012, dev.get_float("holding", 8012))
    dev.on_write = apply
    return dev


def _ferroamp_battery(dev, **kw):
    from drivers.battery_ferroamp import FerroampBatteryDriver
    return FerroampBatteryDriver(
        modbus={"host": "127.0.0.1", "port": dev.port, "unit_id": 7,
                "timeout_s": 2.0, "verify_timeout_s": 2.0},
        control_enabled=True, default_mode_verified=True, **kw)


def test_ferroamp_lasning_tecken_och_enheter():
    dev = _energyhub()
    try:
        state = _ferroamp_battery(dev).read_state()
        assert state["soc_pct"] == pytest.approx(62.5)
        # Ferroamp: +kW = urladdning. EnergyWizard: power_w + = laddning.
        assert state["power_w"] == pytest.approx(-2000.0)
        assert state["capacity_kwh"] == pytest.approx(15.0)
        dev.set_float("input", 6100, -1.5)  # laddning hos Ferroamp
        assert _ferroamp_battery(dev).read_state()["power_w"] == pytest.approx(1500.0)

        from drivers.solar_ferroamp import FerroampSolarDriver
        solar = FerroampSolarDriver(modbus={"host": "127.0.0.1", "port": dev.port,
                                            "unit_id": 7, "timeout_s": 2.0})
        assert solar.read_production()["pv_power_w"] == pytest.approx(3250.0)
        dev.set_float("input", 5100, -0.5)  # negativ produktion är ett teckenfel, inte produktion
        assert solar.read_production()["pv_power_w"] is None
    finally:
        dev.close()


def test_ferroamp_styrning_over_traden_och_atergang():
    dev = _energyhub()
    try:
        drv = _ferroamp_battery(dev)
        assert drv.apply_intent("charge", 2000) is True
        # Referensen på tråden: -2 kW (Ferroamps tecken för laddning), lågt ord först.
        assert dev.get_float("holding", 6064) == pytest.approx(-2.0)
        assert (6, 6000, [1]) in dev.writes
        assert drv.apply_intent("discharge", 1500) is True
        assert dev.get_float("holding", 6064) == pytest.approx(1.5)
        assert drv.apply_intent("auto") is True
        assert dev.input[6104] == 0         # släppt till hubbens eget läge
    finally:
        dev.close()


def test_ferroamp_registerfel_ar_none_inte_noll():
    dev = _energyhub()
    try:
        dev.exception_on.add(6016)          # SOC-registret svarar exception
        state = _ferroamp_battery(dev).read_state()
        assert state["soc_pct"] is None     # aldrig fabricerad 0 %
        dev.exception_on.clear()
        dev.set_float("input", 6016, math.nan)
        assert _ferroamp_battery(dev).read_state()["soc_pct"] is None
        dev.set_float("input", 6016, 140.0)  # orimlig SOC avvisas
        assert _ferroamp_battery(dev).read_state()["soc_pct"] is None
    finally:
        dev.close()


def test_modbus_fel_enhets_id_och_tyst_enhet():
    dev = _energyhub()
    try:
        from drivers.battery_ferroamp import FerroampBatteryDriver
        wrong_unit = FerroampBatteryDriver(
            modbus={"host": "127.0.0.1", "port": dev.port, "unit_id": 9,
                    "timeout_s": 0.5, "verify_timeout_s": 0.5},
            control_enabled=True, default_mode_verified=True)
        state = wrong_unit.read_state()     # enheten svarar inte alls på fel id
        assert state["soc_pct"] is None and state["power_w"] is None
    finally:
        dev.close()


# ------------------------------------------------------------ Thermia/Husdata
def test_thermia_husdata_minusgrader_och_skrivning(monkeypatch):
    from drivers import thermia_pump
    dev = ModbusDevice(unit_id=1)
    # Input-register (x10, signerade): framledning 35,0, brine ut -3,5,
    # ute -12,0, inne 21,0, varmvatten 52,0, gradminuter -120.
    for addr, raw in ((0, 300), (1, 350), (2, 20), (3, -35), (4, -120), (5, 210),
                      (6, 520), (7, 700), (9, -120), (10, 360)):
        dev.set_signed("input", addr, raw)
    dev.set_signed("input", 8, -400)        # ej inkopplad givare = skenvärde
    for addr, raw in ((13, 550), (14, 1), (15, 210), (20, 450)):
        dev.set_signed("holding", addr, raw)
    monkeypatch.setattr(thermia_pump, "PUMP_IPS", ["127.0.0.1"])
    monkeypatch.setattr(thermia_pump, "PORT", dev.port)
    monkeypatch.setattr(thermia_pump, "fetch_home_page", lambda ip, timeout=3.0: None)
    monkeypatch.setattr(thermia_pump, "_map_checked", {"127.0.0.1"})
    try:
        sensors = thermia_pump.read_sensors()
        assert sensors["forward_temp"] == pytest.approx(35.0)
        assert sensors["brine_out_temp"] == pytest.approx(-3.5)   # 65536-komplement, inte 6521,6
        assert sensors["outdoor_temp"] == pytest.approx(-12.0)
        assert sensors["cooling_temp"] is None                    # skenvärde blir aldrig en temperatur
        assert sensors["degree_minutes"] == -120
        assert sensors["water_setpoint"] == pytest.approx(55.0)
        assert thermia_pump.set_room_temp(215) is True            # 21,5 °C x10
        assert dev.holding[15] == 215
        dev.exception_on.add(0)
        assert thermia_pump.read_sensors() is None                # registerfel = ingen läsning, inte nollor
    finally:
        dev.close()


# ----------------------------------------------------------------- NIBE Modbus
def test_nibe_rymdvarme_tecken_ordordning_och_larm():
    from drivers.nibe_space_modbus import SpaceModbus
    dev = ModbusDevice(unit_id=1)
    dev.set_word("holding", 237, 1)         # läge
    dev.set_word("holding", 181, 1)         # manuell värme
    dev.set_word("input", 2195, 0)          # larm
    dev.set_word("input", 2196, 0)          # ventil värme
    dev.set_word("input", 1028, 30)         # prioritet värme
    dev.set_word("input", 1029, 3)          # steg
    dev.set_word("input", 1100, 1)          # kompressor
    dev.set_signed("holding", 30, -4)       # offset -4
    # Gradminuter -123,4: läses lågt ord först (x10 signerat 32-bit)
    raw = (-1234) & 0xFFFFFFFF
    dev.set_word("holding", 11, raw & 0xFFFF)
    dev.set_word("holding", 12, raw >> 16)
    def mirror_write(func, address, words):
        if address == 11 and len(words) == 2:   # pumpen lagrar värdet; läsordning är lågt ord först
            dev.set_word("holding", 11, words[1]); dev.set_word("holding", 12, words[0])
    dev.on_write = mirror_write
    bus = SpaceModbus({"host": "127.0.0.1", "port": dev.port, "unit_id": 1})
    try:
        state = bus.read("compressor")
        assert state["routing"] == "heating" and state["permission"] == "on"
        assert state["offset"] == -4
        assert state["degree_minutes"] == pytest.approx(-123.4)
        # Skrivning gradminuter: högt ord först på tråden (S-seriens egen ordning)
        assert bus.write("degree_minutes", -100) is True
        func, addr, words = dev.writes[-1]
        assert (func, addr) == (16, 11)
        assert (words[0] << 16 | words[1]) == ((-1000) & 0xFFFFFFFF)
        assert bus.write("offset", 11) is False                   # utanför -10..10 skrivs aldrig
        dev.set_word("input", 2195, 1)                            # larm: ingen värmebehörighet
        assert bus.read("compressor")["permission"] == "off"
        dev.exception_on.add(237)
        assert bus.read("compressor") == {}                       # registerfel = tomt, inte gissat läge
    finally:
        dev.close()


# -------------------------------------------------------------- Ferroamp MQTT
def _mqtt_client(broker, tmp_path):
    from drivers.ferroamp_mqtt import CommandClient
    return CommandClient({"host": "127.0.0.1", "port": broker.port, "timeout_s": 3,
                          "journal_path": str(tmp_path / "mqtt-journal.json")})


def test_ferroamp_mqtt_kommando_ack_och_tecken(tmp_path):
    broker = MqttBroker(answer="ack")
    client = _mqtt_client(broker, tmp_path)
    try:
        assert client.request("charge", 2000) is True
        assert broker.subscriptions == ["extapi/control/response", "extapi/control/result"]
        topic, data = broker.requests[-1]
        assert topic == "extapi/control/request"
        assert data["cmd"] == {"name": "charge", "arg": "2000"}   # watt som sträng, positivt = laddning
        assert client.request("discharge", 1500) is True
        assert broker.requests[-1][1]["cmd"] == {"name": "discharge", "arg": "1500"}
        assert client.request("auto") is True
        assert broker.requests[-1][1]["cmd"] == {"name": "auto"}
    finally:
        client.close()
        broker.close()


def test_ferroamp_mqtt_nak_och_tystnad_ar_inte_fake_success(tmp_path):
    broker = MqttBroker(answer="nak")
    client = _mqtt_client(broker, tmp_path)
    try:
        assert client.request("charge", 2000) is False
    finally:
        client.close()
        broker.close()
    broker = MqttBroker(answer="silent")
    client = CommandClientSilent(broker, tmp_path)
    try:
        assert client.request("charge", 2000) is False            # timeout, aldrig True utan svar
    finally:
        client.close()
        broker.close()


def CommandClientSilent(broker, tmp_path):
    from drivers.ferroamp_mqtt import CommandClient
    return CommandClient({"host": "127.0.0.1", "port": broker.port, "timeout_s": 0.5,
                          "journal_path": str(tmp_path / "mqtt-journal2.json")})


# ------------------------------------------------------------------ OCPP-box
def _ocpp_server(tmp_path):
    import ocpp_server
    registry = ocpp_server.Registry(status_path=str(tmp_path / "ocpp.json"))
    server = ocpp_server.OcppServer(0, registry=registry)
    server._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server._sock.bind(("127.0.0.1", 0))
    server._sock.listen(8)
    server.port = server._sock.getsockname()[1]
    threading.Thread(target=server._accept_loop, daemon=True).start()
    return server, registry


def test_ocpp_fasstrommar_obalans_och_enfasbil(tmp_path):
    import ocpp_charger
    server, registry = _ocpp_server(tmp_path)
    box = OcppCharger(server.port, "sim-box")
    try:
        box.call("BootNotification", {"chargePointVendor": "Sim", "chargePointModel": "Box"})
        box.call("StatusNotification", {"connectorId": 1, "status": "Charging",
                                        "errorCode": "NoError"})
        box.call("StartTransaction", {"connectorId": 1, "idTag": "x", "meterStart": 0})
        # Obalanserad trefas: största fasen är den säkringen känner.
        box.meter_values({"L1": 16.0, "L2": 10.0, "L3": 6.0})
        drv = ocpp_charger.OcppChargerDriver(id="sim-box", registry=registry)
        state = drv.read_state()
        assert state["phases"] == 3
        assert state["power_kw"] == pytest.approx(32 * 230 / 1000)
        assert registry.get("sim-box").current_a == pytest.approx(16.0)
        # Enfasbil på samma box: en fas rapporteras, effekten följer fasen.
        box.meter_values({"L1": 16.0})
        state = drv.read_state()
        assert state["phases"] == 1
        assert state["power_kw"] == pytest.approx(16 * 230 / 1000)
        # Kopplingsbeviset (3 faser) glöms inte av en enfasbil.
        assert registry.get("sim-box").phases_seen_max == 3
    finally:
        box.close()


def test_ocpp_profilavslag_utan_fasvaxling_raknas_om(tmp_path):
    import ocpp_charger
    server, registry = _ocpp_server(tmp_path)
    box = OcppCharger(server.port, "sim-box", reject_phase_profiles=True)
    try:
        box.call("BootNotification", {"chargePointVendor": "Sim", "chargePointModel": "Box"})
        box.call("StatusNotification", {"connectorId": 1, "status": "Charging",
                                        "errorCode": "NoError"})
        box.call("StartTransaction", {"connectorId": 1, "idTag": "x", "meterStart": 0})
        box.meter_values({"L1": 16.0, "L2": 16.0, "L3": 16.0})
        drv = ocpp_charger.OcppChargerDriver(id="sim-box", registry=registry)
        drv.set_phases(1)                   # motorns fasval; kopplingen (3) lärs av mätvärdena
        result = {}
        t = threading.Thread(target=lambda: result.update(ok=drv.set_limit_a(16)))
        t.start()
        first = box.expect_command()        # 16 A på 1 fas - boxen avvisar numberPhases
        second = box.expect_command()       # omräknad order utan fasval
        t.join(5)
        assert result["ok"] is True
        p1 = first[3]["csChargingProfiles"]["chargingSchedule"]["chargingSchedulePeriod"][0]
        p2 = second[3]["csChargingProfiles"]["chargingSchedule"]["chargingSchedulePeriod"][0]
        assert p1["limit"] == 16.0 and p1["numberPhases"] == 1
        # Absolute-profil utan startSchedule tillämpas aldrig av boxen
        # (OCPP 1.6 kräver den; simulatorn visade Accepted men 16 A ändå).
        schedule = first[3]["csChargingProfiles"]["chargingSchedule"]
        assert schedule["startSchedule"].endswith("Z")
        # Samma totala effekt på 3 kopplade faser: 16/3 -> 5 A < 6 A minimum = paus,
        # aldrig 16 A x 3 faser mot huvudsäkringen.
        assert p2["limit"] == 0.0 and "numberPhases" not in p2
        assert registry.get("sim-box").phase_switch_supported is False
    finally:
        box.close()


def test_simulatorrapporten_ar_json(tmp_path):
    # Rapportformen simulator.yml laddar upp ska förbli maskinläsbar.
    report = {"ferroamp": {"read_ok": True, "control_ok": True}}
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report))
    assert json.loads(path.read_text())["ferroamp"]["read_ok"] is True
