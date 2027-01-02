# Supported hardware

[← Back to README](../../README.en.md)

## Supported hardware

Everything goes through the device's own Home Assistant integration or a local API, never our own protocol
code against unknown registers. ✅ = running in real homes. The rest is built against the integrations' source
code and waits for a beta tester with real hardware.

| Area | Supported |
|---|---|
| 🌡️ **Heat pump** | ✅ Thermia via Husdata · ✅ anything with a `climate` entity in HA · NIBE S series (local API) · NIBE/Bosch/Atlantic/Daikin via myUplink · Panasonic Aquarea via HeishaMon · Thermia via ThermIQ (HA integration) · CTC/Daikin/Mitsubishi as a named preset via HA climate (unverified, shadow mode first) · Thermia Sigrin/Calibra/Atlas (preset `thermia_sigrin`, unverified, shadow first) · Qvantum QE-6 (preset `qvantum_qe6`, unverified, shadow first) · NIBE F370/F730 (preset, unverified, shadow first) |
| 🔋 **Home battery** | controls: Solax Gen4-6 and Growatt (Solax Modbus), Solis (solis_modbus) and Fronius Gen24 (fronius_modbus), e.g. with BYD HVS, FoxESS (local and cloud), HomeWizard Plug-In Battery · Ferroamp EnergyHub with its own Modbus driver (`ferroamp_modbus`): can control but is unverified on real hardware, so shadow first and control only after explicit on-site commissioning opt-in · reads: Felicity, SolarEdge, GivEnergy, Huawei Luna, Sonnen, Victron and others, plus directly on the network via `driver: ftw` (103 bundled Sourceful FTW drivers): ✅ **SAJ (H2/HS2/HS3**, reading verified on live HS3), **SAJ eManager, Deye/Sunsynk, Sigenergy, Solinteg, Pixii, Atmoce, Sofar, KSTAR, VARTA, AlphaESS, FoxESS H3-Smart** etc. Five planning styles and a choice whether the battery may sell to the grid. |
| ☀️ **Solar** | ✅ SolarEdge · Huawei SUN2000 · Growatt · Sungrow · Fronius · generic export limit (Solis, Solplanet, Sigenergy and others) · directly via `driver: ftw` (SAJ, Deye, Sigenergy, Solinteg, Atmoce, Sofar, KSTAR, AlphaESS, OpenDTU/Hoymiles etc.) |
| ⚡ **Power meter** | ✅ Tibber Pulse · HomeWizard P1 · P1/HAN meters with power in HA |
| 🚗 **EV** | ✅ Tesla · ✅ Nissan · Polestar (reads via HA, unverified) · Zeekr 7X (via HA, unverified) · manual car (name, kWh, manual charge level you update when plugging in) · generic (any HA entity) |
| 🔌 **Charger** | ✅ Easee · built-in OCPP 1.6J server (the charger connects directly to EnergyWizard on port 9000, unverified on Fox/Zeekr hardware, shadow first) · OCPP via HA (e.g. Charge Amps, cFos, FoxESS) · Zaptec Go 2 (max current + charge power, unverified) · Fox ESS A series (OCPP 1.6J or Modbus, unverified) · go-e (via HA) · Sungrow via ha-modbus-manager (unverified) · generic (`switch`/`number`) |
| 🛁 **Spa** | ✅ Gecko · Balboa (the HA integration and BWA Link over MQTT) · Shelly relay |
| 💡 **Lights & plugs** | Lights in HA (own tab + app buttons, **not price-controlled**) · smart plugs in opt-in groups (critical loads excluded) · Broadlink RM4 Mini via SmartIR (state assumed, no feedback) |
| 🏠 **Homey** | Beta: local API client with an allowlist (never locks/alarms), unverified, shadow first; discovery/UI/guide still missing, configuration is manual |

### All brands

