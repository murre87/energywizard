"""Ferroamp Lua: RMS-fasström tecknas med faseffekten (l*_w).

Båda drivrutinerna replayas genom lua_host/lupa med in-memory MQTT resp.
mockad Modbus - ingen enhet kontaktas. Osignerad RMS gjorde att en
exporterande fas såg ut som import för säkringsskyddet. Saknas faseffekten
är riktningen okänd och l*_a utelämnas helt, aldrig 0. En saknad fas i
MQTT-payloaden är nil (phase_val), aldrig 0.
"""
import json
import struct
from pathlib import Path

import pytest

pytest.importorskip("lupa")
from lua_host import LuaDriver, FTW_DIR  # noqa: E402


# ---------- MQTT (ferroamp.lua) ----------

def _mqtt_driver(monkeypatch):
    monkeypatch.setattr(LuaDriver, "_mqtt_subscribe", lambda *args: True)
    monkeypatch.setattr(LuaDriver, "_mqtt_publish", lambda *args: False)
    driver = LuaDriver(str(Path(FTW_DIR) / "ferroamp.lua"), log=lambda *args: None)
    driver.L.globals().host.millis = lambda: 10000
    driver.L.globals().host.unix_ms = lambda: 1010000
    return driver


def _ehub(driver, data):
    driver._mqtt_buf.append({"topic": "extapi/data/ehub",
                             "payload": json.dumps(data), "received_at": 1001})
    return driver.poll()[0]["meter"]


def test_mqtt_rms_tecknas_med_faseffekt(monkeypatch):
    driver = _mqtt_driver(monkeypatch)
    assert driver.L.globals().DRIVER.version == "2.3.1"
    meter = _ehub(driver, {
        "pext": {"val": {"L1": 2300, "L2": -4600, "L3": 0}},
        "iext": {"val": {"L1": 10, "L2": 20, "L3": 5}},
        "ul": {"val": {"L1": 230, "L2": 231}},          # L3 saknas
    })
    assert (meter["l1_a"], meter["l2_a"], meter["l3_a"]) == (10, -20, 5)  # 0 W: beloppet
    assert "l3_v" not in meter                          # saknad fas = nil, aldrig 0


def test_mqtt_utan_faseffekt_utelamnas_strommen(monkeypatch):
    driver = _mqtt_driver(monkeypatch)
    meter = _ehub(driver, {
        "pext": {"val": {"L1": 2300, "L2": -4600}},     # L3 saknas
        "iext": {"val": {"L1": 10, "L2": 20, "L3": 5}},
    })
    assert meter["l1_a"] == 10 and meter["l2_a"] == -20
    assert "l3_w" not in meter and "l3_a" not in meter  # okänd riktning, aldrig 0


# ---------- Modbus (ferroamp_modbus.lua) ----------

def _f32_regs(values):
    """Float32 word-swapped (low word first), 4 regs per value (2 unused)."""
    regs = []
    for v in values:
        hi, lo = struct.unpack(">HH", struct.pack(">f", v))
        regs += [lo, hi, 0, 0]
    return regs[:10]


def _modbus_driver(monkeypatch, blocks):
    asked = []

    def fake(self, addr, count, kind="holding"):
        asked.append(int(addr))
        regs = blocks.get(int(addr))
        if regs is None:
            return None, "modbus fel"
        return self.L.table_from(regs[:count])

    monkeypatch.setattr(LuaDriver, "_modbus_read", fake)
    monkeypatch.setattr("lua_host.time.sleep", lambda *_a, **_k: None)
    driver = LuaDriver(str(Path(FTW_DIR) / "ferroamp_modbus.lua"),
                       host="192.0.2.1", port=502, log=lambda *_: None)
    return driver, asked


def _blocks(active=(10.0, -20.0, 0.0)):
    return {
        2016: _f32_regs([50.0])[:2],                    # Hz
        2032: _f32_regs([230.0, 230.0, 230.0]),         # L1/L2/L3 V
        3100: _f32_regs([-2.3])[:2],                    # grid kW (export netto)
        3112: _f32_regs(list(active)),                  # aktiv ström, tecknad
        3136: _f32_regs([10.0, 20.0, 5.0]),             # RMS-ström, osignerad
        3064: [0] * 8,                                  # energi export/import
    }


def test_modbus_rms_tecknas_med_faseffekt(monkeypatch):
    driver, asked = _modbus_driver(monkeypatch, _blocks())
    assert driver.L.globals().DRIVER.version == "2.2.6"
    meter = driver.poll()[0]["meter"]
    assert 3136 in asked and 3112 in asked              # RMS- resp. aktivregister
    assert meter["l1_w"] == pytest.approx(2300)
    assert meter["l2_w"] == pytest.approx(-4600)
    assert (meter["l1_a"], meter["l2_a"], meter["l3_a"]) == (10, -20, 5)  # 0 W: beloppet


def test_modbus_utan_aktiv_strom_utelamnas_rms(monkeypatch):
    blocks = _blocks()
    del blocks[3112]                                    # aktiv ström svarar inte
    driver, _asked = _modbus_driver(monkeypatch, blocks)
    meter = driver.poll()[0]["meter"]
    assert meter["w"] == pytest.approx(-2300)           # mätaren lever ändå
    for phase in ("l1", "l2", "l3"):
        assert f"{phase}_w" not in meter
        assert f"{phase}_a" not in meter                # okänd riktning, aldrig 0


def test_modbus_nan_fas_utelamnar_bara_den_fasens_strom(monkeypatch):
    driver, _asked = _modbus_driver(monkeypatch, _blocks(active=(10.0, float("nan"), 0.0)))
    meter = driver.poll()[0]["meter"]
    assert meter["l1_a"] == 10 and meter["l3_a"] == 5
    assert "l2_w" not in meter and "l2_a" not in meter
