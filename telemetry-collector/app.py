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
import latest_version  # noqa: E402  (senaste kända version per plattform, versionsavisering i apparna)
import news  # noqa: E402  (veckobrevet: anmälan, bekräftelse, avregistrering)  (samma sanering som motorn, smartbox/log_scrub.py)
# Fel i användarens miljö (full disk, databasen nere): inga felgrupper, inga ärenden, inte rött på Installationer.
# Samma lista som smartbox/env_errors.py (Emil 2026-11-13).
ENV_ERROR_TYPES = {"DiskFull", "PoolTimeout", "OperationalError", "TooManyConnections", "AdminShutdown",
                   "CannotConnectNow", "ConnectionTimeout", "InsufficientResources", "OutOfMemory",
                   "QueryCanceled", "LockNotAvailable", "DatabaseBackoff", "IdleInTransactionSessionTimeout"}
import hashlib
import hmac
import json
import logging
import os
import re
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
                 "/ingest/support-bundle": (30, 3600), "/ingest/ha-support": (30, 3600),
                 # Homey "Skicka logg": max 10/timme per hus och 20/timme per IP
                 # (IP:n hålls bara i minnet för taket, lagras/loggas aldrig).
                 "/ingest/homey-log": (10, 3600), "/ingest/homey-log-ip": (20, 3600)}


def _prune_support_bundles(c, now_dt) -> int:
    """Rensning: Homey-loggar efter 30 dagar, övriga supportloggar efter
    7 dagar. Körs vid varje ny logg och i retentionen (prune_old)."""
    cur = c.execute(
        "DELETE FROM support_bundles WHERE "
        "(COALESCE(source, '') = 'homey' AND received_at < ?) "
        "OR (COALESCE(source, '') != 'homey' AND received_at < ?)",
        ((now_dt - timedelta(days=30)).isoformat(),
         (now_dt - timedelta(days=7)).isoformat()))
    return cur.rowcount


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
        out["support_bundles"] = _prune_support_bundles(c, now_dt)
    except Exception:
        out["support_bundles"] = 0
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


def _send_alert_email(subject: str, body: str) -> bool:
    """Skicka ett larmmejl till Emil. True bara om SMTP verkligen tog emot det
    (annars ska avsändaren försöka igen, aldrig markera som skickat)."""
    if not (SMTP_HOST and ALERT_EMAIL_TO):
        return False
    try:
        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = SMTP_FROM
        msg["To"] = ALERT_EMAIL_TO
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as s:
            s.starttls()
            if SMTP_USER:
                s.login(SMTP_USER, SMTP_PASSWORD)
            s.send_message(msg)
        return True
    except Exception as e:
        print(f"❌ Kunde inte skicka larmmejl ({subject}): {e}")
        return False


def _send_new_install_email(house: str, version: str) -> bool:
    # Kvar för bakåtkompatibilitet; nyinstallationsmejlet skickas numera av
    # _new_install_tick efter en timme, med funnel/utrustning/loggnummer.
    return _send_alert_email(
        "🔆 Ny EnergyWizard-installation",
        f"Ny EnergyWizard-installation upptäckt.\n\n"
        f"Husidentifierare (hashad): {house}\nVersion: {version}\n"
        f"Tid: {datetime.now(timezone.utc).isoformat()}\n")


HA_NOTIFY_URL = os.environ.get("HA_NOTIFY_URL", "").strip().rstrip("/")
HA_NOTIFY_TOKEN = os.environ.get("HA_NOTIFY_TOKEN", "").strip()
HA_NOTIFY_SERVICE = os.environ.get("HA_NOTIFY_SERVICE", "notify/mobile_app_emils_telefon").strip().lstrip("/")


_LIVE_EQUIPMENT_SV = {
    "heatpump": "värmepump", "solar": "solceller", "spa": "spabad",
    "battery": "husbatteri", "car": "elbil", "charger": "laddbox",
    "meter": "elmätare", "electric_heat": "elvärme", "lamps": "lampor",
    "smartplug": "smarta uttag",
}
_LIVE_PRICE_SV = {
    "elprisetjustnu": "elprisetjustnu.se", "ha_nordpool": "Nord Pool via Home Assistant",
    "nordpool": "Nord Pool", "tibber": "Tibber",
}


def _live_notice_text(house: str, version: str, drivers: list[str]) -> tuple[str, str]:
    """Klarspråk till Emil när ett hus går skugga -> skarpt (2026-12-30).

    Telemetritaggarna (car:manual, soc_target:car_floor_50 …) översätts
    eller utelämnas — aldrig råa i notisen. Ort och elområde först, vad
    som styrs skarpt, sedan moln/pris i en rad. Hus-id och version bara
    som liten fotrad för felsökning. Samma text i push och mejl."""
    tags = {}
    equipment = []
    for raw in drivers or []:
        tag = str(raw).strip()
        if not tag or ":" not in tag:
            continue
        key, _, value = tag.partition(":")
        if key in _LIVE_EQUIPMENT_SV:
            brand = ""
            if "@" in value:
                brand = value.split("@", 1)[1].replace("#", " ").strip()
            label = _LIVE_EQUIPMENT_SV[key]
            if key == "car" and value.split("@")[0] == "manual":
                label = "elbil (manuellt angiven)"
            elif brand:
                label = f"{label} ({brand})"
            if label not in equipment:
                equipment.append(label)
        else:
            tags.setdefault(key, []).append(value)
    city = (tags.get("city") or [""])[0].strip()
    area = (tags.get("area") or [""])[0].strip()
    country = (tags.get("country") or [""])[0].strip()
    where = city or "Ett hushåll"
    if area:
        where += f" (elområde {area})"
    elif country and country != "SE":
        where += f" ({country})"
    title = f"⚡ {city or 'Hushåll'} slog på skarp styrning!"
    lines = [f"{where} gick precis från skuggläge till skarp styrning."]
    if equipment:
        lines.append("Styr skarpt: " + ", ".join(equipment) + ".")
    details = []
    if "connected" in (tags.get("planner") or []):
        details.append("molnplanering på")
    price = (tags.get("price") or [""])[0].strip()
    if price:
        details.append("elpris via " + _LIVE_PRICE_SV.get(price, price))
    for soc in tags.get("soc_target") or []:
        m = re.fullmatch(r"car_(?:floor_|open_)?(\d+)", soc)
        if m:
            details.append(f"bilens laddmål {m.group(1)} %")
            break
    if details:
        lines.append(", ".join(details).capitalize() + ".")
    lines.append(f"Hus {house[:8]} · version {version}")
    return title, "\n".join(lines)


