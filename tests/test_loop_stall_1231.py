"""#1231: huvudloopen stod still i ew_settings._write. Låset väntade utan
tidsgräns, och samma värden skrevs om till disk varje gång."""
import json
import os
import subprocess
import sys
import time

import ew_settings


def _prep(monkeypatch, tmp_path):
    path = tmp_path / "energywizard.json"
    monkeypatch.setattr(ew_settings, "PATH", str(path))
    ew_settings._cache.update(mtime=None, data={})
    ew_settings._failed_cache.update(mtime=None, failed=False)
    return path


def test_oforandrade_varden_skriver_inte_om_filen(monkeypatch, tmp_path):
    path = _prep(monkeypatch, tmp_path)
    ew_settings.update(language="sv", theme="dark")
    before = path.stat().st_mtime_ns
    time.sleep(0.02)
    out = ew_settings.update(language="sv")
    assert out["language"] == "sv" and out["theme"] == "dark"
    assert path.stat().st_mtime_ns == before
    assert json.loads(path.read_text()) == {"language": "sv", "theme": "dark"}


def test_andrat_varde_skrivs_och_behaller_ovriga_nycklar(monkeypatch, tmp_path):
    path = _prep(monkeypatch, tmp_path)
    ew_settings.update(language="sv", telemetry_id="x" * 32)
    ew_settings.update(theme="dark")
    assert json.loads(path.read_text()) == {
        "language": "sv", "telemetry_id": "x" * 32, "theme": "dark"}


def test_trasig_fil_skrivs_om_aven_utan_nya_varden(monkeypatch, tmp_path):
    path = _prep(monkeypatch, tmp_path)
    path.write_text("{inte json")
    ew_settings.update()
    assert json.loads(path.read_text()) == {}
    assert ew_settings.load_failed() is False


def test_saknad_fil_skapas_aven_utan_nya_varden(monkeypatch, tmp_path):
    path = _prep(monkeypatch, tmp_path)
    assert not path.exists()
    ew_settings.update()
    assert path.is_file()
    assert json.loads(path.read_text()) == {}


def test_upptaget_las_slapper_inom_tidsgransen(monkeypatch, tmp_path):
    path = _prep(monkeypatch, tmp_path)
    ew_settings.update(language="sv")
    monkeypatch.setattr(ew_settings, "LOCK_WAIT_S", 0.4)
    lock_path = tmp_path / ".energywizard.lock"
    holder = subprocess.Popen(
        [sys.executable, "-c",
         "import fcntl, sys, time\n"
         "lock = open(sys.argv[1], 'a')\n"
         "fcntl.flock(lock, fcntl.LOCK_EX)\n"
         "sys.stdout.write('held\\n'); sys.stdout.flush()\n"
         "time.sleep(30)\n",
         str(lock_path)],
        stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        started = time.monotonic()
        try:
            ew_settings.update(theme="dark")
            raise AssertionError("update väntade ut låset i stället för att ge upp")
        except TimeoutError as e:
            waited = time.monotonic() - started
            assert "upptagen" in str(e)
            assert waited < 2.0
        assert json.loads(path.read_text()) == {"language": "sv"}
    finally:
        holder.kill()
        holder.wait(timeout=5)


def test_last_las_laser_fran_disk_inte_gammal_cache(monkeypatch, tmp_path):
    """Samma invariant som före #1231: en annan process kan ha sparat telemetry_id."""
    path = _prep(monkeypatch, tmp_path)
    ew_settings.update(language="sv")
    stale = dict(ew_settings._cache)
    path.write_text(json.dumps({"language": "sv", "telemetry_id": "x" * 32}))
    os.utime(path, ns=(stale["mtime"], stale["mtime"]))
    ew_settings.update(theme="dark")
    assert json.loads(path.read_text()) == {
        "language": "sv", "telemetry_id": "x" * 32, "theme": "dark"}
