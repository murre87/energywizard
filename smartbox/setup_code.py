"""Engångskod för första lösenordet (batch 3 punkt 32).

Portarna är öppna på LAN innan lösenord valts, så vem som helst på
nätverket kunde hinna välja lösenord före ägaren. Koden genereras vid
första behov, sparas i ew_settings (datamappen) och skrivs i
serverloggen tills lösenordet är satt. Den som installerar läser den
i loggen (docker compose logs / HA-tilläggets logg) och skriver in den
i startguiden. EW_SETUP_CODE i miljön vinner (för den som sätter upp
åt någon annan). Via HA Ingress behövs ingen kod: HA har redan loggat
in ägaren.

Ren logik här så den går att testa utan server; lagringen bor i
webdashboard/app.py.
"""
import hmac
import os
import secrets


def normalize(code) -> str:
    return "".join(str(code or "").split()).replace("-", "").upper()


def generate() -> str:
    # 8 tecken ur ett alfabet utan förväxlingsbara tecken (0/O, 1/I/L).
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(alphabet) for _ in range(8))
    return raw[:4] + "-" + raw[4:]


def env_code() -> str:
    return os.environ.get("EW_SETUP_CODE", "").strip()


def verify(given, stored) -> bool:
    expected = normalize(env_code() or stored)
    if not expected:
        return False
    return hmac.compare_digest(normalize(given).encode(), expected.encode())
