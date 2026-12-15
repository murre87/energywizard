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


def test_marketplace_repository_yaml():
    """Supervisor laddar inte repositoryt alls utan giltig repository.yaml i roten."""
    repo = yaml.safe_load((ROOT / "repository.yaml").read_text(encoding="utf-8"))
    assert repo["name"]
    assert repo["url"] == "https://github.com/murre87/energywizard"
    assert repo["maintainer"]


def test_marketplace_config_kravfalt():
    """Fälten add-on-butiken kräver för att visa och installera tillägget."""
    cfg = _config()
    for falt in ("name", "version", "slug", "description", "arch", "image"):
        assert cfg[falt], falt
    assert cfg["slug"] == ADDON.name
    # Färdig multi-arch-bild (manifestlista amd64+aarch64) på GHCR: Supervisor
    # hämtar image:version, så ingen {arch}-mall ska användas.
    assert cfg["image"] == "ghcr.io/murre87/energywizard"
    assert "{arch}" not in cfg["image"]
    assert cfg["panel_icon"].startswith("mdi:")
    assert cfg["panel_title"] == "EnergyWizard"
    assert cfg["url"] == "https://github.com/murre87/energywizard"
    assert cfg["startup"] == "application"
    assert cfg["boot"] == "auto"
    assert cfg["homeassistant_api"] is True


def test_marketplace_butiksfiler_finns():
    """Filerna butiken läser ur tilläggsmappen: beskrivning, docs, changelog."""
    for namn in ("README.md", "DOCS.md", "CHANGELOG.md", "config.yaml"):
        assert (ADDON / namn).is_file(), namn
    # README får inte påstå att dashboard/mobilapp saknas - de ingår.
    readme = (ADDON / "README.md").read_text(encoding="utf-8")
    assert "inte mobilappen" not in readme
    # Changelogens översta version ska vara den config.yaml annonserar,
    # annars visar butiken fel ändringar för uppdateringen.
    changelog = (ADDON / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"## {_config()['version']} " in changelog
