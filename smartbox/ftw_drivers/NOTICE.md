# FTW-drivrutiner / FTW drivers

**Svenska.** Lua-drivrutinerna här (103 st) kommer från [srcfl/device-drivers](https://github.com/srcfl/device-drivers),
Copyright 2026 Sourceful Labs AB and contributors, commit
[`81c0eba787d0`](https://github.com/srcfl/device-drivers/tree/81c0eba787d07cadf8d09da230eb713cd562f923) (hämtade
2026-12-31). De används och sprids enligt upstreams licens: **GNU AGPL-3.0 only**, med de villkor och notiser som står i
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

**English.** The Lua drivers here (103) come from [srcfl/device-drivers](https://github.com/srcfl/device-drivers),
Copyright 2026 Sourceful Labs AB and contributors, commit `81c0eba787d0` (fetched 2026-12-31). They are used and
distributed under the upstream license, **GNU AGPL-3.0 only**, with the terms and notices in the upstream files that
are included here unchanged (`UPSTREAM-LICENSE`, `UPSTREAM-NOTICE`, `UPSTREAM-LICENSING.md`,
`UPSTREAM-THIRD_PARTY_NOTICES.md`). No separate permission from Sourceful exists or is claimed beyond the license.
Remaining local changes from upstream are carried on `ferroamp.lua` and `ferroamp_modbus.lua` as listed in the table above (previous local fixes
for `deye-svk.lua`, `saj.lua`, and `heishamon.lua` have been merged upstream), and fixes are sent upstream as pull requests.
