"""#1405: grupperade Philips Hue-lampor (modell Room) ger entity_id som
Python-set. Mallen serialiserade det med tojson, HA svarade 400 och
skanningen hoppade över lampan. Medlemmarna ska bli en JSON-lista."""
import json
from types import SimpleNamespace

from jinja2 import Environment

import discovery


def _state(eid, name, state="on", **attrs):
    return SimpleNamespace(
        entity_id=eid,
        name=name,
        state=state,
        attributes=SimpleNamespace(**attrs),
    )


def _render(states):
    env = Environment()
    rendered = env.from_string(discovery._TEMPLATE).render(
        states=states,
        device_id=lambda _eid: None,
        area_name=lambda _eid: None,
        device_attr=lambda _d, _key: None,
    )
    return json.loads(rendered)


def test_hue_room_members_as_set_serialize_to_list():
    rows = _render([
        _state(
            "light.vardagsrum",
            "Vardagsrum",
            entity_id={"light.hue_tak", "light.hue_fonster"},
        ),
        _state("light.kok", "Kök"),
        _state("switch.pump", "Pump", entity_id={"switch.a", "switch.b"}),
    ])
    by_id = {row["e"]: row for row in rows}

    members = by_id["light.vardagsrum"]["members"]
    assert isinstance(members, list)
    assert set(members) == {"light.hue_tak", "light.hue_fonster"}
    assert by_id["light.kok"]["members"] is None
    assert by_id["switch.pump"]["members"] is None


def test_light_group_members_already_a_list_stay_a_list():
    rows = _render([
        _state(
            "light.grupp",
            "Grupp",
            entity_id=["light.a", "light.b"],
        ),
    ])
    assert rows[0]["members"] == ["light.a", "light.b"]


def test_string_entity_id_attribute_is_not_split_into_characters():
    rows = _render([
        _state("light.trasig", "Trasig", entity_id="light.annan"),
    ])
    assert rows[0]["members"] is None


def test_template_without_list_cannot_serialize_hue_room_set():
    """Samma TypeError som rapportören såg i HA:s Template Editor."""
    env = Environment()
    try:
        env.from_string("{{ members | tojson }}").render(
            members={"light.hue_tak", "light.hue_fonster"}
        )
    except TypeError as exc:
        assert "set" in str(exc)
    else:
        raise AssertionError("tojson ska vägra en Python-set")
