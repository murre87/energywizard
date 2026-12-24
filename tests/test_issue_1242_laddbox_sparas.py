"""#1242: en ikryssad laddare utan bil ska sparas från guidesesteget."""
import asyncio
import importlib.util
import os
import sys
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))


EASEE = {
    "device_name": "Laddbox",
    "driver": "easee",
    "charger_id": "EH123456",
    "status_entity": "sensor.easee_status",
    "entities": {"status": "sensor.easee_status"},
}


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
        spec = importlib.util.spec_from_file_location(
            "webdashboard_app_charger", ROOT / "webdashboard" / "app.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["webdashboard_app_charger"] = mod
        spec.loader.exec_module(mod)
    finally:
        os.chdir(cwd)
    yield mod
    mp.undo()


def _cookie(wd, role="owner"):
    return {wd.AUTH.cookie: wd.AUTH.sign(int(time.time()) + 3600, role, role)}


def test_lone_easee_is_written_when_no_car_was_found(wd, tmp_path, monkeypatch):
    config = tmp_path / "house_config.yaml"
    config.write_text(yaml.safe_dump({
        "house_id": "jesryn",
        "heat_pump": {"enabled": True, "driver": "generic_climate",
                      "entities": {"target_temp": "climate.pump"}},
        "evs": [],
    }), encoding="utf-8")
    monkeypatch.setattr(wd, "HOUSE_CONFIG_FILE", str(config))
    monkeypatch.setenv("HOUSE_CONFIG_WRITABLE", "1")
    body = {
        "cars": [],
        "chargers": [EASEE],
        "heat_pump": {"driver": "generic_climate",
                      "entities": {"target_temp": "climate.pump"}},
        "solar": None, "spa": None, "battery": None,
    }
    saved = asyncio.run(wd.api_save_house_config(_FakeRequest(body, _cookie(wd))))
    assert saved["ok"] is True
    written = yaml.safe_load(config.read_text())
    assert written["chargers"][0]["driver"] == "easee"
    assert written["chargers"][0]["id"] == "EH123456"
    assert written["heat_pump"]["enabled"] is True
    assert written["evs"] == []


def test_guide_next_on_car_step_saves_the_checked_charger():
    js = (ROOT / "webdashboard/static/app.js").read_text()
    assert "saveGuideChargers()" in js
    assert 'GUIDE_STEPS[step].id === "bil_laddare"' in js
    assert "Stämmer – nästa sparar den ikryssade laddaren, även om ingen bil hittades." in js
    assert "Laddaren är sparad, även utan bil." in js
    assert "if (savedNote) whyGuide(savedNote);" in js
