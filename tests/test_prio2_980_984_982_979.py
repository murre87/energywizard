"""Prio 2: #980 verifiering värde/persistens/komfort, #984 utrustning som
inte finns, #982 exportgräns bara när styrbar, #979 procentfältbredder."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))
import house_config  # noqa: E402
import verification as v  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
FULL = {
    "_fuse_in_file": True, "fuse": {"main_fuse_a": 20},
    "power_meter": {"driver": "tibber_pulse"},
    "evs": [{"id": "a", "name": "Bil", "charger": {"id": "box1"}}],
    "heat_pump": {"enabled": True, "driver": "shelly",
                  "entities": {"water_temp": "sensor.vv", "outdoor_temp": "sensor.ute"}},
    "solar": {"enabled": True}, "spa": {"enabled": False},
}


# ---- #980 (2): delbekräftelser per kort, kvitto förifyller oförändrade ----

def test_draft_nollstaller_bara_andrat_kort():
    items = v.build_items(FULL, {}, indoor_labels=["Hall"])
    draft = v.make_draft(items, ["spabad", "sakring"], "owner", 123)
    changed = v.build_items({**FULL, "fuse": {"main_fuse_a": 25}}, {}, indoor_labels=["Hall"])
    # Säkringen ändrades: bara den kortet nollställs, spabadet kommas ihåg.
    assert v.draft_answers(draft, changed) == ["spabad"]
    assert v.draft_answers(draft, items) == ["spabad", "sakring"]


def test_kvitto_forifyller_oforandrade_kort():
    items = v.build_items(FULL, {}, indoor_labels=["Hall"])
    rec = v.receipt(items, "owner", 123)
    changed = v.build_items({**FULL, "spa": {"enabled": True, "driver": "balboa",
                                             "entities": {"climate": "climate.spa"}}},
                            {}, indoor_labels=["Hall"])
    assert not v.receipt_valid(rec, changed)
    unchanged = v.unchanged_answers(rec, changed)
    assert "spabad" not in unchanged and len(unchanged) == 13
    # Äldre kvitto utan per-kort-hash jämförs på sparad text.
    old = {"answers": {i["id"]: i["confirmed_as"] for i in items}}
    assert v.unchanged_answers(old, changed) == unchanged


# ---- #980 (3): komfortgränser konkreta + validerade, även utan pump ----

def test_komfortkortet_visar_granserna():
    settings = {"comfort_limits": {"indoor_min": 19.0, "indoor_max": 22.5,
                                   "hot_water_min": 42.0, "car_ready_time": "06:45"}}
    items = {i["id"]: i for i in v.build_items({}, settings, indoor_labels=[])}
    desc = items["komfort"]["desc"]
    assert "lägsta innetemperatur 19 °C" in desc
    assert "lägsta varmvatten 42 °C" in desc
    assert "bilen klar senast kl 06:45" in desc
    assert items["komfort"]["no_label"] == "Ändra gränser"


def test_komfortgranser_valideras_server_side():
    out = v.clean_comfort_limits({"indoor_min": 19, "indoor_max": 22.5,
                                  "hot_water_min": 40, "car_ready_time": "07:00"})
    assert out == {"indoor_min": 19.0, "indoor_max": 22.5,
                   "hot_water_min": 40.0, "car_ready_time": "07:00"}
    for bad in ({"indoor_min": 10}, {"hot_water_min": 80}, {"car_ready_time": "25:00"},
                {"indoor_min": 22, "indoor_max": 21}, {}):
        with pytest.raises(ValueError):
            v.clean_comfort_limits(bad)


def test_komforteditorn_har_alla_falt():
    js = open(os.path.join(ROOT, "webdashboard/static/verification.js")).read()
    for field in ("vcomfortmin", "vcomfortmax", "vcomfortwater", "vcomfortcar",
                  "vcomfortthermal", "vcomfortthermalon",
                  "api/verification/comfort", "api/schedule"):
        assert field in js


# ---- #982: exportgräns bara när styrbar ----

@pytest.mark.parametrize("solar,expected", [
    # Growatt via moln: generic_number utan skrivbar entitet = bara läsning.
    ({"enabled": True, "driver": "generic_number",
      "entities": {"power_w": "sensor.growatt_power"}}, False),
    # Sensor döpt till exportgräns är fortfarande inte skrivbar.
    ({"enabled": True, "driver": "generic_number",
      "entities": {"export_limit_pct": "sensor.export_limit"}}, False),
    ({"enabled": True, "driver": "generic_number",
      "entities": {"export_limit_pct": "number.export_limit"}}, True),
    ({"enabled": True, "driver": "generic_number",
      "entities": {"export_limit_w": "number.export_limit_w"}}, True),
    ({"enabled": True, "driver": "solaredge"}, True),
    ({"enabled": True, "driver": "huawei_solar", "entities": {}}, False),
    ({"enabled": True, "driver": "huawei_solar",
      "entities": {"device_id": "abc"}}, True),
    ({"enabled": True, "driver": "modbus_register", "modbus": {"hub": "h"}}, False),
    ({"enabled": True, "driver": "modbus_register",
      "modbus": {"hub": "h", "pct_register": 4001}}, True),
    ({"enabled": True, "driver": "ferroamp_modbus",
      "modbus": {"host": "192.0.2.1"}}, False),          # control ej påslaget
    ({"enabled": True, "driver": "ferroamp_modbus", "control_enabled": True,
      "modbus": {"host": "192.0.2.1"}}, True),
    ({"enabled": False, "driver": "solaredge"}, False),
    ({"enabled": True, "driver": "sungrow"}, False),     # ingen sådan drivrutin
    ({}, False),
])
def test_exportgrans_bara_nar_styrbar(solar, expected):
    assert house_config.solar_can_limit_export({"solar": solar}) is expected


def test_exportgrans_dold_i_ui_nar_ostyrbar():
    js = open(os.path.join(ROOT, "webdashboard/static/app.js")).read()
    assert "Inte tillgänglig för din växelriktare" in js
    assert '${canLimit ? statTile("🚫 Exportgräns"' in js
    assert 'id="solarnotify" disabled' in js


def test_exportstyrning_utgraad_nar_ostyrbar():
    # .card har fadeUp-animation med fill both (slutar opacity 1) som skrev over
    # .row-disabled - exportkorten sag aktiva ut fast vaxelriktaren bara kan lasas.
    css = open(os.path.join(ROOT, "webdashboard/static/style.css")).read()
    assert ".card.row-disabled" in css and "animation:none" in css
    assert "grayscale" in css
    js = open(os.path.join(ROOT, "webdashboard/static/app.js")).read()
    assert 'aria-disabled="true"' in js
    # Ihopfalld som standard nar ostyrbar: details utan open, forklaring inuti,
    # toggle avstangd i rubriken.
    assert '<details class="card row-disabled export-fold"' in js
    assert 'export-fold" open' not in js
    assert 'id="solarauto" disabled' in js
    # ewapp-bladet samma sak: graat, knappar avstangda, arlig text.
    ejs = open(os.path.join(ROOT, "ewapp/static/app.js")).read()
    assert "sheet-disabled" in ejs and "can_limit" in ejs
    assert "Inte tillgänglig för din växelriktare" in ejs
    ecss = open(os.path.join(ROOT, "ewapp/static/style.css")).read()
    assert ".sheet-disabled" in ecss


# ---- #984: utrustning som inte finns ----

def test_equipment_present_tomma_skal_rakas_inte():
    present = house_config.equipment_present({
        "battery": {"enabled": True},                    # tomt skal
        "spa": {"enabled": True},                        # utan drivrutin/entiteter
        "solar": {"enabled": False},
        "heat_pump": {"enabled": False},
        "evs": [{"id": "a", "name": "Bil"}],             # bil utan laddbox
    })
    assert present == {"battery": False, "solar": False, "spa": False,
                       "heat_pump": False, "hotwater": False, "ev": True,
                       "charger": False, "lamps": False}
    present = house_config.equipment_present({
        "battery": {"enabled": True, "capacity_kwh": 10},
        "spa": {"enabled": True, "driver": "balboa", "entities": {"climate": "climate.spa"}},
        "solar": {"enabled": True},
        "electric_heat": {"enabled": True, "zones": [{"id": "z1"}]},
        "evs": [{"id": "a", "charger": {"id": "box1"}}],
        "lamps": {"groups": [{"name": "Hall"}]},
    })
    # Elvärme utan pump ger värme men inget varmvatten via pumpen.
    assert present.pop("hotwater") is False and all(present.values())


def test_984_ui_grar_ut_saknad_utrustning():
    js = open(os.path.join(ROOT, "webdashboard/static/app.js")).read()
    assert "Inget husbatteri är registrerat, så batteriarbitrage" in js
    assert "finns inte i huset, ordningen gäller om den läggs till" in js
    assert "Finns inte i huset – notiserna är inte tillgängliga." in js
    assert "Ingen laddbox är registrerad för bilen" in js
    assert "Inga solceller är registrerade i installationen" in js


# ---- #979: procentfält klipper inte "100 %" ----

def test_979_faltbredder():
    js = open(os.path.join(ROOT, "webdashboard/static/app.js")).read()
    for cls, width in (("sch-s", 88), ("evopen", 88), ("evsolsoc", 88),
                       ("evmax", 88), ("evsolbal", 96), ("evwait", 88),
                       ("evfloor", 88), ("evsolkw", 88), ("sensoff", 88),
                       ("car-kwh", 88)):
        assert f'class="{cls}"' in js
        line = next(x for x in js.splitlines() if f'class="{cls}"' in x)
        assert f"width:{width}px" in line, (cls, line)
    for field in ("ctN", "ctNight"):
        line = next(x for x in js.splitlines() if f'id="{field}"' in x)
        assert "width:88px" in line, (field, line)