def _notify_shadow_to_live(house: str, version: str, drivers: list[str]) -> None:
    """Meddela Emil direkt via mejl och valfri HA-pushnotis när ett hushåll växlar
    från Skuggläge (mode:shadow) till skarp styrning (#862)."""
    title, body_txt = _live_notice_text(house, version, drivers)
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
                    "message": body_txt,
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
    task2 = asyncio.create_task(_new_install_loop())
    try:
        yield
    finally:
        task.cancel()
        task2.cancel()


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
        # Dubbelidentiteter (veckokoll 2026-12-30 punkt 3): samma hus kan ha
        # fått ett andra installations-ID (ominstallation, tappad datamapp,
        # utvecklingskopia med version "unknown"). Alias är en mappning,
        # aldrig en radering: råa snapshot-/felrader behåller sitt gamla ID
        # och all räkning (hus, felgrupper, funnel, mejl/digest) slår upp
        # det kanoniska huset. Avlänkning (active=0) återställer allt.
        conn.execute("""CREATE TABLE IF NOT EXISTS house_aliases (
            alias_house TEXT PRIMARY KEY, canonical_house TEXT NOT NULL,
            reason TEXT, fingerprint TEXT, created_at TEXT,
            created_by TEXT, active INTEGER NOT NULL DEFAULT 1)""")
        # Misstänkta dubbletter som INTE är bevisat samma hus flaggas här
        # för Emil i stället för att slås ihop automatiskt.
        # Blockerade spökhus (veckokoll punkt 4): en gammal identitet som
        # fortfarande rapporterar automatisk telemetri (snapshot/fel) fast
        # den inte är ett riktigt hus längre. Blocken är en flagga, aldrig
        # en radering: råa rader behålls, ingest kastas (bara en räknare
        # ökas) och avblockning (active=0) återställer allt.
        conn.execute("""CREATE TABLE IF NOT EXISTS blocked_houses (
            house TEXT PRIMARY KEY, reason TEXT, created_at TEXT,
            created_by TEXT, active INTEGER NOT NULL DEFAULT 1,
            dropped INTEGER NOT NULL DEFAULT 0, last_dropped_at TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS duplicate_flags (
            house_a TEXT, house_b TEXT, parts INTEGER, rare_parts INTEGER,
            first_seen TEXT, last_seen TEXT, status TEXT DEFAULT 'open',
            PRIMARY KEY (house_a, house_b))""")
        # Nyinstallationsmejl (Emil 2026-12-19): mejlet väntar en timme så det
        # kan visa var användaren fastnat, och följs upp efter 1 och 7 dygn om
        # huset inte gått skarpt. En rad per hus+steg = aldrig dubbla mejl.
        _had_mail_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='new_install_mails'").fetchone()
        conn.execute("""CREATE TABLE IF NOT EXISTS new_install_mails (
            house TEXT, stage TEXT, claimed_at TEXT, sent_at TEXT,
            status TEXT, log_request_id INTEGER, ref TEXT,
            PRIMARY KEY (house, stage))""")
        if not _had_mail_table:
            # Befintliga hus ska inte få ett mejlregn vid driftsättningen:
            # allt som redan var äldre än en timme markeras som avklarat.
            _cut = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
            for _stage in ("h1", "d1", "d7"):
                conn.execute(
                    "INSERT OR IGNORE INTO new_install_mails (house, stage, claimed_at, sent_at, status) "
                    "SELECT house, ?, ?, ?, 'legacy' FROM known_houses WHERE first_seen < ?",
                    (_stage, _cut, _cut, _cut))
        # Installationsmejl sammanfattas (Emil 2026-12-27: "får mail hela
        # tiden"): förfallna h1/d1/d7 köas här och skickas som EN
        # sammanfattning per dygn i stället för ett mejl per hus.
        conn.execute("""CREATE TABLE IF NOT EXISTS new_install_digest (
            house TEXT, stage TEXT, status TEXT, stuck TEXT, place TEXT,
            help TEXT, queued_at TEXT, sent_at TEXT,
            PRIMARY KEY (house, stage))""")
        # Installationsfunnel + kommandokvitto (2026-12-17, smartbox/funnel.py):
        # senaste rapporten per hus (steg -> sekunder sedan mätstart, räknare per
        # kommandotyp/utfall). Bara namn ur fasta listor lagras, se _clean_funnel.
        conn.execute("""CREATE TABLE IF NOT EXISTS funnel_reports (
            house TEXT PRIMARY KEY, received_at TEXT, version TEXT, mode TEXT,
            steps TEXT, commands TEXT)""")
        # Senaste skanningens förslag (roll+antal, 2026-12-20): äldre
        # databaser får kolumnen här, nya skapas med den via ALTER nedan
        # (samma väg för båda, så ingen gren kan glömmas).
        _cols = {r[1] for r in conn.execute("PRAGMA table_info(funnel_reports)")}
        if "scan" not in _cols:
            conn.execute("ALTER TABLE funnel_reports ADD COLUMN scan TEXT")
        # Godkänn-telemetri (2026-12-24 punkt 5): approve_shown/clicked/
        # uncertain_shown + antal. Äldre klienter skickar inget fält och
        # äldre databaser får kolumnen här — bakåtkompatibelt båda vägar.
        if "approve" not in _cols:
            conn.execute("ALTER TABLE funnel_reports ADD COLUMN approve TEXT")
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
        # Supportåtkomst till Home Assistant i läsläge (2026-12-19): ägaren ger tidsbegränsad
        # åtkomst i appen, huset registrerar den här, och bara då kan en administratör begära
        # en ögonblicksbild (entiteter/värden). HA-token lämnar aldrig huset och lagras aldrig här.
        conn.execute("""CREATE TABLE IF NOT EXISTS ha_support_grants (
            house TEXT PRIMARY KEY, until TEXT, updated_at TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS ha_support_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, house TEXT,
            admin TEXT, status TEXT, ref TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS ha_support_snapshots (
            ref TEXT PRIMARY KEY, received_at TEXT, house TEXT, version TEXT, text TEXT)""")
        # Variant A (2026-12-19): supportkort under felvarningen skapar ett ärende
        # med supportkod; ärendet mailas till supporten. Koden gäller som åtkomsten.
        conn.execute("""CREATE TABLE IF NOT EXISTS ha_support_cases (
            ref TEXT PRIMARY KEY, created_at TEXT, house TEXT, version TEXT,
            until TEXT, description TEXT, mail_sent INTEGER)""")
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
        try:
            # Homey-loggar (source='homey') lagras 30 dagar, övriga
            # supportloggar 7 — källan måste synas för rensningen.
            cols = {r[1] for r in conn.execute("PRAGMA table_info(support_bundles)").fetchall()}
            if "source" not in cols:
                conn.execute("ALTER TABLE support_bundles ADD COLUMN source TEXT DEFAULT ''")
            # Felrapport (2026-12-21): frivilligt meddelande + kontakt
            # + automatiskt felkontext, samma fält från WD/app/Homey.
            for col in ("message", "contact", "context"):
                if col not in cols:
                    conn.execute(f"ALTER TABLE support_bundles ADD COLUMN {col} TEXT DEFAULT ''")
        except Exception:
            pass
        conn.execute("CREATE INDEX IF NOT EXISTS idx_errors_house_time ON errors (house, received_at)")
        # #986: anonym felrapportering. Eget slumpat id (inte telemetrins hus-id), nyckel för signaturen
        # (sparas vid första rapporten), och rapporterna själva. Ingen IP, inga namn. Rensas efter 90 dagar.
        conn.execute("""CREATE TABLE IF NOT EXISTS gl_ids (
            id TEXT PRIMARY KEY, key TEXT, first_seen TEXT, last_seen TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS gl_reports (
            n INTEGER PRIMARY KEY AUTOINCREMENT, received_at TEXT, id TEXT, version TEXT,
            price_area TEXT, equipment TEXT, findings TEXT)""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_gl_reports ON gl_reports (id, received_at)")
        try:                                                # 2026-12-01: besparingen per hus (dygnsrapporten)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(driver_snapshots)").fetchall()}
            if "savings" not in cols:
                conn.execute("ALTER TABLE driver_snapshots ADD COLUMN savings TEXT")
            # 2026-12-23 veckokoll punkt 1+3: rimlighetsflaggor (roll +
            # flagga ur fasta listor) som JSON. Äldre hus utan fältet
            # lagrar NULL och läses som inga flaggor — aldrig krasch.
            if "sanity" not in cols:
                conn.execute("ALTER TABLE driver_snapshots ADD COLUMN sanity TEXT")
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
                        "unreasonable", "forecast_as_meter", "default_unconfirmed",
                        "price_as_meter"}

# Skarp-grindens paus (smartbox/sharp_gate.py): bara styrning + kod ur
# fasta listor lagras, allt annat efter prefixet tappas.
_SHARP_GATE_CONTROLS = {"heat", "battery", "ev", "spa"}
_SHARP_GATE_CODES = {"meter_missing", "meter_dead", "meter_frozen",
                     "meter_wrong", "indoor_dead", "indoor_frozen",
                     "indoor_wrong"}


def _clean_entity_health_tag(tag: str) -> str | None:
    if tag.startswith("sharpgate:"):
        parts = tag.split(":")
        if len(parts) == 3 and parts[1] in _SHARP_GATE_CONTROLS \
                and parts[2] in _SHARP_GATE_CODES:
            return tag
        return None
    if not tag.startswith("entityhealth:"):
        return tag
    parts = tag.split(":")
    if len(parts) == 3 and parts[1] in _ENTITY_HEALTH_TYPES \
            and parts[2] in _ENTITY_HEALTH_CODES:
        return tag
    return None


# SOC-mål + ready-by-typ + nästa-steg (veckokoll 2026-12-30 punkt 6+7):
# bara målprocent/tid-typ ur fasta former lagras. En tagg med klockslag,
# namn, entitets-id eller fri text efter prefixet tappas helt, som
# entitetshälsan. Samma former som smartbox/soc_targets.py.
import re as _re
_SOC_TARGET_RE = _re.compile(
    r"^soc_target:(car|car_open|car_floor|battery_max|battery_balance)_"
    r"(\d{1,3})$|^soc_target:battery_(\d{1,3})_(explicit|default)$")
_READY_BY_TAGS = {"ready_by:car_schedule", "ready_by:car_user",
                  "ready_by:car_guess", "ready_by:car_entity",
                  "ready_by:car_none"}


def _clean_soc_tag(tag: str) -> str | None:
    if tag.startswith("soc_target:"):
        m = _SOC_TARGET_RE.match(tag)
        if not m:
            return None
        pct = int(m.group(2) or m.group(3))
        return tag if 0 <= pct <= 100 else None
    if tag.startswith("ready_by:"):
        return tag if tag in _READY_BY_TAGS else None
    if tag.startswith("planner:next_step"):
        return tag if tag == "planner:next_step_shown" else None
    return tag


# Rimlighetsflaggor för veckokollen (2026-12-23, smartbox/sanity_flags.py):
# bara roll + flagga ur de fasta listorna lagras. Entitets-ID, namn eller
# värden i fältet kastas alltid. Äldre hus utan fältet = inga flaggor.
SANITY_ROLE_FLAGS = {
    "indoor": ("suspect_room",),
    "car": ("soc_always_100", "soc_always_target"),
    "price": ("extra_unconfirmed",),
    "control": ("sharp_no_first_command_24h",),
}
SANITY_LABELS = {
    "suspect_room": "Innegivare i källare/tvättstuga (namnheuristik)",
    "soc_always_100": "Bil-SOC alltid 100 %",
    "soc_always_target": "Bil-SOC alltid exakt målladdning",
    "extra_unconfirmed": "Pristillägg obekräftat/kopierat",
    "sharp_no_first_command_24h": "Skarp utan första lyckade kommando på 24 h",
}


def _clean_sanity(v) -> list[dict]:
    if not isinstance(v, list):
        return []
    out, seen = [], set()
    for row in v[:16]:
        if not isinstance(row, dict):
            continue
        role, flag = row.get("role"), row.get("flag")
        if flag in SANITY_ROLE_FLAGS.get(role, ()) and (role, flag) not in seen:
            seen.add((role, flag))
            out.append({"role": role, "flag": flag})
    return out


def _sanity_json(v) -> str | None:
    cleaned = _clean_sanity(v)
    return json.dumps(cleaned) if cleaned else None


def _parse_sanity(raw) -> list[dict]:
    """Lagrad sanity-JSON -> flaggor. NULL/trasig/gammal = inga flaggor."""
    if not raw:
        return []
    try:
        return _clean_sanity(json.loads(raw))
    except (ValueError, TypeError):
        return []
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
FUNNEL_OUTCOMES = ("confirmed", "unverified", "rejected", "timeout", "skipped_offline")
# Skanningsförslag (2026-12-20): roll+antal ur fast lista, samma som
# smartbox/funnel.py. Entitets-ID/namn/värden kastas alltid.
FUNNEL_SCAN_ROLES = ("heat_pump", "solar", "battery", "charger", "car",
                     "meter", "spa", "radiator", "device")
FUNNEL_SCAN_LABELS = {"heat_pump": "värmepump", "solar": "solceller",
                      "battery": "husbatteri", "charger": "laddbox",
                      "car": "elbil", "meter": "elmätare", "spa": "spa",
                      "radiator": "element/luft-luft", "device": "annan enhet"}


def _clean_scan(v) -> dict | None:
    """Senaste skanningens förslag: {"roles": {roll: antal}, "total": n}.
    None = ingen skanning rapporterad (äldre version); tomma roller med
    total 0 = skanningen föreslog ingenting. Skillnaden är hela poängen."""
    if not isinstance(v, dict) or not isinstance(v.get("roles"), dict):
        return None
    roles = {}
    for role in FUNNEL_SCAN_ROLES:
        n = v["roles"].get(role)
        if isinstance(n, (int, float)) and not isinstance(n, bool) and n > 0:
            roles[role] = min(99, int(n))
    unknown = {}
    if isinstance(v.get("unknown"), dict):
        for role in FUNNEL_SCAN_ROLES:
            n = v["unknown"].get(role)
            if isinstance(n, (int, float)) and not isinstance(n, bool) and n > 0:
                unknown[role] = min(99, int(n))
    return {"roles": roles, "total": sum(roles.values()), "unknown": unknown,
            "complete": v.get("complete") is not False}


def _scan_text(scan) -> str:
    if not isinstance(scan, dict):
        return "Senaste skanning: ingen skanning rapporterad ännu (äldre version eller ej körd)."
    roles = scan.get("roles") or {}
    if not roles:
        if scan.get("complete") is False:
            return ("Senaste skanning föreslog: ingenting (0 förslag), men "
                    "sökningen nådde inte allt — Home Assistant svarade "
                    "kanske inte, så det bevisar inte att inget finns.")
        return "Senaste skanning föreslog: ingenting (0 förslag) — troligen hittades inget styrbart att godkänna."
    parts = [f"{FUNNEL_SCAN_LABELS[r]}×{roles[r]}" for r in FUNNEL_SCAN_ROLES if r in roles]
    text = "Senaste skanning föreslog: " + ", ".join(parts) + "."
    if scan.get("complete") is False:
        text += " Sökningen nådde inte allt, så mer kan finnas."
    return text


def _clean_funnel(v) -> tuple[dict, dict, str, dict | None, dict | None] | None:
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
    return steps, commands, mode, _clean_scan(v.get("scan")), _clean_approve(v.get("approve"))


def _clean_approve(v) -> dict | None:
    """Godkänn-räknare: bara de fem fasta heltalsfälten, allt annat
    (namn, entiteter, fri text) kastas. None = äldre klient utan fält."""
    if not isinstance(v, dict):
        return None
    out = {}
    for k in ("approve_shown", "approve_clicked", "uncertain_shown",
              "recommended", "uncertain"):
        n = v.get(k)
        out[k] = (min(int(n), 100000) if isinstance(n, (int, float))
                  and not isinstance(n, bool) and n >= 0 else 0)
    return out


def _store_funnel(c, house: str, version: str, raw) -> None:
    """Senaste rapporten per hus vinner, men stegtider/räknare slås ihop
    (minsta tid, största räknare) så en ominstallation med samma id eller en
    äldre rapport som kommer sent aldrig raderar mätning."""
    cleaned = _clean_funnel(raw)
    if not cleaned or not house:
        return
    steps, commands, mode, scan, approve = cleaned
    prev = c.execute("SELECT steps, commands, scan, approve FROM funnel_reports WHERE house = ?", (house,)).fetchone()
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
    if scan is None and prev and prev[2]:
        # Äldre klient utan skanningsrapport får inte radera känd skanning.
        try:
            scan = _clean_scan(json.loads(prev[2]))
        except ValueError:
            scan = None
    if prev and prev[3]:
        # Räknare slås ihop största-vinner; äldre klient utan approve-
        # fält raderar aldrig kända räknare (bakåtkompatibelt).
        try:
            old_appr = _clean_approve(json.loads(prev[3]))
        except ValueError:
            old_appr = None
        if old_appr:
            if approve is None:
                approve = old_appr
            else:
                for k in ("approve_shown", "approve_clicked", "uncertain_shown"):
                    approve[k] = max(approve[k], old_appr[k])
    c.execute(
        "INSERT INTO funnel_reports (house, received_at, version, mode, steps, commands, scan, approve) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(house) DO UPDATE SET received_at = excluded.received_at, version = excluded.version, "
        "mode = excluded.mode, steps = excluded.steps, commands = excluded.commands, scan = excluded.scan, approve = excluded.approve",
        (house, datetime.now(timezone.utc).isoformat(), version, mode,
         json.dumps(steps), json.dumps(commands),
         json.dumps(scan) if scan is not None else None,
         json.dumps(approve) if approve is not None else None))



# ---- Nyinstallationsmejl som hjälper fastnade användare (Emil 2026-12-19) ----
# Syftet är inte att räkna installationer utan att få folk igång: mejlet
# väntar en timme, visar land/ort, vald utrustning, funnelsteg med tider,
# fel och exakt var det stoppar — och begär loggen automatiskt vid strul
# (huset svarar självt, eller ägaren godkänner om hen ställt in det kravet).
# Följs upp efter 1 dygn och 7 dygn om huset ännu inte styr skarpt, så ingen
# blir kvar i skuggläge för alltid utan att någon märker det.
NEW_INSTALL_STAGES = (("h1", timedelta(hours=1)), ("d1", timedelta(days=1)),
                      ("d7", timedelta(days=7)))
NEW_INSTALL_LOG_WAIT = timedelta(minutes=30)
# Sammanfattning i stället för mejl per hus (Emil 2026-12-27). En push/mejl
# per dygn efter klockan nedan (Europe/Stockholm), som molnkund-digesten.
# EW_INSTALL_MAIL_DIGEST=0 återgår till ett mejl per hus direkt.
INSTALL_MAIL_DIGEST = os.environ.get("EW_INSTALL_MAIL_DIGEST", "1") != "0"
INSTALL_MAIL_DIGEST_HOUR = int(
    os.environ.get("EW_INSTALL_MAIL_DIGEST_HOUR", "9") or 9)
_STAGE_LABEL = {"h1": "efter 1 timme", "d1": "uppföljning efter 1 dygn",
                "d7": "uppföljning efter 7 dygn"}


def _parse_ts(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _sv_time(d) -> str:
    if not d:
        return "okänd tid"
    try:
        from zoneinfo import ZoneInfo
        return d.astimezone(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return d.strftime("%Y-%m-%d %H:%M UTC")


def _age_text(delta: timedelta) -> str:
    mins = max(0, int(delta.total_seconds() // 60))
    if mins < 120:
        return f"{mins} min"
    if mins < 60 * 48:
        return f"{mins // 60} h {mins % 60:02d} min"
    return f"{mins // 1440} dygn {(mins % 1440) // 60} h"


# Styrbar utrustning i drivrutinstaggarna. Solceller (solar:) mäts bara och
# räknas inte: ett hus med enbart sol har inget att styra skarpt.
CONTROLLABLE_TAG_PREFIXES = ("heatpump:", "battery:", "charger:", "car:",
                             "spa:", "electric_heat:", "lamps:", "smartplug:")


def _effective_mode(tags, mode, cmd_ok=0):
    """Läget som får visas/räknas: sharp kräver styrbar utrustning i
    taggarna (eller bekräftade kommandon som bevis). Äldre klienter före
    #1143 rapporterade mode:sharp helt utan utrustning (Hoevelaken
    4115abf3 m.fl.) — samlaren normaliserar i stället för att upprepa
    lögnen i mejl, flottvy och statistik."""
    if mode == "sharp" and not cmd_ok and not any(
            t.startswith(CONTROLLABLE_TAG_PREFIXES) for t in tags):
        return "shadow"
    return mode


def _house_facts(c, house: str, first_seen) -> dict:
    """Allt mejlet behöver, ur det samlaren redan har. Inga nya data samlas in."""
    snap = c.execute(
        "SELECT received_at, version, drivers FROM driver_snapshots "
        "WHERE house = ? AND drivers != ? ORDER BY id DESC LIMIT 1",
        (house, PING_MARK)).fetchone()
    ping = c.execute(
        "SELECT received_at, version FROM driver_snapshots WHERE house = ? "
        "ORDER BY id DESC LIMIT 1", (house,)).fetchone()
    funnel = c.execute(
        "SELECT received_at, version, mode, steps, commands, scan FROM funnel_reports WHERE house = ?",
        (house,)).fetchone()
    steps, commands, mode, scan = {}, {}, "", None
    if funnel:
        try:
            steps = json.loads(funnel[3] or "{}")
            commands = json.loads(funnel[4] or "{}")
            scan = _clean_scan(json.loads(funnel[5])) if funnel[5] else None
        except ValueError:
            steps, commands, scan = {}, {}, None
        mode = funnel[2] or ""
    tags = [t.strip() for t in str(snap[2]).split(",") if t.strip()] if snap else []
    if not mode:
        mode = "shadow" if "mode:shadow" in tags else ("sharp" if "mode:sharp" in tags else "")
    # Äldre klienter (före #1143) rapporterade mode:sharp utan någon
    # utrustning alls (Hoevelaken 4115abf3 m.fl.). Samlaren normaliserar:
    # utan styrbar utrustning i taggarna styrs ingenting, läget är shadow
    # oavsett vad klienten påstår. Bekräftade kommandon är bevis på
    # utrustning även om taggarna saknas.
    _cmd_ok = sum(int(r.get("confirmed", 0)) for r in commands.values()
                  if isinstance(r, dict))
    mode = _effective_mode(tags, mode, _cmd_ok)
    errors = c.execute(
        "SELECT module, error_type, COUNT(*) FROM errors WHERE house = ? AND received_at >= ? "
        "GROUP BY module, error_type ORDER BY COUNT(*) DESC LIMIT 8",
        (house, (first_seen or datetime.min.replace(tzinfo=timezone.utc)).isoformat())).fetchall()
    return {
        "house": house, "first_seen": first_seen,
        "version": (snap[1] if snap else (ping[1] if ping else "")) or "",
        "last_seen": _parse_ts(snap[0]) if snap else (_parse_ts(ping[0]) if ping else None),
        "ping_only": snap is None,
        "tags": tags, "steps": steps, "commands": commands, "mode": mode,
        "scan": scan,
        "errors": [(m, t, n) for m, t, n in errors],
        "error_total": sum(n for _m, _t, n in errors),
    }


# Homey-appen rapporterar inte funnelrapporten ovan utan taggar i
# drivrutinslistan (lib/telemetry.js i energywizard-homey): platform:homey,
# mode:shadow, funnel:<installed|device_added|approved|shadow> (längst nådda
# steget), found:<roll>_<antal>, approved:<roll>_<antal> och error:<kod>.
# Samma fasta listor som appen; allt annat kastas. Utan tolkningen såg
# mejlet ett Homey-hus som godkänt utrustning i skuggläge som "utrustning
# ej sparad" med alla steg ej nådda (hus 557c5efc, 2026-12-20).
HOMEY_FUNNEL_STEPS = ("installed", "device_added", "approved", "shadow")
HOMEY_STEP_LABELS = {"installed": "Installerad", "device_added": "Enhet tillagd",
                     "approved": "Utrustning godkänd", "shadow": "Skuggläge"}
HOMEY_ROLE_LABELS = {"heatpump": "värmepump", "heating": "värme",
                     "evcharger": "laddbox", "ev": "elbil",
                     "homebattery": "husbatteri", "solar": "solceller",
                     "meter": "elmätare", "spa": "spa",
                     "socketload": "uttag/last"}
HOMEY_ERROR_CODES = ("discovery_failed", "approve_failed", "state_failed")


def _homey_facts(tags: list) -> dict | None:
    """Homey-taggarna tolkade, eller None om huset inte är ett Homey-hus."""
    if "platform:homey" not in tags:
        return None
    funnel = ""
    found, approved, errors = {}, {}, []
    for t in tags:
        if t.startswith("funnel:") and t[7:] in HOMEY_FUNNEL_STEPS:
            if not funnel or HOMEY_FUNNEL_STEPS.index(t[7:]) > HOMEY_FUNNEL_STEPS.index(funnel):
                funnel = t[7:]
        elif t.startswith(("found:", "approved:")):
            prefix, _, rest = t.partition(":")
            role, _, count = rest.rpartition("_")
            if role in HOMEY_ROLE_LABELS and count.isdigit() and int(count) > 0:
                target = found if prefix == "found" else approved
                target[role] = max(target.get(role, 0), min(999, int(count)))
        elif t.startswith("error:") and t[6:] in HOMEY_ERROR_CODES:
            if t[6:] not in errors:
                errors.append(t[6:])
    # Nyare Homey-app rapporterar verkligt läge i taggarna: mode:active +
    # sharp:<antal> + auto:sharp när styrningen slagits på, och
    # countdown:opt_out när användaren valt att stanna i skuggläge.
    # funnel:shadow är bara längst nådda onboardingsteg och får aldrig
    # läsas som nuvarande läge (2026-12-29: fyra skarpa Homey-hus
    # rapporterades som skuggläge i digesten).
    sharp_count = 0
    for t in tags:
        if t.startswith("sharp:") and t[6:].isdigit():
            sharp_count = max(sharp_count, int(t[6:]))
    # mode:active ensam är inte skarpt (0c43f863 2026-12-30: bara
    # solceller godkända, sharp:0, auto:approved — planeraren aktiv
    # men inget att styra; digesten sa "igång skarpt (0 enheter)").
    # Skarpt bevisas av sharp:<antal> eller auto:sharp; i flottan
    # följs de alltid åt.
    return {"funnel": funnel, "found": found, "approved": approved,
            "found_total": sum(found.values()),
            "approved_total": sum(approved.values()), "errors": errors,
            "active": sharp_count > 0 or "auto:sharp" in tags,
            "sharp_count": sharp_count,
            "opt_out": "countdown:opt_out" in tags}


def _homey_roles_text(roles: dict) -> str:
    return ", ".join(f"{HOMEY_ROLE_LABELS[r]}×{roles[r]}"
                     for r in HOMEY_ROLE_LABELS if r in roles)


def _missing_exact(tags: list, steps: dict) -> list:
    """Exakt vad som saknas, ur taggarna huset redan skickar (samma lista
    som onboarding-kortet i appen: utrustning/mätare/säkring/innetemp).
    Mätare räknas via tagg ELLER funnelsteget — äldre klienter med Pulse
    via drivrutin skickade ingen mätartagg fast mätaren fanns."""
    missing = []
    controllable = any(t.startswith(CONTROLLABLE_TAG_PREFIXES) for t in tags)
    if not controllable:
        missing.append("utrustning att styra")
    if not any(t.startswith("meter:") for t in tags) \
            and "meter_selected" not in steps:
        missing.append("elmätare")
    if "entityhealth:sakring:default_unconfirmed" in tags:
        missing.append("vald huvudsäkring")
    has_heat = any(t.startswith(("heatpump:", "electric_heat:")) for t in tags)
    indoor = [t for t in tags if t.startswith("indoor:")]
    if (has_heat or not controllable) and (not indoor or indoor == ["indoor:none"]):
        missing.append("innetemperaturgivare")
    return missing

def _assess_new_install(f: dict, now: datetime, stage: str | None = None) -> dict:
    """Var stoppar det, och vad hjälper? Ren funktion, testbar utan databas.

    stage är mejlsteget (h1/d1/d7). Vid h1 räknas entitetshälsa ensam
    aldrig som strul (se trouble nedan); utan stage gäller den stränga
    bedömningen, så direkta anrop/tester inte tystar ett verkligt fel."""
    steps, tags = f["steps"], f["tags"]
    homey = _homey_facts(tags)
    health = [t for t in tags if t.startswith("entityhealth:")]
    cmd_bad = sum(int(r.get(o, 0)) for r in f["commands"].values()
                  for o in ("rejected", "timeout"))
    cmd_ok = sum(int(r.get("confirmed", 0)) for r in f["commands"].values())
    # Tre skilda milstolpar, aldrig ihopblandade (Skurup 0c0d2b22
    # 2026-12-27: utrustning+mätare sparade 09:12 och mode:sharp, men
    # mejlet sa "verifiering ej godkänd (ännu inte skarpt)" — huset VAR
    # skarpt, bara overifierat och utan bekräftat kommando):
    #   sharp    = styrningen är på nu (skuggläge av + styrbar utrustning,
    #              eller bekräftade kommandon som bevis)
    #   verified = verifieringskvitto finns (verification_approved eller
    #              sharp-steget, som äldre klienter satte först med kvittot)
    # mode:sharp utan utrustning är fortfarande ingen styrning (hus
    # 193c63d1, 2026-12-19): _house_facts normaliserar det till shadow
    # och has_equipment_tags grindar här också.
    has_equipment_tags = any(t.startswith(CONTROLLABLE_TAG_PREFIXES)
                             for t in tags)
    verified = "verification_approved" in steps or "sharp" in steps
    sharp = bool((has_equipment_tags and f["mode"] == "sharp")
                 or (cmd_ok > 0 and f["mode"] != "shadow"))
    silent_h = ((now - f["last_seen"]).total_seconds() / 3600) if f["last_seen"] else None
    # Inklistringstexten till användaren skrivs i du-form, separat från den
    # interna hjälpen till Emil (help_sv/help_en) — den interna texten är
    # instruktioner i tredje person och går inte att skicka som den är.
    paste_sv = paste_en = ""
    # Nästa saknade steg i ordning = där användaren står just nu.
    if f["ping_only"]:
        stuck, help_sv, help_en = (
            "bara livstecken (telemetrin av eller gammal version)",
            "Vi kan inte se utrustning eller fel. Be användaren uppdatera och "
            "skicka loggen med knappen i appen om hen vill ha hjälp.",
            "We cannot see equipment or errors. Ask the user to update and "
            "send the log with the button in the app if they want help.")
        paste_sv = ("jag ser att din installation bara skickar livstecken. "
                    "Uppdatera EnergyWizard och skicka gärna loggen med knappen "
                    "i appen, så hjälper jag dig vidare.")
        paste_en = ("I can see your install only sends a heartbeat. Please "
                    "update EnergyWizard and send the log with the button in "
                    "the app, and I will help you onward.")
    elif homey is not None:
        # Homey: godkänd utrustning + skuggläge är igång som avsett, inte
        # fastnat. Homey styr ingenting skarpt ännu, så det finns inget
        # verifieringssteg att jaga — bara fel eller uteblivet godkännande
        # är strul. Loggen begärs aldrig automatiskt: Homey-appen svarar
        # inte på loggbegäran, användaren trycker "Kopiera logg" själv.
        approved_text = _homey_roles_text(homey["approved"])
        found_text = _homey_roles_text(homey["found"])
        if homey.get("active") and silent_h is not None and silent_h > 36:
            stuck, help_sv, help_en = (
                "tyst (Homey) — var skarpt",
                f"Homey-hus styrde skarpt ({homey['sharp_count']} enheter) "
                f"men har inte hörts på {silent_h / 24:.0f} dygn. Appen/"
                "Homey kan vara avstängd eller avinstallerad.",
                f"Homey home controlled sharp but has been silent for "
                f"{silent_h / 24:.0f} days.")
            paste_sv = ("jag ser att din Homey-installation inte hört av "
                        "sig på ett tag. Kör appen fortfarande?")
            paste_en = ("I can see your Homey install has not reported "
                        "for a while. Is the app still running?")
        elif homey.get("active"):
            stuck, help_sv, help_en = (
                "igång skarpt (Homey)",
                f"Homey-hus styr skarpt ({homey['sharp_count']} enheter, "
                f"godkänd utrustning: {approved_text}). Inget att göra. 🎉",
                f"Homey home controls sharp ({homey['sharp_count']} "
                "devices). Nothing to do. 🎉")
            paste_sv = ("din Homey-installation är igång skarpt. 🎉 "
                        "Hör av dig om något strular.")
            paste_en = ("your Homey install is up and running sharp. 🎉 "
                        "Let me know if anything misbehaves.")
        elif homey.get("opt_out") and homey["approved_total"] > 0 \
                and not homey["errors"]:
            _silent_note = (f" — tyst sedan {silent_h / 24:.0f} dygn"
                            if silent_h is not None and silent_h > 36
                            else "")
            stuck, help_sv, help_en = (
                "i skuggläge med flit (Homey, opt-out)" + _silent_note,
                "Användaren har valt att stanna i skuggläge "
                "(countdown:opt_out). Det är ett val, inte ett fastnat "
                "hus — följ inte upp som strul."
                + (" Huset har dessutom tystnat; det ändrar inte valet, "
                   "men appen/Homey kan vara avstängd."
                   if _silent_note else ""),
                "The user chose to stay in shadow mode (opt-out). "
                "That is a choice, not a stuck home."
                + (" The home has also gone silent; that does not "
                   "change the choice." if _silent_note else ""))
            paste_sv = ("din Homey-installation kör i skuggläge som du "
                        "valt. Säg till om du vill slå på skarp styrning.")
            paste_en = ("your Homey install runs in shadow mode as you "
                        "chose. Let me know if you want sharp control.")
        elif homey["approved_total"] > 0 and not homey["errors"] \
                and not any(r in homey["approved"] for r in
                            ("heatpump", "heating", "evcharger", "ev",
                             "homebattery", "spa", "socketload")) \
                and not (silent_h is not None and silent_h > 36):
            stuck, help_sv, help_en = (
                "igång, men inget att styra (Homey)",
                f"Homey-hus med godkänd utrustning ({approved_text}), "
                "men inget styrbart — bara mätning. Skarpt antal är 0 "
                "av naturliga skäl; ingen åtgärd om hen inte skaffar "
                "värme, batteri eller laddbox.",
                f"Homey home with approved equipment ({approved_text}) "
                "but nothing controllable — measurement only.")
            paste_sv = ("jag ser att din Homey-installation är igång, "
                        "men att den bara mäter än så länge. Skaffar du "
                        "värme, batteri eller laddbox kan den börja styra.")
            paste_en = ("I can see your Homey install is running, but "
                        "only measuring so far. With heating, a battery "
                        "or a charger it can start controlling.")
        elif homey["approved_total"] > 0 and not homey["errors"] \
                and silent_h is not None and silent_h > 36:
            stuck, help_sv, help_en = (
                "tyst (Homey)",
                f"Homey-hus med godkänd utrustning ({approved_text}) har "
                f"inte hörts på {silent_h / 24:.0f} dygn. Det är en "
                "tystnad, inte ett avsett skuggläge — appen/Homey kan "
                "vara avstängd eller avinstallerad.",
                f"Homey home with approved equipment has been silent "
                f"for {silent_h / 24:.0f} days.")
            paste_sv = ("jag ser att din Homey-installation inte hört av "
                        "sig på ett tag. Kör appen fortfarande?")
            paste_en = ("I can see your Homey install has not reported "
                        "for a while. Is the app still running?")
        elif homey["approved_total"] > 0 and not homey["errors"]:
            stuck, help_sv, help_en = (
                "i skuggläge (Homey)",
                f"Homey-hus: utrustning godkänd ({approved_text}) och "
                "skuggläge som avsett. Ingen åtgärd; uppföljning sker som "
                "vanligt om huset tystnar.",
                f"Homey home: equipment approved ({approved_text}) and "
                "shadow mode as intended. No action needed.")
            paste_sv = ("jag ser att din Homey-installation är igång i "
                        "skuggläge med godkänd utrustning. Kolla beslutet i "
                        "klarspråk i appen — det är så det ska se ut i "
                        "testversionen. Hör av dig om något ser fel ut.")
            paste_en = ("I can see your Homey install is running in shadow "
                        "mode with approved equipment. Check the plain-"
                        "language decision in the app — that is how the "
                        "test version should look. Let me know if anything "
                        "looks wrong.")
        elif homey["approved_total"] > 0:
            stuck, help_sv, help_en = (
                "i skuggläge (Homey) men fel rapporterat",
                f"Homey-hus med godkänd utrustning ({approved_text}), men "
                f"appen rapporterar fel: {', '.join(homey['errors'])}. Be "
                "användaren trycka ’Kopiera logg’ längst ner i "
                "inställningsvyn och skicka texten.",
                f"Homey home with approved equipment ({approved_text}), "
                f"but the app reports errors: {', '.join(homey['errors'])}. "
                "Ask the user to tap ’Copy log’ at the bottom of the "
                "settings view and send the text.")
            paste_sv = ("jag ser att din Homey-installation kör i "
                        "skuggläge men rapporterar ett fel. Tryck ’Kopiera "
                        "logg’ längst ner i inställningsvyn och skicka "
                        "texten till mig, så tittar jag på det.")
            paste_en = ("I can see your Homey install runs in shadow mode "
                        "but reports an error. Tap ’Copy log’ at the bottom "
                        "of the settings view and send me the text, and I "
                        "will look at it.")
        elif homey["funnel"] in ("approved", "shadow"):
            stuck, help_sv, help_en = (
                "godkänt steg men ingen godkänd utrustning syns (Homey)",
                "Homey-appen säger att godkännande/skuggläge nåtts, men "
                "ingen godkänd utrustning syns i telemetrin. Det går inte "
                "ihop — be användaren öppna appen, se vad som är godkänt "
                "och trycka ’Kopiera logg’ längst ner i inställningsvyn.",
                "The Homey app says approval/shadow was reached, but no "
                "approved equipment is visible in telemetry. That does not "
                "add up — ask the user to open the app, check what is "
                "approved and tap ’Copy log’ at the bottom of the "
                "settings view.")
            paste_sv = ("jag ser att din Homey-installation nått "
                        "skuggläget, men ingen godkänd utrustning syns hos "
                        "mig. Öppna appen och se vad som är godkänt, och "
                        "tryck gärna ’Kopiera logg’ längst ner i "
                        "inställningsvyn och skicka texten.")
            paste_en = ("I can see your Homey install reached shadow mode, "
                        "but no approved equipment is visible on my side. "
                        "Open the app and check what is approved, and tap "
                        "’Copy log’ at the bottom of the settings view and "
                        "send me the text.")
        elif homey["found_total"] > 0:
            stuck, help_sv, help_en = (
                "utrustning hittad men ej godkänd än (Homey)",
                f"Homey-appen har hittat utrustning ({found_text}) men "
                "inget är godkänt än. Hjälp hen trycka ’Godkänn och börja "
                "i skuggläge’ i appen; osäkra roller kan ändras i samma vy.",
                f"The Homey app found equipment ({found_text}) but "
                "nothing is approved yet. Help them tap ’Approve and "
                "start in shadow mode’ in the app; uncertain roles can "
                "be changed in the same view.")
            paste_sv = ("jag ser att EnergyWizard på din Homey hittat "
                        "utrustning men att inget är godkänt än. Öppna "
                        "appen och tryck ’Godkänn och börja i skuggläge’ — "
                        "osäkra roller kan du ändra i samma vy. Skriv om "
                        "något ser fel ut.")
            paste_en = ("I can see EnergyWizard on your Homey found "
                        "equipment but nothing is approved yet. Open the "
                        "app and tap ’Approve and start in shadow mode’ — "
                        "uncertain roles can be changed in the same view. "
                        "Tell me if anything looks wrong.")
        else:
            stuck, help_sv, help_en = (
                "ingen utrustning hittad än (Homey)",
                "Homey-appen har inte hittat någon energiutrustning än"
                + (f" och rapporterar fel: {', '.join(homey['errors'])}"
                   if homey["errors"] else "")
                + ". Fråga vad hen har för utrustning och be hen trycka "
                "’Kopiera logg’ längst ner i inställningsvyn.",
                "The Homey app has not found any energy equipment yet"
                + (f" and reports errors: {', '.join(homey['errors'])}"
                   if homey["errors"] else "")
                + ". Ask what equipment they have and ask them to tap "
                "’Copy log’ at the bottom of the settings view.")
            paste_sv = ("jag ser att EnergyWizard på din Homey ännu inte "
                        "hittat någon energiutrustning. Vad har du — "
                        "värmepump, batteri, laddbox, solceller? Tryck "
                        "gärna ’Kopiera logg’ längst ner i "
                        "inställningsvyn och skicka texten, så hjälper "
                        "jag dig vidare.")
            paste_en = ("I can see EnergyWizard on your Homey has not "
                        "found any energy equipment yet. What do you "
                        "have — heat pump, battery, charger, solar? Tap "
                        "’Copy log’ at the bottom of the settings view "
                        "and send me the text, and I will help you onward.")
    elif silent_h is not None and silent_h > 36 and not sharp:
        # Tystnaden är huvudfaktum (0df79a13/cba98150 2026-12-31): dölj den
        # inte bakom "utrustning ej sparad" när huset varit borta i dygn.
        stuck, help_sv, help_en = (
            f"tyst i {silent_h / 24:.0f} dygn — ej kommit igång",
            "Huset har inte hörts på flera dygn och kom aldrig igång. "
            "Installationen kan vara avstängd eller avinstallerad; utan "
            "e-post finns ingen kontaktväg. Väntar på att huset vaknar "
            "och uppdaterar.",
            f"The home has been silent for {silent_h / 24:.0f} days and "
            "never got going. It may be off or uninstalled; with no "
            "email there is no contact route.")
        paste_sv = ("jag ser att din installation inte hört av sig på "
                    "ett tag och aldrig kom igång. Kör den fortfarande? "
                    "Uppdatera gärna EnergyWizard och öppna guiden igen.")
        paste_en = ("I can see your install has not reported for a "
                    "while and never got going. Is it still running? "
                    "Please update EnergyWizard and reopen the guide.")
    elif not has_equipment_tags:
        stuck, help_sv, help_en = (
            "utrustning ej sparad",
            "Troligen fast i guiden/Sök i mitt hem. Fråga vad hen har för "
            "utrustning och om sökningen hittar den; loggen visar vad som provades.",
            "Probably stuck in the guide/Search my home. Ask what equipment "
            "they have and whether the search finds it; the log shows what was tried.")
        paste_sv = ("jag ser att din installation står vid steget där "
                    "utrustningen ska sparas. Vad har du för utrustning — "
                    "värmepump, batteri, laddbox? Hittar ’Sök i mitt hem’ den? "
                    "Skriv vad du har så hjälper jag dig vidare.")
        paste_en = ("I can see your install is at the step where equipment "
                    "is saved. What equipment do you have — heat pump, "
                    "battery, charger? Does ’Search my home’ find it? Tell "
                    "me what you have and I will help you onward.")
    elif "meter_selected" not in steps and not any(t.startswith("meter:") for t in tags):
        stuck, help_sv, help_en = (
            "huvudmätare ej vald",
            "Utan mätare kan systemet inte räkna rätt. Fråga om hen har Tibber "
            "Pulse/HomeWizard P1 eller en mätare i Home Assistant att välja.",
            "Without a meter the system cannot calculate correctly. Ask about "
            "Tibber Pulse/HomeWizard P1 or a meter in Home Assistant to pick.")
        paste_sv = ("jag ser att din installation saknar vald huvudmätare. "
                    "Har du Tibber Pulse, HomeWizard P1 eller en mätare i "
                    "Home Assistant att välja? Skriv vad du har så hjälper "
                    "jag dig vidare.")
        paste_en = ("I can see your install has no main meter selected. Do "
                    "you have a Tibber Pulse, HomeWizard P1 or a meter in "
                    "Home Assistant to pick? Tell me what you have and I "
                    "will help you onward.")
    elif sharp and not verified and cmd_ok == 0:
        stuck, help_sv, help_en = (
            "skarpt men verifiering ej godkänd",
            "Styrningen är på men verifieringen är inte godkänd och inget "
            "kommando har bekräftats än. Hjälp hen öppna verifieringen — "
            "provskrivningen ingår i det trycket och bevisar att "
            "utrustningen svarar.",
            "Control is on but verification is not approved and no command "
            "has been confirmed yet. Help them open verification — the "
            "test write is part of that tap and proves the equipment "
            "answers.")
        paste_sv = ("jag ser att din styrning är på skarpt, men att "
                    "verifieringen inte är godkänd än och inget kommando "
                    "bekräftats. Öppna verifieringen i appen — den "
                    "provskriver mot utrustningen och bevisar att den "
                    "svarar. Skriv vad som blockerar så hjälper jag dig "
                    "vidare.")
        paste_en = ("I can see your control is on sharp, but verification "
                    "is not approved yet and no command has been "
                    "confirmed. Open verification in the app — it test-"
                    "writes to the equipment and proves it answers. Tell "
                    "me what blocks and I will help you onward.")
    elif "verification_approved" not in steps and not sharp:
        stuck, help_sv, help_en = (
            "verifiering ej godkänd (ännu inte skarpt)",
            "Hjälp hen igenom verifieringen: öppna den, se vilka punkter som "
            "blockerar, godkänn. Det är steget mellan skuggläge och skarp styrning.",
            "Help them through verification: open it, see which items block, "
            "approve. That is the step between shadow mode and sharp control.")
        paste_sv = ("jag ser att din installation står vid verifieringen. "
                    "Öppna den och se vilka punkter som blockerar — det är "
                    "steget mellan skuggläge och skarp styrning. Skriv vad "
                    "som blockerar så hjälper jag dig vidare.")
        paste_en = ("I can see your install is at the verification step. "
                    "Open it and see which items block — that is the step "
                    "between shadow mode and sharp control. Tell me what "
                    "blocks and I will help you onward.")
    elif sharp and "first_command_ok" not in steps and cmd_ok == 0:
        stuck, help_sv, help_en = (
            "skarpt men inget bekräftat kommando än",
            "Styrningen är på men inget kommando har bekräftats. Kolla loggen "
            "för avvisade anrop och om enheterna svarar i Home Assistant.",
            "Control is on but no command has been confirmed. Check the log "
            "for rejected calls and whether devices answer in Home Assistant.")
        paste_sv = ("jag ser att din styrning är på men att inget kommando "
                    "bekräftats än. Svarar enheterna i Home Assistant? Skriv "
                    "vad du har för utrustning så hjälper jag dig vidare.")
        paste_en = ("I can see your control is on but no command has been "
                    "confirmed yet. Do your devices answer in Home Assistant? "
                    "Tell me what equipment you have and I will help you onward.")
    elif sharp and silent_h is not None and silent_h > 36:
        stuck, help_sv, help_en = (
            "tyst — var skarpt",
            f"Huset styrde skarpt men har inte hörts på "
            f"{silent_h / 24:.0f} dygn. Installationen kan vara "
            "avstängd eller avinstallerad.",
            f"The home controlled sharp but has been silent for "
            f"{silent_h / 24:.0f} days.")
        paste_sv = ("jag ser att din installation inte hört av sig på "
                    "ett tag. Kör den fortfarande?")
        paste_en = ("I can see your install has not reported for a "
                    "while. Is it still running?")
    elif sharp:
        stuck, help_sv, help_en = ("igång skarpt", "Inget att göra. 🎉", "Nothing to do. 🎉")
        paste_sv = "din installation är igång skarpt. 🎉 Hör av dig om något strular."
        paste_en = "your install is up and running sharp. 🎉 Let me know if anything misbehaves."
    else:
        stuck, help_sv, help_en = (
            "i skuggläge",
            "Påminn om skuggrapporten och hjälp hen ta steget till skarpt när "
            "siffrorna ser rimliga ut — annars blir det aldrig betalt värde.",
            "Remind them about the shadow report and help them go sharp when "
            "the numbers look reasonable — otherwise the value never lands.")
        paste_sv = ("jag ser att din installation kör i skuggläge. Kolla "
                    "skuggrapporten — ser siffrorna rimliga ut kan du slå på "
                    "skarp styrning. Skriv om du vill ha hjälp med steget.")
        paste_en = ("I can see your install runs in shadow mode. Check the "
                    "shadow report — if the numbers look reasonable you can "
                    "turn on sharp control. Tell me if you want help with that step.")
    # Godkänd Homey-utrustning räknas som sparad utrustning; Homey-strul är
    # rapporterade fel eller att inget godkänts, aldrig skuggläget i sig.
    equipment_ok = ("equipment_saved" in steps or has_equipment_tags
                    or (homey is not None and homey["approved_total"] > 0))
    homey_trouble = bool(homey is not None and not f["ping_only"]
                         and not homey.get("active") and not homey.get("opt_out")
                         and (homey["errors"] or homey["approved_total"] == 0))
    # Entitetshälsa ensam vid h1 är inget SOS (testhusen 7db86aa5/
    # fd545c63 2026-12-27: skarpt, inga fel, inga avvisade kommandon,
    # men givare som ännu inte svarat vid första rapporten gav 🆘 +
    # automatisk loggbegäran + 30 min väntan). Med skarp styrning som
    # standard är det normalt den första timmen — 36 av 45 skarpa hus
    # hade en hälsotagg. Mejlet går direkt som 🌗 med hälsotaggarna
    # listade, ingen logg begärs, och uppföljningen fortsätter: kvarstår
    # taggarna vid d1/d7 är det strul på riktigt och 🆘 (Skurup-fallet).
    # Fel och avvisade kommandon larmar fortfarande direkt vid h1.
    health_trouble = bool(health) and stage != "h1"
    if homey is not None and homey.get("active"):
        sharp = True
    # Valt skuggläge (opt-out) blir aldrig "fastnade" enbart på tystnad
    # (001849f2 2026-12-30): tystnaden skrivs ut i texten, statusen
    # förblir ok så länge inga fel rapporterats.
    opt_out_ok = bool(homey is not None and homey.get("opt_out")
                      and not homey.get("active") and not homey["errors"]
                      and homey["approved_total"] > 0)
    trouble = bool(
        f["error_total"] or health_trouble or cmd_bad > cmd_ok or homey_trouble
        or (not sharp and not equipment_ok and not f["ping_only"]
            and homey is None)
        or (silent_h is not None and silent_h > 36 and not opt_out_ok))
    # Ok först när skarpt är bevisat (kvitto eller bekräftat kommando):
    # ett overifierat skarpt hus ska följas upp 1/7 dygn, inte tystna.
    if opt_out_ok:
        status = "ok"      # valt skuggläge följs inte upp som fastnat
    elif sharp and (verified or cmd_ok or (homey is not None and homey.get("active"))) \
            and not (silent_h and silent_h > 36) \
            and not (f["error_total"] or health or cmd_bad > cmd_ok):
        status = "ok"
    elif trouble:
        status = "stuck"
    else:
        status = "shadow"
    return {"sharp": sharp, "verified": verified, "stuck": stuck, "help_sv": help_sv, "help_en": help_en,
            "paste_sv": paste_sv, "paste_en": paste_en,
            "health": health, "cmd_ok": cmd_ok, "cmd_bad": cmd_bad,
            "silent_h": silent_h, "trouble": trouble, "status": status,
            "homey": homey,
            "missing": [] if homey is not None else _missing_exact(tags, steps),
            # Homey-appen svarar inte på automatisk loggbegäran.
            "log_requestable": homey is None}


def _new_install_mail(f: dict, a: dict, stage: str, now: datetime,
                      log_line: str) -> tuple[str, str]:
    tags = f["tags"]
    def tag(prefix):
        return next((t[len(prefix):] for t in tags if t.startswith(prefix)), "")
    homey = a.get("homey")
    place = (" · ".join(x for x in (tag("city:"), tag("country:"), tag("area:")) if x)
             or ("Homey" if homey is not None else "okänd plats"))
    equipment = [t for t in tags if not t.startswith(
        ("mode:", "size:", "temp:", "indoor:", "country:", "area:", "city:", "price:", "entityhealth:",
         "sharpgate:", "platform:", "funnel:", "found:", "approved:", "error:", "homey:", "homeyfw:"))]
    sizes = [t[5:] for t in tags if t.startswith("size:")]
    icon = {"ok": "✅", "shadow": "🌗", "stuck": "🆘"}[a["status"]]
    subject = (f"{icon} Ny EnergyWizard-installation — {a['stuck']} "
               f"({place}, hus {f['house'][:8]}, {_STAGE_LABEL[stage]})")
    lines = [
        f"Ny installation, {_STAGE_LABEL[stage]}. Syfte: hjälpa användaren igång "
        f"innan hen fastnar i skuggläge.",
        "",
        f"Läge: {a['stuck']}",
        f"Nästa hjälp: {a['help_sv']}",
        "",
        f"Hus (hash): {f['house']}",
        f"Plats: {place}" + (f" · pris: {tag('price:')}" if tag("price:") else ""),
        f"Version: {f['version'] or 'okänd'}",
        f"Först sedd: {_sv_time(f['first_seen'])} (för {_age_text(now - f['first_seen'])} sedan)",
        f"Senast hörd: {_sv_time(f['last_seen'])}"
        + (f" — tyst i {a['silent_h']:.0f} h, kan ha stängt av/avinstallerat"
           if a["silent_h"] and a["silent_h"] > 36 else ""),
        "Läge i systemet: " + (
            "skarpt (verifierat)" if a["sharp"] and a.get("verified") else
            "skarpt (kommando bekräftat, verifiering ej godkänd)"
            if a["sharp"] and a["cmd_ok"] else
            "skarpt (verifiering ej godkänd)" if a["sharp"] else
            "skuggläge" if f["mode"] == "shadow" else
            "ännu inte skarpt (verifiering ej godkänd)"),
        "",
    ]
    if homey is not None:
        lines += [
            "Godkänd utrustning (Homey):",
            "  " + (_homey_roles_text(homey["approved"]) or "inget godkänt än"),
            "Hittad utrustning (Homey):",
            "  " + (_homey_roles_text(homey["found"]) or "inget hittat än"),
        ]
        if homey["errors"]:
            lines.append("Rapporterade fel (Homey): " + ", ".join(homey["errors"]))
    else:
        lines += [
            "Vald utrustning (det användaren sparat):",
            "  " + (", ".join(equipment) if equipment else "inget sparat än"),
        ]
    if sizes:
        lines.append("Storlekar: " + ", ".join(sizes))
    if a.get("missing"):
        lines.append("Saknas exakt: " + ", ".join(a["missing"]))
    if homey is None:
        lines.append(_scan_text(f.get("scan")))
    if a["health"]:
        lines += ["", "Entitetshälsa (givare som strular):",
                  "  " + ", ".join(a["health"])]
    if homey is not None:
        # Homey-telemetrin bär bara längst nådda steget, inga tider.
        lines += ["", "Installationssteg (Homey, tider rapporteras inte):"]
        reached = (HOMEY_FUNNEL_STEPS.index(homey["funnel"])
                   if homey["funnel"] in HOMEY_FUNNEL_STEPS else -1)
        for i, step in enumerate(HOMEY_FUNNEL_STEPS):
            mark = "✓" if i <= reached else "·"
            suffix = "" if i <= reached else " — ej nått"
            lines.append(f"  {mark} {HOMEY_STEP_LABELS[step]}{suffix}")
    else:
        lines += ["", "Installationssteg (tid från installation):"]
        for step in FUNNEL_STEPS:
            if step in f["steps"]:
                lines.append(f"  ✓ {FUNNEL_STEP_LABELS[step]} — efter "
                             f"{_age_text(timedelta(seconds=int(f['steps'][step])))}")
            elif step == "sharp" and a["sharp"]:
                # Äldre klient registrerade sharp-steget först med
                # verifieringskvittot (Skurup 2026-12-27): styrningen
                # är på nu men tiden rapporterades aldrig — säg det,
                # inte "ej nått".
                suffix = ("tid ej rapporterad" if a.get("verified") else
                          "verifiering ej godkänd, tid ej rapporterad")
                lines.append(f"  ✓ {FUNNEL_STEP_LABELS[step]} — på nu "
                             f"({suffix})")
            else:
                lines.append(f"  · {FUNNEL_STEP_LABELS[step]} — ej nått")
    if a["cmd_ok"] or a["cmd_bad"]:
        lines.append(f"Kommandon: {a['cmd_ok']} bekräftade, {a['cmd_bad']} avvisade/timeout")
    if f["errors"]:
        lines += ["", f"Fel sedan installation ({f['error_total']} st):"]
        lines += [f"  {m} / {t} × {n}" for m, t, n in f["errors"]]
    lines += ["", log_line, "",
              "Ingen kontaktväg till användaren finns i telemetrin. Om hen dyker "
              "upp i en grupp/ärende, klistra in detta (byt språk efter land):",
              "---",
              f"Hej! {a['paste_sv']} Hus {f['house'][:8]} räcker som referens.",
              "---",
              f"Hi! {a['paste_en']} House {f['house'][:8]} is enough as a reference.",
              "---"]
    return subject, "\n".join(lines) + "\n"


def _request_log_for_new_install(c, house: str, now: datetime) -> int | None:
    """Begär loggen automatiskt vid strul. Huset svarar självt, eller ägaren
    godkänner/avvisar om hen ställt in godkännandekravet — det respekteras."""
    _expire_log_requests(c, now)
    row = c.execute("SELECT id FROM log_requests WHERE house = ? AND status = 'pending' "
                    "ORDER BY id DESC LIMIT 1", (house,)).fetchone()
    if row:
        return int(row[0])
    cur = c.execute(
        "INSERT INTO log_requests (created_at, house, admin, status, ref) "
        "VALUES (?, ?, '(automatisk, ny installation)', 'pending', '')",
        (now.isoformat(), house))
    c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)",
              (now.isoformat(), "(automatisk, ny installation)", "log-request",
               f"{house[:8]} begärd (ny installation fastnat)"))
    return int(cur.lastrowid)


def _synthetic_test_profile(tags) -> bool:
    """Provkörningarnas exakta fingeravtryck (2026-12-29: 333 hus på två
    dygn, nya fortfarande samma morgon). Agentkörningar startar smartbox
    med exempelconfigen: generisk pump+sol+batteri, SE3 utan ort, ingen
    innegivare och alla fyra givare unavailable. Ett riktigt hus med
    samma generiska trio har ort och innegivare (Norrtälje 322d2e87) —
    kombinationen nedan kan inte vara ett riktigt hem."""
    tags = set(tags or [])
    unavailable = {t for t in tags
                   if t.startswith("entityhealth:") and t.endswith(":unavailable")}
    return bool(
        {"heatpump:generic_climate", "solar:generic_number",
         "battery:generic", "area:SE3"} <= tags
        and not any(t.startswith("city:") for t in tags)
        and not any(t.startswith("indoor:") and t != "indoor:none"
                    for t in tags)
        and len(unavailable) >= 4)


_EQUIPMENT_PREFIXES = ("heatpump:", "solar:", "battery:", "car:",
                       "charger:", "meter:", "spa:", "lamp",
                       "platform:homey", "found:", "approved:")
_EMPTY_ALLOWED_PREFIXES = ("price:", "country:", "area:", "mode:",
                           "planner:", "entityhealth:", "size:")


def _empty_start_profile(tags) -> bool:
    """Tom start 2027-01-01: installationen har bara startat med
    standardvarden (SE3, skugglage, ingen utrustning, ingen ort).
    588 identiska sadana hus 30 dec-1 jan fran en omstartsloop.
    Ett riktigt hus som valt ort eller sparat utrustning matchar
    aldrig. Tomma starter raknas inte som anvandare/aktiva och
    far ingen nyinstallationsdigest; datan sparas for support."""
    tags = set(tags or [])
    if "mode:shadow" not in tags:
        return False
    if not any(t.startswith("price:") for t in tags):
        return False
    if not any(t.startswith("area:") for t in tags):
        return False
    if not any(t.startswith("planner:") for t in tags):
        return False
    if any(t.startswith("city:") for t in tags):
        return False
    if any(t.startswith(_EQUIPMENT_PREFIXES) for t in tags):
        return False
    return all(t.startswith(_EMPTY_ALLOWED_PREFIXES)
               or t == "indoor:none" for t in tags)


def _looks_like_test_house(f: dict) -> bool:
    """Agenternas provkörningar på nucen startar smartbox med färsk
    datamapp -> nytt telemetri-id -> "nytt hus" i samlaren. 2026-12-27
    blev det 174 sådana hus på en dag och 155 h1-mejl till Emil.
    Fingeravtrycket är omöjligt för ett riktigt hus: tre eller fler
    installationssteg "nådda" efter exakt 0 sekunder, generisk utrustning eller
    planner:waiting, SE3 och ingen ort. Bara mejlet hoppas över; huset
    följs fortfarande, och nästa steg (d1/d7) prövas på nytt om det
    mot förmodan blivit ett riktigt hus med ort och riktiga tider."""
    tags, steps = set(f["tags"]), f["steps"]
    if _synthetic_test_profile(tags):
        return True
    if _empty_start_profile(tags) and "equipment_saved" not in steps:
        return True
    return bool(
        len(steps) >= 3
        and all(int(v or 0) == 0 for v in steps.values())
        and "area:SE3" in tags
        and not any(t.startswith("city:") for t in tags)
        and ("heatpump:generic_climate" in tags
             or "planner:waiting" in tags))


_STAGE_ORDER = {"h1": 0, "d1": 1, "d7": 2}


def _version_family(v) -> str:
    """Versionsfamilj: hus rapporterar commit (HA-tillägg/allt-i-ett),
    1.2.N (HA-byggt tillägg), 1.N (Docker-compose) eller homey-X.Y.Z.
    Bara inom samma familj går versioner att jämföra ärligt."""
    v = str(v or "").strip()
    if v.startswith("homey-"):
        return "homey"
    if re.fullmatch(r"[0-9a-f]{7,40}", v):
        return "commit"
    if re.fullmatch(r"\d+\.\d+", v):
        return "num2"
    if re.fullmatch(r"\d+\.\d+\.\d+", v):
        return "num3"
    return ""


def _ver_tuple(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except (TypeError, ValueError):
        return None


def _latest_known_versions(c, now):
    """Senaste kända version per familj, ur flottan själv (snapshotar
    senaste 30 dygnen). Commit-versioner har ingen ordning i sig, så
    senaste = den commit som först sågs senast hos minst 5 hus (en
    ensam dev-byggd version får aldrig markera hela flottan som
    efter). Homey: collectorns miljövariabel är sanningen när den
    finns (Emil sätter den vid släpp), annars flottans högsta hos
    minst 3 hus. Returnerar (senaste per familj, först sedd per
    version)."""
    rows = c.execute(
        "SELECT version, MIN(received_at), COUNT(DISTINCT house) "
        "FROM driver_snapshots WHERE received_at >= ? "
        "AND version IS NOT NULL AND version != '' GROUP BY version",
        ((now - timedelta(days=30)).isoformat(),)).fetchall()
    first, latest = {}, {}
    for version, first_seen, houses in rows:
        fam, dt = _version_family(version), _parse_ts(first_seen)
        if not fam or not dt:
            continue
        first[version] = dt
        if fam == "commit":
            if houses >= 5 and (fam not in latest
                                or dt > first[latest[fam]]):
                latest[fam] = version
        elif houses >= 3:
            cur = latest.get(fam)
            mine = _ver_tuple(version[6:] if fam == "homey" else version)
            theirs = _ver_tuple(cur[6:] if fam == "homey" else cur) if cur else None
            if mine and (not theirs or mine > theirs):
                latest[fam] = version
    try:
        status, payload = latest_version.latest_for("homey")
        if status == 200 and payload.get("latest"):
            latest["homey"] = "homey-" + payload["latest"]
    except Exception:
        pass
    return latest, first


def _behind_latest(version, latest, first) -> str:
    """Senaste kända version om husets bevisat ligger efter, annars ''.
    Commit: bara när husets version sågs i flottan före senaste kända
    (en nyare dev-commit markeras aldrig som efter)."""
    fam = _version_family(version)
    cur = latest.get(fam)
    if not fam or not cur or cur == version:
        return ""
    if fam == "commit":
        if version in first and cur in first and first[version] < first[cur]:
            return cur
        return ""
    mine = _ver_tuple(version[6:] if fam == "homey" else version)
    theirs = _ver_tuple(cur[6:] if fam == "homey" else cur)
    return cur if mine and theirs and mine < theirs else ""


def _digest_log_ref(c, house: str) -> str:
    """Loggnumret var det än hamnade: new_install_mails.ref (Pajala
    EW-PM58Y/Karmėlava EW-KVS5V saknades i digesten 2026-12-30 för
    att bara log_requests via log_request_id lästes), annars en
    uppfylld loggbegäran eller senaste supportloggen."""
    row = c.execute(
        "SELECT ref FROM new_install_mails WHERE house = ? "
        "AND ref IS NOT NULL AND ref != '' "
        "ORDER BY claimed_at DESC LIMIT 1", (house,)).fetchone()
    if row:
        return row[0]
    row = c.execute(
        "SELECT ref FROM log_requests WHERE house = ? "
        "AND status = 'fulfilled' AND ref != '' "
        "ORDER BY id DESC LIMIT 1", (house,)).fetchone()
    if row:
        return row[0]
    row = c.execute(
        "SELECT ref FROM support_bundles WHERE house = ? "
        "ORDER BY received_at DESC LIMIT 1", (house,)).fetchone()
    return row[0] if row else ""


def _send_install_digest(now: datetime | None = None, send=None) -> list[str]:
    """En sammanfattning per dygn av köade installationsmejl, efter
    INSTALL_MAIL_DIGEST_HOUR Europe/Stockholm. Tom kö = inget mejl.
    Markeras skickat först när SMTP tog emot det; annars ligger kön
    kvar till nästa kontroll.

    En rad per hus (senaste steget vinner — afc5be6c stod två gånger
    2026-12-30 och ämnet räknade rader som hus) och varje rad bedöms
    om vid utskick ur färsk telemetri, så köade rader aldrig blir
    inaktuella över natten (6fe99d65 'Fastnade/ingen åtgärd')."""
    now = now or datetime.now(timezone.utc)
    send = send or _send_alert_email
    try:
        from zoneinfo import ZoneInfo
        local = now.astimezone(ZoneInfo("Europe/Stockholm"))
    except Exception:
        local = now
    if local.hour < INSTALL_MAIL_DIGEST_HOUR:
        return []
    with _db() as c:
        queued = c.execute(
            "SELECT house, stage, status, stuck, place, help, queued_at "
            "FROM new_install_digest WHERE sent_at IS NULL").fetchall()
        sent_today = c.execute(
            "SELECT MAX(sent_at) FROM new_install_digest "
            "WHERE sent_at IS NOT NULL").fetchone()[0]
    if not queued:
        return []
    last = _parse_ts(sent_today)
    if last:
        try:
            from zoneinfo import ZoneInfo
            if last.astimezone(ZoneInfo("Europe/Stockholm")).date() == local.date():
                return []          # dagens sammanfattning redan skickad
        except Exception:
            pass
    # En rad per hus: senaste steget (d7 > d1 > h1) är den som visas;
    # äldre köade rader för samma hus markeras skickade med den, så de
    # aldrig dyker upp igen som dubbletter.
    with _db() as c:
        amap = _alias_map(c)
    by_house: dict = {}
    for row in queued:
        # Dubbelidentitet räknas en gång, under det kanoniska huset.
        canon = _canonical_house(amap, row[0])
        row = (canon,) + tuple(row[1:])
        cur = by_house.get(canon)
        if cur is None or _STAGE_ORDER.get(row[1], -1) > _STAGE_ORDER.get(cur[1], -1):
            by_house[canon] = row
    rows = []
    with _db() as c:
        latest_versions, first_seen_versions = _latest_known_versions(c, now)
        for house, stage, q_status, q_stuck, q_place, q_help, queued_at in by_house.values():
            first_seen = _parse_ts((c.execute(
                "SELECT first_seen FROM known_houses WHERE house = ?",
                (house,)).fetchone() or [None])[0])
            f = _house_facts(c, house, first_seen)
            a = _assess_new_install(f, now, stage)
            tags = f["tags"]
            def _tag(prefix):
                return next((t[len(prefix):] for t in tags
                             if t.startswith(prefix)), "")
            place = (" · ".join(x for x in (_tag("city:"), _tag("country:"),
                                            _tag("area:")) if x)
                     or q_place or "okänd plats")
            version = f["version"] or ""
            rows.append({
                "house": house, "stage": stage, "status": a["status"],
                "stuck": a["stuck"], "place": place, "help": a["help_sv"],
                "ref": _digest_log_ref(c, house), "version": version,
                "behind": _behind_latest(version, latest_versions,
                                         first_seen_versions),
                "last_seen": f["last_seen"], "silent_h": a["silent_h"],
                "missing": a.get("missing") or [],
                "queued_at": _parse_ts(queued_at),
            })
    order = {"stuck": 0, "shadow": 1, "ok": 2}
    rows.sort(key=lambda r: (order.get(r["status"], 3), r["house"]))
    counts = {k: sum(1 for r in rows if r["status"] == k) for k in order}
    icons = {"stuck": "🆘", "shadow": "🌗", "ok": "✅"}
    subject = (f"🌗 Installationsmejl sammanfattning: {len(rows)} hus "
               f"({counts['stuck']} 🆘 fastnade, {counts['shadow']} 🌗 "
               f"skuggläge, {counts['ok']} ✅ klart)")
    lines = ["Ett mejl per dygn i stället för ett per hus. "
             "Fastnade först, med nästa hjälp och loggnummer när loggen "
             f"hunnit in. Bedömt vid utskick {_sv_time(now)}.", ""]
    for status, title in (("stuck", "🆘 Fastnade — hjälp behövs"),
                          ("shadow", "🌗 Skuggläge — uppföljning"),
                          ("ok", "✅ Klart — inget att göra")):
        group = [r for r in rows if r["status"] == status]
        if not group:
            continue
        lines.append(f"{title} ({len(group)}):")
        for r in group[:30]:
            line = (f"  {icons[status]} {r['house'][:8]} · {r['place']} · "
                    f"{_STAGE_LABEL[r['stage']]} — {r['stuck']}")
            line += f" · version {r['version'] or 'okänd'}"
            if r["behind"]:
                line += (f" · fix finns, väntar på uppdatering "
                         f"(senaste kända {r['behind']})")
            if r["last_seen"]:
                line += f" · senast hörd {_sv_time(r['last_seen'])}"
                if r["silent_h"] and r["silent_h"] > 36:
                    line += f" (tyst {_age_text(now - r['last_seen'])})"
            if r["ref"]:
                line += f" · logg {r['ref']}"
            lines.append(line)
            if status == "stuck" and r["help"]:
                lines.append(f"      Nästa hjälp: {r['help']}")
            if r.get("missing"):
                lines.append("      Saknas exakt: " + ", ".join(r["missing"]))
        if len(group) > 30:
            lines.append(f"  …och {len(group) - 30} till — se kundportalen.")
        lines.append("")
    if not send(subject, "\n".join(lines) + "\n"):
        return [f"digest-failed:{len(rows)}"]
    shown = {r["house"]: r for r in rows}
    with _db() as c:
        for house, stage, *_rest in queued:
            c.execute("UPDATE new_install_digest SET sent_at = ? "
                      "WHERE house = ? AND stage = ?",
                      (now.isoformat(), house, stage))
            r = shown.get(_canonical_house(amap, house))
            status = r["status"] if r and r["stage"] == stage else "superseded"
            c.execute("UPDATE new_install_mails SET status = ?, sent_at = ? "
                      "WHERE house = ? AND stage = ?",
                      (status, now.isoformat(), house, stage))
    return [f"digest-sent:{len(rows)}"]


def _new_install_tick(now: datetime | None = None, send=None,
                      digest: bool = False) -> list[str]:
    """En kontroll: skicka förfallna nyinstallationsmejl. Returnerar åtgärder
    (för tester/logg). Mejlet markeras skickat bara om SMTP tog emot det."""
    now = now or datetime.now(timezone.utc)
    send = send or _send_alert_email
    actions = []
    try:
        scan = _alias_scan_tick(now)
        if scan:
            actions += [f"alias-linked:{x['alias']}->{x['canonical']}" for x in scan["linked"]]
    except Exception as e:
        print(f"❌ Dubbelidentitetsskanning: {e}")
    with _db() as c:
        houses = c.execute("SELECT house, first_seen FROM known_houses").fetchall()
        amap = _alias_map(c)
        blocked = _blocked_set(c)
        sent_rows = {(r[0], r[1]): r for r in c.execute(
            "SELECT house, stage, sent_at, status, log_request_id, ref, claimed_at "
            "FROM new_install_mails").fetchall()}
    for house, first_seen_raw in houses:
        house = str(house or "").lower()
        if house in amap or house in blocked:
            continue            # dubbelidentitet/blockerat spöke: mejlas aldrig eget
        first_seen = _parse_ts(first_seen_raw)
        if not first_seen or not _hex_id(house, 16):
            continue
        due = [stage for stage, wait in NEW_INSTALL_STAGES if now >= first_seen + wait]
        if not due:
            continue
        # Bara senaste förfallna steget mejlas; äldre markeras överhoppade så
        # en samlare som varit nere inte skickar tre mejl på rad.
        stage = due[-1]
        for old in due[:-1]:
            if (house, old) not in sent_rows:
                with _db() as c:
                    c.execute("INSERT OR IGNORE INTO new_install_mails "
                              "(house, stage, claimed_at, sent_at, status) VALUES (?, ?, ?, ?, 'skipped')",
                              (house, old, now.isoformat(), now.isoformat()))
        row = sent_rows.get((house, stage))
        if row and row[2]:
            # Loggen kan ha kommit efter mejlet: skicka numret i efterhand.
            if row[4] and not row[5] and row[3] == "stuck":
                with _db() as c:
                    lr = c.execute("SELECT status, ref FROM log_requests WHERE id = ?",
                                   (row[4],)).fetchone()
                if lr and lr[0] == "fulfilled" and lr[1]:
                    if send(f"📋 Logg inkommen för ny installation {house[:8]}: {lr[1]}",
                            f"Loggen för hus {house} har kommit in.\n"
                            f"Loggnummer: {lr[1]} (läs i /admin/logs, sparas 7 dygn)\n"):
                        with _db() as c:
                            c.execute("UPDATE new_install_mails SET ref = ? WHERE house = ? AND stage = ?",
                                      (lr[1], house, stage))
                        actions.append(f"logref:{house[:8]}:{lr[1]}")
            continue
        with _db() as c:
            f = _house_facts(c, house, first_seen)
        a = _assess_new_install(f, now, stage)
        if _looks_like_test_house(f):
            with _db() as c:
                c.execute("INSERT OR IGNORE INTO new_install_mails "
                          "(house, stage, claimed_at, sent_at, status) "
                          "VALUES (?, ?, ?, ?, 'skipped')",
                          (house, stage, now.isoformat(), now.isoformat()))
            actions.append(f"test-skip:{house[:8]}:{stage}")
            continue
        # Uppföljningar mejlas bara om det fortfarande behövs, eller om huset
        # gått skarpt efter att ha varit fast (så Emil ser att det löste sig).
        if stage != "h1" and a["status"] == "ok":
            prev = sent_rows.get((house, "h1")) or sent_rows.get((house, "d1"))
            if not prev or prev[3] in ("ok", "queued:ok"):
                with _db() as c:
                    c.execute("INSERT OR IGNORE INTO new_install_mails "
                              "(house, stage, claimed_at, sent_at, status) VALUES (?, ?, ?, ?, 'ok')",
                              (house, stage, now.isoformat(), now.isoformat()))
                continue
        # Vid strul: begär loggen först och vänta max 30 min på den, så
        # loggnumret hinner med i samma mejl. Godkännandekrav respekteras av huset.
        log_line, log_id, log_ref = "Logg: ingen begärd (inget strul syns).", None, ""
        if a["trouble"] and a.get("homey") is not None:
            # Homey-appen svarar inte på loggbegäran; en begäran skulle bara
            # försena mejlet och lova ett loggnummer som aldrig kommer.
            log_line = ("Logg: begärs inte automatiskt för Homey. Be "
                        "användaren trycka ’Kopiera logg’ längst ner i "
                        "inställningsvyn och skicka texten.")
        elif a["trouble"] and not f["ping_only"]:
            with _db() as c:
                recent = c.execute(
                    "SELECT ref FROM support_bundles WHERE house = ? AND received_at >= ? "
                    "ORDER BY received_at DESC LIMIT 1",
                    (house, (now - timedelta(days=7)).isoformat())).fetchone()
                if recent:
                    log_ref = recent[0]
                    log_line = f"Logg: redan inkommen, nummer {log_ref} (läs i /admin/logs)."
                else:
                    log_id = _request_log_for_new_install(c, house, now)
                    lr = c.execute("SELECT created_at, status, ref FROM log_requests WHERE id = ?",
                                   (log_id,)).fetchone()
            if log_id and not log_ref:
                created, status, ref = _parse_ts(lr[0]), lr[1], lr[2]
                if status == "fulfilled" and ref:
                    log_ref = ref
                    log_line = f"Logg: inkommen, nummer {ref} (läs i /admin/logs, sparas 7 dygn)."
                elif status == "denied":
                    log_line = "Logg: ägaren avvisade begäran. Respektera det; fråga i stället."
                elif created and now - created < NEW_INSTALL_LOG_WAIT:
                    actions.append(f"waiting-log:{house[:8]}:{stage}")
                    continue            # vänta på loggen, mejla i nästa kontroll
                else:
                    log_line = ("Logg: begärd automatiskt, väntar ännu (huset svarar "
                                "vid nästa kontakt, eller ägaren ska godkänna). "
                                "Numret mejlas när den kommer.")
        subject, body = _new_install_mail(f, a, stage, now, log_line)
        if digest:
            tags = f["tags"]
            def _tag(prefix):
                return next((t[len(prefix):] for t in tags
                             if t.startswith(prefix)), "")
            place = (" · ".join(x for x in (_tag("city:"), _tag("country:"),
                                            _tag("area:")) if x)
                     or "okänd plats")
            with _db() as c:
                c.execute(
                    "INSERT INTO new_install_digest (house, stage, status, "
                    "stuck, place, help, queued_at, sent_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, NULL) "
                    "ON CONFLICT(house, stage) DO UPDATE SET "
                    "status = excluded.status, stuck = excluded.stuck, "
                    "place = excluded.place, help = excluded.help, "
                    "queued_at = excluded.queued_at, sent_at = NULL",
                    (house, stage, a["status"], a["stuck"], place,
                     a["help_sv"], now.isoformat()))
                c.execute(
                    "INSERT INTO new_install_mails (house, stage, claimed_at, "
                    "sent_at, status, log_request_id, ref) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(house, stage) "
                    "DO UPDATE SET sent_at = excluded.sent_at, "
                    "status = excluded.status, "
                    "log_request_id = excluded.log_request_id, "
                    "ref = excluded.ref",
                    (house, stage, now.isoformat(), now.isoformat(),
                     f"queued:{a['status']}", log_id, log_ref))
            actions.append(f"queued:{house[:8]}:{stage}:{a['status']}")
            continue
        if not send(subject, body):
            actions.append(f"mail-failed:{house[:8]}:{stage}")
            continue                    # inte markerat: försök igen nästa kontroll
        with _db() as c:
            c.execute(
                "INSERT INTO new_install_mails (house, stage, claimed_at, sent_at, status, log_request_id, ref) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(house, stage) DO UPDATE SET "
                "sent_at = excluded.sent_at, status = excluded.status, "
                "log_request_id = excluded.log_request_id, ref = excluded.ref",
                (house, stage, now.isoformat(), now.isoformat(), a["status"], log_id, log_ref))
        actions.append(f"sent:{house[:8]}:{stage}:{a['status']}")
    return actions


async def _new_install_loop():
    import asyncio
    while True:
        try:
            await asyncio.to_thread(
                _new_install_tick, digest=INSTALL_MAIL_DIGEST)
            if INSTALL_MAIL_DIGEST:
                await asyncio.to_thread(_send_install_digest)
        except Exception as e:
            print(f"❌ Nyinstallationsmejl-loopen: {e}")
        await asyncio.sleep(60)


# ---- Blockerade spökhus: reversibel ingest-block (punkt 4) -----------------
# Bara den AUTOMATISKA telemetrin blockeras (/ingest/drivers + /ingest/error,
# inkl. funnel och livstecken som följer med drivers). Det en människa själv
# trycker iväg (supportlogg, Homey-logg, HA-ögonblicksbild) och den anonyma
# genomlysningen (eget ID, går inte att koppla till huset) rörs inte.
# Svaret är ok så den gamla klienten inte fel-loopar eller försöker igen;
# ingenting lagras utom en räknare, så blocken går att bevisa i efterhand.

def _blocked_set(c) -> set:
    try:
        return {r[0] for r in c.execute(
            "SELECT house FROM blocked_houses WHERE active = 1")}
    except Exception:
        return set()


def _block_house(c, house: str, reason: str,
                 created_by: str = "admin") -> dict:
    """Blockera ett hus automatiska telemetri. Bara riktiga 16-teckens
    hus-ID:n (aldrig delade markörer som "homey"/"unknown") och aldrig det
    kanoniska huset bakom ett aktivt alias -- det riktiga huset ska inte
    kunna stängas av av misstag när spöket är målet."""
    house = str(house or "").strip().lower()
    if not _is_real_house(house):
        return {"ok": False, "error": "invalid_house"}
    if house in set(_alias_map(c).values()):
        return {"ok": False, "error": "canonical_house"}
    now = datetime.now(timezone.utc).isoformat()
    c.execute(
        "INSERT INTO blocked_houses (house, reason, created_at, created_by, "
        "active) VALUES (?, ?, ?, ?, 1) "
        "ON CONFLICT(house) DO UPDATE SET reason = excluded.reason, "
        "created_at = excluded.created_at, created_by = excluded.created_by, "
        "active = 1",
        (house, reason[:200], now, created_by[:40]))
    return {"ok": True, "house": house}


def _unblock_house(c, house: str) -> dict:
    house = str(house or "").strip().lower()
    cur = c.execute("UPDATE blocked_houses SET active = 0 "
                    "WHERE house = ? AND active = 1", (house,))
    return {"ok": bool(cur.rowcount), "house": house}


def _ingest_blocked(house: str) -> bool:
    """True om husets automatiska telemetri ska kastas. Räknar kastet
    (antal + senast) men lagrar aldrig själva rapporten."""
    house = str(house or "").strip().lower()
    if not _is_real_house(house):
        return False
    with _db() as c:
        cur = c.execute(
            "UPDATE blocked_houses SET dropped = dropped + 1, "
            "last_dropped_at = ? WHERE house = ? AND active = 1",
            (datetime.now(timezone.utc).isoformat(), house))
        return bool(cur.rowcount)


@app.post("/ingest/drivers")
async def ingest_drivers(request: Request):
    body = await request.json()
    house = _str_field(body, "house", 64)
    if _ingest_blocked(house):
        return {"ok": True, "blocked": True}
    if not ingest_allowed("/ingest/drivers", house, datetime.now(timezone.utc).timestamp()):
        return JSONResponse({"error": "rate_limited"}, status_code=429)
    version = _str_field(body, "version", 64)
    is_ping = body.get("ping") is True
    raw_drivers = [t for t in (_clean_soc_tag(_clean_entity_health_tag(
        _scrub_driver_tag(str(x)))) for x in (body.get("drivers") or [])) if t]
    drivers_str = PING_MARK if is_ping else ",".join(raw_drivers)[:2000]
    if not is_ping and _synthetic_test_profile(raw_drivers):
        # Provkörning, inte ett hus: lagra ingenting, så digest, statistik
        # och loggbegäranden aldrig ser den (2026-12-29). Svaret är ok så
        # testkörningen inte felar; källan stoppas med EW_TEST_INSTALL=1.
        return {"ok": True, "test_install": True}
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
            "INSERT INTO driver_snapshots (received_at, house, version, drivers, ts, savings, sanity) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                datetime.now(timezone.utc).isoformat(),
                house,
                version,
                # Anonymt livstecken (telemetrin av, smartbox/telemetry.py send_ping): bara ID + version
                drivers_str,
                _str_field(body, "ts", 64),
                _clean_savings(body.get("savings")),
                None if is_ping else _sanity_json(body.get("sanity")),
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
    # Inget mejl direkt: _new_install_tick skickar efter en timme, när
    # funnel/utrustning hunnit visa om användaren kommit igång eller fastnat.
    if switched_to_live:
        _notify_shadow_to_live(house, version, raw_drivers)
    return {"ok": True}


@app.post("/ingest/error")
async def ingest_error(request: Request):
    body = await request.json()
    house = _str_field(body, "house", 64)
    if _ingest_blocked(house):
        return {"ok": True, "blocked": True}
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


# ---- #986 Anonym felrapportering ---------------------------------------------------------------------------------
GL_RETENTION_DAYS = 90
GL_MAX_BODY = 8192
GL_MAX_FINDINGS = 30
GL_PER_ID_PER_DAY = 3            # klienten skickar en gång per dygn; lite marginal för omstarter
GL_NEW_IDS_PER_HOUR = 300        # skydd mot skräp: nya id:n per timme totalt
GL_EQUIPMENT = {"heat_pump", "spa", "solar", "battery", "ev", "lamps", "meter", "notify", "ha"}
GL_KEYS = {"id", "key", "findings", "equipment", "version", "price_area"}
_GL_ID = re.compile(r"^[0-9a-f]{32}$")
_GL_KEY = re.compile(r"^[0-9a-f]{64}$")
_GL_CODE = re.compile(r"^[a-z][a-z0-9_]{2,47}$")
_GL_VERSION = re.compile(r"^[0-9A-Za-z._+-]{0,40}$")
_GL_AREA = re.compile(r"^([A-Z0-9-]{2,8})?$")


def _gl_validate(body):
    """Exakt schemat ur #986, inget annat. (fel, rensad rapport)."""
    if not isinstance(body, dict) or not set(body) <= GL_KEYS or not {"id", "findings", "equipment", "version", "price_area"} <= set(body):
        return "schema", None
    if not isinstance(body["id"], str) or not _GL_ID.match(body["id"]):
        return "id", None
    if "key" in body and (not isinstance(body["key"], str) or not _GL_KEY.match(body["key"])):
        return "key", None
    f, eq = body["findings"], body["equipment"]
    if not isinstance(f, list) or len(f) > GL_MAX_FINDINGS:
        return "findings", None
    for x in f:
        if not isinstance(x, dict) or set(x) != {"code", "equipment"} or not isinstance(x["code"], str) \
                or not _GL_CODE.match(x["code"]) or x["equipment"] not in GL_EQUIPMENT:
            return "findings", None
    if not isinstance(eq, list) or len(eq) > len(GL_EQUIPMENT) or any(e not in GL_EQUIPMENT for e in eq):
        return "equipment", None
    if not isinstance(body["version"], str) or not _GL_VERSION.match(body["version"]):
        return "version", None
    if not isinstance(body["price_area"], str) or not _GL_AREA.match(body["price_area"]):
        return "price_area", None
    return None, {"findings": [{"code": x["code"], "equipment": x["equipment"]} for x in f],
                  "equipment": sorted(set(eq)), "version": body["version"], "price_area": body["price_area"]}


