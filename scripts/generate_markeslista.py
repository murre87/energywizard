"""Generera docs/markeslista.md ur smartbox/brand_control.py.

Ärlig nivå per märke (provad/styrbar i skuggläge/läses/saknas) och
vilken repo/integration som används. Listan driver aldrig ifrån koden.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))
import brand_control  # noqa: E402

HEADER = """# Stödda märken

[← Tillbaka till README](../README.md)

## Ärlig nivå per märke

Genererad ur `smartbox/brand_control.py` (`scripts/generate_markeslista.py`)
— ändra registret, inte den här filen för hand.

- **✅ provad skarp:** kör skarpt i riktigt hus.
- **🕶️ styrbar i skuggläge:** styrkommandon kopplade mot integrationens
  dokumenterade entiteter/tjänster, men inte hårdvaruprovade. Börjar i
  skuggläge; skarp styrning kräver verifiering (provskrivning +
  återläsning) och ägarens påslag. Fallback släpper enheten till sitt
  eget normalläge.
- **👁️ läses:** EnergyWizard läser och planerar runt enheten, men styr
  den inte. Stängda system utan lokal väg markeras ärligt så här —
  ingen fake-styrning.
- **❌ saknas:** ingen lokal väg finns ännu.

## Ekosystemet återanvänds maximalt

Märkenas egna integrationer installeras av användaren i Home Assistant
(HACS-dörren guidar till rätt integration per märke); EnergyWizard
använder entiteter/tjänster via en tunn profil och kopierar aldrig
integrationer. Laddboxar med OCPP kopplas direkt mot EnergyWizards
inbyggda OCPP 1.6J-server. Homey: Athom-apparnas enheter via
manager:api först, egna drivrutiner bara för luckor. FTW Lua-katalogen
återanvänds redan. Licens: MIT/Apache-kod kan återanvändas med
attribution även slutet; AGPL bara i den öppna basen, aldrig i den
slutna Homey-appen. EnergyWizards egen kod är bara limmet:
igenkänning, adapterkontrakt, säkerhet, verifiering och plan.

Standardmotorer: laddboxar talar OCPP 1.6J mot den inbyggda servern.
Batterier och sol talar Modbus/SunSpec, inte OCPP. Värmepumpar talar
SG Ready (fyra lägen), och EEBus/Matter/OpenADR där pumpen eller
integrationen exponerar det via HA-entiteter. EnergyWizard bygger
ingen egen protokollserver som enheterna inte talar.

"""

FOOTER = """
## Repo/integration per märke

"""


def main():
    text = (HEADER + brand_control.markeslista_markdown()
            + FOOTER + brand_control.reuse_markdown())
    (ROOT / "docs" / "markeslista.md").write_text(text, encoding="utf-8")
    print("docs/markeslista.md genererad")


if __name__ == "__main__":
    main()
