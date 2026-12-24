"""Antons Balboa-spa 16-23 dec 2026: spa-boxen offline periodvis, HA:s
select_option hängde till timeout, motorn skickade om var 15:e minut ->
170 timeouts + 28 avvisade ("Low" mot low/high) i funnel, huvudloopen
blockerad upp till 42 s per försök. Fixen i homeassistant._call_service:
offline entitet = inget anrop, timeout/avvisat = backoff 15/30/60 min,
read-timeout omprövas inte direkt, skiftläge rättas före läs-före-skriv,
funnel-kvittot skipped_offline en gång per episod. Mockar requests helt."""
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))
import homeassistant as ha  # noqa: E402

SPA_RANGE = "select.bp6013g1_temperature_range"


def _resp(status=200, json_data=None):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = json_data if json_data is not None else {}
    if status >= 400:
        r.raise_for_status.side_effect = requests.HTTPError(f"HTTP {status}", response=r)
    else:
        r.raise_for_status.return_value = None
    return r


def _state(entity, state, attrs=None):
    return _resp(200, {"entity_id": entity, "state": state, "attributes": attrs or {}})


@pytest.fixture(autouse=True)
def _clean():
    ha._cmd_backoff.clear(); ha._offline_episode.clear()
    ha._offline_checked_at.clear(); ha._refused_until.clear()
    ha._states_cache.clear(); ha._ha_fail.update({"n": 0, "at": 0})
    yield
    ha._cmd_backoff.clear(); ha._offline_episode.clear()
    ha._offline_checked_at.clear(); ha._refused_until.clear()
    ha._states_cache.clear()


def test_offline_entitet_skickar_inget_och_raknas_en_gang():
    """unavailable i HA -> ingen POST alls, skipped_offline en gång per episod."""
    receipts = []
    with patch.object(ha.requests, "get", return_value=_state(SPA_RANGE, "unavailable",
                                                               {"options": ["low", "high"]})), \
         patch.object(ha.requests, "post") as post, \
         patch.object(ha, "_receipt", side_effect=lambda s, o: receipts.append((s, o))):
        for _ in range(5):   # fem cykler medan boxen är offline
            assert ha.set_select(SPA_RANGE, "low") is False
    assert post.call_count == 0
    assert receipts == [("select/select_option", "skipped_offline")]


def test_aterupptar_nar_entiteten_svarar_igen():
    """Offline -> online: nästa kommando skickas direkt, ingen paus kvar."""
    state = {"v": "unavailable", "posted": False}
    def get(url, **kw):
        # Efter POST visar återläsningen (kommandokvittot, planner-lärdom 2)
        # det nya värdet; före POST står entiteten på state["v"].
        v = "low" if state["posted"] else state["v"]
        return _state(SPA_RANGE, v, {"options": ["low", "high"]})
    def post_ok(*a, **kw):
        state["posted"] = True
        return _resp(200)
    with patch.object(ha.requests, "get", side_effect=get), \
         patch.object(ha.requests, "post", side_effect=post_ok) as post:
        assert ha.set_select(SPA_RANGE, "low") is False
        assert post.call_count == 0
        state["v"] = "high"                      # boxen tillbaka
        ha._offline_checked_at.clear()           # nästa minutkontroll
        assert ha.set_select(SPA_RANGE, "low") is True
    assert post.call_count == 1
    assert post.call_args.kwargs["json"] == {"entity_id": SPA_RANGE, "option": "low"}