class _NoGlAccessLog(logging.Filter):
    """Ingen IP-loggning för felrapporterna: uvicorns åtkomstlogg skriver klientens adress."""
    def filter(self, record):
        args = record.args if isinstance(record.args, tuple) else ()
        return not any(isinstance(a, str) and a.startswith("/ingest/genomlysning") for a in args)


logging.getLogger("uvicorn.access").addFilter(_NoGlAccessLog())


@app.post("/ingest/genomlysning")
async def ingest_genomlysning(request: Request):
    """Anonym felrapport (#986). Läser aldrig klientens adress. Signatur: HMAC-SHA256 över råa kroppen med nyckeln
    som skickades i id:ts första rapport (tillit vid första kontakt). Okänt id utan nyckel: 409, klienten skickar
    nyckeln nästa gång."""
    raw = await request.body()
    if len(raw) > GL_MAX_BODY:
        return JSONResponse({"error": "too_large"}, status_code=413)
    try:
        body = json.loads(raw)
    except ValueError:
        return JSONResponse({"error": "json"}, status_code=422)
    err, clean = _gl_validate(body)
    if err:
        return JSONResponse({"error": err}, status_code=422)
    sig = request.headers.get("x-ew-signature") or ""
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat()
    with _db() as c:
        cutoff = (now_dt - timedelta(days=GL_RETENTION_DAYS)).isoformat()
        c.execute("DELETE FROM gl_reports WHERE received_at < ?", (cutoff,))
        c.execute("DELETE FROM gl_ids WHERE last_seen < ?", (cutoff,))
        row = c.execute("SELECT key FROM gl_ids WHERE id = ?", (body["id"],)).fetchone()
        if row:
            key = row[0]
        else:
            if "key" not in body:
                return JSONResponse({"error": "unknown_id"}, status_code=409)
            hour_ago = (now_dt - timedelta(hours=1)).isoformat()
            if c.execute("SELECT COUNT(*) FROM gl_ids WHERE first_seen >= ?", (hour_ago,)).fetchone()[0] >= GL_NEW_IDS_PER_HOUR:
                return JSONResponse({"error": "rate"}, status_code=429)
            key = body["key"]
        want = hmac.new(bytes.fromhex(key), raw, hashlib.sha256).hexdigest()
        if not _ct_eq(want, sig):
            return JSONResponse({"error": "signature"}, status_code=401)
        if not row:
            c.execute("INSERT INTO gl_ids (id, key, first_seen, last_seen) VALUES (?, ?, ?, ?)", (body["id"], key, now, now))
        day_ago = (now_dt - timedelta(days=1)).isoformat()
        if c.execute("SELECT COUNT(*) FROM gl_reports WHERE id = ? AND received_at >= ?",
                     (body["id"], day_ago)).fetchone()[0] >= GL_PER_ID_PER_DAY:
            return {"ok": True, "deduped": True}
        c.execute("UPDATE gl_ids SET last_seen = ? WHERE id = ?", (now, body["id"]))
        c.execute("INSERT INTO gl_reports (received_at, id, version, price_area, equipment, findings) VALUES (?, ?, ?, ?, ?, ?)",
                  (now, body["id"], clean["version"], clean["price_area"], json.dumps(clean["equipment"]),
                   json.dumps(clean["findings"])))
    return {"ok": True}


