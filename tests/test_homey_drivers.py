"""Homey-drivrutinerna (#1046 fas 1) mot en låtsad Homey: samma svarsform som
Homeys lokala API (GET /api/manager/devices/device/ -> {id: {class,
capabilitiesObj: {cap: {value, setable, min, max}}}}). Ingen riktig Homey finns
i testmiljön - det är precis varför styrningen kräver control_unverified."""
from datetime import datetime

import pytest
import requests

import house_config
from drivers import host
from drivers.homey import (HomeyBatteryDriver, HomeyCarDriver, HomeyChargerDriver,
                           HomeyClient, HomeyHeatPumpDriver, HomeySolarDriver,
                           HomeySpaDriver)

KEY = "hemlig-nyckel-123"


def _cap(value, setable=False, **extra):
    return {"value": value, "setable": setable, "getable": True, **extra}


def _devices():
    return {
        "pump": {"id": "pump", "class": "thermostat", "available": True, "capabilitiesObj": {
            "target_temperature": _cap(21.0, setable=True, min=10, max=30, step=0.5),
            "measure_temperature": _cap(20.5),
            "measure_power": _cap(1200),
        }},
        "laddbox": {"id": "laddbox", "class": "evcharger", "available": True, "capabilitiesObj": {
            "evcharger_charging": _cap(False, setable=True),
            "target_power": _cap(0, setable=True, min=0, max=22000),
            "measure_power": _cap(6900),
            "ev_charging_state": _cap("plugged_in"),
        }},
        "bil": {"id": "bil", "class": "electricvehicle", "available": True, "capabilitiesObj": {
            "measure_battery": _cap(64),
            "ev_charging_state": _cap("charging"),
        }},
        "sol": {"id": "sol", "class": "solarpanel", "available": True, "capabilitiesObj": {
            "measure_power": _cap(4200),
            "meter_power": _cap(1000.0),
            "target_power": _cap(10000, setable=True, min=0, max=10000),
        }},
        "batteri": {"id": "batteri", "class": "battery", "available": True, "capabilitiesObj": {
            "measure_battery": _cap(55),
            "measure_power": _cap(-800),
            "target_power": _cap(0, setable=True, min=-5000, max=5000),
            "target_power_mode": _cap("manual", setable=True,
                                      values=[{"id": "manual"}, {"id": "homey"}]),
        }},
        "spa": {"id": "spa", "class": "heater", "available": True, "capabilitiesObj": {
            "target_temperature": _cap(37.0, setable=True, min=26.5, max=40),
            "measure_temperature": _cap(36.5),
            "measure_power": _cap(2000),
        }},
        "las": {"id": "las", "class": "lock", "available": True, "capabilitiesObj": {
            "locked": _cap(True, setable=True),
            "measure_battery": _cap(90),
        }},
    }


class FakeResponse:
    def __init__(self, status_code=200, data=None):
        self.status_code = status_code
        self._data = data

    def json(self):
        return self._data


class FakeHomey:
    """Session-låtsas: get/put som requests, antecknar varje anrop."""

    def __init__(self, devices=None, fail=False):
        self.devices = _devices() if devices is None else devices
        self.fail = fail
        self.gets = []
        self.puts = []

    def get(self, url, headers=None, timeout=None):
        self.gets.append((url, headers))
        if self.fail:
            raise requests.ConnectionError(f"nere, headers={headers}")
        return FakeResponse(200, self.devices)

    def put(self, url, json=None, headers=None, timeout=None):
        self.puts.append((url, json, headers))
        return FakeResponse(200, {})


class FakeShadow:
    def __init__(self, active=False):
        self._active = active
        self.recorded = []

    def active(self):
        return self._active

    def record(self, what, detail=""):
        self.recorded.append((what, detail))


@pytest.fixture()
def shadow():
    fake = FakeShadow()
    host.bind(shadow=fake)
    yield fake
    host.unbind("shadow")


