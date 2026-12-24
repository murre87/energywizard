"""Premiumplaneringens läge i klartext (#1119): arbetar den, väntar den på
första planen, eller misslyckades den senast?

Bryggan (planner_bridge.py) sparar bevis i ew_settings när molnplaneringen
faktiskt svarat (planner_last_ok_at) och när ett varv i stället föll tillbaka
till den lokala grunden (planner_last_fallback_at). Här härleds ett enda
ärligt läge ur de bevisen, så webben och mobilappen aldrig påstår att
premium arbetar när den inte gör det (aldrig fake-success):

  working           senaste planen är färsk och inget nyare fel finns
  waiting           påslagen, men ingen plan har räknats än
  starting          tjänsten håller på att starta, lokal grund styr
  failed            senaste försöket misslyckades, lokal grund styr
  stale             ingen ny plan på ett tag, lokal grund styr
  shadow_*          samma sak i jämförelseläge (styr ingenting)
  payment_required  registrerad men prenumerationen är inaktiv
  inactive          inte påslagen: den fria lokala grunden styr

active/status/mode/email behåller sina gamla betydelser (molnet styr
faktiskt nu / varför inte annars) så befintliga vyer inte ändrar mening.
"""
import os
from datetime import datetime, timezone

# Bryggan sparar bevis högst var femte minut och motorn räknar varje minut,
# så en halvtimme utan ny plan är ett verkligt uppehåll, inte normal takt.
FRESH_S = 1800

_WHY_CATEGORIES = (
    ("prenumeration", "payment"),
    ("startar", "starting"),
    ("ogiltigt", "invalid"),
    ("timeout", "timeout"),
    ("timed out", "timeout"),
    ("urlerror", "unreachable"),
    ("connection", "unreachable"),
    ("refused", "unreachable"),
    ("http", "http"),
)

# En fallback ska synas i appen med orsak även när planeraren hunnit
# återhämta sig (Emil 2026-12-23: fallback 00:42 var osynlig). Ett dygn
# bakåt visas senaste avbrottet; äldre än så är det historia, inte läge.
FALLBACK_VISIBLE_S = 86400


def _parse(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _why_category(why):
    text = str(why or "").strip().lower()
    if text in ("payment", "starting", "invalid", "http", "timeout",
                "unreachable", "error"):
        return text                      # redan en sparad kategori
    for needle, category in _WHY_CATEGORIES:
        if needle in text:
            return category
    return "error" if text else None


def record_evidence(kind, mode, why=None, now=None, update=None):
    """Sparar ett bevis: kind="ok" (plan räknades) eller "fallback" (lokal
    grund styrde varvet). Bara tid, läge och en grov felkategori sparas -
    aldrig svarskroppar eller nycklar."""
    now = now or datetime.now(timezone.utc)
    if update is None:
        import ew_settings
        update = ew_settings.update
    if kind == "ok":
        update(planner_last_ok_at=now.isoformat(), planner_last_ok_mode=mode)
    else:
        update(planner_last_fallback_at=now.isoformat(),
               planner_last_fallback_mode=mode,
               planner_last_fallback_why=_why_category(why) or "error")


def cloud_status(get, environ=None, shadow_house=False, now=None):
    """Molnplaneringens läge ur ew_settings (get) + miljö, med samma regler
    som bryggan så active och status aldrig motsäger varandra."""
    environ = os.environ if environ is None else environ
    now = now or datetime.now(timezone.utc)
    try:
        env_mode = str(environ.get("EW_PLANNER_MODE", "")).strip().lower()
        saved_tok = bool(str(get("planner_token") or "").strip())
        if env_mode:
            # Uttryckligt env-läge vinner över sparad registrering, precis
            # som i bryggan. Moln kräver dessutom en moln-URL i env; remote
            # utan URL är planerarens lokala process, inte molnet.
            mode = env_mode if env_mode in ("local", "shadow", "remote") else "local"
            cloud = mode == "remote" and bool(str(environ.get("EW_PLANNER_URL", "")).strip())
        elif saved_tok:
            mode = str(get("planner_mode") or "remote").strip().lower()
            if mode not in ("local", "shadow", "remote"):
                mode = "remote"
            cloud = mode == "remote"
        else:
            mode, cloud = "local", False
        stored = str(get("planner_status") or "").strip().lower()
        if cloud and stored == "payment_required":
            active, status = False, "payment_required"
        elif cloud:
            active, status = True, "active"
        elif mode == "shadow" and (saved_tok or env_mode):
            active, status = False, "shadow"
        else:
            active, status = False, "inactive"
        email = get("planner_email") or None
        registered = bool(saved_tok or email)

        # Bevis gäller bara det läge de samlades i: en gammal jämförelse i
        # skuggläge bevisar inte att premium styr nu, och tvärtom.
        last_ok = _parse(get("planner_last_ok_at")) \
            if str(get("planner_last_ok_mode") or "") == mode else None
        last_bad = _parse(get("planner_last_fallback_at")) \
            if str(get("planner_last_fallback_mode") or "") == mode else None
        why = _why_category(get("planner_last_fallback_why")) if last_bad else None

        if status == "payment_required":
            state = "payment_required"
        elif status == "inactive":
            state = "inactive"
        else:
            prefix = "shadow_" if status == "shadow" else ""
            if last_bad and (not last_ok or last_bad > last_ok):
                state = prefix + ("starting" if why == "starting" and not last_ok else "failed")
            elif last_ok and (now - last_ok).total_seconds() <= FRESH_S:
                state = prefix + "working"
            elif last_ok:
                state = prefix + "stale"
            else:
                state = prefix + "waiting"
        return {
            "active": active,
            "status": status,
            "mode": mode,
            "email": email,
            "registered": registered,
            "state": state,
            "last_ok_at": last_ok.isoformat() if last_ok else None,
            "last_fallback_at": last_bad.isoformat() if last_bad else None,
            "last_fallback_why": why,
            # Synlig i appen med orsak, även efter återhämtning: det var
            # just återhämtningen som gjorde 00:42-fallbacken osynlig.
            "fallback_recent": bool(
                last_bad and 0 <= (now - last_bad).total_seconds()
                <= FALLBACK_VISIBLE_S),
            "fallback_active": bool(
                last_bad and (not last_ok or last_bad > last_ok)),
            "shadow_house": bool(shadow_house),
        }
    except Exception:
        return {"active": False, "status": "inactive", "mode": "local", "email": None,
                "registered": False, "state": "inactive", "last_ok_at": None,
                "last_fallback_at": None, "last_fallback_why": None,
                "fallback_recent": False, "fallback_active": False,
                "shadow_house": bool(shadow_house)}