@app.get("/api/genomlysning")
async def genomlysning_groups(request: Request, days: int = 7):
    """Aggregerat per feltyp: antal hus (slumpade id:n) och utrustningstyp. Aldrig vilka id:n."""
    if not _token_ok(request):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    days = max(1, min(int(days), GL_RETENTION_DAYS))
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    houses, groups, versions = set(), {}, {}
    with _db() as c:
        rows = c.execute("SELECT id, version, findings FROM gl_reports WHERE received_at >= ? ORDER BY n",
                         (since,)).fetchall()
    for hid, version, findings in rows:
        houses.add(hid)
        try:
            items = json.loads(findings or "[]")
        except ValueError:
            items = []
        for x in items:
            k = (x.get("code"), x.get("equipment"))
            groups.setdefault(k, set()).add(hid)
            versions.setdefault(k, set()).add(version)
    out = [{"code": k[0], "equipment": k[1], "houses": len(v), "versions": sorted(versions[k])[-5:],
            "issue": 986}
           for k, v in groups.items()]
    out.sort(key=lambda g: (-g["houses"], g["code"]))
    return {"days": days, "houses_reporting": len(houses), "groups": out, "retention_days": GL_RETENTION_DAYS}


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


_EQUIPMENT_TAG_PREFIXES = ("heatpump:", "solar:", "battery:", "car:",
                           "charger:", "spa:", "meter:", "radiator:", "device:")


