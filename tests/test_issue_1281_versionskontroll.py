"""#1281: HA-tillägget ska inte kräva image och körande digest.

Rapportören kör en ren HA-installation. System-sidan visade
"Installationen behöver ange image och körande digest" eftersom
EW_UPDATE_IMAGE och EW_RUNNING_IMAGE_DIGEST saknas. Tillägget har redan
versionskoll via Supervisor (update_check.py). Docker utan de variablerna
behåller digest-kravet.
"""
import asyncio
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))
import update_check as uc  # noqa: E402


class _FakeRequest:
    def __init__(self):
        self.cookies = {}
        self.headers = {}
        self.client = type("c", (), {"host": "10.0.0.5"})()


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture(scope="module")
def wd():
    cwd = Path.cwd()
    os.chdir(ROOT / "webdashboard")
    try:
        spec = importlib.util.spec_from_file_location(
            "webdashboard_app_1281", ROOT / "webdashboard" / "app.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["webdashboard_app_1281"] = mod
        spec.loader.exec_module(mod)
    finally:
        os.chdir(cwd)
    return mod


def test_addon_without_digest_uses_supervisor_version(wd, monkeypatch):
    checker = MagicMock()
    checker.check.return_value = {
        "status": "not_configured", "image": "", "running_digest": "",
        "checked_at": None, "last_success_at": None, "interval_seconds": 21600,
    }
    monkeypatch.setattr(wd, "IMAGE_UPDATES", checker)
    monkeypatch.setattr(wd.homeassistant, "SUPERVISOR_TOKEN", "tok")
    monkeypatch.setattr(uc, "status", lambda block=False, force=False: {
        "kind": "addon", "running": "1.2.425", "latest": "1.2.458",
        "outdated": True, "checked": 1000,
    })
    out = _run(wd.image_updates(_FakeRequest()))
    assert out["addon"] is True
    assert out["status"] == "update_available"
    assert out["running"] == "1.2.425"
    assert out["latest"] == "1.2.458"
    assert out["image"] == ""
    checker.check.assert_called_once_with(False)


def test_addon_manual_check_forces_supervisor_refresh(wd, monkeypatch):
    checker = MagicMock()
    checker.check.return_value = {"status": "not_configured", "image": ""}
    monkeypatch.setattr(wd, "IMAGE_UPDATES", checker)
    monkeypatch.setattr(wd.homeassistant, "SUPERVISOR_TOKEN", "tok")
    seen = {}

    def fake_status(block=False, force=False):
        seen["block"] = block
        seen["force"] = force
        return {"kind": "addon", "running": "1.2.458", "latest": "1.2.458",
                "outdated": False, "checked": 2000}

    monkeypatch.setattr(uc, "status", fake_status)
    out = _run(wd.image_updates(_FakeRequest(), force=True))
    assert seen == {"block": True, "force": True}
    assert out["status"] == "up_to_date"
    checker.check.assert_called_once_with(True)


def test_addon_unknown_latest_does_not_claim_current(wd, monkeypatch):
    checker = MagicMock()
    checker.check.return_value = {"status": "not_configured", "image": ""}
    monkeypatch.setattr(wd, "IMAGE_UPDATES", checker)
    monkeypatch.setattr(wd.homeassistant, "SUPERVISOR_TOKEN", "tok")
    monkeypatch.setattr(uc, "status", lambda block=False, force=False: {
        "kind": "addon", "running": "1.2.425", "latest": None,
        "outdated": False, "checked": 1000,
    })
    out = _run(wd.image_updates(_FakeRequest()))
    assert out["status"] == "unknown"
    assert out["last_success_at"] is None


def test_docker_without_digest_still_asks_for_image(wd, monkeypatch):
    checker = MagicMock()
    checker.check.return_value = {
        "status": "not_configured", "image": "", "running_digest": "",
        "interval_seconds": 21600,
    }
    monkeypatch.setattr(wd, "IMAGE_UPDATES", checker)
    monkeypatch.setattr(wd.homeassistant, "SUPERVISOR_TOKEN", None)
    out = _run(wd.image_updates(_FakeRequest()))
    assert out["status"] == "not_configured"
    assert out["addon"] is False


def test_configured_digest_check_is_unchanged_on_addon(wd, monkeypatch):
    checker = MagicMock()
    checker.check.return_value = {
        "status": "up_to_date",
        "image": "ghcr.io/murre87/energywizard:latest",
        "running_digest": "sha256:" + "a" * 64,
    }
    monkeypatch.setattr(wd, "IMAGE_UPDATES", checker)
    monkeypatch.setattr(wd.homeassistant, "SUPERVISOR_TOKEN", "tok")
    called = []
    monkeypatch.setattr(uc, "status", lambda *a, **k: called.append(1) or {})
    out = _run(wd.image_updates(_FakeRequest()))
    assert out["status"] == "up_to_date"
    assert out["addon"] is True
    assert called == []


def test_system_page_hides_digest_requirement_on_addon():
    app_js = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    fn = app_js.split("async function loadImageUpdates", 1)[1].split(
        "async function loadWatchtowerUpdates", 1)[0]
    assert 'd.status === "not_configured" && digestCard' in fn
    assert "Installationen behöver ange image och körande digest" in fn
    assert "EnergyWizard uppdateras som tillägg i Home Assistant" in fn
    assert "d.addon" in fn


def test_force_status_refreshes_fresh_addon_cache(monkeypatch):
    uc._state.update(at=0.0, result=None, busy=False)
    calls = {"n": 0}

    def fake_refresh():
        calls["n"] += 1
        uc._state["result"] = {
            "kind": "addon", "running": "1.2.425",
            "latest": f"1.2.{425 + calls['n']}", "outdated": True,
        }
        uc._state.update(at=uc.time.time(), busy=False)

    monkeypatch.setattr(uc, "_refresh", fake_refresh)
    first = uc.status(block=True)
    assert first["latest"] == "1.2.426"
    cached = uc.status(block=True)
    assert cached["latest"] == "1.2.426"
    assert calls["n"] == 1
    forced = uc.status(block=True, force=True)
    assert forced["latest"] == "1.2.427"
    assert calls["n"] == 2
