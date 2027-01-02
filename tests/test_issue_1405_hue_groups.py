"""#1405: grupperade Philips Hue-lampor (modell Room) ger entity_id som
Python-set. Mallen serialiserade det med tojson, HA svarade 400 och
skanningen hoppade över lampan. Medlemmarna ska bli en JSON-lista.

CI installerar inte jinja2, så testet låser mallraden och JSON-kontraktet
utan att rendera HA-mallen."""
import json

import discovery


HUE_MEMBERS_LINE = (
    '"members": (s.attributes.entity_id | list) if s.entity_id.startswith(\'light.\') '
    "and s.attributes.entity_id is defined and s.attributes.entity_id is not none "
    "and s.attributes.entity_id is iterable and s.attributes.entity_id is not string else none,"
)


def test_discovery_template_lists_light_group_members():
    assert HUE_MEMBERS_LINE in discovery._TEMPLATE
    assert '"members": s.attributes.entity_id | default(none)' not in discovery._TEMPLATE


def test_hue_room_set_is_not_json_serializable():
    """Samma TypeError som rapportören såg i HA:s Template Editor."""
    try:
        json.dumps({"members": {"light.hue_tak", "light.hue_fonster"}})
    except TypeError as exc:
        assert "set" in str(exc)
    else:
        raise AssertionError("JSON ska vägra en Python-set")


def test_hue_room_members_as_list_are_json_serializable():
    members = list({"light.hue_tak", "light.hue_fonster"})
    payload = json.loads(json.dumps({"e": "light.vardagsrum", "members": members}))
    assert isinstance(payload["members"], list)
    assert set(payload["members"]) == {"light.hue_tak", "light.hue_fonster"}


def test_plain_light_without_members_stays_null():
    payload = json.loads(json.dumps({"e": "light.kok", "members": None}))
    assert payload["members"] is None