def _is_one_off_empty(tags, snapshots, first_seen, last_seen, now=None) -> bool:
    """Engångsinstallation, ärligt avskriven (veckokoll punkt 5, 2027-01-01).

    2026-12-30–2027-01-01 såg flottan ut att ha 168 versioner på 48 h och
    304 hus på 1.1009. Det var ingen versionspridning: det var tomma
    engångsstarter (provkörningar med färsk datamapp, nytt hus-id varje
    gång) som rapporterade exakt en gång — ingen utrustning, ingen ort,
    planner:waiting, skuggläge — och aldrig hördes igen. Autouppdatering
    kan aldrig nå dem: versionen saknade autouppdateringskoden, processen
    levde minuter och nattfönstret 02–05 kom aldrig. De skrivs därför av
    som engångsinstallationer i stället för att räknas som hus långt
    efter: rådata ligger kvar, antalet redovisas separat
    (one_off_written_off), och ett hus som återkommer eller får
    utrustning/ort slutar genast vara engång. Första rapporten från en
    riktig nyinstallation ser likadan ut, så avskrivning kräver dessutom
    samma tystnad som provkörningar (_is_trial: tyst ≥6 h)."""
    tags = set(tags or [])
    if snapshots != 1 or "planner:waiting" not in tags:
        return False
    if any(t.startswith("city:") or t.startswith(_EQUIPMENT_TAG_PREFIXES)
           for t in tags):
        return False
    if any(t.startswith("indoor:") and t != "indoor:none" for t in tags):
        return False
    return _is_trial(first_seen, last_seen, now=now)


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


