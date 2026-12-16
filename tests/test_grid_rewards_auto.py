"""Automatisk Grid Rewards-bokföring från HA-sensorn (earned today/month).

Shadow är standard tills en riktig Tibber-testare bekräftat sensorns
semantik: räknar "skulle bokföras" utan att röra bokföringen/total nytta.
Skarpt kräver auto_booking="on". Seedad sensor: normal dag, månadsskifte,
sensorreset/hopp, dubbelkörning, orimligt värde, grindar, manuell vinner.
"""
import grid_rewards as gr
import savings

NOW = 1_800_000_000.0


def config(mode="shadow", owner="tibber", opt_in=True):
    return gr.normalize({"opt_in": opt_in, "auto_booking": mode,
                         "devices": [{"id": "battery", "kind": "battery",
                                      "owner": owner, "label": "Husbatteri"}]})


def reading(today=12.5, month=340.0, **kw):
    base = {"earned_today_kr": today, "earned_month_kr": month, "live_kr": 3.2,
            "status": "active", "reason": "grid_rewards", "unit": "SEK",
            "confirmed": True}
    base.update(kw)
    return base


def observe(cfg, read, today="2026-12-16", state=None, rows=None, entitled=True, ts=NOW):
    return gr.auto_observe(cfg, "battery", read, ts, is_entitled=entitled,
                           today=today, state={} if state is None else state,
                           rows=[] if rows is None else rows)


# ---------- shadow som standard ----------

def test_shadow_is_default_and_books_nothing():
    cfg = gr.normalize({"opt_in": True, "devices": [{"id": "battery", "owner": "tibber"}]})
    assert cfg["auto_booking"] == "shadow"                 # saknat värde = shadow
    assert gr.normalize({"auto_booking": "skarpt"})["auto_booking"] == "shadow"
    res = observe(cfg, reading())
    assert res["action"] == "shadow" and res["would_book_kr"] == 340.0
    assert res["state"]["battery"]["shadow"] == {"2026-12": 340.0}
    # Bokföringen och total nytta rörs inte i skuggläge.
    assert gr.ledger_total_kr([]) == 0
    benefit = {"items": [{"key": "timing", "kr": 100, "kwh": 10}],
               "steering_kr": 100, "benefit_ex_support_kr": 100, "total_kr": 100}
    assert savings.fold_grid_rewards(benefit, gr.ledger_total_kr([])) is benefit


def test_normal_day_books_month_cumulative_when_on():
    state, rows = {}, []
    res = observe(config("on"), reading(today=5.0, month=335.0), state=state, rows=rows)
    assert res["action"] == "booked" and res["booked_kr"] == 335.0
    rows = res["rows"]
    # Senare samma dygn: månadssensorn har vuxit med dagens intjäning.
    res = observe(config("on"), reading(today=12.5, month=342.5),
                  state=state, rows=rows, ts=NOW + 3600)
    assert res["action"] == "booked" and res["booked_kr"] == 342.5
    assert len(res["rows"]) == 1                          # samma månad, en rad
    assert res["rows"][0]["source"] == "ha_sensor_auto"
    assert gr.ledger_total_kr(res["rows"]) == 342.5


def test_double_run_and_restart_idempotent():
    state, rows = {}, []
    for ts in (NOW, NOW + 60, NOW + 120):                 # minutloopen, samma värde
        res = observe(config("on"), reading(), state=state, rows=rows, ts=ts)
        rows = res["rows"]
    assert len(rows) == 1 and gr.ledger_total_kr(rows) == 340.0
    # Omstart: tomt minne men persisterad bokföring + state -> ingen dubbelrad.
    res = observe(config("on"), reading(), state=dict(state), rows=list(rows), ts=NOW + 3600)
    assert len(res["rows"]) == 1 and gr.ledger_total_kr(res["rows"]) == 340.0


def test_month_shift_books_new_period_and_requires_reset():
    state, rows = {}, []
    res = observe(config("on"), reading(today=20.0, month=580.0),
                  today="2026-11-30", state=state, rows=rows)
    rows = res["rows"]
    assert res["period"] == "2026-11" and res["booked_kr"] == 580.0
    # 1 december: månadssensorn nollställd, i nivå med dagssensorn.
    res = observe(config("on"), reading(today=4.0, month=4.0),
                  today="2026-12-01", state=state, rows=rows, ts=NOW + 86400)
    assert res["action"] == "booked" and res["period"] == "2026-12"
    assert len(res["rows"]) == 2
    assert gr.ledger_total_kr(res["rows"]) == 584.0
    # Sensor som INTE nollställs vid månadsskiftet bokförs inte.
    state2, rows2 = {}, []
    observe(config("on"), reading(today=20.0, month=580.0),
            today="2026-11-30", state=state2, rows=rows2)
    res = observe(config("on"), reading(today=4.0, month=584.0),
                  today="2026-12-01", state=state2, rows=rows2, ts=NOW + 86400)
    assert res["action"] == "skipped" and res["reason"] == "month_not_reset"


# ---------- aldrig gissa: reset/hopp/orimligt/saknad ----------

