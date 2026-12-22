"""FTW-lärdomar punkt 5+6: OCPP fasförmåga/boot-gräns och snö på panelerna.

5. En enfasorder (6 A = 1,4 kW) får aldrig bli 6 A på tre faser (4,1 kW)
   mot huvudsäkringen. Förmågan läses ur ConnectorSwitch3to1PhaseSupported,
   annars lärs den av profilavslag/mätvärden; kan boxen inte växla räknas
   ordern om till kopplade faser. Efter boot (FTW #1940: 0 A trots
   laddning) skickas motorns order om på riktigt, åt båda hållen.
6. Solprognosen är 0 när panelerna bevisligen är snötäckta (>=1 cm snö
   sedan senaste produktion, eller nollproduktion trots prognos), utan
   att inlärningen glöms. Riktig laddare/snö är halvt tills provat.
"""
import json
import threading
import time

from test_ocpp_laddbox import FakeCharger, _server

import ocpp_charger
import ocpp_server
import solar_snow
import weather


def _drv_with_station(registry, station_id="fox-laddbox", **kw):
    drv = ocpp_charger.OcppChargerDriver(id=station_id, registry=registry, **kw)
    st = registry.station(station_id)
    st.connected = True
    sent = []

    class _Conn:
        def call(self, action, payload, timeout=30.0):
            sent.append((action, payload))
            return {"status": "Accepted"}

    st._conn = _Conn()
    return drv, st, sent


def _period(payload):
    return payload["csChargingProfiles"]["chargingSchedule"]["chargingSchedulePeriod"][0]


# ------------------------------------------------------------------ faser

def test_kan_inte_vaxla_enfasorder_raknas_om_till_kopplade_faser(tmp_path):
    _srv, registry = _server(tmp_path)
    drv, st, sent = _drv_with_station(registry, phases=3)
    st.phase_switch_supported = False
    drv.set_phases(1)
    # 6 A enfas på trefasbox utan växling: under 6 A/fas -> paus, aldrig 4,1 kW
    assert drv.set_limit_a(6) is True
    assert _period(sent[-1][1]) == {"startPeriod": 0, "limit": 0.0, "numberPhases": 3}
    # 18 A enfas = 6 A på tre faser, samma totala effekt
    drv._last_write["t"] = 0.0
    assert drv.set_limit_a(18) is True
    assert _period(sent[-1][1])["limit"] == 6.0
    assert _period(sent[-1][1])["numberPhases"] == 3
    # Trefasorder rörs inte
    drv.set_phases(3)
    drv._last_write["t"] = 0.0
    assert drv.set_limit_a(10) is True
    assert _period(sent[-1][1])["limit"] == 10.0


def test_okand_formaga_gissas_inte_och_kand_vaxling_anvands(tmp_path):
    _srv, registry = _server(tmp_path)
    drv, st, sent = _drv_with_station(registry, phases=3)
    assert drv.phase_switch_supported() is None     # okänt, inte "kan"
    assert drv.read_state()["phase_switch_supported"] is None
    st.phase_switch_supported = True
    drv.set_phases(1)
    assert drv.set_limit_a(6) is True
    assert _period(sent[-1][1]) == {"startPeriod": 0, "limit": 6.0, "numberPhases": 1}


def test_profilavslag_med_numberphases_lars_och_skickar_omraknat(tmp_path):
    _srv, registry = _server(tmp_path)
    drv, st, sent = _drv_with_station(registry, phases=3)
    replies = [{"status": "NotSupported"}, {"status": "Accepted"}]

    class _Conn:
        def call(self, action, payload, timeout=30.0):
            sent.append((action, payload))
            return replies.pop(0)

    st._conn = _Conn()
    drv.set_phases(1)
    assert drv.set_limit_a(18) is True
    assert st.phase_switch_supported is False       # inlärt, sparas i statusfilen
    assert len(sent) == 2
    retry = _period(sent[1][1])
    assert retry["limit"] == 6.0 and "numberPhases" not in retry