# ---- Dubbelidentiteter: alias, bevisgrind och flaggning (punkt 3) -------------------------------
# Generiska fingeravtryck (battery:generic + meter:ha + ...) delas av många
# olika hus, så samma fingeravtryck ensamt bevisar ingenting. Automatisk
# sammanslagning kräver därför BÅDE ett specifikt fingeravtryck (minst 7
# delar, varav minst 3 sällsynta i flottan) OCH ett bevisat mönster:
#   a) exakt en sida är en utvecklingskopia (version "unknown") som kör
#      parallellt med det riktiga huset, eller
#   b) den gamla identiteten har tystnat (>= 7 dygn) och den nya dök upp
#      tidigast 36 h före det gamla tystnade (ominstallation).
# Två aktiva riktiga hus slås ALDRIG ihop automatiskt -- de flaggas för Emil.
_ALIAS_MIN_PARTS = 7
_ALIAS_MIN_RARE = 3
_last_alias_scan = None


def _alias_map(c) -> dict:
    """Aktiva alias {gammalt ID: kanoniskt ID}. Kedjor plattas vid länkning,
    men upplösningen tål ändå kedjor/cykler utan att hänga."""
    try:
        return {a: b for a, b in c.execute(
            "SELECT alias_house, canonical_house FROM house_aliases WHERE active = 1")}
    except Exception:
        return {}


def _canonical_house(amap: dict, house: str) -> str:
    seen = set()
    while house in amap and house not in seen:
        seen.add(house)
        house = amap[house]
    return house


def _link_house_alias(c, alias: str, canonical: str, reason: str,
                      created_by: str = "admin", fingerprint: str = "") -> dict:
    """Länka alias -> canonical. Rör inga andra rader; reversibelt via
    _unlink_house_alias. Det kanoniska huset måste vara känt, så mejl/digest
    alltid har ett riktigt hus att räkna på."""
    alias, canonical = str(alias or "").lower(), str(canonical or "").lower()
    if not _is_real_house(alias) or not _is_real_house(canonical):
        return {"ok": False, "error": "invalid_house"}
    if alias == canonical:
        return {"ok": False, "error": "same_house"}
    amap = _alias_map(c)
    canonical = _canonical_house(amap, canonical)
    if alias == canonical:
        return {"ok": False, "error": "same_house"}
    if not c.execute("SELECT 1 FROM known_houses WHERE house = ?", (canonical,)).fetchone():
        return {"ok": False, "error": "canonical_unknown"}
    if canonical in _blocked_set(c):
        return {"ok": False, "error": "canonical_blocked"}
    now = datetime.now(timezone.utc).isoformat()
    # Alias som pekade på det gamla ID:t pekas om till det kanoniska, så
    # ingen kedja uppstår. Själva aliasraden skrivs/återaktiveras.
    c.execute("UPDATE house_aliases SET canonical_house = ? WHERE canonical_house = ? AND active = 1",
              (canonical, alias))
    c.execute(
        "INSERT INTO house_aliases (alias_house, canonical_house, reason, fingerprint, "
        "created_at, created_by, active) VALUES (?, ?, ?, ?, ?, ?, 1) "
        "ON CONFLICT(alias_house) DO UPDATE SET canonical_house = excluded.canonical_house, "
        "reason = excluded.reason, fingerprint = excluded.fingerprint, "
        "created_at = excluded.created_at, created_by = excluded.created_by, active = 1",
        (alias, canonical, reason[:200], fingerprint[:500], now, created_by[:40]))
    c.execute("UPDATE duplicate_flags SET status = 'linked' WHERE "
              "(house_a = ? AND house_b = ?) OR (house_a = ? AND house_b = ?)",
              (alias, canonical, canonical, alias))
    return {"ok": True, "alias": alias, "canonical": canonical}


def _unlink_house_alias(c, alias: str) -> dict:
    alias = str(alias or "").lower()
    cur = c.execute("UPDATE house_aliases SET active = 0 WHERE alias_house = ? AND active = 1",
                    (alias,))
    return {"ok": bool(cur.rowcount), "alias": alias}


def _duplicate_scan(c, now: datetime | None = None) -> dict:
    """Hitta huspar med exakt samma specifika utrustningsfingeravtryck.
    Bevisat samma hus (se ovan) länkas automatiskt; resten flaggas öppet
    för Emil. Redan länkade par rörs inte."""
    import itertools
    now = now or datetime.now(timezone.utc)
    blocked = _blocked_set(c)
    latest = {}
    for house, version, drivers, received in c.execute(
            "SELECT house, version, drivers, received_at FROM driver_snapshots "
            "WHERE id IN (SELECT MAX(id) FROM driver_snapshots GROUP BY house)"):
        if _is_real_house(house) and house not in blocked and drivers and drivers != PING_MARK:
            latest[house] = (version, [d for d in drivers.split(",") if d], received)
    first = {h: t for h, t in c.execute("SELECT house, first_seen FROM known_houses")
             if _is_real_house(h)}
    amap = _alias_map(c)
    fps = {h: _fingerprint(v[1]) for h, v in latest.items()}
    freq: dict = {}
    for fp in fps.values():
        for tag in fp:
            freq[tag] = freq.get(tag, 0) + 1
    rare_cap = max(3, round(len(latest) * 0.02))
    by_fp: dict = {}
    for h, fp in fps.items():
        if len(fp) >= _ALIAS_MIN_PARTS:
            by_fp.setdefault(fp, []).append(h)
    linked, flagged = [], []
    for fp, houses in by_fp.items():
        rare = sum(1 for tag in fp if freq.get(tag, 0) <= rare_cap)
        for a, b in itertools.combinations(sorted(houses), 2):
            if _canonical_house(amap, a) == _canonical_house(amap, b):
                continue
            va, vb = latest[a][0], latest[b][0]
            dev_a = va in (None, "", "unknown")
            dev_b = vb in (None, "", "unknown")
            proof = None
            alias = canonical = None
            if rare >= _ALIAS_MIN_RARE and dev_a != dev_b:
                proof = "auto:devkopia-samma-fingeravtryck"
                alias, canonical = (a, b) if dev_a else (b, a)
            elif rare >= _ALIAS_MIN_RARE:
                # Ominstallation: en sida tyst >= 7 dygn, den andra aktiv och
                # dök upp tidigast 36 h före tystnaden.
                for old, new in ((a, b), (b, a)):
                    last_old = _parse_ts(latest[old][2] or "")
                    first_new = _parse_ts(first.get(new) or "")
                    last_new = _parse_ts(latest[new][2] or "")
                    if (last_old and first_new and last_new
                            and (now - last_old) >= timedelta(days=7)
                            and (now - last_new) <= timedelta(days=7)
                            and first_new >= last_old - _REINSTALL_OVERLAP):
                        proof = "auto:ominstallation-samma-fingeravtryck"
                        alias, canonical = old, new
                        break
            if proof:
                r = _link_house_alias(c, alias, canonical, proof, created_by="auto",
                                      fingerprint=",".join(sorted(fp)))
                if r.get("ok"):
                    amap[alias] = canonical
                    linked.append({"alias": alias[:8], "canonical": canonical[:8],
                                   "parts": len(fp), "rare_parts": rare, "reason": proof})
                    continue
            # Emils avfärdande (status='dismissed', olika hus) är ett beslut:
            # timskanningen får aldrig återöppna det. Samma för 'linked'.
            _prev = c.execute(
                "SELECT status FROM duplicate_flags WHERE house_a = ? AND house_b = ?",
                (a, b)).fetchone()
            c.execute(
                "INSERT INTO duplicate_flags (house_a, house_b, parts, rare_parts, "
                "first_seen, last_seen, status) VALUES (?, ?, ?, ?, ?, ?, 'open') "
                "ON CONFLICT(house_a, house_b) DO UPDATE SET parts = excluded.parts, "
                "rare_parts = excluded.rare_parts, last_seen = excluded.last_seen, "
                "status = CASE WHEN duplicate_flags.status IN ('linked', 'dismissed') "
                "THEN duplicate_flags.status ELSE 'open' END",
                (a, b, len(fp), rare, now.isoformat(), now.isoformat()))
            if not (_prev and _prev[0] in ("linked", "dismissed")):
                flagged.append({"a": a[:8], "b": b[:8], "parts": len(fp), "rare_parts": rare})
    return {"linked": linked, "flagged": flagged}


def _alias_scan_tick(now: datetime | None = None) -> dict | None:
    """Skanna högst en gång i timmen (från nyinstallationsloopen)."""
    global _last_alias_scan
    now = now or datetime.now(timezone.utc)
    if _last_alias_scan and (now - _last_alias_scan) < timedelta(hours=1):
        return None
    _last_alias_scan = now
    with _db() as c:
        return _duplicate_scan(c, now)


@app.get("/api/house-aliases")
async def house_aliases_api(request: Request):
    if not _token_ok(request):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    with _db() as c:
        aliases = [{"alias": a[:8], "canonical": b[:8], "reason": r, "created_at": t,
                    "created_by": by, "active": bool(act)}
                   for a, b, r, t, by, act in c.execute(
                       "SELECT alias_house, canonical_house, reason, created_at, "
                       "created_by, active FROM house_aliases ORDER BY created_at")]
        flags = [{"a": a[:8], "b": b[:8], "parts": p, "rare_parts": rp,
                  "first_seen": f, "last_seen": l}
                 for a, b, p, rp, f, l in c.execute(
                     "SELECT house_a, house_b, parts, rare_parts, first_seen, last_seen "
                     "FROM duplicate_flags WHERE status = 'open' ORDER BY last_seen DESC")]
    return {"aliases": aliases, "duplicate_flags": flags}


@app.post("/api/house-alias")
async def house_alias_link(request: Request):
    """Manuell länkning/avlänkning (Emils beslut). Token krävs; fulla
    16-teckens ID:n, svaret visar bara prefix som övriga adminvyer."""
    if not _token_ok(request):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    body = await request.json()
    with _db() as c:
        if body.get("unlink"):
            r = _unlink_house_alias(c, _str_field(body, "alias", 64))
        else:
            r = _link_house_alias(c, _str_field(body, "alias", 64),
                                  _str_field(body, "canonical", 64),
                                  _str_field(body, "reason", 200) or "manuell",
                                  created_by=_admin_name(request) or "admin")
    if not r.get("ok"):
        return JSONResponse(r, status_code=400)
    return {"ok": True, "alias": r["alias"][:8],
            "canonical": (r.get("canonical") or "")[:8]}



@app.get("/api/house-blocks")
async def house_blocks_api(request: Request):
    if not _token_ok(request):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    with _db() as c:
        blocks = [{"house": h[:8], "reason": r, "created_at": t, "created_by": by,
                   "active": bool(act), "dropped": d, "last_dropped_at": ld}
                  for h, r, t, by, act, d, ld in c.execute(
                      "SELECT house, reason, created_at, created_by, active, "
                      "dropped, last_dropped_at FROM blocked_houses "
                      "ORDER BY created_at")]
    return {"blocked_houses": blocks}


