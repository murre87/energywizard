"""driver: ftw - Sourcefuls FTW-drivrutiner som batteri och solceller (drivers/ftw_device.py)."""
import json
import time
from unittest.mock import patch

import pytest

pytest.importorskip("lupa")
import house_config  # noqa: E402
from drivers import ftw_device  # noqa: E402


class _FakeLua:
    """Ersätter LuaDriver: rapporterar som en hybridväxelriktare (FTW:s tecken)."""
    def __init__(self, *a, **k):
        self.allow_write = k.get("allow_write", False)
        self.cmds = []
        self.emit_at = {}
        self.info = {}
        g = type("G", (), {"driver_default_mode": staticmethod(lambda: True)})()
        self.L = type("L", (), {"globals": lambda s: g})()

    def poll(self):
        emits = {"battery": {"w": -1500.0, "soc": 62.0}, "pv": {"w": -3200.0}, "meter": {"w": 400.0}}
        self.emit_at = {k: time.time() for k in emits}
        return emits, 5000

    def command(self, action, power_w=0, cmd=None):
        self.cmds.append((action, power_w))
        return True


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    monkeypatch.setattr("lua_host.LuaDriver", _FakeLua)
    ftw_device._instances.clear()
    monkeypatch.setattr(ftw_device.os.path, "exists", lambda p: True)
    yield


def _wait(dev):
    for _ in range(50):
        if dev.fresh():
            return
        time.sleep(0.02)


def test_battery_och_sol_las_och_delar_enhet():
    cfg = {"battery": {"enabled": True, "driver": "ftw", "ftw": {"driver": "sungrow", "host": "192.0.2.5"}, "capacity_kwh": 10},
           "solar": {"enabled": True, "driver": "ftw", "ftw": {"driver": "sungrow", "host": "192.0.2.5"}}}
    bat, sol = house_config.build_battery_driver(cfg), house_config.build_solar_driver(cfg)
    _wait(bat._dev)
    assert bat._dev is sol._dev                                   # samma växelriktare, en drivrutin
    assert bat.read_state()["soc_pct"] == 62.0 and bat.read_state()["power_w"] == -1500.0   # + = laddar
    assert sol.read_production()["pv_power_w"] == 3200.0          # FTW negativt = produktion
    assert not bat.supports_control() and bat.supported_intents() == set()


def test_styrning_bara_nar_den_uttryckligen_slagits_pa():
    cfg = {"battery": {"enabled": True, "driver": "ftw", "control": "styr", "ftw": {"driver": "sungrow", "host": "192.0.2.6"}}}
    bat = house_config.build_battery_driver(cfg)
    assert not bat.supports_control() and bat.apply_intent("charge", 2000) is False     # inte verifierad
    cfg["battery"]["control_unverified"] = True
    cfg["battery"]["ftw"]["host"] = "192.0.2.7"
    bat = house_config.build_battery_driver(cfg)
    assert bat.supports_control()
    assert bat.apply_intent("discharge", 1800) and bat._dev.drv.cmds[-1] == ("battery", -1800.0)
    assert bat.apply_intent("charge", 2500) and bat._dev.drv.cmds[-1] == ("battery", 2500.0)
    assert bat.refresh() and bat._dev.drv.cmds[-1] == ("battery", 2500.0)              # vakthunden: skickas om
    assert bat.apply_intent("auto")


def test_okand_drivrutin_ger_tydligt_fel(monkeypatch):
    monkeypatch.setattr(ftw_device.os.path, "exists", lambda p: False)
    with pytest.raises(ValueError):
        ftw_device.device({"driver": "finnsinte", "host": "192.0.2.8"})


def test_alla_medfoljande_drivrutiner_finns():
    names = ftw_device.available()
    assert len(names) >= 90 and {"sungrow", "huawei", "pixii", "solax", "victron", "sigenergy", "goodwe"} <= set(names)


