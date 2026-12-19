"""EnergyWizard telemetri-samlare: en EGEN, fristående tjänst - driftsätts EN gång
av Emil (inte av varje betatestare). Alla installationer skickar hit
(obligatoriskt sedan 2026-11-06, se smartbox/telemetry.py).

Tar bara emot och lagrar det smartbox/telemetry.py redan sanerat: en hashad
husidentifierare, drivrutinkategorier, feltyper, version, tidsstämpel. Inget UI
än - bara lagring + /api/recent för att själv fråga ut det senaste.
"""
import os as _os
import sys as _sys
# Veckobrevets moduler (news*.py) ligger bredvid den här filen. Sist i sökvägen: när testerna laddar app.py via filsökväg ska
# samlarens mappar inte gå före ewapp/webdashboard för andra moduler (t.ex. "app").
_here = _os.path.dirname(_os.path.abspath(__file__))
if _here not in _sys.path:
    _sys.path.append(_here)
import log_scrub  # noqa: E402
import news  # noqa: E402  (veckobrevet: anmälan, bekräftelse, avregistrering)  (samma sanering som motorn, smartbox/log_scrub.py)
# Fel i användarens miljö (full disk, databasen nere): inga felgrupper, inga ärenden, inte rött på Installationer.
# Samma lista som smartbox/env_errors.py (Emil 2026-11-13).
ENV_ERROR_TYPES = {"DiskFull", "PoolTimeout", "OperationalError", "TooManyConnections", "AdminShutdown",
                   "CannotConnectNow", "ConnectionTimeout", "InsufficientResources", "OutOfMemory",
                   "QueryCanceled", "LockNotAvailable"}
import json
import os
import smtplib
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

DB_PATH = os.environ.get("TELEMETRY_DB_PATH", "/data/telemetry.sqlite3")

# Ingest har ingen klientautentisering (klienterna har ingen nyckel att
# visa - att införa en är ett beslut som kräver klientändring). Det som
# går att göra utan att stänga ute befintliga hus: tak per hus+ändpunkt
# och retention, så samlaren inte kan fyllas eller växa för evigt.
_INGEST_HITS: dict = {}
INGEST_LIMITS = {"/ingest/drivers": (120, 3600), "/ingest/error": (300, 3600),
                 "/ingest/support-bundle": (30, 3600)}


def ingest_allowed(path: str, house: str, now_ts: float) -> bool:
    limit, window = INGEST_LIMITS.get(path, (300, 3600))
    key = (path, house or "?")
    hits = [t for t in _INGEST_HITS.get(key, []) if now_ts - t < window]
    if len(hits) >= limit:
        _INGEST_HITS[key] = hits
        return False
    hits.append(now_ts)
    _INGEST_HITS[key] = hits
    if len(_INGEST_HITS) > 10000:      # minnet ska inte växa obegränsat
        for old in [k for k, v in _INGEST_HITS.items()
                    if not v or now_ts - v[-1] >= window]:
            del _INGEST_HITS[old]
    return True


def prune_old(c, now_dt=None) -> dict:
    """Retention: fel/supportutdrag 90 dygn, snapshots 180 dygn (senaste per
    hus behålls alltid så Installationer inte tappar huset)."""
    now_dt = now_dt or datetime.now(timezone.utc)
    out = {}
    for table, days in (("errors", 90), ("error_support", 90)):
        try:
            cur = c.execute(f"DELETE FROM {table} WHERE received_at < ?",
                            ((now_dt - timedelta(days=days)).isoformat(),))
            out[table] = cur.rowcount
        except Exception:
            out[table] = 0
    try:
        cur = c.execute(
            "DELETE FROM driver_snapshots WHERE received_at < ? AND id NOT IN "
            "(SELECT MAX(id) FROM driver_snapshots GROUP BY house)",
            ((now_dt - timedelta(days=180)).isoformat(),))
        out["driver_snapshots"] = cur.rowcount
    except Exception:
        out["driver_snapshots"] = 0
    return out

# Ny-installation-mejl: valfritt, av om SMTP_HOST/ALERT_EMAIL_TO saknas. Skickas EN
# gång per unik husidentifierare (hash), aldrig på efterföljande snapshots från samma
# hus - annars blir det ett mejl varje gång smartbox startar om.
SMTP_HOST = os.environ.get("SMTP_HOST", "").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587") or 587)
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "").strip()
SMTP_FROM = os.environ.get("SMTP_FROM", "").strip() or SMTP_USER
ALERT_EMAIL_TO = os.environ.get("ALERT_EMAIL_TO", "").strip()


def _send_new_install_email(house: str, version: str) -> None:
    if not (SMTP_HOST and ALERT_EMAIL_TO):
        return
    try:
        msg = MIMEText(
            f"Ny EnergyWizard-installation upptäckt.\n\n"
            f"Husidentifierare (hashad): {house}\n"
            f"Version: {version}\n"
            f"Tid: {datetime.now(timezone.utc).isoformat()}\n"
        )
        msg["Subject"] = "🔆 Ny EnergyWizard-installation"
        msg["From"] = SMTP_FROM
        msg["To"] = ALERT_EMAIL_TO
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as s:
            s.starttls()
            if SMTP_USER:
                s.login(SMTP_USER, SMTP_PASSWORD)
            s.send_message(msg)
    except Exception as e:
        print(f"❌ Kunde inte skicka ny-installation-mejl: {e}")


HA_NOTIFY_URL = os.environ.get("HA_NOTIFY_URL", "").strip().rstrip("/")
HA_NOTIFY_TOKEN = os.environ.get("HA_NOTIFY_TOKEN", "").strip()
HA_NOTIFY_SERVICE = os.environ.get("HA_NOTIFY_SERVICE", "notify/mobile_app_emils_telefon").strip().lstrip("/")


def _notify_shadow_to_live(house: str, version: str, drivers: list[str]) -> None:
    """Meddela Emil direkt via mejl och valfri HA-pushnotis när ett hushåll växlar
    från Skuggläge (mode:shadow) till skarp styrning (#862)."""
    eq = [d for d in (drivers or []) if not d.startswith(("mode:", "size:", "temp:", "indoor:"))][:8]
    eq_str = ", ".join(eq) or "okänd utrustning"
    title = "⚡ Hushåll slog på skarp styrning!"
    body_txt = (
        f"Hus {house[:8]} (v{version}) gick precis från Skuggläge → Skarp styrning!\n"
        f"Utrustning: {eq_str}\n"
        f"Tid: {datetime.now(timezone.utc).isoformat()}\n"
    )
    if SMTP_HOST and ALERT_EMAIL_TO:
        try:
            msg = MIMEText(body_txt)
            msg["Subject"] = title
            msg["From"] = SMTP_FROM
            msg["To"] = ALERT_EMAIL_TO
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as s:
                s.starttls()
                if SMTP_USER:
                    s.login(SMTP_USER, SMTP_PASSWORD)
                s.send_message(msg)
        except Exception as e:
            print(f"❌ Kunde inte skicka skarp-styrning-mejl: {e}")
    if HA_NOTIFY_URL and HA_NOTIFY_TOKEN and HA_NOTIFY_SERVICE:
        try:
            import ssl
            import urllib.request
            ctx = ssl._create_unverified_context() if os.environ.get("HA_NOTIFY_VERIFY_SSL", "true").strip().lower() in ("0", "false", "no") else None
            req = urllib.request.Request(
                f"{HA_NOTIFY_URL}/api/services/{HA_NOTIFY_SERVICE}",
                data=json.dumps({
                    "title": title,
                    "message": f"Hus {house[:8]} (v{version}) slog på skarp styrning! ({eq_str})",
                    "data": {"tag": f"ew_live_{house[:8]}"},
                }).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {HA_NOTIFY_TOKEN}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8, context=ctx):
                pass
        except Exception as e:
            print(f"❌ Kunde inte skicka skarp-styrning-push till HA: {e}")


# Veckobrevet (2026-12-17): triggen låg i värdens cron utanför repot och
# genereringen är manuell — w51 saknades tyst. Nu kör samlaren själv:
# torsdag kl 11 svensk tid skickas veckans fil (idempotent via news_sends),
# och saknas filen onsdag kväll/torsdag morgon larmas Emil i stället för tyst exit.
_news_alerted = set()


def _news_week_id(now=None):
    from zoneinfo import ZoneInfo
    n = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo("Europe/Stockholm"))
    iso = n.isocalendar()
    return n, f"{iso[0]}-w{iso[1]:02d}"


def _news_alert(text):
    if not (SMTP_HOST and ALERT_EMAIL_TO):
        print(f"⚠️ Veckobrev: {text}")
        return
    try:
        msg = MIMEText(text)
        msg["Subject"] = "⚠️ Veckobrevet"
        msg["From"] = SMTP_FROM
        msg["To"] = ALERT_EMAIL_TO
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as s:
            s.starttls()
            if SMTP_USER:
                s.login(SMTP_USER, SMTP_PASSWORD)
            s.send_message(msg)
    except Exception as e:
        print(f"❌ Veckobrev-larm: {e}")


def _news_tick(now=None):
    """En kontroll: skicka i fönstret, larma om veckofilen saknas. Returnerar åtgärd."""
    import news_core
    import news_send
    n, wid = _news_week_id(now)
    path = os.path.join(news_core.NEWS_DIR, f"{wid}.json")
    if news_send.in_send_window(now):
        if os.path.exists(path):
            sent, fail, _ = news_send.run(path, go=True)
            return f"sent:{sent}/{fail}"
        if wid not in _news_alerted:
            _news_alerted.add(wid)
            _news_alert(f"Veckobrevet {wid} saknas ({path}) — inget skickades torsdag kl 11.")
        return "missing"
    # Onsdag 18:00 eller torsdag 10:00: varna i tid om filen saknas/hålls.
    if (n.weekday(), n.hour) in ((2, 18), (3, 10)) and f"warn:{wid}" not in _news_alerted:
        if not os.path.exists(path) or os.path.exists(path + ".hold"):
            _news_alerted.add(f"warn:{wid}")
            _news_alert(f"Veckobrevet {wid} saknas eller hålls (.hold) inför torsdag kl 11.")
            return "warned"
    return "idle"