def test_matvarden_bevisar_utebliven_vaxling(tmp_path):
    _srv, registry = _server(tmp_path)
    drv, st, sent = _drv_with_station(registry, phases=3)
    drv.set_phases(1)
    assert drv.set_limit_a(6) is True               # okänd förmåga: ordern går
    # Boxen laddar ändå på 3 faser, 4,1 kW: bevis, nästa order räknas om
    ocpp_server._apply_meter_values(st, {"meterValue": [{"sampledValue": [
        {"value": "4140", "measurand": "Power.Active.Import", "unit": "W"},
        {"value": "6", "measurand": "Current.Import", "phase": "L1"},
        {"value": "6", "measurand": "Current.Import", "phase": "L2"},
        {"value": "6", "measurand": "Current.Import", "phase": "L3"}]}]})
    assert st.phases_seen_max == 3
    drv._last_write["t"] = 0.0
    assert drv.set_limit_a(6) is True
    assert st.phase_switch_supported is False
    assert _period(sent[-1][1])["limit"] == 0.0     # paus i stället för tredubbelt


def test_fasformaga_lases_ur_getconfiguration_efter_boot(tmp_path):
    server, registry = _server(tmp_path)
    drv = ocpp_charger.OcppChargerDriver(id="fox-laddbox", registry=registry)
    box = FakeCharger(server.port)
    box.config_keys = [{"key": "ConnectorSwitch3to1PhaseSupported",
                        "readonly": True, "value": "false"}]
    try:
        box.call("BootNotification", {"chargePointVendor": "FoxESS",
                                      "chargePointModel": "A"})
        deadline = time.time() + 5
        while time.time() < deadline:
            # Svara på kommandon tills förmågan lästs (triggertråden)
            try:
                box.expect_command(timeout=1)
            except Exception:
                pass
            if registry.get("fox-laddbox").phase_switch_supported is False:
                break
        assert registry.get("fox-laddbox").phase_switch_supported is False
        assert drv.phase_switch_supported() is False
        get_cfg = [m for m in box.received if m[2] == "GetConfiguration"]
        assert get_cfg and get_cfg[0][3]["key"] == ["ConnectorSwitch3to1PhaseSupported"]
    finally:
        box.close()


def test_inlard_fasformaga_overlever_omstart(tmp_path):
    path = tmp_path / "ocpp_status.json"
    path.write_text(json.dumps({"port": 9000, "stations": [
        {"id": "fox-laddbox", "connected": True, "phases_seen_max": 3,
         "phase_switch_supported": False}]}))
    registry = ocpp_server.Registry(status_path=str(path))
    st = registry.get("fox-laddbox")
    assert st.phase_switch_supported is False and st.phases_seen_max == 3
    assert st.connected is False                    # aldrig ansluten ur filen


# ------------------------------------------------------------------- boot

def test_boot_pa_samma_anslutning_skickar_om_gransen_at_bada_hall(tmp_path):
    # FTW #1940: efter omstart kan boxen stå på 0 A trots laddning - eller
    # ha tappat vår 0 A-paus. Motorns upprepade order ska skickas om, inte
    # dedupe-svaras med fake-True.
    server, registry = _server(tmp_path)
    drv = ocpp_charger.OcppChargerDriver(id="fox-laddbox", registry=registry)
    box = FakeCharger(server.port)
    try:
        box.call("BootNotification", {"chargePointVendor": "FoxESS",
                                      "chargePointModel": "A"})
        box.call("StartTransaction", {"connectorId": 1, "idTag": "x",
                                      "meterStart": 0})
        for amps in (10, 0):
            drv._last_write["t"] = 0.0
            result = {}
            t = threading.Thread(
                target=lambda a=amps: result.update(ok=drv.set_limit_a(a)))
            t.start()
            seen = []
            for _ in range(4):
                cmd = box.expect_command()
                seen.append(cmd)
                if cmd[2] == "SetChargingProfile":
                    break
            t.join(5)
            assert result["ok"] is True
            assert _period(seen[-1][3])["limit"] == float(amps)
            # Samma order igen utan boot: dedupe, inget skickas
            assert drv.set_limit_a(amps) is True
            # Boxen bootar om på samma anslutning mitt i laddningen
            box.call("BootNotification", {"chargePointVendor": "FoxESS",
                                          "chargePointModel": "A"})
            drv._last_write["t"] = 0.0
            result = {}
            t = threading.Thread(
                target=lambda a=amps: result.update(ok=drv.set_limit_a(a)))
            t.start()
            seen = []
            for _ in range(4):
                cmd = box.expect_command()
                seen.append(cmd)
                if cmd[2] == "SetChargingProfile":
                    break
            t.join(5)
            assert result["ok"] is True, "gränsen skickades inte om efter boot"
            assert _period(seen[-1][3])["limit"] == float(amps)
    finally:
        box.close()


