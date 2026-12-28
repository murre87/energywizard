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
        # Teckenfixen 2026-12-28: signerad fasström bärs som lokal patch.
        "Meter l*_a: signed the same way",
        "A missing phase is nil, never 0",
        "iext is an RMS magnitude without direction",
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


def test_ferroamp_modbus_signed_current_patch_is_present_and_idempotent():
    modbus = (ROOT / "smartbox" / "ftw_drivers" / "ferroamp_modbus.lua").read_text(encoding="utf-8")
    for marker in SYNC._FERROAMP_MODBUS_SIGNED_MARKERS:
        assert marker in modbus, marker
    assert SYNC.patch_ferroamp_modbus(modbus) == modbus


def test_signed_current_patch_applies_to_upstream_and_bumps_version():
    # Syntetisk upstream (osignerad RMS) -> signerad + patchversion höjd en
    # gång; andra appliceringen ändrar ingenting.
    upstream_mqtt = (
        'DRIVER = { version = "2.3.0" }\n'
        "--   Meter w:   positive = import, negative = export\n"
        '-- Get a specific phase value from {"L1":..,"L2":..,"L3":..} or array [1,2,3].\n'
        "local function phase_val(val, phase)\n"
        "    if val == nil then return 0 end\n"
        '    if type(val) ~= "table" then return 0 end\n'
        '    -- Named key (e.g. "L1")\n'
        "    if val[phase] then return tonumber(val[phase]) or 0 end\n"
        "    -- Numeric index fallback (L1=1, L2=2, L3=3)\n"
        "    local idx = ({L1=1, L2=2, L3=3})[phase]\n"
        "    if idx and val[idx] then return tonumber(val[idx]) or 0 end\n"
        "    return 0\n"
        "end\n"
        "        -- Per-phase grid current (from service-entrance CTs, consistent\n"
        "        -- with pext above — previously read il by mistake, which is\n"
        "        -- inverter AC current).\n"
        '        meter.l1_a = phase_val(iext, "L1")\n'
        '        meter.l2_a = phase_val(iext, "L2")\n'
        '        meter.l3_a = phase_val(iext, "L3")\n'
    )
    patched = SYNC._patch_ferroamp_signed_current(upstream_mqtt)
    assert 'version = "2.3.1"' in patched
    assert "meter.l1_a = phase_val" not in patched
    assert SYNC._patch_ferroamp_signed_current(patched) == patched

    upstream_modbus = (
        'DRIVER = { version = "2.2.4" }\n'
        "--   meter.w  : positive = importing from grid, negative = exporting\n"
        "    -- Grid RMS current L1/L2/L3: input 3136/3140/3144, float32, Arms, never\n"
        "    -- negative. This is the whole current, which the fuse carries. Up to 2.2.3\n"
        "    -- the driver sent the active current, which leaves out the reactive part.\n"
        '    local rms_regs = probe_read(3136, 10, "input")\n'
        "    if complete(rms_regs, 10) then\n"
        "        meter.l1_a = f32_at(rms_regs, 1, 1)   -- 3136-3137\n"
        "        meter.l2_a = f32_at(rms_regs, 5, 1)   -- 3140-3141\n"
        "        meter.l3_a = f32_at(rms_regs, 9, 1)   -- 3144-3145\n"
        "    end\n"
        "    -- Grid energy: export at 3064, import at 3068, float32, kWh (8 regs, two values)\n"
    )
    patched = SYNC.patch_ferroamp_modbus(upstream_modbus)
    assert 'version = "2.2.5"' in patched
    assert "meter.l1_a = f32_at" not in patched
    assert SYNC.patch_ferroamp_modbus(patched) == patched


def test_notice_lists_signed_current_local_changes():
    notice = (ROOT / "smartbox" / "ftw_drivers" / "NOTICE.md").read_text(encoding="utf-8")
    for row in SYNC._NOTICE_SIGNED_CURRENT_ROWS:
        assert row in notice
    assert "carried on `ferroamp.lua` and `ferroamp_modbus.lua`" in notice
    # Bevarad NOTICE renderas idempotent (raderna dubbleras inte vid synk).
    import re
    count = int(re.search(r"Lua-drivrutinerna här \((\d+) st\)", notice).group(1))
    sha = re.search(r"device-drivers/tree/([0-9a-f]+)", notice).group(1)
    date = re.search(r"\(hämtade\s+(\d{4}-\d{2}-\d{2})\)", notice).group(1)
    assert SYNC.render_notice(notice, count, sha, date) == notice
