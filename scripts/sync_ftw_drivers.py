#!/usr/bin/env python3
"""Sync Sourceful FTW Lua drivers (srcfl/device-drivers) into smartbox/ftw_drivers/.

Usage:
  python3 scripts/sync_ftw_drivers.py
  python3 scripts/sync_ftw_drivers.py --source-repo /path/to/device-drivers --ref FETCH_HEAD
  python3 scripts/sync_ftw_drivers.py --source-repo upstream-ftw --check-or-apply
  python3 scripts/sync_ftw_drivers.py --source-repo upstream-ftw --check

Keeps EnergyWizard's local additions on ferroamp.lua (#343 module SoC,
MQTT receipt timestamps, cmd.balance == true override, and signed
per-phase meter current) and ferroamp_modbus.lua (signed per-phase meter
current), blocks removed
fabricated drivers (easee.lua, zaptec.lua), updates UPSTREAM-* files and
NOTICE.md, and validates Lua syntax/load across all synced drivers.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGET = ROOT / "smartbox" / "ftw_drivers"
UPSTREAM_URL = "https://github.com/srcfl/device-drivers.git"
BLOCKED_DRIVERS = {"easee.lua", "zaptec.lua"}

UPSTREAM_META_MAP = {
    "LICENSE": "UPSTREAM-LICENSE",
    "NOTICE": "UPSTREAM-NOTICE",
    "LICENSING.md": "UPSTREAM-LICENSING.md",
    "THIRD_PARTY_NOTICES.md": "UPSTREAM-THIRD_PARTY_NOTICES.md",
}

DEFAULT_NOTICE_TEMPLATE = """# FTW-drivrutiner / FTW drivers

