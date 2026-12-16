"""Grid Rewards-grunden (#930): ägarskap, detektion, garanti, säkring, bokföring.

Seedade händelser: simulerad 10-minuters paus, falska positiver, avfärdsgaranti
sista timmen, premiumgränsen i båda lägena och bokföring utan dubbelräkning.
"""
import pytest

import grid_rewards as gr
import savings

NOW = 1_800_000_000.0


def config(owner="tibber", **dev):
    base = {"id": "tesla", "kind": "car", "owner": owner, "label": "Tesla",
            "target_soc": 80, "deadline": "07:00", "battery_kwh": 75, "max_power_w": 11000}
    base.update(dev)
    return gr.normalize({"opt_in": True, "devices": [base]})


def sample(**kw):
    base = {"connected": True, "soc": 50, "target_soc": 80, "expected_w": 11000,
            "measured_w": 0, "manual_pause": False, "fuse_derated": False,
            "data_age_s": 10, "setpoint_age_s": 9999}
    base.update(kw)
    return base


# ---------- ägarskap / premiumgräns ----------

def test_tibber_owned_never_written_and_battery_read_only():
    cfg = config()
    assert gr.effective_owner(cfg, "tesla", NOW) == "tibber"
    assert gr.may_write(cfg, "tesla", NOW) is False
    bat = gr.normalize({"opt_in": True, "devices": [{"id": "battery", "owner": "tibber"}]})
    assert gr.battery_control_override("styr", bat, NOW) == "samarbete"
    assert gr.may_write(bat, "battery", NOW) is False


def test_no_opt_in_means_ew_owns_everything():
    cfg = gr.normalize({"opt_in": False, "devices": [{"id": "tesla", "owner": "tibber"}]})
    assert gr.effective_owner(cfg, "tesla", NOW) == "ew"
    assert gr.may_write(cfg, "tesla", NOW) is True


def test_ownership_auto_expires_and_manual_takeover_returns():
    cfg = config(until_ts=NOW + 3600)
    assert gr.effective_owner(cfg, "tesla", NOW + 3599) == "tibber"
    assert gr.effective_owner(cfg, "tesla", NOW + 3600) == "ew"      # auto-utgång
    cfg2, event = gr.manual_takeover(config(), "tesla", NOW, minutes=120)
    assert event["kind"] == "manual_takeover"
    assert gr.effective_owner(cfg2, "tesla", NOW + 60) == "manual"
    assert gr.may_write(cfg2, "tesla", NOW + 60) is True
    assert gr.effective_owner(cfg2, "tesla", NOW + 121 * 60) == "tibber"  # tillbaka till Tibber
    expired = gr.expiry_events(cfg2, {"tesla": "manual"}, NOW + 121 * 60)
    assert expired and expired[0]["kind"] == "owner_expired"


def test_premium_boundary_both_modes():
    # Utan premium: ägarskap/opt-in är öppen grund, samordning/bokföring är premium.
    assert gr.authorize("owner", is_entitled=False, premium=False) is None
    assert gr.authorize("owner", is_entitled=False, premium=True)[0] == 403
    assert gr.authorize("owner", is_entitled=True, premium=True) is None
    assert gr.authorize("guest", is_entitled=True, premium=False)[0] == 403
    # Status utan premium läser ingen Grid Rewards-status och bokför ingenting.
    st = gr.status(config(), NOW, is_entitled=False)
    assert st["devices"][0]["owner"] == "tibber"
    assert "detection" not in st["devices"][0] and st["ledger_total_kr"] is None
    st2 = gr.status(config(), NOW, is_entitled=True)
    assert st2["devices"][0]["detection"]["confirmed"] is False


def test_no_tibber_password_ever_stored():
    with pytest.raises(gr.GridRewardsError):
        gr.normalize({"opt_in": True, "tibber_password": "x", "devices": []})
    info = gr.opt_in_info(config(), is_entitled=False)
    assert "lagrar aldrig" in info["no_password"]
    assert info["hacs_link"].startswith("https://my.home-assistant.io/redirect/hacs_repository/")
    assert "custom repository" in " ".join(info["guide"])
    assert "sannolikt extern styrning" in info["likely_label"]


