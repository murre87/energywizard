"""Rimlighetsflaggor för veckokollen (Emil 2026-12-23, punkt 1+3).

Telemetrin kunde inte bevisa tre saker veckokollen gissade på: att
innegivaren sitter i källaren/tvättstugan, att bilens laddnivå alltid
visar 100 % (eller exakt målladdningen) och att pristillägget aldrig
bekräftats. Här räknas det lokalt i huset och bara roll + flagga ur
fasta listor skickas — aldrig entitets-ID, namn eller värden. En flagga
är ett bevis att titta närmare, inte ett påstående om fel: givaren kan
sitta rätt ändå, bilen kan stå fulladdad. Därför ändrar flaggorna
ingenting i styrningen; de hamnar bara på veckolistan i collectorn.

Samma fasta listor finns i telemetry-collector/app.py — håll i synk.
"""
from __future__ import annotations

import re

# Roll -> flaggor. Collectorn lagrar bara par ur den här listan.
ROLE_FLAGS = {
    "indoor": ("suspect_room",),
    "car": ("soc_always_100", "soc_always_target"),
    "price": ("extra_unconfirmed",),
    "control": ("sharp_no_first_command_24h",),
}

# Rum där en innegivare ger fel bild av huset (kallt/varmt av andra skäl
# än boendeytan). Bara namnheuristik, bara flagga — givaren rörs aldrig.
_SUSPECT_ROOM = re.compile(
    r"källare|kallare|basement|cellar|tvättstuga|tvattstuga|laundry|"
    r"waschküche|waschkuche|kelder|pannrum|boiler ?room|garage|förråd|forrad|"
    r"uterum|conservatory|matkällare",
    re.I)

# Kända kopierade pristillägg (kr/kWh inkl. moms): Sveriges standardvärde
# (nordpool.BUY_FIXED_KR) och samma värde avrundat som det brukar skrivas
# in för hand. Ett hus som skrivit in exakt standardvärdet har med stor
# sannolikhet kopierat det utan att kontrollera mot elräkningen.
KNOWN_COPIED_BUY_EXTRA = (0.62675, 0.6267, 0.627, 0.63)

# Bil-SOC: "alltid" kräver bevis över tid, inte ett ögonblick. Minst ett
# dygns spann och tolv timprover med exakt samma värde.
SOC_MIN_SPAN_S = 24 * 3600
SOC_MIN_SAMPLES = 12


def indoor_flags(labels) -> list[dict]:
    """Innegivare vars namn/etikettt säger källare/tvättstuga o.dyl."""
    for label in labels or []:
        if label and _SUSPECT_ROOM.search(str(label)):
            return [{"role": "indoor", "flag": "suspect_room"}]
    return []


def car_soc_flags(samples_by_car, targets=None) -> list[dict]:
    """Bil vars laddnivå aldrig rört sig: alltid 100, eller alltid exakt
    målladdningen (ready_soc/mål under 100). samples_by_car: {bil: [(ts,
    soc), ...]} lokalt i huset; bara flaggan lämnar huset."""
    targets = targets or {}
    out = []
    for car, samples in (samples_by_car or {}).items():
        rows = [(float(ts), float(soc)) for ts, soc in (samples or [])
                if isinstance(ts, (int, float)) and isinstance(soc, (int, float))
                and 0 <= soc <= 100]
        if len(rows) < SOC_MIN_SAMPLES:
            continue
        rows.sort()
        if rows[-1][0] - rows[0][0] < SOC_MIN_SPAN_S:
            continue
        values = {round(soc, 1) for _ts, soc in rows}
        if len(values) != 1:
            continue
        value = values.pop()
        if value >= 100:
            out.append({"role": "car", "flag": "soc_always_100"})
        else:
            target = targets.get(car)
            if isinstance(target, (int, float)) and 0 < target < 100 \
                    and abs(value - float(target)) < 0.6:
                out.append({"role": "car", "flag": "soc_always_target"})
    # En flagga per sort räcker för veckolistan (två bilar = samma rad).
    seen, dedup = set(), []
    for row in out:
        if row["flag"] not in seen:
            seen.add(row["flag"])
            dedup.append(row)
    return dedup


def price_extra_flags(settings, cost) -> list[dict]:
    """Pristillägget (avgifter vid köp) obekräftat: aldrig inskrivet
    (standardvärdet gäller), eller inskrivet exakt som det kända
    kopierade standardvärdet. Bekräftat nätbolag (grid_operators) med
    samma värde är bekräftat på riktigt och flaggas aldrig."""
    settings = settings if isinstance(settings, dict) else {}
    cost = cost if isinstance(cost, dict) else {}
    confirmed = settings.get("grid_operator")
    buy_extra = cost.get("buy_extra")
    if isinstance(confirmed, dict) and confirmed.get("confirmed_at"):
        try:
            confirmed_ore = float(confirmed.get("buy_extra_ore"))
            if isinstance(buy_extra, (int, float)) \
                    and abs(float(buy_extra) * 100 - confirmed_ore) < 0.01:
                return []
        except (TypeError, ValueError):
            pass
    written = settings.get("price_buy_extra")
    if written in (None, ""):
        # Standardvärdet gäller. Bara Sverige har ett standardvärde att
        # kopiera; i andra länder är 0 ett aktivt val tills annat bevisas.
        if str(cost.get("country") or "SE").upper() == "SE":
            return [{"role": "price", "flag": "extra_unconfirmed"}]
        return []
    try:
        value = float(str(written).replace(",", "."))
    except (TypeError, ValueError):
        return []
    if any(abs(value - known) < 1e-9 for known in KNOWN_COPIED_BUY_EXTRA):
        return [{"role": "price", "flag": "extra_unconfirmed"}]
    return []


def sharp_no_command_flag(steps, now, mode=None) -> list[dict]:
    """Skarp styrning i över 24 h utan ett enda bekräftat kommando
    (funnelstegen sharp/first_command_ok, epoch-sekunder lokalt).

    2026-12-25: 9 av 10 skarpa hus utan first_command_ok saknade även
    sharp-steget (aldrig verifierade — skuggläget slogs aldrig på), så
    flaggan missade just dem. Läget skarpt utan sharp-steg och utan
    lyckat kommando flaggas därför också; åldern är okänd då, men
    veckolistan är en titta-närmare-lista, inte ett felpåstående."""
    steps = steps if isinstance(steps, dict) else {}
    if steps.get("first_command_ok"):
        return []
    sharp_at = steps.get("sharp")
    if isinstance(sharp_at, (int, float)):
        if now - float(sharp_at) > 24 * 3600:
            return [{"role": "control",
                     "flag": "sharp_no_first_command_24h"}]
        return []
    if mode == "sharp":
        return [{"role": "control", "flag": "sharp_no_first_command_24h"}]
    return []


def collect(indoor_labels=None, car_samples=None, car_targets=None,
            settings=None, cost=None, funnel_steps=None, now=None,
            mode=None) -> list[dict]:
    """Alla flaggor, bara par ur ROLE_FLAGS. Fel i en del ger inga
    flaggor för den delen — mätning får aldrig störa huset."""
    import time
    now = time.time() if now is None else now
    out = []
    for fn, args in ((indoor_flags, (indoor_labels,)),
                     (car_soc_flags, (car_samples, car_targets)),
                     (price_extra_flags, (settings, cost)),
                     (sharp_no_command_flag, (funnel_steps, now, mode))):
        try:
            out.extend(fn(*args))
        except Exception:
            pass
    return [r for r in out if r.get("flag") in ROLE_FLAGS.get(r.get("role"), ())]
