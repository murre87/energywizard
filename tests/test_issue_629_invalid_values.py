"""#629: värden som HA ändå avvisar med 400 skickas inte, och ändras aldrig (ingen klampning)."""
import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import homeassistant as ha  # noqa: E402
import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_cache():
    saved = dict(ha._states_cache)
    yield
    ha._states_cache.clear()
    ha._states_cache.update(saved)


def _with_state(entity_id, **attrs):
    ha._states_cache[entity_id] = {"entity_id": entity_id, "state": "1", "attributes": attrs}


def test_number_outside_min_max_is_not_sent(capsys):
    _with_state("number.charge_current", min=6, max=16)
    with patch.object(ha.requests, "post") as post:
        assert ha.set_number("number.charge_current", 3, force=True) is False
        assert ha.set_number("number.charge_current", 32, force=True) is False
    post.assert_not_called()
    out = capsys.readouterr().out
    assert "⚠️" in out and "❌" not in out
    assert any(r["service"] == "number/set_value" for r in ha.rejected_commands())


def test_number_inside_range_and_unknown_bounds_are_sent():
    _with_state("number.charge_current", min=6, max=16)
    _with_state("number.no_bounds")
    with patch.object(ha.requests, "post") as post:
        post.return_value.raise_for_status.return_value = None
        assert ha.set_number("number.charge_current", 16, force=True) is True
        assert ha.set_number("number.no_bounds", 999, force=True) is True
        sent = [c.kwargs["json"]["value"] for c in post.call_args_list]
    assert sent == ["16", "999"]


def test_select_option_that_does_not_exist_is_not_sent(capsys):
    _with_state("select.battery_mode", options=["Auto", "Charge"])
    with patch.object(ha.requests, "post") as post:
        post.return_value.raise_for_status.return_value = None
        assert ha.set_select("select.battery_mode", "Discharge", force=True) is False
        assert ha.set_select("select.battery_mode", "Charge", force=True) is True
    assert post.call_count == 1
    assert "finns inte" in capsys.readouterr().out


def test_climate_is_never_clamped_or_blocked_here():
    """Spa-incidenten: att höja 10 °C till Balboas 26,5 °C skulle värma badet. Climate rörs inte."""
    assert ha._invalid_for_entity("climate.spa", "climate/set_temperature", {"temperature": 10}) is None