async def _news_loop():
    import asyncio
    while True:
        try:
            await asyncio.to_thread(_news_tick)
        except Exception as e:
            print(f"❌ Veckobrev-loopen: {e}")
        await asyncio.sleep(900)


@asynccontextmanager
async def _lifespan(_app):
    import asyncio
    await _print_welcome()
    task = asyncio.create_task(_news_loop())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(title="EnergyWizard Telemetri-samlare", lifespan=_lifespan)


@contextmanager
def _db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS driver_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT, received_at TEXT, house TEXT,
            version TEXT, drivers TEXT, ts TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS errors (
            id INTEGER PRIMARY KEY AUTOINCREMENT, received_at TEXT, house TEXT,
            version TEXT, module TEXT, error_type TEXT, ts TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS known_houses (
            house TEXT PRIMARY KEY, first_seen TEXT)""")
        # Installationsfunnel + kommandokvitto (2026-12-17, smartbox/funnel.py):
        # senaste rapporten per hus (steg -> sekunder sedan mätstart, räknare per
        # kommandotyp/utfall). Bara namn ur fasta listor lagras, se _clean_funnel.
        conn.execute("""CREATE TABLE IF NOT EXISTS funnel_reports (
            house TEXT PRIMARY KEY, received_at TEXT, version TEXT, mode TEXT,
            steps TEXT, commands TEXT)""")
        # #227: sanerat supportutdrag (valfritt fält på felrapporter)
        conn.execute("""CREATE TABLE IF NOT EXISTS error_support (
            id INTEGER PRIMARY KEY AUTOINCREMENT, received_at TEXT, house TEXT,
            version TEXT, module TEXT, error_type TEXT, support TEXT)""")
        # #559: felsökningsinfo som användaren skickat med ett tryck, med en kort referens att nämna i ett ärende
        conn.execute("""CREATE TABLE IF NOT EXISTS support_bundles (
            ref TEXT PRIMARY KEY, received_at TEXT, house TEXT, version TEXT, text TEXT)""")
        # #559: en administratör ber om den fullständiga loggen. Huset hämtar sin egen rad och skickar eller avvisar.
        conn.execute("""CREATE TABLE IF NOT EXISTS log_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, house TEXT,
            admin TEXT, status TEXT, ref TEXT)""")
        conn.execute(news.SCHEMA)
        conn.execute(news.SENDS_SCHEMA)
        # Vem som hämtat supportutdrag (granskningslogg)
        conn.execute("""CREATE TABLE IF NOT EXISTS admin_access (
            id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, admin TEXT, what TEXT, detail TEXT)""")
        try:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(errors)").fetchall()}
            if "has_support" not in cols:
                conn.execute("ALTER TABLE errors ADD COLUMN has_support INTEGER DEFAULT 0")
        except Exception:
            pass
        conn.execute("CREATE INDEX IF NOT EXISTS idx_errors_house_time ON errors (house, received_at)")
        try:                                                # 2026-12-01: besparingen per hus (dygnsrapporten)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(driver_snapshots)").fetchall()}
            if "savings" not in cols:
                conn.execute("ALTER TABLE driver_snapshots ADD COLUMN savings TEXT")
        except Exception:
            pass
        yield conn
        conn.commit()
    finally:
        conn.close()


async def _print_welcome():
    print("")
    print("=" * 60)
    print("📡  EnergyWizard telemetri-samlare är igång!")
    print(f"    Lagrar i {DB_PATH} - bara det betatestare själva slagit på.")
    print("=" * 60)
    print("")


def _str_field(d: dict, key: str, max_len: int = 200) -> str:
    v = d.get(key)
    return str(v)[:max_len] if v is not None else ""


PING_MARK = "~ping"


def _clean_savings(v) -> str | None:
    """Besparingen ur dygnsrapporten (smartbox/telemetry.py _savings_summary): bara heltal, ett datum (ÅÅÅÅ-MM) och en
    valutakod sparas, som JSON. Allt annat kastas, så att fältet inte kan bära något annat."""
    if not isinstance(v, dict):
        return None

    def num(x):
        return int(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 10_000_000 else None
    cur = "".join(ch for ch in str(v.get("currency") or "") if ch.isalpha())[:3].upper()
    since = str(v.get("since") or "")[:7]
    out = {"month": num(v.get("month")), "month_days": num(v.get("month_days")), "total": num(v.get("total")),
           "since": since if len(since) == 7 and since[:4].isdigit() and since[4] == "-" and since[5:].isdigit() else None,
           "currency": cur or None}
    for k in ("total_benefit", "total_benefit_ex_support", "steering_total", "total_monthly", "steering_monthly",
              "steering_monthly_estimated", "total_monthly_estimated", "days",
              "bought_kwh", "ev_kwh"):
        val = num(v.get(k))
        if val is not None:
            out[k] = val
    # Uppskattningsnivå: bara de tre kända värdena sparas (samlar data / uppskattad / fast).
    if v.get("savings_level") in ("collecting", "estimated", "fixed"):
        out["savings_level"] = v["savings_level"]
    # Solgivarfel (#913): flagga + skälkoder ur vitlistan, inget annat.
    if v.get("solar_suspect"):
        out["solar_suspect"] = 1
        reasons = [r for r in str(v.get("solar_suspect_reasons") or "").split(",")
                   if r in ("night_production", "never_dark", "monotonic_day",
                            "self_consumption", "pv_energy", "over_cap")]
        if reasons:
            out["solar_suspect_reasons"] = ",".join(reasons)
    return json.dumps(out) if out["total"] is not None or out["month"] is not None or out.get("total_monthly") is not None else None


def _scrub_driver_tag(tag: str) -> str:
    """Rensa bort eventuella personuppgifter (VIN, gatuadress, personnamn efter NIBE/SMO-modell)
    som äldre klienter kan ha skickat i @tillverkare#modell-delen av en drivrutinstagg."""
    if not tag or "@" not in tag:
        return tag
    import re
    head, _, rest = tag.partition("@")
    maker, sep, model = rest.partition("#")
    def _clean(s: str) -> str:
        s = re.sub(r"[\s\-_/]*\b(?=[A-HJ-NPR-Z0-9]*\d)(?=[A-HJ-NPR-Z0-9]*[A-HJ-NPR-Z])[A-HJ-NPR-Z0-9]{17}\b", "", s)
        s = re.sub(
            r"\b[A-Za-zÅÄÖåäöÆØæøÜüÉé\-]{2,}(?:vägen|väg|gatan|gata|stigen|stig|gränd|gränden|allé|allén|"
            r"torget|platsen|backen|kullen|gärdet|ängen|street|road|avenue|lane|strasse|straße|weg|platz|straat|laan|veien|vei|gate)\b"
            r"(?:\s+\d+[A-Za-z]?)?",
            "", s, flags=re.I,
        )
        s = re.sub(r"\s+", " ", s).strip(" -_.")
        m = re.match(r"^((?:CU|EM|SMO|VVM|F\d{3,4}|S\d{4})(?:[\s\-]+\d+[A-Za-z0-9\-]*)*(?:\s+(?:CU|EM|3[xX]400V))*)\s+[A-ZÅÄÖ][a-zåäö]+(?:\s+[A-ZÅÄÖ][a-zåäö]+)+$", s)
        if m:
            s = m.group(1).strip(" -_.")
        m2 = re.match(r"^(\d{2,4}(?:-[A-Za-z0-9]+)?)\s+[A-ZÅÄÖ][a-zåäö]{2,}\s+[A-ZÅÄÖ][a-zåäö]{2,}$", s)
        if m2:
            s = m2.group(1)
        return s.strip(" -_.")
    maker = _clean(maker)
    model = _clean(model) if sep else ""
    if not maker:
        return head
    return f"{head}@{maker}#{model}" if model else f"{head}@{maker}"


# Entitetshälsa A: anonym räkning per entitetstyp. Bara typ + felkod ur de
# fasta listorna (samma som smartbox/entity_health.py) får lagras — en tagg
# med något annat efter prefixet (entitets-id, värde, fri text) tappas helt.
_ENTITY_HEALTH_TYPES = {"lastmatare", "innetemp", "sol", "varme", "laddbox", "sakring"}
_ENTITY_HEALTH_CODES = {"unavailable", "unknown", "frozen", "wrong_unit",
                        "unreasonable", "forecast_as_meter", "default_unconfirmed"}


def _clean_entity_health_tag(tag: str) -> str | None:
    if not tag.startswith("entityhealth:"):
        return tag
    parts = tag.split(":")
    if len(parts) == 3 and parts[1] in _ENTITY_HEALTH_TYPES \
            and parts[2] in _ENTITY_HEALTH_CODES:
        return tag
    return None
# Funnelns fasta listor — samma som smartbox/funnel.py, håll i synk. Allt annat kastas.
FUNNEL_STEPS = ("installed", "scan_done", "equipment_saved", "meter_selected", "indoor_selected",
                "verification_opened", "verification_approved", "shadow", "sharp",
                "first_command_ok", "active_7d")
FUNNEL_STEP_LABELS = {"installed": "Installerad", "scan_done": "Skanning körd",
                      "equipment_saved": "Utrustning sparad", "meter_selected": "Mätare vald",
                      "indoor_selected": "Innegivare vald", "verification_opened": "Verifiering öppnad",
                      "verification_approved": "Verifiering godkänd", "shadow": "Skuggläge",
                      "sharp": "Skarp styrning", "first_command_ok": "Första kommandot lyckades",
                      "active_7d": "Aktiv efter 7 dygn"}
FUNNEL_COMMAND_TYPES = ("climate_set_temperature", "climate_set_hvac_mode", "switch_on", "switch_off",
                        "number_set_value", "select_option", "light_on", "light_off",
                        "water_heater_set_temperature", "water_heater_set_operation_mode", "other")
