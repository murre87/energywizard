"""Tester för #864: bilens egen begärda laddström (charging_amps) respekteras i plan och styrning."""
import ev_limits


def test_effective_car_specs_sanker_till_bilens_egen_grans_utan_att_mutera():
    base = {"tesla": {"phases": "3", "max_a": 16}, "nissan": {"phases": "1", "max_a": 16}}
    eff = ev_limits.effective_car_specs(base, {"tesla": 11.0, "nissan": None})
    assert eff["tesla"]["max_a"] == 11
    assert eff["nissan"]["max_a"] == 16
    assert base["tesla"]["max_a"] == 16  # originalet orört


def test_effective_car_specs_ignorerar_ogiltiga_eller_hogre_varden():
    base = {"tesla": {"phases": "3", "max_a": 16}}
    # Under 6 A (t.ex. 0 A i viloläge) ska inte låsa bilen
    assert ev_limits.effective_car_specs(base, {"tesla": 0})["tesla"]["max_a"] == 16
    assert ev_limits.effective_car_specs(base, {"tesla": 5})["tesla"]["max_a"] == 16
    # Högre än boxens max_a ska aldrig höja taket
    assert ev_limits.effective_car_specs(base, {"tesla": 32})["tesla"]["max_a"] == 16
    # När bilen ställs tillbaka på 16 A återgår taket direkt
    assert ev_limits.effective_car_specs(base, {"tesla": 16})["tesla"]["max_a"] == 16