def _client(fake=None, **kw):
    return HomeyClient(base_url="http://192.168.1.50", api_key=KEY,
                       session=fake or FakeHomey(), **kw)


# ---- klient: miljö, nyckel, cache, allowlist --------------------------------

def test_klienten_laser_bara_miljon(monkeypatch, shadow):
    monkeypatch.setenv("HOMEY_URL", "192.168.1.50/")
    monkeypatch.setenv("HOMEY_API_KEY", KEY)
    fake = FakeHomey()
    client = HomeyClient(session=fake)
    assert client.configured
    assert client.device("pump")["class"] == "thermostat"
    url, headers = fake.gets[0]
    assert url == "http://192.168.1.50/api/manager/devices/device/"
    assert headers["Authorization"] == f"Bearer {KEY}"


def test_utan_miljo_ingen_lasning_och_inget_anrop(monkeypatch, shadow, capsys):
    monkeypatch.delenv("HOMEY_URL", raising=False)
    monkeypatch.delenv("HOMEY_API_KEY", raising=False)
    fake = FakeHomey()
    client = HomeyClient(session=fake)
    assert not client.configured
    assert client.device("pump") is None
    assert fake.gets == [] and fake.puts == []
    assert "HOMEY_URL/HOMEY_API_KEY" in capsys.readouterr().out


def test_nyckeln_loggas_aldrig(shadow, capsys):
    client = _client(FakeHomey(fail=True))
    assert client.device("pump") is None
    out = capsys.readouterr().out
    assert KEY not in out and KEY not in repr(client)


def test_enhetslistan_cachas_och_skrivning_invaliderar(shadow):
    fake = FakeHomey()
    now = [1000.0]
    client = _client(fake, clock=lambda: now[0])
    client.device("pump"); client.device("sol")
    assert len(fake.gets) == 1
    now[0] += 31
    client.device("pump")
    assert len(fake.gets) == 2
    assert client.set_capability("pump", "target_temperature", 22.0, control_unverified=True)
    client.device("pump")
    assert len(fake.gets) == 3          # färskt efter skrivning, ingen optimistisk cache


def test_allowlist_las_och_okanda_capabilities_rors_aldrig(shadow):
    fake = FakeHomey()
    client = _client(fake)
    assert client.device("las") is None                                  # låsklass blockerad
    assert not client.set_capability("las", "locked", False, control_unverified=True)
    assert not client.set_capability("pump", "locked", False, control_unverified=True)
    assert not client.set_capability("pump", "homealarm_state", "armed", control_unverified=True)
    assert not client.set_capability("pump", "garagedoor_closed", True, control_unverified=True)
    assert not client.set_capability("pump", "onoff", True, control_unverified=True)
    assert not client.set_capability("pump", "measure_temperature", 20, control_unverified=True)  # ej setable
    assert fake.puts == []


# ---- skrivgrinden: skuggläge + control_unverified ----------------------------

def test_skrivning_blockerad_utan_control_unverified(shadow, capsys):
    fake = FakeHomey()
    pump = HomeyHeatPumpDriver(device_id="pump", client=_client(fake))
    assert pump.read_sensors()["indoor_temp"] == 20.5        # läsning fungerar
    assert pump.set_room_temp(22.0) is False
    assert fake.puts == []
    assert "skickades INTE" in capsys.readouterr().out


def test_skugglage_loggar_och_skickar_inget(shadow):
    shadow._active = True
    fake = FakeHomey()
    pump = HomeyHeatPumpDriver(device_id="pump", client=_client(fake), control_unverified=True)
    assert pump.set_room_temp(22.0) is True                  # simulerat, som FTW/HeishaMon
    assert fake.puts == []
    assert shadow.recorded == [("Homey pump", "target_temperature=22.0")]


def test_skrivning_med_control_unverified(shadow):
    fake = FakeHomey()
    pump = HomeyHeatPumpDriver(device_id="pump", client=_client(fake), control_unverified=True)
    assert pump.set_room_temp(22.0) is True
    url, body, headers = fake.puts[0]
    assert url == "http://192.168.1.50/api/manager/devices/device/pump/capability/target_temperature"
    assert body == {"value": 22.0}
    assert headers["Authorization"] == f"Bearer {KEY}"


