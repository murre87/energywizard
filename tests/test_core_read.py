"""Läsa från Core-API:t (steg 6b): av som standard, skugga jämför utan att synas, på serverar Core med lokal reserv, och inget av det kastar eller väntar länge."""
import os
import socket
import sys
import threading
import time
from datetime import datetime

import pytest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import core_api
import core_read

TOKEN = "k" * 24


@pytest.fixture
def core():
    now = [1000.0]
    a = core_api.CoreApi(TOKEN, port=0, clock=lambda: now[0]).start()
    a.now = now
    a.env = {"EW_CORE_API_URL": f"http://127.0.0.1:{a.port}", "EW_CORE_API_TOKEN": TOKEN, "EW_CORE_READ": "on"}
    core_read._stats.clear()
    core_read._last_log.clear()
    yield a
    a.close()


class Local:
    def __init__(self, value):
        self.value, self.calls = value, []

    def __call__(self, now=None):
        self.calls.append(now)
        return self.value


def test_läget_är_av_som_standard_och_kräver_adress_och_token():
    assert core_read.mode("plan", {}) == "off"
    assert core_read.mode("plan", {"EW_CORE_READ": "on"}) == "off"                                           # ingen adress eller token
    assert core_read.mode("plan", {"EW_CORE_READ": "on", "EW_CORE_API_URL": "http://x"}) == "off"
    env = {"EW_CORE_API_URL": "http://x", "EW_CORE_API_TOKEN": "t"}
    assert core_read.mode("plan", {**env, "EW_CORE_READ": "shadow"}) == "shadow"
    assert core_read.mode("plan", {**env, "EW_CORE_READ": "on", "EW_CORE_READ_PLAN": "off"}) == "off"       # område före allmänt
    assert core_read.mode("plan", {**env, "EW_CORE_READ": "off", "EW_CORE_READ_PLAN": "on"}) == "on"
    assert core_read.mode("plan", {**env, "EW_CORE_READ": "nonsens"}) == "off"
    assert core_read.mode("plan", {**env, "EW_CORE_READ": " ON "}) == "on"


def test_av_frågar_aldrig_core(core, monkeypatch):
    core.publish("plan", {"x": 1})
    local = Local({"x": "lokalt"})

    def fetch_ska_inte_anropas(*a, **k):
        raise AssertionError("Core tillfrågades trots att läget är av")
    monkeypatch.setattr(core_read, "fetch", fetch_ska_inte_anropas)
    assert core_read.serve("plan", "plan", local, env={**core.env, "EW_CORE_READ": "off"}) == {"x": "lokalt"}
    assert len(local.calls) == 1 and core_read.stats("plan") == {}


def test_på_serverar_core_när_den_är_färsk_annars_lokalt(core):
    core.publish("plan", {"headline": "från Core"})
    local = Local({"headline": "lokalt"})
    core.now[0] += 20
    assert core_read.serve("plan", "plan", local, env=core.env) == {"headline": "från Core"}
    assert local.calls == []                                                                                  # den lokala vägen räknades inte ens
    core.now[0] += 400                                                                                         # ögonblicksbilden är nu för gammal
    assert core_read.serve("plan", "plan", local, env=core.env) == {"headline": "lokalt"}
    assert core_read.stats("plan") == {"from_core": 1, "fallback_local": 1}
    assert core_read.serve("plan", "plan", local, env={**core.env, "EW_CORE_MAX_AGE_S": "1000"}) == {"headline": "från Core"}


def test_på_faller_tillbaka_när_core_saknar_bilden_har_fel_token_eller_är_nere(core):
    local = Local({"a": "lokalt"})
    assert core_read.serve("plan", "plan", local, env=core.env) == {"a": "lokalt"}                           # ingen bild publicerad ännu
    core.publish("plan", {"a": "core"})
    assert core_read.serve("plan", "plan", local, env={**core.env, "EW_CORE_API_TOKEN": "fel"}) == {"a": "lokalt"}
    assert core_read.serve("plan", "plan", local, env={**core.env, "EW_CORE_API_URL": "http://127.0.0.1:1"}) == {"a": "lokalt"}   # Core nere
    assert core_read.serve("plan", "plan", local, env=core.env) == {"a": "core"}