def test_skugglage_och_otillagd_box_far_ingen_fasorder(tmp_path, monkeypatch):
    # GetConfiguration är läsning och går bara till tillagd box; i skuggläge
    # skickas fortfarande inga styrkommandon (house_config-spärren).
    import house_config
    import shadow
    server, registry = _server(tmp_path)
    monkeypatch.setattr(ocpp_server, "REGISTRY", registry)
    box = FakeCharger(server.port, "okand-box")
    try:
        box.call("BootNotification", {"chargePointVendor": "X",
                                      "chargePointModel": "Y"})
        box.sock.settimeout(0.5)
        try:
            assert box.sock.recv(4096) == b""
        except Exception:
            pass    # tystnad = rätt, inte ens GetConfiguration
    finally:
        box.close()
    box2 = FakeCharger(server.port)
    try:
        box2.call("BootNotification", {"chargePointVendor": "FoxESS",
                                       "chargePointModel": "A"})
        cfg = {"chargers": [{"id": "fox-laddbox", "driver": "ocpp", "phases": 3}]}
        drv = house_config.build_physical_charger_drivers(cfg)["fox-laddbox"]
        for _ in range(2):
            assert box2.expect_command()[2] == "TriggerMessage"
        monkeypatch.setattr(shadow, "active", lambda: True)
        drv.set_phases(1)
        assert drv.set_limit_a(18) is False
        box2.sock.settimeout(0.5)
        try:
            assert box2.sock.recv(4096) == b""
        except Exception:
            pass
    finally:
        box2.close()


# -------------------------------------------------------------------- snö

def test_sno_bevislogik():
    assert solar_snow.verdict(1.0, 0)[0] is True        # >=1 cm sedan produktion
    assert solar_snow.verdict(2.5, 0)[0] is True
    assert solar_snow.verdict(0.9, 0)[0] is False       # för lite snö
    assert solar_snow.verdict(None, 0)[0] is False      # okänt är inte bevis
    assert solar_snow.verdict(0.0, 3)[0] is True        # täckta trots prognos
    assert solar_snow.verdict(0.0, 2)[0] is False
    assert solar_snow.verdict(None, None)[0] is False


def test_sno_nollar_prognosen_men_inte_solskenet(monkeypatch):
    from datetime import datetime, timezone
    monkeypatch.setattr(solar_snow, "covered", lambda now=None: True)
    dt = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
    assert weather.get_smart_solar_w(0.0, dt, {}, use_external=False) == 0.0
    assert weather.get_hourly_solar_w(0.0, dt, {}) == 0.0
    # Solsken som värmer huset nollas inte av snö på panelerna
    assert weather.get_smart_solar_w(0.0, dt, {}, use_external=False,
                                     snow_guard=False) > 0
    assert solar_snow.guard_w(None) is None             # okänt förblir okänt
    monkeypatch.setattr(solar_snow, "covered", lambda now=None: False)
    assert weather.get_smart_solar_w(0.0, dt, {}, use_external=False) > 0


