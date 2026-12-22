"""#1192/#1193: oförändrat värde är inte fruset (från larsfrisk/energywizard
lokal 12.3/12.7, AGPL-3.0, anpassat med device-register och positionsbevis)."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import homeassistant as ha
import solar_stale
import entity_follow

MAIN = (Path(__file__).resolve().parents[1] / "smartbox" / "main.py").read_text(encoding="utf-8")


def _stamp(age_s):
    return (datetime.now(timezone.utc) - timedelta(seconds=age_s)).isoformat()


def _state(value, age_s):
    return {"state": str(value), "last_reported": _stamp(age_s),
            "attributes": {"unit_of_measurement": "W"}}


def _meter(monkeypatch, states, config, device_ids=None, values=None):
    monkeypatch.setattr(ha, "POWER_METER", dict(config))
    monkeypatch.setattr(ha, "_states_cache", states)
    monkeypatch.setattr(ha, "_entity_device_ids", lambda: device_ids or {})
    vals = values or {}
    monkeypatch.setattr(ha, "_get_numeric_state", lambda e: vals.get(e))
    monkeypatch.setattr(ha, "get_power_w", lambda e: vals.get(e))
    return ha


CFG = {"import_w": "sensor.tibber_pulse_import",
       "export_w": "sensor.tibber_pulse_export"}


def test_oförandrad_saljeffekt_ursaktas_av_farsk_kop(monkeypatch):
    # Säljeffekt 0 W hela natten: gammal stämpel, men köpeffekten från
    # samma mätare rapporterar färskt - mätaren lever.
    states = {CFG["import_w"]: _state(800, 10), CFG["export_w"]: _state(0, 3600)}
    vals = {CFG["import_w"]: 800.0, CFG["export_w"]: 0.0}
    meter = _meter(monkeypatch, states, CFG, values=vals).read_power_meter()
    assert meter["net_power_w"] == 800.0


def test_hel_matare_still_ar_fortfarande_frusen(monkeypatch):
    states = {CFG["import_w"]: _state(800, 3600), CFG["export_w"]: _state(0, 3600)}
    vals = {CFG["import_w"]: 800.0, CFG["export_w"]: 0.0}
    assert _meter(monkeypatch, states, CFG, values=vals).read_power_meter() is None


def test_annan_matare_ursaktar_inte(monkeypatch):
    # Färsk entitet från annan mätare (annat prefix) bevisar ingenting.
    states = {CFG["import_w"]: _state(800, 3600), CFG["export_w"]: _state(0, 3600),
              "sensor.annan_matare_import": _state(100, 5)}
    vals = {CFG["import_w"]: 800.0, CFG["export_w"]: 0.0}
    assert _meter(monkeypatch, states, CFG, values=vals).read_power_meter() is None


def test_kanda_olika_device_id_ursaktar_inte_trots_prefix(monkeypatch):
    # Prefix-heuristikens risk, stängd av device-registret: samma
    # namnprefix men olika fysiska enheter ursäktar aldrig.
    states = {CFG["import_w"]: _state(800, 3600), CFG["export_w"]: _state(0, 3600),
              "sensor.tibber_pulse_annan": _state(100, 5)}
    device_ids = {CFG["import_w"]: "dev-a", CFG["export_w"]: "dev-a",
                  "sensor.tibber_pulse_annan": "dev-b"}
    vals = {CFG["import_w"]: 800.0, CFG["export_w"]: 0.0}
    assert _meter(monkeypatch, states, CFG, device_ids, vals).read_power_meter() is None


def test_samma_device_id_ursaktar_aven_utan_prefix(monkeypatch):
    cfg = {"import_w": "sensor.kop", "export_w": "sensor.salj"}
    states = {"sensor.kop": _state(800, 3600), "sensor.salj": _state(0, 3600),
              "sensor.helt_annat_namn": _state(230, 5)}
    device_ids = {"sensor.kop": "dev-a", "sensor.salj": "dev-a",
                  "sensor.helt_annat_namn": "dev-a"}
    vals = {"sensor.kop": 800.0, "sensor.salj": 0.0}
    meter = _meter(monkeypatch, states, cfg, device_ids, vals).read_power_meter()
    assert meter["net_power_w"] == 800.0


def test_gammal_hjalpfasstrom_dodar_inte_netto(monkeypatch):
    cfg = dict(CFG, current_l1="sensor.klamma_current_l1")
    states = {CFG["import_w"]: _state(800, 10), CFG["export_w"]: _state(0, 10),
              cfg["current_l1"]: _state(3.5, 3600)}
    vals = {CFG["import_w"]: 800.0, CFG["export_w"]: 0.0, cfg["current_l1"]: 3.5}
    meter = _meter(monkeypatch, states, cfg, values=vals).read_power_meter()
    assert meter["net_power_w"] == 800.0
    assert meter["l1_a"] is None          # okänd fas, inte fryst värde


def test_device_map_ur_registret():
    entries = [{"entity_id": "sensor.a", "device_id": "d1"},
               {"entity_id": "sensor.b"},
               {"entity_id": "sensor.c", "device_id": "d1"}, "skräp"]
    assert entity_follow.device_map(entries) == {"sensor.a": "d1", "sensor.c": "d1"}


def test_batterirestore_importordning():
    # _ew_settings måste importeras före restore-raden (#1192).
    assert MAIN.index("import ew_settings as _ew_settings") < \
        MAIN.index("battery_learning.model_from_dict(_ew_settings")


# --- #1193 sol ---------------------------------------------------------------

NATT = datetime(2026, 12, 22, 2, 0, tzinfo=timezone.utc)    # Jönköping, mörkt
DAG = datetime(2026, 12, 22, 11, 0, tzinfo=timezone.utc)    # Jönköping, ljust nog
LAT, LON = 57.78, 14.16


def test_sol_noll_i_morker_ar_riktigt():
    assert solar_stale.stale_value(0.0, NATT, LAT, LON, "zone.home") == 0.0


def test_sol_noll_pa_dagen_utan_sno_ar_okant():
    assert solar_stale.stale_value(0.0, DAG, LAT, LON, "zone.home") is None


def test_sol_noll_med_sno_ar_riktigt_aven_pa_dagen():
    assert solar_stale.stale_value(0.0, DAG, LAT, LON, "zone.home", True) == 0.0


def test_sol_over_noll_i_morker_ar_okant():
    # Död givare fast på 500 W mitt i natten godkänns aldrig.
    assert solar_stale.stale_value(500.0, NATT, LAT, LON, "zone.home") is None


def test_sol_reservposition_bevisar_ingen_natt():
    assert solar_stale.stale_value(0.0, NATT, LAT, LON, "reserv") is None
    assert solar_stale.stale_value(0.0, NATT, None, None, "zone.home") is None


def test_sol_thailand_natt_och_dag():
    # Pavan/Thailand: egen position, egen natt.
    natt_bkk = datetime(2026, 12, 22, 19, 0, tzinfo=timezone.utc)  # 02:00 Bangkok
    dag_bkk = datetime(2026, 12, 22, 5, 0, tzinfo=timezone.utc)    # 12:00 Bangkok
    assert solar_stale.stale_value(0.0, natt_bkk, 13.75, 100.5, "zone.home") == 0.0
    assert solar_stale.stale_value(0.0, dag_bkk, 13.75, 100.5, "zone.home") is None


def test_langsam_matare_lases_for_historik_men_aldrig_styrning(monkeypatch):
    # Fox via HA-moln: rapporterar var ~5:e minut. 300 s gammalt värde är
    # okänt för styrning/säkring (120 s) men läsbart för historik (900 s).
    states = {CFG["import_w"]: _state(800, 300), CFG["export_w"]: _state(0, 300)}
    vals = {CFG["import_w"]: 800.0, CFG["export_w"]: 0.0}
    ha2 = _meter(monkeypatch, states, CFG, values=vals)
    assert ha2.read_power_meter() is None
    meter = ha2.read_power_meter(for_control=False)
    assert meter["net_power_w"] == 800.0 and meter["meter_slow"] is True
    assert meter["l1_a"] is None


def test_matare_aldre_an_langsamt_fonster_ar_okand_overallt(monkeypatch):
    states = {CFG["import_w"]: _state(800, 3600), CFG["export_w"]: _state(0, 3600)}
    vals = {CFG["import_w"]: 800.0, CFG["export_w"]: 0.0}
    assert _meter(monkeypatch, states, CFG, values=vals).read_power_meter(for_control=False) is None
