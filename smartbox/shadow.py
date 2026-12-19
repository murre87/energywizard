"""Skuggläge: EnergyWizard räknar, planerar och visar allt som vanligt men skickar ingenting till prylarna.

Tanken (önskad av en betatestare 2026-11-03): köra EnergyWizard *bredvid* det system man redan har och se vad det
hade gjort, utan risk. Slås på i webben (Inställningar -> Skuggläge) eller med SHADOW_MODE=true.

Alla skrivvägar frågar active() och loggar i stället med record():
  - homeassistant.py: varje anrop till /api/services/... (klimat, brytare, val, nummer, knappar, Easee, Tesla ...)
  - pump.py (Thermia via Husdata-Modbus), drivrutinerna HeishaMon, NIBE lokalt och myUplink
Läsning och EnergyWizards egna sensorer i HA (sensor.smartbox_*) fungerar som vanligt.

Loggen ligger i tabellen shadow_actions (senaste 7 dygnen) och visas i webben. Samma åtgärd skrivs högst en gång
var tionde minut, så att en regel som körs varje minut inte fyller loggen.
"""
import os
import threading
import time

_last: dict = {}           # (vad) -> senast loggad, för att inte logga samma sak varje minut
REPEAT_S = 600


def scoped_controls(house):
    """Code-owned names only; configured exceptions, not proof of delivery."""
    hp = house.get('heat_pump') or {}
    hw = hp.get('hot_water_control') or {}
    bat = house.get('battery') or {}
    result = []
    if (hp.get('enabled') is True and hw.get('enabled') is True and hw.get('driver') == 'nibe_local'
            and hw.get('temperature_role_verified') is True
            and hw.get('exclusive_owner_confirmed') is True and hw.get('live_control_confirmed') is True):
        result.append('hot_water')
    transport = bat.get('command_transport', 'modbus')
    battery_verified = ((transport == 'modbus' and bat.get('default_mode_verified') is True)
                        or (transport in ('mqtt', 'modbus_mqtt_auto') and bat.get('mqtt_control_verified') is True))
    if (bat.get('enabled') is True and bat.get('driver') == 'ferroamp_modbus'
            and bat.get('control') == 'styr' and battery_verified
            and bat.get('exclusive_owner_confirmed') is True and bat.get('live_control_confirmed') is True):
        result.append('battery')
    return result


_tl = threading.local()


class bypass:
    """Tillåter skrivningar i den här tråden trots skuggläge (systemtestet, när användaren uttryckligen tryckt på knappen).
    Trådlokal: motorns övriga styrning i andra trådar förblir i skuggläge."""
    def __enter__(self):
        self._prev = getattr(_tl, "bypass", False)
        _tl.bypass = True
        return self

    def __exit__(self, *exc):
        _tl.bypass = self._prev
        return False


def active() -> bool:
    if getattr(_tl, "bypass", False):
        return False
    if os.environ.get("SHADOW_MODE", "").strip().lower() in ("1", "true", "ja", "yes"):
        return True
    try:
        import ew_settings
        if ew_settings.load_failed():
            return True          # trasig inställningsfil: fail-closed, aldrig skarp av misstag
        return bool(ew_settings.get("shadow_mode", False))
    except Exception:
        return True              # kan skuggläget inte bevisas av, är det på


def record(what: str, detail: str = "") -> None:
    """Loggar en åtgärd som skulle ha skickats. Får aldrig störa motorn."""
    now = time.time()
    key = f"{what}|{detail}"
    if now - _last.get(key, 0) < REPEAT_S:
        return
    if len(_last) > 500:      # obegränsad tillväxt: rensa utgångna nycklar
        for old in [k for k, t in _last.items() if now - t >= REPEAT_S]:
            del _last[old]
    _last[key] = now
    print(f"🕶️ Skuggläge: skulle ha gjort {what} {detail}".rstrip())
    try:
        from logger import get_db
        with get_db() as conn, conn.cursor() as cur:
            cur.execute("CREATE TABLE IF NOT EXISTS shadow_actions (id BIGSERIAL PRIMARY KEY, ts TIMESTAMPTZ DEFAULT now(), "
                        "what TEXT, detail TEXT)")
            cur.execute("INSERT INTO shadow_actions (what, detail) VALUES (%s, %s)", (what[:200], detail[:500]))
            cur.execute("DELETE FROM shadow_actions WHERE ts < now() - interval '7 days'")
            conn.commit()
    except Exception as e:
        print(f"⚠️ Skuggläget kunde inte logga: {e}")


class FakeResponse:
    """Svar till kod som kontrollerar status_code/raise_for_status/json efter ett (uteblivet) anrop.
    shadow_blocked=True så anroparen kan logga ärligt att inget skickades."""
    shadow_blocked = True
    status_code = 200
    ok = True
    text = "[]"

    def raise_for_status(self):
        return None

    def json(self):
        return []