# ---------- avvikelsedetektion: seedad 10-min paus + falska positiver ----------

def test_seeded_ten_minute_pause_detected_with_hysteresis():
    det = gr.DeviationDetector()
    events = []
    # 10 min paus, ett prov per minut: residual 11 kW mot förväntat 11 kW.
    for minute in range(11):
        r = det.step(sample(), NOW + minute * 60)
        if r:
            events.append((minute, r[0]))
    assert events == [(3, "started")]          # efter 3 min sammanhängande residual
    assert det.active and det.status(NOW)["label"] == "sannolikt extern styrning"
    assert det.status(NOW)["confirmed"] is False
    # Effekten tillbaka: en kort lucka avslutar inte (hysteres), en minut gör det.
    assert det.step(sample(measured_w=11000), NOW + 11 * 60) is None
    assert det.step(sample(), NOW + 11 * 60 + 30) is None        # paus igen: clear nollställs
    assert det.step(sample(measured_w=11000), NOW + 12 * 60) is None
    ended = det.step(sample(measured_w=11000), NOW + 13 * 60)
    assert ended and ended[0] == "ended" and not det.active


@pytest.mark.parametrize("overrides,reason", [
    ({"manual_pause": True}, "manual_pause"),
    ({"soc": 77}, "taper_near_full"),                    # nedtrappning nära målet (80)
    ({"soc": 80}, "target_reached"),
    ({"data_age_s": 600}, "stale_data"),
    ({"data_age_s": None}, "stale_data"),
    ({"fuse_derated": True}, "own_fuse_derating"),       # egen säkringsnedreglering
    ({"connected": False}, "not_connected"),
    ({"setpoint_age_s": 30}, "setpoint_changed"),
    ({"soc": None}, "soc_unknown"),
    ({"measured_w": 10500}, "within_threshold"),         # residual 500 W < 20 % av 11 kW
    ({"expected_w": 1000, "measured_w": 800}, "within_threshold"),  # 200 W < 300 W golv
])
def test_false_positives_never_trigger(overrides, reason):
    assert gr.deviation_reason(sample(**overrides)) == reason
    det = gr.DeviationDetector()
    for minute in range(10):
        assert det.step(sample(**overrides), NOW + minute * 60) is None
    assert not det.active


def test_residual_threshold_is_max_of_floor_and_share():
    assert gr.residual_threshold_w(1000) == 300
    assert gr.residual_threshold_w(11000) == 2200
    assert gr.deviation_reason(sample(measured_w=8000)) == ""   # residual 3000 > 2200


# ---------- avfärdsgaranti ----------

def test_departure_guarantee_latest_start_and_last_hour():
    deadline = NOW + 8 * 3600
    # Behov: (80-50) % av 75 kWh / 0,92 ≈ 24,5 kWh; vid 11 kW ≈ 2,22 h + 15 min marginal.
    g = gr.guarantee(NOW, deadline, 50, 80, 75, 11000, external_active=True)
    assert g["action"] == "wait" and g["need_kwh"] == pytest.approx(24.46, abs=0.01)
    assert g["latest_start_ts"] == pytest.approx(deadline - 2.22 * 3600 - 900, abs=120)
    # Extern paus förbi senaste starttid: återtagande + panic + notis.
    g2 = gr.guarantee(g["latest_start_ts"] + 60, deadline, 50, 80, 75, 11000, external_active=True)
    assert g2["action"] == "reclaim" and g2["panic"] and g2["notify"]
    assert "senaste starttid" in g2["reason"]
    # Sista timmen vinner EW även utan detekterad paus.
    g3 = gr.guarantee(deadline - 1800, deadline, 75, 80, 75, 11000, external_active=False)
    assert g3["action"] == "reclaim" and g3["last_hour"]
    # Mål nått: ingen garantiåtgärd.
    assert gr.guarantee(NOW, deadline, 80, 80, 75, 11000)["action"] == "ok"


# ---------- säkringssamordning ----------

