"""HA-tilläggets config.yaml: det Mikael möter vid installation på HAOS.

Ingress-användaren räknas som ägare (smartbox/webauth.py), så panelen måste
vara admin-only. Översättningarna ska täcka de options som faktiskt läses.
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / "ha-addon" / "smartbox"


def _config():
    return yaml.safe_load((ADDON / "config.yaml").read_text(encoding="utf-8"))


def test_panelen_ar_bara_for_ha_administratorer():
    cfg = _config()
    assert cfg["ingress"] is True
    assert cfg["panel_admin"] is True


def test_arkitekturer_och_portar():
    cfg = _config()
    assert set(cfg["arch"]) == {"amd64", "aarch64"}
    assert cfg["ingress_port"] == 8503
    assert set(cfg["ports"]) == {"8503/tcp", "8502/tcp"}


def test_oversattningar_tacker_last_options():
    schema = set(_config()["schema"])
    # Gamla telemetrival läses inte och behöver ingen översättning.
    last = schema - {"telemetry_opt_in", "anonymous_ping", "telemetry_endpoint"}
    for lang in ("sv", "en"):
        tr = yaml.safe_load((ADDON / "translations" / f"{lang}.yaml").read_text(encoding="utf-8"))
        assert set(tr["configuration"]) == last, lang
