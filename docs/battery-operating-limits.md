# Battery operating limits

Settings → Battery planning lets the owner choose a normal charge ceiling and a
margin above the discharge reserve. Changes invalidate the cached plan and apply
to runtime decisions on the next engine iteration. Invalid combinations are
rejected without changing either setting. Both controls have English and Czech
translations.

```yaml
battery:
  reserve_soc: 10
  discharge_buffer_soc: 2
  normal_max_soc: 90
  max_soc: 100
```

This example stops ordinary forced discharge at 12% and controlled charging at
90%. The native Ferroamp driver independently rechecks SOC before sending a
command. A separately verified small standby reference may still be used above
the underlying 10% reserve to prevent uncontrolled charge/discharge. Standby is
not advertised as an exact zero-power idle.

Qualified, explicitly scheduled balancing retains its separate maintenance target
and returns to the ordinary ceiling afterwards. The normal setting does not enable
balancing or remove its qualification flags. Manual top-ups and negative-price
charging remain subject to the normal ceiling and electrical guards.

Without these optional settings, existing installations retain their configured
`max_soc` and have no added reserve margin. Web settings take precedence over YAML.
The ceiling governs EW's requests and planning; inverter-native limits and the
driver's supported intents still apply. An unsupported idle cannot be represented
as a guaranteed physical stop, and export safeguards remain in force.

## The inverter's own minimum SoC (#927)

The inverter/battery may enforce its own discharge floor above the user's
reserve (for example a Ferroamp stops at 15% with the EnergyWizard reserve at
0). The effective lower limit is then `max(reserve, device minimum)`, so the
plan never counts energy the battery will not deliver. A driver that can read
the floor reports it as `min_soc_pct` in its state (FTW Lua drivers may emit
it; the generic HA driver reads an optional `entities.min_soc`). Where it
cannot be read, set it explicitly:

```yaml
battery:
  reserve_soc: 0
  device_min_soc: 15   # the inverter's own floor, percent
```

A driver reading wins over the configured value. Settings → Battery planning
shows which limit applies and where it came from. Without either, behaviour is
unchanged. This is a planning correction, not a safety change: the inverter's
own limit already protected the battery.

Explicit `battery.max_charge_w` and `battery.max_discharge_w` set the power used
to plan each direction. For an unspecified direction, EW uses the learned
sustained rate when available, then falls back to `max_power_w`. Live charging
feedback can still reduce the schedule's estimate while charging is underway.

## Scheduled hot-water load

The active battery planner can include the bounded hot-water owner's future load:

```yaml
battery:
  hot_water_reservations:
    enabled: true
    background_kw: 0.5  # Explicit background model excluding controlled boosts
```

This is disabled by default. Enabling it replaces the old mixed-history load
forecast with a separate background forecast before adding each scheduled boost
once. EV reservations remain separate. Quarter overlaps, partial first quarters,
maximum runtime and confirmed early completion are respected. A schedule change
invalidates the battery plan immediately rather than waiting for the next quarter.

The background profile learns from fresh, explicit **boost-off** observations only,
using the existing household-load boundary and excluding separately planned EV
load. Historical rows with unknown boost state, active boosts or stale receipts
are not reclassified as boost-free. At least three days of sufficiently covered
hourly samples are required; otherwise the explicit `background_kw` model is used.

The configured electrical power is an estimate, not a power cap or a dedicated
hot-water meter. Ordinary heat-pump operation can remain part of the background;
this separation excludes controlled boosts, not all heat-pump energy. Snapshots
retain the background and modelled reservation separately and replay the effective
forecast and battery limits. Measured residual reconstruction remains a separate
contract; this feature does not relabel modelled data as measured energy.
