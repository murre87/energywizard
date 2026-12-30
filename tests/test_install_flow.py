"""Enkel installation: HA-adress som http/https, omstart när house_config.yaml ändras, och
entitetsväljarens "Spara och starta" (bara när install.sh gjort filen skrivbar, bara ägaren)."""
import asyncio
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))

import config_watch  # noqa: E402
import homeassistant  # noqa: E402


@pytest.mark.parametrize("given,expected", [
    ("192.168.1.10", "http://192.168.1.10:8123"),
    ("homeassistant.local:8124/", "http://homeassistant.local:8124"),
    ("http://10.0.0.2:8123/api", "http://10.0.0.2:8123"),
    ("https://ha.example.se", "https://ha.example.se"),        # bakom proxy på 443: rörs inte
    ("https://ha.example.se:8123/", "https://ha.example.se:8123"),
    ("https://192.168.1.10", "https://192.168.1.10:8123"),    # HA direkt på LAN: 8123, inte 443
    ("http://192.168.1.10", "http://192.168.1.10:8123"),
    ("https://homeassistant.local", "https://homeassistant.local:8123"),
    ("https://192.168.1.10:443", "https://192.168.1.10:443"),  # uttrycklig port rörs inte
])
def test_normalize_ha_url(given, expected):
    assert homeassistant.normalize_ha_url(given) == expected


def test_config_watch_sees_change(tmp_path):
    p = tmp_path / "house_config.yaml"
    p.write_text('house_id: "a"\n')
    before = config_watch._signature(str(p))
    assert config_watch.changed(str(p), before) is None
    time.sleep(0.01)
    with open(p, "w") as f:                       # på plats, som webben skriver
        f.write('house_id: "a"\nfuse:\n  main_fuse_a: 20\n')
    assert config_watch.changed(str(p), before) is not None
    p.unlink()
    assert config_watch.changed(str(p), before) is None   # borttagen fil -> ingen omstart


