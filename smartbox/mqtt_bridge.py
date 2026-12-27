"""mqtt_bridge.py - EnergyWizard i Home Assistant via MQTT med autodiscovery (idé från FTW, docs/ha-integration.md).

Utan MQTT publicerar ha_publisher.py sina sensorer via HA:s REST-API: de saknar unikt id, går inte att redigera i HA
och försvinner när HA startar om (tills nästa minut). Med en MQTT-broker inställd (Inställningar -> Home Assistant via
MQTT, eller MQTT_HOST m.fl.) blir samma sensorer riktiga entiteter under enheten "EnergyWizard", och två brytare
går att styra från HA: Skuggläge och Automatisk exportstyrning. Varje bil får en väljare, Laddläge (Auto,
Ladda nu, Pausa), huset får Hemma eller borta och en påslagen värmepump får Värme: läge (Auto, Varm,
Sänkt) och Värme: sommarstrategi (Endast varmvatten, Sänkt värmestopp, Av). Bil-kortet, Hemmet-kortet och
Värme-kortet (ha-cards/) visar dem som knappar (#557).

- Samma entitets-id som förut (sensor.smartbox_* via default_entity_id/object_id), så befintliga dashboards fungerar.
  De gamla REST-entiteterna tas bort en gång innan discovery skickas, annars skulle HA ge de nya ett _2-suffix.
- Tillgänglighet (energywizard/status) med "last will": stannar EnergyWizard visas entiteterna som otillgängliga.
- Status skrivs till inställningarna (mqtt_status) så att webben kan visa om anslutningen fungerar.
- Rör aldrig styrningen: egen tråd, alla fel fångas.
- Varje kommando (även avvisade och brytarna) journalförs i Historik (ew_log) med källa, enhet och läge (#557).
  control_journal är däremot minutvis planuppföljning (beställt mot uppmätt) och ska inte få kommandorader,
  det skulle förvränga dess andel-minuter-som-följde-planen.
"""
import json
import os
import threading
import time

PREFIX = "homeassistant"
BASE = "energywizard"
AVAIL = f"{BASE}/status"
DEVICE = {"identifiers": ["energywizard"], "name": "EnergyWizard", "manufacturer": "EnergyWizard Open",
          "model": "smartbox", "sw_version": os.environ.get("APP_VERSION", "dev")}
SWITCHES = {                    # nycklar och id i ASCII (HA:s entitets-id), visningsnamnen på svenska
    "shadow_mode": ("energywizard_shadow_mode", "Skuggläge", "mdi:incognito"),
    "auto_export": ("energywizard_auto_export", "Automatisk exportstyrning", "mdi:solar-power"),
}

_state = {"client": None, "cfg": None, "removed_rest": False}
SOURCE = "Home Assistant via MQTT"     # källan i Historik för varje kommando härifrån (#557)


def _journal(journal, device: str, mode: str, accepted: bool = True, reason: str = "") -> None:
    """Observabilitet utan beteendeändring: journal=None (tester/andra anropare) skriver ingenting, och ett
    journalfel får aldrig fälla kommandot som redan utförts."""
    if journal is None:
        return
    try:
        journal({"source": SOURCE, "device": str(device), "mode": str(mode),
                 "accepted": bool(accepted), "reason": str(reason or "")})
    except Exception as e:
        print(f"⚠️ MQTT-journal: {e}")


def config() -> dict | None:
    """Broker ur inställningarna (webben) eller miljön. None = MQTT av."""
    try:
        import ew_settings
        st = ew_settings.load()
    except Exception:
        st = {}
    host = (st.get("mqtt_host") or os.environ.get("MQTT_HOST", "")).strip()
    if not host:
        return None
    return {"host": host, "port": int(st.get("mqtt_port") or os.environ.get("MQTT_PORT") or 1883),
            "user": st.get("mqtt_user") or os.environ.get("MQTT_USER") or None,
            "password": st.get("mqtt_password") or os.environ.get("MQTT_PASSWORD") or None}


def active() -> bool:
    c = _state["client"]
    return c is not None and c.is_connected()


