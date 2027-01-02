"""#457: full databasdisk syns även när overlay-/ fortfarande är ledig."""
from collections import namedtuple
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))

import env_errors  # noqa: E402
import storage_watch as sw  # noqa: E402

Usage = namedtuple("Usage", "total used free")


def _usage(pct, free_gb, total_gb=100.0):
    total = int(total_gb * 1e9)
    free = int(free_gb * 1e9)
    used = int(total * pct / 100.0)
    return Usage(total, used, free)


def test_measure_disk_tar_datavolymen_nar_slash_ar_ledig(monkeypatch, tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("PGDATA", str(data / "pgdata"))
    monkeypatch.setenv("EW_SETTINGS_PATH", str(data / "energywizard.json"))

    def fake_usage(path):
        resolved = str(Path(path).resolve())
        if resolved == str(data.resolve()) or resolved.startswith(str(data.resolve()) + "/"):
            return _usage(97, 0.4)
        return _usage(8, 90)

    import shutil
    monkeypatch.setattr(shutil, "disk_usage", fake_usage)

    disk = sw.measure_disk()
    assert disk.free / 1e9 < 1.0
    assert disk.used / disk.total * 100 >= 95.0


def test_full_datavolym_rapporteras_inte_som_databasfel(monkeypatch, tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("PGDATA", str(data / "pgdata"))
    monkeypatch.setenv("EW_SETTINGS_PATH", str(data / "energywizard.json"))

    def fake_usage(path):
        resolved = str(Path(path).resolve())
        if resolved == str(data.resolve()) or resolved.startswith(str(data.resolve()) + "/"):
            return _usage(97, 0.4)
        return _usage(8, 90)

    import shutil
    monkeypatch.setattr(shutil, "disk_usage", fake_usage)
    env_errors._disk_full_at["at"] = 0.0
    assert env_errors._disk_critical() is True
    assert env_errors.should_report_db("PoolTimeout") is False
    assert env_errors.should_report_db("DatabaseBackoff") is False


def test_ledig_datavolym_rapporterar_riktig_poolbugg(monkeypatch, tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("PGDATA", str(data / "pgdata"))
    monkeypatch.setenv("EW_SETTINGS_PATH", str(data / "energywizard.json"))

    def fake_usage(path):
        return _usage(20, 40)

    import shutil
    monkeypatch.setattr(shutil, "disk_usage", fake_usage)
    env_errors._disk_full_at["at"] = 0.0
    assert env_errors._disk_critical() is False
    assert env_errors.should_report_db("PoolTimeout") is True


def test_kandidater_tar_med_config_data_och_pgdata(monkeypatch, tmp_path):
    config = tmp_path / "config"
    config.mkdir()
    monkeypatch.setenv("PGDATA", str(config / "pgdata"))
    paths = sw.disk_candidates()
    assert str(config.resolve()) in paths or str((config / "pgdata").resolve()) in paths
    assert "/" in paths