def test_guiden_skriver_ftw_och_den_gar_att_lasa():
    import importlib.util, os, sys, tempfile
    from pathlib import Path
    import yaml
    root = Path(__file__).resolve().parent.parent
    cwd = os.getcwd()
    os.chdir(root / "webdashboard")
    try:
        mod = sys.modules.get("webdashboard_app")
        if mod is None:
            spec = importlib.util.spec_from_file_location("webdashboard_app", root / "webdashboard" / "app.py")
            mod = importlib.util.module_from_spec(spec)
            sys.modules["webdashboard_app"] = mod
            spec.loader.exec_module(mod)
        text = mod._build_house_config_yaml({"ftw": {"driver": "pixii", "host": "192.0.2.9", "port": 502, "unit_id": 1,
                                                     "battery": True, "solar": True}})
    finally:
        os.chdir(cwd)
    d = yaml.safe_load(text)
    assert d["battery"]["driver"] == "ftw" and d["battery"]["ftw"]["driver"] == "pixii" and d["battery"]["control"] == "samarbete"
    assert d["solar"]["driver"] == "ftw" and d["solar"]["ftw"]["host"] == "192.0.2.9"
    with tempfile.NamedTemporaryFile("w", suffix=".yaml") as f:
        f.write(text); f.flush()
        cfg = house_config.load_house_config(f.name)
    assert house_config.build_battery_driver(cfg).__class__.__name__ == "FtwBatteryDriver"


def test_motorns_image_far_med_ftw_drivrutinerna():
    """Motorns Dockerfile kopierade bara *.py och drivers/ - ftw_drivers/ saknades i produktion (2026-11-06)."""
    from pathlib import Path
    df = (Path(__file__).resolve().parent.parent / "smartbox" / "Dockerfile").read_text()
    assert "COPY ftw_drivers/" in df and "COPY i18n/" in df


def test_status_visar_enhet_som_inte_svarar(monkeypatch):
    """#184-#186: en FTW-växelriktare som inte svarar gav tomma flikar utan förklaring - status() ger Översikt felet."""
    from drivers import ftw_device
    class D:                       # en enhet som aldrig fått svar
        name, host, port, emits, error, ok_at = "fronius", "192.168.1.50", 80, {}, "ConnectionError: refused", None
        emit_at = {}
        def fresh(self, kind=None, max_age=120):
            return False
    monkeypatch.setattr(ftw_device, "_instances", {("fronius", "192.168.1.50", 80, 1): D()})
    st = ftw_device.status()
    assert st == [{"driver": "fronius", "host": "192.168.1.50", "port": 80, "ok": False,
                   "error": "ConnectionError: refused", "calibrating": False, "has": []}]


def test_batteridrivrutinen_vidarebefordrar_tillganglig_effekt(monkeypatch):
    """FTW-drivrutiner som skickar available_charge_W/available_discharge_W: värdena ska nå battery_follow."""
    from drivers import ftw_device
    drv = ftw_device.FtwBatteryDriver.__new__(ftw_device.FtwBatteryDriver)
    drv.capacity_kwh = 10.0
    drv._name = "x"
    class Dev:
        emits = {"battery": {"soc": 0.5, "w": 0, "available_charge_W": 0, "available_discharge_W": 1200}}
        def fresh(self, kind=None): return True
    drv._dev = Dev()
    st = drv.read_state()
    assert st["available_charge_w"] == 0 and st["available_discharge_w"] == 1200
    Dev.emits = {"battery": {"soc": 0.5, "w": 0}}
    st = drv.read_state()
    assert st["available_charge_w"] is None and st["available_discharge_w"] is None


def test_pixii_kalibrering_syns_och_sparrar_dispatch():
    cfg = {"battery": {"enabled": True, "driver": "ftw", "control": "styr",
                       "control_unverified": True,
                       "ftw": {"driver": "pixii", "host": "192.0.2.20"}}}
    bat = house_config.build_battery_driver(cfg)
    _wait(bat._dev)
    bat._dev.drv.info = {"calibrating": True}
    assert bat.read_state()["calibrating"] is True
    # Inga kommandon under kalibrering — ärligt nej, inget skickat.
    assert bat.apply_intent("charge", 2000) is False
    assert bat.apply_intent("discharge", 2000) is False
    assert bat._dev.drv.cmds == []
    # Auto (släpp styrningen) är alltid tillåtet.
    assert bat.apply_intent("auto") is True
    st = ftw_device.status()
    assert st and st[0]["calibrating"] is True and st[0]["ok"] is True
    # Kalibreringen klar: styrningen återgår av sig själv.
    bat._dev.drv.info = {"calibrating": False}
    assert bat.read_state()["calibrating"] is False
    assert bat.apply_intent("charge", 2000) is True


