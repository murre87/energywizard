"""Daily operating limits, distinct from the configured maintenance ceiling.

The inverter/battery may enforce its own minimum SoC above the user's
reserve (issue #927: a Ferroamp stops discharging at 15 % even with the
EnergyWizard reserve at 0). When a driver reports that floor
(``min_soc_pct`` in its state) or the installation configures it
(``battery.device_min_soc``), the effective lower limit is
``max(user reserve, device minimum)`` so the plan never counts energy the
battery will not deliver. Without a reported/configured device minimum the
behaviour is exactly as before.
"""
import math


def _device_min(value):
    """A driver-reported floor is untrusted data: anything that is not a
    finite percentage in [0, 100) means 'not reported', never an error that
    would stop planning altogether."""
    if type(value) not in (int, float) or not math.isfinite(value):
        return None
    value = float(value)
    return value if 0 <= value < 100 else None


def resolve(config, overrides=None, device_min_soc=None):
    values = dict(config)
    overrides = overrides or {}
    # Idempotent: an already-resolved config carries the user's own reserve
    # separately, so re-resolving (planner, control) cannot raise it twice.
    reserve = float(config.get('user_reserve_soc', config.get('reserve_soc', 20)))
    maximum = float(config.get('max_soc', 100))
    # Legacy: a config from before the maintenance ceiling existed may carry
    # only max_soc < 100 and no normal_max_soc. That max_soc WAS the user's
    # daily cap, so it is an explicit normal ceiling (normal falls back to
    # maximum below) - otherwise auto/solar surplus would charge past it.
    # max_soc == 100 without a normal ceiling stays non-explicit, as before.
    explicit = ('battery_normal_max_soc' in overrides or maximum < 100 or
                config.get('normal_ceiling_explicit', config.get('normal_max_soc') is not None))
    normal = overrides.get('battery_normal_max_soc', config.get('normal_max_soc'))
    if 'battery_normal_max_soc' in overrides and normal is None:
        raise ValueError('Explicit normal battery ceiling required')
    buffer = overrides.get('battery_discharge_buffer_soc', config.get('discharge_buffer_soc', 0))
    normal = maximum if normal is None else normal
    for value in (normal, buffer):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError('Finite battery SOC limits required')
    if not (0 <= reserve < maximum <= 100 and 0 <= buffer <= 20
            and reserve + buffer < normal <= maximum):
        raise ValueError('Battery reserve plus buffer must be below normal ceiling and maintenance maximum')
    # A fresh driver reading wins over the configured fallback; either may
    # be absent. The source is kept so the UI can say whose limit applies.
    device = _device_min(device_min_soc)
    source = 'driver' if device is not None else None
    if device is None:
        device = _device_min(config.get('device_min_soc'))
        source = config.get('device_min_soc_source') if device is not None else None
        if source not in ('driver', 'config'):
            source = 'config' if device is not None else None
    buffer = float(buffer)
    values.update(reserve_soc=max(reserve, device or 0.0), user_reserve_soc=reserve,
                  device_min_soc=device, device_min_soc_source=source,
                  discharge_floor_source=('device' if device is not None and device >= reserve + buffer
                                          else 'user'),
                  max_soc=maximum,
                  normal_max_soc=float(normal), discharge_buffer_soc=buffer,
                  discharge_floor_soc=max(reserve + buffer, device or 0.0),
                  normal_ceiling_explicit=explicit)
    return values