def test_långsam_core_väntar_högst_timeouten():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)
    port = srv.getsockname()[1]
    local = Local({"a": "lokalt"})
    env = {"EW_CORE_API_URL": f"http://127.0.0.1:{port}", "EW_CORE_API_TOKEN": TOKEN, "EW_CORE_READ": "on", "EW_CORE_TIMEOUT_S": "0.4"}
    t0 = time.monotonic()
    try:
        assert core_read.serve("plan", "plan", local, env=env) == {"a": "lokalt"}                              # tar emot anropet men svarar aldrig
    finally:
        srv.close()
    assert time.monotonic() - t0 < 2.0


def test_skugga_serverar_alltid_det_lokala_och_räknar_lika_och_olika(core):
    core.publish("plan", {"items": [1, 2], "note": "n"})
    env = {**core.env, "EW_CORE_READ": "shadow"}
    same = Local({"items": [1, 2], "note": "n"})
    assert core_read.serve("plan", "plan", same, env=env) == {"items": [1, 2], "note": "n"}
    other = Local({"items": [1, 3], "note": "n"})
    assert core_read.serve("plan", "plan", other, env=env) == {"items": [1, 3], "note": "n"}                  # användaren får det lokala, aldrig Core:s
    s = core_read.stats("plan")
    assert s["identical"] == 1 and s["diff"] == 1
    assert core_read.serve("plan", "nej", same, env=env) == {"items": [1, 2], "note": "n"}                    # Core saknar bilden
    assert core_read.stats("plan")["core_missing"] == 1


def test_skugga_räknar_om_det_lokala_för_ögonblicksbildens_tid(core):
    core.publish("plan", {"v": 1})
    local = Local({"v": 1})
    core.now[0] += 40
    core_read.serve("plan", "plan", local, env={**core.env, "EW_CORE_READ": "shadow"})
    assert local.calls[0] is None and isinstance(local.calls[1], datetime) and local.calls[1].tzinfo is not None   # andra anropet med bildens tid


def test_skugga_kastar_aldrig_även_när_jämförelsen_går_sönder(core, capsys):
    core.publish("plan", {"v": 1})

    def trasig(_):
        raise RuntimeError("fel i plain")
    env = {**core.env, "EW_CORE_READ": "shadow"}
    assert core_read.serve("plan", "plan", Local({"v": 1}), plain=trasig, env=env) == {"v": 1}
    assert core_read.stats("plan")["error"] == 1
    assert "jämförelsen misslyckades (RuntimeError: fel i plain)" in capsys.readouterr().out          # inte tyst: syns i loggen


def test_diff_paths_pekar_ut_skillnaderna():
    assert core_read.diff_paths({"a": [1, {"b": 2}]}, {"a": [1, {"b": 2}]}) == []
    d = core_read.diff_paths({"a": [1, {"b": 2}], "c": 1}, {"a": [1, {"b": 3}], "d": 1})
    assert any("/a[1]/b" in x for x in d) and any("/c" in x and "saknas i Core" in x for x in d) and any("/d" in x and "saknas lokalt" in x for x in d)
    assert "längd 2 mot 3" in core_read.diff_paths([1, 2], [1, 2, 3])[0]
    assert core_read.diff_paths(1, 1.0) == [] and core_read.diff_paths("a", "b")
    assert len(core_read.diff_paths({str(i): i for i in range(50)}, {str(i): -i for i in range(1, 51)}, limit=8)) == 8