@app.post("/api/house-block")
async def house_block(request: Request):
    """Blockera/avblockera ett spökhus automatiska telemetri (Emils beslut).
    Token krävs; fullt 16-teckens ID, svaret visar bara prefix."""
    if not _token_ok(request):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    body = await request.json()
    with _db() as c:
        if body.get("unblock"):
            r = _unblock_house(c, _str_field(body, "house", 64))
        else:
            r = _block_house(c, _str_field(body, "house", 64),
                             _str_field(body, "reason", 200) or "manuell",
                             created_by=_admin_name(request) or "admin")
    if not r.get("ok"):
        return JSONResponse(r, status_code=400)
    return {"ok": True, "house": r["house"][:8]}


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
        amap = _alias_map(c)
        blocked = _blocked_set(c)
        reports = {}
        for house, received, version, mode, steps, commands, scan, approve in c.execute(
                "SELECT house, received_at, version, mode, steps, commands, scan, approve FROM funnel_reports"):
            if not _is_real_house(house) or house in blocked:
                continue
            try:
                canon = _canonical_house(amap, house)
                if canon in reports and house != canon:
                    continue        # kanoniska husets rapport vinner, alias dubblerar inte
                reports[canon] = {"received_at": received, "version": version, "mode": mode,
                                  "steps": json.loads(steps or "{}"), "commands": json.loads(commands or "{}"),
                                  "scan": _clean_scan(json.loads(scan)) if scan else None,
                                  "approve": _clean_approve(json.loads(approve)) if approve else None}
            except ValueError:
                continue
        # Senaste snapshot per hus (alla tider): aktivitet, version, läge ur taggarna
        latest, snapshot_counts = {}, {}
        for house, version, drivers, received, sanity in c.execute(
                "SELECT house, version, drivers, received_at, sanity FROM driver_snapshots ORDER BY id"):
            if _is_real_house(house) and house not in blocked and drivers != PING_MARK:
                canon = _canonical_house(amap, house)
                snapshot_counts[canon] = snapshot_counts.get(canon, 0) + 1
                if canon in latest and house != canon:
                    latest[canon]["last_seen"] = max(latest[canon]["last_seen"], received)
                    continue
                latest[canon] = {"version": version, "drivers": drivers or "", "last_seen": received,
                                 "sanity": _parse_sanity(sanity)}
        # Första nästa-steg-visningen och första planner:connected per
        # kanoniskt hus ur snapshot-historiken (aktiveringsmätning punkt 7).
        next_step_first, connected_first = {}, {}
        for house, drivers, received in c.execute(
                "SELECT house, drivers, received_at FROM driver_snapshots ORDER BY id"):
            if not _is_real_house(house) or house in blocked or not drivers:
                continue
            canon = _canonical_house(amap, house)
            if "planner:next_step_shown" in drivers and canon not in next_step_first:
                next_step_first[canon] = received
            if "planner:connected" in drivers and canon not in connected_first:
                connected_first[canon] = received
        first = {}
        for h, t in c.execute("SELECT house, first_seen FROM known_houses"):
            if _is_real_house(h) and h not in blocked:
                canon = _canonical_house(amap, h)
                first[canon] = min(first.get(canon) or t, t)
        vfirst = {v: t for v, t in c.execute(
            "SELECT version, min(received_at) FROM driver_snapshots WHERE version IS NOT NULL GROUP BY version")}
        # Engångsinstallationer skrivs av ärligt (se _is_one_off_empty):
        # de räknas varken som hus, mätta hus eller versionspridning,
        # men antalet redovisas separat i svaret.
        one_off = [h for h, info in latest.items()
                   if _is_one_off_empty(
                       {t.strip() for t in info["drivers"].split(",") if t.strip()},
                       snapshot_counts.get(h, 0), first.get(h) or info["last_seen"],
                       info["last_seen"], now=now)]
        for h in one_off:
            latest.pop(h, None)
            reports.pop(h, None)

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

    scan_out = {"houses_with_scan": sum(1 for r in reports.values() if r.get("scan") is not None),
                "houses_empty_scan": sum(1 for r in reports.values()
                                         if r.get("scan") is not None and not r["scan"]["roles"]
                                         and r["scan"].get("complete") is not False),
                "houses_incomplete_scan": sum(1 for r in reports.values()
                                              if (r.get("scan") or {}).get("complete") is False),
                "role_houses": {role: sum(1 for r in reports.values()
                                          if (r.get("scan") or {}).get("roles", {}).get(role))
                                for role in FUNNEL_SCAN_ROLES},
                # #1018: hittad men okänd per roll, prioriterad lista över
                # vilken drivrutin som ska byggas härnäst. Bara roll+antal
                # hus/enheter — märkesnamn väntar fingeravtrycksdelningen.
                "unknown_by_role": sorted(
                    ({"role": role, "label": FUNNEL_SCAN_LABELS[role],
                      "houses": sum(1 for r in reports.values()
                                    if (r.get("scan") or {}).get("unknown", {}).get(role)),
                      "devices": sum((r.get("scan") or {}).get("unknown", {}).get(role, 0)
                                     for r in reports.values())}
                     for role in FUNNEL_SCAN_ROLES),
                    key=lambda x: (-x["houses"], -x["devices"], x["role"]))}
    commands_out = {}
    for r in reports.values():
        for typ, row in r["commands"].items():
            agg = commands_out.setdefault(typ, {o: 0 for o in FUNNEL_OUTCOMES})
            for outcome in FUNNEL_OUTCOMES:
                agg[outcome] += int(row.get(outcome) or 0)
    for agg in commands_out.values():
        # skipped_offline skickades aldrig (entiteten offline) - räknas inte som skickat
        agg["sent"] = sum(agg[o] for o in ("confirmed", "rejected", "timeout"))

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
                "mode": _effective_mode(
                    tags, (r or {}).get("mode") or (
                        "shadow" if "mode:shadow" in tags else
                        "sharp" if "mode:sharp" in tags else None)),
                "version": ver or None,
            })
    silent.sort(key=lambda x: -x["silent_days"])
    # Veckolistan (punkt 1+3): hus vars senaste snapshot bär en
    # rimlighetsflagga. Bara husprefix + flaggetiketter, som tysta hus.
    weekly_attention = []
    sanity_counts = {}
    for house, info in latest.items():
        flags = info.get("sanity") or []
        if not flags:
            continue
        for row in flags:
            sanity_counts[row["flag"]] = sanity_counts.get(row["flag"], 0) + 1
        weekly_attention.append({
            "house": house[:8], "version": info["version"] or None,
            "last_seen": info["last_seen"],
            "flags": [{"role": r["role"], "flag": r["flag"],
                       "label": SANITY_LABELS.get(r["flag"], r["flag"])}
                      for r in flags],
        })
    weekly_attention.sort(key=lambda x: x["last_seen"] or "", reverse=True)
    # SOC-mål/ready-by/planner-läge ur senaste snapshot per hus
    # (veckokoll punkt 6+7): räknetal per tagg, aldrig husdata.
    soc_counts, ready_by_counts, planner_counts = {}, {}, {}
    for info in latest.values():
        for tag in {t.strip() for t in info["drivers"].split(",") if t.strip()}:
            if tag.startswith("soc_target:"):
                soc_counts[tag] = soc_counts.get(tag, 0) + 1
            elif tag.startswith("ready_by:"):
                ready_by_counts[tag] = ready_by_counts.get(tag, 0) + 1
            elif tag.startswith("planner:"):
                planner_counts[tag] = planner_counts.get(tag, 0) + 1
    # Aktivering efter nästa-steg-kortet: hus som sett kortet och
    # därefter först syns som planner:connected. Den skarpa siffran
    # (första planeraranropet) räknas i kundportalen ur planner-DB:n;
    # här är det telemetrins proxy, märkt som det.
    shown_houses = len(next_step_first)
    activated_after = sum(
        1 for h, t in next_step_first.items()
        if connected_first.get(h) and connected_first[h] > t)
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
        "scan": scan_out,
        # Godkänn-telemetri punkt 5: hus som sett kortet, tryckt, och
        # sett osäkra enheter — så godkänn-steget går att följa upp.
        "approve": {
            "houses_shown": sum(1 for r in reports.values()
                                if (r.get("approve") or {}).get("approve_shown")),
            "houses_clicked": sum(1 for r in reports.values()
                                  if (r.get("approve") or {}).get("approve_clicked")),
            "houses_uncertain_shown": sum(
                1 for r in reports.values()
                if (r.get("approve") or {}).get("uncertain_shown")),
        },
        "silent_houses": silent[:100],
        "weekly_attention": weekly_attention[:200],
        "sanity_counts": sanity_counts,
        "soc_target_counts": soc_counts,
        "ready_by_counts": ready_by_counts,
        "planner_counts": planner_counts,
        "planner_next_step": {
            "shown_houses": shown_houses,
            "connected_after_shown": activated_after,
            "activation_pct": (round(100 * activated_after / shown_houses)
                               if shown_houses else None),
        },
        "versions_active": versions,
        "one_off_written_off": len(one_off),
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
        amap = _alias_map(c)
        blocked = _blocked_set(c)
        known = [r[0] for r in c.execute("SELECT house FROM known_houses")
                 if r[0] not in blocked]
        rows = c.execute(
            "SELECT house, version, drivers, received_at, savings, sanity FROM driver_snapshots WHERE received_at >= ? ORDER BY id", (since,)).fetchall()
        first = {}
        for r in c.execute("SELECT house, first_seen FROM known_houses"):
            if not _is_real_house(r[0]) or r[0] in blocked:
                continue
            canon = _canonical_house(amap, r[0])
            first[canon] = min(first.get(canon) or r[1], r[1])
        errs = {}
        # Bara fel som fortfarande uppstår: motorn rapporterar ett kvarstående fel en gång i timmen
        # (smartbox/telemetry.py ERROR_REPEAT), så det som inte setts på 75 minuter har upphört
        recent = (datetime.now(timezone.utc) - timedelta(minutes=75)).isoformat()
        for h, ver, mod, et in c.execute("SELECT DISTINCT house, version, module, error_type FROM errors WHERE received_at >= ?", (recent,)):
            if et in ENV_ERROR_TYPES or h in blocked:      # miljöfel/spökhus, inte ett fel hos oss
                continue
            errs.setdefault(_canonical_house(amap, h), []).append((ver, f"{mod}: {et}"))
    latest, last_seen, saved, sanity_by_house = {}, {}, {}, {}
    for house, version, drivers, at, sv, sanity_raw in rows:
        if not _is_real_house(house) or house in blocked:
            continue
        canon = _canonical_house(amap, house)
        is_alias = canon != house
        if sv and not (is_alias and canon in saved):
            try:                # senaste kända besparing: startrapporten saknar den
                saved[canon] = json.loads(sv)
            except ValueError:
                pass
        # Det kanoniska husets egen senaste rapport vinner över aliasets
        # (en devkopia med version "unknown" ska inte skriva över det
        # riktiga husets version/utrustning), men aliaset räknas som
        # aktivitet för samma hus.
        if not (is_alias and canon in latest):
            latest[canon] = (version, [_scrub_driver_tag(d) for d in (drivers or "").split(",") if d and d != PING_MARK],
                             drivers == PING_MARK)
            if drivers != PING_MARK:
                sanity_by_house[canon] = _parse_sanity(sanity_raw)
        last_seen[canon] = max(last_seen.get(canon) or at, at)
    trials = [h for h in latest if _is_trial(first.get(h) or "", last_seen.get(h) or "")]
    for h in trials:                                    # kortlivade testkörningar räknas inte som hus
        latest.pop(h)
    empty_starts = [h for h in latest
                    if _empty_start_profile(latest[h][1])]
    for h in empty_starts:                              # tomma starter ar inga anvandare
        latest.pop(h)
    # Engångsinstallationer (se _is_one_off_empty): total_known och
    # new_last_7d räknade dem som kända/nya hus — 727 tomma
    # engångsstarter 2026-12-27–2027-01-01 blåste upp båda. Räknas över
    # hela historiken (inte bara ACTIVE_DAYS-fönstret ovan), annars
    # återkommer de i total_known när fönstret passerat.
    one_off = set()
    with _db() as c:
        for _house, _drivers, _at in c.execute(
                "SELECT house, drivers, received_at FROM driver_snapshots "
                "WHERE house IN (SELECT house FROM driver_snapshots "
                "GROUP BY house HAVING COUNT(*) = 1)"):
            if not _is_real_house(_house) or _drivers == PING_MARK:
                continue
            _canon = _canonical_house(amap, _house)
            if _canon != _house:
                continue        # alias till riktigt hus är ingen engång
            if _is_one_off_empty(
                    {t.strip() for t in (_drivers or "").split(",") if t.strip()},
                    1, first.get(_canon) or _at, _at):
                one_off.add(_canon)
    merged = _merge_reinstalls(latest, first, last_seen)
    # När varje version först sågs (hos något hus): de som dök upp inom 2 dygn från den nyaste räknas som aktuella
    with _db() as c:
        vfirst = {v: t for v, t in c.execute("SELECT version, min(received_at) FROM driver_snapshots WHERE version IS NOT NULL GROUP BY version")}
        egroups = {}
        recent48 = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat()
        for h, ver, mod, et, rec in c.execute("SELECT house, version, module, error_type, received_at FROM errors WHERE received_at >= ?", (recent48,)):
            if not _is_real_house(h) or h in blocked or et in ENV_ERROR_TYPES:
                continue
            g = egroups.setdefault(f"{mod}: {et}", {"key": f"{mod}: {et}", "houses": set(), "versions": set(), "last": rec, "reports": 0})
            g["houses"].add(_canonical_house(amap, h)); g["versions"].add(ver or "okänd"); g["reports"] += 1; g["last"] = max(g["last"], rec)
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
                                 or _effective_mode(latest[h][1], "sharp") == "shadow"
                                 and "mode:sharp" in latest[h][1]
                                 else False if "mode:sharp" in latest[h][1] else None,
                       "ping_only": latest[h][2],     # bara anonymt livstecken (telemetrin av): ID + version
                       # Rimlighetsflaggor för veckokollen (roll+flagga, äldre hus = tom lista)
                       "sanity": sanity_by_house.get(h) or [],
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
    # Tomma engangsstarter (en rapport, tom profil) ar inga kanda hus.
    # Ett tomt hus som aterkommer ar en riktig anvandare som fastnat i
    # onboardingen: kant/nytt, men inte aktivt (poppas ur latest ovan).
    with _db() as c:
        empty_ever = {
            _canonical_house(amap, h)
            for h, drv in c.execute(
                "SELECT house, drivers FROM driver_snapshots WHERE id IN "
                "(SELECT MAX(id) FROM driver_snapshots GROUP BY house "
                "HAVING COUNT(*) = 1)")
            if _is_real_house(h) and _empty_start_profile(
                [d for d in (drv or "").split(",") if d])}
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
        "empty_starts": len(empty_starts),
        "empty_known": len(empty_ever),
        "suspected_duplicates": dups,
        "active_days": ACTIVE_DAYS,
        "total_known": len({_canonical_house(amap, h) for h in known
                            if _is_real_house(h)} - empty_ever - one_off)
                       - sum(len(v) for v in merged.values()),
        "one_off_written_off": len(one_off),
        "new_last_7d": sum(1 for h, f in first.items()
                           if f >= week and h not in empty_ever
                           and h not in one_off)
                       - sum(1 for v in merged.values() for o in v if (first.get(o) or "") >= week),
        "house_aliases": len(amap),
        "blocked_houses": len(blocked),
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
        amap = _alias_map(c)
        blocked = _blocked_set(c)
        for rec, house, version, module, et in c.execute(
                "SELECT received_at, house, version, module, error_type FROM errors WHERE received_at >= ? ORDER BY id", (since,)):
            if not _is_real_house(house) or house in blocked or et in ENV_ERROR_TYPES:
                continue
            g = groups.setdefault(f"{module}: {et}", {"module": module, "error_type": et, "houses": set(), "versions": set(),
                                                      "first": rec, "last": rec, "count": 0, "support": ""})
            g["houses"].add(_canonical_house(amap, house))
            g["versions"].add(version or "okänd")
            g["last"] = rec
            g["count"] += 1
        # Senaste supportutdraget per (module, error_type), utan hus-ID i svaret
        for module, et, support in c.execute(
                "SELECT module, error_type, support FROM error_support "
                "WHERE received_at >= ? AND house NOT IN "
                "(SELECT house FROM blocked_houses WHERE active = 1) "
                "ORDER BY id DESC",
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
# Homey-appens "Skicka logg": användaren trycker själv, loggen lagras
# 30 dagar så koden hinner användas, raderas sedan automatiskt.
HOMEY_LOG_TTL_DAYS = 30
HOMEY_LOG_MAX_CHARS = 200000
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
        if not conn.execute("SELECT 1 FROM support_bundles WHERE ref = ?", (ref,)).fetchone() \
                and not conn.execute("SELECT 1 FROM ha_support_snapshots WHERE ref = ?", (ref,)).fetchone() \
                and not conn.execute("SELECT 1 FROM ha_support_cases WHERE ref = ?", (ref,)).fetchone():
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


def _report_fields(body: dict, homey: bool = False) -> tuple:
    """Felrapportens frivilliga fält, sanerade igen här (andra lagret):
    meddelande/kontext som loggen, kontakt behålls utan personnummer/
    nycklar. Returnerar (message, contact, context)."""
    scrub = log_scrub.scrub_homey_log if homey else log_scrub.scrub
    message = scrub(str(body.get("message") or "")[:2000]).strip()
    context = scrub(str(body.get("context") or "")[:1000]).strip()
    contact = log_scrub.scrub_contact(str(body.get("contact") or ""))
    return message, contact, context


@app.post("/ingest/support-bundle")
async def ingest_support_bundle(request: Request):
    """Felsökningsinfo som användaren själv skickat (knappen Skicka felsökningsinfo), eller den fullständiga loggen när
    huset svarar på en begäran (request_id). Saneras igen här (skydd i två lager), sparas i 7 dagar och får en referens.
    Ingen annan än administratörerna kan läsa den. En begäran kan bara fyllas av samma hus, och bara en gång."""
    from datetime import timedelta
    body = await request.json()
    if not isinstance(body, dict):
        return JSONResponse({"error": "ogiltig begäran"}, status_code=400)
    text = log_scrub.scrub(str(body.get("text") or "")[:400000])
    message, contact, context = _report_fields(body)
    # Loggen följer bara med användarens samtycke: en rapport utan
    # logg (bara meddelande/felkontext) är giltig, en helt tom är det inte.
    if not text.strip() and not message and not context:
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
        _prune_support_bundles(c, now)
        ref = _new_ref(c)
        source = _str_field(body, "source", 16)
        c.execute("INSERT INTO support_bundles (ref, received_at, house, version, text, source, message, contact, context) "
                  "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                  (ref, now.isoformat(), house, _str_field(body, "version", 64), text,
                   source if source in ("wd", "app") else "", message, contact, context))
        if rid is not None:
            c.execute("UPDATE log_requests SET status = 'fulfilled', ref = ? WHERE id = ?", (ref, rid))
            c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)",
                      (now.isoformat(), "(huset)", "log-request", f"{house[:8]} skickad {ref}"[:200]))
    return {"ok": True, "ref": ref, "expires_days": BUNDLE_TTL_DAYS}