def test_snodagar_lars_inte_in_i_inlarningen():
    # Nollad prognos loggas som 0 W: faktorerna hoppar över den, så
    # inlärningen från före snön står kvar orörd.
    import battery_learning
    pairs = [(12, 0.0, 0.0)] * 10 + [(12, 1000.0, 900.0)] * 5
    model = battery_learning.learn([], pairs, {})
    factor = model["learned"]["solar_factor"].get(12)
    assert factor is None or factor > 0.8, factor       # aldrig neddragen av snö
    ratio, use, _n = battery_learning.outcome_bias(
        [(0.0, 0.0)] * 50 + [(1.0, 0.95)] * 50, "solar")
    assert use is None or use > 0.9, (ratio, use)


def test_gpm_ber_aldrig_om_fasbyte_hos_box_som_inte_kan_vaxla():
    # Solladdning med liten sol: motorn vill 1 fas, men boxen kan bevisligen
    # inte växla. Ingen fasbytesorder, och strömmen räknas om till 3 faser
    # (paus under 6 A/fas) i stället för enfasström på trefasbox.
    import zoneinfo
    from datetime import datetime

    from test_marginal_spapaus import _state
    from gpm import GlobalPriorityManager

    nu = datetime(2026, 11, 15, 13, 22, tzinfo=zoneinfo.ZoneInfo("Europe/Stockholm"))
    g = GlobalPriorityManager()
    a = g.evaluate(_state(nu, tesla_soc=29.0, tesla_phases="ThreePhase",
                          tesla_phase_switch=False, solar_is_shaky=True,
                          avg_net_w=-4375.0, grid_import_w=0.0,
                          current_price=0.9, all_prices=[0.9] * 96))
    assert g.ev_solar_charge_active
    assert a.get("tesla_set_phases") is None, a.get("tesla_set_phases")
    amps = a.get("tesla_limit_a") or 0
    # Aldrig enfasström (upp till 19 A) på trefasboxen: antingen paus eller
    # omräknat så totala effekten håller sig inom solöverskottet.
    assert amps == 0 or amps * 3 * 230 <= 4375 * 1.2, amps


def test_open_meteo_sno_lagras_och_ar_inte_regn(monkeypatch):
    from unittest.mock import MagicMock
    monkeypatch.setattr(weather, "_add_precip_column", lambda: None)
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {"hourly": {
        "time": ["2026-12-21T10:00"], "temperature_2m": [-2.0],
        "cloudcover": [90], "windspeed_10m": [2], "winddirection_10m": [180],
        "precipitation": [0.4], "precipitation_probability": [90],
        "weathercode": [73], "snowfall": [0.6]}}
    monkeypatch.setattr(weather.requests, "get", lambda *a, **k: resp)
    captured = {}

    class _Cur:
        def executemany(self, _sql, records):
            captured["records"] = records

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    class _Conn:
        def cursor(self):
            return _Cur()

        def commit(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    monkeypatch.setattr(weather, "get_db", lambda: _Conn())
    assert weather.update_forecast() is True
    record = captured["records"][0]
    assert record[-1] == 0.6          # snowfall_cm lagras som bevis
    assert record[5] == 0             # snö räknas inte som regn
    assert "snowfall" in weather.open_meteo_url()
    assert "past_days=2" in weather.open_meteo_url()


def test_sno_okand_position_ar_inget_bevis(monkeypatch):
    # Perth: reservpositionen (Jönköping) gav svensk dagprognos mot nattens
    # nollproduktion och "snö på panelerna" mitt i natten.
    monkeypatch.setattr(weather, "LOCATION_SOURCE", "reserv")
    monkeypatch.setattr(weather, "refresh_location", lambda: (weather.LATITUDE, weather.LONGITUDE))
    monkeypatch.setattr(solar_snow, "_cache", {"t": 0.0, "covered": True, "reason": "gammal"})
    assert solar_snow.covered() is False
