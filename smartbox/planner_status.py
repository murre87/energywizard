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
import hashlib
import os
import re
from datetime import datetime, timezone

# Bryggan sparar bevis högst var femte minut och motorn räknar varje minut,
# så en halvtimme utan ny plan är ett verkligt uppehåll, inte normal takt.
FRESH_S = 1800

_WHY_CATEGORIES = (
    ("inkompatibel", "incompatible"),
    ("gammal plan", "stale"),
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
    # Planeraren lagrar trial_until som epoch-sekunder (INTEGER); ISO-text
    # accepteras också. Okänt/ogiltigt blir None - aldrig en gissad tid.
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if text.isdigit():
        return _parse(int(text))
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _house_hash(get):
    """Husets anonyma id hos planeraren, för Stripe-knapparnas
    client_reference_id: betalningen ska låsa upp just det här huset,
    inte bli en generisk betalning utan hus (Emil 2026-12-27).
    Registrerad hash (planner_house_hash, sparad vid registreringen)
    vinner; annars härleds samma hash som telemetrin/registreringen
    använder ur telemetry_id. Saknas båda: None, aldrig en gissning
    (hash av "unknown" skulle peka på ett delat spökhus)."""
    stored = str(get("planner_house_hash") or "").strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{8,64}", stored):
        return stored
    tid = get("telemetry_id")
    if isinstance(tid, str) and tid.strip():
        return hashlib.sha256(tid.strip().encode()).hexdigest()[:16]
    return None


def _why_category(why):
    text = str(why or "").strip().lower()
    if text in ("payment", "starting", "invalid", "http", "timeout",
                "unreachable", "error", "incompatible", "stale"):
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
        # EN källa för app och WD: de delade inställningarna i /data.
        # Processmiljön skiljer sig mellan containrarna (smartbox/WD har
        # EW_PLANNER_*, ewapp saknar dem), så env ensam fick Emils
        # premium_admin-hus att se säljkortet i appen fast planeraren
        # arbetade (2026-12-24). Rättighet och bevis ur ew_settings
        # gäller därför överallt; env är bara reserv.
        admin = get("premium_admin") is True
        portal = get("portal_signup")
        portal = portal if isinstance(portal, dict) else {}
        plan = str(portal.get("plan") or "").strip().lower() or None
        # entitled = betalar aldrig (admin/vip/beta/owner): aldrig sälj-
        # eller pauskort. Enbart token räcker inte hit, ett premiumhus
        # med inaktiv prenumeration ska fortfarande visa paus ärligt.
        entitled = bool(admin or
                        (portal.get("api_key") and
                         plan in ("beta_free", "vip", "owner")))
        # Ägarens avstängning (opt-out, Emil 2026-12-26) vinner över
        # sparad registrering: molnet är av, den lokala grunden styr,
        # och ingen premiumrättighet ska låtsas att det är på. Bara ett
        # uttryckligt env-läge (bryggan lyder miljön) går före.
        opt_out = get("planner_opt_out") is True
        auto = get("planner_auto") is True
        # Väntar automatiken på att koppla på? Bara då får UI:t säga
        # "kopplas automatiskt, försöker igen" — vid ägarens nej,
        # uttrycklig miljö eller EW_PLANNER_AUTO=0 försöker den inte.
        auto_pending = bool(
            not opt_out and not saved_tok and not env_mode
            and str(environ.get("EW_PLANNER_AUTO") or "").strip().lower()
            not in ("0", "false", "no", "off")
            and not (portal.get("dismissed") is True
                     and not portal.get("api_key")))
        stored = str(get("planner_status") or "").strip().lower()
        evidence_mode = str(get("planner_last_ok_mode") or
                            get("planner_last_fallback_mode") or "").strip().lower()
        if env_mode:
            # Uttryckligt env-läge vinner över sparad registrering, precis
            # som i bryggan (env local = avstängt, även med token). Moln
            # kräver moln-URL i env, utom när delade inställningar bevisar
            # rättighet/bevis från en annan container som har URL:en.
            mode = env_mode if env_mode in ("local", "shadow", "remote") else "local"
            cloud = mode == "remote" and bool(
                str(environ.get("EW_PLANNER_URL", "")).strip() or entitled or
                evidence_mode == "remote")
        elif opt_out:
            mode, cloud = "local", False
            entitled = bool(admin)
        elif entitled or saved_tok or portal.get("api_key"):
            # Ingen env i den här processen (ewapp): delade inställningar
            # är källan, samma som WD läser. Det var synkfelet 2026-12-24.
            mode = str(get("planner_mode") or "remote").strip().lower()
            if mode not in ("local", "shadow", "remote"):
                mode = "remote"
            if entitled and mode == "local":
                mode = "remote"
            cloud = mode == "remote"
        elif evidence_mode in ("remote", "shadow"):
            # Bevis från bryggan i en annan container: bevisets läge gäller
            # (shadow bevisar inte styrning). Lagrad status ensam räcker inte.
            mode = evidence_mode
            cloud = mode == "remote"
        elif saved_tok:
            mode = str(get("planner_mode") or "remote").strip().lower()
            if mode not in ("local", "shadow", "remote"):
                mode = "remote"
            cloud = mode == "remote"
        else:
            mode, cloud = "local", False
        # Admin/vip/beta_free betalar aldrig: ett sparat payment_required
        # får aldrig visa paus-/säljkort för den som har rättighet.
        if cloud and stored == "payment_required" and not entitled:
            active, status = False, "payment_required"
        elif cloud:
            active, status = True, "active"
        elif mode == "shadow" and (saved_tok or env_mode or entitled or
                                   evidence_mode == "shadow"):
            active, status = False, "shadow"
        else:
            active, status = False, "inactive"
        email = get("planner_email") or portal.get("email") or None
        registered = bool(saved_tok or email or entitled)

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
        # Premiumkortet (Kombo A+B): gratisperiodens slut kommer bara från
        # planeraren (planner_trial_until, sparad av bryggan/registreringen).
        # Saknas den är fälten null och UI:t visar ingen nedräkning - det
        # gissas aldrig ett slutdatum.
        # Entitled (admin/vip/beta/owner) har ingen gratisperiod att
        # räkna ned: ett gammalt sparat datum får aldrig ge sälj-/
        # påminnelsekort, även innan bryggan hunnit rensa det.
        trial_until = None if entitled else _parse(
            get("planner_trial_until") or portal.get("trial_until"))
        if trial_until is None:
            trial_days_left, trial_state = None, None
        else:
            seconds_left = (trial_until - now).total_seconds()
            trial_days_left = max(0, -(-int(seconds_left) // 86400)) \
                if seconds_left > 0 else 0
            trial_state = ("ended" if seconds_left <= 0
                           else "warn" if trial_days_left <= 3 else "active")
        billing = get("planner_billing")
        billing = billing if isinstance(billing, dict) else {}
        has_sub = billing.get("has_subscription") is True
        billing_status = str(billing.get("billing_status") or "") or None
        return {
            "has_subscription": has_sub,
            "billing_status": billing_status,
            "billing_plan": billing.get("billing_plan"),
            "cancel_at": billing.get("cancel_at"),
            "billing_period_end": billing.get("billing_period_end"),
            "billing_fee_sek": billing.get("billing_fee_sek"),
            # Betalande = aktiv/förfallen prenumeration: UI:t visar
            # kundportal, aldrig köpknappar (ingen dubbelköp).
            "paying": bool(has_sub and billing_status in ("active", "past_due")),
            "house_hash": _house_hash(get),
            "trial_until": trial_until.isoformat() if trial_until else None,
            "trial_days_left": trial_days_left,
            "trial_state": trial_state,
            "active": active,
            "status": status,
            "mode": mode,
            "email": email,
            "registered": registered,
            "admin": admin,
            "plan": "owner" if admin else plan,
            "entitled": entitled,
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
            "opt_out": bool(opt_out and not env_mode),
            "auto": bool(auto),
            "auto_pending": auto_pending,
            "env_locked": bool(env_mode),
        }
    except Exception:
        return {"has_subscription": False, "billing_status": None,
                "billing_plan": None, "cancel_at": None, "paying": False,
                "billing_period_end": None, "billing_fee_sek": None,
                "house_hash": None,
                "trial_until": None, "trial_days_left": None,
                "trial_state": None,
                "active": False, "status": "inactive", "mode": "local", "email": None,
                "registered": False, "admin": False, "plan": None,
                "entitled": False, "state": "inactive", "last_ok_at": None,
                "last_fallback_at": None, "last_fallback_why": None,
                "fallback_recent": False, "fallback_active": False,
                "shadow_house": bool(shadow_house),
                "opt_out": False, "auto": False,
                "auto_pending": False, "env_locked": False}
