"""SunSpec-standardmotor för batteri/sol (ren logik, ingen egen server).

OCPP är laddboxstandard; batterier och växelriktare talar Modbus/
SunSpec. Motorn tolkar SunSpec-modellkedjan (Common 1, Inverter
101/102/103/111/112/113, Storage 124) ur register som en Modbus-klient
redan läst, och planerar skrivningar som data: laddning/urladdning/håll
via Storage-modellens StorCtl_Mod + OutWRte/InWRte, exportgräns via
inverterns WMaxLimPct. Den öppnar ingen egen protokollserver och
skriver aldrig själv — verkställning går via befintlig Modbus-väg med
skuggläge/verifiering som allt annat overifierat.

Registerlayout enligt SunSpec-specifikationen (offentlig modellkarta).
"""
from __future__ import annotations

SUNSPEC_MARKER = (0x5375, 0x6E53)  # "SunS"
KNOWN_MODELS = {1: "common", 101: "inverter_1ph", 102: "inverter_split",
                103: "inverter_3ph", 111: "inverter_1ph_float",
                112: "inverter_split_float", 113: "inverter_3ph_float",
                124: "storage", 160: "mppt", 802: "battery"}


def parse_model_chain(registers, base=40000):
    """[(model_id, start_register, length)] ur registerlista från base.

    Första två registren ska vara SunS-markören. Kedjan slutar med
    modell 0xFFFF. Okända modeller hoppas över med sin längd.
    """
    regs = list(registers)
    if len(regs) < 4 or tuple(regs[:2]) != SUNSPEC_MARKER:
        return []
    out, i = [], 2
    while i + 1 < len(regs):
        model, length = regs[i], regs[i + 1]
        if model == 0xFFFF:
            break
        out.append((model, base + i, length))
        i += 2 + length
    return out


def storage_control_plan(intent, power_w=None, max_power_w=None):
    """Skrivplan för Storage-modell 124 som data.

    StorCtl_Mod bitar: 0=charge (InWRte), 1=discharge (OutWRte).
    Håll = båda bitarna med 0 %. Auto = 0 (växelriktaren styr själv).
    Effekt som procent av WChaMax när max är känd, annars 100 %.
    """
    pct = 100.0
    if power_w is not None and max_power_w:
        pct = max(0.0, min(100.0, abs(float(power_w)) / float(max_power_w) * 100.0))
    plans = {
        "auto": {"StorCtl_Mod": 0},
        "charge": {"StorCtl_Mod": 0b01, "InWRte": round(pct, 1), "OutWRte": 0.0},
        "discharge": {"StorCtl_Mod": 0b10, "OutWRte": round(pct, 1), "InWRte": 0.0},
        "hold": {"StorCtl_Mod": 0b11, "InWRte": 0.0, "OutWRte": 0.0},
        "idle": {"StorCtl_Mod": 0b11, "InWRte": 0.0, "OutWRte": 0.0},
    }
    return dict(plans.get(intent) or {})


def export_limit_plan(pct):
    """Exportgräns via inverterns WMaxLimPct (0-100 %), WMaxLim_Ena=1."""
    if pct is None:
        return {"WMaxLim_Ena": 0}
    return {"WMaxLim_Ena": 1, "WMaxLimPct": max(0.0, min(100.0, float(pct)))}


def honest_level(has_storage_model, has_inverter_model):
    if has_storage_model:
        return "styrbar_skugglage"
    if has_inverter_model:
        return "lases"
    return "saknas"
