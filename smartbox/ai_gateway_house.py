"""Husets sida av den gemensamma MCP-gatewayn (planeraren, 2027-01-01).

Kontrakt: planner/MCP_GATEWAY.md i planner-repot. Huset förblir enda
verkställaren — gatewayn köar, huset utför via samma väg som appen
(ewapp: _ai_providers()["control_car"] -> car_command, förslag via
_ai_apply_change efter ägarens bekräftelse) och kvitterar ärligt.

Dataflöde:
- ewapp-tråden bygger ai_snapshot ur SAMMA providers som per-hus-MCP:n
  (live/plan/history/health/diagnostics), sanerad här, och sparar den i
  ai_gw_snapshot. Core-processens planner_bridge bifogar den i /decide
  (bara när ägaren slagit på gatewayn i AI-kortet — annars är decide
  oförändrat för huset).
- decide-svaret bär ai_commands[]; bryggan lägger dem i ai_gw_inbox.
  ewapp-tråden verkställer bilkommandon (shadow-koll VID verkställande,
  inte bara vid köande) och lägger förslag som väntande för ägaren.
- Kvittenser (ai_command_results[]) bifogas nästa decide och markeras
  skickade först när planeraren svarat 200. Timeout/utgång blir
  rejected/expired hos gatewayn, aldrig fake-success härifrån.

Inga hemligheter lämnar huset: scrub är obligatorisk (till skillnad från
per-hus-versionens råa fallback) och tenant-nyckeln används bara som
Bearer mot planeraren, aldrig mot webbläsaren.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request

DEFAULT_PLANNER_URL = "https://energywizzard.profitalgos.com/planner"
SNAPSHOT_MAX_BYTES = 240 * 1024          # gatewayns tak är 256 kB
SNAPSHOT_FRESH_S = 600                   # äldre cache bifogas inte som färsk
ENABLED_SETTING = "ai_gateway_enabled"

_BLOCKED_KEYS = ("token", "password", "secret", "api_key", "apikey", "authorization",
                 "cookie", "house_id", "house_hash", "email", "setup_code", "pairing")
_SCRUB_PATTERNS = [
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-+/=]{8,}"), "Bearer [scrubbed]"),
    (re.compile(r"\b(?:ewp|ewai(?:_at|_rt)?)_[A-Za-z0-9._\-]{8,}"), "[scrubbed]"),
    (re.compile(r"(?i)\b(password|passwd|secret|token|api[_-]?key)\s*[:=]\s*\S+"),
     r"\1=[scrubbed]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[email scrubbed]"),
    (re.compile(r"\b[0-9a-f]{32,}\b"), "[scrubbed]"),
]
_TEMP_RULES = {"temp_cheap": (17.0, 25.0), "temp_expensive": (15.0, 24.0),
               "indoor_min": (15.0, 23.0), "indoor_max": (19.0, 27.0)}


def scrub_payload(obj, _depth=0):
    """Obligatorisk sanering: hemlighetsnycklar bort, strängar scrubbas
    alltid (ingen rå fallback), djup-/listtak som per-hus-versionen."""
    if _depth > 8:
        return None
    if isinstance(obj, dict):
        return {k: scrub_payload(v, _depth + 1) for k, v in obj.items()
                if not any(b in str(k).lower() for b in _BLOCKED_KEYS)}
    if isinstance(obj, (list, tuple)):
        return [scrub_payload(v, _depth + 1) for v in obj[:500]]
    if isinstance(obj, str):
        out = obj
        for pat, repl in _SCRUB_PATTERNS:
            out = pat.sub(repl, out)
        return out[:2000]
    if isinstance(obj, (int, float, bool)) or obj is None:
        return obj
    return scrub_payload(str(obj), _depth + 1)[:500]


def build_snapshot(providers, shadow_mode, version, now=None):
    """ai_snapshot ur per-hus-providers. En sektion som felar utelämnas
    ärligt (gatewayn svarar då 'not reported'), den fylls aldrig på."""
    now = int(now if now is not None else time.time())
    snap = {"shadow_mode": bool(shadow_mode), "version": str(version or "dev"), "ts": now}
    calls = {"live": lambda: providers["live"](),
             "plan": lambda: providers["plan"](),
             "health": lambda: providers["health"](),
             "diagnostics": lambda: providers["diagnostics"](24),
             "history": lambda: {r: providers["history"](r) for r in ("24h", "7d", "30d")}}
    for name, fn in calls.items():
        try:
            snap[name] = scrub_payload(fn())
        except Exception:
            snap.setdefault("missing", []).append(name)
    # Storlekstak: släpp tyngst/minst brådskande först, säg vad som släpptes.
    for drop in ("diagnostics",):
        if len(json.dumps(snap, ensure_ascii=False).encode()) <= SNAPSHOT_MAX_BYTES:
            break
        if drop in snap:
            del snap[drop]
            snap.setdefault("truncated", []).append(drop)
    hist = snap.get("history")
    if isinstance(hist, dict):
        for rng in ("30d", "7d"):
            if len(json.dumps(snap, ensure_ascii=False).encode()) <= SNAPSHOT_MAX_BYTES:
                break
            if rng in hist:
                del hist[rng]
                snap.setdefault("truncated", []).append("history." + rng)
    if len(json.dumps(snap, ensure_ascii=False).encode()) > SNAPSHOT_MAX_BYTES:
        snap.pop("history", None)
        snap.setdefault("truncated", []).append("history")
    return snap


def validate_proposal(kind, params):
    """Samma band som gatewayn/per-hus; huset litar aldrig blint på kön."""
    if not isinstance(params, dict):
        raise ValueError("params must be an object")
    if kind == "shadow_mode":
        if not isinstance(params.get("active"), bool):
            raise ValueError("shadow_mode needs params.active (true/false)")
        return {"active": params["active"]}
    if kind == "temperatures":
        out = {}
        for k, (lo, hi) in _TEMP_RULES.items():
            if k in params:
                v = float(params[k])
                if not lo <= v <= hi:
                    raise ValueError(f"{k} must be between {lo:g} and {hi:g} °C")
                out[k] = v
        if not out:
            raise ValueError("temperatures needs at least one temperature")
        if "temp_cheap" in out and "temp_expensive" in out \
                and out["temp_expensive"] >= out["temp_cheap"]:
            raise ValueError("temp_expensive must be lower than temp_cheap")
        if "indoor_min" in out and "indoor_max" in out \
                and out["indoor_min"] >= out["indoor_max"]:
            raise ValueError("indoor_min must be lower than indoor_max")
        return out
    raise ValueError("unknown proposal kind")


def execute_car_command(payload, control_car, shadow_active):
    """Verkställ ett bilkommando via appens väg. Shadow kollas HÄR, vid
    verkställande — läget kan ha ändrats sedan AI:n köade kommandot."""
    car = str((payload or {}).get("car") or "").strip()
    action = str((payload or {}).get("action") or "")
    if not car or action not in ("start", "stop", "auto"):
        return "rejected", "Invalid car command"
    if shadow_active():
        return "rejected_shadow", ("House is in shadow mode: plans only, "
                                    "nothing was sent to equipment")
    try:
        out = control_car(car, action)
    except Exception as e:
        return "rejected", scrub_payload(str(e))[:300]
    if not out or not out.get("ok"):
        return "rejected", scrub_payload(str((out or {}).get("msg") or
                                             "The charger did not answer"))[:300]
    return "executed", scrub_payload(str(out.get("msg") or "ok"))[:300]


# ---- lagring (delas ewapp/core via husets Postgres; SQLite i tester) ------
_DDL = [
    """CREATE TABLE IF NOT EXISTS ai_gw_snapshot (
        id INTEGER PRIMARY KEY, payload TEXT NOT NULL, ts BIGINT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS ai_gw_inbox (
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL,
        status TEXT NOT NULL, result TEXT, expires_at BIGINT,
        created_at BIGINT NOT NULL, result_sent INTEGER NOT NULL DEFAULT 0)""",
]


def ensure_tables(conn):
    from sqlalchemy import text
    for ddl in _DDL:
        conn.execute(text(ddl))


def save_snapshot(conn, snap, now=None):
    from sqlalchemy import text
    ensure_tables(conn)
    conn.execute(text("INSERT INTO ai_gw_snapshot (id, payload, ts) VALUES (1, :p, :t) "
                      "ON CONFLICT(id) DO UPDATE SET payload=excluded.payload, ts=excluded.ts"),
                 {"p": json.dumps(snap, ensure_ascii=False),
                  "t": int(now if now is not None else time.time())})


def read_snapshot(conn, max_age_s=SNAPSHOT_FRESH_S, now=None):
    from sqlalchemy import text
    ensure_tables(conn)
    row = conn.execute(text("SELECT payload, ts FROM ai_gw_snapshot WHERE id=1")).fetchone()
    if not row:
        return None, None
    ts = int(row[1])
    if int(now if now is not None else time.time()) - ts > max_age_s:
        return None, ts
    try:
        return json.loads(row[0]), ts
    except ValueError:
        return None, ts


def ingest_commands(conn, commands, now=None):
    """Lägg decide-svarets ai_commands[] i inkorgen. Dubbletter (samma id)
    ignoreras — ett kommando verkställs aldrig två gånger."""
    from sqlalchemy import text
    ensure_tables(conn)
    now = int(now if now is not None else time.time())
    added = 0
    for cmd in (commands or [])[:20]:
        if not isinstance(cmd, dict) or not cmd.get("id"):
            continue
        kind = str(cmd.get("kind") or "")
        payload = cmd.get("payload") if isinstance(cmd.get("payload"), dict) else {}
        status = "pending_proposal" if kind == "proposal" else "queued_car"
        if kind not in ("car", "proposal"):
            status = "done"
        cur = conn.execute(
            text("INSERT INTO ai_gw_inbox (id, kind, payload, status, result, expires_at,"
                 " created_at) VALUES (:id, :k, :p, :s, :r, :e, :t)"
                 " ON CONFLICT(id) DO NOTHING"),
            {"id": str(cmd["id"]), "k": kind,
             "p": json.dumps(scrub_payload(payload), ensure_ascii=False), "s": status,
             "r": "Unknown command kind" if status == "done" else None,
             "e": cmd.get("expires_at"), "t": now})
        added += cur.rowcount or 0
    return added


def claim_car_commands(conn, limit=5):
    """Hämta + markera bilkommandon som pågående (en verkställare)."""
    from sqlalchemy import text
    ensure_tables(conn)
    rows = conn.execute(text("SELECT id, payload, expires_at FROM ai_gw_inbox"
                             " WHERE status='queued_car' ORDER BY created_at LIMIT :n"),
                        {"n": limit}).fetchall()
    out = []
    for r in rows:
        cur = conn.execute(text("UPDATE ai_gw_inbox SET status='executing'"
                                " WHERE id=:id AND status='queued_car'"), {"id": r[0]})
        if cur.rowcount:
            out.append({"id": r[0], "payload": json.loads(r[1]), "expires_at": r[2]})
    return out


def finish_command(conn, cmd_id, status, result):
    """status: executed/rejected/rejected_shadow/confirmed (gatewayns ord)."""
    from sqlalchemy import text
    ensure_tables(conn)
    conn.execute(text("UPDATE ai_gw_inbox SET status='done', result=:r, result_sent=0"
                      " WHERE id=:id"), {"id": str(cmd_id), "r": f"{status}\n{result or ''}"})


def pending_proposals(conn):
    from sqlalchemy import text
    ensure_tables(conn)
    rows = conn.execute(text("SELECT id, payload, expires_at, created_at FROM ai_gw_inbox"
                             " WHERE status='pending_proposal' ORDER BY created_at")).fetchall()
    out = []
    for r in rows:
        p = json.loads(r[1])
        out.append({"id": r[0], "kind": p.get("kind"), "params": p.get("params") or {},
                    "expires_at": r[2], "created_at": r[3]})
    return out


def decide_proposal(conn, cmd_id, approve, apply_fn, now=None):
    """Ägarens beslut i appen. Godkännande kör SAMMA _ai_apply_change som
    per-hus-förslag (verifieringsgrind/komfortband); fel = rejected ärligt."""
    from sqlalchemy import text
    ensure_tables(conn)
    row = conn.execute(text("SELECT payload, expires_at FROM ai_gw_inbox"
                            " WHERE id=:id AND status='pending_proposal'"),
                       {"id": str(cmd_id)}).fetchone()
    if not row:
        raise ValueError("Förslaget hittades inte eller är redan avgjort")
    now = int(now if now is not None else time.time())
    if row[1] and int(row[1]) < now:
        finish_command(conn, cmd_id, "rejected", "Proposal expired before the owner decided")
        raise ValueError("Förslaget har gått ut")
    p = json.loads(row[0])
    if not approve:
        finish_command(conn, cmd_id, "rejected", "Rejected by the owner in the app")
        return {"ok": True, "status": "rejected"}
    params = validate_proposal(str(p.get("kind") or ""), p.get("params"))
    msg = apply_fn(str(p.get("kind")), params)      # kan kasta ValueError
    finish_command(conn, cmd_id, "confirmed", str(msg))
    return {"ok": True, "status": "confirmed", "msg": str(msg)}


def unsent_results(conn, limit=50):
    from sqlalchemy import text
    ensure_tables(conn)
    rows = conn.execute(text("SELECT id, result FROM ai_gw_inbox"
                             " WHERE status='done' AND result_sent=0"
                             " ORDER BY created_at LIMIT :n"), {"n": limit}).fetchall()
    out = []
    for r in rows:
        status, _, result = str(r[1] or "rejected").partition("\n")
        if status not in ("executed", "rejected", "rejected_shadow", "confirmed"):
            status = "rejected"
        out.append({"id": r[0], "status": status, "result": result[:300]})
    return out


def mark_results_sent(conn, ids):
    from sqlalchemy import text
    ensure_tables(conn)
    for i in ids or []:
        conn.execute(text("UPDATE ai_gw_inbox SET result_sent=1 WHERE id=:id"), {"id": str(i)})


def process_inbox(conn, control_car, shadow_active, now=None):
    """ewapp-trådens varv: verkställ köade bilkommandon, utgångna avvisas."""
    now = int(now if now is not None else time.time())
    done = 0
    for cmd in claim_car_commands(conn):
        if cmd.get("expires_at") and int(cmd["expires_at"]) < now:
            finish_command(conn, cmd["id"], "rejected", "Command expired before execution")
        else:
            status, result = execute_car_command(cmd["payload"], control_car, shadow_active)
            finish_command(conn, cmd["id"], status, result)
        done += 1
    return done


# ---- bryggan (core): bifoga i decide, ta emot kommandon -------------------
def gateway_enabled(settings_get):
    try:
        return settings_get(ENABLED_SETTING) is True
    except Exception:
        return False


def bridge_attach(body, conn, now=None):
    """Bifoga ai_snapshot + ai_command_results i decide-kroppen.
    Returnerar kvittens-id:n som ska markeras skickade vid 200, annars []."""
    if not isinstance(body, dict):
        return []
    snap, _ts = read_snapshot(conn, now=now)
    if snap is not None:
        body["ai_snapshot"] = snap
    results = unsent_results(conn)
    body["ai_command_results"] = results   # även tom: gatewayn levererar då kö
    return [r["id"] for r in results]


def bridge_handle_response(remote, conn):
    """Plocka ai_commands[] ur decide-svaret (innan beslutet valideras —
    extra nyckeln får inte fälla remote-beslutet) och lägg i inkorgen."""
    if not isinstance(remote, dict):
        return 0
    commands = remote.pop("ai_commands", None)
    if not commands:
        return 0
    return ingest_commands(conn, commands)


# ---- planerar-klient för AI-kortet (pairing/grants/revoke) ----------------
def planner_base(settings_get=None):
    url = os.environ.get("EW_MCP_GATEWAY_URL", "").strip()
    if not url and settings_get is not None:
        try:
            url = str(settings_get("planner_url") or "").strip()
        except Exception:
            url = ""
    return (url or DEFAULT_PLANNER_URL).rstrip("/")


def mcp_url(settings_get=None):
    return planner_base(settings_get) + "/mcp"


class GatewayError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def planner_token(settings_get=None):
    """Husets tenant-nyckel mot planeraren: sparad planner_token, annars
    EW_PLANNER_TOKEN ur miljön. Adminhus (Emil) har nyckeln bara i
    compose-env — samma fallback som planner_bridge.Bridge redan läser —
    annars säger AI-kortet "inte kopplat" fast molnet styr. Nyckeln
    används bara som Bearer mot planeraren, aldrig mot webbläsaren."""
    if settings_get is not None:
        try:
            token = str(settings_get("planner_token") or "").strip()
        except Exception:
            token = ""
        if token:
            return token
    return os.environ.get("EW_PLANNER_TOKEN", "").strip()


def _gateway_call(settings_get, method, path, body=None, timeout=15):
    token = planner_token(settings_get)
    if not token:
        raise GatewayError("Huset är inte kopplat till molnplaneraren ännu", 409)
    req = urllib.request.Request(
        planner_base(settings_get) + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {token}",
                 "Content-Type": "application/json"},
        method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read(200_000).decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise GatewayError("Molnplaneraren avvisade husets nyckel", 409) from e
        if e.code == 402:
            raise GatewayError("Prenumerationen är inte aktiv", 409) from e
        if e.code == 404:
            raise GatewayError("Åtkomsten hittades inte eller är redan återkallad", 404) from e
        raise GatewayError(f"Molnplaneraren svarade HTTP {e.code}", 502) from e
    except Exception as e:
        raise GatewayError("Nådde inte molnplaneraren", 502) from e


def request_pairing_code(settings_get):
    return _gateway_call(settings_get, "POST", "/mcp/pairing", {})


def list_grants(settings_get):
    return _gateway_call(settings_get, "GET", "/mcp/grants").get("grants") or []


def revoke_grant(settings_get, grant_id):
    return _gateway_call(settings_get, "POST", "/mcp/grants/revoke",
                         {"grant_id": str(grant_id)})
