"""Skugglägesrapporten som säljer (Emil 2026-12-15, punkt 2).

Efter 30 räknade dygn i skuggläge får hushållet en automatisk rapport: "så här ser det
ut i ditt hus". Siffrorna är samma som Sparat-kortet (savings.py total_benefit, samma
formel överallt): styrningsbesparingen (tajmning + spa) är huvudvärdet, total nytta
inkl. solel visas separat, och solel/elstöd blandas aldrig in i styrningen. Nivåerna
är savings egna: under 30 räknade dygn ingen rapport (samlar data), 30-59 dygn
uppskattad månadstakt och märkt som uppskattad, 60+ dygn fast månadsvärde.

Ärlighet om vad siffran är: i skuggläge har EnergyWizard ännu inte styrt något, så
rapporten säger det rakt ut och pekar på vad som händer när skarp styrning slås på
(och vad registrering ger). Den påstår inte att EnergyWizard redan sparat pengarna.
Inga lås: grunden och säkerhetsspärrarna fungerar utan registrering och utan rapporten.

Anti-spam som portal_notify.py:
- bara hushåll i skuggläge (env-tvingat skuggläge får kortet men ingen notis, eftersom
  skarp styrning inte kan slås på därifrån - samma regel som shadow.maybe_nudge),
- en notis vid 30 dygn och en uppdaterad vid 60 dygn, sedan aldrig igen (ett hus som
  redan passerat 60 får bara 60-rapporten, inte båda),
- bara dagtid (10-20 lokal tid), högst ett försök per dygn tills den levererats,
- kortet går att klicka bort ("Inte nu") och då kommer inga fler rapportnotiser,
- notiskategorin "system" stänger av notisen (notify_prefs.py via notifier.py).

Rapportkortet visas i webdashboarden och ewapp tills det klickas bort eller skarp
styrning slås på. Texterna är klarspråk på svenska och översätts via i18n-ordlistan
(en/cs); ordet MPC används aldrig.
"""
import os
import time

RETRY_DAYS = 1
MILESTONES = (30, 60)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def build_report(benefit) -> dict | None:
    """Rapporten ur savings.total_benefit-dictet, eller None under 30 räknade dygn.

    Månadsvärdena tas ur benefitets egna fält (samma formel som Sparat-kortet:
    periodmatchat mot de räknade dygnen, exkl. tillfälligt elstöd). Saknas fälten
    räknas de med samma formel ur totalerna, aldrig ur en annan period."""
    if not isinstance(benefit, dict):
        return None
    days = int(_num(benefit.get("days")) or 0)
    if days < 30:
        return None
    level = benefit.get("level") or ("fixed" if days >= 60 else "estimated")
    if level == "collecting":
        return None
    estimated = level != "fixed"
    steering_kr = _num(benefit.get("steering_kr")) or 0.0
    ex_support = _num(benefit.get("benefit_ex_support_kr"))
    if ex_support is None:
        ex_support = _num(benefit.get("total_kr")) or 0.0
    steering_monthly = _num(benefit.get(
        "steering_monthly_estimated_kr" if estimated else "steering_monthly_kr"))
    if steering_monthly is None:
        steering_monthly = round(steering_kr * 30.4375 / days, 0)
    total_monthly = _num(benefit.get(
        "total_monthly_estimated_kr" if estimated else "monthly_kr"))
    if total_monthly is None:
        total_monthly = round(ex_support * 30.4375 / days, 0)
    items = {i.get("key"): _num(i.get("kr")) or 0.0
             for i in (benefit.get("items") or []) if isinstance(i, dict)}
    return {
        "milestone": 60 if days >= 60 else 30,
        "level": "estimated" if estimated else "fixed",
        "estimated": estimated,
        "days": days,
        "since": benefit.get("since"),
        "steering_monthly_kr": steering_monthly,
        "total_monthly_kr": total_monthly,
        "steering_kr": round(steering_kr, 0),
        "total_kr": round(_num(benefit.get("total_kr")) or 0.0, 0),
        # Solel och elstöd som egna poster, aldrig inbakade i styrningen.
        "solar_kr": round(items.get("solar_self", 0.0) + items.get("solar_sold", 0.0), 0),
        "support_kr": round(items.get("support", 0.0), 0),
    }


def dismissed() -> bool:
    try:
        import ew_settings
        return bool(ew_settings.get("shadow_report_dismissed"))
    except Exception:
        return False


def dismiss() -> dict:
    import ew_settings
    ew_settings.update(shadow_report_dismissed=int(time.time()))
    return {"dismissed": True}