**Svenska.** Lua-drivrutinerna här ({count} st) kommer från [srcfl/device-drivers](https://github.com/srcfl/device-drivers),
Copyright 2026 Sourceful Labs AB and contributors, commit
[`{short_sha}`](https://github.com/srcfl/device-drivers/tree/{full_sha}) (hämtade
{date}). De används och sprids enligt upstreams licens: **GNU AGPL-3.0 only**, med de villkor och notiser som står i
upstreams filer, som följer med här oförändrade:

- [`UPSTREAM-LICENSE`](UPSTREAM-LICENSE) – licenstexten (AGPL-3.0 med Energyplan-undantaget)
- [`UPSTREAM-NOTICE`](UPSTREAM-NOTICE) – upphovsrätt och tidigare Apache-rättigheter
- [`UPSTREAM-LICENSING.md`](UPSTREAM-LICENSING.md) – upstreams förklaring av licensen
- [`UPSTREAM-THIRD_PARTY_NOTICES.md`](UPSTREAM-THIRD_PARTY_NOTICES.md) – tredjepartsfiler med egna licenser

Inget separat tillstånd från Sourceful finns eller behövs utöver licensen. (En tidigare version av den här filen
påstod att Sourceful gett sitt OK. Det var en övertolkning av ett vänligt svar på Facebook och är struket, se #231.)

**Ändringar mot upstream** (allt annat är oförändrat):

| Fil | Datum | Ändring | Commit |
|---|---|---|---|
| `ferroamp.lua` | 2026-11-14 | EnergyWizard: preserve aggregate SOC receipt time independently of power; latched EnergyHub SOC keeps its own receipt and ESO aggregates use the oldest contributing receipt. No control changes. | |
| `ferroamp.lua` | 2026-11-14 | EnergyWizard: propagate oldest contributing MQTT receipt time for battery power; cached polls and unknown/retained receipts never acquire new timestamps. | |
| `ferroamp.lua` | 2026-11-13 | EnergyWizard #343: source-dated per-ESO SOC telemetry and explicit scheduled-maintenance charge context above the normal 95% dispatch margin. Default dispatch and BMS protection remain unchanged. | |
| `ferroamp.lua` | 2026-12-28 | EnergyWizard: signed per-phase meter current (iext RMS magnitude signed by phase power; a missing phase or phase power omits l*_a instead of sending 0). Local version bump 2.3.0 -> 2.3.1. | |
| `ferroamp_modbus.lua` | 2026-12-28 | EnergyWizard: signed per-phase meter current (RMS magnitude signed by phase power; without phase power l*_a is omitted, never 0). Local version bump 2.2.4 -> 2.2.5. | |
| `deye-svk.lua` | 2026-11-09 | Tidigare lokal ändring (nu uppströms i 0.2.3/0.2.4): skydd mot nil-SoC (#215, [srcfl/device-drivers#224](https://github.com/srcfl/device-drivers/pull/224)) och skydd mot nil-tabell i `modbus_read` (#297, [srcfl/device-drivers#350](https://github.com/srcfl/device-drivers/pull/350)). | |
| `saj.lua` | 2026-12-05 | Tidigare lokal ändring (nu uppströms i 1.4.0/1.4.1): reservavläsning via växelriktarens batterispänning på H2/HS3 när BMS-blocket bara svarar nollor ([srcfl/device-drivers#351](https://github.com/srcfl/device-drivers/pull/351)). | |
| `heishamon.lua` | 2026-11-10 | Tidigare lokal ändring (nu uppströms i 0.8.2): `control: false` för rent läsläge ([srcfl/device-drivers#238](https://github.com/srcfl/device-drivers/pull/238)). | |

Drivrutinerna körs av `smartbox/drivers/lua_host.py` och används via `smartbox/drivers/ftw_device.py` (`driver: ftw` för
batteri och solceller i house_config.yaml). Styrning (laddning, urladdning, exportbegränsning) är avstängd för alla
drivrutiner som inte finns i `FTW_CONTROL_VERIFIED` i ftw_device.py, om inte installationen uttryckligen sätter
`control_unverified: true`. Läsning fungerar för alla.

Rättningar och förbättringar av drivrutinerna skickas i första hand till källan,
[srcfl/device-drivers](https://github.com/srcfl/device-drivers), och nya versioner hämtas därifrån.

**English.** The Lua drivers here ({count}) come from [srcfl/device-drivers](https://github.com/srcfl/device-drivers),
Copyright 2026 Sourceful Labs AB and contributors, commit `{short_sha}` (fetched {date}). They are used and
distributed under the upstream license, **GNU AGPL-3.0 only**, with the terms and notices in the upstream files that
are included here unchanged (`UPSTREAM-LICENSE`, `UPSTREAM-NOTICE`, `UPSTREAM-LICENSING.md`,
`UPSTREAM-THIRD_PARTY_NOTICES.md`). No separate permission from Sourceful exists or is claimed beyond the license.
Remaining local changes from upstream are carried on `ferroamp.lua` and `ferroamp_modbus.lua` as listed in the table above (previous local fixes
for `deye-svk.lua`, `saj.lua`, and `heishamon.lua` have been merged upstream), and fixes are sent upstream as pull requests.
"""


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True)


def _replace_once(text: str, anchor: str, replacement: str, check_present: str, label: str,
                  filename: str = "ferroamp.lua") -> str:
    if check_present in text:
        return text
    count = text.count(anchor)
    if count != 1:
        raise RuntimeError(
            f"{filename} patch failed on '{label}': expected anchor 1 time, found {count}"
        )
    return text.replace(anchor, replacement, 1)


def _bump_patch_version(text: str, filename: str, markers: tuple) -> str:
    """Lokal patch höjer patchversionen en gång (2.3.0 -> 2.3.1), så att
    den patchade drivrutinen går att skilja från upstream. Redan patchad
    text (alla markörer finns) rörs inte - patchen är idempotent. Saknas
    versionsraden stannar synken högljutt i stället för att gissa."""
    if all(marker in text for marker in markers):
        return text
    m = re.search(r'(version\s*=\s*")(\d+)\.(\d+)\.(\d+)(")', text)
    if not m:
        raise RuntimeError(f"{filename} patch failed on 'version bump': no version line found")
    bumped = f"{m.group(1)}{m.group(2)}.{m.group(3)}.{int(m.group(4)) + 1}{m.group(5)}"
    return text[:m.start()] + bumped + text[m.end():]


# Teckenfixen (2026-12-28): Ferroamp rapporterar fasström som RMS-belopp
# utan riktning. Osignerad såg en exporterande fas ut som import för
# säkringsskyddet. Båda drivrutinerna tecknar nu beloppet med faseffekten
# (0 W behåller beloppet); saknas faseffekten är riktningen okänd och
# l*_a utelämnas helt, aldrig 0. Fixen bärs som lokal patch vid synk
# tills den landat upstream - då försvinner ankarna och synken stannar
# högljutt så patchen kan tas bort medvetet, inte tyst.
_FERROAMP_SIGNED_MARKERS = ("Meter l*_a: signed the same way",
                            "A missing phase is nil, never 0",
                            "iext is an RMS magnitude without direction")
_FERROAMP_MODBUS_SIGNED_MARKERS = ("meter.l*_a: signed the same way",
                                   "local rms = {}",
                                   "Sign the RMS magnitude with the phase power")


def _patch_ferroamp_signed_current(src: str) -> str:
    text = _bump_patch_version(src, "ferroamp.lua", _FERROAMP_SIGNED_MARKERS)
    text = _replace_once(
        text,
        "--   Meter w:   positive = import, negative = export\n",
        "--   Meter w:   positive = import, negative = export\n"
        "--   Meter l*_a: signed the same way (iext RMS magnitude signed by l*_w)\n",
        _FERROAMP_SIGNED_MARKERS[0],
        "signed current sign convention",
    )
    text = _replace_once(
        text,
        "-- Get a specific phase value from {\"L1\":..,\"L2\":..,\"L3\":..} or array [1,2,3].\n"
        "local function phase_val(val, phase)\n"
        "    if val == nil then return 0 end\n"
        "    if type(val) ~= \"table\" then return 0 end\n"
        "    -- Named key (e.g. \"L1\")\n"
        "    if val[phase] then return tonumber(val[phase]) or 0 end\n"
        "    -- Numeric index fallback (L1=1, L2=2, L3=3)\n"
        "    local idx = ({L1=1, L2=2, L3=3})[phase]\n"
        "    if idx and val[idx] then return tonumber(val[idx]) or 0 end\n"
        "    return 0\n"
        "end\n",
        "-- Get a specific phase value from {\"L1\":..,\"L2\":..,\"L3\":..} or array [1,2,3].\n"
        "-- A missing phase is nil, never 0: 0 W / 0 A / 0 V would look like a real\n"
        "-- measurement of a phase the hub did not report.\n"
        "local function phase_val(val, phase)\n"
        "    if type(val) ~= \"table\" then return nil end\n"
        "    -- Named key (e.g. \"L1\")\n"
        "    if val[phase] ~= nil then return tonumber(val[phase]) end\n"
        "    -- Numeric index fallback (L1=1, L2=2, L3=3)\n"
        "    local idx = ({L1=1, L2=2, L3=3})[phase]\n"
        "    if idx and val[idx] ~= nil then return tonumber(val[idx]) end\n"
        "    return nil\n"
        "end\n",
        _FERROAMP_SIGNED_MARKERS[1],
        "phase_val nil for missing phase",
    )
    text = _replace_once(
        text,
        "        -- Per-phase grid current (from service-entrance CTs, consistent\n"
        "        -- with pext above — previously read il by mistake, which is\n"
        "        -- inverter AC current).\n"
        "        meter.l1_a = phase_val(iext, \"L1\")\n"
        "        meter.l2_a = phase_val(iext, \"L2\")\n"
        "        meter.l3_a = phase_val(iext, \"L3\")\n",
        "        -- Per-phase grid current (from service-entrance CTs, consistent\n"
        "        -- with pext above — previously read il by mistake, which is\n"
        "        -- inverter AC current). iext is an RMS magnitude without direction,\n"
        "        -- so sign it with the phase power (0 W keeps the magnitude).\n"
        "        -- Without phase power the direction is unknown and l*_a is left\n"
        "        -- out entirely, never sent as 0.\n"
        "        for _, phase in ipairs({ \"l1\", \"l2\", \"l3\" }) do\n"
        "            local w = meter[phase .. \"_w\"]\n"
        "            local a = phase_val(iext, string.upper(phase))\n"
        "            if w ~= nil and a ~= nil then\n"
        "                meter[phase .. \"_a\"] = w < 0 and -math.abs(a) or math.abs(a)\n"
        "            end\n"
        "        end\n",
        _FERROAMP_SIGNED_MARKERS[2],
        "signed per-phase current",
    )
    return text


def patch_ferroamp_modbus(src: str) -> str:
    """Apply EnergyWizard's local signed-current fix onto upstream
    ferroamp_modbus.lua (synkas från upstream som alla andra; patchen
    ovanför _FERROAMP_MODBUS_SIGNED_MARKERS är motiveringen)."""
    text = _bump_patch_version(src, "ferroamp_modbus.lua",
                               _FERROAMP_MODBUS_SIGNED_MARKERS)
    text = _replace_once(
        text,
        "--   meter.w  : positive = importing from grid, negative = exporting\n",
        "--   meter.w  : positive = importing from grid, negative = exporting\n"
        "--   meter.l*_a: signed the same way (RMS magnitude signed by l*_w)\n",
        _FERROAMP_MODBUS_SIGNED_MARKERS[0],
        "signed current sign convention",
        filename="ferroamp_modbus.lua",
    )
    text = _replace_once(
        text,
        "    -- Grid RMS current L1/L2/L3: input 3136/3140/3144, float32, Arms, never\n"
        "    -- negative. This is the whole current, which the fuse carries. Up to 2.2.3\n"
        "    -- the driver sent the active current, which leaves out the reactive part.\n"
        "    local rms_regs = probe_read(3136, 10, \"input\")\n"
        "    if complete(rms_regs, 10) then\n"
        "        meter.l1_a = f32_at(rms_regs, 1, 1)   -- 3136-3137\n"
        "        meter.l2_a = f32_at(rms_regs, 5, 1)   -- 3140-3141\n"
        "        meter.l3_a = f32_at(rms_regs, 9, 1)   -- 3144-3145\n"
        "    end\n",
        "    -- Grid RMS current L1/L2/L3: input 3136/3140/3144, float32, Arms, never\n"
        "    -- negative. This is the whole current, which the fuse carries. Up to 2.2.3\n"
        "    -- the driver sent the active current, which leaves out the reactive part;\n"
        "    -- 2.2.4 sent the RMS magnitude unsigned, so an exporting phase looked\n"
        "    -- like an importing one to the fuse guard.\n"
        "    local rms = {}\n"
        "    local rms_regs = probe_read(3136, 10, \"input\")\n"
        "    if complete(rms_regs, 10) then\n"
        "        rms.l1 = f32_at(rms_regs, 1, 1)   -- 3136-3137\n"
        "        rms.l2 = f32_at(rms_regs, 5, 1)   -- 3140-3141\n"
        "        rms.l3 = f32_at(rms_regs, 9, 1)   -- 3144-3145\n"
        "    end\n",
        _FERROAMP_MODBUS_SIGNED_MARKERS[1],
        "RMS magnitude held aside",
        filename="ferroamp_modbus.lua",
    )
    text = _replace_once(
        text,
        "    -- Grid energy: export at 3064, import at 3068, float32, kWh (8 regs, two values)\n",
        "    -- Sign the RMS magnitude with the phase power (0 W keeps the magnitude).\n"
        "    -- Without phase power the direction is unknown, so l*_a is left out\n"
        "    -- entirely, never sent as 0: unknown direction is not zero current.\n"
        "    for _, phase in ipairs({ \"l1\", \"l2\", \"l3\" }) do\n"
        "        local w, a = meter[phase .. \"_w\"], rms[phase]\n"
        "        if w ~= nil and a ~= nil then\n"
        "            meter[phase .. \"_a\"] = w < 0 and -math.abs(a) or math.abs(a)\n"
        "        end\n"
        "    end\n"
        "\n"
        "    -- Grid energy: export at 3064, import at 3068, float32, kWh (8 regs, two values)\n",
        _FERROAMP_MODBUS_SIGNED_MARKERS[2],
        "signed per-phase current",
        filename="ferroamp_modbus.lua",
    )
    return text


def patch_ferroamp(src: str) -> str:
    """Apply EnergyWizard's local additions onto upstream ferroamp.lua."""
    text = src

    text = _replace_once(
        text,
        "local eso_ts_by_id   = {}  -- id -> last arrival ms\n",
        "local eso_ts_by_id   = {}  -- id -> last arrival ms\n"
        "local eso_received_at = {} -- EW MQTT receipt seconds, not poll time\n"
        "local ehub_received_at = nil\n",
        "local eso_received_at = {}",
        "eso_received_at/ehub_received_at globals",
    )

    text = _replace_once(
        text,
        "local last_ehub_soc_ts = 0\n",
        "local last_ehub_soc_ts = 0\n"
        "local last_ehub_soc_received_at = nil\n",
        "local last_ehub_soc_received_at = nil",
        "last_ehub_soc_received_at global",
    )

    text = _replace_once(
        text,
        "local DISCHARGE_FLOOR_SOC = 0.15\nlocal CHARGE_CEIL_SOC     = 0.95\n",
        "local DISCHARGE_FLOOR_SOC = 0.15\n"
        "local CHARGE_CEIL_SOC     = 0.95\n"
        "-- EnergyWizard local addition, 2026-11-13 (#343): expose source-dated\n"
        "-- module SOC and accept explicit, scheduled maintenance charge context.\n",
        "EnergyWizard local addition, 2026-11-13 (#343)",
        "#343 comment",
    )

    text = _replace_once(
        text,
        '            if msg.topic == "extapi/data/ehub" then\n'
        "                ehub_data = data; ehub_ts = now\n",
        '            if msg.topic == "extapi/data/ehub" then\n'
        "                ehub_data = data; ehub_ts = now\n"
        "                ehub_received_at = tonumber(msg.received_at)\n",
        "ehub_received_at = tonumber(msg.received_at)",
        "ehub_received_at receipt",
    )

    text = _replace_once(
        text,
        "                        last_ehub_soc    = n / 100  -- always percent\n"
        "                        last_ehub_soc_ts = now\n",
        "                        last_ehub_soc    = n / 100  -- always percent\n"
        "                        last_ehub_soc_ts = now\n"
        "                        last_ehub_soc_received_at = tonumber(msg.received_at)\n",
        "last_ehub_soc_received_at = tonumber(msg.received_at)",
        "last_ehub_soc_received_at receipt",
    )

    text = _replace_once(
        text,
        '            elseif msg.topic == "extapi/data/eso" then\n'
        "                local eid = eso_id_of(data)\n"
        "                eso_data_by_id[eid] = data\n"
        "                eso_ts_by_id[eid]   = now\n",
        '            elseif msg.topic == "extapi/data/eso" then\n'
        "                local eid = eso_id_of(data)\n"
        "                eso_data_by_id[eid] = data\n"
        "                eso_ts_by_id[eid]   = now\n"
        "                eso_received_at[eid] = tonumber(msg.received_at)\n",
        "eso_received_at[eid] = tonumber(msg.received_at)",
        "eso_received_at receipt",
    )

    text = _replace_once(
        text,
        "        ehub_data = nil\n"
        "        last_ehub_soc    = nil\n"
        "        last_ehub_soc_ts = 0\n",
        "        ehub_data = nil\n"
        "        last_ehub_soc    = nil\n"
        "        last_ehub_soc_ts = 0\n"
        "        last_ehub_soc_received_at = nil\n",
        "last_ehub_soc_received_at = nil\n    end",
        "last_ehub_soc_received_at eviction",
    )

    text = _replace_once(
        text,
        "        if (now - ts) > STALE_AFTER_MS then\n"
        "            eso_data_by_id[eid] = nil\n"
        "            eso_ts_by_id[eid]   = nil\n",
        "        if (now - ts) > STALE_AFTER_MS then\n"
        "            eso_data_by_id[eid] = nil\n"
        "            eso_ts_by_id[eid]   = nil\n"
        "            eso_received_at[eid] = nil\n",
        "eso_received_at[eid] = nil",
        "eso_received_at eviction",
    )

    text = _replace_once(
        text,
        "        local pbat_sum = 0\n"
        "        local pbat_has_any = false\n"
        "        local v_sum, v_n   = 0, 0\n"
        "        local a_sum, a_n   = 0, 0\n"
        "        local soc_sum, soc_n = 0, 0\n",
        "        local pbat_sum = 0\n"
        "        local pbat_has_any = false\n"
        "        local power_sample_at = nil\n"
        "        local power_time_unknown = false\n"
        "        local v_sum, v_n   = 0, 0\n"
        "        local a_sum, a_n   = 0, 0\n"
        "        local soc_sum, soc_n = 0, 0\n"
        "        local soc_sample_at, soc_time_unknown = nil, false\n",
        "local power_sample_at = nil",
        "poll timestamp locals",
    )

    text = _replace_once(
        text,
        "        local eso_pbat = {}  -- per-ESO ubat*ibat (+=discharge, -=charge) for the active detector\n",
        "        local eso_pbat = {}  -- per-ESO ubat*ibat (+=discharge, -=charge) for the active detector\n"
        "        local module_socs = {}\n",
        "local module_socs = {}",
        "module_socs local",
    )

    text = _replace_once(
        text,
        "            if u and i then\n"
        "                pbat_sum = pbat_sum + (u * i)\n"
        "                pbat_has_any = true\n",
        "            if u and i then\n"
        "                pbat_sum = pbat_sum + (u * i)\n"
        "                pbat_has_any = true\n"
        "                local stamp = eso_received_at[id]\n"
        "                if stamp then\n"
        "                    power_sample_at = math.min(power_sample_at or stamp, stamp)\n"
        "                else\n"
        "                    power_time_unknown = true\n"
        "                end\n",
        "power_sample_at = math.min(power_sample_at or stamp, stamp)",
        "ESO power_sample_at loop",
    )

    text = _replace_once(
        text,
        '            local soc = tonumber(extract_val(d, "soc"))\n'
        "            if soc then\n"
        "                -- Ferroamp sends percent (External API spec, revision E).\n"
        "                -- Reading 1 or less as a fraction took a pack at 0.9 %\n"
        "                -- for one at 90 %.\n"
        "                soc = soc / 100\n",
        '            local soc = tonumber(extract_val(d, "soc"))\n'
        "            if soc then\n"
        "                local stamp = eso_received_at[id]\n"
        "                if stamp then\n"
        "                    soc_sample_at = math.min(soc_sample_at or stamp, stamp)\n"
        "                else\n"
        "                    soc_time_unknown = true\n"
        "                end\n"
        "                -- Ferroamp sends percent (External API spec, revision E).\n"
        "                -- Reading 1 or less as a fraction took a pack at 0.9 %\n"
        "                -- for one at 90 %.\n"
        "                soc = soc / 100\n"
        "                module_socs[tostring(id)] = {\n"
        "                    soc_pct = soc * 100,\n"
        "                    sample_at = (host.unix_ms() - (now - eso_ts_by_id[id])) / 1000,\n"
        "                }\n",
        "module_socs[tostring(id)]",
        "ESO soc_sample_at and module_socs",
    )

    text = _replace_once(
        text,
        "            battery = { w = -pbat_sum }\n",
        "            battery = { w = -pbat_sum,\n"
        "                power_sample_at = not power_time_unknown and power_sample_at or nil }\n",
        "power_sample_at = not power_time_unknown",
        "battery power_sample_at (ESO)",
    )

    text = _replace_once(
        text,
        "            if ehub_pbat then battery = { w = -ehub_pbat } end\n",
        "            if ehub_pbat then battery = { w = -ehub_pbat, power_sample_at = ehub_received_at } end\n",
        "power_sample_at = ehub_received_at",
        "battery power_sample_at (ehub)",
    )

    text = _replace_once(
        text,
        "        if battery then\n"
        "            if v_n   > 0 then battery.v = v_sum / v_n end\n",
        "        if battery then\n"
        "            battery.modules = module_socs\n"
        "            if v_n   > 0 then battery.v = v_sum / v_n end\n",
        "battery.modules = module_socs",
        "battery.modules assignment",
    )

    text = _replace_once(
        text,
        "            if soc_ehub then\n"
        "                battery.soc = soc_ehub\n"
        "            elseif soc_weighted then\n"
        "                battery.soc = soc_weighted\n"
        "            elseif soc_eso_mean then\n"
        "                battery.soc = soc_eso_mean\n"
        "            end\n",
        "            if soc_ehub then\n"
        "                battery.soc = soc_ehub\n"
        "                battery.soc_sample_at = last_ehub_soc_received_at\n"
        "            elseif soc_weighted then\n"
        "                battery.soc = soc_weighted\n"
        "                battery.soc_sample_at = not soc_time_unknown and soc_sample_at or nil\n"
        "            elseif soc_eso_mean then\n"
        "                battery.soc = soc_eso_mean\n"
        "                battery.soc_sample_at = not soc_time_unknown and soc_sample_at or nil\n"
        "            end\n",
        "battery.soc_sample_at = last_ehub_soc_received_at",
        "battery.soc_sample_at selection",
    )

    # cmd.balance (scheduled maintenance) may pass the normal 95% dispatch
    # margin. Upstream 2.3.0 moved the limit gate into pack_at_limit() and
    # queues battery orders, so thread the flag through both paths. Power
    # scaling/clamps and the hardware BMS remain intact; discharge floor
    # is not exempted.
    text = _replace_once(
        text,
        "local function pack_at_limit(power_w, now)\n",
        "local function pack_at_limit(power_w, now, balance)\n"
        "    -- EnergyWizard local addition (#343): only scheduled maintenance\n"
        "    -- may pass the normal 95% dispatch margin.\n"
        "    if power_w > 0 and balance == true then return false end\n",
        "pack_at_limit(power_w, now, balance)",
        "pack_at_limit balance",
    )
    text = _replace_once(
        text,
        "local function is_stop(power_w, now)\n"
        "    return power_w == 0 or pack_at_limit(power_w, now)\n",
        "local function is_stop(power_w, now, balance)\n"
        "    return power_w == 0 or pack_at_limit(power_w, now, balance)\n",
        "is_stop(power_w, now, balance)",
        "is_stop balance",
    )
    text = _replace_once(
        text,
        "local function send_battery(power_w, now)\n",
        "local function send_battery(power_w, now, balance)\n",
        "send_battery(power_w, now, balance)",
        "send_battery balance",
    )
    text = _replace_once(
        text,
        "        if pack_at_limit(power_w, now) then\n",
        "        if pack_at_limit(power_w, now, balance) then\n",
        "pack_at_limit(power_w, now, balance) then",
        "send_battery pack_at_limit balance",
    )
    text = _replace_once(
        text,
        "            first = hub.mode ~= \"idle\" and is_stop(b.power_w, now)\n",
        "            first = hub.mode ~= \"idle\" and is_stop(b.power_w, now, b.balance)\n",
        "is_stop(b.power_w, now, b.balance)",
        "send_waiting is_stop balance",
    )
    text = _replace_once(
        text,
        "            send_battery(b.power_w, now)\n",
        "            send_battery(b.power_w, now, b.balance)\n",
        "send_battery(b.power_w, now, b.balance)",
        "send_waiting send_battery balance",
    )
    text = _replace_once(
        text,
        "            hub.next_bat = { power_w = power_w }\n"
        "            if hub.mode == \"idle\" or not is_stop(power_w, now) then\n",
        "            hub.next_bat = { power_w = power_w, balance = cmd and cmd.balance == true }\n"
        "            if hub.mode == \"idle\" or not is_stop(power_w, now, cmd and cmd.balance == true) then\n",
        "balance = cmd and cmd.balance == true",
        "driver_command queue balance",
    )
    text = _replace_once(
        text,
        "        return send_battery(power_w, now)\n",
        "        return send_battery(power_w, now, cmd and cmd.balance == true)\n",
        "send_battery(power_w, now, cmd and cmd.balance == true)",
        "driver_command send_battery balance",
    )

    return _patch_ferroamp_signed_current(text)


_NOTICE_SIGNED_CURRENT_ROWS = (
    "| `ferroamp.lua` | 2026-12-28 | EnergyWizard: signed per-phase meter current (iext RMS magnitude signed by phase power; a missing phase or phase power omits l*_a instead of sending 0). Local version bump 2.3.0 -> 2.3.1. | |",
    "| `ferroamp_modbus.lua` | 2026-12-28 | EnergyWizard: signed per-phase meter current (RMS magnitude signed by phase power; without phase power l*_a is omitted, never 0). Local version bump 2.2.4 -> 2.2.5. | |",
)


def render_notice(existing_notice: str | None, count: int, full_sha: str, date_str: str) -> str:
    short_sha = full_sha[:12]
    if existing_notice and "deye-svk.lua" in existing_notice and "har gett sitt OK" not in existing_notice and "Tidigare lokal ändring" in existing_notice:
        text = existing_notice
        text = re.sub(r"Lua-drivrutinerna här \(\d+ st\)", f"Lua-drivrutinerna här ({count} st)", text)
        text = re.sub(
            r"\[`[0-9a-f]+`\]\(https://github\.com/srcfl/device-drivers/tree/[0-9a-f]+\) \(hämtade\s+\d{4}-\d{2}-\d{2}\)",
            f"[`{short_sha}`](https://github.com/srcfl/device-drivers/tree/{full_sha}) (hämtade\n{date_str})",
            text,
        )
        text = re.sub(r"The Lua drivers here \(\d+\)", f"The Lua drivers here ({count})", text)
        text = re.sub(
            r"commit `[0-9a-f]+` \(fetched \d{4}-\d{2}-\d{2}\)",
            f"commit `{short_sha}` (fetched {date_str})",
            text,
        )
        # Lokala patchar som tillkommit sedan NOTICE skrevs (teckenfixen
        # 2026-12-28) ska synas i tabellen även när filen bevaras.
        for row in reversed(_NOTICE_SIGNED_CURRENT_ROWS):
            if row in text:
                continue
            lines = text.split("\n")
            anchor = next((i for i, line in enumerate(lines)
                           if line.startswith("| `ferroamp.lua` | 2026-11-13")), None)
            if anchor is None:
                text = text.replace("\n\nDrivrutinerna körs", f"\n{row}\n\nDrivrutinerna körs", 1)
            else:
                lines.insert(anchor + 1, row)
                text = "\n".join(lines)
        text = text.replace(
            "Remaining local changes from upstream are carried on `ferroamp.lua` as listed",
            "Remaining local changes from upstream are carried on `ferroamp.lua` and `ferroamp_modbus.lua` as listed")
        return text
    return DEFAULT_NOTICE_TEMPLATE.format(count=count, short_sha=short_sha, full_sha=full_sha, date=date_str)


def update_doc_counts(count: int, date_str: str, check_only: bool) -> list[str]:
    changed = []
    targets = [
        (
            ROOT / "docs" / "batterier-och-vaxelriktare.md",
            [
                (r"\d+ drivrutiner i `smartbox/ftw_drivers/`", f"{count} drivrutiner i `smartbox/ftw_drivers/`"),
                (r"\(\d+ st, synkade från Sourceful\)", f"({count} st, synkade från Sourceful)"),
                (r"Senast genomgången \d{4}-\d{2}-\d{2}\.", f"Senast genomgången {date_str}."),
            ],
        ),
        (
            ROOT / "README.sv.md",
            [
                (r"\d+ medföljande Sourceful FTW-drivrutiner", f"{count} medföljande Sourceful FTW-drivrutiner"),
            ],
        ),
        (
            ROOT / "README.md",
            [
                (r"\d+ bundled Sourceful FTW drivers", f"{count} bundled Sourceful FTW drivers"),
            ],
        ),
        (
            ROOT / "README.en.md",
            [
                (r"\d+ bundled Sourceful FTW drivers", f"{count} bundled Sourceful FTW drivers"),
            ],
        ),
        (
            ROOT / "docs" / "index.html",
            [
                (r"\d+ FTW-drivrutiner ingår", f"{count} FTW-drivrutiner ingår"),
                (r"\d+ drivrutiner provas läsande", f"{count} drivrutiner provas läsande"),
            ],
        ),
        (
            ROOT / "docs" / "en" / "supported-hardware.md",
            [
                (r"\(\d+ bundled Sourceful FTW drivers\)", f"({count} bundled Sourceful FTW drivers)"),
            ],
        ),
        (
            ROOT / "docs" / "en" / "index.html",
            [
                (r"\d+ FTW drivers bundled", f"{count} FTW drivers bundled"),
            ],
        ),
    ]
    for path, subs in targets:
        if not path.is_file():
            continue
        orig = path.read_text(encoding="utf-8")
        new = orig
        for pat, rep in subs:
            new = re.sub(pat, rep, new)
        if new != orig:
            changed.append(path.relative_to(ROOT).as_posix())
            if not check_only:
                path.write_text(new, encoding="utf-8")
    return changed


def verify_lua_drivers(target_dir: Path) -> int:
    """Verify every .lua file compiles and executes cleanly in lupa's LuaRuntime."""
    try:
        from lupa import LuaRuntime
    except ImportError:
        print("WARN: lupa not installed; skipping Lua verification", file=sys.stderr)
        return 0

    files = sorted(target_dir.glob("*.lua"))
    for path in files:
        if path.name in BLOCKED_DRIVERS:
            raise RuntimeError(f"Blocked driver {path.name} present in {target_dir}")
        runtime = LuaRuntime(unpack_returned_tuples=True, register_eval=False)
        src = path.read_text(encoding="utf-8")
        g = runtime.globals()
        for name in ("os", "io", "dofile", "loadfile", "require", "package", "debug"):
            g[name] = None
        host = runtime.table()
        noop = lambda *a, **k: None
        nil_err = lambda *a, **k: (None, "offline test")
        for fn in (
            "log", "set_make", "set_model", "set_sn", "set_rated_w", "set_warmup_s",
            "set_poll_interval", "set_device_fault", "set_watchdog_timeout_s",
            "set_command_timeout_s", "set_calibrating", "emit", "emit_metric",
            "http_cookies_clear", "persist_secret", "ws_close", "tcp_close",
        ):
            host[fn] = noop
        for fn in (
            "modbus_read", "modbus_write", "write", "modbus_write_multi", "write_registers",
            "http_get", "http_post", "http_put", "http_patch", "http_request",
            "ws_open", "ws_send", "tcp_open", "aes_gcm_decrypt", "serial_read", "json_decode",
        ):
            host[fn] = nil_err
        host.now_ms = host.millis = lambda: 1000
        host.unix_ms = lambda: 1700000000000
        host.sleep = noop
        host.site_location = lambda: None
        host.json_encode = lambda v: "{}"
        host.mqtt_subscribe = lambda *a: True
        host.mqtt_messages = lambda *a: runtime.table()
        host.mqtt_publish = lambda *a: None
        host.ws_messages = lambda *a: runtime.table()
        host.ws_is_open = lambda: False
        host.tcp_recv = lambda *a: ""
        host.tcp_is_open = lambda: False
        host.serial_available = lambda: 0
        host.reserve_vehicle_wake = lambda *a: False
        host.decode_i16 = lambda v: 0
        host.decode_u16 = lambda v: 0
        host.decode_u32_be = lambda hi, lo: 0
        host.decode_i32_be = lambda hi, lo: 0
        host.decode_u32_le = lambda lo, hi: 0
        host.decode_i32_le = lambda lo, hi: 0
        host.decode_f32_be = lambda hi, lo: 0.0
        host.decode_f32 = lambda hi, lo: 0.0
        host.decode_u32 = lambda hi, lo: 0
        host.decode_u64 = lambda a, b, c, d: 0
        host.decode_string = lambda *a: ""
        host.scale = lambda v, sf: float(v) * (10 ** int(sf or 0))
        g.host = host
        runtime.execute(src)
        assert g.PROTOCOL, f"{path.name}: missing PROTOCOL"
        if g.driver_init is not None:
            cfg = runtime.table_from(
                {
                    "sn": "", "type": "lua", "profile": "", "host": "192.0.2.1",
                    "port": 502, "unit_id": 1, "gateway_serial": "ew-sync-check",
                    "ders": runtime.table(),
                },
                recursive=True,
            )
            try:
                g.driver_init(cfg)
            except Exception as exc:
                msg = str(exc)
                expected_offline = (
                    "required" in msg
                    or "login failed" in msg
                    or "missing" in msg.lower()
                )
                if not expected_offline:
                    raise RuntimeError(f"{path.name}: unexpected driver_init error: {msg}") from exc
    return len(files)


def sync_from_repo(repo: Path, ref: str, target_dir: Path, check_only: bool, update_docs: bool) -> int:
    full_sha = _git(repo, "rev-parse", ref).strip()
    date_str = _git(repo, "log", "-n", "1", "--format=%cs", ref).strip()
    tree = _git(repo, "ls-tree", "-r", "--name-only", ref, "drivers/lua/").splitlines()
    upstream_lua = {}
    for rel in sorted(tree):
        if not rel.endswith(".lua"):
            continue
        name = Path(rel).name
        if name in BLOCKED_DRIVERS:
            continue
        raw = _git(repo, "show", f"{ref}:{rel}")
        if name == "ferroamp.lua":
            raw = patch_ferroamp(raw)
        elif name == "ferroamp_modbus.lua":
            raw = patch_ferroamp_modbus(raw)
        upstream_lua[name] = raw

    desired: dict[str, bytes] = {}
    for name, text in upstream_lua.items():
        desired[name] = text.encode("utf-8")
    for src_name, dst_name in UPSTREAM_META_MAP.items():
        desired[dst_name] = subprocess.check_output(
            ["git", "-C", str(repo), "show", f"{ref}:{src_name}"]
        )

    existing_notice = (target_dir / "NOTICE.md").read_text(encoding="utf-8") if (target_dir / "NOTICE.md").is_file() else None
    desired["NOTICE.md"] = render_notice(existing_notice, len(upstream_lua), full_sha, date_str).encode("utf-8")

    diffs: list[str] = []
    if not target_dir.exists() and not check_only:
        target_dir.mkdir(parents=True, exist_ok=True)

    existing_files = {p.name: p for p in target_dir.iterdir() if p.is_file()} if target_dir.exists() else {}
    for stale in sorted(set(existing_files) - set(desired)):
        if stale.endswith(".lua") or stale.startswith("UPSTREAM-"):
            diffs.append(f"DELETE {stale}")
            if not check_only:
                existing_files[stale].unlink()

    for name, content in sorted(desired.items()):
        p = target_dir / name
        cur = p.read_bytes() if p.is_file() else None
        if cur != content:
            diffs.append(f"UPDATE {name}")
            if not check_only:
                p.write_bytes(content)

    if update_docs:
        diffs.extend(update_doc_counts(len(upstream_lua), date_str, check_only=check_only))

    if check_only:
        if diffs:
            print(f"FTW drift detected ({len(diffs)} changes vs {full_sha[:12]}):")
            for d in diffs:
                print(f"  {d}")
            return 1
        print(f"OK: {target_dir} matches upstream {full_sha[:12]} ({len(upstream_lua)} drivers)")
        return 0

    verified = verify_lua_drivers(target_dir)
    print(f"Synced {len(upstream_lua)} FTW drivers from {full_sha[:12]} ({date_str}); verified {verified} in LuaRuntime; {len(diffs)} file changes.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Sync Sourceful FTW Lua drivers into smartbox/ftw_drivers/")
    ap.add_argument("--source-repo", type=Path, help="Local path to srcfl/device-drivers checkout (clones if omitted)")
    ap.add_argument("--ref", default="main", help="Git ref to sync from (default: main)")
    ap.add_argument("--target-dir", type=Path, default=DEFAULT_TARGET, help="Target directory (default: smartbox/ftw_drivers)")
    ap.add_argument("--check", action="store_true", help="Verify whether target matches upstream without writing")
    ap.add_argument("--check-or-apply", action="store_true", help="Apply sync updates if upstream differs (default mode)")
    ap.add_argument("--no-docs", action="store_true", help="Do not update driver counts in docs/README")
    args = ap.parse_args()

    update_docs = (args.target_dir.resolve() == DEFAULT_TARGET.resolve()) and not args.no_docs

    if args.source_repo is not None:
        return sync_from_repo(args.source_repo, args.ref, args.target_dir, args.check, update_docs)

    with tempfile.TemporaryDirectory() as tmp:
        clone_dir = Path(tmp) / "device-drivers"
        subprocess.check_call(
            ["git", "clone", "--depth", "1", "--branch", args.ref, UPSTREAM_URL, str(clone_dir)]
        )
        return sync_from_repo(clone_dir, "HEAD", args.target_dir, args.check, update_docs)


if __name__ == "__main__":
    raise SystemExit(main())
