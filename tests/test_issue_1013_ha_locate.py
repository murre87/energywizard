"""#1013: Docker-drift hittar Home Assistant och förifyller adressen, sparar aldrig."""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import ha_locate


class _R:
    def __init__(self, code, body):
        self.status_code, self._b = code, body

    def json(self):
        return self._b


def test_first_confirmed_private_home_assistant_wins():
    seen = []

    def get(url, timeout=None, allow_redirects=None):
        seen.append(url)
        if url.startswith("http://192.168.1.10:8123"):
            return _R(200, {"name": "Home Assistant", "short_name": "Home Assistant"})
        return _R(404, {})
    found = ha_locate.find(["192.168.1.10"], get=get, private=lambda h: True)
    assert found == {"url": "http://192.168.1.10:8123",
                     "token_page": "http://192.168.1.10:8123/profile/security", "source": "mDNS"}
    assert seen == ["http://192.168.1.10:8123/manifest.json"]


def test_something_else_on_8123_is_not_home_assistant():
    get = lambda url, **kw: _R(200, {"name": "Grafana"})
    assert ha_locate.find(["10.0.0.5"], get=get, private=lambda h: True) is None


def test_public_addresses_are_never_probed():
    calls = []
    ha_locate.find(["8.8.8.8"], get=lambda url, **kw: calls.append(url),
                   private=lambda h: False)
    assert calls == []


def test_private_check():
    assert ha_locate._private("127.0.0.1") is True
    assert ha_locate._private("8.8.8.8") is False


def test_setup_only_prefills_and_links_the_token_page():
    app = open(os.path.join(ROOT, "webdashboard", "app.py"), encoding="utf-8").read()
    js = open(os.path.join(ROOT, "webdashboard", "static", "app.js"), encoding="utf-8").read()
    assert '"/api/setup/ha-suggest"' in app
    seg = app[app.index('"/api/setup/ha-suggest"'):app.index('@app.post("/api/setup/ha")')]
    assert "ew_settings.update" not in seg
    assert "suggestHomeAssistant()" in js and "token_page" in js