Manufacturers only, no model names. Details on what is controlled and what is only read are in the table above and on the [website](https://murre87.github.io/energywizard/en/#utrustning).

- **🌡️ Heat pump:** Atlantic · Bosch · CTC · Daikin · IVT · Mitsubishi · NIBE (incl. F370/F730, unverified preset) · Panasonic · Qvantum (unverified) · Thermia (incl. Sigrin, unverified) · anything with a climate entity in Home Assistant
- **🔋 Home battery:** AlphaESS · Deye · Emaldo · Enphase · Ferroamp · Fox ESS · Fronius · GivEnergy · GoodWe · Growatt · HomeWizard · Huawei · Kostal · KSTAR · Pixii · SAJ · Sigenergy · SMA · Sofar · SolarEdge · Solax · Solinteg · Solis · Sonnen · Sungrow · Sunsynk · Tesla · Varta · Victron
- **☀️ Solar:** AlphaESS · APsystems · Deye · Enphase · Ferroamp · Fox ESS · Fronius · GoodWe · Growatt · Hoymiles · Huawei · Kostal · KSTAR · Pixii · SAJ · Sigenergy · SMA · Sofar · SolarEdge · Solax · Solinteg · Solis · Solplanet · Sungrow · Victron
- **⚡ Power meter:** HomeWizard · Tibber · any P1/HAN meter in Home Assistant
- **🚗 EV:** Nissan · Polestar · Tesla · Zeekr · any car in Home Assistant (e.g. Kia, Škoda, Volkswagen, Volvo) · manual car without an integration
- **🔌 Charger:** Charge Amps · cFos · Easee · Fox ESS · go-e · Sungrow · Zaptec · any OCPP charger (including directly to EnergyWizard's built-in OCPP server)
- **🛁 Spa:** Balboa · BWA Link (MQTT) · Gecko · Shelly (relay)

How the battery behaves depending on your choices, with pictures:
[Do you have a home battery?](https://murre87.github.io/energywizard/en/kunskapsbank/home-battery.html) ·
heat pumps: [Controlling a heat pump by price](https://murre87.github.io/energywizard/en/kunskapsbank/controlling-a-heat-pump-by-price.html).

**Several inverters?** With the generic solar driver (`driver: generic_number`), `pv_power_w` and `today_kwh` can be a
list. Add `sum_inverters: true` under `entities` to add them up. Without it the list is a fallback in order, e.g. the
same inverter over Modbus first and the cloud as backup.

**"Ready by" from Home Assistant:** each car can have a `ready_by` entity (an `input_datetime` with date and time,
time only, or a timestamp sensor) and optionally `ready_soc` (charge level in %). When the time is ahead it overrides
the weekly schedule, and a change replans charging at once:

```yaml
evs:
  - id: car
    entities:
      ready_by: input_datetime.car_ready_by
      ready_soc: input_number.car_ready_percent   # optional, otherwise 100 %
```

**NIBE without a room setpoint** (e.g. via nibegw and the Nibe Heat Pump integration): the setup wizard maps the heating
curve offset (47011) as `curve_offset`, and EnergyWizard controls the pump with it. Default 2 steps per degree around
20.5 °C within −5…+5 (`offset_steps_per_c`, `offset_base_c`, `offset_min`, `offset_max` under `heat_pump:`).

**Your own loads** (e.g. smart plugs on a washing machine or sauna) show as their own rows in "What is drawing power"
and are subtracted from the unexplained load:

```yaml
loads:
  - name: Washing machine
    power: sensor.washer_power
  - name: Sauna
    power: [sensor.sauna_l1_power, sensor.sauna_l2_power]   # a list is summed
  - name: Outdoor lights
    switch: switch.outdoor_lights      # on/off only; rated_w is used while on
    rated_w: 120
```

Missing your brand? The generic drivers (`generic_*`) already cover most cases as long as the device works in
Home Assistant. For brand-specific control, see `smartbox/drivers/*.py` for the interfaces - contributions welcome.

