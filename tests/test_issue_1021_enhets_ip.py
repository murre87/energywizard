"""#1021: en enhet som bytt IP hittas på MAC, serienummer eller Husdata-signatur.

Adressen byts först när ägaren trycker. Flera träffar gissas inte.
PUMP_IP i miljön lämnas orörd.
"""
from pathlib import Path

import device_follow as df

ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
APP_PY = (ROOT / "webdashboard/app.py").read_text(encoding="utf-8")

HUSDATA = {
    "heat_pump": {
        "enabled": True, "driver": "thermia_husdata",
        "connection": {"modbus_host": "192.168.1.240", "modbus_port": 502,
                       "mac": "aa:bb:cc:dd:ee:01"},
    }
}


def test_husets_egna_adresser_samlas_och_xxx_raknas_inte():
    cfg = {
        **HUSDATA,
        "battery": {"enabled": True, "modbus": {"host": "192.168.1.50", "port": 502}},
        "solar": {"enabled": True, "ftw": {"host": "192.168.1.60"}},
        "sensors": {"indoor": [{"label": "Vardagsrum", "esphome_ip": "192.168.1.70"}]},
        "heat_pump_skip": True,
    }
    ids = [e["id"] for e in df.endpoints(cfg, env={}, mqtt={"host": "192.168.1.10", "port": 1883})]
    assert ids == ["heat_pump", "battery_modbus", "solar_ftw", "mqtt", "esphome:0"]
    empty = df.endpoints({"heat_pump": {"enabled": True, "driver": "thermia_husdata",
                                        "connection": {"modbus_host": "192.168.1.XXX"}}},
                         env={}, mqtt={})
    assert empty == []


def test_pump_ip_i_miljon_vinner_och_marks_som_miljo():
    rows = df.endpoints(HUSDATA, env={"PUMP_IP": "192.168.1.10"}, mqtt={})
    assert rows[0]["host"] == "192.168.1.10" and rows[0]["managed_env"] is True


def test_tyst_adress_syns_och_levande_gor_det_inte():
    def probe(host, port, timeout=0.4):
        return host == "192.168.1.50"
    out = df.status({**HUSDATA, "battery": {"modbus": {"host": "192.168.1.50"}}},
                    env={}, mqtt={}, probe=probe)
    assert [r["id"] for r in out["silent"]] == ["heat_pump"]
    assert any(r["id"] == "battery_modbus" and r["alive"] for r in out["devices"])


def test_mac_i_arp_hittar_nya_adressen():
    hit, how = df.match_found(
        {"host": "192.168.1.240", "mac": "aa:bb:cc:dd:ee:01", "role": "heat_pump"},
        [], {"aa:bb:cc:dd:ee:01": "192.168.1.227"})
    assert how == "mac" and hit["ip"] == "192.168.1.227"


def test_samma_serienummer_vinner_over_oppen_port():
    hit, how = df.match_found(
        {"host": "192.168.1.10", "serial": "H66-99", "role": "heat_pump"},
        [{"ip": "192.168.1.11", "serial": "H66-99"},
         {"ip": "192.168.1.12", "port_open": True}],
        {})
    assert how == "serial" and hit["ip"] == "192.168.1.11"


def test_flera_husdata_gissas_inte():
    hit, how = df.match_found(
        {"host": "192.168.1.240", "role": "heat_pump"},
        [{"ip": "192.168.1.227", "signature": "husdata", "role": "heat_pump"},
         {"ip": "192.168.1.228", "signature": "husdata", "role": "heat_pump"}],
        {})
    assert hit is None and how == "ambiguous"


def test_ensam_husdata_signatur_foreslas():
    hit, how = df.match_found(
        {"host": "192.168.1.240", "role": "heat_pump"},
        [{"ip": "192.168.1.227", "signature": "husdata", "role": "heat_pump"}],
        {})
    assert how == "signature" and hit["ip"] == "192.168.1.227"


def test_sokning_byter_inte_levande_adress_och_foljer_mac():
    endpoint = df.endpoints(HUSDATA, env={}, mqtt={})[0]

    def dead(host, port, timeout=0.4):
        return host == "192.168.1.227"

    found = df.search(endpoint, probe=dead,
                      arp_reader=lambda: {"aa:bb:cc:dd:ee:01": "192.168.1.227"},
                      husdata_scan=lambda subnet: [])
    assert found["found"]["ip"] == "192.168.1.227" and found["reason"] == "mac"

    alive = df.search(endpoint, probe=lambda host, port, timeout=0.4: True,
                      arp_reader=lambda: {}, husdata_scan=lambda subnet: [])
    assert alive["found"] is None and alive["reason"] == "alive"


def test_miljostyrd_pump_soks_inte():
    endpoint = df.endpoints(HUSDATA, env={"PUMP_IP": "192.168.1.240"}, mqtt={})[0]
    out = df.search(endpoint, probe=lambda *a, **k: False)
    assert out["reason"] == "env" and out["found"] is None


def test_byte_skriver_ratt_falt_och_sparar_mac():
    cfg, msg = df.apply_config(HUSDATA, "heat_pump", "192.168.1.227",
                               mac="AA-BB-CC-DD-EE-01")
    conn = cfg["heat_pump"]["connection"]
    assert conn["modbus_host"] == "192.168.1.227"
    assert conn["mac"] == "aa:bb:cc:dd:ee:01"
    assert "192.168.1.227" in msg
    try:
        df.apply_config(HUSDATA, "heat_pump", "8.8.8.8")
        assert False, "publik adress ska nekas"
    except ValueError as exc:
        assert str(exc) == "invalid_ip"


def test_nibe_och_givare_byter_sina_egna_falt():
    nibe = {"heat_pump": {"enabled": True, "driver": "nibe_local",
                          "connection": {"host": "192.168.1.20", "port": 8443}}}
    cfg, _ = df.apply_config(nibe, "heat_pump", "192.168.1.21")
    assert cfg["heat_pump"]["connection"]["host"] == "192.168.1.21"
    sensors = {"sensors": {"indoor": [{"esphome_ip": "192.168.1.70"}]}}
    cfg, _ = df.apply_config(sensors, "esphome:0", "192.168.1.71")
    assert cfg["sensors"]["indoor"][0]["esphome_ip"] == "192.168.1.71"


def test_arp_laser_bara_riktiga_rader(tmp_path):
    path = tmp_path / "arp"
    path.write_text(
        "IP address HW type Flags HW address Mask Device\n"
        "192.168.1.227 0x1 0x2 aa:bb:cc:dd:ee:01 * eth0\n"
        "192.168.1.9 0x1 0x0 00:00:00:00:00:00 * eth0\n",
        encoding="ascii")
    assert df.read_arp(str(path)) == {"aa:bb:cc:dd:ee:01": "192.168.1.227"}


def test_ui_och_api_finns_och_kraver_agarens_tryck():
    assert "/api/device-follow" in APP_PY
    assert "api/device-follow/search" in APP_JS
    assert "api/device-follow/apply" in APP_JS
    assert "deviceFollowCard" in APP_JS
    assert "deviceslot" in APP_JS
    assert "Bara ägaren" in APP_PY