# ---- värmepump ----------------------------------------------------------------

def test_varmepump_klamp_och_arliga_false(shadow):
    fake = FakeHomey()
    pump = HomeyHeatPumpDriver(device_id="pump", client=_client(fake), control_unverified=True)
    sensors = pump.read_sensors()
    assert sensors["indoor_temp"] == 20.5 and sensors["compressor_power_kw"] == 1.2
    assert sensors["water_temp"] is None
    assert pump.read_room_target() == 21.0
    assert pump.set_room_temp(99.0) and fake.puts[-1][1] == {"value": 30.0}    # cap max
    assert pump.set_room_temp(1.0) and fake.puts[-1][1] == {"value": 10.0}     # cap min
    assert pump.set_water_stop_temp(55) is False
    assert pump.set_water_start_temp(45) is False
    assert pump.set_heating_start_temp(17) is False
    assert pump.set_operating_mode("heat") is False
    assert pump.capabilities() == frozenset()                # ingen kurva/paus att låtsas om
    assert pump.adjust_curve(1.0) is False


# ---- laddbox ------------------------------------------------------------------

def test_laddbox_watt_golv_och_stopp(shadow):
    fake = FakeHomey()
    box = HomeyChargerDriver(id="box", device_id="laddbox", phases=3,
                             client=_client(fake), control_unverified=True)
    state = box.read_state()
    assert state["status"] == "awaiting_start" and state["power_kw"] == 6.9
    assert state["current_a"] == 10.0 and state["phases"] == 3
    assert box.set_limit_a(10) is True
    assert [(u.rsplit("/", 1)[-1], b) for u, b, _h in fake.puts] == [
        ("target_power", {"value": 6900.0}),                 # 10 A x 230 x 3
        ("evcharger_charging", {"value": True}),
    ]
    fake.puts.clear()
    fake.devices["laddbox"]["capabilitiesObj"]["evcharger_charging"]["value"] = True
    assert box.set_limit_a(3) is True                        # 6 A golv
    assert fake.puts == [(fake.puts[0][0], {"value": 4140.0}, fake.puts[0][2])]
    fake.puts.clear()
    assert box.set_limit_a(0) is True                        # 0 = stopp, båda skrivs
    assert [(u.rsplit("/", 1)[-1], b) for u, b, _h in fake.puts] == [
        ("target_power", {"value": 0}), ("evcharger_charging", {"value": False})]
    assert box.supports_phase_switch is False
    box.set_phases(1)                                        # no-op, ingen capability


def test_laddbox_utan_target_power_arligt_false_men_pa_av(shadow):
    devices = _devices()
    devices["laddbox"]["capabilitiesObj"]["target_power"]["setable"] = False
    fake = FakeHomey(devices)
    box = HomeyChargerDriver(id="box", device_id="laddbox", phases=1,
                             client=_client(fake), control_unverified=True)
    assert box.has_current_limit is False
    assert box.set_limit_a(16) is False                      # gränsen kan inte sättas
    assert box.turn_on() is True
    assert box.turn_off() is True
    assert [(u.rsplit("/", 1)[-1], b) for u, b, _h in fake.puts] == [
        ("evcharger_charging", {"value": True}), ("evcharger_charging", {"value": False})]


# ---- bil ----------------------------------------------------------------------

def test_bil_soc_och_kabel(shadow):
    car = HomeyCarDriver(id="bil", battery_kwh=60, device_id="bil", client=_client())
    state = car.read_state()
    assert state["soc"] == 64.0 and state["plugged_in"] == 1.0
    assert state["charging_state"] == "charging"
    car.set_climate("heat", 21)                              # no-op, kraschar inte


# ---- sol ----------------------------------------------------------------------