def test_timeout_ger_backoff_15_30_60_och_ingen_direkt_retry():
    """Hängande integration: en POST (ingen omedelbar omprövning), sedan paus
    15 min; nästa prov efter pausen ger 30, sedan 60. Under paus: ingen POST."""
    ha._states_cache[SPA_RANGE] = {"entity_id": SPA_RANGE, "state": "high",
                                   "attributes": {"options": ["low", "high"]}}
    with patch.object(ha.requests, "get", return_value=_state(SPA_RANGE, "high",
                                                               {"options": ["low", "high"]})), \
         patch.object(ha.requests, "post", side_effect=requests.ReadTimeout("hänger")) as post, \
         patch.object(ha.time, "sleep"):
        assert ha.set_select(SPA_RANGE, "low") is False
        assert post.call_count == 1              # ingen direkt retry på read-timeout
        key = (SPA_RANGE, "select/select_option")
        assert 14 * 60 < ha._cmd_backoff[key]["until"] - time.time() <= 15 * 60
        assert ha.set_select(SPA_RANGE, "low") is False   # under paus: avstår
        assert post.call_count == 1
        ha._cmd_backoff[key]["until"] = time.time() - 1   # pausen slut -> ett prov
        assert ha.set_select(SPA_RANGE, "low") is False
        assert post.call_count == 2
        assert 29 * 60 < ha._cmd_backoff[key]["until"] - time.time() <= 30 * 60
        ha._cmd_backoff[key]["until"] = time.time() - 1
        assert ha.set_select(SPA_RANGE, "low") is False
        assert 59 * 60 < ha._cmd_backoff[key]["until"] - time.time() <= 60 * 60


def test_lyckat_anrop_nollstaller_backoff():
    ha._states_cache["switch.spa_plug"] = {"entity_id": "switch.spa_plug", "state": "off",
                                           "attributes": {}}
    with patch.object(ha.requests, "get",
                      return_value=_state("switch.spa_plug", "on")), \
         patch.object(ha.requests, "post",
                      side_effect=[requests.ReadTimeout("hänger"), _resp(200)]) as post, \
         patch.object(ha.time, "sleep"):
        assert ha.set_switch("switch.spa_plug", True) is False
        ha._cmd_backoff[("switch.spa_plug", "switch/turn_on")]["until"] = time.time() - 1
        assert ha.set_switch("switch.spa_plug", True) is True
    assert post.call_count == 2
    assert ("switch.spa_plug", "switch/turn_on") not in ha._cmd_backoff


def test_skiftlage_low_rattas_och_redan_ratt_skickas_inte():
    """'Low' begärt, entiteten står redan på 'low' -> ingenting skickas.
    Står den på 'high' skickas HA:s egen stavning 'low', aldrig 'Low' (400)."""
    with patch.object(ha.requests, "get", return_value=_state(SPA_RANGE, "low",
                                                               {"options": ["low", "high"]})), \
         patch.object(ha.requests, "post") as post:
        assert ha.set_select(SPA_RANGE, "Low") is True
    assert post.call_count == 0
    ha._states_cache.clear()
    posted = {"v": False}
    def get2(url, **kw):
        v = "low" if posted["v"] else "high"   # återläsningen efter POST
        return _state(SPA_RANGE, v, {"options": ["low", "high"]})
    def post_ok2(*a, **kw):
        posted["v"] = True
        return _resp(200)
    with patch.object(ha.requests, "get", side_effect=get2), \
         patch.object(ha.requests, "post", side_effect=post_ok2) as post:
        assert ha.set_select(SPA_RANGE, "Low") is True
    assert post.call_args.kwargs["json"]["option"] == "low"


def test_las_fore_skriv_utan_cache_range_entiteten():
    """Tom cache (första installationen/efter HA-avbrott): entiteten hämtas,
    står den redan på önskat alternativ skickas inget."""
    assert ha._states_cache == {}
    with patch.object(ha.requests, "get", return_value=_state(SPA_RANGE, "low",
                                                               {"options": ["low", "high"]})), \
         patch.object(ha.requests, "post") as post:
        assert ha.set_select(SPA_RANGE, "low") is True
    assert post.call_count == 0


def test_offline_galler_alla_kommandotyper():
    """Inte bara spa/select: switch, climate och number avstår också."""
    for entity, call in [
        ("switch.element", lambda: ha.set_switch("switch.element", True)),
        ("climate.pump", lambda: ha.set_climate_temperature("climate.pump", 21.0)),
        ("number.grans", lambda: ha.set_number("number.grans", 5)),
    ]:
        ha._states_cache[entity] = {"entity_id": entity, "state": "unknown", "attributes": {}}
        with patch.object(ha.requests, "get", return_value=_state(entity, "unknown")), \
             patch.object(ha.requests, "post") as post:
            assert call() is False
        assert post.call_count == 0, entity


