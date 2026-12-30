"""Versionsaviseringens serversida (Emil 2026-12-21): enkel
latest-version per plattform som Emil uppdaterar vid släpp via
miljövariabel. Okänd plattform/felformad konfiguration svarar
ärligt fel — appen aviserar då ingenting."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import latest_version  # noqa: E402


def test_homey_standardvarde(monkeypatch):
    monkeypatch.delenv("EW_LATEST_VERSION_HOMEY", raising=False)
    status, payload = latest_version.latest_for("homey")
    assert status == 200
    assert payload["platform"] == "homey"
    assert latest_version._VERSION_RE.match(payload["latest"])


def test_emil_uppdaterar_vid_slapp_med_miljovariabel(monkeypatch):
    monkeypatch.setenv("EW_LATEST_VERSION_HOMEY", "0.7.1")
    assert latest_version.latest_for("homey") == (
        200, {"platform": "homey", "latest": "0.7.1"})


def test_ny_plattform_via_miljovariabel(monkeypatch):
    monkeypatch.setenv("EW_LATEST_VERSION_ANDROID", "1.2.3")
    assert latest_version.latest_for("android")[0] == 200


def test_okand_plattform_arligt_404(monkeypatch):
    monkeypatch.delenv("EW_LATEST_VERSION_OKAND", raising=False)
    status, payload = latest_version.latest_for("okand")
    assert status == 404
    assert payload["error"] == "no_latest_version"


def test_skrpaplattform_och_felformad_konfiguration(monkeypatch):
    assert latest_version.latest_for("../etc")[0] == 404
    assert latest_version.latest_for("")[0] == 404
    monkeypatch.setenv("EW_LATEST_VERSION_HOMEY", "senaste")
    status, payload = latest_version.latest_for("homey")
    assert status == 503
    assert payload["error"] == "misconfigured"


def test_routen_registreras_publikt():
    import asyncio
    import json as _json

    from fastapi import FastAPI

    app = FastAPI()
    latest_version.register(app)
    routes = [r for r in app.routes
              if getattr(r, "path", "") == "/api/latest-version"]
    assert len(routes) == 1
    assert "GET" in routes[0].methods
    response = asyncio.run(routes[0].endpoint(platform="homey"))
    assert response.status_code == 200
    assert _json.loads(response.body)["platform"] == "homey"
    assert "max-age=3600" in response.headers.get("cache-control", "")
    response = asyncio.run(routes[0].endpoint(platform="okand"))
    assert response.status_code == 404


def _rensa_cache():
    latest_version._cache.clear()


def test_addon_automatiskt_ur_config(monkeypatch):
    # #1023/Pavan: add-onens senaste läses ur config.yaml på main,
    # ingen manuell miljövariabel per släpp behövs.
    _rensa_cache()
    monkeypatch.delenv("EW_LATEST_VERSION_ADDON", raising=False)
    monkeypatch.setitem(latest_version._FETCHERS, "addon", lambda: "1.2.399")
    assert latest_version.latest_for("addon") == (
        200, {"platform": "addon", "latest": "1.2.399"})


def test_addon_miljovariabel_vinner_over_automatik(monkeypatch):
    _rensa_cache()
    monkeypatch.setenv("EW_LATEST_VERSION_ADDON", "1.2.400")
    monkeypatch.setitem(latest_version._FETCHERS, "addon",
                        lambda: (_ for _ in ()).throw(AssertionError("ska inte läsas")))
    assert latest_version.latest_for("addon")[1]["latest"] == "1.2.400"
    monkeypatch.setenv("EW_LATEST_VERSION_ADDON", "senaste")
    assert latest_version.latest_for("addon")[0] == 503


def test_addon_github_nere_reservvarde_aldrig_pahittat(monkeypatch):
    _rensa_cache()
    monkeypatch.delenv("EW_LATEST_VERSION_ADDON", raising=False)

    def boom():
        raise OSError("nätet nere")
    monkeypatch.setitem(latest_version._FETCHERS, "addon", boom)
    status, payload = latest_version.latest_for("addon")
    assert status == 200
    assert payload["latest"] == latest_version.DEFAULT_LATEST["addon"]


def test_docker_automatiskt_och_cachat(monkeypatch):
    _rensa_cache()
    monkeypatch.delenv("EW_LATEST_VERSION_DOCKER", raising=False)
    anrop = []
    monkeypatch.setitem(latest_version._FETCHERS, "docker",
                        lambda: anrop.append(1) or "1.340")
    assert latest_version.latest_for("docker") == (
        200, {"platform": "docker", "latest": "1.340"})
    assert latest_version.latest_for("docker")[0] == 200
    assert len(anrop) == 1                      # cachat en timme, GitHub hamras inte


def test_docker_github_nere_arligt_404(monkeypatch):
    _rensa_cache()
    monkeypatch.delenv("EW_LATEST_VERSION_DOCKER", raising=False)

    def boom():
        raise OSError("nätet nere")
    monkeypatch.setitem(latest_version._FETCHERS, "docker", boom)
    assert latest_version.latest_for("docker")[0] == 404


def test_notify_flagga_av_som_standard(monkeypatch):
    monkeypatch.delenv("EW_NOTIFY_HOMEY", raising=False)
    monkeypatch.setenv("EW_LATEST_VERSION_HOMEY", "0.7.7")
    status, payload = latest_version.latest_for("homey")
    assert status == 200
    assert "notify" not in payload


def test_notify_flagga_bara_id_och_typ_aldrig_fritext(monkeypatch):
    monkeypatch.setenv("EW_LATEST_VERSION_HOMEY", "0.7.7")
    monkeypatch.setenv("EW_NOTIFY_HOMEY", "knuff-2026-12-23")
    status, payload = latest_version.latest_for("homey")
    assert status == 200
    assert payload["notify"] == {"id": "knuff-2026-12-23", "kind": "next_step"}
    assert set(payload["notify"]) == {"id", "kind"}


def test_notify_felformat_id_arligt_503(monkeypatch):
    monkeypatch.setenv("EW_LATEST_VERSION_HOMEY", "0.7.7")
    for bad in ["Köp nu!", "med mellanslag", "-startar-fel", "x" * 65]:
        monkeypatch.setenv("EW_NOTIFY_HOMEY", bad)
        status, payload = latest_version.latest_for("homey")
        assert status == 503, bad
        assert payload["error"] == "misconfigured"


def test_notify_per_plattform(monkeypatch):
    monkeypatch.setenv("EW_LATEST_VERSION_HOMEY", "0.7.7")
    monkeypatch.setenv("EW_NOTIFY_ANDROID", "knuff1")
    monkeypatch.delenv("EW_NOTIFY_HOMEY", raising=False)
    assert "notify" not in latest_version.latest_for("homey")[1]


def test_fetchers_anvander_stdlib_inte_requests(monkeypatch):
    # 2026-12-24: collector-imagen saknar requests; importen föll tyst
    # och bannern visade reservvärdet 1.2.399. Fetchers ska gå på urllib.
    monkeypatch.setattr(latest_version, "_get_json_or_text",
                        lambda url, accept="text/plain":
                        'version: "1.2.422"' if "config.yaml" in url
                        else '{"workflow_runs": [{"run_number": 939}]}')
    assert latest_version._fetch_addon() == "1.2.422"
    assert latest_version._fetch_docker() == "1.939"
    import inspect
    assert "import requests" not in inspect.getsource(latest_version)


def test_notify_ready_sharp_bara_redo_hus(monkeypatch):
    monkeypatch.setenv("EW_LATEST_VERSION_HOMEY", "0.7.11")
    monkeypatch.setenv("EW_NOTIFY_HOMEY", "redo-2026-12-26:ready_sharp")
    status, payload = latest_version.latest_for("homey")
    assert status == 200
    assert payload["notify"] == {"id": "redo-2026-12-26", "kind": "ready_sharp"}
    for bad in ["redo-1:reklam", "redo-1:", ":ready_sharp",
                "redo-1:ready_sharp:extra", "Köp nu!:ready_sharp"]:
        monkeypatch.setenv("EW_NOTIFY_HOMEY", bad)
        status, payload = latest_version.latest_for("homey")
        assert status == 503, bad
        assert payload["error"] == "misconfigured"


def test_commit_bevisat_efter_main(monkeypatch):
    latest_version._commit_cache.clear()
    monkeypatch.setattr(latest_version, "_fetch_commit_compare",
                        lambda running: ("ahead", 42, "abcdef1234567890"))
    status, payload = latest_version.latest_for("commit", "cd49118")
    assert status == 200
    assert payload == {"platform": "commit", "latest": "abcdef1",
                       "running": "cd49118", "outdated": True,
                       "versions_behind": 42}


def test_commit_lika_och_dev_paststar_inget(monkeypatch):
    latest_version._commit_cache.clear()
    monkeypatch.setattr(latest_version, "_fetch_commit_compare",
                        lambda running: ("identical", 0, running))
    status, payload = latest_version.latest_for("commit", "abcdef1")
    assert status == 200 and payload["outdated"] is False
    assert payload["versions_behind"] == 0
    latest_version._commit_cache.clear()
    monkeypatch.setattr(latest_version, "_fetch_commit_compare",
                        lambda running: ("diverged", 3, "abcdef1234"))
    status, payload = latest_version.latest_for("commit", "1234567")
    assert status == 200 and payload["outdated"] is False
    assert payload["latest"] is None          # aldrig falsk banner/"senaste"


def test_commit_okand_och_github_nere_arligt_404(monkeypatch):
    latest_version._commit_cache.clear()
    assert latest_version.latest_for("commit", "inte-en-sha")[0] == 404
    assert latest_version.latest_for("commit")[0] == 404

    def boom(running):
        raise OSError("nätet nere")
    monkeypatch.setattr(latest_version, "_fetch_commit_compare", boom)
    assert latest_version.latest_for("commit", "cd49118")[0] == 404
