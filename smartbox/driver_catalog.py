"""Drivrutinskatalog med ärlig status (Emil 2026-12-31, steg 4 av 6).

Före installation ska vem som helst kunna söka märke/modell och se vad
som stöds, om EnergyWizard styr eller bara läser, och hur det är bevisat:
riktig hårdvara i EnergyWizard-hus, FTW:s egen hårdvaruverifiering,
simulator, eller bara skuggläge/obevist. Aldrig överdrivet: en FTW-
drivrutin som FTW kört i produktion är inte "provad skarp" hos oss, och
en simulatorprovad drivrutin börjar ändå i skuggläge i riktigt hus.

Katalogen genereras ur de verkliga registren, aldrig för hand:
- ``brand_control.BRANDS`` (märke/roll/nivå/väg per HA-/OCPP-profil)
- ``ftw_discovery.catalog()`` (metadata ur varje buntad FTW-Lua-fil:
  tillverkare, testade modeller, förmågor, verifieringsstatus, read_only)
- simulatorbevisen nedan, som ett test låser mot tests/simulator/ så de
  inte kan ruttnar ifrån testerna som faktiskt körs.

Samma data serveras på sajten (docs/data/driver-catalog.json, genererad
av scripts/generate_driver_catalog.py och färskhetslåst av test) och i
appen/webben (/api/driver-catalog, genererad vid anrop ur registren).
"""
from __future__ import annotations

import re
import unicodedata

import brand_control
import ftw_discovery

# ------------------------------------------------------------ bevisnivåer
# proof: hur påståendet är bevisat. Ordningen är ärlighetsordningen:
# ew_hardware > ftw_hardware > simulator > shadow/unproven/read/missing.
PROOFS = ("ew_hardware", "ftw_hardware", "simulator", "shadow",
          "unproven", "read_only", "missing")
CONTROLS = ("control", "read", "missing", "unknown")
ROLES = ("heatpump", "battery", "solar", "meter", "car", "charger",
         "spa", "other")

# ------------------------------------------------------- simulatorbevis
# Steg 3 (PR #1407). Två lager, ärligt åtskilda:
# 1. Våra egna drivrutiner mot våra egna fake-enheter i vanlig CI
#    (tests/simulator/test_own_drivers_simulated.py).
# 2. FTW-drivrutiner mot Sourcefuls simulator i GitHub Actions
#    (tests/simulator/test_ftw_simulated.py + test_ocpp_simulated.py).
# Kända avvikelser är INTE bevis: Fronius läser solen som 0 W mot
# simulatorn och simulatorns Ferroamp-profil saknar RevD-registren, så
# FTW:s ferroamp_modbus bevisar ingenting där (vår egen Ferroamp-
# drivrutin bevisas i lager 1 i stället).
SIMULATOR_OWN = {
    # (märke, roll) -> testfunktioner som bevisar det
    ("Ferroamp", "battery"): ("test_ferroamp_lasning_tecken_och_enheter",
                              "test_ferroamp_styrning_over_traden_och_atergang"),
    ("Ferroamp", "solar"): ("test_ferroamp_lasning_tecken_och_enheter",),
    ("Thermia", "heatpump"): ("test_thermia_husdata_minusgrader_och_skrivning",),
    ("NIBE", "heatpump"): ("test_nibe_rymdvarme_tecken_ordordning_och_larm",),
}
SIMULATOR_OWN_OCPP = ("test_ocpp_fasstrommar_obalans_och_enfasbil",
                      "test_ocpp_profilavslag_utan_fasvaxling_raknas_om")
# FTW-drivrutin-id som läst + styrt rätt mot Sourcefuls simulator.
SIMULATOR_FTW = ("sungrow", "huawei", "solaredge", "sma", "solis",
                 "deye", "pixii", "sdm630")
# FTW-drivrutin-id med känd avvikelse mot simulatorn (KNOWN_READ_GAPS i
# test_ftw_simulated.py) — visas som lucka, aldrig som bevis.
SIMULATOR_GAPS = ("fronius", "ferroamp_modbus")
# Märken vars FTW-drivrutin är simulatorprovad (för märkesraderna).
_SIM_BRANDS = {"Sungrow", "Huawei", "SolarEdge", "SMA", "Solis",
               "Deye", "Pixii"}

# Provad skarp men ändå bara läsning: elmätare styrs aldrig, och
# Growatt-solen är en summa som läses via HA (se noten i registret).
_READ_EVEN_IF_PROVAD = {("Growatt", "solar")}


def _norm(text: str) -> str:
    """Söknormalisering: gemener, utan diakriter/tecken (Škoda -> skoda)."""
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _brand_entry(brand, role, level, via, note):
    if level == "saknas":
        control, proof = "missing", "missing"
    elif level == "lases" or role == "meter" or (brand, role) in _READ_EVEN_IF_PROVAD:
        control = "read"
        proof = "ew_hardware" if level == "provad" else "read_only"
    else:
        control = "control"
        proof = "ew_hardware" if level == "provad" else "shadow"
    proof_note = ""
    if proof == "shadow" and (brand, role) in SIMULATOR_OWN:
        proof, proof_note = "simulator", "own_fake"
    elif proof == "shadow" and brand in _SIM_BRANDS and role in ("battery", "solar"):
        # FTW-drivrutinen är simulatorprovad, HA-profilen är det inte:
        # nivån förblir skuggläge, noten säger vad som faktiskt provats.
        proof_note = "ftw_simulator"
    elif proof == "shadow" and via == "ocpp":
        # Servern är simulatorprovad, märket är det inte.
        proof_note = "ocpp_server"
    return {
        "id": f"brand:{_norm(brand).replace(' ', '-')}:{role}",
        "source": "brand",
        "brand": brand,
        "name": brand,
        "role": role,
        "roles": [role],
        "control": control,
        "proof": proof,
        "proof_note": proof_note,
        "via": via,
        "note": note,
        "models": [],
        "driver": "",
        "protocol": "",
        "verification": "",
        "search": _norm(f"{brand} {role} {via} {note}"),
    }


