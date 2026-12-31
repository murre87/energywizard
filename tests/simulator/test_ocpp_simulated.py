"""OCPP-laddboxen i Sourcefuls enhetssimulator mot vår egen OCPP-server.

Simulatorn (srcfl/device-simulator, MIT, Copyright (c) 2026 Sourceful Labs
AB) kör en simulerad laddbox som kopplar upp sig som klient mot
EnergyWizards ocpp_server - samma väg som en riktig box. Testet sätter en
strömgräns genom vår drivrutin och kontrollerar att boxens mätvärden
(fasströmmar, effekt, antal faser) faktiskt följer, och att paus (0 A)
stoppar laddningen. Körs i GitHub Actions (.github/workflows/simulator.yml)
där EW_DEVSIM_BIN pekar på den byggda simulatorbinären; annars hoppas det
över. Vår egen minimala OCPP-box i fake_devices.py täcker samma drivrutin i
vanlig CI (test_own_drivers_simulated.py).
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "smartbox"))

DEVSIM = os.environ.get("EW_DEVSIM_BIN", "")
pytestmark = pytest.mark.skipif(not (DEVSIM and os.path.exists(DEVSIM)),
                                reason="EW_DEVSIM_BIN saknas - körs i simulator.yml")


def _wait(predicate, timeout=60, what=""):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(0.5)
    raise AssertionError(f"timeout väntar på {what}; sista värdet {last!r}")


def test_simulerad_ocpp_box_foljer_grans_och_paus(tmp_path):
    import ocpp_charger
    import ocpp_server
    import shadow
    shadow_active = shadow.active
    shadow.active = lambda: False
    registry = ocpp_server.Registry(status_path=str(tmp_path / "ocpp.json"))
    server = ocpp_server.OcppServer(0, registry=registry)
    server._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server._sock.bind(("127.0.0.1", 0))
    server._sock.listen(8)
    server.port = server._sock.getsockname()[1]
    threading.Thread(target=server._accept_loop, daemon=True).start()

    spec = {
        "name": "ew-ocpp", "duration_s": 0,
        "site": {"fuse_a": 25, "house_w": [300, 300, 300]},
        "devices": [{
            "id": "garage", "driver": "ocpp",
            "ocpp_url": f"ws://127.0.0.1:{server.port}/sim-ocpp",
            "max_kw": 11.04, "phase_switch": False, "command_response_s": 0,
            "startup_delay_s": 0, "car_max_a": 16, "car_phases": 3,
            "plugged": True,
            "ocpp_config": {"MeterValueSampleInterval": "2"},
        }],
    }
    spec_path = tmp_path / "house.json"
    spec_path.write_text(json.dumps(spec))
    proc = subprocess.Popen(
        [DEVSIM, "run", "-spec", str(spec_path), "-port-base", "19800",
         "-out", str(tmp_path / "out")],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        station = _wait(lambda: next((s for s in
                                      (registry.get(x["id"]) for x in registry.all())
                                      if s is not None and s.connected), None),
                        what="simulatorboxen kopplar upp")
        drv = ocpp_charger.OcppChargerDriver(id=station.id, registry=registry)
        # Boxen laddar (bil inkopplad, ingen gräns ännu) eller väntar på start:
        # sätt 10 A och kräv att mätvärdena visar ~10 A på tre faser.
        _wait(lambda: drv.set_limit_a(10) or None, timeout=30,
              what="SetChargingProfile 10 A accepteras")
        state = _wait(lambda: (s if (s := drv.read_state()).get("power_kw")
                               and 5.5 < s["power_kw"] < 8.0 else None),
                      timeout=90, what="laddning ~10 A x 3 faser i mätvärdena")
        assert state["phases"] == 3, state
        assert registry.get(station.id).current_a == pytest.approx(10, abs=2.5)
        # Paus: 0 A ska stoppa effekten, sessionen lever kvar.
        drv._last_write["t"] = 0.0
        assert drv.set_limit_a(0) is True
        _wait(lambda: (drv.read_state().get("power_kw") or 0) < 0.5 or None,
              timeout=90, what="paus 0 A stoppar laddningen")
    finally:
        shadow.active = shadow_active
        proc.terminate()
        try:
            out, _ = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, _ = proc.communicate(timeout=10)
        print(out[-3000:])
