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


def state() -> dict:
    """{registered, email, plan, dismissed}. API-nyckeln ingår aldrig."""
    d = _saved()
    registered = bool(d.get("api_key"))
    return {"registered": registered,
            "email": d.get("email") if registered else None,
            "plan": d.get("plan") if registered else None,
            "dismissed": bool(d.get("dismissed"))}


def register(email: str) -> dict:
    email = str(email or "").strip().lower()
    if not news_signup.valid_email(email):
        raise PortalError(_INVALID_EMAIL)
    try:
        r = requests.post(f"{ENDPOINT}/register",
                          json={"house_hash": telemetry.house_hash(), "email": email}, timeout=15)
    except Exception:
        raise PortalError(_UNREACHABLE)
    if r.status_code == 400:
        raise PortalError(_INVALID_EMAIL)
    if not r.ok:
        raise PortalError(_FAILED)
    j = r.json() or {}
    if not j.get("api_key"):
        raise PortalError(_FAILED)
    ew_settings.update(**{KEY: {"email": email, "plan": j.get("plan") or "beta_free",
                                "api_key": j["api_key"], "dismissed": True}})
    return state()


def dismiss() -> dict:
    ew_settings.update(**{KEY: {**_saved(), "dismissed": True}})
    return state()
