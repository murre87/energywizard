"""#1219: huvudloopen stod still i log_load_breakdown på INSERT-raden.

Anslutningens statement_timeout är 5 min. En minutlogg som väntar så länge
håller livstecknet över stilleståndsgränsen. Skrivningen har ett eget kort tak,
och katalogen frågas inte om varje minut när tabellen redan är känd.
"""
import os
import time

import psycopg

from logger import _LOAD_BREAKDOWN_WRITE_TIMEOUT, _LOAD_BREAKDOWN_POOL_TIMEOUT_S


def test_skrivtaket_ligger_under_stillestandsgransen():
    assert _LOAD_BREAKDOWN_WRITE_TIMEOUT == "2s"
    assert _LOAD_BREAKDOWN_POOL_TIMEOUT_S == 2


def test_last_insert_slapper_inom_tidsgransen_nar_tabellen_ar_last(smartbox, db):
    """En ACCESS EXCLUSIVE-läsning får inte hålla huvudloopen i minuter."""
    smartbox._load_breakdown_schema_ok = False
    smartbox.init_load_breakdown_db()
    host = os.environ.get("TEST_DB_HOST", "localhost")
    locker = psycopg.connect(
        f"host={host} user={os.environ['POSTGRES_USER']} "
        f"password={os.environ['POSTGRES_PASSWORD']} dbname={os.environ['POSTGRES_DB']}"
    )
    try:
        locker.execute("BEGIN")
        locker.execute("LOCK TABLE load_breakdown IN ACCESS EXCLUSIVE MODE")
        started = time.monotonic()
        assert smartbox.log_load_breakdown(2000, 500, 700, 300, 500) is False
        waited = time.monotonic() - started
        assert waited < 3.0
    finally:
        locker.rollback()
        locker.close()
    assert smartbox.log_load_breakdown(2100, 500, 700, 300, 600) is True
