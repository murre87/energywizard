"""Konkret nästa steg för planner-väntande hus (veckokoll 2026-12-30 punkt 7).

150 skugghus bar planner:waiting: registrerade eller på väg att
registreras anonymt, men planeraren anropades aldrig och ingen yta sade
vad ägaren skulle trycka. Samma mönster som Homey-notisen och
onboarding-påminnelsen: ett enda konkret steg, en gång, aldrig tjat.

- Väntande = planner_auto säger planner:waiting (ingen nyckel, inget
  opt-out, inget tidigare nej, ingen uttrycklig miljö). Ägarens nej
  respekteras alltid: då finns inget kort.
- Kortet visas först när huset observerats väntande i ett dygn
  (planner_waiting_since stämplas vid första observationen i
  huvudloopen/webben/appen). Nyinstallationer kopplas automatiskt
  inom minuter och ska aldrig se kortet.
- När kortet faktiskt visas stämplas planner_next_step_shown_at en
  gång. Telemetrin skickar då planner:next_step_shown (bara taggen,
  ingen tid) så aktiveringsgraden går att mäta: andelen hus som
  börjar anropa planeraren efter att kortet visats.
- "Inte nu" stänger kortet för alltid (dismissed). HA-notisen går en
  gång dagtid, som onboarding-påminnelsen; kortet lever kvar i
  webben/appen tills ägaren ansluter eller avstår.
"""
from __future__ import annotations

import time

DUE_AFTER_S = 24 * 3600


def waiting(get=None, environ=None) -> bool:
    try:
        import planner_auto
        return planner_auto.telemetry_tag(get=get, environ=environ) == "planner:waiting"
    except Exception:
        return False


def _ts(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def observe(now=None, get=None, update=None, environ=None) -> bool:
    """Stämpla första väntande-observationen. Returnerar due (kortet
    ska visas): väntande i minst ett dygn och inte avstått."""
    now = time.time() if now is None else float(now)
    if get is None or update is None:
        import ew_settings
        get = get or ew_settings.get
        update = update or ew_settings.update
    if get("planner_next_step_dismissed"):
        return False
    if not waiting(get=get, environ=environ):
        return False
    since = _ts(get("planner_waiting_since"))
    if since is None:
        update(planner_waiting_since=int(now))
        return False
    return now - since >= DUE_AFTER_S


def due(now=None, get=None, update=None, environ=None) -> bool:
    return observe(now=now, get=get, update=update, environ=environ)


def mark_shown(now=None, get=None, update=None) -> None:
    """Kortet visas i WD/app: stämpla en gång för aktiveringsmätningen."""
    if get is None or update is None:
        import ew_settings
        get = get or ew_settings.get
        update = update or ew_settings.update
    if not _ts(get("planner_next_step_shown_at")):
        update(planner_next_step_shown_at=int(now or time.time()))


def shown(get=None) -> bool:
    try:
        if get is None:
            import ew_settings
            get = ew_settings.get
        return bool(_ts(get("planner_next_step_shown_at")))
    except Exception:
        return False


def dismiss(update=None) -> None:
    if update is None:
        import ew_settings
        update = ew_settings.update
    update(planner_next_step_dismissed=True)


def maybe_notify(now=None, send_fn=None, get=None, update=None) -> bool:
    """HA persistent notification en gång när kortet är due, dagtid.
    Markeras bara när HA tog emot den — ett fel tystar den aldrig."""
    now = time.time() if now is None else float(now)
    if not (9 <= time.localtime(now).tm_hour <= 20):
        return False
    if get is None or update is None:
        import ew_settings
        get = get or ew_settings.get
        update = update or ew_settings.update
    try:
        if get("planner_next_step_notified_at"):
            return False
        if not due(now=now, get=get, update=update):
            return False
    except Exception:
        return False
    if send_fn is None:
        try:
            import homeassistant
            import i18n_py
            lang = i18n_py.language()
            title = i18n_py.tr("EnergyWizard: molnplaneringen väntar", lang)
            msg = i18n_py.tr(
                "Huset är registrerat för molnplaneringen men planeraren "
                "har aldrig anropats, så ingen plan räknas ännu. Öppna "
                "EnergyWizard och tryck Anslut molnplaneringen i "
                "nästa-steg-kortet — det tar ett tryck och ändrar inte "
                "skuggläget.", lang)
            send_fn = lambda: homeassistant.send_persistent_notification(
                "energywizard_planner_next_step", "🧭 " + title, msg)
        except Exception:
            return False
    try:
        if not send_fn():
            return False
    except Exception:
        return False
    update(planner_next_step_notified_at=int(now))
    mark_shown(now=now, get=get, update=update)
    return True