FUNNEL_OUTCOMES = ("confirmed", "rejected", "timeout")


def _clean_funnel(v) -> tuple[dict, dict, str] | None:
    """Sanera funnelrapporten: bara steg/typer/utfall ur de fasta listorna och
    heltal. Inget annat kan lagras, vad klienten än skickar (#986)."""
    if not isinstance(v, dict):
        return None
    def num(x, cap):
        return int(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x <= cap else None
    steps = {}
    for step in FUNNEL_STEPS:
        n = num((v.get("steps") or {}).get(step), 10 * 365 * 86400)
        if n is not None:
            steps[step] = n
    commands = {}
    for typ in FUNNEL_COMMAND_TYPES:
        row = {}
        for outcome in FUNNEL_OUTCOMES:
            n = num(((v.get("commands") or {}).get(typ) or {}).get(outcome), 10_000_000)
            if n:
                row[outcome] = n
        if row:
            commands[typ] = row
    mode = v.get("mode") if v.get("mode") in ("shadow", "sharp") else ""
    return steps, commands, mode


def _store_funnel(c, house: str, version: str, raw) -> None:
    """Senaste rapporten per hus vinner, men stegtider/räknare slås ihop
    (minsta tid, största räknare) så en ominstallation med samma id eller en
    äldre rapport som kommer sent aldrig raderar mätning."""
    cleaned = _clean_funnel(raw)
    if not cleaned or not house:
        return
    steps, commands, mode = cleaned
    prev = c.execute("SELECT steps, commands FROM funnel_reports WHERE house = ?", (house,)).fetchone()
    if prev:
        try:
            old_steps, old_cmds = json.loads(prev[0] or "{}"), json.loads(prev[1] or "{}")
        except ValueError:
            old_steps, old_cmds = {}, {}
        for k, val in old_steps.items():
            if k in FUNNEL_STEPS and isinstance(val, (int, float)):
                steps[k] = min(steps[k], int(val)) if k in steps else int(val)
        for typ, row in old_cmds.items():
            if typ in FUNNEL_COMMAND_TYPES and isinstance(row, dict):
                cur = commands.setdefault(typ, {})
                for outcome, n in row.items():
                    if outcome in FUNNEL_OUTCOMES and isinstance(n, (int, float)):
                        cur[outcome] = max(int(cur.get(outcome, 0)), int(n))
    c.execute(
        "INSERT INTO funnel_reports (house, received_at, version, mode, steps, commands) VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(house) DO UPDATE SET received_at = excluded.received_at, version = excluded.version, "
        "mode = excluded.mode, steps = excluded.steps, commands = excluded.commands",
        (house, datetime.now(timezone.utc).isoformat(), version, mode,
         json.dumps(steps), json.dumps(commands)))


@app.post("/ingest/drivers")
async def ingest_drivers(request: Request):
    body = await request.json()
    house = _str_field(body, "house", 64)
    if not ingest_allowed("/ingest/drivers", house, datetime.now(timezone.utc).timestamp()):
        return JSONResponse({"error": "rate_limited"}, status_code=429)
    version = _str_field(body, "version", 64)
    is_ping = body.get("ping") is True
    raw_drivers = [t for t in (_clean_entity_health_tag(_scrub_driver_tag(str(x)))
                               for x in (body.get("drivers") or [])) if t]
    drivers_str = PING_MARK if is_ping else ",".join(raw_drivers)[:2000]
    is_new_house = False
    switched_to_live = False
    with _db() as c:
        prune_old(c)
        if house and not is_ping:
            prev = c.execute(
                "SELECT drivers FROM driver_snapshots WHERE house = ? AND drivers != ? ORDER BY id DESC LIMIT 1",
                (house, PING_MARK),
            ).fetchone()
            if prev and prev[0]:
                prev_tags = {t.strip() for t in str(prev[0]).split(",") if t.strip()}
                now_tags = {t.strip() for t in raw_drivers if t.strip()}
                if "mode:shadow" in prev_tags and "mode:shadow" not in now_tags:
                    switched_to_live = True
        c.execute(
            "INSERT INTO driver_snapshots (received_at, house, version, drivers, ts, savings) VALUES (?, ?, ?, ?, ?, ?)",
            (
                datetime.now(timezone.utc).isoformat(),
                house,
                version,
                # Anonymt livstecken (telemetrin av, smartbox/telemetry.py send_ping): bara ID + version
                drivers_str,
                _str_field(body, "ts", 64),
                _clean_savings(body.get("savings")),
            ),
        )
        if house and not is_ping:
            _store_funnel(c, house, version, body.get("funnel"))
        if house:
            existing = c.execute("SELECT 1 FROM known_houses WHERE house = ?", (house,)).fetchone()
            if not existing:
                c.execute("INSERT INTO known_houses (house, first_seen) VALUES (?, ?)",
                          (house, datetime.now(timezone.utc).isoformat()))
                is_new_house = True
    if is_new_house:
        _send_new_install_email(house, version)
    if switched_to_live:
        _notify_shadow_to_live(house, version, raw_drivers)
    return {"ok": True}


@app.post("/ingest/error")
async def ingest_error(request: Request):
    body = await request.json()
    house = _str_field(body, "house", 64)
    if not ingest_allowed("/ingest/error", house, datetime.now(timezone.utc).timestamp()):
        return JSONResponse({"error": "rate_limited"}, status_code=429)
    version = _str_field(body, "version", 64)
    module = _str_field(body, "module", 100)
    error_type = _str_field(body, "error_type", 100)
    support = body.get("support")
    # #227: sanera igen här (skydd i två lager) innan utdraget kan hamna i ett offentligt ärende
    support_txt = log_scrub.scrub(str(support)[:60000]) if isinstance(support, str) and support.strip() else ""
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat()
    with _db() as c:
        # Strypning i samlaren (2026-12-17): ett hus på gammal version (beb1b4b, före
        # env-grupperingen 2026-11-13) skickade PoolTimeout från ~15 moduler varje
        # timme i över en månad - 11 364 rapporter, 64 % av alla fel någonsin.
        # Klienten avdubblar numera själv, men samlaren måste tåla gamla klienter:
        # samma hus+modul+feltyp högst en gång/timme, miljöfel (databas/disk) slås
        # ihop till en rapport per hus och sex timmar oavsett modul, och ett tak
        # per hus och dygn stoppar en felstorm med många olika moduler.
        hour_ago = (now_dt - timedelta(hours=1)).isoformat()
        if c.execute("SELECT 1 FROM errors WHERE house = ? AND module = ? AND error_type = ? "
                     "AND received_at >= ? LIMIT 1", (house, module, error_type, hour_ago)).fetchone():
            return {"ok": True, "deduped": True}
        if error_type in ENV_ERROR_TYPES:
            six_h_ago = (now_dt - timedelta(hours=6)).isoformat()
            marks = ",".join("?" * len(ENV_ERROR_TYPES))
            if c.execute(f"SELECT 1 FROM errors WHERE house = ? AND error_type IN ({marks}) "
                         "AND received_at >= ? LIMIT 1",
                         (house, *sorted(ENV_ERROR_TYPES), six_h_ago)).fetchone():
                return {"ok": True, "deduped": True}
        day_ago = (now_dt - timedelta(days=1)).isoformat()
        if c.execute("SELECT COUNT(*) FROM errors WHERE house = ? AND received_at >= ?",
                     (house, day_ago)).fetchone()[0] >= 200:
            return {"ok": True, "deduped": True}
        c.execute(
            "INSERT INTO errors (received_at, house, version, module, error_type, ts, has_support) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (now, house, version, module, error_type, _str_field(body, "ts", 64), 1 if support_txt else 0),
        )
        if support_txt:
            c.execute(
                "INSERT INTO error_support (received_at, house, version, module, error_type, support) VALUES (?, ?, ?, ?, ?, ?)",
                (now, house, version, module, error_type, support_txt),
            )
    return {"ok": True}


@app.get("/api/recent")
async def recent(request: Request, limit: int = 50):
    if not _token_ok(request):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    limit = max(1, min(limit, 500))
    with _db() as c:
        drivers = c.execute(
            "SELECT received_at, house, version, drivers FROM driver_snapshots ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        errors = c.execute(
            "SELECT received_at, house, version, module, error_type FROM errors ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return JSONResponse({
        "driver_snapshots": [{"received_at": r[0], "house": r[1], "version": r[2], "drivers": r[3].split(",") if r[3] else []} for r in drivers],
        "errors": [{"received_at": r[0], "house": r[1], "version": r[2], "module": r[3], "error_type": r[4]} for r in errors],
    })


STATS_TOKEN = os.environ.get("STATS_TOKEN", "").strip()   # satt: /api/stats och /api/recent kräver X-Stats-Token
# Egen nyckel per administratör: STATS_TOKENS="emil:nyckel1,lazgeo:nyckel2". Då kan en person spärras utan att byta de andras
# nyckel, och varje hämtning av ett supportutdrag skrivs i admin_access med vem som hämtade. Den gamla delade STATS_TOKEN
# gäller kvar (som "emil").
ADMINS = {}
for _pair in os.environ.get("STATS_TOKENS", "").split(","):
    _n, _, _t = _pair.strip().partition(":")
    if _n.strip() and _t.strip():
        ADMINS[_n.strip().lower()] = _t.strip()
if STATS_TOKEN:
    ADMINS.setdefault("emil", STATS_TOKEN)


def _ct_eq(a, b) -> bool:
    """Konstanttidsjämförelse som tål icke-ASCII-text. hmac.compare_digest kastar TypeError på en str med å, ä eller ö, så en felaktig gissning med
    svenska tecken blev 500 i stället för 401."""
    import hmac
    return hmac.compare_digest(str(a).encode("utf-8"), str(b).encode("utf-8"))