_CAP_ROLE = {"battery": "battery", "pv": "solar", "pv-curtail": "solar",
             "pv_curtail": "solar", "meter": "meter", "ev": "charger",
             "v2x_charger": "charger", "vehicle": "car",
             "heatpump": "heatpump"}
_CONTROL_CAPS = {"battery", "ev", "v2x_charger", "heatpump",
                 "pv-curtail", "pv_curtail"}


def _ftw_entry(meta):
    caps = meta.get("capabilities") or []
    roles = []
    for cap in caps:
        role = _CAP_ROLE.get(cap)
        if role and role not in roles:
            roles.append(role)
    if not roles:
        roles = ["other"]
    # Primärroll för gruppering: det styrbara först, mätare sist
    # (en hybridväxelriktare är batteri/sol, inte elmätare).
    _prio = ("battery", "charger", "heatpump", "spa", "solar", "car",
             "meter", "other")
    roles.sort(key=_prio.index)
    if meta.get("read_only"):
        control = "read"
    elif _CONTROL_CAPS & set(caps):
        control = "control"
    elif caps:
        control = "read"
    else:
        control = "unknown"
    verification = meta.get("verification") or "experimental"
    driver = meta["driver"]
    if driver in SIMULATOR_GAPS:
        proof, proof_note = "unproven", "simulator_gap"
    elif driver in SIMULATOR_FTW:
        proof, proof_note = "simulator", "ftw_simulator"
    elif verification in ("production", "tested"):
        # FTW:s egen hårdvaruverifiering — inte EnergyWizards.
        proof, proof_note = "ftw_hardware", ""
    elif control == "read":
        proof, proof_note = "read_only", ""
    else:
        proof, proof_note = "unproven", ""
    brand = meta.get("manufacturer") or ""
    models = meta.get("tested_models") or []
    return {
        "id": f"ftw:{driver}",
        "source": "ftw",
        "brand": brand,
        "name": meta.get("name") or driver,
        "role": roles[0],
        "roles": roles,
        "control": control,
        "proof": proof,
        "proof_note": proof_note,
        "via": "ftw",
        "note": meta.get("description") or "",
        "models": models,
        "driver": driver,
        "protocol": meta.get("protocol") or "",
        "verification": verification,
        "search": _norm(" ".join([brand, meta.get("name") or "", driver,
                                  " ".join(models), " ".join(roles),
                                  meta.get("description") or ""])),
    }


# Stöd utan adapterroll i brand_control (lampor/uttag/Homey/Broadlink
# har ingen styrroll i kontraktet) — samma ärliga nivåer, en enda plats.
EXTRA_ROWS = (
    ("Broadlink", "other", "styrbar_skugglage", "ha",
     "RM4 Mini via SmartIR (tillstånd antas, ingen återkoppling)"),
    ("Homey", "other", "styrbar_skugglage", "ha",
     "Homey Pro beta via lokal API, skuggläge först"),
    ("Lampor och smarta uttag", "other", "lases", "ha",
     "lampor i HA visas och kan tändas/släckas, ej prisstyrda; "
     "smarta uttag i opt-in-grupper"),
)


def build_catalog() -> dict:
    """Hela katalogen ur registren. Deterministisk ordning, ingen tid."""
    entries = [_brand_entry(*row) for row in brand_control.BRANDS]
    entries += [_brand_entry(*row) for row in EXTRA_ROWS]
    entries += [_ftw_entry(meta) for meta in ftw_discovery.catalog()
                if meta["driver"] != "hello"]  # exempeldrivrutin, inget stöd
    entries.sort(key=lambda e: (ROLES.index(e["role"]),
                                _norm(e["brand"] or e["name"]),
                                e["source"], e["id"]))
    summary = {
        "total": len(entries),
        "brand_rows": len(brand_control.BRANDS) + len(EXTRA_ROWS),
        "ftw_drivers": sum(1 for e in entries if e["source"] == "ftw"),
        "by_proof": {p: sum(1 for e in entries if e["proof"] == p)
                     for p in PROOFS},
        "by_control": {c: sum(1 for e in entries if e["control"] == c)
                       for c in CONTROLS},
        "by_role": {r: sum(1 for e in entries if r in e["roles"])
                    for r in ROLES},
    }
    return {
        "generated_from": ["smartbox/brand_control.py",
                           "smartbox/ftw_drivers/*.lua",
                           "tests/simulator/"],
        "summary": summary,
        "entries": entries,
    }


def search(catalog: dict, query: str, role: str = "") -> list:
    """Sök märke/modell/drivrutin. Alla ord måste träffa (AND)."""
    words = _norm(query).split()
    out = []
    for entry in catalog["entries"]:
        if role and role != "all" and role not in entry["roles"]:
            continue
        if all(w in entry["search"] for w in words):
            out.append(entry)
    return out