def _status(ok: bool, msg: str):
    try:
        import ew_settings
        ew_settings.update(mqtt_status={"ok": ok, "msg": msg, "at": int(time.time())})
    except Exception:
        pass


def _object_id(entity_id: str) -> str:
    return entity_id.split(".", 1)[1]


def discovery_payload(entity_id: str, attrs: dict) -> tuple:
    """(topic, payload) för en sensors discovery-konfiguration. Ren funktion - testas i tests/test_mqtt_bridge.py."""
    domain = entity_id.split(".", 1)[0]
    oid = _object_id(entity_id)
    name = str(attrs.get("friendly_name") or oid)
    for p in ("Smartbox ", "smartbox "):
        if name.startswith(p):
            name = name[len(p):]
    cfg = {"name": name, "unique_id": f"energywizard_{oid}", "object_id": oid, "default_entity_id": entity_id,
           "state_topic": f"{BASE}/{oid}/state", "json_attributes_topic": f"{BASE}/{oid}/attributes",
           "availability_topic": AVAIL, "device": DEVICE}
    for k in ("unit_of_measurement", "device_class", "icon", "state_class"):
        if attrs.get(k):
            cfg[k] = attrs[k]
    if domain == "binary_sensor":
        cfg.update(payload_on="on", payload_off="off")
    return f"{PREFIX}/{domain}/{BASE}/{oid}/config", cfg


def switch_payload(key: str) -> tuple:
    oid, name, icon = SWITCHES[key]
    return f"{PREFIX}/switch/{BASE}/{oid}/config", {
        "name": name, "unique_id": oid, "object_id": oid, "default_entity_id": f"switch.{oid}", "icon": icon,
        "state_topic": f"{BASE}/switch/{key}/state", "command_topic": f"{BASE}/switch/{key}/set",
        "payload_on": "ON", "payload_off": "OFF", "availability_topic": AVAIL, "device": DEVICE}


def _switch_state(key: str) -> bool:
    if key == "shadow_mode":
        import shadow
        return shadow.active()
    import logger
    return str(logger.get_all_overrides().get("solar_auto_export", "true")).lower() != "false"


def _set_switch(key: str, on: bool, journal=None):
    if key == "shadow_mode" and not on:
        # #953: skuggläget lämnas aldrig via MQTT utan giltigt
        # verifieringskvitto — samma grind som webben och ewapp. Avvisat
        # kommando journalförs med orsaken och brytaren hoppar tillbaka.
        import verification
        try:
            import i18n_py
            lang = i18n_py.language()
        except Exception:
            lang = "sv"
        err = verification.gate_error(lang)
        if err:
            print(f"📡 MQTT: avvisade att stänga av skuggläget: {err}")
            _journal(journal, SWITCHES[key][1], "av", accepted=False, reason=err)
            return False
    if key == "shadow_mode":
        import time as _time
        import ew_settings
        ew_settings.update(
            shadow_mode=True if on else None,
            shadow_choice={"mode": "shadow" if on else "active",
                           "via": "mqtt_shadow_switch",
                           "at": int(_time.time()), "explicit": True})
    else:
        import logger
        logger.set_override("solar_auto_export", "true" if on else "false")
    print(f"📡 MQTT: {SWITCHES[key][1]} {'på' if on else 'av'} (från Home Assistant)")
    _journal(journal, SWITCHES[key][1], "på" if on else "av")


CAR_MODES = ("Auto", "Ladda nu", "Pausa")
_HOUSE_CFG = os.environ.get("HOUSE_CONFIG_PATH", "/house_config.yaml")


def cars() -> list:
    """[(id, namn, maxström)] ur installationen (evs). Tom lista om installationen inte kan läsas."""
    try:
        import house_config
        out = []
        for ev in (house_config.load_house_config(_HOUSE_CFG).get("evs") or []):
            cid = str(ev.get("id") or "")
            if cid and all(ch.isalnum() or ch == "_" for ch in cid):
                try:
                    amps = int((ev.get("charger") or {}).get("max_a") or 16)
                except (TypeError, ValueError):
                    amps = 16
                out.append((cid, str(ev.get("name") or cid), max(6, min(amps, 32))))
        return out
    except Exception:
        return []