# Inloggning med samma konton som EnergyWizards webbgränssnitt (som Zapfys telemetrisida): användarnamn och lösenord skickas vidare till webbens
# /api/login över Docker-nätet, bara ägaren (role owner) och namnen i TELEMETRY_UI_USERS släpps in, och svaret blir en signerad sessionskaka.
# Administratörsnyckeln (X-Stats-Token) fungerar kvar som förut, för automatik och som reserv. ADMIN_LOGIN_URL tom = ingen inloggning med konto.
ADMIN_LOGIN_URL = os.environ.get("ADMIN_LOGIN_URL", "http://webdashboard:8503/api/login").strip()
SESSION_COOKIE = "ew_tele_s"
SESSION_DAYS = 30
COOKIE_PATH = os.environ.get("TELEMETRY_COOKIE_PATH", "/telemetry")           # den publika adressen bakom swag
UI_USERS = {u.strip().lower() for u in os.environ.get("TELEMETRY_UI_USERS", "").split(",") if u.strip()}
LOGIN_FAILS_PER_HOUR = 10
_login_fails = {}


def _session_secret():
    """Hemligheten sessionskakorna signeras med: TELEMETRY_SESSION_SECRET, annars härledd ur STATS_TOKEN. Ingen av dem = inga sessioner."""
    s = os.environ.get("TELEMETRY_SESSION_SECRET", "").strip()
    if s:
        return s.encode()
    t = os.environ.get("STATS_TOKEN", "").strip()
    return ("telemetry-session/" + t).encode() if t else None


def _sign(body: str):
    import hashlib
    import hmac
    sec = _session_secret()
    return hmac.new(sec, body.encode(), hashlib.sha256).hexdigest() if sec else None


def make_session(user: str, now=None) -> str:
    import base64
    import time
    exp = int((time.time() if now is None else now) + SESSION_DAYS * 86400)
    body = base64.urlsafe_b64encode(f"{user}|{exp}".encode()).decode().rstrip("=")
    return body + "." + _sign(body)


def session_user(request, now=None):
    """Användaren i en giltig, inte utgången sessionskaka, annars None."""
    import base64
    import hmac
    import time
    v = (getattr(request, "cookies", None) or {}).get(SESSION_COOKIE, "")
    body, _, sig = v.partition(".")
    good = _sign(body) if body else None
    if not body or not sig or not good or not _ct_eq(sig, good):
        return None
    try:
        user, _, exp = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode().rpartition("|")
        return user if user and int(exp) > (time.time() if now is None else now) else None
    except Exception:
        return None