def test_config_watch_thread_calls_on_change(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("a\n")
    hits = []
    config_watch.start(str(p), on_change=lambda: hits.append(1), every_s=0.05)
    time.sleep(0.1)
    p.write_text("abc\n")
    for _ in range(60):
        if hits:
            break
        time.sleep(0.1)
    assert hits == [1]


class _FakeRequest:
    def __init__(self, body=None, cookies=None):
        self._body = body or {}
        self.cookies = cookies or {}
        self.headers = {}
        self.client = type("c", (), {"host": "10.0.0.5"})()

    async def json(self):
        return self._body


@pytest.fixture(scope="module")
def wd():
    mp = pytest.MonkeyPatch()
    mp.setenv("DASHBOARD_PASSWORD", "hemligt123")
    import webauth
    mp.setattr(webauth, "PASSWORD", "hemligt123")
    cwd = Path.cwd()
    os.chdir(ROOT / "webdashboard")
    try:
        spec = importlib.util.spec_from_file_location("webdashboard_app_install", ROOT / "webdashboard" / "app.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["webdashboard_app_install"] = mod
        spec.loader.exec_module(mod)
    finally:
        os.chdir(cwd)
    yield mod
    mp.undo()


def _cookie(wd, role="owner"):
    return {wd.AUTH.cookie: wd.AUTH.sign(int(time.time()) + 3600, role, role)}


SEL = {"cars": [], "heat_pump": None, "solar": None, "spa": None, "battery": None}


@pytest.mark.parametrize(("body", "detail"), [
    ({}, "Skriv e-postadressen till Easee-kontot"),
    ({"username": "owner@example.test"}, "Skriv lösenordet till Easee-kontot"),
    ({"username": "owner@example.test", "password": "x" * 201}, "Lösenordet är för långt"),
])
def test_easee_credentials_preserve_public_validation(wd, monkeypatch, body, detail):
    monkeypatch.setattr(wd, "_easee_stored", lambda: {})
    response = asyncio.run(wd.api_easee_history_save(_FakeRequest(body, _cookie(wd))))
    assert response.status_code == 400
    assert json.loads(response.body) == {"detail": detail}


def test_easee_credentials_hide_unexpected_exception_message(wd, monkeypatch):
    import easee_account

    def reject_credentials(*args):
        raise easee_account.EaseeError("internal diagnostic marker")

    monkeypatch.setattr(wd, "_easee_stored", lambda: {})
    monkeypatch.setattr(easee_account, "apply_credentials", reject_credentials)
    response = asyncio.run(wd.api_easee_history_save(_FakeRequest(cookies=_cookie(wd))))
    assert response.status_code == 400
    assert json.loads(response.body) == {"detail": "Ogiltigt värde"}


def test_configured_cars_read_current_yaml_without_discovery(wd, tmp_path, monkeypatch):
    import yaml

    config = tmp_path / "house_config.yaml"
    monkeypatch.setattr(wd, "HOUSE_CONFIG_FILE", str(config))
    monkeypatch.setattr(wd, "_last_discovery_path", lambda: str(tmp_path / "last_discovery.json"))
    (tmp_path / "last_discovery.json").write_text('{"ok":true,"cars":[{"id":"old-scan"}]}', encoding="utf-8")
    request = _FakeRequest(cookies=_cookie(wd))
    assert asyncio.run(wd.api_configured_cars(request)) == {"cars": [], "chargers": []}

    car = {"id": "IONIQ", "driver": "generic_ev", "battery_kwh": 38, "entities": {
        "soc": "sensor.ioniq_ev_battery_level", "plugged_in": "binary_sensor.ioniq_ev_battery_plug",
        "climate": "climate.ioniq", "private": "omit",
    }}
    config.write_text(yaml.safe_dump({"evs": [car]}), encoding="utf-8")
    assert asyncio.run(wd.api_configured_cars(request)) == {"cars": [{
        "id": "IONIQ", "name": "IONIQ", "driver": "generic_ev", "battery_kwh": 38,
        "soc": "sensor.ioniq_ev_battery_level",
        "plugged_in": "binary_sensor.ioniq_ev_battery_plug", "climate": "climate.ioniq", "phases": "auto",
        "manual": False, "manual_soc": None, "charger_id": None,
    }], "chargers": []}
    denied = asyncio.run(wd.api_configured_cars(_FakeRequest(cookies=_cookie(wd, "guest"))))
    assert denied.status_code == 403

    config.write_text(yaml.safe_dump({"evs": [{**car, "id": "Traveller", "battery_kwh": 65}]}), encoding="utf-8")
    updated = asyncio.run(wd.api_configured_cars(request))["cars"]
    assert [(row["id"], row["battery_kwh"]) for row in updated] == [("Traveller", 65)]
    config.write_text("evs: []\n", encoding="utf-8")
    assert asyncio.run(wd.api_configured_cars(request)) == {"cars": [], "chargers": []}
    config.write_text("evs: [broken\n", encoding="utf-8")
    assert asyncio.run(wd.api_configured_cars(request)).status_code == 500


def test_manuell_bil_via_api(wd, tmp_path, monkeypatch):
    """Bil utan HA-integration läggs till, får ny laddnivå och tas bort via API:t."""
    import yaml

    config = tmp_path / "house_config.yaml"
    monkeypatch.setattr(wd, "HOUSE_CONFIG_FILE", str(config))
    monkeypatch.setenv("HOUSE_CONFIG_WRITABLE", "1")
    config.write_text(yaml.safe_dump({"evs": [], "chargers": [
        {"id": "fox_laddare", "driver": "generic",
         "entities": {"status": "sensor.fox_status"}}]}), encoding="utf-8")
    owner = _cookie(wd)
    body = {"name": "Zeekr 7X", "battery_kwh": 100, "manual_soc": 50,
            "charger_id": "fox_laddare"}
    denied = asyncio.run(wd.api_add_manual_car(_FakeRequest(body, _cookie(wd, "guest"))))
    assert denied.status_code == 403
    saved = asyncio.run(wd.api_add_manual_car(_FakeRequest(body, owner)))
    assert saved["ok"] and saved["car"]["id"] == "zeekr_7x"
    cfg = yaml.safe_load(config.read_text(encoding="utf-8"))
    assert cfg["evs"][0]["driver"] == "manual" and cfg["evs"][0]["manual_soc"] == 50
    assert cfg["evs"][0]["charger"]["id"] == "fox_laddare" and cfg["chargers"] == []
    listed = asyncio.run(wd.api_configured_cars(_FakeRequest(cookies=owner)))
    assert listed["cars"][0]["manual"] is True and listed["chargers"] == []
    bad = asyncio.run(wd.api_set_manual_car_soc(
        _FakeRequest({"id": "zeekr_7x", "manual_soc": 101}, owner)))
    assert bad.status_code == 400
    asyncio.run(wd.api_set_manual_car_soc(_FakeRequest({"id": "zeekr_7x", "manual_soc": 80}, owner)))
    assert yaml.safe_load(config.read_text(encoding="utf-8"))["evs"][0]["manual_soc"] == 80
    asyncio.run(wd.api_remove_manual_car(_FakeRequest({"id": "zeekr_7x"}, owner)))
    cfg = yaml.safe_load(config.read_text(encoding="utf-8"))
    assert cfg["evs"] == [] and [c["id"] for c in cfg["chargers"]] == ["fox_laddare"]


def test_save_refused_without_installer_flag(wd, tmp_path, monkeypatch):
    p = tmp_path / "house_config.yaml"
    p.write_text('house_id: "mitt"\n')
    monkeypatch.setattr(wd, "HOUSE_CONFIG_FILE", str(p))
    monkeypatch.delenv("HOUSE_CONFIG_WRITABLE", raising=False)
    st = asyncio.run(wd.api_house_config_status(_FakeRequest(cookies=_cookie(wd))))
    assert st == {"writable": False, "reason": "env_off", "present": True}
    r = asyncio.run(wd.api_save_house_config(_FakeRequest(SEL, _cookie(wd))))
    assert r.status_code == 409
    assert p.read_text() == 'house_id: "mitt"\n'          # handskriven config rörs aldrig


def test_save_only_for_owner(wd, tmp_path, monkeypatch):
    p = tmp_path / "house_config.yaml"
    p.write_text('house_id: "mitt"\n')
    monkeypatch.setattr(wd, "HOUSE_CONFIG_FILE", str(p))
    monkeypatch.setenv("HOUSE_CONFIG_WRITABLE", "1")
    r = asyncio.run(wd.api_save_house_config(_FakeRequest(SEL, _cookie(wd, "guest"))))
    assert r.status_code == 403
    assert p.read_text() == 'house_id: "mitt"\n'


def test_save_writes_in_place(wd, tmp_path, monkeypatch):
    p = tmp_path / "house_config.yaml"
    p.write_text('house_id: "mitt"\n')
    inode = p.stat().st_ino
    monkeypatch.setattr(wd, "HOUSE_CONFIG_FILE", str(p))
    monkeypatch.setenv("HOUSE_CONFIG_WRITABLE", "1")
    st = asyncio.run(wd.api_house_config_status(_FakeRequest(cookies=_cookie(wd))))
    assert st == {"writable": True, "reason": None, "present": True}
    r = asyncio.run(wd.api_save_house_config(_FakeRequest(SEL, _cookie(wd))))
    assert r["ok"] is True
    text = p.read_text()
    # Veckokoll 2026-12-30 punkt 2: guiden skriver ingen platshållare
    # för huvudsäkringen längre (25 A räknades som vald). Storleken
    # väljs i bekräftelsekortet; tills dess gäller taket 16 A.
    assert "main_fuse_a" not in text
    assert p.stat().st_ino == inode                       # samma fil: Docker-monteringen ser ändringen
    import house_config
    house_config.load_house_config(str(p))                # och motorn kan läsa den


def test_house_config_file_is_the_mounted_text(wd, tmp_path, monkeypatch):
    raw = (
        'house_id: "mitt"  # kommentar\n'
        "heat_pump:\n  enabled: true\n  driver: min_egen\n"
        "fuse:\n  main_fuse_a: 20\n"
    )
    p = tmp_path / "house_config.yaml"
    p.write_text(raw, encoding="utf-8")
    monkeypatch.setattr(wd, "HOUSE_CONFIG_FILE", str(p))
    owner = asyncio.run(wd.api_house_config_file(_FakeRequest(cookies=_cookie(wd))))
    assert owner.status_code == 200
    assert owner.body.decode("utf-8") == raw
    assert owner.headers["content-disposition"] == "attachment; filename=house_config.yaml"
    guest = asyncio.run(wd.api_house_config_file(_FakeRequest(cookies=_cookie(wd, "guest"))))
    assert guest.status_code == 403
    monkeypatch.setattr(wd, "HOUSE_CONFIG_FILE", str(tmp_path / "saknas.yaml"))
    gone = asyncio.run(wd.api_house_config_file(_FakeRequest(cookies=_cookie(wd))))
    assert gone.status_code == 404


def test_source_instructions_distinguish_the_engine_file():
    readme = (ROOT / "docs" / "installation-och-utveckling.md").read_text(encoding="utf-8")
    assert "docker compose --profile webdashboard up -d --build" in readme
    assert "Ladda ner filen motorn läser" in readme
    english = (ROOT / "docs" / "en" / "installation-and-development.md").read_text(encoding="utf-8")
    assert "up -d --build" in english
    app = (ROOT / "webdashboard" / "static" / "app.js").read_text(encoding="utf-8")
    assert "Skapa house_config.yaml från de här valen" in app
    assert 'href="api/house-config/file"' in app


def test_setup_save_preserves_manual_configuration(wd, tmp_path, monkeypatch):
    import yaml
    original = {"house_id": "my-house", "loads": [{"id": "oven", "power_w": 2200}],
                "fuse": {"main_fuse_a": 16, "custom_limit": 12},
                "battery": {"enabled": True, "driver": "generic", "capacity_kwh": 24,
                            "reserve_soc": 35, "control": "av", "normal_max_soc": 85,
                            "entities": {"soc": "sensor.old", "manual": "sensor.custom"}},
                "extensions": {"nested": [1, 2]}}
    p = tmp_path / "house_config.yaml"
    p.write_text(yaml.safe_dump(original), encoding="utf-8")
    inode = p.stat().st_ino
    monkeypatch.setattr(wd, "HOUSE_CONFIG_FILE", str(p))
    monkeypatch.setenv("HOUSE_CONFIG_WRITABLE", "1")
    selected = {**SEL, "battery": {"driver": "generic", "soc_entity": "sensor.new"}}
    r = asyncio.run(wd.api_save_house_config(_FakeRequest(selected, _cookie(wd))))
    assert r["ok"] is True
    saved = yaml.safe_load(p.read_text())
    for key in ("house_id", "loads", "fuse", "extensions"):
        assert saved[key] == original[key]
    for key in ("capacity_kwh", "reserve_soc", "control", "normal_max_soc"):
        assert saved["battery"][key] == original["battery"][key]
    assert saved["battery"]["entities"] == {"soc": "sensor.new", "manual": "sensor.custom"}
    assert p.stat().st_ino == inode


@pytest.mark.parametrize("text", ["loads: [broken", "- not-a-mapping"])
def test_setup_save_refuses_invalid_existing_file(wd, tmp_path, monkeypatch, text):
    p = tmp_path / "house_config.yaml"
    p.write_text(text)
    monkeypatch.setattr(wd, "HOUSE_CONFIG_FILE", str(p))
    monkeypatch.setenv("HOUSE_CONFIG_WRITABLE", "1")
    result = asyncio.run(wd.api_save_house_config(_FakeRequest(SEL, _cookie(wd))))
    assert result.status_code == 409
    assert p.read_text() == text


def test_car_soc_choices_and_save_only_that_line(wd, tmp_path, monkeypatch):
    text = '''house_id: "mitt"   # behåll
evs:
  - id: "IONIQ"
    driver: generic_ev
    battery_kwh: 38
    entities:
      soc: sensor.ioniq_car_battery_level  # 12 V
      plugged_in: binary_sensor.ioniq_plug
    charger:
      entities:
        status: sensor.do_not_touch
  - id: Traveller
    entities:
      soc: sensor.traveller_battery
'''
    config = tmp_path / "house_config.yaml"
    config.write_text(text, encoding="utf-8")
    inode = config.stat().st_ino
    monkeypatch.setattr(wd, "HOUSE_CONFIG_FILE", str(config))
    monkeypatch.setenv("HOUSE_CONFIG_WRITABLE", "1")
    entities = [
        {"e": "sensor.ioniq_car_battery_level", "n": "Car battery level", "d": "car1", "dc": "battery", "u": "%", "st": "12.4"},
        {"e": "sensor.ioniq_ev_battery_level", "n": "EV battery level", "d": "car1", "dc": "battery", "u": "%", "st": "64"},
        {"e": "sensor.other_soc", "n": "Battery", "d": "other", "dc": "battery", "u": "%", "st": "80"},
    ]
    monkeypatch.setattr(wd.discovery, "read_all_entities", lambda: entities)
    owner = _FakeRequest(cookies=_cookie(wd))
    owner.query_params = {"choices": "1"}
    listed = asyncio.run(wd.api_configured_cars(owner))
    assert [row["entity"] for row in listed["cars"][0]["soc_options"]] == [
        "sensor.ioniq_ev_battery_level", "sensor.ioniq_car_battery_level"]
    assert "soc_options" not in asyncio.run(wd.api_configured_cars(_FakeRequest(cookies=_cookie(wd))))["cars"][0]

    saved = asyncio.run(wd.api_set_car_soc(_FakeRequest(
        {"id": "IONIQ", "soc": "sensor.ioniq_ev_battery_level"}, _cookie(wd))))
    assert saved["ok"] is True
    written = config.read_text(encoding="utf-8")
    assert "soc: sensor.ioniq_ev_battery_level  # 12 V" in written
    assert "sensor.ioniq_car_battery_level" not in written
    assert "sensor.traveller_battery" in written and "sensor.do_not_touch" in written and "# behåll" in written
    assert config.stat().st_ino == inode
    again = asyncio.run(wd.api_set_car_soc(_FakeRequest(
        {"id": "IONIQ", "soc": "sensor.ioniq_ev_battery_level"}, _cookie(wd))))
    assert again["message"] == "Laddnivån är redan vald."
    assert config.read_text(encoding="utf-8") == written


def test_car_soc_refuses_other_device_guest_and_locked_file(wd, tmp_path, monkeypatch):
    text = "evs:\n  - id: IONIQ\n    entities:\n      soc: sensor.ioniq_car_battery_level\n"
    config = tmp_path / "house_config.yaml"
    config.write_text(text, encoding="utf-8")
    monkeypatch.setattr(wd, "HOUSE_CONFIG_FILE", str(config))
    monkeypatch.setenv("HOUSE_CONFIG_WRITABLE", "1")
    monkeypatch.setattr(wd.discovery, "read_all_entities", lambda: [
        {"e": "sensor.ioniq_car_battery_level", "n": "Car battery level", "d": "car1", "dc": "battery", "u": "%", "st": "12"},
        {"e": "sensor.ioniq_ev_battery_level", "n": "EV battery level", "d": "car1", "dc": "battery", "u": "%", "st": "64"},
    ])
    other = asyncio.run(wd.api_set_car_soc(_FakeRequest({"id": "IONIQ", "soc": "sensor.other_house"}, _cookie(wd))))
    assert other.status_code == 400
    missing = asyncio.run(wd.api_set_car_soc(_FakeRequest({"id": "saknas", "soc": "sensor.ioniq_ev_battery_level"}, _cookie(wd))))
    assert missing.status_code == 404
    guest = asyncio.run(wd.api_set_car_soc(_FakeRequest({"id": "IONIQ", "soc": "sensor.ioniq_ev_battery_level"}, _cookie(wd, "guest"))))
    assert guest.status_code == 403
    monkeypatch.setattr(wd.discovery, "read_all_entities", lambda: [])
    offline = asyncio.run(wd.api_set_car_soc(_FakeRequest({"id": "IONIQ", "soc": "sensor.ioniq_ev_battery_level"}, _cookie(wd))))
    assert offline.status_code == 409
    assert config.read_text(encoding="utf-8") == text
    monkeypatch.delenv("HOUSE_CONFIG_WRITABLE", raising=False)
    locked = asyncio.run(wd.api_set_car_soc(_FakeRequest({"id": "IONIQ", "soc": "sensor.ioniq_ev_battery_level"}, _cookie(wd))))
    assert locked.status_code == 409
    assert config.read_text(encoding="utf-8") == text


def test_setup_merge_keeps_configured_car_and_replaces_changed_driver():
    """#983: skanningen skriver aldrig över befintlig bil (75 kWh blir inte
    generiska 60), och en bil som saknas i skanningen försvinner inte."""
    import house_config
    existing = {"evs": [{"id": "car", "battery_kwh": 75, "manual": True,
                         "charger": {"phases": 1, "max_a": 10}}, {"id": "andra", "battery_kwh": 40}],
                "battery": {"driver": "old", "host": "old-device", "modes": {"charge": "old-command"}}}
    new = {"evs": [{"id": "car", "battery_kwh": 60, "charger": {"id": "selected"}}],
           "battery": {"driver": "generic", "enabled": True}}
    merged = house_config.merge_setup_config(existing, new)
    # #983: den konfigurerade bilen vinner över skanningens gissningar
    # (batteristorlek och laddbox), manuella fält behålls, och bilen som
    # saknas i skanningen försvinner inte.
    assert merged["evs"] == [{"id": "car", "battery_kwh": 75, "manual": True,
                              "charger": {"phases": 1, "max_a": 10}},
                             {"id": "andra", "battery_kwh": 40}]
    assert merged["battery"] == new["battery"]
    assert existing["battery"]["host"] == "old-device"
    # Tomt skanningsresultat (ingen bil hittad/ikryssad) rör inte bilarna.
    assert house_config.merge_setup_config(existing, {"evs": []})["evs"] == existing["evs"]
    # Flera befintliga + generiskt förslag: befintliga orörda, förslaget läggs till.
    gen = {"evs": [{"id": "generic_ev", "driver": "generic_ev", "battery_kwh": 60}]}
    merged = house_config.merge_setup_config(existing, gen)
    assert [c["battery_kwh"] for c in merged["evs"]] == [60, 75, 40]


def test_genererad_yaml_gissar_inte_60_kwh(wd):
    """#983: saknas batteristorleken blir det FYLL I, inte 60 kWh."""
    text = wd._build_house_config_yaml({"cars": [{"id": "bil", "driver": "generic_ev"}]})
    assert "battery_kwh: 60" not in text and "FYLL I" in text
    text = wd._build_house_config_yaml({"cars": [{"id": "kia", "driver": "generic_ev", "battery_kwh": 11.26}]})
    assert "battery_kwh: 11.26" in text
