"""Provkörning med automatisk återgång (Emil 2026-12-31, steg 2).

Flagga av som standard, bara ägaren via API-lagret, skuggläget får aldrig
tyst slås av, krasch/fel/tidens slut ger återgång, tillägget påstår aldrig
automatisk återgång.
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import update_trial as ut  # noqa: E402
import updater_agent as ua  # noqa: E402


def _paths(tmp_path):
    return str(tmp_path / "trial.json"), str(tmp_path / "hb.json")


def test_flag_off_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("EW_UPDATE_TRIAL", raising=False)
    monkeypatch.setattr(ut, "STATE_PATH", str(tmp_path / "t.json"))
    assert ut.flag_on({}) is False
    trial, err = ut.start("1.1", "1.2", env={})
    assert trial is None and err
    assert ut.public_status(env={})["enabled"] is False


def test_start_requires_updater_for_docker(tmp_path, monkeypatch):
    state, hb = _paths(tmp_path)
    monkeypatch.setattr(ut, "UPDATER_HEARTBEAT", hb)
    trial, err = ut.start("1.1", "1.2", env={"EW_UPDATE_TRIAL": "1"}, path=state)
    assert trial is None and "vakten" in err
    ut._write({"t": int(time.time())}, hb)
    trial, err = ut.start("1.1", "1.2", env={"EW_UPDATE_TRIAL": "1"}, path=state)
    assert err is None and trial["phase"] == "armed" and trial["kind"] == "compose"
    # andra provet samtidigt vägras
    trial2, err2 = ut.start("1.1", "1.2", env={"EW_UPDATE_TRIAL": "1"}, path=state)
    assert trial2 is None and err2


def test_addon_never_claims_automatic_rollback():
    cap = ut.capability({"SUPERVISOR_TOKEN": "x"})
    assert cap["kind"] == "addon" and cap["automatic_rollback"] is False
    assert cap["backup_first"] is True


def _trial(**kw):
    base = {"phase": "proving", "started_at": 1000, "deadline_s": 600,
            "shadow_before": False, "drill": False}
    base.update(kw)
    return base


HEALTHY = {"version_ok": True, "http_ok": True, "heartbeat_age_s": 5,
           "crash_count": 0, "shadow_now": False}


def test_verdict_confirm_only_when_proven_healthy():
    assert ut.verdict(_trial(), HEALTHY, now=1100) == "confirm"
    assert ut.verdict(_trial(), {**HEALTHY, "version_ok": False}, now=1100) == "wait"
    assert ut.verdict(_trial(), {**HEALTHY, "heartbeat_age_s": 9999}, now=1100) == "wait"


def test_verdict_rollback_on_crash_timeout_and_shadow_flip():
    assert ut.verdict(_trial(), {**HEALTHY, "crash_count": 3}, now=1100) == "rollback"
    assert ut.verdict(_trial(), {**HEALTHY, "version_ok": False}, now=1700) == "rollback"
    flipped = {**HEALTHY, "shadow_now": False}
    assert ut.verdict(_trial(shadow_before=True), flipped, now=1100) == "rollback"
    assert ut.verdict(_trial(shadow_before=True), {**HEALTHY, "shadow_now": True},
                      now=1100) == "confirm"


def test_drill_proves_rollback():
    assert ut.verdict(_trial(drill=True), HEALTHY, now=1100) == "rollback"


def test_rollback_request_addon_is_honest(tmp_path):
    state = str(tmp_path / "t.json")
    ut._write({"phase": "proving", "kind": "addon", "history": []}, state)
    trial, err = ut.request_rollback(path=state)
    assert trial is None and "backupen" in err
    ut._write({"phase": "proving", "kind": "compose", "history": []}, state)
    trial, err = ut.request_rollback(path=state)
    assert err is None and trial["phase"] == "rolling_back"


class FakeDocker:
    def __init__(self):
        self.cs = [
            {"Id": "a" * 64, "Names": ["/smartbox"], "Image": "ghcr.io/murre87/energywizard-smartbox:latest",
             "Labels": {"com.docker.compose.service": "smartbox",
                        "com.centurylinklabs.watchtower.enable": "true"}, "State": "running"},
            {"Id": "b" * 64, "Names": ["/postgres-smartbox"], "Image": "postgres:15-alpine",
             "Labels": {"com.docker.compose.service": "postgres-smartbox"}, "State": "running"},
            {"Id": "c" * 64, "Names": ["/watchtower"], "Image": "nickfedor/watchtower:latest",
             "Labels": {}, "State": "running"},
        ]

    def containers(self):
        return self.cs


def test_updater_only_touches_ew_containers():
    targets = ua.ew_containers(FakeDocker())
    assert [t["name"] for t in targets] == ["smartbox"]
    assert ua.watchtower_conflict(FakeDocker(), targets) is True


def test_addon_start_without_entity_is_honest():
    class Resp:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return [{"entity_id": "update.home_assistant_core_update",
                     "attributes": {"title": "Home Assistant Core"}}]

    class Http:
        def get(self, *a, **k):
            return Resp()

        def post(self, *a, **k):  # får aldrig anropas
            raise AssertionError("post")

    ok, err = ut.addon_start_update({"HA_URL": "http://ha:8123", "HA_TOKEN": "x"}, session=Http())
    assert ok is False and "uppdateringsentitet" in err