def _dash_login(user: str, password: str, ip: str):
    """Loggar in mot webbens /api/login (samma konton). Ger (http-status, svar), där svaret är {"role", "user"} vid 200."""
    import json
    import urllib.error
    import urllib.request
    if not ADMIN_LOGIN_URL:
        return 503, None
    req = urllib.request.Request(ADMIN_LOGIN_URL, data=json.dumps({"user": user, "password": password}).encode(),
                                 headers={"Content-Type": "application/json", "X-Forwarded-For": ip}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception:
        return 503, None


def _client_ip(request) -> str:
    return (request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (getattr(getattr(request, "client", None), "host", "") or "okänd"))[:64]


def _admin_name(request: Request):
    """Namnet på administratören vars nyckel skickades, eller (annars) användaren i en giltig sessionskaka. None om ingen av dem. Utan några
    nycklar alls är samlaren öppen som förut."""
    import hmac
    got = request.headers.get("X-Stats-Token", "")
    for name, tok in ADMINS.items():
        if _ct_eq(got, tok):
            return name
    return session_user(request)


def _token_ok(request: Request) -> bool:
    return not ADMINS or _admin_name(request) is not None


TRIAL_MAX_MIN = 30       # en installation som bara hördes så här kort och sedan tystnade är en testkörning, inte ett hus
TRIAL_SILENT_H = 6


def _is_trial(first_seen: str, last_seen: str, now=None) -> bool:
    """Kortlivad testkörning (en tillfällig container, en provinstallation): hördes under högst TRIAL_MAX_MIN minuter och har
    varit tyst i minst TRIAL_SILENT_H timmar. Räknas inte som aktivt hus (#614: ID:n som levde en eller två minuter låg kvar i
    husöversikten i tre dygn). Pågående korta körningar räknas tills de varit tysta tillräckligt länge."""
    try:
        a, b = datetime.fromisoformat(first_seen), datetime.fromisoformat(last_seen)
        now = now or datetime.now(timezone.utc)
        if a.tzinfo is None:
            a = a.replace(tzinfo=timezone.utc)
        if b.tzinfo is None:
            b = b.replace(tzinfo=timezone.utc)
        return (b - a).total_seconds() <= TRIAL_MAX_MIN * 60 and (now - b).total_seconds() >= TRIAL_SILENT_H * 3600
    except (TypeError, ValueError):
        return False


def _suspected_duplicates(latest: dict, first: dict, min_parts: int = 7) -> list:
    """Par av aktiva hus som EFTER ihopslagningen ändå har exakt samma utrustning (minst min_parts delar). Det ska vara noll;
    finns något är det en ny orsak till dubbletter som ska rättas. Returnerar [(hus a, hus b, antal delar)]."""
    import itertools
    fps = {h: _fingerprint(v[1]) for h, v in latest.items()}
    return [(a, b, len(fps[a])) for a, b in itertools.combinations(sorted(latest, key=lambda x: first.get(x, "")), 2)
            if len(fps[a]) >= min_parts and fps[a] == fps[b]]


ACTIVE_DAYS = 3          # smartbox skickar översikten varje dygn: hörd inom 3 dygn = aktiv


def _is_real_house(h: str) -> bool:
    """Riktiga hus är sha256-prefix (16 hextecken); testposter ("testverify", "smtptest") räknas inte."""
    return len(h) == 16 and all(c in "0123456789abcdef" for c in h)


def _norm(rest: str) -> str:
    """'easee@Easee' -> 'easee': märket är samma som drivrutinens namn och ska inte ge en egen rad."""
    drv, _, brand = rest.partition("@")
    maker, _, model = brand.partition("#")             # "Easee#Home" = märke + modell
    b = maker.lower().replace(" ", "")
    same = brand and (b.startswith(drv.lower()) or drv.lower().startswith(b))
    if same:
        return f"{drv}@{maker}#{model}" if model else drv
    return rest


# Kategorier som beskriver husets utrustning (inte inställningar, temperaturer eller märkesdetaljer som kan bli
# rikare mellan versioner): samma uppsättning = samma hus.
_EQUIPMENT = ("heatpump", "solar", "battery", "car", "charger", "meter", "spa", "size", "country")


def _fingerprint(drivers: list) -> frozenset:
    out = set()
    for d in drivers:
        cat, _, rest = d.partition(":")
        if cat == "size" and rest.startswith("fuse"):
            continue            # huvudsäkringen är en inställning som användare ändrar (#614: 25 A -> 20 A gav två hus)
        if cat in _EQUIPMENT:
            out.add(f"{cat}:{rest.partition('@')[0]}")
    return frozenset(out)


# Ett dygns rapport plus marginal. Samlaren hör huset en gång per dygn, så en ominstallation
# hinner ofta skicka en sista rapport efter att det nya id:t redan finns (#614).
_REINSTALL_OVERLAP = timedelta(hours=36)
# Äldre versioner skickar inte mätare, storlek och land. Saknas de på ena sidan är det samma hus
# om resten stämmer. Finns de på båda sidor måste de vara lika.
_FP_OPTIONAL = ("meter", "size", "country")


def _parse_ts(value: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _overlap(last_old: str, first_new: str) -> timedelta | None:
    """Hur länge det gamla id:t hördes efter att det nya dök upp.

    0 om det tystnade innan. None om överlappet är längre än en daglig rapport, eller om tiden saknas.
    Ett hus som tystnat kopplas till det id som dök upp efteråt, inte till ett tidigare hus inom fönstret."""
    if not last_old or not first_new:
        return None
    if last_old <= first_new:
        return timedelta(0)
    old, new = _parse_ts(last_old), _parse_ts(first_new)
    if old is None or new is None:
        return None
    gap = old - new
    return gap if gap <= _REINSTALL_OVERLAP else None


def _split_fingerprint(fp: frozenset) -> tuple[frozenset, dict]:
    core, optional = set(), {}
    for item in fp:
        cat, _, rest = item.partition(":")
        if cat in _FP_OPTIONAL:
            optional.setdefault(cat, set()).add(rest)
        else:
            core.add(item)
    return frozenset(core), optional


def _same_equipment(a: list, b: list) -> bool:
    """Samma hus: minst fem gemensamma utrustningsdelar. Mätare, storlek och land som bara den
    nyare rapporten har räknas inte som en skillnad. Två hus med bara en elmätare slås inte ihop."""
    fa, fb = _fingerprint(a), _fingerprint(b)
    if fa == fb:
        return len(fa) >= 5
    ca, oa = _split_fingerprint(fa)
    cb, ob = _split_fingerprint(fb)
    if ca != cb:
        return False
    for cat in set(oa) & set(ob):
        if oa[cat] != ob[cat]:
            return False
    return len(ca) + len(set(oa) & set(ob)) >= 5


def _merge_reinstalls(latest: dict, first: dict, last_seen: dict) -> dict:
    """Samma hus med nytt installations-ID (ominstallation, tappad datamapp, eller före 1.2.40 ett ID som kunde
    skrivas över). Det äldre id:t får överlappa det nyare med högst 36 timmar: en sista dygnsrapport efter bytet
    är samma hus (#614). Ett id som fortfarande hörs mer än så efter att det andra dök upp är ett annat hus
    och blir kvar. Kräver minst fem utrustningsdelar. Det id som hörts senast behålls.
    Returnerar {kvarvarande hus: [borttagna hus ...]}. Inga IP-adresser används."""
    merged = {}
    order = sorted(latest, key=lambda h: first.get(h, ""))
    for i, old in enumerate(order):
        if old not in latest:
            continue
        best = None
        for new in order[i + 1:]:
            if new not in latest or not _same_equipment(latest[old][1], latest[new][1]):
                continue
            gap = _overlap(last_seen.get(old, ""), first.get(new, ""))
            if gap is None:
                continue
            rank = (gap, first.get(new, ""), new)
            if best is None or rank < best:
                best = rank
        if best is None:
            continue
        new = best[2]
        if last_seen.get(old, "") > last_seen.get(new, ""):
            keep, drop = old, new
        else:
            keep, drop = new, old
        merged.setdefault(keep, []).extend([drop] + merged.pop(drop, []))
        latest.pop(drop)
    # Bygge utan versionsnummer ("unknown": en utvecklings- eller testkopia av ett hus som körs parallellt med det riktiga, #614)
    # är samma hus även när båda är aktiva samtidigt: slås ihop med ett riktigt hus med exakt samma utrustning. Gäller bara
    # "unknown", så att två riktiga installationer med liknande utrustning aldrig slås ihop bara för att de är samtida.
    for dev in [h for h in list(latest) if latest[h][0] in (None, "", "unknown")]:
        fp = _fingerprint(latest[dev][1])
        if len(fp) < 5:
            continue
        for real in latest:
            if real != dev and latest[real][0] not in (None, "", "unknown") and _fingerprint(latest[real][1]) == fp:
                merged.setdefault(real, []).extend([dev] + merged.pop(dev, []))
                latest.pop(dev)
                break
    return merged


@app.get("/api/funnel")
async def funnel_api(request: Request):
    """Installationsfunnel + kommandokvitto (variant A "Funnel först").

    Mätningen börjar med den version som först skickar funnelrapporten.
    Hus utan rapport är saknade mätpunkter och räknas rakt som det — deras
    historiska steg kan inte återskapas och påhittas aldrig. Tysta hus
    (>7 dygn) visas med sista kända tillstånd: sista funnelsteg, läge, version.
    Bara husprefix (8 tecken, som supportvyn) lämnar samlaren."""
    if not _token_ok(request):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    now = datetime.now(timezone.utc)
    with _db() as c:
        reports = {}
        for house, received, version, mode, steps, commands in c.execute(
                "SELECT house, received_at, version, mode, steps, commands FROM funnel_reports"):
            if not _is_real_house(house):
                continue
            try:
                reports[house] = {"received_at": received, "version": version, "mode": mode,
                                  "steps": json.loads(steps or "{}"), "commands": json.loads(commands or "{}")}
            except ValueError:
                continue
        # Senaste snapshot per hus (alla tider): aktivitet, version, läge ur taggarna
        latest = {}
        for house, version, drivers, received in c.execute(
                "SELECT house, version, drivers, received_at FROM driver_snapshots ORDER BY id"):
            if _is_real_house(house) and drivers != PING_MARK:
                latest[house] = {"version": version, "drivers": drivers or "", "last_seen": received}
        first = {h: t for h, t in c.execute("SELECT house, first_seen FROM known_houses") if _is_real_house(h)}
        vfirst = {v: t for v, t in c.execute(
            "SELECT version, min(received_at) FROM driver_snapshots WHERE version IS NOT NULL GROUP BY version")}

    def _median(xs):
        xs = sorted(xs)
        if not xs:
            return None
        mid = len(xs) // 2
        return xs[mid] if len(xs) % 2 else round((xs[mid - 1] + xs[mid]) / 2)

    measured = len(reports)
    steps_out = []
    prev_houses = None
    for step in FUNNEL_STEPS:
        times = [r["steps"][step] for r in reports.values() if step in r["steps"]]
        # active_7d kan också härledas ur samlarens egen historik: huset hördes
        # minst 7 dygn efter att det först sågs. Det gäller även hus vars klient
        # aldrig hann rapportera steget — men bara för hus med funnelrapport,
        # annars blandas mätta och omätta hus i samma siffra.
        if step == "active_7d":
            extra = 0
            for h, r in reports.items():
                if step in r["steps"]:
                    continue
                a, b = _parse_ts(first.get(h) or ""), _parse_ts((latest.get(h) or {}).get("last_seen") or "")
                if a and b and (b - a) >= timedelta(days=7):
                    extra += 1
            houses_n = len(times) + extra
        else:
            houses_n = len(times)
        steps_out.append({
            "step": step, "label": FUNNEL_STEP_LABELS[step], "houses": houses_n,
            "pct_of_measured": round(100 * houses_n / measured) if measured else None,
            "dropped_from_prev": (prev_houses - houses_n) if prev_houses is not None else None,
            "median_after_s": _median(times),
        })
        prev_houses = houses_n

    # Var sessionen tog slut: sista nådda steget per mätt hus
    ended_at = {}
    for r in reports.values():
        reached = [s for s in FUNNEL_STEPS if s in r["steps"]]
        last = reached[-1] if reached else "installed"
        ended_at[last] = ended_at.get(last, 0) + 1

    commands_out = {}
    for r in reports.values():
        for typ, row in r["commands"].items():
            agg = commands_out.setdefault(typ, {o: 0 for o in FUNNEL_OUTCOMES})
            for outcome in FUNNEL_OUTCOMES:
                agg[outcome] += int(row.get(outcome) or 0)
    for agg in commands_out.values():
        agg["sent"] = sum(agg[o] for o in FUNNEL_OUTCOMES)

    # Tysta hus med sista kända tillstånd + versionsbilden
    silent, active7, unknown_version, old_version_active = [], 0, 0, 0
    versions = {}
    for house, info in latest.items():
        seen = _parse_ts(info["last_seen"] or "")
        age_d = (now - seen).total_seconds() / 86400 if seen else None
        ver = info["version"] or ""
        if age_d is not None and age_d <= 7:
            active7 += 1
            versions[ver or "okänd"] = versions.get(ver or "okänd", 0) + 1
            if ver in ("", "unknown", "x"):
                unknown_version += 1
            vf = _parse_ts(vfirst.get(ver) or "")
            if vf and (now - vf) > timedelta(days=14):
                old_version_active += 1
        if age_d is not None and age_d > 7:
            r = reports.get(house)
            reached = [s for s in FUNNEL_STEPS if r and s in r["steps"]]
            tags = {t.strip() for t in info["drivers"].split(",") if t.strip()}
            silent.append({
                "house": house[:8], "silent_days": round(age_d),
                "last_step": FUNNEL_STEP_LABELS[reached[-1]] if reached else None,
                "mode": (r or {}).get("mode") or ("shadow" if "mode:shadow" in tags else
                                                  "sharp" if "mode:sharp" in tags else None),
                "version": ver or None,
            })
    silent.sort(key=lambda x: -x["silent_days"])
    return {
        "measured_houses": measured,
        "total_houses": len(latest),
        "missing_measurement": len([h for h in latest if h not in reports]),
        "active_7d": active7,
        "silent_7d": len(silent),
        "steps": steps_out,
        "ended_at": [{"step": s, "label": FUNNEL_STEP_LABELS[s], "houses": ended_at.get(s, 0)}
                     for s in FUNNEL_STEPS],
        "commands": commands_out,
        "silent_houses": silent[:100],
        "versions_active": versions,
        "unknown_version_active": unknown_version,
        "old_version_active_14d": old_version_active,
        "note": ("Mätningen börjar med versionen som skickar funnelrapporten. Hus utan rapport är "
                 "saknade mätpunkter; deras historiska steg kan inte återskapas."),
    }


@app.get("/api/stats")
async def stats(request: Request, me: str = ""):
    """Sammanställning för Emils dashboard: antal aktiva installationer och vilken utrustning de kör.
    Bara räknetal per kategori/drivrutin/märke - inga husidentifierare."""
    from datetime import timedelta
    if not _token_ok(request):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    since = (datetime.now(timezone.utc) - timedelta(days=ACTIVE_DAYS)).isoformat()
    with _db() as c:
        known = [r[0] for r in c.execute("SELECT house FROM known_houses")]
        rows = c.execute(
            "SELECT house, version, drivers, received_at, savings FROM driver_snapshots WHERE received_at >= ? ORDER BY id", (since,)).fetchall()
        first = {r[0]: r[1] for r in c.execute("SELECT house, first_seen FROM known_houses")}
        errs = {}
        # Bara fel som fortfarande uppstår: motorn rapporterar ett kvarstående fel en gång i timmen
        # (smartbox/telemetry.py ERROR_REPEAT), så det som inte setts på 75 minuter har upphört
        recent = (datetime.now(timezone.utc) - timedelta(minutes=75)).isoformat()
        for h, ver, mod, et in c.execute("SELECT DISTINCT house, version, module, error_type FROM errors WHERE received_at >= ?", (recent,)):
            if et in ENV_ERROR_TYPES:                      # användarens miljö, inte ett fel hos oss
                continue
            errs.setdefault(h, []).append((ver, f"{mod}: {et}"))
    latest, last_seen, saved = {}, {}, {}
    for house, version, drivers, at, sv in rows:
        if _is_real_house(house) and sv:                # senaste kända besparing: startrapporten saknar den
            try:
                saved[house] = json.loads(sv)
            except ValueError:
                pass
        if _is_real_house(house):
            latest[house] = (version, [_scrub_driver_tag(d) for d in (drivers or "").split(",") if d and d != PING_MARK],
                             drivers == PING_MARK)
            last_seen[house] = at
    trials = [h for h in latest if _is_trial(first.get(h) or "", last_seen.get(h) or "")]
    for h in trials:                                    # kortlivade testkörningar räknas inte som hus
        latest.pop(h)
    merged = _merge_reinstalls(latest, first, last_seen)
    # När varje version först sågs (hos något hus): de som dök upp inom 2 dygn från den nyaste räknas som aktuella
    with _db() as c:
        vfirst = {v: t for v, t in c.execute("SELECT version, min(received_at) FROM driver_snapshots WHERE version IS NOT NULL GROUP BY version")}
        egroups = {}
        recent48 = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat()
        for h, ver, mod, et, rec in c.execute("SELECT house, version, module, error_type, received_at FROM errors WHERE received_at >= ?", (recent48,)):
            if not _is_real_house(h) or et in ENV_ERROR_TYPES:
                continue
            g = egroups.setdefault(f"{mod}: {et}", {"key": f"{mod}: {et}", "houses": set(), "versions": set(), "last": rec, "reports": 0})
            g["houses"].add(h); g["versions"].add(ver or "okänd"); g["reports"] += 1; g["last"] = max(g["last"], rec)
    live_versions = [vfirst.get(v[0]) for v in latest.values() if vfirst.get(v[0])]
    newest = max(live_versions) if live_versions else None
    def _current(ver):
        t = vfirst.get(ver)
        if not t or not newest:
            return None
        return (datetime.fromisoformat(newest) - datetime.fromisoformat(t)) <= timedelta(hours=48)
    equipment, versions = {}, {}
    for version, drivers, _ in latest.values():
        versions[version or "okänd"] = versions.get(version or "okänd", 0) + 1
        for d in drivers:                     # enheter, inte hus: två Easee-boxar i samma hus räknas som 2
            cat, _, rest = d.partition(":")
            rest = _norm(rest)
            equipment.setdefault(cat, {})
            equipment[cat][rest] = equipment[cat].get(rest, 0) + 1
    # Per installation, anonymt (Hus 1, 2 ... i den ordning de dök upp) - inga husidentiteter i svaret.
    # me = anroparens eget hash (webben räknar fram det ur sin house_id) markerar "ditt hus".
    # Styrningens besparing och total nytta inkl. solel har olika tak (samma som kundportalen).
    _max_steering = {"SEK": 5000, "NOK": 5000, "DKK": 3500, "CZK": 12000, "EUR": 500, "GBP": 500, "USD": 500, "AUD": 800}
    _max_total = {"SEK": 10000, "NOK": 10000, "DKK": 7000, "CZK": 24000, "EUR": 1000, "GBP": 1000, "USD": 1000, "AUD": 1700}
    def _estimated_rate(sv, field, total_field):
        """Uppskattad månadstakt (30–59 räknade dygn): explicit fält från nya versioner,
        annars framräknad ur totalen sedan start. None utanför uppskattningsnivån."""
        days = sv.get("days") or 0
        if not 30 <= days < 60:
            return None
        if sv.get(field) is not None:
            return sv[field]
        if sv.get(total_field) is not None:
            return round(sv[total_field] * 30.4375 / days / 10) * 10
        return None

    def _is_suspect(sv, devs):
        if not sv:
            return False
        cur = sv.get("currency") or "SEK"
        if sv.get("total_monthly") is not None and abs(sv["total_monthly"]) > _max_total.get(cur, 10000):
            return True
        if sv.get("steering_monthly") is not None and abs(sv["steering_monthly"]) > _max_steering.get(cur, 5000):
            return True
        # Orimlighetstaken gäller även uppskattade värden (30–59 dygn).
        est_s = _estimated_rate(sv, "steering_monthly_estimated", "steering_total")
        if est_s is not None and abs(est_s) > _max_steering.get(cur, 5000):
            return True
        est_t = _estimated_rate(sv, "total_monthly_estimated", "total_benefit_ex_support")
        if est_t is not None and abs(est_t) > _max_total.get(cur, 10000):
            return True
        meters = devs.get("meter") or []
        if any("forecast.solar" in m.lower() or "solcast" in m.lower() for m in meters):
            return True
        return False
    houses = []
    since = {h: min([first.get(h) or ""] + [first.get(o) or "" for o in merged.get(h, [])]) for h in latest}
    for i, h in enumerate(sorted(latest, key=lambda x: since[x]), start=1):
        devs = {}
        for d in latest[h][1]:
            cat, _, rest = d.partition(":")
            devs.setdefault(cat, []).append(_norm(rest))
        sv = saved.get(h) or next((saved[o] for o in merged.get(h, []) if o in saved), None)
        houses.append({"label": f"Hus {i}", "since": since[h][:10],
                       "reinstalls": len(merged.get(h, [])), "last_seen": last_seen.get(h), "current": _current(latest[h][0]),
                       "mine": bool(me) and (h == me or me in merged.get(h, [])), "devices": devs,
                       # Land + stad/elområde per hushåll (Emil 2026-12-17), ärligt tomt där det saknas
                       "place": {"country": (devs.get("country") or [None])[0],
                                 "city": (devs.get("city") or [None])[0],
                                 "area": (devs.get("area") or [None])[0]},
                       # Okänt läge är okänt, inte skarpt: bara en uttrycklig
                       # mode-tagg bevisar läget.
                       "shadow": True if "mode:shadow" in latest[h][1]
                                 else False if "mode:sharp" in latest[h][1] else None,
                       "ping_only": latest[h][2],     # bara anonymt livstecken (telemetrin av): ID + version
                       # Bara fel från husets nuvarande version: ett fel som rättats i en senare version försvinner
                       # när huset uppdaterats, i stället för att ligga kvar ett dygn
                       "version": latest[h][0], "errors": sorted({e for v, e in errs.get(h, []) if v == latest[h][0]}),
                       # Vad prisstyrningen sparat (avrundat, husets valuta), None tills huset kör en version som skickar det
                       "savings": sv,
                       # Solgivaren visar orimligt (#913): totalen saknar solpost och är
                       # inte jämförbar, men styrningen (mätarbaserad) är fortfarande giltig.
                       "solar_suspect": bool(sv and sv.get("solar_suspect")),
                       "savings_suspect": _is_suspect(sv, devs)})
    savings_sum = {}                                    # summa och månadssnitt per valuta över husen som rapporterat
    for hh in houses:
        sv = hh["savings"]
        if sv and sv.get("currency"):
            cur = sv["currency"]
            t = savings_sum.setdefault(cur, {
                "month": 0, "total": 0, "houses": 0,
                "total_monthly_sum": 0, "total_monthly_houses": 0,
                "steering_monthly_sum": 0, "steering_monthly_houses": 0,
                "total_monthly_estimated_sum": 0, "total_monthly_estimated_houses": 0,
                "steering_monthly_estimated_sum": 0, "steering_monthly_estimated_houses": 0,
                "collecting_houses": 0,
            })
            t["month"] += sv.get("month") or 0
            t["total"] += sv.get("total") or 0
            t["houses"] += 1
            # Månadssnittet räknas bara på skarpa hus utan uppenbart sensorfel och med minst
            # 60 räknade dygn (kort historik extrapoleras för svängigt för ett fast snitt).
            # Uppskattade hus (30–59 dygn) får ett separat märkt snitt och blandas aldrig
            # in i det fasta; under 30 dygn finns ingen månadssiffra alls (samlar data).
            if hh["shadow"] is False and not hh["savings_suspect"]:
                days = sv.get("days") or 0
                # Solgivarfel (#913): totalen (utan solpost) hålls utanför totalsnittet,
                # styrningssnittet behåller huset - styrningen mäts av nätmätaren.
                solar_ok = not hh["solar_suspect"]
                if days >= 60:
                    if solar_ok and sv.get("total_monthly") is not None:
                        t["total_monthly_sum"] += sv["total_monthly"]
                        t["total_monthly_houses"] += 1
                    if sv.get("steering_monthly") is not None:
                        t["steering_monthly_sum"] += sv["steering_monthly"]
                        t["steering_monthly_houses"] += 1
                elif days >= 30:
                    est_s = _estimated_rate(sv, "steering_monthly_estimated", "steering_total")
                    if est_s is not None:
                        t["steering_monthly_estimated_sum"] += est_s
                        t["steering_monthly_estimated_houses"] += 1
                    est_t = _estimated_rate(sv, "total_monthly_estimated", "total_benefit_ex_support")
                    if solar_ok and est_t is not None:
                        t["total_monthly_estimated_sum"] += est_t
                        t["total_monthly_estimated_houses"] += 1
                elif sv.get("days") is not None:
                    t["collecting_houses"] += 1
    for t in savings_sum.values():
        for prefix in ("total_monthly", "steering_monthly", "total_monthly_estimated", "steering_monthly_estimated"):
            ssum, sn = t.pop(f"{prefix}_sum"), t.pop(f"{prefix}_houses")
            if sn:
                t[f"{prefix}_avg"] = round(ssum / sn)
                t[f"{prefix}_houses"] = sn
        if not t["collecting_houses"]:
            del t["collecting_houses"]
    week = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    label_of = {h: f"Hus {i}" for i, h in enumerate(sorted(latest, key=lambda x: since[x]), start=1)}
    dups = [{"a": label_of[a], "b": label_of[b], "parts": n} for a, b, n in _suspected_duplicates(latest, first)]
    shadow_houses = sum(1 for hh in houses if not hh["ping_only"] and hh["shadow"] is True)
    live_houses = sum(1 for hh in houses if not hh["ping_only"] and hh["shadow"] is False)
    unknown_mode_houses = sum(1 for hh in houses if not hh["ping_only"] and hh["shadow"] is None)
    return {
        "active": len(latest),
        "live_houses": live_houses,
        "shadow_houses": shadow_houses,
        "unknown_mode_houses": unknown_mode_houses,
        "trial_runs": len(trials),
        "suspected_duplicates": dups,
        "active_days": ACTIVE_DAYS,
        "total_known": sum(1 for h in known if _is_real_house(h)) - sum(len(v) for v in merged.values()),
        "new_last_7d": sum(1 for h, f in first.items() if _is_real_house(h) and f >= week)
                       - sum(1 for v in merged.values() for o in v if (first.get(o) or "") >= week),
        "merged_reinstalls": sum(len(v) for v in merged.values()),
        "current_versions": sum(1 for v in latest.values() if _current(v[0])),
        "error_groups": sorted(({"key": g["key"], "houses": len(g["houses"]), "versions": sorted(g["versions"]), "last": g["last"],
                                 "reports": g["reports"]} for g in egroups.values()), key=lambda x: (-x["houses"], -x["reports"])),
        "without_devices": sum(1 for _, d, p in latest.values() if not d and not p),
        "ping_only": sum(1 for _, _, p in latest.values() if p),
        "equipment": {cat: dict(sorted(v.items(), key=lambda kv: -kv[1])) for cat, v in sorted(equipment.items())},
        "versions": versions,
        "houses": houses,
        "savings": savings_sum,
    }


@app.get("/api/error-groups")
async def error_groups(request: Request, days: int = 14):
    """Felen grupperade per modul + feltyp, för skriptet som gör GitHub-issues av dem (ops/gh_error_issues.sh).
    Bara antal hus, versioner och tider - aldrig vilka hus. #227: senaste sanerade supportutdraget per grupp."""
    from datetime import timedelta
    if not _token_ok(request):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    since = (datetime.now(timezone.utc) - timedelta(days=max(1, min(days, 90)))).isoformat()
    groups = {}
    with _db() as c:
        for rec, house, version, module, et in c.execute(
                "SELECT received_at, house, version, module, error_type FROM errors WHERE received_at >= ? ORDER BY id", (since,)):
            if not _is_real_house(house) or et in ENV_ERROR_TYPES:
                continue
            g = groups.setdefault(f"{module}: {et}", {"module": module, "error_type": et, "houses": set(), "versions": set(),
                                                      "first": rec, "last": rec, "count": 0, "support": ""})
            g["houses"].add(house)
            g["versions"].add(version or "okänd")
            g["last"] = rec
            g["count"] += 1
        # Senaste supportutdraget per (module, error_type), utan hus-ID i svaret
        for module, et, support in c.execute(
                "SELECT module, error_type, support FROM error_support WHERE received_at >= ? ORDER BY id DESC",
                (since,)):
            key = f"{module}: {et}"
            if key in groups and not groups[key]["support"] and support:
                # Strip accidental house hashes if a client ever included them
                cleaned = "\n".join(
                    ln for ln in str(support).splitlines()
                    if not (len(ln.strip()) == 16 and all(ch in "0123456789abcdef" for ch in ln.strip()))
                )[-30000:]
                groups[key]["support"] = cleaned
    out = [{"key": k, "module": g["module"], "error_type": g["error_type"], "houses": len(g["houses"]),
            "versions": sorted(g["versions"]), "first": g["first"], "last": g["last"], "reports": g["count"],
            "support": g.get("support") or ""}
           for k, g in groups.items()]
    return {"groups": sorted(out, key=lambda x: (-x["houses"], x["key"]))}


BUNDLE_TTL_DAYS = 7
REQUEST_TTL_DAYS = 7
_REF_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"        # utan 0/O/1/I/L som går att blanda ihop


def _hex_id(value: str, length: int) -> bool:
    return len(value) == length and all(c in "0123456789abcdef" for c in value)


def _expire_log_requests(c, now: datetime) -> None:
    cutoff = (now - timedelta(days=REQUEST_TTL_DAYS)).isoformat()
    c.execute("UPDATE log_requests SET status = 'expired' WHERE status = 'pending' AND created_at < ?", (cutoff,))


def _new_ref(conn) -> str:
    import secrets
    for _ in range(20):
        ref = "EW-" + "".join(secrets.choice(_REF_ALPHABET) for _ in range(5))
        if not conn.execute("SELECT 1 FROM support_bundles WHERE ref = ?", (ref,)).fetchone():
            return ref
    raise RuntimeError("kunde inte skapa en unik referens")


@app.post("/api/log-request")
async def create_log_request(request: Request):
    """En administratör ber ett känt hus om den fullständiga loggen. Bara de åtta tecken som redan syns i utdragen.
    Träffar det flera hus, eller inget, skrivs ingenting."""
    admin = _admin_name(request)
    if ADMINS and admin is None:
        return JSONResponse({"error": "forbidden"}, status_code=403)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "ogiltig begäran"}, status_code=400)
    prefix = str(body.get("house") or "").strip().lower()
    if not _hex_id(prefix, 8):
        return JSONResponse({"error": "ange husets åtta tecken"}, status_code=400)
    now = datetime.now(timezone.utc)
    with _db() as c:
        _expire_log_requests(c, now)
        matches = [str(r[0]).lower() for r in c.execute(
            "SELECT house FROM known_houses WHERE lower(house) LIKE ?", (prefix + "%",))]
        if len(matches) != 1:
            c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)",
                      (now.isoformat(), admin or "(utan nyckel)", "log-request",
                       f"{prefix} {'flera hus' if len(matches) > 1 else 'okänt'}"[:200]))
            return JSONResponse({"error": "flera hus har samma början" if len(matches) > 1 else "okänt hus"},
                                status_code=409 if len(matches) > 1 else 404)
        house = matches[0]
        row = c.execute("SELECT id FROM log_requests WHERE house = ? AND status = 'pending' ORDER BY id DESC LIMIT 1", (house,)).fetchone()
        if row:
            return {"ok": True, "id": row[0], "already": True}
        cur = c.execute("INSERT INTO log_requests (created_at, house, admin, status, ref) VALUES (?, ?, ?, 'pending', '')",
                        (now.isoformat(), house, admin or "(utan nyckel)"))
        c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)",
                  (now.isoformat(), admin or "(utan nyckel)", "log-request", f"{prefix} begärd"[:200]))
        return {"ok": True, "id": cur.lastrowid, "already": False}


