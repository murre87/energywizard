"""#1336: valbara förbrukare under Elförbrukning. Avmarkerade hamnar i övrigt, grupper summeras."""
from datetime import datetime

from house_config import append_custom_load, custom_loads
from year_use import SWE, apply_consumers, assemble, normalize_view


def _assembled():
    meter = [(datetime(2026, 1, 1, tzinfo=SWE), 10.0, 8.0)]
    parts = [(datetime(2026, 1, 1, tzinfo=SWE), 2.0, 3.0, 1.0, 4.0)]
    valued = {(2026, 1): {
        "ev": {"kwh": 2.0, "bought_kwh": 2.0, "cost_kr": 1.0},
        "pump": {"kwh": 3.0, "bought_kwh": 3.0, "cost_kr": 1.5},
        "spa": {"kwh": 1.0, "bought_kwh": 1.0, "cost_kr": 0.5},
        "other": {"kwh": 4.0, "bought_kwh": 4.0, "cost_kr": 2.0},
    }}
    out = assemble(meter, parts, 2026, datetime(2026, 2, 1, tzinfo=SWE), valued=valued)
    out["extra_months"] = [{
        "Server": {"kwh": 1.0, "bought_kwh": 1.0, "cost_kr": 0.4},
        "Nätverk": {"kwh": 0.5, "bought_kwh": 0.5, "cost_kr": 0.2},
    }] + [{} for _ in range(11)]
    return out


def test_namngiven_last_syns_och_raknas_inte_i_ovrigt():
    out = apply_consumers(_assembled())
    january = out["months"][0]
    assert january["other_kwh"] == 4.0
    assert january["extras"]["Server"]["kwh"] == 1.0
    assert january["extras"]["Server"]["share"] == 10.0
    assert out["parts"]["extras"]["Nätverk"]["cost_kr"] == 0.2
    assert out["parts"]["other_kwh"] == 4.0
    assert "Server" in out["extra_names"]


def test_avmarkerad_last_och_elbil_laggs_tillbaka_i_ovrigt():
    out = apply_consumers(_assembled(), {"hidden": ["ev"], "hidden_extras": ["Server"]})
    january = out["months"][0]
    assert january["ev_kwh"] is None
    assert "Server" not in january["extras"]
    assert january["extras"]["Nätverk"]["kwh"] == 0.5
    # övrigt 4 + elbil 2 + server 1
    assert january["other_kwh"] == 7.0
    assert january["costs"]["other"]["cost_kr"] == 3.4
    assert out["parts"]["ev_kwh"] is None
    assert out["parts"]["other_kwh"] == 7.0


def test_grupp_summerar_tva_laster_utan_dubbelrakning():
    out = apply_consumers(_assembled(), {"groups": [{"name": "Hemelektronik", "members": ["Server", "Nätverk"]}]})
    january = out["months"][0]
    assert list(january["extras"]) == ["Hemelektronik"]
    assert january["extras"]["Hemelektronik"]["kwh"] == 1.5
    assert january["extras"]["Hemelektronik"]["cost_kr"] == 0.6
    assert january["other_kwh"] == 4.0
    assert out["view"]["groups"][0]["name"] == "Hemelektronik"


def test_okand_visning_hoppas_over():
    view = normalize_view({"hidden": ["ev", "garage"], "hidden_extras": ["Server", ""],
                           "groups": [{"name": "X", "members": ["A"]}, {"name": "Hem", "members": ["A", "B"]}]})
    assert view["hidden"] == ["ev"]
    assert view["hidden_extras"] == ["Server"]
    assert view["groups"] == [{"name": "Hem", "members": ["A", "B"]}]


def test_last_laggs_under_loads_och_dubblett_avvisas():
    text = "heat_pump:\n  enabled: true\n"
    updated = append_custom_load(text, "Server", ["sensor.server_power", "sensor.natverk_power"])
    loads = custom_loads(__import__("yaml").safe_load(updated))
    assert loads == [{"name": "Server", "entities": ["sensor.server_power", "sensor.natverk_power"],
                      "energy": None, "status": None}]
    again = append_custom_load(updated, "Ute", ["sensor.ute_power"])
    assert [item["name"] for item in custom_loads(__import__("yaml").safe_load(again))] == ["Server", "Ute"]
    try:
        append_custom_load(again, "server", ["sensor.annan_power"])
        raise AssertionError("dubblett skulle avvisas")
    except ValueError:
        pass