def test_sensor_reset_drop_and_jump_never_book():
    state, rows = {}, []
    res = observe(config("on"), reading(today=30.0, month=370.0), state=state, rows=rows)
    rows = res["rows"]
    # Reset mitt på dagen: dagssensorn sjunker.
    res = observe(config("on"), reading(today=2.0, month=370.0),
                  state=state, rows=rows, ts=NOW + 3600)
    assert res["action"] == "skipped" and res["reason"] == "sensor_drop"
    # Hopp: månadssensorn hoppar mer än dygnstaket mellan observationer.
    res = observe(config("on"), reading(today=30.0, month=900.0),
                  state=state, rows=rows, ts=NOW + 7200)
    assert res["action"] == "skipped" and res["reason"] == "implausible_jump"
    assert gr.ledger_total_kr(rows) == 370.0              # inget av felen bokfördes
    # Tillbaka till rimlig nivå mot den gamla baslinjen: bokför igen.
    res = observe(config("on"), reading(today=35.0, month=375.0),
                  state=state, rows=rows, ts=NOW + 10800)
    assert res["action"] == "booked" and res["booked_kr"] == 375.0


def test_implausible_missing_negative_unknown_never_book():
    cases = [
        (reading(today=250.0, month=900.0), "implausible_cap"),     # över dygnstaket
        (reading(today=20.0, month=5000.0), "implausible_cap"),     # över månadstaket
        (reading(today=1250.0, month=34000.0), "implausible_cap"),  # öre i stället för kr
        (reading(today=None, month=340.0), "sensor_missing"),
        (reading(today=12.5, month=None), "sensor_missing"),
        (None, "sensor_missing"),
        (reading(today=-1.0, month=340.0), "negative"),
        (reading(today=400.0, month=340.0), "today_exceeds_month"),
        (reading(unit="öre"), "unknown_unit"),
    ]
    for read, reason in cases:
        res = observe(config("on"), read)
        assert res["action"] == "skipped" and res["reason"] == reason, (read, res)
        assert res["reason_text"]                           # anledning loggas/visas


def test_ha_discovery_and_reading_of_johnan_sensors():
    states = {
        "sensor.tibber_grid_reward_status": {"state": "active"},
        "sensor.tibber_grid_reward_reason": {"state": "paused_for_grid_rewards"},
        "sensor.tibber_grid_reward_earned_today": {
            "state": "12.5", "attributes": {"unit_of_measurement": "SEK"}},
        "sensor.tibber_grid_reward_earned_this_month": {
            "state": "340", "attributes": {"unit_of_measurement": "SEK"}},
        "sensor.tibber_grid_reward_live_session_reward": {"state": "3.2"},
    }
    found = gr.discover_entities(states)
    assert found["earned_today"].endswith("earned_today")
    assert found["earned_month"].endswith("earned_this_month")
    assert found["live"].endswith("live_session_reward")
    read = gr.read_ha(states, found)
    assert read["earned_today_kr"] == 12.5 and read["earned_month_kr"] == 340.0
    assert read["live_kr"] == 3.2 and read["unit"] == "SEK"
    assert read["status"] == "active" and read["reason"] == "paused_for_grid_rewards"
    # unknown är aldrig 0 och aldrig gissat.
    states["sensor.tibber_grid_reward_earned_today"] = {"state": "unknown"}
    assert gr.read_ha(states, found)["earned_today_kr"] is None


# ---------- grindar: premium + opt-in + Tibber-ägarskap ----------

def test_no_booking_without_premium_opt_in_or_tibber_ownership():
    res = observe(config("on"), reading(), entitled=False)
    assert res["action"] == "skipped" and res["reason"] == "not_premium"
    res = observe(config("on", opt_in=False), reading())
    assert res["action"] == "skipped" and res["reason"] == "not_opt_in"
    res = observe(config("on", owner="ew"), reading())
    assert res["action"] == "skipped" and res["reason"] == "not_tibber_owned"
    res = observe(config("off"), reading())
    assert res["action"] == "skipped" and res["reason"] == "off"
    # Shadow utan premium räknar inte heller (sensorn läses inte).
    res = observe(config("shadow"), None, entitled=False)
    assert res["action"] == "skipped" and res["reason"] == "not_premium"


# ---------- manuell korrigering vinner ----------

def test_manual_booking_wins_and_corrects_auto():
    state, rows = {}, []
    res = observe(config("on"), reading(), state=state, rows=rows)
    rows = res["rows"]
    assert gr.ledger_total_kr(rows) == 340.0
    # Manuell korrigering för samma månad: totalen följer den manuella raden.
    rows, _row = gr.record_compensation(310.0, "tibber_statement", "2026-12",
                                        device_id="battery", now_ts=NOW, rows=rows)
    assert gr.ledger_total_kr(rows) == 310.0
    # Automatiken rör inte perioden så länge manuell rad finns.
    res = observe(config("on"), reading(today=20.0, month=347.5),
                  state=state, rows=rows, ts=NOW + 3600)
    assert res["action"] == "skipped" and res["reason"] == "manual_wins"
    assert gr.ledger_total_kr(rows) == 310.0


def test_booked_auto_is_own_item_never_steering_or_monthly():
    res = observe(config("on"), reading())
    credited = gr.ledger_total_kr(res["rows"])
    benefit = {"items": [{"key": "timing", "kr": 340, "kwh": 1000}],
               "steering_kr": 340, "benefit_ex_support_kr": 340, "total_kr": 340,
               "monthly_kr": 340, "steering_monthly_kr": 340}
    out = savings.fold_grid_rewards(benefit, credited)
    assert [i["key"] for i in out["items"]] == ["timing", "grid_rewards"]
    assert out["total_kr"] == 680
    assert out["steering_kr"] == 340 and out["monthly_kr"] == 340
    assert out["benefit_ex_support_kr"] == 340
