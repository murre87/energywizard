"""Provkörning med automatisk återgång (Emil 2026-12-31, steg 2).

På som standard för alla installationstyper (Emil 2027-01-01), opt-out
kvar, bara ägaren via API-lagret, skuggläget får aldrig tyst slås av,
krasch/fel/tidens slut ger återgång, en fallen version provas aldrig
automatiskt igen, tillägget påstår aldrig automatisk återgång.
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import update_trial as ut  # noqa: E402
import updater_agent as ua  # noqa: E402


def _paths(tmp_path):
    return str(tmp_path / "trial.json"), str(tmp_path / "hb.json")


def test_flag_on_by_default_explicit_off(tmp_path, monkeypatch):
    import ew_settings
    monkeypatch.delenv("EW_UPDATE_TRIAL", raising=False)
    monkeypatch.setattr(ew_settings, "get", lambda k, d=None: None)
    monkeypatch.setattr(ut, "STATE_PATH", str(tmp_path / "t.json"))
    assert ut.flag_on({}) is True
    assert ut.public_status(env={})["enabled"] is True
    assert ut.flag_on({"EW_UPDATE_TRIAL": "0"}) is False
    trial, err = ut.start("1.1", "1.2", env={"EW_UPDATE_TRIAL": "0"})
    assert trial is None and err
    monkeypatch.setattr(ew_settings, "get",
                        lambda k, d=None: False if k == "update_trial_enabled" else None)
    assert ut.flag_on({}) is False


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


def test_updater_finds_containers_after_the_tag_moved():
    """2027-01-02: nattens uppdatering hämtade nya :latest, sedan visade Docker bara
    ett bild-id för containrarna som körde och inget hittades att uppdatera."""
    class Moved(FakeDocker):
        def __init__(self):
            super().__init__()
            self.names = {c["Id"]: c["Image"] for c in self.cs}
            for c in self.cs:
                c["Image"] = "sha256:" + c["Id"]

        def inspect(self, cid):
            return {"Config": {"Image": self.names[cid]}}

    targets = ua.ew_containers(Moved())
    assert [(t["name"], t["repo"]) for t in targets] == [("smartbox", "ghcr.io/murre87/energywizard-smartbox")]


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


# --- Autouppdatering på som standard (opt-out), alla installationstyper ---

def _night_ts():
    # 2027-01-01 03:00 Europe/Stockholm = 02:00 UTC
    import datetime
    return datetime.datetime(2027, 1, 1, 2, 0, tzinfo=datetime.timezone.utc).timestamp()


def test_auto_update_on_by_default_opt_out(tmp_path, monkeypatch):
    import ew_settings
    monkeypatch.setattr(ew_settings, "get", lambda k, d=None: None)
    assert ut.auto_update_enabled({}) is True
    assert ut.auto_active({}) is True             # på som standard, ingen grind
    assert ut.auto_active({"EW_UPDATE_TRIAL": "0"}) is False
    monkeypatch.setattr(ew_settings, "get",
                        lambda k, d=None: False if k == "auto_update_enabled" else None)
    assert ut.auto_update_enabled({}) is False
    assert ut.auto_active({"EW_UPDATE_TRIAL": "1"}) is False
    assert ut.auto_update_enabled({"EW_AUTO_UPDATE": "0"}) is False
    st = ut.public_status(env={"EW_UPDATE_TRIAL": "1"})
    assert st["auto_update"] is False and st["auto_active"] is False


def test_auto_due_gates(tmp_path, monkeypatch):
    import ew_settings
    monkeypatch.setattr(ew_settings, "get", lambda k, d=None: None)
    state = str(tmp_path / "trial.json")
    env = {"EW_UPDATE_TRIAL": "1", "TZ": "Europe/Stockholm"}
    status = {"outdated": True, "latest": "1.2.500", "running": "1.2.487"}
    assert ut.quiet_window(_night_ts(), env) is True
    assert ut.quiet_window(_night_ts() + 12 * 3600, env) is False
    assert ut.auto_due(status, now=_night_ts(), env=env, path=state) is True
    assert ut.auto_due(status, now=_night_ts() + 12 * 3600, env=env, path=state) is False
    assert ut.auto_due(status, now=_night_ts(), env={"TZ": "Europe/Stockholm"},
                       path=state) is True   # standard på, ingen flagga behövs
    assert ut.auto_due(status, now=_night_ts(),
                       env={"EW_UPDATE_TRIAL": "0", "TZ": "Europe/Stockholm"},
                       path=state) is False
    assert ut.auto_due({"outdated": False, "latest": "1.2.500"},
                       now=_night_ts(), env=env, path=state) is False
    # samma version föll redan: aldrig automatisk omprovning
    ut._write({"phase": "rolled_back", "to_version": "1.2.500", "history": []}, state)
    assert ut.auto_due(status, now=_night_ts(), env=env, path=state) is False
    ut._write({"phase": "proving", "to_version": "1.2.499", "history": []}, state)
    assert ut.auto_due(status, now=_night_ts(), env=env, path=state) is False


def test_maybe_auto_addon_backup_first_no_rollback_claim(tmp_path, monkeypatch):
    import ew_settings
    monkeypatch.setattr(ew_settings, "get", lambda k, d=None: None)
    state = str(tmp_path / "trial.json")
    env = {"EW_UPDATE_TRIAL": "1", "SUPERVISOR_TOKEN": "x", "TZ": "Europe/Stockholm"}
    status = {"outdated": True, "latest": "1.2.500", "running": "1.2.487"}
    calls = []

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return [{"entity_id": "update.energywizard_update",
                     "attributes": {"title": "EnergyWizard"}}]

    class Http:
        def get(self, *a, **k):
            return Resp()

        def post(self, url, json=None, **k):
            calls.append(json)
            return Resp()

    assert ut.maybe_auto_addon(status, now=_night_ts(), env=env, path=state,
                               session=Http()) is True
    assert calls == [{"entity_id": "update.energywizard_update", "backup": True}]
    trial = ut.load(state)
    assert trial["trigger"] == "auto" and trial["kind"] == "addon"
    assert ut.capability(env)["automatic_rollback"] is False
    # dagtid: ingenting startas
    state2 = str(tmp_path / "trial2.json")
    assert ut.maybe_auto_addon(status, now=_night_ts() + 12 * 3600, env=env,
                               path=state2, session=Http()) is False


class FakeAutoDocker:
    def __init__(self, new_id="newimg"):
        self.new_id = new_id
        self.pulled = []

    def containers(self):
        return [{"Id": "a" * 64, "Names": ["/smartbox"],
                 "Image": "ghcr.io/murre87/energywizard-smartbox:latest",
                 "Labels": {"com.docker.compose.service": "smartbox"},
                 "State": "running"}]

    def pull(self, ref):
        self.pulled.append(ref)

    def inspect_image(self, ref):
        return {"Id": self.new_id,
                "Config": {"Env": ["APP_VERSION=1.2.500"]}}

    def inspect(self, cid):
        return {"Id": cid, "Image": "oldimg",
                "Config": {"Env": ["APP_VERSION=1.2.487"]},
                "State": {"Running": True}, "RestartCount": 0}


def test_updater_maybe_auto_gates(tmp_path, monkeypatch):
    import ew_settings
    monkeypatch.setattr(ew_settings, "get", lambda k, d=None: None)
    state = str(tmp_path / "trial.json")
    monkeypatch.setattr(ut, "STATE_PATH", state)
    monkeypatch.setattr(ut, "UPDATER_HEARTBEAT", str(tmp_path / "hb.json"))
    monkeypatch.setenv("EW_UPDATE_TRIAL", "1")
    monkeypatch.setenv("TZ", "Europe/Stockholm")
    monkeypatch.delenv("EW_CHANNEL", raising=False)
    ran = []
    monkeypatch.setattr(ua, "run_trial", lambda docker, trial: ran.append(trial))
    docker = FakeAutoDocker()
    # dagtid: hämtar ingenting
    assert ua.maybe_auto(docker, now=_night_ts() + 12 * 3600) is False
    assert docker.pulled == []
    # natt + ny bild: armerar auto-prov och kör
    assert ua.maybe_auto(docker, now=_night_ts()) is True
    assert ran and ran[0]["trigger"] == "auto" and ran[0]["to_version"] == "1.2.500"
    # samma version rullades tillbaka: ingen omprovning
    ut._write({"phase": "rolled_back", "to_version": "1.2.500", "history": []}, state)
    assert ua.maybe_auto(docker, now=_night_ts()) is False
    # opt-out: ingenting
    monkeypatch.setattr(ew_settings, "get",
                        lambda k, d=None: False if k == "auto_update_enabled" else None)
    ut._write({"phase": "confirmed", "to_version": "1.2.499", "history": []}, state)
    assert ua.maybe_auto(docker, now=_night_ts()) is False


def test_addon_boot_self_check_confirms_and_shadow_flip_alarms(tmp_path, monkeypatch):
    import shadow
    state = str(tmp_path / "trial.json")
    monkeypatch.setattr(shadow, "active", lambda: True)
    ut._write({"phase": "proving", "kind": "addon", "to_version": "1.2.500",
               "shadow_before": True, "history": []}, state)
    trial = ut.boot_self_check("1.2.500", path=state)
    assert trial["phase"] == "confirmed"      # fastnar inte i proving
    # skugga före, skarpt efter: larm, aldrig tyst skarp styrning
    monkeypatch.setattr(shadow, "active", lambda: False)
    ut._write({"phase": "proving", "kind": "addon", "to_version": "1.2.501",
               "shadow_before": True, "history": []}, state)
    trial = ut.boot_self_check("1.2.501", path=state)
    assert trial["phase"] == "needs_manual_restore" and "backupen" in trial["reason"]
    # fallen version provas aldrig automatiskt igen
    status = {"outdated": True, "latest": "1.2.501", "running": "1.2.500"}
    assert ut.auto_due(status, now=_night_ts(),
                       env={"SUPERVISOR_TOKEN": "x", "TZ": "Europe/Stockholm"},
                       path=state) is False