def car_select_payload(cid: str, name: str) -> tuple:
    """(topic, payload) för en bils Laddläge-väljare. Ren funktion."""
    oid = f"energywizard_ev_{cid}_mode"
    return f"{PREFIX}/select/{BASE}/{oid}/config", {
        "name": f"{name}: laddläge", "unique_id": oid, "object_id": oid, "default_entity_id": f"select.{oid}",
        "icon": "mdi:ev-station", "options": list(CAR_MODES), "state_topic": f"{BASE}/select/ev_{cid}/state",
        "command_topic": f"{BASE}/select/ev_{cid}/set", "availability_topic": AVAIL, "device": DEVICE}


def car_mode(cid: str, overrides: dict) -> str:
    """Bilens läge ur överstyrningarna: tvång = Ladda nu, spärr = Pausa, annars Auto (AI-schemat)."""
    forced = str(overrides.get(f"{cid}_force_amps") or "0").strip()
    if forced.isdigit() and int(forced) > 0:
        return "Ladda nu"
    return "Pausa" if str(overrides.get(f"{cid}_hold") or "").lower() == "on" else "Auto"


def apply_car_mode(cid: str, option: str, max_a: int, set_override, journal=None) -> bool:
    """Samma överstyrningar som appens knappar (ewapp). Ladda nu laddar tills bilen är full eller kabeln dras ur
    (charge_now.py). False om alternativet är okänt."""
    if option == "Ladda nu":
        # #877: högst 24 h, sedan tar planen över (samma som appens Ladda nu).
        for k, v in {f"{cid}_hold": "off", f"{cid}_hold_until": "", f"{cid}_force_amps": str(int(max_a)),
                     f"{cid}_force_phases": "0", f"{cid}_charge_now_target": "",
                     f"{cid}_charge_now_until": str(int(time.time() + 24 * 3600))}.items():
            set_override(k, v)
    elif option == "Pausa":
        for k, v in {f"{cid}_charge_now_target": "", f"{cid}_charge_now_until": "", f"{cid}_force_amps": "0",
                     f"{cid}_force_phases": "0", f"{cid}_hold": "on",
                     f"{cid}_hold_until": str(int(time.time() + 24 * 3600))}.items():   # #877: paus i 24 h
            set_override(k, v)
    elif option == "Auto":
        for k, v in {f"{cid}_charge_now_target": "", f"{cid}_charge_now_until": "", f"{cid}_hold": "off",
                     f"{cid}_hold_until": "", f"{cid}_force_amps": "0", f"{cid}_force_phases": "0",
                     "force_ev_recalc": "true"}.items():
            set_override(k, v)
    else:
        _journal(journal, cid, option, accepted=False, reason="okänt laddläge")
        return False
    print(f"📡 MQTT: {cid} laddläge {option} (från Home Assistant)")
    _journal(journal, cid, option)
    return True


AWAY_MODES = ("Hemma", "Borta")


def away_select_payload() -> tuple:
    """(topic, payload) för Hemma/Borta. Samma inställning som appens knappar (away_mode_enabled). Ren funktion."""
    oid = "energywizard_away_mode"
    return f"{PREFIX}/select/{BASE}/{oid}/config", {
        "name": "Hemma eller borta", "unique_id": oid, "object_id": oid, "default_entity_id": f"select.{oid}",
        "icon": "mdi:home-export-outline", "options": list(AWAY_MODES), "state_topic": f"{BASE}/select/away/state",
        "json_attributes_topic": f"{BASE}/select/away/attributes", "command_topic": f"{BASE}/select/away/set",
        "availability_topic": AVAIL, "device": DEVICE}


def away_label(enabled) -> str:
    """Borta när bortaläget är på, annars Hemma."""
    return "Borta" if enabled else "Hemma"


