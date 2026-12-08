"""Läsa från Core-API:t (steg 6b av uppdelningen). Appen och webben frågar Core efter det motorn publicerat i stället för att räkna ut det själva,
men bara när det är påslaget, och den gamla vägen finns kvar som reserv hela tiden.

Läge per område (EW_CORE_READ_<OMRÅDE>, annars EW_CORE_READ): off (standard), shadow eller on.
  off     som förut: det lokala svaret, Core tillfrågas inte.
  shadow  det lokala svaret serveras som förut, men Core tillfrågas också och de två jämförs (samma tidpunkt: det lokala räknas om för ögonblicksbildens
          tid). Antal lika och olika räknas, och de första skillnaderna loggas. Inget syns för användaren.
  on      Core:s svar serveras om det är färskt (högst EW_CORE_MAX_AGE_S, standard 180 s). Annars, eller om Core inte svarar, det lokala svaret.
EW_CORE_API_URL (till exempel http://smartbox:8620) och EW_CORE_API_TOKEN krävs för shadow och on; saknas de är läget i praktiken off.
Allt här är skrivet så att det aldrig kastar och aldrig väntar längre än EW_CORE_TIMEOUT_S (standard 1,5 s)."""
import json
import os
import threading
import time
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

MODES = ("off", "shadow", "on")
_DEFAULT_TZ = ZoneInfo("Europe/Stockholm")
_stats = {}
_lock = threading.Lock()
_last_log = {}
_shadow_inflight = set()


def _local_tz():
    """Installationens lokala tidszon (från nordpool.price_timezone), med svensk tid som reserv."""
    try:
        import nordpool
        return nordpool.price_timezone()
    except Exception:
        return _DEFAULT_TZ


def mode(area, env=None):
    env = os.environ if env is None else env
    m = str(env.get(f"EW_CORE_READ_{area.upper()}") or env.get("EW_CORE_READ") or "off").strip().lower()
    if m not in MODES or not env.get("EW_CORE_API_URL") or not env.get("EW_CORE_API_TOKEN"):
        return "off"
    return m


def fetch(name, env=None):
    """Ögonblicksbilden {"age_s", "ts", "data"} från Core, eller None (inte påslagen, Core nere, fel token, långsam, ogiltigt svar)."""
    env = os.environ if env is None else env
    url, token = env.get("EW_CORE_API_URL"), env.get("EW_CORE_API_TOKEN")
    if not url or not token:
        return None
    try:
        req = urllib.request.Request(f"{url.rstrip('/')}/v1/snapshot/{name}", headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=float(env.get("EW_CORE_TIMEOUT_S", "1.5") or 1.5)) as r:
            snap = json.loads(r.read().decode("utf-8"))
        return snap if isinstance(snap, dict) and "data" in snap and isinstance(snap.get("age_s"), (int, float)) else None
    except Exception:
        return None


def _count(area, key):
    with _lock:
        s = _stats.setdefault(area, {})
        s[key] = s.get(key, 0) + 1
        return s


def stats(area=None):
    with _lock:
        return {k: dict(v) for k, v in _stats.items()} if area is None else dict(_stats.get(area, {}))


def diff_paths(a, b, path="", limit=8):
    """Vägar där a och b skiljer sig (för loggen). Tom lista = lika."""
    out = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            if k not in a or k not in b:
                out.append(f"{path}/{k} (saknas {'lokalt' if k not in a else 'i Core'})")
            else:
                out += diff_paths(a[k], b[k], f"{path}/{k}", limit)
            if len(out) >= limit:
                break
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append(f"{path} (längd {len(a)} mot {len(b)})")
        for i, (x, y) in enumerate(zip(a, b)):
            out += diff_paths(x, y, f"{path}[{i}]", limit)
            if len(out) >= limit:
                break
    elif a != b:
        out.append(f"{path} ({str(a)[:40]!r} mot {str(b)[:40]!r})")
    return out[:limit]


def _log(area, text, every_s=900.0):
    now = time.monotonic()
    key = area + text[:20]
    with _lock:
        if now - _last_log.get(key, -1e9) < every_s:
            return
        _last_log[key] = now
    print(text, flush=True)


def _ts(snap):
    """Tiden ögonblicksbilden räknades för: data.computed_at (exakt, med mikrosekunder) om Core skickat med den, annars bildens publiceringstid."""
    try:
        data = snap.get("data")
        t = datetime.fromisoformat((data.get("computed_at") if isinstance(data, dict) else None) or snap["ts"])
        return t.astimezone(_local_tz())
    except Exception:
        return None


def _strip(data):
    """Utan nyckeln computed_at (Core:s metadata): den ingår aldrig i det som visas eller jämförs."""
    return {k: v for k, v in data.items() if k != "computed_at"} if isinstance(data, dict) else data


def _compare_shadow(area, name, local, local_fn, plain, env, snap=None):
    try:
        if snap is None:
            snap = fetch(name, env)
        if snap is None:
            _count(area, "core_missing")
        else:
            same_time = _ts(snap)
            other = plain(local_fn(now=same_time)) if same_time else plain(local)
            d = diff_paths(_strip(other), _strip(plain(snap["data"])))
            _count(area, "identical" if not d else "diff")
            if d:
                _log(area, f"🧪 Core-läsning ({area}, skugga): {len(d)} skillnader mot Core: " + "; ".join(d[:4]), every_s=600.0)
        s = stats(area)
        _log(area, f"🧪 Core-läsning ({area}, skugga): {s.get('identical', 0)} lika, {s.get('diff', 0)} olika, {s.get('core_missing', 0)} utan svar från Core")
    except Exception as e:
        _count(area, "error")
        _log(area, f"⚠️ Core-läsning ({area}, skugga): jämförelsen misslyckades ({type(e).__name__}: {str(e)[:120]}). Användaren får det lokala svaret som vanligt.", every_s=600.0)


def _shadow_async_enabled(env):
    e = os.environ if env is None else env
    return str(e.get("EW_CORE_SHADOW_ASYNC", "")).strip().lower() in ("1", "true", "yes", "på")


def serve(area, name, local_fn, plain=lambda x: x, env=None):
    """Svaret för området. local_fn(now=None) är den gamla vägen (räknar ur databasen); plain gör dess svar jämförbart (JSON-säkert)."""
    m = mode(area, env)
    if m == "off":
        return local_fn()
    if m == "shadow":
        local = local_fn()
        if _shadow_async_enabled(env):
            with _lock:
                if area in _shadow_inflight:
                    _stats.setdefault(area, {})["shadow_skipped"] = _stats.setdefault(area, {}).get("shadow_skipped", 0) + 1
                    return local
                _shadow_inflight.add(area)

            def _bg():
                try:
                    _compare_shadow(area, name, local, local_fn, plain, env)
                finally:
                    with _lock:
                        _shadow_inflight.discard(area)

            threading.Thread(target=_bg, name=f"core-shadow-{area}", daemon=True).start()
            return local
        snap = fetch(name, env)
        _compare_shadow(area, name, local, local_fn, plain, env, snap=snap)
        return local
    snap = fetch(name, env)
    max_age = float((env or os.environ).get("EW_CORE_MAX_AGE_S", "180") or 180)
    if snap is not None and snap["age_s"] <= max_age:
        _count(area, "from_core")
        return _strip(snap["data"])
    _count(area, "fallback_local")
    _log(area, f"⚠️ Core-läsning ({area}): Core svarade inte eller var för gammal, räknar lokalt", every_s=300.0)
    return local_fn()
