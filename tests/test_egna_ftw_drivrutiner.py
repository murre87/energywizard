"""Egna FTW-drivrutiner (idé från srcfl/home-assistant-addons#92): .lua i EW_FTW_USER_DRIVERS syns i guidens lista."""
import asyncio
from pathlib import Path

from drivers import ftw_device
from test_batteristyrning_2026_11_06 import _wd

ROOT = Path(__file__).resolve().parent.parent
EGEN = '''DRIVER = {
  id = "min-vaxelriktare",
  name = "Min växelriktare",
  manufacturer = "Hemma",
  capabilities = {"pv", "battery"},
}
PROTOCOL = "modbus"
function driver_init(c) end
function driver_poll() return 5000 end
'''


def test_egen_drivrutin_i_listan(tmp_path, monkeypatch):
    (tmp_path / "min-vaxelriktare.lua").write_text(EGEN)
    (tmp_path / "pixii.lua").write_text(EGEN)          # inbyggd finns: den egna med samma namn syns inte
    monkeypatch.setenv(ftw_device.USER_DIR_ENV, str(tmp_path))
    d = asyncio.run(_wd().ftw_drivers())["drivers"]
    egna = [x for x in d if x["own"]]
    assert [x["id"] for x in egna] == ["min-vaxelriktare"]
    assert egna[0]["manufacturer"] == "Hemma" and egna[0]["capabilities"] == ["pv", "battery"]
    assert sum(1 for x in d if x["id"] == "pixii") == 1 and not next(x for x in d if x["id"] == "pixii")["own"]


def test_utan_egen_mapp_bara_inbyggda(monkeypatch):
    monkeypatch.delenv(ftw_device.USER_DIR_ENV, raising=False)
    d = asyncio.run(_wd().ftw_drivers())["drivers"]
    assert d and not any(x["own"] for x in d)


def test_tillagget_pekar_ut_mappen():
    run = (ROOT / "ha-addon/smartbox/rootfs/run.sh").read_text()
    assert 'export EW_FTW_USER_DRIVERS="$EW_HOME/ftw_drivers"' in run
