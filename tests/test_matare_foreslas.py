"""Färjestaden/Krimpen 2026-12-27: hus fastnade utan huvudmätare för
att skanningen aldrig föreslog någon (GRID kände bara Pulse/P1/HAN/
consumption) och ewapp saknade connect_meter-steget helt. Mätaren ska
föreslås i skanningen när den finns i HA, och nästa steg ska alltid
synas när den saknas."""
from pathlib import Path

from discovery import discover_house

ROOT = Path(__file__).resolve().parent.parent


def _power(e, n, dn=None, m=None, u="W", st="800", sc="measurement"):
    return {"e": e, "n": n, "dn": dn, "m": m, "d": "dev1",
            "dc": "power", "u": u, "st": st, "sc": sc}


def test_dsmr_par_foreslas_som_huvudmatare():
    """NL standard-P1: köp/sälj som två sensorer (Krimpen)."""
    ents = [
        _power("sensor.dsmr_reading_electricity_currently_delivered",
               "Electricity currently delivered", dn="DSMR", u="kW", st="0.8"),
        _power("sensor.dsmr_reading_electricity_currently_returned",
               "Electricity currently returned", dn="DSMR", u="kW", st="0"),
        _power("sensor.ratio_charger_power", "Ratio Charger Power",
               dn="Ratio Charger", m="Ratio"),
    ]
    r = discover_house(ents)
    assert r["power_meter"]["entities"] == {
        "import_w": "sensor.dsmr_reading_electricity_currently_delivered",
        "export_w": "sensor.dsmr_reading_electricity_currently_returned"}
    assert any(g["power_entity"].endswith("currently_delivered")
               for g in r["grid_meters"])


def test_homewizard_och_grid_power_foreslas():
    for ents in (
        [_power("sensor.homewizard_power", "HomeWizard Power",
                dn="HomeWizard", m="HomeWizard")],
        [_power("sensor.grid_power", "Grid Power")],
        [_power("sensor.net_power", "Net Power")],
    ):
        r = discover_house(ents)
        assert r["power_meter"] is not None, ents
        assert r["grid_meters"], ents


def test_matareditorns_forslag_foreslas_aven_i_skanningen():
    """Netto-effekt: editorn (#974) rekommenderar den, skanningen var tyst."""
    r = discover_house([_power("sensor.netto_effekt", "Netto effekt")])
    assert r["power_meter"]["entities"]["power_w"] == "sensor.netto_effekt"


def test_laddboxens_effekt_foreslas_aldrig_som_huvudmatare():
    r = discover_house([
        _power("sensor.zaptec_go_power", "Zaptec Go Power",
               dn="Zaptec Go", m="Zaptec")])
    assert r["power_meter"] is None
    assert r["grid_meters"] == []


def test_nasta_steg_matare_syns_i_ewapp_och_godkannkortet():
    ewapp = (ROOT / "ewapp/static/app.js").read_text(encoding="utf-8")
    for step in ("connect_meter", "choose_fuse", "verify_sharp"):
        assert step in ewapp, step
    wd = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert "Elmätare hittades inte i skanningen" in wd
    assert 'id="approvemeter"' in wd
