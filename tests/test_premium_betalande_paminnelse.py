"""Jacob 2026-12-29: betalande Premium-kund fick fortsatt
gratisperiods-paminnelser i lokala installationen.

Planeraren skickar trial_until=null for betalande, men bryggan
ignorerade null och det gamla provdatumet lag kvar lokalt, sa
premiumkortet/dagliga paminnelsen raknade vidare.
"""
from datetime import datetime, timedelta, timezone


def _bridge(tmp_path, monkeypatch, remote):
    import ew_settings
    import planner_bridge
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "ew.json"))
    # Gammalt provdatum sparat fore betalningen.
    ew_settings.update(planner_trial_until=1798640312)
    bridge = planner_bridge.Bridge(
        mode="remote", spawn=False, echo=lambda *_: None,
        post=lambda path, wire: dict(remote))
    return ew_settings, bridge


def _decision(**over):
    d = {"pump_mode": "CHEAP", "pump_target_temp": 21.0, "log": ["rad"]}
    d.update(over)
    return d


def test_betalande_null_rensar_gammalt_provdatum(tmp_path, monkeypatch):
    ew_settings, bridge = _bridge(
        tmp_path, monkeypatch,
        _decision(trial_until=None, trial_days_left=None, trial_state=None))
    bridge._remote({}, _decision())
    assert ew_settings.get("planner_trial_until") is None


def test_saknad_nyckel_ror_inte_sparat_datum(tmp_path, monkeypatch):
    # Aldre planerare utan trial-metadata: inget besked, inget rensas.
    ew_settings, bridge = _bridge(tmp_path, monkeypatch, _decision())
    bridge._remote({}, _decision())
    assert ew_settings.get("planner_trial_until") == 1798640312


def test_provdatum_sparas_som_forut(tmp_path, monkeypatch):
    ew_settings, bridge = _bridge(
        tmp_path, monkeypatch,
        _decision(trial_until=1893456000, trial_days_left=12,
                  trial_state="active"))
    bridge._remote({}, _decision())
    assert ew_settings.get("planner_trial_until") == 1893456000


def test_entitled_visar_aldrig_nedrakning():
    import planner_status
    now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
    house = {"premium_admin": True, "planner_token": "x",
             "planner_trial_until": (now + timedelta(days=1)).isoformat()}
    out = planner_status.cloud_status(house.get, environ={}, now=now)
    assert out["trial_until"] is None
    assert out["trial_state"] is None
    assert out["trial_days_left"] is None