SHADOW_NUDGE_AFTER_DAYS = 3
SHADOW_NUDGE_REPEAT_DAYS = 7


def estimate_monthly_potential(house_cfg: dict) -> tuple[int, list[str]]:
    """Konservativ månadsuppskattning (i SEK-skala, skalas sedan med nordpool.price_scale)
    utifrån husets inkopplade utrustning, plus lista på utrustning i klartext."""
    cfg = house_cfg or {}
    est_sek = 0
    eq: list[str] = []
    if cfg.get("evs") or cfg.get("chargers"):
        est_sek += 250
        eq.append("elbil")
    bat = cfg.get("battery") or {}
    if bat.get("enabled") or bat.get("driver"):
        est_sek += 250
        eq.append("batteri")
    hp = cfg.get("heat_pump") or {}
    if hp.get("enabled") or hp.get("driver"):
        est_sek += 150
        eq.append("värmepump")
    spa = cfg.get("spa") or {}
    if spa.get("enabled") or spa.get("driver"):
        est_sek += 100
        eq.append("spabad")
    if est_sek == 0:
        est_sek = 200
        eq.append("dina enheter")
    try:
        import nordpool
        scale = float(nordpool.price_scale() or 1.0)
    except Exception:
        scale = 1.0
    return max(10, int(round((est_sek * scale) / 10.0) * 10)), eq


def _shadow_action_count_7d() -> int:
    try:
        from logger import get_db
        with get_db() as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM shadow_actions WHERE ts >= now() - interval '7 days'")
            row = cur.fetchone()
            return int(row[0] or 0) if row else 0
    except Exception:
        return 0


def maybe_nudge(house_cfg: dict, now_ts: float | None = None, local_hour: int | None = None, send_fn=None) -> bool:
    """Skickar en snitsig, icke-spammig påminnelse till hushåll i skuggläge efter 3 dygn
    (högst en gång i veckan, dagtid) om hur mycket de hade kunnat spara och exakt hur
    de slår på skarp styrning (#862)."""
    if not active():
        return False
    if os.environ.get("SHADOW_MODE", "").strip().lower() in ("1", "true", "ja", "yes"):
        return False
    ts = float(now_ts if now_ts is not None else time.time())
    if local_hour is None:
        try:
            import datetime
            import nordpool
            local_hour = datetime.datetime.now(nordpool.price_timezone()).hour
        except Exception:
            local_hour = time.localtime(ts).tm_hour
    if not (10 <= int(local_hour) <= 20):
        return False
    try:
        import ew_settings
    except Exception:
        return False
    since = float(ew_settings.get("shadow_since", 0) or 0)
    if since <= 0:
        ew_settings.update(shadow_since=int(ts))
        return False
    due = float(ew_settings.get("shadow_decision_due_ts", 0) or 0) or since + 14 * 86400
    if ts >= due:
        return False   # 14-dygnsbeslutet (shadow_report) tar över, ingen dubbelpåminnelse
    if (ts - since) < SHADOW_NUDGE_AFTER_DAYS * 86400:
        return False
    last = float(ew_settings.get("shadow_nudge_last_at", 0) or 0)
    if last > 0 and (ts - last) < SHADOW_NUDGE_REPEAT_DAYS * 86400:
        return False
    est, eq = estimate_monthly_potential(house_cfg)
    try:
        import nordpool
        unit = (nordpool.cost_settings() or {}).get("currency") or "kr"
        if unit == "SEK":
            unit = "kr"
    except Exception:
        unit = "kr"
    eq_str = ", ".join(eq[:-1]) + " och " + eq[-1] if len(eq) > 1 else eq[0]
    n_act = _shadow_action_count_7d()
    act_txt = f" ({n_act} planerade styrbeslut bara senaste veckan)" if n_act >= 5 else ""
    title = "⚡ Dags att låta EnergyWizard spara pengar?"
    msg = (
        f"Du kör i skuggläge – med {eq_str} hade EnergyWizards styrning uppskattningsvis sparat "
        f"ca {est} {unit}/mån genom tajmning (solelens värde räknas inte in){act_txt}. Öppna EnergyWizard → tryck på '⚡ Slå på skarp styrning' "
        f"överst (eller Inställningar → Styrning → Skuggläge) så kör vi! 🚀"
    )
    sender = send_fn
    if sender is None:
        try:
            import notifier
            sender = lambda t, m: notifier.send_emil(t, m, {"tag": "shadow_nudge"}, key="system")
        except Exception:
            return False
    if sender(title, msg):
        ew_settings.update(shadow_nudge_last_at=int(ts))
        return True
    return False