def test_sol_dagens_delta_over_midnatt(shadow):
    fake = FakeHomey()
    now = [datetime(2026, 12, 18, 12, 0)]
    sol = HomeySolarDriver(device_id="sol", max_export_w=10000,
                           client=_client(fake, cache_ttl_s=0), control_unverified=True,
                           now_fn=lambda: now[0])
    assert sol.read_production() == {"pv_power_w": 4200.0, "today_kwh": 0.0, "status": "online"}
    fake.devices["sol"]["capabilitiesObj"]["meter_power"]["value"] = 1012.5
    assert sol.read_production()["today_kwh"] == 12.5
    now[0] = datetime(2026, 12, 19, 8, 0)                    # ny dag: baslinje = gårdagens sista
    fake.devices["sol"]["capabilitiesObj"]["meter_power"]["value"] = 1015.0
    assert sol.read_production()["today_kwh"] == 2.5


def test_sol_strypning_bara_setable_overifierad_och_kand_max(shadow):
    fake = FakeHomey()
    sol = HomeySolarDriver(device_id="sol", max_export_w=10000,
                           client=_client(fake), control_unverified=True)
    assert sol.supports_curtailment() is True
    assert sol.set_export_limit_pct(50) is True
    assert fake.puts[-1][1] == {"value": 5000.0}
    assert sol.get_export_limit_pct() == 100.0               # enheten rapporterar fortfarande 10000 W

    utan_flagga = HomeySolarDriver(device_id="sol", max_export_w=10000, client=_client(FakeHomey()))
    assert utan_flagga.supports_curtailment() is False
    assert utan_flagga.set_export_limit_pct(50) is False

    devices = _devices()
    devices["sol"]["capabilitiesObj"]["target_power"]["setable"] = False
    ej_skrivbar = HomeySolarDriver(device_id="sol", max_export_w=10000,
                                   client=_client(FakeHomey(devices)), control_unverified=True)
    assert ej_skrivbar.supports_curtailment() is False

    utan_max = HomeySolarDriver(device_id="sol", client=_client(FakeHomey()), control_unverified=True)
    assert utan_max.supports_curtailment() is False          # procent utan märkeffekt gissas aldrig


# ---- batteri ------------------------------------------------------------------

def test_batteri_avsikter_tecken_och_auto(shadow):
    fake = FakeHomey()
    bat = HomeyBatteryDriver(device_id="batteri", capacity_kwh=10, max_power_w=5000,
                             client=_client(fake), control_unverified=True)
    state = bat.read_state()
    assert state["soc_pct"] == 55.0 and state["power_w"] == -800.0 and state["mode"] == "manual"
    assert bat.supported_intents() == {"auto", "charge", "discharge", "hold", "idle"}
    assert bat.apply_intent("charge", 3000) and fake.puts[-1][1] == {"value": 3000.0}
    assert bat.apply_intent("discharge", 2000) and fake.puts[-1][1] == {"value": -2000.0}
    assert bat.apply_intent("hold") and fake.puts[-1][1] == {"value": 0.0}
    assert bat.apply_intent("auto") and fake.puts[-1][1] == {"value": "homey"}   # släpper till Homey
    assert bat.set_mode("Self-use") is False


def test_batteri_power_invert_vander_bade_lasning_och_skrivning(shadow):
    fake = FakeHomey()
    bat = HomeyBatteryDriver(device_id="batteri", capacity_kwh=10, power_invert=True,
                             client=_client(fake), control_unverified=True)
    assert bat.read_state()["power_w"] == 800.0              # enheten visar + vid urladdning
    assert bat.apply_intent("charge", 3000) and fake.puts[-1][1] == {"value": -3000.0}
    assert bat.apply_intent("discharge", 3000) and fake.puts[-1][1] == {"value": 3000.0}


