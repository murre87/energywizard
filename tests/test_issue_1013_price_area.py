"""#1013: elområdet härleds ur HA och bekräftas, aldrig en tyst SE3-default."""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import price_area_guess as g


def test_price_entity_region_and_entity_id():
    assert g.from_price_entity("sensor.nordpool_kwh_se4_sek_3_10_025", {"region": "SE4"}) == "SE4"
    assert g.from_price_entity("sensor.nord_pool_se2_current_price", {}) == "SE2"
    assert g.from_price_entity("sensor.nordpool", {}) is None
    assert g.from_price_entity("sensor.house_power", {"region": "Mars"}) is None


def test_coordinates_in_sweden():
    assert g.from_coordinates(67.85, 20.22) == ("SE1", False)     # Kiruna
    assert g.from_coordinates(62.39, 17.31) == ("SE2", False)     # Sundsvall
    assert g.from_coordinates(57.68, 14.17) == ("SE3", False)     # Taberg
    assert g.from_coordinates(55.60, 13.00) == ("SE4", False)     # Malmö
    assert g.from_coordinates(56.90, 14.80)[1] is True            # Växjö, nära gränsen
    assert g.from_coordinates(52.5, 13.4) is None                 # Berlin
    assert g.from_coordinates(None, None) is None


def test_suggest_prefers_the_price_sensor_and_names_the_source():
    s = g.suggest("SE", 57.68, 14.17, [("sensor.nordpool_kwh_se4_sek", {"region": "SE4"})])
    assert s["area"] == "SE4" and s["kind"] == "price_entity"
    s = g.suggest("SE", 57.68, 14.17, [])
    assert s["area"] == "SE3" and s["kind"] == "position" and not s["near_border"]
    assert g.suggest("NO", 59.9, 10.7, []) is None


def test_unchosen_area_is_a_suggestion_not_a_known_fact(monkeypatch):
    import install_guide
    import nordpool
    monkeypatch.setattr(nordpool, "_setting", lambda key, env, default=None: default)
    monkeypatch.setattr(install_guide, "_price_area_suggestion",
                        lambda c, la, lo: {"area": "SE3", "kind": "position"})
    facts = install_guide.known_facts()
    assert facts["price_area"] is None and facts["price_area_suggestion"]["area"] == "SE3"
    guide = install_guide.build_guide({}, known=facts)
    assert next(s for s in guide["steps"] if s["id"] == "elpris_klart")["found"] is False


def test_chosen_area_stays_known(monkeypatch):
    import install_guide
    import nordpool
    real = nordpool._setting
    monkeypatch.setattr(nordpool, "_setting",
                        lambda key, env, default=None: "SE4" if key == "price_area" else real(key, env, default))
    facts = install_guide.known_facts()
    assert facts["price_area"] == "SE4" and "price_area_suggestion" not in facts