@app.get("/api/log-request")
async def poll_log_request(house: str = ""):
    """Huset frågar om någon bett om dess logg. Bara den egna hashen, och bara att en begäran finns. Ingen loggtext."""
    house = house.strip().lower()
    if not _hex_id(house, 16):
        return JSONResponse({"error": "ogiltigt hus"}, status_code=400)
    now = datetime.now(timezone.utc)
    with _db() as c:
        _expire_log_requests(c, now)
        row = c.execute(
            "SELECT id, created_at FROM log_requests WHERE house = ? AND status = 'pending' ORDER BY id DESC LIMIT 1",
            (house,)).fetchone()
    if not row:
        return {"id": None}
    return {"id": row[0], "created_at": row[1]}


@app.post("/api/log-request/answer")
async def answer_log_request(request: Request):
    """Huset avvisar sin egen begäran. Ingen logg lagras. Ett annat hus kan inte avvisa den."""
    try:
        body = await request.json()
        rid = int(body.get("id"))
    except Exception:
        return JSONResponse({"error": "ogiltig begäran"}, status_code=400)
    house = str(body.get("house") or "").strip().lower()
    if not _hex_id(house, 16) or str(body.get("decision") or "") != "deny":
        return JSONResponse({"error": "ogiltig begäran"}, status_code=400)
    now = datetime.now(timezone.utc)
    with _db() as c:
        row = c.execute("SELECT house, status FROM log_requests WHERE id = ?", (rid,)).fetchone()
        if not row or str(row[0]).lower() != house:
            return JSONResponse({"error": "finns inte"}, status_code=404)
        if row[1] == "denied":
            return {"ok": True, "status": "denied"}
        if row[1] != "pending":
            return JSONResponse({"error": "begäran är inte öppen"}, status_code=409)
        c.execute("UPDATE log_requests SET status = 'denied' WHERE id = ?", (rid,))
        c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)",
                  (now.isoformat(), "(huset)", "log-request", f"{house[:8]} avvisad"[:200]))
    return {"ok": True, "status": "denied"}