def test_batteri_utan_flagga_eller_autolage_arligt(shadow):
    bat = HomeyBatteryDriver(device_id="batteri", capacity_kwh=10, client=_client(FakeHomey()))
    assert bat.supports_control() is False
    assert bat.supported_intents() == set()
    assert bat.apply_intent("charge", 1000) is False
    assert bat.read_state()["soc_pct"] == 55.0               # läsning fungerar ändå

    devices = _devices()
    del devices["batteri"]["capabilitiesObj"]["target_power_mode"]
    fake = FakeHomey(devices)
    bat2 = HomeyBatteryDriver(device_id="batteri", capacity_kwh=10,
                              client=_client(fake), control_unverified=True)
    assert "auto" not in bat2.supported_intents()            # 0 W är hold, aldrig låtsad auto
    assert bat2.apply_intent("auto") is False
    assert fake.puts == []


# ---- spa ----------------------------------------------------------------------

def test_spa_klamp_40_och_under_min_skickas_inget(shadow):
    fake = FakeHomey()
    spa = HomeySpaDriver(device_id="spa", client=_client(fake), control_unverified=True)
    assert spa.read_state()["current_temp"] == 36.5
    assert spa.read_power_w() == 2000.0
    assert spa.set_target_temp(45.0) is True
    assert fake.puts[-1][1] == {"value": 40.0}               # aldrig över 40
    fake.puts.clear()
    assert spa.set_target_temp(10.0) is False                # vintermål under min: värm INTE till min
    assert fake.puts == []
    assert spa.set_economy(True) is False
    assert spa.set_plug_power(True) is False
    assert spa.read_activities() == {}


# ---- house_config: registries/builders/solar_can_limit_export -----------------

def test_house_config_registrerar_homey_overallt(shadow):
    cfg = {
        "evs": [{"id": "bil", "driver": "homey", "device_id": "bil", "battery_kwh": 60,
                 "charger": {"id": "box", "driver": "homey", "device_id": "laddbox", "phases": 1}}],
        "heat_pump": {"enabled": True, "driver": "homey", "device_id": "pump"},
        "solar": {"enabled": True, "driver": "homey", "device_id": "sol", "nominal_w": 10000},
        "spa": {"enabled": True, "driver": "homey", "device_id": "spa"},
        "battery": {"enabled": True, "driver": "homey", "device_id": "batteri",
                    "capacity_kwh": 10, "control": "samarbete", "control_unverified": True},
    }
    car = house_config.build_car_drivers(cfg)[0]
    assert isinstance(car, HomeyCarDriver) and car.device_id == "bil"
    charger = house_config.build_charger_drivers(cfg)["bil"]
    assert isinstance(charger, HomeyChargerDriver) and charger.device_id == "laddbox"
    assert isinstance(house_config.build_heat_pump_driver(cfg), HomeyHeatPumpDriver)
    assert isinstance(house_config.build_solar_driver(cfg), HomeySolarDriver)
    assert isinstance(house_config.build_spa_driver(cfg), HomeySpaDriver)
    battery = house_config.build_battery_driver(cfg)
    assert isinstance(battery, HomeyBatteryDriver)
    assert battery.supported_intents() == set()              # samarbete = läs bara, flaggan räcker inte


def test_solar_can_limit_export_homey(shadow):
    base = {"enabled": True, "driver": "homey", "device_id": "sol",
            "nominal_w": 10000, "control_unverified": True}
    assert house_config.solar_can_limit_export({"solar": base}) is True
    for missing in ("device_id", "nominal_w", "control_unverified"):
        sol = {k: v for k, v in base.items() if k != missing}
        assert house_config.solar_can_limit_export({"solar": sol}) is False, missing
    assert house_config.solar_can_limit_export(
        {"solar": {**base, "nominal_w": None, "max_export_w": 8000}}) is True


def test_varmepump_exponerar_rumsborvarde_i_read_sensors():
    pump = HomeyHeatPumpDriver(device_id="pump", client=_client(FakeHomey()))
    assert pump.read_sensors()["room_temp_setpoint"] == 21.0
    assert pump.WATER_STOP_SUPPORTED is False and pump.WATER_START_SUPPORTED is False
