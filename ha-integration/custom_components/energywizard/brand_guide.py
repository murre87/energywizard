"""Märkesguidning i HACS-dörren: rätt integration per märke.

Användaren installerar integrationen själv i HA/HACS; EnergyWizard
använder entiteter/tjänster via tunn profil och kopierar ingen kod.
Ren logik, inga HA-importer. Facit: repo-per-märke-matrisen 2026-12-20.
"""
from __future__ import annotations

# märke (gemener) -> (integration att installera, ärlig nivå)
GUIDE = {
    "huawei": ("huawei_solar (HACS)", "styrbar i skuggläge"),
    "solax": ("homeassistant-solax-modbus (HACS)", "styrbar i skuggläge"),
    "solis": ("solis_modbus (HACS)", "styrbar i skuggläge"),
    "growatt": ("solax-modbus Growatt-plugin / Growatt moln (HA core)", "styrbar i skuggläge"),
    "givenergy": ("GivTCP add-on", "styrbar i skuggläge"),
    "zendure": ("Zendure RestAPI/Zendure-HA (HACS), lokal API på", "styrbar i skuggläge"),
    "ecoflow": ("ecoflow-energy-ha (HACS), Modbus aktiveras av installatör", "styrbar i skuggläge"),
    "anker": ("Anker Solix Official (HACS), Third-Party Control på", "styrbar i skuggläge"),
    "sofar": ("Sofar (HA core) / solax-modbus Sofar-plugin", "styrbar i skuggläge"),
    "sma": ("SMA Solar (HA core, läsning)", "läses - styrning kräver Modbus-drivrutin"),
    "byd": ("växelriktarens integration (BYD styrs via den)", "läses via batteriet"),
    "pylontech": ("växelriktarens integration (PYLON CAN/RS485)", "läses via batteriet"),
    "ivt": ("Husdata H66 / ha-bosch-buderus-heating (HACS)", "styrbar i skuggläge"),
    "bosch": ("ha-bosch-buderus-heating (HACS) / EMS-ESP", "styrbar i skuggläge"),
    "vaillant": ("mypyllant-component (HACS, moln)", "styrbar i skuggläge"),
    "viessmann": ("ViCare (HA core, moln)", "styrbar i skuggläge"),
    "thermia": ("Husdata H66 / thermiagenesis (HACS)", "styrbar, Husdata provad"),
    "nibe": ("Nibe Heat Pump (HA core Modbus) / myUplink", "styrbar i skuggläge"),
    "alfen": ("OCPP mot EnergyWizards inbyggda server", "styrbar i skuggläge"),
    "keba": ("KEBA (HA core) / OCPP", "styrbar i skuggläge"),
    "ctek": ("OCPP mot EnergyWizards inbyggda server", "styrbar i skuggläge"),
    "zappi": ("ha-myenergi (HACS, läge/paus)", "styrbar delvis i skuggläge"),
    "tesla wall connector": ("tesla_wall_connector (HA core, läsning)", "läses - styr via bilen"),
    "easee": ("easee_hass (HACS)", "provad"),
    "zaptec": ("zaptec (HACS)", "styrbar i skuggläge"),
    "jacuzzi": ("SmartTub (HA core, moln)", "styrbar i skuggläge"),
    "bestway": ("ha-bestway (HACS, moln)", "styrbar i skuggläge"),
    "balboa": ("balboa (HA core)", "styrbar i skuggläge"),
}


def guide_for(brand: str):
    return GUIDE.get((brand or "").strip().lower())


def guide_markdown() -> str:
    lines = ["**Har du utrustning som saknas i Home Assistant?** Installera "
             "integration för märket först, så hittar EnergyWizard den i "
             "Sök i mitt hem. Laddboxar med OCPP kopplas direkt mot "
             "EnergyWizards inbyggda OCPP-server i stället.", ""]
    for brand in sorted(GUIDE):
        integration, level = GUIDE[brand]
        lines.append(f"- {brand.title()}: {integration} — {level}")
    return "\n".join(lines)
