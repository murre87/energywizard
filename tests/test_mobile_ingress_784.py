"""Issue #784: mobilappen (ewapp) via HA Ingress, under /mobile/ på dashboarden.

HA stöder en Ingress-port per tillägg (dashboardens 8503 sedan #118), så
ewapp proxas under en sökväg. Här provas hjälparna i smartbox/mobile_proxy.py
och hela routen i en egen process (tests/mobile_ingress_probe.py) med
stubbad ewapp: auth-krav, rollbevarande mintad kaka, cookie-/redirect-
omskrivning, SSE-strömning och 502 när ewapp är nere.
"""
import subprocess
import sys
from pathlib import Path

import mobile_proxy as mp

ROOT = Path(__file__).resolve().parent.parent


def test_clean_path_stannar_under_prefixet():
    assert mp.clean_path("") == ""
    assert mp.clean_path("api/state") == "api/state"
    assert mp.clean_path("icons/icon-192.png") == "icons/icon-192.png"
    for bad in ("../api/me", "api/../api/me", "api//state", "a\\b", "./api"):
        assert mp.clean_path(bad) is None, bad


def test_browser_prefix_litar_bara_pa_riktig_ingressform():
    assert mp.browser_prefix("/api/hassio_ingress/abc123") == "/api/hassio_ingress/abc123/mobile/"
    assert mp.browser_prefix(None) == "/mobile/"
    assert mp.browser_prefix("/evil") == "/mobile/"
    assert mp.browser_prefix("/api/hassio_ingress/../evil") == "/mobile/"


def test_upstream_headers_vidareskickar_inte_identitet():
    h = mp.upstream_headers(
        {"accept": "text/html", "cookie": "ew=x", "authorization": "Bearer y",
         "x-ingress-path": "/api/hassio_ingress/TOK", "x-remote-user-name": "lars",
         "x-forwarded-for": "1.2.3.4"},
        "guest", "gast", b"hemlighet", ew2="999.abc", client_ip="192.168.1.50")
    assert h["accept"] == "text/html"
    assert "authorization" not in h and "x-ingress-path" not in h
    assert h["x-forwarded-for"] == "192.168.1.50"     # egen beräkning, inte webbläsarens
    assert ".guest.gast." in h["cookie"] and "ew2=999.abc" in h["cookie"]
    assert "ew=x" not in h["cookie"]


def test_set_cookie_och_location_skrivs_om():
    sc = mp.rewrite_set_cookie("ew2=1.sig; Path=/; HttpOnly; Secure; SameSite=lax",
                               "/api/hassio_ingress/TOK/mobile/", secure=False)
    assert sc.endswith("Path=/api/hassio_ingress/TOK/mobile") and "Secure" not in sc
    assert "HttpOnly" in sc and "SameSite=lax" in sc
    sc = mp.rewrite_set_cookie("ew2=1.sig; Path=/", "/mobile/", secure=True)
    assert sc.endswith("Path=/mobile; Secure")
    # Appens Bearer-bootstrap bakom reverse proxy med eget prefix (/wd/mobile):
    # Path utelämnas så WebViewn härleder default-path ur bas-URL:en, annars
    # matchar Path=/mobile aldrig /wd/mobile/ och appen får 401 (2026-12-16).
    sc = mp.rewrite_set_cookie("ew=1.owner.owner.sig; Path=/; HttpOnly; Secure; SameSite=lax",
                               "/mobile/", secure=True, omit_path=True)
    assert "Path=" not in sc and sc.endswith("Secure") and "HttpOnly" in sc
    assert mp.rewrite_location("/api/state", "/mobile/") == "/mobile/api/state"
    assert mp.rewrite_location("/", "/mobile/") == "/mobile/"
    assert mp.rewrite_location("https://example.com/x", "/mobile/") == "https://example.com/x"
    assert mp.rewrite_location("//example.com/x", "/mobile/") == "//example.com/x"


def test_response_headers_slapper_bara_sakra():
    out = dict(mp.response_headers(
        [("Content-Type", "text/event-stream"), ("Content-Length", "5"),
         ("X-Frame-Options", "DENY"), ("Server", "uvicorn")], "/mobile/", secure=True))
    assert out == {"Content-Type": "text/event-stream", "X-Frame-Options": "SAMEORIGIN"}


def test_ewapp_frontenden_ar_relativ():
    # Hela upplägget vilar på att ewapp anropar relativt - absoluta /api/...
    # skulle brytas under Ingress-prefixet. Vakt mot regression.
    js = (ROOT / "ewapp/static/app.js").read_text(encoding="utf-8")
    html = (ROOT / "ewapp/static/index.html").read_text(encoding="utf-8")
    assert 'fetch("/' not in js and 'EventSource("/' not in js
    assert 'href="/' not in html and 'src="/' not in html
    assert 'new EventSource("api/stream")' in js


def test_dashboarden_lankar_relativt_till_mobilappen():
    html = (ROOT / "webdashboard/static/index.html").read_text(encoding="utf-8")
    assert 'href="mobile/"' in html


def test_route_i_egen_process():
    r = subprocess.run([sys.executable, str(ROOT / "tests/mobile_ingress_probe.py")],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "mobile-ingress-probe ok" in r.stdout


def test_ingress_agaren_far_omverifiera_med_agarlosenordet(monkeypatch):
    # Via Ingress är användarnamnet HA-namnet men rollen owner: /api/secure
    # ska jämföra mot ägarlösenordet, inte leta HA-namnet bland EW_USERS.
    import webauth
    monkeypatch.setattr(webauth, "PASSWORD", "agarlosen")
    auth = webauth.Auth(salt="webdash")
    assert auth.user_password("lars", "owner") == "agarlosen"
    assert auth.user_password("lars", "family") is None