@app.post("/ingest/support-bundle")
async def ingest_support_bundle(request: Request):
    """Felsökningsinfo som användaren själv skickat (knappen Skicka felsökningsinfo), eller den fullständiga loggen när
    huset svarar på en begäran (request_id). Saneras igen här (skydd i två lager), sparas i 7 dagar och får en referens.
    Ingen annan än administratörerna kan läsa den. En begäran kan bara fyllas av samma hus, och bara en gång."""
    from datetime import timedelta
    body = await request.json()
    text = log_scrub.scrub(str(body.get("text") or "")[:400000])
    if not text.strip():
        return JSONResponse({"error": "tom logg"}, status_code=400)
    house = _str_field(body, "house", 64).lower()
    if not ingest_allowed("/ingest/support-bundle", house or "unknown",
                          datetime.now(timezone.utc).timestamp()):
        return JSONResponse({"error": "för många loggar, försök igen senare"}, status_code=429)
    rid = None
    if body.get("request_id") is not None:
        try:
            rid = int(body.get("request_id"))
        except (TypeError, ValueError):
            return JSONResponse({"error": "ogiltig begäran"}, status_code=400)
    now = datetime.now(timezone.utc)
    with _db() as c:
        if rid is not None:
            row = c.execute("SELECT house, status, ref FROM log_requests WHERE id = ?", (rid,)).fetchone()
            if not row or str(row[0]).lower() != house:
                return JSONResponse({"error": "finns inte"}, status_code=404)
            if row[1] == "fulfilled" and row[2]:
                return {"ok": True, "ref": row[2], "expires_days": BUNDLE_TTL_DAYS}
            if row[1] != "pending":
                return JSONResponse({"error": "begäran är inte öppen"}, status_code=409)
        c.execute("DELETE FROM support_bundles WHERE received_at < ?", ((now - timedelta(days=BUNDLE_TTL_DAYS)).isoformat(),))
        ref = _new_ref(c)
        c.execute("INSERT INTO support_bundles (ref, received_at, house, version, text) VALUES (?, ?, ?, ?, ?)",
                  (ref, now.isoformat(), house, _str_field(body, "version", 64), text))
        if rid is not None:
            c.execute("UPDATE log_requests SET status = 'fulfilled', ref = ? WHERE id = ?", (ref, rid))
            c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)",
                      (now.isoformat(), "(huset)", "log-request", f"{house[:8]} skickad {ref}"[:200]))
    return {"ok": True, "ref": ref, "expires_days": BUNDLE_TTL_DAYS}