def away_block(overrides: dict, shadow_on: bool) -> str:
    """Varför börvärdet inte skickas, eller tomt när det gör det. manual vinner: motorn skriver inte pumpens mål då."""
    if str((overrides or {}).get("pump_smart_mode") or "auto").lower() == "manual":
        return "manual"
    return "shadow" if shadow_on else ""


HEAT_MODES = ("Auto", "Varm", "Sänkt")
HEAT_VALUES = {"Auto": "auto", "Varm": "on", "Sänkt": "off"}


def heat_enabled() -> bool:
    """Värmepumpen är påslagen i installationen. Annars publiceras ingen väljare."""
    try:
        import house_config
        hp = house_config.load_house_config(_HOUSE_CFG).get("heat_pump") or {}
        return hp.get("enabled") is True
    except Exception:
        return False


def heat_select_payload() -> tuple:
    """(topic, payload) för värmens läge. Samma tre lägen som appens knappar. Ren funktion."""
    oid = "energywizard_heat_mode"
    return f"{PREFIX}/select/{BASE}/{oid}/config", {
        "name": "Värme: läge", "unique_id": oid, "object_id": oid, "default_entity_id": f"select.{oid}",
        "icon": "mdi:thermostat", "options": list(HEAT_MODES), "state_topic": f"{BASE}/select/heat/state",
        "json_attributes_topic": f"{BASE}/select/heat/attributes", "command_topic": f"{BASE}/select/heat/set",
        "availability_topic": AVAIL, "device": DEVICE}


def heat_mode(overrides: dict) -> str:
    """Värmens läge ur överstyrningen heat: on = Varm, off = Sänkt, annars Auto."""
    return {v: k for k, v in HEAT_VALUES.items()}.get(str(overrides.get("heat") or "auto").lower(), "Auto")


def heat_block(overrides: dict, shadow_on: bool) -> str:
    """Varför läget inte når pumpen, eller tomt när det gör det. manual vinner: motorn ignorerar heat då."""
    if str(overrides.get("pump_smart_mode") or "auto").lower() == "manual":
        return "manual"
    return "shadow" if shadow_on else ""


SUMMER_STRATEGIES = ("Endast varmvatten", "Sänkt värmestopp", "Av")
# Motorns värden (main.py, override "summer_mode_strategy"): hot_water växlar pumpen till Endast varmvatten
# på sommaren, heat_stop behåller Auto men sänker värmestoppet, off rör ingenting.
SUMMER_VALUES = {"Endast varmvatten": "hot_water", "Sänkt värmestopp": "heat_stop", "Av": "off"}


def summer_strategy_payload() -> tuple:
    """(topic, payload) för sommarstrategins väljare. Publiceras bara med påslagen värmepump. Ren funktion."""
    oid = "energywizard_summer_strategy"
    return f"{PREFIX}/select/{BASE}/{oid}/config", {
        "name": "Värme: sommarstrategi", "unique_id": oid, "object_id": oid, "default_entity_id": f"select.{oid}",
        "icon": "mdi:weather-sunny", "options": list(SUMMER_STRATEGIES),
        "state_topic": f"{BASE}/select/summer_strategy/state",
        "command_topic": f"{BASE}/select/summer_strategy/set", "availability_topic": AVAIL, "device": DEVICE}


def summer_strategy(overrides: dict) -> str:
    """Strategin ur överstyrningen. Saknas den gäller motorns standard (hot_water); ett okänt värde gör
    ingenting i motorn och visas därför som Av."""
    value = str(overrides.get("summer_mode_strategy") or "").strip().lower()
    if not value:
        return "Endast varmvatten"
    return {v: k for k, v in SUMMER_VALUES.items()}.get(value, "Av")


def apply_summer_strategy(option: str, set_override, journal=None) -> bool:
    """Samma överstyrning som motorn läser (summer_mode_strategy). False om alternativet är okänt."""
    value = SUMMER_VALUES.get(option)
    if value is None:
        _journal(journal, "Värme: sommarstrategi", option, accepted=False, reason="okänd strategi")
        return False
    set_override("summer_mode_strategy", value)
    print(f"📡 MQTT: sommarstrategi {option} (från Home Assistant)")
    _journal(journal, "Värme: sommarstrategi", option)
    return True


