"""Engångsnotis till telefonen om den frivilliga registreringen (Emil 2026-12-14).

Registreringskortet i webdashboarden (portal_signup.py, PR #894) syns bara för den som
öppnar EnergyWizard. Den här modulen skickar samma uppmaning en enda gång som notis till
telefonen via Home Assistants notify-tjänst (notifier.py, samma väg som alla andra
aviseringar, på användarens språk via i18n).

Anti-spam-regler:
- bara oregistrerade som inte klickat bort kortet ("Inte nu"),
- tidigast ett dygn efter att versionen först kördes (nya installationer hinner bli klara),
- bara dagtid (10-20 lokal tid),
- högst ett försök per dygn tills den levererats, sedan aldrig igen,
- går att stänga av med notiskategorin "system" (notify_prefs.py).

Hushåll utan Home Assistant-telefon nås via push till EnergyWizard-appen
(push_notify.py) om den är påslagen där; annars ser de kortet i dashboarden.
Grunden fungerar utan registrering, notisen är bara ett erbjudande.
"""
import time

GRACE_DAYS = 1
RETRY_DAYS = 1

TITLE = "✨ Få den smarta planeringen för ditt hus"
MESSAGE = ("Registrera dig gratis med e-post så planerar EnergyWizard värmen innan kylan kommer, "
           "förvärmer på billig el i stället för tillsats på dyr och optimerar batteri, bil och "
           "varmvatten i en plan. Förbättringar sker i molnet, utan att du uppdaterar lokalt. "
           "Öppna EnergyWizard och registrera dig på Hem. Grunden fungerar utan registrering.")


def maybe_notify(now_ts: float | None = None, local_hour: int | None = None, send_fn=None) -> bool:
    """Skickar registreringsnotisen en gång. Returnerar True om den skickades nu."""
    try:
        import ew_settings
        import portal_signup
    except Exception:
        return False
    state = portal_signup.state()
    if state.get("entitled") or state["dismissed"]:
        return False
    if ew_settings.get("portal_notify_sent"):
        return False
    ts = float(now_ts if now_ts is not None else time.time())
    since = float(ew_settings.get("portal_notify_since", 0) or 0)
    if since <= 0:
        ew_settings.update(portal_notify_since=int(ts))
        return False
    if (ts - since) < GRACE_DAYS * 86400:
        return False
    if local_hour is None:
        try:
            import datetime
            import nordpool
            local_hour = datetime.datetime.now(nordpool.price_timezone()).hour
        except Exception:
            local_hour = time.localtime(ts).tm_hour
    if not (10 <= int(local_hour) <= 20):
        return False
    last_try = float(ew_settings.get("portal_notify_last_try", 0) or 0)
    if last_try > 0 and (ts - last_try) < RETRY_DAYS * 86400:
        return False
    ew_settings.update(portal_notify_last_try=int(ts))
    sender = send_fn
    if sender is None:
        try:
            import notifier
            sender = lambda t, m: notifier.send_emil(t, m, {"tag": "portal_signup"}, key="system")
        except Exception:
            return False
    if sender(TITLE, MESSAGE):
        ew_settings.update(portal_notify_sent=int(ts))
        return True
    return False
