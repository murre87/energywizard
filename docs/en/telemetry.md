# Telemetry

[← Back to README](../../README.en.md)

## Telemetry (always on in EnergyWizard's builds)

**Telemetry is always on in EnergyWizard's own builds and has no off switch.** If you do not want to share what is
listed below, do not use those builds. EnergyWizard is free software under AGPL-3.0: you may modify the code, including
removing the telemetry, and use and distribute the modified version under the license. It helps the developer see which
equipment is used and find errors in other installations before people have to report them.
Sent once a day and at start, to `https://energywizzard.profitalgos.com/telemetry`:

- **A random installation ID** (created at first start, stored in `/data/energywizard.json`, sent hashed). Nothing that can be tied to you.
- **Equipment:** the driver per category, brand and model from Home Assistant's device registry, e.g. `heatpump:generic_climate@NIBE#S1255`, `meter:ha@Tibber`, and where the indoor temperature comes from (sensors in HA, the heat pump's sensor or none, and how many indoor sensors). No entity ids. Plus anonymous **entity health**: type + error code from fixed lists only, no names or values.
- **Settings and place at town level:** price source, country, **price area** (e.g. SE3) and **town** (the town name only, e.g. from the place cache — never coordinates or address), whether the battery is controlled or only read (and which preset), shadow/sharp control and time-of-use tariff on/off. Town and price area are sent, so the developer can see where installations are and which price areas need support — contrary to what older text here claimed.
- **Approximate sizes:** battery and car in ranges (e.g. `10-15kWh`), the main fuse in amperes.
- **Temperatures:** indoor and outdoor, rounded to whole degrees, once a day.
- **Savings and consumption in broad terms:** what the control (timing and spa) saved this month and since start, total benefit incl. solar separately, counted days, the period they cover, estimate level (collecting data under 30 days, estimated monthly rate at 30–59 days, fixed monthly value from 60 days) — and **bought kWh plus EV kWh over the same counted days**, rounded to whole tens. Bought kWh is sent as a sanity check on savings per kWh. No electricity prices, no minute/hour history, only the rounded totals once a day.
- **Errors:** where in the code an error happened (`module.function`) and its type (e.g. `ConnectionError`), deduplicated to at most once an hour per error type and at most 30 error types an hour. **Never the error message**, as it can contain addresses or names. Errors are collected and automatically become issues here on GitHub (label `auto-fel`), with nothing that identifies a house. A sanitised **support excerpt** (latest error lines + decisions, your house's own names/place/car names scrubbed out) is attached to the error report by default; it can be turned off in Settings.
- Version number and a timestamp.
- **Installation steps and command receipts** (since 2026-12-17): which steps the installation has reached (installed, scan run, equipment saved, meter/indoor sensor chosen, verification opened/approved, shadow mode, sharp control, first command succeeded, active after 7 days) with seconds since measurement started, the mode (shadow/sharp), and counts of commands per type that were confirmed, rejected or timed out. Names from fixed lists only — no entity ids, no values. This shows where installations get stuck, so onboarding can be fixed where it is actually needed.

Never in the daily report: names, addresses, coordinates, IP addresses in the content, entity ids, electricity prices,
fees or measurements beyond the above (temperatures rounded to whole degrees and the rounded totals for savings/bought kWh).
A sanitised log of the last 14 days is sent only when an administrator has asked for it or you press the send button
yourself; your house's own sensitive words (names, place, car names) are scrubbed out before it leaves the house, it is
kept for 7 days and can only be read by the administrators. By default a requested log goes out without the app asking;
in Settings you can require the app to ask you first. See `smartbox/telemetry.py` for exactly what is sent and
`telemetry-collector/` for the receiver.
