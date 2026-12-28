"""En enda påminnelse till installationer som inte kommit i mål efter 1 dygn.

Emil 2026-12-23: ny installation i Pucioasa fastnade före skanningen och
tystnade — ingen kontaktväg fanns. Produkten själv ska efter ett dygn
säga exakt var det fastnat och erbjuda svarsruta (webben) + en
persistent notification i Home Assistant. Aldrig upprepad spam: en
påminnelse per installation, aldrig till den som kommit i mål
(utrustning sparad + skarp styrning), och den som medvetet väljer
skuggläge/avstår stängs av för alltid (dismissed).

Ren beslutslogik här; texterna bor i webben (i18n, 15 språk) och
HA-notisen översätts via i18n_py. Bara id:n ur fast lista lämnar modulen.
Homey-kontraktet: samma beslut {due, reason, missing, next_step} —
Homey-appen visar en timeline-notis en gång när due blir sant och
svarsrutan postar till samma supportväg med husreferens.
"""
from __future__ import annotations

import time

DUE_AFTER_S = 24 * 3600

# Nästa tryck per saknad sak, i onboarding_status ordning.
NEXT_STEP = {
    "utrustning": "sok_i_mitt_hem",
    "pumpadress": "sok_husdata",
    "pumpborvarde": "sok_i_mitt_hem",
    "batteridrivrutin": "sok_i_mitt_hem",
    "lastmatare": "koppla_elmatare",
    "sakring": "valj_sakring",
    "innetemp": "valj_givare",
}


def decide(settings: dict | None, missing: list | None, sharp: bool,
           installed_at: float | None, now: float | None = None) -> dict:
    """{due, reason, missing, next_step} — due bara en gång, efter 1 dygn.

    reason: "utrustning" (inget sparat), "saknas" (delar saknas) eller
    "skugglage" (allt sparat men inte skarpt). Tom reason = i mål eller
    för tidigt/avstått/redan påmind.
    """
    settings = settings if isinstance(settings, dict) else {}
    now = time.time() if now is None else float(now)
    ids = [m.get("id") for m in (missing or [])
           if isinstance(m, dict) and m.get("id") in NEXT_STEP]
    out = {"due": False, "reason": "", "missing": ids,
           "next_step": NEXT_STEP[ids[0]] if ids else ("sla_pa_skarpt" if not sharp else "")}
    if settings.get("onboarding_reminder_dismissed"):
        return out
    if settings.get("onboarding_reminder_sent_at"):
        return out
    if not ids and sharp:
        return out                      # i mål: aldrig påminn
    if not isinstance(installed_at, (int, float)) or installed_at <= 0:
        return out                      # okänd installationstid: gissa inte
    if now - float(installed_at) < DUE_AFTER_S:
        return out
    out["due"] = True
    out["reason"] = ("utrustning" if "utrustning" in ids
                     else "saknas" if ids else "skugglage")
    return out


def _installed_at() -> float | None:
    try:
        import funnel
        st = funnel._load()
        ts = st.get("installed_at")
        return float(ts) if isinstance(ts, (int, float)) else None
    except Exception:
        return None


def status(cfg: dict | None = None, now: float | None = None) -> dict:
    """Beslutet för det här huset, räknat live ur config + settings."""
    import ew_settings
    import onboarding_status
    import shadow
    settings = ew_settings.load()
    missing = onboarding_status.missing(cfg or {}, settings)
    return decide(settings, missing, sharp=not shadow.active(),
                  installed_at=_installed_at(), now=now)


def mark_sent(now: float | None = None) -> None:
    """Svar skickat från kortet: stänger påminnelsen för alltid."""
    import ew_settings
    ew_settings.update(onboarding_reminder_sent_at=int(now or time.time()))


def mark_notified(now: float | None = None) -> None:
    """HA-notisen är skickad (en gång) — men webbkortet lever kvar
    tills ägaren svarar eller avstår. Förut delade de sent_at, så
    HA-notisen släckte kortet för alltid för den som aldrig öppnade
    EnergyWizard efter notisen (fastnat hus såg aldrig nästa tryck)."""
    import ew_settings
    ew_settings.update(
        onboarding_reminder_notified_at=int(now or time.time()))


def dismiss() -> None:
    import ew_settings
    ew_settings.update(onboarding_reminder_dismissed=True)


def maybe_notify(cfg: dict | None = None, now: float | None = None,
                 send_fn=None) -> bool:
    """HA persistent notification en gång när påminnelsen är due.

    Markeras skickad bara när HA faktiskt tog emot den — ett fel får
    aldrig tysta påminnelsen för alltid, och lyckad sändning upprepas
    aldrig. Dagtid bara, som övriga nudges.
    """
    now = time.time() if now is None else float(now)
    hour = time.localtime(now).tm_hour
    if not (9 <= hour <= 20):
        return False
    try:
        import ew_settings
        if ew_settings.get("onboarding_reminder_notified_at"):
            return False        # HA-notisen går en gång, kortet lever
        st = status(cfg, now=now)
    except Exception:
        return False
    if not st["due"]:
        return False
    if send_fn is None:
        try:
            import homeassistant
            import i18n_py
            lang = i18n_py.language()
            title = i18n_py.tr("EnergyWizard: installationen är inte klar än", lang)
            msg = i18n_py.tr(
                "Det har gått ett dygn och installationen har inte kommit "
                "i mål än. Öppna EnergyWizard så visar vi exakt vad som "
                "saknas och nästa tryck — där kan du också skriva vad du "
                "har för utrustning så hjälper vi dig vidare.", lang)
            send_fn = lambda: homeassistant.send_persistent_notification(
                "energywizard_onboarding_reminder", "🧭 " + title, msg)
        except Exception:
            return False
    try:
        if not send_fn():
            return False
    except Exception:
        return False
    mark_notified(now)
    return True