def test_ogiltigt_varde_raknas_en_gang_per_timme():
    """Samma avvisade värde cykel efter cykel: ett rejected-kvitto, sedan tystnad.
    Ändrat (giltigt) värde går igenom direkt."""
    receipts = []
    posted = {"v": False}
    def get3(url, **kw):
        v = "low" if posted["v"] else "high"   # återläsningen efter POST
        return _state(SPA_RANGE, v, {"options": ["low", "high"]})
    def post_ok3(*a, **kw):
        posted["v"] = True
        return _resp(200)
    with patch.object(ha.requests, "get", side_effect=get3), \
         patch.object(ha.requests, "post", side_effect=post_ok3) as post, \
         patch.object(ha, "_receipt", side_effect=lambda s, o: receipts.append(o)):
        for _ in range(4):
            assert ha.set_select(SPA_RANGE, "medium") is False
        assert post.call_count == 0
        assert receipts == ["rejected"]
        assert ha.set_select(SPA_RANGE, "low") is True
    assert post.call_count == 1


def test_skugglage_registrerar_som_forut():
    """I skuggläget avstår vi inte: det tänkta kommandot ska registreras även
    om entiteten är offline (inget skickas på riktigt ändå)."""
    ha._states_cache[SPA_RANGE] = {"entity_id": SPA_RANGE, "state": "unavailable",
                                   "attributes": {"options": ["low", "high"]}}
    with patch("shadow.active", return_value=True), \
         patch.object(ha.requests, "get", return_value=_state(SPA_RANGE, "unavailable",
                                                               {"options": ["low", "high"]})), \
         patch.object(ha.requests, "post", return_value=_resp(200)) as post:
        assert ha.set_select(SPA_RANGE, "low") is True
    assert post.call_count == 1   # FakeResponse-vägen i drift; här mockad post


def test_funnel_och_collector_kanner_skipped_offline():
    import funnel
    assert "skipped_offline" in funnel.COMMAND_OUTCOMES
    src = (Path(__file__).resolve().parents[1] / "telemetry-collector" / "app.py").read_text()
    assert '"skipped_offline"' in src.split("FUNNEL_OUTCOMES")[1].split("\n")[0]


def test_post_service_offline_skickar_inget():
    """Vendored drivrutiner (Gecko m.fl.) via post_service: offline entitet
    ger ConnectionError direkt, ingen POST. Lista/charger_id rörs inte."""
    ha._states_cache["climate.gecko"] = {"entity_id": "climate.gecko",
                                         "state": "unavailable", "attributes": {}}
    with patch.object(ha.requests, "get", return_value=_state("climate.gecko", "unavailable")), \
         patch.object(ha.requests, "post") as post:
        with pytest.raises(ConnectionError):
            ha.post_service("climate/set_temperature",
                            {"entity_id": "climate.gecko", "temperature": 10.0}, 5)
        assert post.call_count == 0
        # Easee-formen (charger_id, ingen entitet) och lamplistor går som förut
        post.return_value = _resp(200)
        ha.post_service("easee/set_charger_dynamic_limit", {"charger_id": "EH123", "current": 10}, 5)
        ha.post_service("homeassistant/turn_on", {"entity_id": ["light.a", "light.b"]}, 15)
        assert post.call_count == 2


def test_entitet_som_saknas_i_cachen_skickas_som_forut_utan_extra_get():
    """Okänd för oss != unknown i HA: ingen extra GET före POST (den hängde
    processer utan bulk-cache), anropet går som förut och backoff skyddar
    vid timeout. Den enda GET:en är återläsningen efteråt (kommandokvittot,
    planner-lärdom 2)."""
    with patch.object(ha.requests, "get",
                      return_value=_state("switch.okand", "on")) as get, \
         patch.object(ha.requests, "post", return_value=_resp(200)) as post:
        assert ha.set_switch("switch.okand", True) is True
    assert get.call_count == 1   # bara återläsningen, ingen före POST
    assert post.call_count == 1