def apply_away_mode(option: str, set_away, journal=None) -> bool:
    """Samma inställning som appens knappar. False om alternativet är okänt."""
    if option == "Borta":
        set_away(True)
    elif option == "Hemma":
        set_away(False)
    else:
        _journal(journal, "Hemmet", option, accepted=False, reason="okänt läge")
        return False
    print(f"📡 MQTT: {option} (från Home Assistant)")
    _journal(journal, "Hemmet", option)
    return True


def set_away_enabled(on: bool) -> None:
    """Skriver away_mode_enabled. Ett framtida hemkomstdatum lämnas (motorn värmer upp innan
    och slår av själv); ett passerat datum rensas så det inte stänger av bortaläget direkt."""
    import logger
    with logger.get_db() as conn, conn.cursor() as cur:
        if on:
            cur.execute("UPDATE system_settings SET away_mode_enabled = TRUE, "
                        "away_return_date = CASE WHEN away_return_date <= NOW() THEN NULL ELSE away_return_date END WHERE id = 1")
        else:
            cur.execute("UPDATE system_settings SET away_mode_enabled = FALSE WHERE id = 1")
        conn.commit()


def apply_heat_mode(option: str, set_override, journal=None) -> bool:
    """Samma överstyrning som appens värmeknappar (heat = auto/on/off). False om alternativet är okänt."""
    value = HEAT_VALUES.get(option)
    if value is None:
        _journal(journal, "Värme", option, accepted=False, reason="okänt läge")
        return False
    set_override("heat", value)
    # #877: samma tidsgräns som appknapparna (6 h), sedan Auto.
    set_override("heat_until", str(int(time.time() + 6 * 3600)) if value != "auto" else "")
    print(f"📡 MQTT: värme {option} (från Home Assistant)")
    _journal(journal, "Värme", option)
    return True


def remember_command(txt: str, get_db=None, usr: str = "Home Assistant") -> None:
    """Skriver kommandot i Historik (ew_log) med avsändaren. Får aldrig fälla MQTT."""
    line = str(txt)[:200]
    try:
        db = get_db
        if db is None:
            import logger
            db = logger.get_db
        with db() as conn, conn.cursor() as cur:
            cur.execute("CREATE TABLE IF NOT EXISTS ew_log (id BIGSERIAL PRIMARY KEY, ts TIMESTAMPTZ DEFAULT NOW(), usr TEXT, txt TEXT)")
            cur.execute("INSERT INTO ew_log (usr, txt) VALUES (%s, %s)", (str(usr)[:80], line))
            conn.commit()
    except Exception as e:
        print(f"⚠️ MQTT-logg: {e}")


def journal_command(device: str, mode: str, *, source: str = SOURCE, accepted: bool = True,
                    reason: str = "", get_db=None) -> str:
    """Ett MQTT-kommando i Historik (ew_log): vem (källa), vad (enhet + läge) och, för avvisade, varför.
    Returnerar raden som skrevs. control_journal används inte: den mäter beställt mot uppmätt per minut."""
    txt = f"{device}: {mode}" if accepted else f"Avvisat kommando, {device}: {mode}" + (f" ({reason})" if reason else "")
    remember_command(txt, get_db, usr=source)
    return txt


def _event_journal(device_label: str | None = None):
    """journal-callback till apply_*: skriver händelsen i Historik, med visningsnamn när anroparen känner det."""
    def write(ev):
        journal_command(device_label or ev["device"], ev["mode"], source=ev["source"],
                        accepted=ev["accepted"], reason=ev["reason"])
    return write


def _publish_away(client):
    try:
        import logger
        import settings
        import shadow
        on = bool(settings.get_settings().get("away_mode_enabled"))
        client.publish(f"{BASE}/select/away/state", away_label(on), retain=True)
        client.publish(f"{BASE}/select/away/attributes",
                       json.dumps({"blocked": away_block(logger.get_all_overrides(), shadow.active())}, ensure_ascii=False),
                       retain=True)
    except Exception as e:
        print(f"⚠️ MQTT bortaläge: {e}")


