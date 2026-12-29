"""Registrering för kundportalen/optimeringsmotorn (mjuka incitament, Emil 2026-12-14).

Grunden (drivrutiner, dashboard, säkerhetsspärrar) är öppen och fungerar utan registrering.
Den som registrerar sig med e-post får optimeringsmotorn i molnet: den planerar värmen innan
kylan kommer, förvärmer på billig el i stället för tillsats på dyr, och optimerar batteri, bil
och varmvatten i en plan. Alla förbättringar av optimeringen sker där och når registrerade
utan att de behöver uppdatera lokalt.

Registreringen går till plannerns POST /register med husets anonymiserade hash (samma som
telemetrin) + e-post, och ger en API-nyckel tillbaka. Nyckeln sparas lokalt i
/data/energywizard.json och lämnas aldrig ut via webb-API:t.
"""
import os

import requests

import ew_settings
import news_signup
import telemetry

KEY = "portal_signup"
# Admin/utvecklare (Emil 2026-12-15: "jag är väl admin som har allt detta ändå"): full
# premiumrättighet utan att registrera det egna huset. Flaggan sätts bara i konfigfilen
# (/data/energywizard.json: "premium_admin": true) — det finns ingen UI-/API-väg att
# sätta den, så vanliga användare kan inte låsa upp premium själva.
ADMIN_KEY = "premium_admin"
ENDPOINT = os.environ.get("EW_PLANNER_ENDPOINT", "https://energywizzard.profitalgos.com/planner").rstrip("/")

_INVALID_EMAIL = "Skriv en giltig e-postadress."
_UNREACHABLE = "Kunde inte nå servern just nu. Försök igen om en stund."
_FAILED = "Registreringen gick inte igenom. Försök igen senare."
_PUBLIC_ERRORS = {m: m for m in (_INVALID_EMAIL, _UNREACHABLE, _FAILED)}


class PortalError(Exception):
    """Ett fel med en text som går att visa för användaren."""


def public_error_message(error: PortalError) -> str:
    return _PUBLIC_ERRORS.get(str(error), _FAILED)


def _saved() -> dict:
    d = ew_settings.get(KEY)
    return d if isinstance(d, dict) else {}


def admin() -> bool:
    """Adminflaggan ur konfigfilen. Bara exakt true räknas."""
    return ew_settings.get(ADMIN_KEY) is True


def entitled() -> bool:
    """Premiumrättighet: registrerad hos plannern eller adminflagga i konfigfilen.
    Registrering via planner-aktiveringen (planner_token, odlan 2026-12-16)
    räknas också — annars frågar Lampor efter e-post trots registrering.
    Har ägaren stängt av molnplaneringen (planner_opt_out, 2026-12-26)
    är premium av med den, admin undantagen: avstängt ska vara avstängt
    överallt, aldrig låtsas vara på."""
    if admin():
        return True
    if ew_settings.get("planner_opt_out") is True:
        return False
    return bool(_saved().get("api_key")) or bool(ew_settings.get("planner_token"))


def state() -> dict:
    """{registered, admin, entitled, email, plan, dismissed}. API-nyckeln ingår aldrig."""
    d = _saved()
    registered = bool(d.get("api_key")) or bool(ew_settings.get("planner_token"))
    is_admin = admin()
    return {"registered": registered,
            "admin": is_admin,
            "entitled": entitled(),
            "email": d.get("email") if registered else None,
            "plan": d.get("plan") if registered else None,
            "dismissed": bool(d.get("dismissed") or d.get("email_dismissed")),
            "email_dismissed": bool(d.get("email_dismissed")),
            "opt_out": ew_settings.get("planner_opt_out") is True}


def register(email: str) -> dict:
    email = str(email or "").strip().lower()
    if not news_signup.valid_email(email):
        raise PortalError(_INVALID_EMAIL)
    hh = telemetry.house_hash()
    try:
        r = requests.post(f"{ENDPOINT}/register",
                          json={"house_hash": hh, "email": email}, timeout=15)
    except Exception:
        raise PortalError(_UNREACHABLE)
    if r.status_code == 400:
        raise PortalError(_INVALID_EMAIL)
    if not r.ok:
        raise PortalError(_FAILED)
    j = r.json() or {}
    if not j.get("api_key"):
        raise PortalError(_FAILED)
    # Aktiv registrering är ett ja: en tidigare avstängning av
    # molnplaneringen (planner_opt_out) ska inte ligga kvar och
    # motsäga den.
    # Nyckeln MÅSTE också till planner_token: /register roterar nyckeln på
    # servern, och planeringsbryggan läser bara planner_token. Sparades den
    # bara i portal_signup satt bryggan kvar med den gamla, döda nyckeln och
    # huset blev tyst i planeraren (Daniel-huset 2026-12-26, skarpt utan
    # molnplan i 48 h). Uttrycklig EW_PLANNER_MODE i miljön vinner ändå i
    # bryggan, så planner_mode här tvingar ingenting på den som valt lokalt.
    ew_settings.update(planner_opt_out=False,
                       planner_token=j["api_key"],
                       planner_mode="remote",
                       planner_url=ENDPOINT,
                       planner_status="waiting",
                       planner_house_hash=hh,
                       # Uttrycklig null = ingen gratisperiod (betalande/
                       # vip): rensa gammalt datum så påminnelserna tystnar.
                       **({"planner_trial_until": j.get("trial_until")}
                          if "trial_until" in j else {}),
                       **{KEY: {"email": email, "plan": j.get("plan") or "beta_free",
                                "api_key": j["api_key"], "dismissed": True,
                                "anonymous": False}})
    return state()


def dismiss() -> dict:
    """Dölj e-postkortet. Sedan 2026-12-26 är kortet bara ett erbjudande
    om månadsrapport på e-post — molnplaneringen är på ändå, anonymt —
    så ett nej här får inte stänga av automatiken. Därför en egen
    flagga (email_dismissed); den gamla dismissed betyder fortfarande
    ett tidigare nej till registrering och respekteras av planner_auto."""
    ew_settings.update(**{KEY: {**_saved(), "email_dismissed": True}})
    return state()
