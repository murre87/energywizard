"""#926: direktel (Nobö) och luft-luft via HA climate, komfortband,
schema före pris, effekttak lokalt, planner-förvärmning klämd i Core."""
from datetime import datetime, timedelta

import yaml

import discovery
import electric_heat_control as eh
from discovery import discover_house


def _monday(hour):
    day = datetime(2026, 11, 16)
    while day.weekday() != 0:
        day += timedelta(days=1)
    return day.replace(hour=hour)


def _cfg(*zones, control=True):
    return {"enabled": True, "control": control, "zones": list(zones)}


def _zone(**kw):
    base = {"entity": "climate.sovrum", "kind": "direct", "min_c": 15, "max_c": 21}
    base.update(kw)
    return base


def test_zone_kind_rated_room_and_planner_view():
    cfg = _cfg(_zone(kind="luft-luft", rated_w=1200, room="Sovrum",
                     schedule=[{"days": [0], "start": "06:00", "end": "09:00", "temp_c": 20}]),
               _zone(entity="climate.hall", kind="konstigt", rated_w=10))
    zones = eh.zones(cfg)
    assert zones[0]["kind"] == "air_air" and zones[0]["rated_w"] == 1200
    assert zones[1]["kind"] == "direct" and zones[1]["rated_w"] is None
    view = eh.planner_zones(cfg)
    assert view[0]["schedule"] == [{"start": "06:00", "end": "09:00", "temp_c": 20.0, "days": [0]}]
    assert "power" not in view[0]


def test_planner_target_clamped_and_schedule_away_summer_win():
    zone = eh.zones(_cfg(_zone(schedule=[{"days": [0], "start": "06:00", "end": "09:00", "temp_c": 20}])))[0]
    assert eh.target_for(zone, _monday(12), "EXPENSIVE", False, False, False, 99) == (21, "förvärmning")
    assert eh.target_for(zone, _monday(12), "CHEAP", False, False, False, 5) == (15, "förvärmning")
    assert eh.target_for(zone, _monday(7), "EXPENSIVE", False, False, False, 21) == (20, "schema")
    assert eh.target_for(zone, _monday(12), "CHEAP", False, False, True, 21) == (15, "borta")
    assert eh.target_for(zone, _monday(12), "CHEAP", False, True, False, 21) == (15, "sommar")
    # Utan planner-mål: enkel prisstyrning som förut (öppna grunden).
    assert eh.target_for(zone, _monday(12), "CHEAP", False, False, False, None) == (21, "billigt")


def test_air_air_off_gets_heat_mode_before_setpoint_shadow_writes_nothing():
    calls = []
    ctrl = eh.Controller(_cfg(_zone(kind="air_air")))
    done = ctrl.tick(_monday(12), 0.1, 1.0, 0.1, 0, False, False, False,
                     lambda e: 18, lambda e, t: calls.append(("temp", e, t)) or True,
                     lambda *a: None, False,
                     read_mode=lambda e: "cool",
                     write_mode=lambda e, m: calls.append(("mode", e, m)) or True)
    assert calls == [("mode", "climate.sovrum", "heat"), ("temp", "climate.sovrum", 21.0)]
    assert "cool→heat" in done[0]
    # Skugga: inget skrivs, men lägesbytet syns i skuggåtgärden.
    calls.clear(); records = []
    shadow = eh.Controller(_cfg(_zone(kind="air_air"), control=False))
    shadow.tick(_monday(12), 0.1, 1.0, 0.1, 0, False, False, False,
                lambda e: 18, lambda e, t: calls.append(t), lambda w, d: records.append(d), False,
                read_mode=lambda e: "off", write_mode=lambda e, m: calls.append(m))
    assert calls == [] and "off→heat" in records[0]
    # Dyrt/min: ingen aktiv värme, entiteten lämnas i sitt läge.
    calls.clear()
    ctrl.tick(_monday(12), 2.0, 1.0, 0.1, 0, False, False, False,
              lambda e: 21, lambda e, t: calls.append(("temp", t)) or True,
              lambda *a: None, False, read_mode=lambda e: "off",
              write_mode=lambda e, m: calls.append(("mode", m)) or True)
    assert calls == [("temp", 15.0)]


