"""update_check.py: säg till när en nyare EnergyWizard finns, och påstå aldrig "senaste" utan att veta."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))
import update_check as uc  # noqa: E402


class R:
    def __init__(self, data, status_code=200):
        self.data = data
        self.status_code = status_code

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def reset():
    uc._state.update(at=0.0, result=None, busy=False)


def test_tillagg_via_supervisor(monkeypatch):
    reset()
    import requests
    monkeypatch.setenv("SUPERVISOR_TOKEN", "x")
    monkeypatch.setattr(requests, "get", lambda *a, **k: R({"data": {"version": "1.2.60", "version_latest": "1.2.69",
                                                                    "update_available": True}}))
    s = uc.status(block=True)
    assert s["kind"] == "addon" and s["outdated"] and s["latest"] == "1.2.69"


def test_docker_via_bildbygget(monkeypatch):
    reset()
    import requests
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    monkeypatch.setenv("APP_VERSION", "1.281")
    monkeypatch.setattr(requests, "get", lambda *a, **k: R({"workflow_runs": [{"run_number": 340}]}))
    s = uc.status(block=True)
    assert s["kind"] == "docker" and s["outdated"] and s["latest"] == "1.340"


def test_okand_version_paststar_inget(monkeypatch):
    reset()
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    monkeypatch.setenv("APP_VERSION", "dev")
    s = uc.status(block=True)
    assert s["outdated"] is False and s["latest"] is None


def test_natet_nere_behaller_forra(monkeypatch):
    reset()
    import requests
    uc._state["result"] = {"outdated": True, "latest": "1.2.69"}

    def boom(*a, **k):
        raise requests.ConnectionError()
    monkeypatch.setenv("SUPERVISOR_TOKEN", "x")
    monkeypatch.setattr(requests, "get", boom)
    assert uc.status(block=True)["latest"] == "1.2.69"


def test_en_avisering_per_version(monkeypatch):
    reset()
    import ew_settings
    import notifier
    store, sent = {}, []
    monkeypatch.setattr(ew_settings, "get", lambda k, d=None: store.get(k, d))
    monkeypatch.setattr(ew_settings, "update", lambda **kw: store.update(kw))
    monkeypatch.setattr(notifier, "send_emil", lambda *a, **k: sent.append(a[0]))
    monkeypatch.setattr(uc, "status", lambda block=False: {"outdated": True, "latest": "1.2.69", "running": "1.2.60", "kind": "addon"})
    uc._notified["version"] = None
    uc.notify_if_new()
    uc.notify_if_new()
    assert len(sent) == 1 and "1.2.69" in sent[0]


def _urlsvar(monkeypatch, pointer):
    import requests

    def get(url, *a, **k):
        if url.endswith("channels.json"):
            if isinstance(pointer, Exception):
                raise pointer
            return R(pointer)
        return R({"workflow_runs": [{"run_number": 600}]})
    monkeypatch.setattr(requests, "get", get)


def test_kanal_dev_ar_standard_och_oforandrad(monkeypatch):
    reset()
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    monkeypatch.delenv("EW_CHANNEL", raising=False)
    monkeypatch.setenv("APP_VERSION", "1.564")
    _urlsvar(monkeypatch, {"stable": {"app_version": "1.560"}})
    s = uc.status(block=True)
    assert s["channel"] == "dev" and s["latest"] == "1.600" and s["outdated"]          # följer senaste bygget, inte stable-pekaren
    reset()
    monkeypatch.setenv("EW_CHANNEL", "nonsens")
    assert uc.status(block=True)["channel"] == "dev"


def test_kanal_stable_foljer_pekaren(monkeypatch):
    reset()
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    monkeypatch.setenv("EW_CHANNEL", "stable")
    monkeypatch.setenv("APP_VERSION", "1.540")
    _urlsvar(monkeypatch, {"stable": {"app_version": "1.560"}})
    s = uc.status(block=True)
    assert s["channel"] == "stable" and s["latest"] == "1.560" and s["outdated"]       # 600 finns men stable är 560
    reset()
    monkeypatch.setenv("APP_VERSION", "1.560")
    assert uc.status(block=True)["outdated"] is False
    reset()
    monkeypatch.setenv("APP_VERSION", "1.590")                                          # nyare än stable: inte "gammal"
    assert uc.status(block=True)["outdated"] is False


def test_kanal_stable_utan_pekare_paststar_inget(monkeypatch):
    for pointer in ({"stable": None}, {}, {"stable": {"app_version": "nonsens"}}, {"stable": {}}):
        reset()
        monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
        monkeypatch.setenv("EW_CHANNEL", "stable")
        monkeypatch.setenv("APP_VERSION", "1.540")
        _urlsvar(monkeypatch, pointer)
        s = uc.status(block=True)
        assert s["latest"] is None and s["outdated"] is False and s["channel"] == "stable", pointer
    reset()
    _urlsvar(monkeypatch, OSError("nätet nere"))
    assert uc.status(block=True) is None                                                # behåller förra svaret (inget)


def _addon_och_collector(monkeypatch, supervisor, collector):
    """Supervisor svarar `supervisor`, collectorn `collector` (R eller Exception)."""
    import requests

    def get(url, *a, **k):
        if "latest-version" in url:
            if isinstance(collector, Exception):
                raise collector
            return collector
        return R({"data": supervisor})
    monkeypatch.setenv("SUPERVISOR_TOKEN", "x")
    monkeypatch.setattr(requests, "get", get)


def test_pavan_gammal_supervisor_cache_collectorn_vinner(monkeypatch):
    # #1023: Supervisor tror senaste är den installerade (gammal cache),
    # collectorn vet att 1.2.399 finns -> banner ska visas.
    reset()
    _addon_och_collector(
        monkeypatch,
        {"version": "1.2.391", "version_latest": "1.2.391", "update_available": False},
        R({"platform": "addon", "latest": "1.2.399"}))
    s = uc.status(block=True)
    assert s["kind"] == "addon" and s["latest"] == "1.2.399" and s["outdated"]


def test_tillagg_uppdaterad_ingen_banner(monkeypatch):
    reset()
    _addon_och_collector(
        monkeypatch,
        {"version": "1.2.399", "version_latest": "1.2.391", "update_available": False},
        R({"platform": "addon", "latest": "1.2.399"}))
    s = uc.status(block=True)
    assert s["latest"] == "1.2.399" and s["outdated"] is False
    # Numerisk jämförelse: 1.2.99 är äldre än 1.2.399, inte nyare.
    reset()
    _addon_och_collector(
        monkeypatch,
        {"version": "1.2.99", "version_latest": None, "update_available": None},
        R({"platform": "addon", "latest": "1.2.399"}))
    assert uc.status(block=True)["outdated"]


def test_collector_nere_supervisor_galler_som_forut(monkeypatch):
    import requests
    reset()
    _addon_och_collector(
        monkeypatch,
        {"version": "1.2.60", "version_latest": "1.2.69", "update_available": True},
        requests.ConnectionError())
    s = uc.status(block=True)
    assert s["latest"] == "1.2.69" and s["outdated"]


def test_collector_okand_och_supervisor_okand_paststar_inget(monkeypatch):
    reset()
    _addon_och_collector(
        monkeypatch,
        {"version": "1.2.60", "version_latest": None, "update_available": None},
        R({"error": "no_latest_version"}, status_code=404))
    s = uc.status(block=True)
    assert s["latest"] is None and s["outdated"] is False


def test_docker_via_collectorn(monkeypatch):
    reset()
    import requests
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    monkeypatch.delenv("EW_CHANNEL", raising=False)
    monkeypatch.setenv("APP_VERSION", "1.281")

    def get(url, *a, **k):
        assert "latest-version" in url, url          # GitHub frågas inte när collectorn svarar
        return R({"platform": "docker", "latest": "1.340"})
    monkeypatch.setattr(requests, "get", get)
    s = uc.status(block=True)
    assert s["kind"] == "docker" and s["latest"] == "1.340" and s["outdated"]


def test_docker_collector_nere_faller_tillbaka_till_github(monkeypatch):
    reset()
    import requests
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    monkeypatch.delenv("EW_CHANNEL", raising=False)
    monkeypatch.setenv("APP_VERSION", "1.281")

    def get(url, *a, **k):
        if "latest-version" in url:
            raise requests.ConnectionError()
        return R({"workflow_runs": [{"run_number": 340}]})
    monkeypatch.setattr(requests, "get", get)
    s = uc.status(block=True)
    assert s["latest"] == "1.340" and s["outdated"]


def test_android_status_plockar_direkt_apk(monkeypatch):
    uc._android_state.update(at=0.0, result=None, busy=False)
    import requests
    monkeypatch.setattr(requests, "get", lambda *a, **k: R({
        "tag_name": "v0.4.0",
        "html_url": "https://github.com/murre87/energywizard-android/releases/tag/v0.4.0",
        "assets": [
            {"name": "energywizard-android-v0.4.0.aab", "browser_download_url": "https://example.invalid/app.aab"},
            {"name": "energywizard-android.apk", "browser_download_url": "https://example.invalid/energywizard-android.apk"},
        ],
    }))
    s = uc.android_status(block=True)
    assert s["latest"] == "v0.4.0"
    assert s["apk"] == "https://example.invalid/energywizard-android.apk"


def _commit_och_collector(monkeypatch, collector):
    import requests

    def get(url, *a, **k):
        assert "latest-version" in url, url
        assert k.get("params", {}).get("platform") == "commit"
        if isinstance(collector, Exception):
            raise collector
        return collector
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    monkeypatch.delenv("EW_CHANNEL", raising=False)
    monkeypatch.setenv("APP_VERSION", "cd49118" + "0" * 33)
    monkeypatch.setattr(requests, "get", get)


def test_allt_i_ett_commit_efter_far_banner(monkeypatch):
    # Pajala-fallet: allt-i-ett på gammal commit fick ingen banner alls.
    reset()
    _commit_och_collector(monkeypatch, R(
        {"platform": "commit", "latest": "abcdef1", "running": "cd49118",
         "outdated": True, "versions_behind": 42}))
    s = uc.status(block=True)
    assert s["kind"] == "docker" and s["install"] == "commit"
    assert s["running"] == "cd49118" and s["latest"] == "abcdef1"
    assert s["outdated"] and s["versions_behind"] == 42 and s["banner_due"]


def test_allt_i_ett_commit_lika_eller_dev_ingen_banner(monkeypatch):
    reset()
    _commit_och_collector(monkeypatch, R(
        {"platform": "commit", "latest": "cd49118", "running": "cd49118",
         "outdated": False, "versions_behind": 0}))
    s = uc.status(block=True)
    assert s["outdated"] is False and s["banner_due"] is False
    reset()
    _commit_och_collector(monkeypatch, R(
        {"platform": "commit", "latest": None, "running": "cd49118",
         "outdated": False, "versions_behind": None}))
    s = uc.status(block=True)
    assert s["outdated"] is False and s["latest"] is None
    assert s["banner_due"] is False


def test_allt_i_ett_commit_collector_nere_paststar_inget(monkeypatch):
    import requests
    reset()
    _commit_och_collector(monkeypatch, requests.ConnectionError())
    s = uc.status(block=True)
    assert s["outdated"] is False and s["latest"] is None
    assert s["banner_due"] is False
    reset()
    _commit_och_collector(monkeypatch, R({"error": "no_latest_version"},
                                         status_code=404))
    s = uc.status(block=True)
    assert s["outdated"] is False and s["latest"] is None
