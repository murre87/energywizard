"""Påminnelse efter 1 dygn utan mål: en gång, aldrig i mål, aldrig spam."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import onboarding_reminder as rem

NOW = 1_800_000_000.0
DAY = 24 * 3600
MISS_EQ = [{"id": "utrustning", "blocking": True},
           {"id": "lastmatare", "blocking": True}]


def test_due_after_a_day_without_equipment():
    d = rem.decide({}, MISS_EQ, sharp=False, installed_at=NOW - DAY - 60, now=NOW)
    assert d["due"] and d["reason"] == "utrustning"
    assert d["next_step"] == "sok_i_mitt_hem"


def test_not_due_before_a_day():
    d = rem.decide({}, MISS_EQ, sharp=False, installed_at=NOW - 3600, now=NOW)
    assert not d["due"]


def test_never_when_goal_reached():
    d = rem.decide({}, [], sharp=True, installed_at=NOW - 30 * DAY, now=NOW)
    assert not d["due"] and d["reason"] == ""


def test_shadow_only_is_due_once():
    d = rem.decide({}, [], sharp=False, installed_at=NOW - 2 * DAY, now=NOW)
    assert d["due"] and d["reason"] == "skugglage"
    assert d["next_step"] == "sla_pa_skarpt"


def test_sent_or_dismissed_never_again():
    for s in ({"onboarding_reminder_sent_at": int(NOW - DAY)},
              {"onboarding_reminder_dismissed": True}):
        d = rem.decide(s, MISS_EQ, sharp=False,
                       installed_at=NOW - 9 * DAY, now=NOW)
        assert not d["due"]


def test_unknown_install_time_never_guesses():
    assert not rem.decide({}, MISS_EQ, False, None, now=NOW)["due"]
    assert not rem.decide({}, MISS_EQ, False, 0, now=NOW)["due"]


def test_missing_parts_reason_and_next_step():
    d = rem.decide({}, [{"id": "sakring", "blocking": True}], sharp=False,
                   installed_at=NOW - 3 * DAY, now=NOW)
    assert d["due"] and d["reason"] == "saknas"
    assert d["next_step"] == "valj_sakring"


def test_foreign_missing_ids_are_dropped():
    d = rem.decide({}, [{"id": "evil"}], sharp=True,
                   installed_at=NOW - 3 * DAY, now=NOW)
    assert not d["due"] and d["missing"] == []
