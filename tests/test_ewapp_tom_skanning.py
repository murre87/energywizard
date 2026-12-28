"""Tom skanning i ewapp ska visa kort, inte tystnad (2026-12-28).

Hus 539dba06 (Österåker): skanning total 0, inget sparat, skuggläge,
ingen kontaktväg — och approveCard() returnerade "" så appen sa
ingenting alls. Webdashboarden visar "Vi hittade ingen utrustning
än" + förklaring + "Sök i mitt hem". ewapp ska visa samma kort med
samma texter, så översättningarna redan finns på alla språk.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# Exakt webdashboardens texter — inga nya strängar, inga nya nycklar.
TEXTER = [
    "Vi hittade ingen utrustning än",
    "Det betyder inte att den saknas. Sök i hela hemmet eller välj "
    "själv i guiden — samma sparflöde, ett tryck sparar och startar "
    "aktiv styrning.",
    "Ingen styrbar utrustning är godkänd ännu, så EnergyWizard kan "
    "inte styra något. Öppna webdashboarden, sök i ditt hem och "
    "godkänn det som hittas.",
    "Sök i mitt hem",
    "Söker efter din utrustning i Home Assistant...",
]


@pytest.mark.skipif(shutil.which("node") is None,
                    reason="Node.js required for mobile UI checks")
def test_tom_plan_ger_kort_inte_tystnad():
    result = subprocess.run(
        ["node", "scripts/test_ewapp_tom_skanning.cjs"],
        cwd=ROOT, text=True, capture_output=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_texterna_finns_pa_alla_sprak():
    filer = sorted((ROOT / "smartbox" / "i18n").glob("*.json"))
    filer = [f for f in filer if f.name != "languages.json"]
    assert len(filer) == 14, [f.name for f in filer]  # + svenska källan
    for fil in filer:
        data = json.loads(fil.read_text(encoding="utf-8"))
        for text in TEXTER:
            assert data.get(text), f"{fil.name} saknar {text!r}"
