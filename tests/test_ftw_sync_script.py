"""Tests for scripts/sync_ftw_drivers.py and .github/workflows/ftw-sync.yml."""
import importlib.util
from pathlib import Path

import pytest
import yaml

pytest.importorskip("lupa")

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("sync_ftw_drivers", ROOT / "scripts" / "sync_ftw_drivers.py")
SYNC = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SYNC)


def test_ftw_drivers_count_and_no_fabricated_drivers():
    ftw_dir = ROOT / "smartbox" / "ftw_drivers"
    lua_files = sorted(p.name for p in ftw_dir.glob("*.lua"))
    assert len(lua_files) >= 98
    assert "easee.lua" in SYNC.BLOCKED_DRIVERS
    assert "zaptec.lua" in SYNC.BLOCKED_DRIVERS
    for blocked in SYNC.BLOCKED_DRIVERS:
        assert blocked not in lua_files


def test_ferroamp_local_patch_is_present_and_idempotent():
    ferroamp = (ROOT / "smartbox" / "ftw_drivers" / "ferroamp.lua").read_text(encoding="utf-8")
    for marker in (
        "local eso_received_at = {}",
        "local ehub_received_at = nil",
        "local last_ehub_soc_received_at = nil",
        "battery.modules = module_socs",
        "power_sample_at = not power_time_unknown and power_sample_at or nil",
        "battery.soc_sample_at = last_ehub_soc_received_at",
        "if power_w > 0 and balance == true then return false end",
            "send_battery(power_w, now, cmd and cmd.balance == true)",
    ):
        assert marker in ferroamp, marker
    assert SYNC.patch_ferroamp(ferroamp) == ferroamp


def test_all_bundled_lua_drivers_load_in_lua_runtime():
    verified = SYNC.verify_lua_drivers(ROOT / "smartbox" / "ftw_drivers")
    assert verified >= 98


def test_weekly_ftw_sync_workflow_configuration():
    wf = yaml.load((ROOT / ".github" / "workflows" / "ftw-sync.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    on = wf["on"]
    assert "schedule" in on and any("cron" in entry for entry in on["schedule"])
    assert "workflow_dispatch" in on
    job = wf["jobs"]["sync-ftw"]
    uses = [step.get("uses", "") for step in job["steps"] if "uses" in step]
    assert "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1" in uses
    assert "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0" in uses
    runs = "\n".join(step.get("run", "") for step in job["steps"] if "run" in step)
    assert "scripts/sync_ftw_drivers.py" in runs
