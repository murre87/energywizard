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