def test_fuse_coordination_defers_own_and_alarms_without_writing_tibber():
    limit = 25 * 230 * 3
    c = gr.fuse_coordination(limit, tibber_w=11000, own_planned_w=8000)
    assert c["allowed_own_w"] == limit - 11000
    assert c["defer_own_w"] == 8000 - (limit - 11000)
    assert c["alarm"] is False and c["write_tibber"] is False
    over = gr.fuse_coordination(limit, tibber_w=limit + 2000, own_planned_w=3000)
    assert over["alarm"] is True and over["own_cut_to_w"] == 0 and over["excess_w"] == 2000
    assert over["write_tibber"] is False
    # Taket hos laddboxen sätts före fönstret: säkring - marginal - husets last.
    assert gr.handover_cap_a(25, 1, 8, 16) == 16
    assert gr.handover_cap_a(20, 1, 8, 16) == 11


# ---------- HA-sensorer / externt batteri / Homevolt ----------

def test_ha_reading_confirmed_only_with_real_sensor():
    states = {"sensor.tibber_grid_rewards_active": {"state": "on"},
              "sensor.tibber_grid_rewards_reward": {"state": "123.5"}}
    found = gr.discover_entities(states)
    assert found["active"].endswith("_active") and found["compensation"].endswith("_reward")
    read = gr.read_ha(states, found)
    assert read["active"] is True and read["compensation_kr"] == 123.5
    assert read["confirmed"] is True and read["earned_month_kr"] is None
    assert gr.read_ha({}, found)["confirmed"] is False
    assert gr.read_ha(states, {})["compensation_kr"] is None   # aldrig gissat


def test_external_battery_read_only_and_homevolt_warning():
    view = gr.external_battery_view(60, -2000, capacity_kwh=10)
    assert view["read_only"] is True and view["setpoint_w"] is None
    assert view["usable_kwh"] == 6.0
    assert "Local mode" in gr.homevolt_warning({"homevolt": True, "local_mode": True})
    assert "bryter Grid Rewards" in gr.homevolt_warning({"homevolt": True, "local_mode": False})
    assert gr.homevolt_warning({"homevolt": False}) == ""


# ---------- bokföring ----------

def test_compensation_requires_confirmed_source_and_no_double_count():
    with pytest.raises(gr.GridRewardsError):
        gr.record_compensation(100, "deviation", "2026-12", rows=[])
    rows, row = gr.record_compensation(200, "ha_sensor", "2026-12",
                                       timing_overlap_kr=30, now_ts=NOW, rows=[])
    assert row["credited_kr"] == 170          # tajmning för samma paus avdragen
    # Samma period/enhet/källa uppdateras i stället för att dubbelbokföras.
    rows, row = gr.record_compensation(210, "ha_sensor", "2026-12",
                                       timing_overlap_kr=30, now_ts=NOW, rows=rows)
    assert len(rows) == 1 and gr.ledger_total_kr(rows) == 180


def test_fold_grid_rewards_own_item_never_steering_or_monthly():
    benefit = {"items": [{"key": "timing", "kr": 340, "kwh": 1000},
                         {"key": "solar_self", "kr": 640, "kwh": 900}],
               "steering_kr": 340, "benefit_ex_support_kr": 980, "total_kr": 980,
               "monthly_kr": 980, "steering_monthly_kr": 340}
    out = savings.fold_grid_rewards(benefit, 180)
    assert [i["key"] for i in out["items"]] == ["timing", "solar_self", "grid_rewards"]
    assert out["total_kr"] == 1160
    assert out["steering_kr"] == 340                      # aldrig steering
    assert out["benefit_ex_support_kr"] == 980            # utanför månadstakten
    assert out["monthly_kr"] == 980 and out["steering_monthly_kr"] == 340
    assert benefit["total_kr"] == 980                     # inskickade dictet orört
    assert savings.fold_grid_rewards(benefit, 0) is benefit


def test_house_config_yaml_section():
    import house_config
    cfg = house_config.grid_rewards_config({"grid_rewards": {
        "opt_in": True, "devices": [{"id": "battery", "owner": "tibber", "homevolt": True}]}})
    assert cfg["opt_in"] is True and cfg["devices"][0]["kind"] == "battery"
    assert house_config.grid_rewards_config({})["opt_in"] is False
    assert house_config.grid_rewards_config({"grid_rewards": "trasig"})["devices"] == []
