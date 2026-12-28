"""#1020: förvalda autopilotprofiler per hustyp.

Komfortband, laddtid och säkring föreslås utifrån den utrustning huset
redan har. Inget sparas förrän ägaren bekräftar. Saknas underlag gissas
ingen hustyp — ägaren väljer. Styrläget ändras inte.
"""
from __future__ import annotations

PROFILES = {
    "pump_battery": {
        "id": "pump_battery",
        "title": "Värmepump och batteri",
        "indoor_min": 19.0,
        "indoor_max": 23.0,
        "car_ready_time": None,
        "fuse_a": 25,
    },
    "pump_car": {
        "id": "pump_car",
        "title": "Värmepump och bil",
        "indoor_min": 19.0,
        "indoor_max": 22.5,
        "car_ready_time": "07:00",
        "fuse_a": 25,
    },
    "direct_electric": {
        "id": "direct_electric",
        "title": "Direktel",
        "indoor_min": 19.0,
        "indoor_max": 22.0,
        "car_ready_time": None,
        "fuse_a": 20,
    },
    "solar_no_battery": {
        "id": "solar_no_battery",
        "title": "Sol utan batteri",
        "indoor_min": 19.0,
        "indoor_max": 22.5,
        "car_ready_time": None,
        "fuse_a": 25,
    },
}


def _present(cfg) -> set[str]:
    import progressive
    assessed = progressive.assess(cfg if isinstance(cfg, dict) else None)
    return set(assessed.get("present") or [])


def suggested_id(cfg) -> str | None:
    """Hustyp bara när utrustningen räcker. Annars None, ingen gissning."""
    if not isinstance(cfg, dict):
        return None
    present = _present(cfg)
    hp = cfg.get("heat_pump") if isinstance(cfg.get("heat_pump"), dict) else {}
    electric = cfg.get("electric_heat") if isinstance(cfg.get("electric_heat"), dict) else {}
    has_pump = bool(hp.get("enabled") and (hp.get("entities") or hp.get("driver")))
    has_direct = bool(electric.get("enabled") and electric.get("zones"))
    if has_pump and "battery" in present:
        return "pump_battery"
    if has_pump and "car" in present:
        return "pump_car"
    if has_direct and not has_pump:
        return "direct_electric"
    if "solar" in present and "battery" not in present:
        return "solar_no_battery"
    return None


def profile(profile_id: str) -> dict | None:
    raw = PROFILES.get(str(profile_id or ""))
    return dict(raw) if raw else None


def catalog(cfg, fuse_a=None) -> dict:
    suggested = suggested_id(cfg)
    fuse = None
    try:
        fuse = int(fuse_a) if fuse_a is not None else None
    except (TypeError, ValueError):
        fuse = None
    if fuse is None and isinstance(cfg, dict):
        try:
            fuse = int((cfg.get("fuse") or {}).get("main_fuse_a"))
        except (TypeError, ValueError):
            fuse = None
    profiles = []
    for item in PROFILES.values():
        row = dict(item)
        if fuse:
            row["fuse_a"] = fuse
        profiles.append(row)
    return {
        "suggested": suggested,
        "guessed": suggested is not None,
        "profiles": profiles,
    }


def confirm_payload(profile_id: str, fuse_a=None) -> dict:
    chosen = profile(profile_id)
    if not chosen:
        raise ValueError("profile")
    out = {
        "indoor_min": chosen["indoor_min"],
        "indoor_max": chosen["indoor_max"],
    }
    if chosen.get("car_ready_time"):
        out["car_ready_time"] = chosen["car_ready_time"]
    try:
        amps = int(fuse_a) if fuse_a is not None else int(chosen["fuse_a"])
    except (TypeError, ValueError):
        raise ValueError("fuse") from None
    if amps not in (16, 20, 25, 32, 35, 40, 50, 63):
        raise ValueError("fuse")
    out["fuse_a"] = amps
    return out
