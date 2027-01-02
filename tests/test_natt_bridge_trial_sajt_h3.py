"""Nattkontroll 2026-12-27: remote-beslut avvisades varje varv eftersom
planeraren skickar trial_until + trial_days_left + trial_state men bryggan
bara tog bort trial_until före nyckelvalideringen. Rumänska sajten hade
dessutom 27 tomma h3 (franska 1)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _decision(**over):
    d = {"pump_mode": "CHEAP", "pump_target_temp": 21.0, "log": ["rad"]}
    d.update(over)
    return d




def _stamped(decision, wire):
    """Fejkplaneraren stämplar kontraktkuvertet som den riktiga."""
    import plan_contract
    req = (wire or {}).get("contract") or {}
    return plan_contract.stamp(decision, "1.0", "1.8.0",
                               req.get("request_id"))

def test_trial_metadata_strippas_och_beslutet_godkanns(tmp_path, monkeypatch):
    import ew_settings
    import planner_bridge
    # Aldrig riktiga inställningar: trial_until/status lagras i tmp.
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "ew.json"))
    lines = []
    remote = _decision(trial_until=1893456000, trial_days_left=12,
                       trial_state="active")
    bridge = planner_bridge.Bridge(
        mode="remote", spawn=False, echo=lines.append,
        post=lambda path, wire: _stamped(dict(remote), wire))
    out = bridge._remote({}, _decision())
    assert "trial_until" not in out
    assert "trial_days_left" not in out and "trial_state" not in out
    assert bridge.stats["invalid"] == 0
    assert bridge.stats["remote"] == 1


def test_nyckeldiff_syns_i_problemtexten():
    import planner_bridge
    problems = planner_bridge.validate_remote_decision(
        _decision(extra_nyckel=1), _decision())
    assert problems and "extra: extra_nyckel" in problems[0]
    problems = planner_bridge.validate_remote_decision(
        {"pump_mode": "CHEAP"}, _decision())
    assert problems and "saknas:" in problems[0] and "log" in problems[0]


def test_inga_tomma_h3_pa_sajten():
    problems = []
    for page in sorted((ROOT / "docs").rglob("index.html")):
        text = page.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"<h3[^>]*>\s*</h3>", text):
            problems.append(str(page.relative_to(ROOT)))
    assert not problems, f"tomma h3: {sorted(set(problems))}"