@app.post("/ingest/homey-log")
async def ingest_homey_log(request: Request):
    """Homey-appens "Skicka logg": användaren har sett exakt texten
    (inklusive enhetsnamn) och tryckt själv — aldrig automatiskt.
    Saneras igen här (nycklar/lösenord/e-post/koordinater/IP bort,
    enhetsnamn/driver/värden kvar), lagras 30 dagar i support_bundles
    med source='homey' och får en EW-referens som appen visar.
    Bara administratörerna kan läsa den (/api/bundle, /admin/logs).
    Tak: 200 000 tecken, 10/timme per hus, 20/timme per IP."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "ogiltig begäran"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "ogiltig begäran"}, status_code=400)
    raw = body.get("text")
    if raw is not None and not isinstance(raw, str):
        return JSONResponse({"error": "ogiltig begäran"}, status_code=400)
    raw = raw or ""
    if len(raw) > HOMEY_LOG_MAX_CHARS:
        return JSONResponse({"error": "loggen är för stor"}, status_code=413)
    text = log_scrub.scrub_homey_log(raw)
    message, contact, context = _report_fields(body, homey=True)
    # Utan logg-samtycke skickas bara meddelande/felkontext; helt tomt nekas.
    if not text.strip() and not message and not context:
        return JSONResponse({"error": "tom logg"}, status_code=400)
    house = _str_field(body, "house", 64).lower()
    if not _hex_id(house, 16):
        house = "homey"          # telemetri av: gemensam markör, inget nytt ID
    version = _str_field(body, "version", 64)
    if not version.startswith("homey-"):
        version = "homey-unknown"
    now_ts = datetime.now(timezone.utc).timestamp()
    if not ingest_allowed("/ingest/homey-log", house, now_ts) \
            or not ingest_allowed("/ingest/homey-log-ip", _client_ip(request), now_ts):
        return JSONResponse({"error": "för många loggar, försök igen senare"}, status_code=429)
    now = datetime.now(timezone.utc)
    with _db() as c:
        _prune_support_bundles(c, now)
        ref = _new_ref(c)
        c.execute("INSERT INTO support_bundles (ref, received_at, house, version, text, source, message, contact, context) "
                  "VALUES (?, ?, ?, ?, ?, 'homey', ?, ?, ?)",
                  (ref, now.isoformat(), house, version, text, message, contact, context))
        c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)",
                  (now.isoformat(), "(huset)", "homey-log", f"{house[:8]} skickad {ref}"[:200]))
    return {"ok": True, "ref": ref, "expires_days": HOMEY_LOG_TTL_DAYS}


@app.get("/api/bundle")
async def bundle(request: Request, ref: str = ""):
    """En skickad felsökningslogg via referensen, för administratörerna. Varje uppslag loggas med vem som tittade."""
    admin = _admin_name(request)
    if ADMINS and admin is None:
        return JSONResponse({"error": "forbidden"}, status_code=403)
    ref = ref.strip().upper()
    with _db() as c:
        row = c.execute("SELECT received_at, house, version, text, source, message, contact, context "
                        "FROM support_bundles WHERE ref = ?", (ref,)).fetchone()
        c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)",
                  (datetime.now(timezone.utc).isoformat(), admin or "(utan nyckel)", "bundle", f"{ref} ({'hittad' if row else 'saknas'})"[:200]))
    if not row:
        return JSONResponse({"error": "finns inte (eller har gått ut)"}, status_code=404)
    return {"ref": ref, "received_at": row[0], "house": (row[1] or "")[:8], "version": row[2], "text": row[3],
            "source": row[4] or "", "message": row[5] or "", "contact": row[6] or "", "context": row[7] or ""}


HA_REQUEST_TTL_HOURS = 24


def _ha_grant_until(c, house: str, now: datetime):
    """Åtkomstens slut för huset om den fortfarande gäller, annars None."""
    row = c.execute("SELECT until FROM ha_support_grants WHERE house = ?", (house,)).fetchone()
    if not row or not row[0]:
        return None
    try:
        until = datetime.fromisoformat(str(row[0]).replace("Z", "+00:00"))
    except ValueError:
        return None
    if until.tzinfo is None:
        until = until.replace(tzinfo=timezone.utc)
    return until if until > now else None


def _clean_ha_snapshot(text: str) -> str:
    """Andra lagret före lagring: hemligheter, adresser och koordinater bort, men
    entitets-ID:n och namn kvar (ägaren har godkänt dem, de är felsökningen)."""
    import re
    t = str(text or "")[:400000]
    t = re.sub(r"(?i)\b(Bearer|Token|Basic)\s+[A-Za-z0-9._~+/=-]{8,}", r"\1 <hemlighet>", t)
    t = re.sub(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]+)?", "<hemlighet>", t)
    t = re.sub(r"\b(?:ghp_|gho_|github_pat_|sk-|xox[abp]-|AKIA)[A-Za-z0-9_-]{8,}\b", "<hemlighet>", t)
    t = re.sub(r"(?i)\b(pass(?:word|wd)?|lösen(?:ord)?|token|secret|api[_-]?key|access[_-]?key|"
               r"private[_-]?key|pin|client[_-]?secret|refresh[_-]?token|cookie|session)"
               r"(\s*[=:]\s*|\"\s*:\s*\")([^\s,;\"'&}]+)", r"\1\2<dolt>", t)
    t = re.sub(r"\b[a-z][a-z0-9+.-]{0,30}://[^\s\"'<>)]{1,500}", "<adress>", t)
    t = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?\b", "<ip>", t)
    t = re.sub(r"[^\s@]{1,64}@[^\s@]{1,255}", "<e-post>", t)
    t = re.sub(r"\b[0-9a-f]{32,}\b", "<hemlighet>", t, flags=re.I)
    # Känsliga domäner ska redan vara borta från huset; ta bort raderna här också.
    _sensitive = ("person.", "device_tracker.", "zone.", "camera.", "lock.",
                  "alarm_control_panel.", "calendar.", "todo.", "notify.", "tts.",
                  "stt.", "conversation.", "assist_satellite.", "image.", "siren.")
    t = "\n".join(ln for ln in t.splitlines() if not ln.lstrip().startswith(_sensitive))
    return t


@app.post("/api/ha-support/grant")
async def ha_support_grant(request: Request):
    """Huset registrerar ägarens supportåtkomst (until) eller återkallelse (until=null).
    Längst 7 dygn framåt godtas, så en trasig klocka inte ger evig åtkomst."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "ogiltig begäran"}, status_code=400)
    house = str(body.get("house") or "").strip().lower()
    if not _hex_id(house, 16):
        return JSONResponse({"error": "ogiltigt hus"}, status_code=400)
    now = datetime.now(timezone.utc)
    until_raw = body.get("until")
    until = None
    if until_raw is not None:
        try:
            until = datetime.fromisoformat(str(until_raw).replace("Z", "+00:00"))
        except ValueError:
            return JSONResponse({"error": "ogiltig tid"}, status_code=400)
        if until.tzinfo is None:
            until = until.replace(tzinfo=timezone.utc)
        if until <= now or until > now + timedelta(days=7, hours=1):
            return JSONResponse({"error": "åtkomst kan ges i högst 7 dygn"}, status_code=400)
    with _db() as c:
        if until is None:
            c.execute("DELETE FROM ha_support_grants WHERE house = ?", (house,))
            c.execute("UPDATE ha_support_requests SET status = 'revoked' WHERE house = ? AND status = 'pending'",
                      (house,))
        else:
            c.execute("INSERT INTO ha_support_grants (house, until, updated_at) VALUES (?, ?, ?) "
                      "ON CONFLICT(house) DO UPDATE SET until = excluded.until, updated_at = excluded.updated_at",
                      (house, until.isoformat(), now.isoformat()))
        c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)",
                  (now.isoformat(), "(huset)", "ha-support",
                   f"{house[:8]} {'åtkomst till ' + until.isoformat()[:16] if until else 'återkallad'}"[:200]))
    return {"ok": True, "until": until.isoformat() if until else None}


def _mail_ha_support_case(ref: str, house: str, version: str, until: datetime, description: str) -> bool:
    """Ärendemail till supporten med felbeskrivning + supportkod. False om SMTP
    saknas/felar — UI:t säger det då ärligt i stället för att låtsas att det skickats."""
    if not (SMTP_HOST and ALERT_EMAIL_TO):
        return False
    try:
        msg = MIMEText(
            f"Nytt supportärende {ref}\n\n"
            f"Felbeskrivning från användaren:\n{description or '(ingen beskrivning)'}\n\n"
            f"Hus (hash): {house}\nVersion: {version}\n"
            f"Läsåtkomst till Home Assistant gäller till: {until.isoformat()}\n\n"
            f"Begär ögonblicksbild i /admin/logs med husets första 8 tecken ({house[:8]}). "
            f"Ingen HA-token finns i ärendet — huset läser lokalt och skickar bara bilden.\n")
        msg["Subject"] = f"🛟 Supportärende {ref}"
        msg["From"] = SMTP_FROM
        msg["To"] = ALERT_EMAIL_TO
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as s:
            s.starttls()
            if SMTP_USER:
                s.login(SMTP_USER, SMTP_PASSWORD)
            s.send_message(msg)
        return True
    except Exception as e:
        print(f"❌ Kunde inte maila supportärende {ref}: {e}")
        return False


@app.post("/api/ha-support/case")
async def ha_support_case(request: Request):
    """Variant A: huset öppnar ett supportärende. Registrerar åtkomsten (max 7 dygn),
    skapar supportkoden och mailar ärendet. Beskrivningen saneras som snapshoten."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "ogiltig begäran"}, status_code=400)
    house = str(body.get("house") or "").strip().lower()
    if not _hex_id(house, 16):
        return JSONResponse({"error": "ogiltigt hus"}, status_code=400)
    now = datetime.now(timezone.utc)
    try:
        until = datetime.fromisoformat(str(body.get("until") or "").replace("Z", "+00:00"))
    except ValueError:
        return JSONResponse({"error": "ogiltig tid"}, status_code=400)
    if until.tzinfo is None:
        until = until.replace(tzinfo=timezone.utc)
    if until <= now or until > now + timedelta(days=7, hours=1):
        return JSONResponse({"error": "åtkomst kan ges i högst 7 dygn"}, status_code=400)
    description = _clean_ha_snapshot(str(body.get("description") or ""))[:2000]
    version = _str_field(body, "version", 64)
    with _db() as c:
        c.execute("DELETE FROM ha_support_cases WHERE until < ?", (now.isoformat(),))
        ref = _new_ref(c)
        c.execute("INSERT INTO ha_support_grants (house, until, updated_at) VALUES (?, ?, ?) "
                  "ON CONFLICT(house) DO UPDATE SET until = excluded.until, updated_at = excluded.updated_at",
                  (house, until.isoformat(), now.isoformat()))
        c.execute("INSERT INTO ha_support_cases (ref, created_at, house, version, until, description, mail_sent) "
                  "VALUES (?, ?, ?, ?, ?, ?, 0)",
                  (ref, now.isoformat(), house, version, until.isoformat(), description))
        c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)",
                  (now.isoformat(), "(huset)", "ha-support",
                   f"{house[:8]} ärende {ref} till {until.isoformat()[:16]}"[:200]))
    mail_sent = _mail_ha_support_case(ref, house, version, until, description)
    if mail_sent:
        with _db() as c:
            c.execute("UPDATE ha_support_cases SET mail_sent = 1 WHERE ref = ?", (ref,))
    return {"ok": True, "ref": ref, "until": until.isoformat(), "mail_sent": mail_sent}


@app.post("/api/ha-support/request")
async def create_ha_support_request(request: Request):
    """En administratör ber om en HA-ögonblicksbild. Bara om ägaren gett åtkomst som
    fortfarande gäller — annars 409 och ingenting skrivs som begäran."""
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
        matches = [str(r[0]).lower() for r in c.execute(
            "SELECT house FROM known_houses WHERE lower(house) LIKE ?", (prefix + "%",))]
        if len(matches) != 1:
            return JSONResponse({"error": "flera hus har samma början" if len(matches) > 1 else "okänt hus"},
                                status_code=409 if len(matches) > 1 else 404)
        house = matches[0]
        until = _ha_grant_until(c, house, now)
        if not until:
            c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)",
                      (now.isoformat(), admin or "(utan nyckel)", "ha-support",
                       f"{prefix} begärd utan aktiv åtkomst"[:200]))
            return JSONResponse({"error": "ingen aktiv supportåtkomst för huset — be ägaren ge åtkomst i appen"},
                                status_code=409)
        c.execute("UPDATE ha_support_requests SET status = 'expired' WHERE status = 'pending' AND created_at < ?",
                  ((now - timedelta(hours=HA_REQUEST_TTL_HOURS)).isoformat(),))
        row = c.execute("SELECT id FROM ha_support_requests WHERE house = ? AND status = 'pending' "
                        "ORDER BY id DESC LIMIT 1", (house,)).fetchone()
        if row:
            return {"ok": True, "id": row[0], "already": True, "until": until.isoformat()}
        cur = c.execute("INSERT INTO ha_support_requests (created_at, house, admin, status, ref) "
                        "VALUES (?, ?, ?, 'pending', '')", (now.isoformat(), house, admin or "(utan nyckel)"))
        c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)",
                  (now.isoformat(), admin or "(utan nyckel)", "ha-support", f"{prefix} ögonblicksbild begärd"[:200]))
        return {"ok": True, "id": cur.lastrowid, "already": False, "until": until.isoformat()}


@app.get("/api/ha-support/request")
async def poll_ha_support_request(house: str = ""):
    """Huset frågar om en ögonblicksbild begärts. Svarar bara medan åtkomsten gäller."""
    house = house.strip().lower()
    if not _hex_id(house, 16):
        return JSONResponse({"error": "ogiltigt hus"}, status_code=400)
    now = datetime.now(timezone.utc)
    with _db() as c:
        if not _ha_grant_until(c, house, now):
            return {"id": None}
        c.execute("UPDATE ha_support_requests SET status = 'expired' WHERE status = 'pending' AND created_at < ?",
                  ((now - timedelta(hours=HA_REQUEST_TTL_HOURS)).isoformat(),))
        row = c.execute("SELECT id, created_at FROM ha_support_requests WHERE house = ? AND status = 'pending' "
                        "ORDER BY id DESC LIMIT 1", (house,)).fetchone()
    if not row:
        return {"id": None}
    return {"id": row[0], "created_at": row[1]}


@app.post("/ingest/ha-support")
async def ingest_ha_support(request: Request):
    """Ögonblicksbilden från huset: antingen svaret på en begäran (request_id, åtkomsten
    måste fortfarande gälla) eller ägarens eget tryck på skicka-knappen. Sparas 7 dygn."""
    body = await request.json()
    text = _clean_ha_snapshot(str(body.get("text") or ""))
    if not text.strip():
        return JSONResponse({"error": "tom ögonblicksbild"}, status_code=400)
    house = _str_field(body, "house", 64).lower()
    if not _hex_id(house, 16):
        return JSONResponse({"error": "ogiltigt hus"}, status_code=400)
    if not ingest_allowed("/ingest/ha-support", house, datetime.now(timezone.utc).timestamp()):
        return JSONResponse({"error": "för många ögonblicksbilder, försök igen senare"}, status_code=429)
    rid = None
    if body.get("request_id") is not None:
        try:
            rid = int(body.get("request_id"))
        except (TypeError, ValueError):
            return JSONResponse({"error": "ogiltig begäran"}, status_code=400)
    now = datetime.now(timezone.utc)
    with _db() as c:
        if rid is not None:
            row = c.execute("SELECT house, status, ref FROM ha_support_requests WHERE id = ?", (rid,)).fetchone()
            if not row or str(row[0]).lower() != house:
                return JSONResponse({"error": "finns inte"}, status_code=404)
            if row[1] == "fulfilled" and row[2]:
                return {"ok": True, "ref": row[2], "expires_days": BUNDLE_TTL_DAYS}
            if row[1] != "pending" or not _ha_grant_until(c, house, now):
                return JSONResponse({"error": "begäran är inte öppen eller åtkomsten har gått ut"}, status_code=409)
        c.execute("DELETE FROM ha_support_snapshots WHERE received_at < ?",
                  ((now - timedelta(days=BUNDLE_TTL_DAYS)).isoformat(),))
        ref = _new_ref(c)
        c.execute("INSERT INTO ha_support_snapshots (ref, received_at, house, version, text) VALUES (?, ?, ?, ?, ?)",
                  (ref, now.isoformat(), house, _str_field(body, "version", 64), text))
        if rid is not None:
            c.execute("UPDATE ha_support_requests SET status = 'fulfilled', ref = ? WHERE id = ?", (ref, rid))
        c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)",
                  (now.isoformat(), "(huset)", "ha-support", f"{house[:8]} skickad {ref}"[:200]))
    return {"ok": True, "ref": ref, "expires_days": BUNDLE_TTL_DAYS}


@app.get("/api/ha-support/snapshot")
async def ha_support_snapshot(request: Request, ref: str = ""):
    """En skickad ögonblicksbild via referensen, för administratörerna. Varje uppslag loggas."""
    admin = _admin_name(request)
    if ADMINS and admin is None:
        return JSONResponse({"error": "forbidden"}, status_code=403)
    ref = ref.strip().upper()
    with _db() as c:
        row = c.execute("SELECT received_at, house, version, text FROM ha_support_snapshots WHERE ref = ?",
                        (ref,)).fetchone()
        c.execute("INSERT INTO admin_access (at, admin, what, detail) VALUES (?, ?, ?, ?)",
                  (datetime.now(timezone.utc).isoformat(), admin or "(utan nyckel)", "ha-support",
                   f"{ref} ({'hittad' if row else 'saknas'})"[:200]))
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
function haButton(house) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.textContent = "Begär HA-ögonblicksbild";
  btn.style.margin = "6px 0 6px 8px";
  btn.onclick = async (ev) => {
    ev.preventDefault();
    const rr = await fetch("api/ha-support/request", {method: "POST", headers: {"X-Stats-Token": tok.value, "Content-Type": "application/json"}, body: JSON.stringify({house: house})});
    const j = await rr.json().catch(() => ({}));
    btn.textContent = rr.ok ? (j.already ? "En begäran väntar redan" : "Begärd — huset svarar inom en minut") : (j.error || ("Fel " + rr.status));
  };
  return btn;
}
async function go() {
  out.textContent = "Hämtar…";
  if (q.get("ref")) {
    let rr = await fetch("api/bundle?" + new URLSearchParams({ref: q.get("ref")}), {headers: {"X-Stats-Token": tok.value}});
    if (rr.status === 404) rr = await fetch("api/ha-support/snapshot?" + new URLSearchParams({ref: q.get("ref")}), {headers: {"X-Stats-Token": tok.value}});
    if (!rr.ok) { out.textContent = rr.status === 403 ? "Fel nyckel." : rr.status === 404 ? "Referensen finns inte (eller har gått ut efter 7 dagar)." : "Fel " + rr.status; return; }
    sessionStorage.setItem("ewk", tok.value);
    const b = await rr.json(); out.textContent = "";
    const h = document.createElement("p"); h.textContent = b.ref + " · " + b.received_at.slice(0, 16).replace("T", " ") + " UTC · hus " + b.house + " · " + b.version;
    const pre = document.createElement("pre");
    pre.textContent = [b.source ? "Källa: " + b.source : "", b.context ? "Felkontext: " + b.context : "",
      b.message ? "Meddelande: " + b.message : "", b.contact ? "Kontakt: " + b.contact : "",
      b.text || "(ingen logg medskickad)"].filter(Boolean).join("\n\n");
    out.append(h, askButton(b.house), haButton(b.house), pre); return;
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
    el.append(sm, pre, askButton(i.house), haButton(i.house)); out.append(el);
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
latest_version.register(app)