def test_endpoints_använder_serve_och_core_publicerar_planen():
    root = os.path.join(os.path.dirname(__file__), "..")
    for f in ("ewapp/app.py", "webdashboard/app.py"):
        src = open(os.path.join(root, f), encoding="utf-8").read()
        assert 'core_read.serve("plan", "plan", local, plain=contracts.plain)' in src and "plan_service.compute(" in src
        assert "def local(now=None" in src, f"{f}: den lokala funktionen måste ta now=, klienten anropar den så"
    main = open(os.path.join(root, "smartbox", "main.py"), encoding="utf-8").read()
    assert '_core_api.publish("plan", _plan_data)' in main and 'plan_service.compute(_plan_c, _plan_now)' in main and 'computed_at' in main
    assert "_core_api_publish(gpm_actions) if _core_api else None" in main


def test_computed_at_styr_jämförelsetiden_och_visas_aldrig(core):
    """Core skickar med exakt vilken tid planen räknades för. Skuggan räknar om lokalt för just den tiden (med mikrosekunder), och nyckeln syns aldrig för användaren."""
    core.publish("plan", {"v": 1, "computed_at": "2026-12-02T08:31:11.725105+01:00"})
    local = Local({"v": 1})
    env = {**core.env, "EW_CORE_READ": "shadow"}
    assert core_read.serve("plan", "plan", local, env=env) == {"v": 1}
    assert local.calls[1].microsecond == 725105 and local.calls[1].isoformat() == "2026-12-02T08:31:11.725105+01:00"
    assert core_read.stats("plan") == {"identical": 1}                                                       # computed_at räknas inte som skillnad
    assert core_read.serve("plan", "plan", Local({"v": 1}), env={**core.env, "EW_CORE_READ": "on"}) == {"v": 1}   # och är borta i det som serveras


def test_endpointens_lokala_funktion_klarar_klientens_anrop_med_now():
    """Webben hade `def local(now_=None)`, och klienten anropar local_fn(now=...): TypeError som fångades tyst, så skuggjämförelsen blev aldrig gjord.
    Provar den riktiga funktionen ur webbens källa med klientens anrop."""
    import ast
    src = open(os.path.join(os.path.dirname(__file__), "..", "webdashboard", "app.py"), encoding="utf-8").read()
    tree = ast.parse(src)
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == "api_plan")
    local = next(n for n in ast.walk(fn) if isinstance(n, ast.FunctionDef) and n.name == "local")
    assert [a.arg for a in local.args.args][0] == "now"
    assert any(isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "run_in_threadpool" or getattr(getattr(n, "func", None), "id", "") == "run_in_threadpool"
               for n in ast.walk(fn))                                   # nätanropet körs inte i händelseslingan


def test_skugga_i_bakgrunden_blockerar_inte_och_hoppar_över_överlapp(core):
    core.publish("plan", {"v": 1})
    started = threading.Event()
    release = threading.Event()

    def slow_local(now=None):
        if now is not None:
            started.set()
            release.wait(timeout=2.0)
        return {"v": 1}

    env = {**core.env, "EW_CORE_READ": "shadow", "EW_CORE_SHADOW_ASYNC": "1"}
    t0 = time.monotonic()
    assert core_read.serve("plan", "plan", slow_local, env=env) == {"v": 1}
    assert time.monotonic() - t0 < 0.5                                  # svaret väntar inte på skuggjämförelsen
    assert started.wait(timeout=1.5)
    assert core_read.serve("plan", "plan", slow_local, env=env) == {"v": 1}
    assert core_read.stats("plan").get("shadow_skipped", 0) >= 1        # högst en bakgrundsjämförelse per område åt gången
    release.set()
    deadline = time.monotonic() + 2.0
    while core_read.stats("plan").get("identical", 0) < 1 and time.monotonic() < deadline:
        time.sleep(0.02)
    assert core_read.stats("plan").get("identical") == 1


def test_local_tz_använder_installationens_tidszon(monkeypatch):
    from zoneinfo import ZoneInfo
    import types
    fake_np = types.SimpleNamespace(price_timezone=lambda: ZoneInfo("Europe/Prague"))
    monkeypatch.setitem(sys.modules, "nordpool", fake_np)
    assert core_read._local_tz() == ZoneInfo("Europe/Prague")