def test_fuse_cap_waits_instead_of_all_on_and_sheds_to_min():
    zones = [_zone(entity=f"climate.z{i}", rated_w=1000) for i in range(3)]
    ctrl = eh.Controller(_cfg(*zones))
    writes, records = [], []
    done = ctrl.tick(_monday(12), 0.1, 1.0, 0.1, 0, False, False, False,
                     lambda e: 15, lambda e, t: writes.append((e, t)) or True,
                     lambda w, d: records.append(d), False, fuse_headroom_w=1500)
    assert writes == [("climate.z0", 21.0)]           # bara den som ryms höjs
    assert len(done) == 1 and len(records) == 2 and "effekttaket" in records[0]
    # Taket redan överskridet: sänk till min_c, aldrig under, även schema.
    sched = _zone(schedule=[{"days": [0], "start": "06:00", "end": "09:00", "temp_c": 21}])
    ctrl2 = eh.Controller(_cfg(sched))
    writes.clear()
    done = ctrl2.tick(_monday(7), 0.1, 1.0, 0.1, 0, False, False, False,
                      lambda e: 21, lambda e, t: writes.append((e, t)) or True,
                      lambda *a: None, False, fuse_headroom_w=-200)
    assert writes == [("climate.sovrum", 15.0)] and "effekttak" in done[0]
    # Okänt huvudrum: ingen spärr (som förut).
    writes.clear()
    ctrl.tick(_monday(12), 0.1, 1.0, 0.1, 0, False, False, False,
              lambda e: 15, lambda e, t: writes.append((e, t)) or True,
              lambda *a: None, False, fuse_headroom_w=None)
    assert len(writes) == 3


def test_discovery_finds_nobo_and_smartir_air_air(monkeypatch):
    monkeypatch.setattr(discovery, "_check_configured_heat_pump", lambda: None)
    entities = [
        dict(e="climate.sovrum", n="Sovrum", m="Nobø", d="nobo1", a="Sovrum"),
        dict(e="sensor.sovrum_w", n="Effekt", m="Nobø", d="nobo1", dc="power", u="W"),
        dict(e="climate.vardagsrum_ac", n="Luft-luft vardagsrum", m="Broadlink", d="bl1", a="Vardagsrum"),
        dict(e="climate.kok", n="Kök", m="Mill", d="mill1", a="Kök"),
    ]
    found = discover_house(entities)
    by_entity = {r["entity"]: r for r in found["radiators"]}
    assert by_entity["climate.sovrum"]["kind"] == "direct"
    assert by_entity["climate.sovrum"]["power"] == "sensor.sovrum_w"
    assert by_entity["climate.vardagsrum_ac"]["kind"] == "air_air"
    assert by_entity["climate.kok"]["kind"] == "direct"


def test_guide_writes_kind_room_rated_schedule(monkeypatch):
    import importlib.util
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    monkeypatch.chdir(root / "webdashboard")
    name = "webdashboard_app_926"
    spec = importlib.util.spec_from_file_location(name, root / "webdashboard" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    text = mod._build_house_config_yaml({"heaters": [{
        "entity": "climate.luft_luft", "name": "Luft-luft", "kind": "air_air",
        "room": "Vardagsrum", "min_c": 18, "max_c": 22, "rated_w": 900,
        "schedule": [{"start": "06:00", "end": "09:00", "temp_c": 99},
                     {"start": "x", "end": "09:00", "temp_c": 21}]}]})
    zone = yaml.safe_load(text)["electric_heat"]["zones"][0]
    assert zone["kind"] == "air_air" and zone["room"] == "Vardagsrum"
    assert zone["rated_w"] == 900
    assert zone["schedule"] == [{"days": [0, 1, 2, 3, 4, 5, 6],
                                  "start": "06:00", "end": "09:00", "temp_c": 22.0}]
    assert eh.zones({"enabled": True, "zones": [zone]})[0]["kind"] == "air_air"