@app.get("/api/bundle")
async def bundle(request: Request, ref: str = ""):
    """En skickad felsökningslogg via referensen, för administratörerna. Varje uppslag loggas med vem som tittade."""
    admin = _admin_name(request)
    if ADMINS and admin is None:
        return JSONResponse({"error": "forbidden"}, status_code=403)
    ref = ref.strip().upper()
    with _db() as c:
        row = c.execute("SELECT received_at, house, version, text FROM support_bundles WHERE ref = ?", (ref,)).fetchone()
        c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)",
                  (datetime.now(timezone.utc).isoformat(), admin or "(utan nyckel)", "bundle", f"{ref} ({'hittad' if row else 'saknas'})"[:200]))
    if not row:
        return JSONResponse({"error": "finns inte (eller har gått ut efter 7 dagar)"}, status_code=404)
    return {"ref": ref, "received_at": row[0], "house": (row[1] or "")[:8], "version": row[2], "text": row[3]}


@app.get("/api/support")
async def support(request: Request, module: str = "", error_type: str = "", days: int = 14, limit: int = 20):
    """Sanerade supportutdrag (#227) per felgrupp, för administratörerna. Bara med egen nyckel, och varje hämtning loggas.
    house = de första 8 tecknen av det hashade hus-ID:t, så att två administratörer kan prata om samma hus."""
    from datetime import timedelta
    admin = _admin_name(request)
    if ADMINS and admin is None:
        return JSONResponse({"error": "forbidden"}, status_code=403)
    since = (datetime.now(timezone.utc) - timedelta(days=max(1, min(days, 90)))).isoformat()
    q, args = "SELECT received_at, house, version, module, error_type, support FROM error_support WHERE received_at >= ?", [since]
    if module:
        q += " AND module = ?"; args.append(module)
    if error_type:
        q += " AND error_type = ?"; args.append(error_type)
    q += " ORDER BY id DESC LIMIT ?"; args.append(max(1, min(limit, 100)))
    with _db() as c:
        rows = c.execute(q, args).fetchall()
        c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)",
                  (datetime.now(timezone.utc).isoformat(), admin or "(utan nyckel)", "support",
                   f"{module}: {error_type} ({len(rows)} utdrag)"[:200]))
    return {"items": [{"received_at": r[0], "house": (r[1] or "")[:8], "version": r[2], "module": r[3], "error_type": r[4],
                       "support": r[5]} for r in rows]}


@app.get("/api/admin-access")
async def admin_access(request: Request, limit: int = 100):
    """Granskningsloggen: vem som hämtat vad och när."""
    if ADMINS and _admin_name(request) is None:
        return JSONResponse({"error": "forbidden"}, status_code=403)
    with _db() as c:
        rows = c.execute("SELECT at, admin, what, detail FROM admin_access ORDER BY id DESC LIMIT ?", (max(1, min(limit, 500)),)).fetchall()
    return {"items": [{"at": r[0], "admin": r[1], "what": r[2], "detail": r[3]} for r in rows]}


ADMIN_LOGS_HTML = """<!doctype html><html lang="sv"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>EnergyWizard: supportutdrag</title>
<style>body{font:15px system-ui;margin:16px;max-width:900px}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f4f4;padding:10px;border-radius:8px}
details{margin:10px 0}small{color:#666}input{padding:6px}</style></head><body>
<h1>Supportutdrag</h1>
<p><small>Sanerade felrader från installationerna. Varje hämtning loggas med ditt namn. Dela inte sidan eller nyckeln. Begär fullständig logg skickar ingen text härifrån: huset hämtar begäran själv.</small></p>
<form id="f"><input id="t" type="password" placeholder="Din nyckel" autocomplete="off" size="40"> <button>Visa</button></form>
<div id="out"></div>
<script>
const q = new URLSearchParams(location.search);
const out = document.getElementById("out"), tok = document.getElementById("t");
tok.value = sessionStorage.getItem("ewk") || "";
function askButton(house) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.textContent = "Begär fullständig logg";
  btn.style.margin = "6px 0";
  btn.onclick = async (ev) => {
    ev.preventDefault();
    const rr = await fetch("api/log-request", {method: "POST", headers: {"X-Stats-Token": tok.value, "Content-Type": "application/json"}, body: JSON.stringify({house: house})});
    const j = await rr.json().catch(() => ({}));
    btn.textContent = rr.ok ? (j.already ? "En begäran väntar redan" : "Begärd") : (j.error || ("Fel " + rr.status));
  };
  return btn;
}
async function go() {
  out.textContent = "Hämtar…";
  if (q.get("ref")) {
    const rr = await fetch("api/bundle?" + new URLSearchParams({ref: q.get("ref")}), {headers: {"X-Stats-Token": tok.value}});
    if (!rr.ok) { out.textContent = rr.status === 403 ? "Fel nyckel." : rr.status === 404 ? "Referensen finns inte (eller har gått ut efter 7 dagar)." : "Fel " + rr.status; return; }
    sessionStorage.setItem("ewk", tok.value);
    const b = await rr.json(); out.textContent = "";
    const h = document.createElement("p"); h.textContent = b.ref + " · " + b.received_at.slice(0, 16).replace("T", " ") + " UTC · hus " + b.house + " · " + b.version;
    const pre = document.createElement("pre"); pre.textContent = b.text; out.append(h, askButton(b.house), pre); return;
  }
  const u = "api/support?" + new URLSearchParams({module: q.get("module") || "", error_type: q.get("error_type") || ""});
  const r = await fetch(u, {headers: {"X-Stats-Token": tok.value}});
  if (!r.ok) { out.textContent = r.status === 403 ? "Fel nyckel." : "Fel " + r.status; return; }
  sessionStorage.setItem("ewk", tok.value);
  const d = await r.json(); out.textContent = "";
  if (!d.items.length) { out.textContent = "Inga utdrag för det här felet."; return; }
  for (const i of d.items) {
    const el = document.createElement("details"); el.open = out.children.length === 0;
    const sm = document.createElement("summary"); sm.textContent = i.received_at.slice(0, 16).replace("T", " ") + " UTC · hus " + i.house + " · " + i.version;
    const pre = document.createElement("pre"); pre.textContent = i.support;
    el.append(sm, pre, askButton(i.house)); out.append(el);
  }
}
document.getElementById("f").onsubmit = (e) => { e.preventDefault(); go(); };
if (tok.value) go();
</script></body></html>"""


@app.get("/admin/logs")
async def admin_logs_page():
    """Själva sidan innehåller ingen data. Den frågar /api/support med nyckeln du skriver in."""
    from fastapi.responses import HTMLResponse
    return HTMLResponse(ADMIN_LOGS_HTML)


@app.get("/admin")
async def admin_page():
    """Telemetrisidan (admin.html). Själva sidan innehåller ingen data: den frågar /api/stats med nyckeln du skriver in."""
    from fastapi.responses import HTMLResponse
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "admin.html"), encoding="utf-8") as f:
        return HTMLResponse(f.read(), headers={"Cache-Control": "no-store"})


@app.post("/admin/login")
async def admin_login(request: Request):
    """Samma användare och lösenord som i EnergyWizards webbgränssnitt. Bara ägaren och namnen i TELEMETRY_UI_USERS släpps in."""
    import time
    if _session_secret() is None:
        return JSONResponse({"error": "inloggning med konto är inte påslagen (ingen sessionshemlighet)"}, status_code=503)
    ip, now = _client_ip(request), time.time()
    fails = [t for t in _login_fails.get(ip, []) if now - t < 3600]
    if len(fails) >= LOGIN_FAILS_PER_HOUR:
        return JSONResponse({"error": "För många försök – vänta en stund"}, status_code=429)
    try:
        body = await request.json()
        user, password = str(body.get("user", "")).strip()[:100], str(body.get("password", ""))[:200]
    except Exception:
        return JSONResponse({"error": "ogiltig begäran"}, status_code=400)
    status, res = _dash_login(user, password, ip)
    if status == 200 and res and (res.get("role") == "owner" or str(res.get("user", "")).lower() in UI_USERS):
        who = str(res.get("user") or "owner")[:60]
        with _db() as c:
            c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)", (datetime.now(timezone.utc).isoformat(), who, "login", "telemetrisidan"))
        _login_fails.pop(ip, None)
        r = JSONResponse({"ok": True, "user": who})
        r.set_cookie(SESSION_COOKIE, make_session(who), max_age=SESSION_DAYS * 86400, httponly=True,
                     secure=request.headers.get("x-forwarded-proto", "").lower() == "https", samesite="strict", path=COOKIE_PATH)
        return r
    if status == 200:
        return JSONResponse({"error": "Det kontot har inte tillgång till telemetrin"}, status_code=403)
    if status == 401:
        _login_fails[ip] = fails + [now]
        return JSONResponse({"error": "Fel användarnamn eller lösenord"}, status_code=401)
    if status == 429:
        return JSONResponse({"error": "För många försök – vänta några minuter"}, status_code=429)
    return JSONResponse({"error": "Inloggningen är inte tillgänglig just nu"}, status_code=503)


@app.post("/admin/logout")
async def admin_logout():
    r = JSONResponse({"ok": True})
    r.delete_cookie(SESSION_COOKIE, path=COOKIE_PATH)
    return r


@app.get("/api/me")
async def me(request: Request):
    who = _admin_name(request) if ADMINS else (session_user(request) or "öppen")
    if who is None:
        return JSONResponse({"error": "forbidden"}, status_code=403)
    return {"user": who}


@app.get("/api/ping")
async def ping():
    return {"ok": True}


def _news_smtp_send(msg) -> None:
    """Skickar ett mejl från samlaren (veckobrevets bekräftelse). Kastar vid fel så att anropet kan svara ärligt."""
    if not SMTP_HOST:
        raise RuntimeError("SMTP saknas")
    msg["From"] = news.from_header(SMTP_FROM)             # "EnergyWizards skapare <adress>"
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as s:
        s.starttls()
        if SMTP_USER:
            s.login(SMTP_USER, SMTP_PASSWORD)
        s.send_message(msg)


news.register(app, _db, _news_smtp_send)
