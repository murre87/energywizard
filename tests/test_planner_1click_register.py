"""Tester för 1-klicks gratis beta-registrering mot molnoptimeraren (planner_bridge live reload + /api/planner/register)."""
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))


def test_planner_bridge_picks_up_saved_token_without_restart(monkeypatch):
    import planner_bridge

    monkeypatch.delenv("EW_PLANNER_MODE", raising=False)
    monkeypatch.delenv("EW_PLANNER_URL", raising=False)
    monkeypatch.delenv("EW_PLANNER_TOKEN", raising=False)

    t = [100.0]
    store = {}

    def fake_saved():
        if "tok" not in store:
            return None
        return ("remote", "https://energywizzard.profitalgos.com/planner", store["tok"])

    with patch.object(planner_bridge, "_saved_remote_config", side_effect=fake_saved):
        b = planner_bridge.Bridge(clock=lambda: t[0])
        assert b.mode == "local"

        # Användaren klickar "Aktivera gratis" i webdashboard -> token sparas i ew_settings
        store["tok"] = "ewp_test_token_123"
        t[0] = 140.0  # > 30 s senare
        b._refresh_from_settings()
        assert b.mode == "remote"
        assert b.url == "https://energywizzard.profitalgos.com/planner"
        assert b.token == "ewp_test_token_123"
        assert b.spawn is False


def test_planner_bridge_handles_402_with_backoff_and_fallback():
    import urllib.error
    import planner_bridge

    t = [1000.0]
    calls = [0]
    statuses = []

    def fake_post(path, wire):
        calls[0] += 1
        raise urllib.error.HTTPError("https://x/decide", 402, "Payment Required", {}, None)

    class _DummyEngine:
        def evaluate(self, state):
            return {"pump_target_temp": 21.0, "pump_mode": "CHEAP", "log": []}

    b = planner_bridge.Bridge(mode="remote", url="https://x", token="ewp_1", post=fake_post, clock=lambda: t[0])
    b._set_planner_status = lambda s: statuses.append(s)

    # Första anropet får 402 -> faller snällt tillbaka till lokalt beslut och pausar 10 min
    res1 = b.evaluate(_DummyEngine(), {"current_price": 1.0})
    assert res1["pump_target_temp"] == 21.0
    assert calls[0] == 1
    assert statuses == ["payment_required"]

    # Andra anropet 60 s senare -> slår inte mot servern igen (backoff aktiv), lokalt styr tryggt
    t[0] = 1060.0
    res2 = b.evaluate(_DummyEngine(), {"current_price": 1.0})
    assert res2["pump_target_temp"] == 21.0
    assert calls[0] == 1