# --- Användargränser injiceras i ftw.config (Deye/Ferroamp) ----------------

def _capture_ftw_builds(monkeypatch):
    """Fånga ftw-dicten som config-bygget skickar till drivrutinerna."""
    import ew_settings
    monkeypatch.setattr(ew_settings, "load", lambda: {})
    captured = {}

    class _Capture:
        def __init__(self, ftw, **kwargs):
            captured.setdefault(type(self).__name__, []).append(ftw)

    monkeypatch.setattr(ftw_device, "FtwBatteryDriver", type("Battery", (_Capture,), {}))
    monkeypatch.setattr(ftw_device, "FtwSolarDriver", type("Solar", (_Capture,), {}))
    return captured


def _ftw_cfg(driver, ftw_config=None, **battery):
    bat = {"enabled": True, "driver": "ftw", "control": "styr", "capacity_kwh": 10,
           "reserve_soc": 10, "discharge_buffer_soc": 2,
           "normal_max_soc": 90, "max_soc": 100,
           "ftw": {"driver": driver, "host": "192.0.2.30"}}
    if ftw_config is not None:
        bat["ftw"]["config"] = ftw_config
    bat.update(battery)
    return {"battery": bat}


def test_deye_far_anvandargranser_med_underhallstak_som_soc_max(monkeypatch):
    captured = _capture_ftw_builds(monkeypatch)
    cfg = _ftw_cfg("deye")
    house_config.build_battery_driver(cfg)
    config = captured["Battery"][0]["config"]
    # soc_max = underhållstaket max_soc (100), inte vardagstaket 90:
    # balansering/full laddning ska nå 100, vardagen stoppas av beslutet.
    assert config == {"soc_max": 100.0, "soc_min": 12.0}
    assert "config" not in cfg["battery"]["ftw"]     # originalet muteras inte


def test_ferroamp_far_anvandargranser_och_golvet_sanks_inte_under_015(monkeypatch):
    captured = _capture_ftw_builds(monkeypatch)
    # Reserv 10 + buffert 2 = golv 12 % -> injicerat golv stannar på 0,15.
    house_config.build_battery_driver(_ftw_cfg("ferroamp"))
    assert captured["Battery"][0]["config"] == {
        "charge_ceil_soc": 0.90, "discharge_floor_soc": 0.15}
    # Högre användargolv (20 + 2) injiceras som det är.
    house_config.build_battery_driver(_ftw_cfg("ferroamp", reserve_soc=20))
    assert captured["Battery"][1]["config"]["discharge_floor_soc"] == 0.22


def test_explicit_ftw_config_vinner_over_injicering(monkeypatch):
    captured = _capture_ftw_builds(monkeypatch)
    house_config.build_battery_driver(
        _ftw_cfg("deye", {"soc_max": 80, "soc_min": 25}))
    assert captured["Battery"][0]["config"] == {"soc_max": 80, "soc_min": 25}
    house_config.build_battery_driver(
        _ftw_cfg("ferroamp", {"charge_ceil_soc": 0.8, "discharge_floor_soc": 0.1}))
    assert captured["Battery"][1]["config"] == {
        "charge_ceil_soc": 0.8, "discharge_floor_soc": 0.1}


def test_delad_enhet_far_granserna_redan_via_solgrenen(monkeypatch):
    # main.py bygger soldrivrutinen först och enheten cachas utan config i
    # nyckeln - gränserna måste följa med redan i solbygget.
    captured = _capture_ftw_builds(monkeypatch)
    cfg = _ftw_cfg("deye")
    cfg["solar"] = {"enabled": True, "driver": "ftw",
                    "ftw": {"driver": "deye", "host": "192.0.2.30",
                            "config": {"nominal_w": 10000}}}
    house_config.build_solar_driver(cfg)
    assert captured["Solar"][0]["config"] == {
        "nominal_w": 10000, "soc_max": 100.0, "soc_min": 12.0}


def test_andra_ftw_drivrutiner_lamnas_ororda(monkeypatch):
    captured = _capture_ftw_builds(monkeypatch)
    house_config.build_battery_driver(_ftw_cfg("sungrow"))
    assert "config" not in captured["Battery"][0]