def _publish_heat(client):
    if not heat_enabled():
        return
    try:
        import logger
        import shadow
        ov = logger.get_all_overrides()
        client.publish(f"{BASE}/select/heat/state", heat_mode(ov), retain=True)
        client.publish(f"{BASE}/select/heat/attributes",
                       json.dumps({"blocked": heat_block(ov, shadow.active())}, ensure_ascii=False), retain=True)
    except Exception as e:
        print(f"⚠️ MQTT värmestatus: {e}")


def _publish_summer_strategy(client):
    if not heat_enabled():
        return
    try:
        import logger
        client.publish(f"{BASE}/select/summer_strategy/state",
                       summer_strategy(logger.get_all_overrides()), retain=True)
    except Exception as e:
        print(f"⚠️ MQTT sommarstrategi: {e}")


def _publish_car_states(client):
    try:
        import logger
        ov = logger.get_all_overrides()
        for cid, _name, _amps in cars():
            client.publish(f"{BASE}/select/ev_{cid}/state", car_mode(cid, ov), retain=True)
    except Exception as e:
        print(f"⚠️ MQTT bilstatus: {e}")


def _connect(cfg):
    import paho.mqtt.client as mqtt
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="energywizard-smartbox")
    if cfg["user"]:
        c.username_pw_set(cfg["user"], cfg["password"])
    c.will_set(AVAIL, "offline", retain=True)

    def on_connect(client, userdata, flags, reason, props=None):
        if getattr(reason, "is_failure", False):
            _status(False, f"Brokern nekade anslutningen: {reason}")
            return
        client.publish(AVAIL, "online", retain=True)
        for key in SWITCHES:
            topic, payload = switch_payload(key)
            client.publish(topic, json.dumps(payload, ensure_ascii=False), retain=True)
            client.subscribe(f"{BASE}/switch/{key}/set")
        for cid, name, _amps in cars():
            topic, payload = car_select_payload(cid, name)
            client.publish(topic, json.dumps(payload, ensure_ascii=False), retain=True)
            client.subscribe(f"{BASE}/select/ev_{cid}/set")
        topic, payload = away_select_payload()
        client.publish(topic, json.dumps(payload, ensure_ascii=False), retain=True)
        client.subscribe(f"{BASE}/select/away/set")
        if heat_enabled():
            topic, payload = heat_select_payload()
            client.publish(topic, json.dumps(payload, ensure_ascii=False), retain=True)
            client.subscribe(f"{BASE}/select/heat/set")
            topic, payload = summer_strategy_payload()
            client.publish(topic, json.dumps(payload, ensure_ascii=False), retain=True)
            client.subscribe(f"{BASE}/select/summer_strategy/set")
        _status(True, f"Ansluten till {cfg['host']}:{cfg['port']}")
        print(f"📡 MQTT: ansluten till {cfg['host']}:{cfg['port']} - EnergyWizard syns som enhet i Home Assistant")

    def on_message(client, userdata, msg):
        if getattr(msg, "retain", False):
            # Ett kvarblivet (retained) kommando är gammalt: det spelas
            # aldrig upp igen vid återanslutning/prenumeration.
            print(f"📡 MQTT: ignorerar kvarblivet kommando på {msg.topic}")
            return
        try:
            parts = msg.topic.split("/")
            if len(parts) == 4 and parts[1] == "select" and parts[2] == "away":
                option = msg.payload.decode().strip()
                apply_away_mode(option, set_away_enabled, journal=_event_journal("Hemma eller borta"))
                _publish_away(client)          # okänt alternativ: väljaren hoppar tillbaka, med orsaken om läget inte skickas
                return
            if len(parts) == 4 and parts[1] == "select" and parts[2] == "heat":
                import logger
                option = msg.payload.decode().strip()
                apply_heat_mode(option, logger.set_override, journal=_event_journal())
                _publish_heat(client)          # okänt alternativ: väljaren hoppar tillbaka, med orsaken om läget inte når pumpen
                return
            if len(parts) == 4 and parts[1] == "select" and parts[2] == "summer_strategy":
                option = msg.payload.decode().strip()
                if heat_enabled():
                    import logger
                    apply_summer_strategy(option, logger.set_override, journal=_event_journal())
                    _publish_summer_strategy(client)   # okänt alternativ: väljaren hoppar tillbaka
                else:                                  # kvarbliven väljare utan pump: avvisa med orsak, tyst aldrig
                    journal_command("Värme: sommarstrategi", option, accepted=False,
                                    reason="värmepumpen är inte påslagen i installationen")
                return
            if len(parts) == 4 and parts[1] == "select" and parts[2].startswith("ev_"):
                cid = parts[2][3:]
                spec = {c[0]: c for c in cars()}.get(cid)
                option = msg.payload.decode().strip()
                if spec:
                    import logger
                    if apply_car_mode(cid, option, spec[2], logger.set_override,
                                      journal=_event_journal(f"{spec[1]} ({cid}): laddläge")):
                        _publish_car_states(client)
                else:
                    journal_command(f"Okänd bil ({cid}): laddläge", option, accepted=False, reason="bilen finns inte i installationen")
                return
            key = parts[2] if len(parts) > 2 else ""
            if key in SWITCHES:
                _set_switch(key, msg.payload.decode().strip().upper() == "ON", journal=_event_journal())
                client.publish(f"{BASE}/switch/{key}/state", "ON" if _switch_state(key) else "OFF", retain=True)
        except Exception as e:
            print(f"⚠️ MQTT-kommando: {e}")

    c.on_connect = on_connect
    c.on_message = on_message
    c.connect_async(cfg["host"], cfg["port"], keepalive=60)
    c.loop_start()
    return c


