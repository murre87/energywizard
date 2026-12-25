"""Full disk och databasen nere: användarens miljö, aldrig ett felärende (Emil 2026-11-13)."""
import builtins
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))
import env_errors  # noqa: E402


def test_klassning():
    for t in ("DiskFull", "PoolTimeout", "OperationalError", "IdleInTransactionSessionTimeout"):
        assert env_errors.is_env(t)
    assert env_errors.is_env(None, type("E", (), {"sqlstate": "25P03"})())
    assert not env_errors.is_env("TypeError")
    assert env_errors.is_env_key("logger.log_status: DiskFull")
    assert not env_errors.is_env_key("gpm.evaluate: TypeError")


def test_ingen_rapport_men_besked(monkeypatch):
    import telemetry
    sent, noted = [], []
    monkeypatch.setattr(telemetry, "report_error", lambda *a: sent.append(a))
    monkeypatch.setattr(env_errors, "note", lambda t: noted.append(t))
    monkeypatch.setattr(env_errors, "_disk_critical", lambda: False)   # #457: oberoende av testmaskinens disk
    env_errors._disk_full_at["at"] = 0.0
    monkeypatch.setattr(telemetry, "OPT_IN", True)
    orig = builtins.print
    try:
        telemetry.install_error_hook({})
        try:
            raise type("PoolTimeout", (Exception,), {})("couldn't get a connection after 30.00 sec")
        except Exception as e:
            print(f"❌ get_all_overrides(): {e}")
        try:
            raise type("TypeError", (Exception,), {})("x")
        except Exception:
            print("❌ något gick fel")
    finally:
        builtins.print = orig
    import time
    time.sleep(0.3)
    assert noted == ["PoolTimeout"]
    kinds = sorted(a[2] for a in sent)
    assert kinds == ["DatabaseUnavailable", "TypeError"]       # databasen nere = ett samlat fel, inte 28
    assert [a[1] for a in sent if a[2] == "DatabaseUnavailable"] == ["database"]


def test_samlaren_listar_samma_typer():
    src = (ROOT / "telemetry-collector/app.py").read_text()
    for t in env_errors.TYPES:
        assert f'"{t}"' in src, t


def test_husets_logg_visar_varning():
    import ew_journal
    assert ew_journal.level_of("❌ get_settings: couldn't get a connection after 30.00 sec") == "varning"
    assert ew_journal.level_of("❌ Fel vid loggning till databas: DiskFull") == "varning"
    assert ew_journal.level_of("❌ något annat") == "fel"


def test_full_disk_doljer_databasfelet(monkeypatch):
    import time
    monkeypatch.setattr(env_errors, "_disk_critical", lambda: False)
    env_errors._disk_full_at["at"] = 0.0
    assert env_errors.should_report_db("PoolTimeout") is True
    assert env_errors.should_report_db("DiskFull") is False
    assert env_errors.should_report_db("PoolTimeout") is False       # disken full nyligen: miljön, ingen rapport
    env_errors._disk_full_at["at"] = time.time() - 90000
    assert env_errors.should_report_db("OperationalError") is True


def test_full_disk_som_pooltimeout_rapporteras_inte_457(monkeypatch):
    """#457: full disk visar sig som PoolTimeout/DatabaseBackoff, inte
    DiskFull - telemetrin ska inte återöppna ärendet för användarens disk."""
    env_errors._disk_full_at["at"] = 0.0
    monkeypatch.setattr(env_errors, "_disk_critical", lambda: True)
    assert env_errors.should_report_db("PoolTimeout") is False
    assert env_errors.should_report_db("DatabaseBackoff") is False
    # Plats frigjord och felet kvarstår: rapporteras igen (riktig poolbugg
    # ska inte försvinna ur sikte).
    monkeypatch.setattr(env_errors, "_disk_critical", lambda: False)
    env_errors._disk_full_at["at"] = 0.0
    assert env_errors.should_report_db("PoolTimeout") is True