def state(benefit) -> dict:
    """Kortets läge för wd/ewapp: rapporten (eller None) + bortklickad eller inte."""
    return {"dismissed": dismissed(), "report": None if dismissed() else build_report(benefit)}


def _unit() -> str:
    try:
        import nordpool
        unit = (nordpool.cost_settings() or {}).get("symbol") or "kr"
        return "kr" if unit == "SEK" else unit
    except Exception:
        return "kr"


def notification_text(report: dict, unit: str | None = None) -> tuple[str, str]:
    """(rubrik, text) på klarspråk. Siffrorna står i texten så i18n-ordlistan kan
    översätta meningarna med #/{a}-platshållare på användarens språk (en/cs)."""
    unit = unit or _unit()
    days = int(report["days"])
    steering = int(round(report["steering_monthly_kr"]))
    total = int(round(report["total_monthly_kr"]))
    title = f"📊 Din rapport efter {report['milestone']} dygn i skuggläge"
    if report["estimated"]:
        first = (f"Vi har räknat på {days} dygn i ditt hus. Styrningsbesparingen "
                 f"uppskattas till ca {steering} {unit}/mån, räknat mot ett vanligt "
                 f"hushåll utan styrning.")
    else:
        first = (f"Vi har räknat på {days} dygn i ditt hus. Styrningsbesparingen "
                 f"är ca {steering} {unit}/mån, räknat mot ett vanligt hushåll "
                 f"utan styrning.")
    msg = (
        first
        + f" Total nytta inkl. solel är ca {total} {unit}/mån, där solel och elstöd "
          "räknas separat."
        + " EnergyWizard har ännu inte styrt något i skuggläget."
        + " Öppna EnergyWizard och slå på skarp styrning så börjar den flytta värme, "
          "laddning och varmvatten till billiga timmar automatiskt."
        + " Registrerar du dig gratis får du dessutom den smarta planeringen som "
          "förbättras i molnet."
        + " Grunden fungerar utan registrering."
    )
    return title, msg


_fetch = {"at": 0.0, "benefit": None}


def _benefit_now(ts: float):
    """Benefit ur savings-cachen (bakgrundstråd, blockerar aldrig huvudloopen).
    Högst en hämtning i timmen: rapporten är ett dygnsbeslut, inte en minutfråga."""
    if ts - _fetch["at"] < 3600:
        return _fetch["benefit"]
    _fetch["at"] = ts
    _fetch["benefit"] = _benefit_fresh()
    return _fetch["benefit"]


def _benefit_fresh():
    try:
        import datetime

        import savings
        from database_engine import engine
        try:
            import nordpool
            today = datetime.datetime.now(nordpool.price_timezone()).date().isoformat()
        except Exception:
            today = datetime.date.today().isoformat()
        with engine.connect() as conn:
            _all, benefit = savings.cached(conn, today)
        return benefit
    except Exception:
        return None


def maybe_notify(benefit=None, now_ts: float | None = None,
                 local_hour: int | None = None, send_fn=None) -> bool:
    """Skickar 30-dygnsrapporten en gång och 60-dygnsuppdateringen en gång.
    Returnerar True om en notis skickades nu."""
    try:
        import ew_settings
        import shadow
    except Exception:
        return False
    if not shadow.active():
        return False
    if os.environ.get("SHADOW_MODE", "").strip().lower() in ("1", "true", "ja", "yes"):
        return False
    if dismissed():
        return False
    if ew_settings.get("shadow_report_60_sent"):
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
    last_try = float(ew_settings.get("shadow_report_last_try", 0) or 0)
    if last_try > 0 and (ts - last_try) < RETRY_DAYS * 86400:
        return False
    if benefit is None:
        benefit = _benefit_now(ts)
    report = build_report(benefit)
    if report is None:
        return False
    milestone = report["milestone"]
    if ew_settings.get(f"shadow_report_{milestone}_sent"):
        return False
    ew_settings.update(shadow_report_last_try=int(ts))
    sender = send_fn
    if sender is None:
        try:
            import notifier
            sender = lambda t, m: notifier.send_emil(  # noqa: E731
                t, m, {"tag": "shadow_report"}, key="system")
        except Exception:
            return False
    title, msg = notification_text(report)
    if sender(title, msg):
        upd = {f"shadow_report_{milestone}_sent": int(ts)}
        if milestone == 60:
            upd["shadow_report_30_sent"] = int(ts)   # redan förbi 60: ingen dubbelnotis
        ew_settings.update(**upd)
        return True
    return False