def ensure():
    """Anropas varje minut av ha_publisher: (åter)ansluter när inställningarna ändrats, kopplar ner när MQTT stängts av."""
    cfg = config()
    if cfg == _state["cfg"] and (_state["client"] is not None or cfg is None):
        return
    old = _state["client"]
    if old is not None:
        try:
            old.publish(AVAIL, "offline", retain=True)
            old.loop_stop()
            old.disconnect()
        except Exception:
            pass
    _state.update(client=None, cfg=cfg, removed_rest=False)
    if cfg is None:
        return
    try:
        _state["client"] = _connect(cfg)
    except Exception as e:
        _status(False, f"Kunde inte ansluta till {cfg['host']}:{cfg['port']}: {e}")
        print(f"⚠️ MQTT: {e}")


def publish(entities: dict) -> bool:
    """Publicerar ha_publisher._collect() via MQTT. False = MQTT inte aktivt (ha_publisher använder REST som förut)."""
    if not active():
        return False
    c = _state["client"]
    if not _state["removed_rest"]:                   # de gamla REST-entiteterna bort, annars får de nya _2-suffix
        try:
            import homeassistant
            for entity_id in entities:
                homeassistant.requests.delete(f"{homeassistant._BASE}/states/{entity_id}", headers=homeassistant._HEADERS,
                                              timeout=3, verify=homeassistant._VERIFY)
        except Exception:
            pass
        _state["removed_rest"] = True
    for entity_id, (state, attrs) in entities.items():
        if state is None:
            continue
        topic, payload = discovery_payload(entity_id, attrs or {})
        c.publish(topic, json.dumps(payload, ensure_ascii=False), retain=True)
        oid = _object_id(entity_id)
        c.publish(f"{BASE}/{oid}/state", str(state), retain=True)
        extra = {k: v for k, v in (attrs or {}).items()
                 if k not in ("friendly_name", "unit_of_measurement", "device_class", "icon", "state_class")}
        c.publish(f"{BASE}/{oid}/attributes", json.dumps(extra, ensure_ascii=False, default=str), retain=True)
    for key in SWITCHES:
        c.publish(f"{BASE}/switch/{key}/state", "ON" if _switch_state(key) else "OFF", retain=True)
    _publish_car_states(c)
    _publish_away(c)
    _publish_heat(c)
    _publish_summer_strategy(c)
    return True
