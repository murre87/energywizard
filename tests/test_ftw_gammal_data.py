"""FTW-emits åldras per DER-typ (lua_host.emit_at + ftw_device.fresh(kind)).

En drivrutin som slutar emitta en typ (backoff, tyst enhet) men vars
poll() ändå lyckas får inte hålla gamla värden färska: batteri och sol
åldras var för sig och räknas som saknad data (None) efter 120 s.
"""
import threading
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("lupa")
from drivers import ftw_device  # noqa: E402
from lua_host import LuaDriver  # noqa: E402


def test_emit_at_per_typ_och_poll_utan_emit_fornyar_inte(tmp_path):
    lua = tmp_path / "alder.lua"
    lua.write_text("""
PROTOCOL = "test"
local n = 0
function driver_poll()
    n = n + 1
    if n == 1 then
        host.emit("battery", { w = 100, soc = 0.5 })
        host.emit("pv", { w = -200 })
    elseif n == 2 then
        host.emit("pv", { w = -300 })
    end
    return 1000
end
""", encoding="utf-8")
    d = LuaDriver(str(lua), log=lambda *_: None)
    em, nxt = d.poll()                      # poll() är fortfarande en 2-tupel
    assert nxt == 1000 and em["battery"]["soc"] == 0.5 and em["pv"]["w"] == -200
    battery_at = d.emit_at["battery"]
    assert d.emit_at["pv"] >= battery_at

    em, _ = d.poll()                        # bara pv emittas det här varvet
    assert em["pv"]["w"] == -300
    assert d.emit_at["battery"] == battery_at   # batteriet förnyades inte
    assert d.emit_at["pv"] >= battery_at

    em, _ = d.poll()                        # poll helt utan emit
    assert d.emit_at["battery"] == battery_at


def _wrappers(emits, emit_at):
    dev = ftw_device.FtwDevice.__new__(ftw_device.FtwDevice)
    dev.name, dev.emits, dev.emit_at = "test", emits, emit_at
    dev.ok_at, dev.error = time.time(), None
    dev.drv = SimpleNamespace(info={})
    bat = ftw_device.FtwBatteryDriver.__new__(ftw_device.FtwBatteryDriver)
    bat.capacity_kwh, bat._name, bat._dev = 10.0, "test", dev
    sol = ftw_device.FtwSolarDriver.__new__(ftw_device.FtwSolarDriver)
    sol._name, sol._dev = "test", dev
    return dev, bat, sol


def test_read_state_och_read_production_none_per_typ():
    now = time.time()
    emits = {"battery": {"w": -1500.0, "soc": 62.0}, "pv": {"w": -3200.0}}

    # Batteriets emit är för gammal, solens är färsk.
    dev, bat, sol = _wrappers(emits, {"battery": now - 121, "pv": now})
    assert dev.fresh("pv") and not dev.fresh("battery") and dev.fresh()
    st = bat.read_state()
    assert st["soc_pct"] is None and st["power_w"] is None
    assert sol.read_production()["pv_power_w"] == 3200.0

    # Och tvärtom: solens emit för gammal, batteriets färsk.
    dev, bat, sol = _wrappers(emits, {"battery": now, "pv": now - 121})
    assert bat.read_state()["soc_pct"] == 62.0
    assert sol.read_production()["pv_power_w"] is None

    # Ingen emit alls (eller båda gamla): ingenting är färskt, trots att
    # senaste poll lyckades (ok_at är ny).
    dev, bat, sol = _wrappers(emits, {})
    assert not dev.fresh() and not dev.fresh("battery") and not dev.fresh(120)
    assert bat.read_state()["soc_pct"] is None
    assert sol.read_production()["pv_power_w"] is None


def test_lyckad_poll_utan_ny_emit_haller_inte_gamla_varden_farska():
    """Regressionen: _loop satte ok_at vid varje lyckad poll, så en tyst
    drivrutin såg färsk ut för evigt med gamla värden."""
    old = time.time() - 1000
    dev = ftw_device.FtwDevice.__new__(ftw_device.FtwDevice)
    dev.name, dev.emits, dev.emit_at = "test", {}, {}
    dev.ok_at, dev.error, dev._stop = None, None, False
    dev._cmd_lock = threading.Lock()
    dev.drv = SimpleNamespace(
        info={}, emit_at={"battery": old},
        poll=lambda: ({"battery": {"w": -1500.0, "soc": 62.0}}, 1000))
    t = threading.Thread(target=dev._loop, daemon=True)
    t.start()
    try:
        for _ in range(100):
            if dev.ok_at is not None:
                break
            time.sleep(0.02)
        assert dev.ok_at is not None            # pollen lyckades nyss ...
        assert not dev.fresh("battery")         # ... men emit är gammal
        bat = ftw_device.FtwBatteryDriver.__new__(ftw_device.FtwBatteryDriver)
        bat.capacity_kwh, bat._name, bat._dev = 10.0, "test", dev
        assert bat.read_state()["soc_pct"] is None
    finally:
        dev._stop = True
        t.join(timeout=5)
