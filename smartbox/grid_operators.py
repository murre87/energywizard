"""grid_operators.py - nätbolag och nätavgifter med källa (#1022).

Användaren ska bekräfta sitt nätbolag, inte skriva öre/kWh ur minnet.
Databasen innehåller bara bolag vars prislista lästs hos bolaget självt:
varje period har käll-URL, gäller-från-datum och datumet listan kontrollerades.
Hittas ingen verifierbar källa för ett bolag tas bolaget inte med - hellre
få verifierade bolag än många gissade. Alla belopp inklusive moms om inget
annat står: överföringsavgift i öre/kWh, fast avgift i kr/år per huvudsäkring,
effektavgift i kr/kW och månad.

Bekräftelsen skriver prisinställningarna (elområde, moms, avgifter vid köp)
först när användaren tryckt Bekräfta i webben. Befintliga manuella värden
skrivs aldrig över tyst: kortet visar nuvarande och föreslaget värde bredvid
varandra. Elhandlarens påslag ingår inte i förslaget (det står på elavtalet,
inte på nätfakturan) och nätnytta rörs inte om bolaget inte har en verifierad
ersättning i databasen.

Ren logik utan I/O - testas i tests/test_issue_1022_natbolag.py.
"""
from datetime import date

CHECKED = "2026-12-22"

# Energiskatt på el, öre/kWh exklusive moms. Avdraget i vissa nordliga
# kommuner är 9,6 öre/kWh (Skatteverket). Moms 25 % läggs på skatten.
ENERGY_TAX = [
    {"from": "2026-01-01", "ore_ex_vat": 36.0, "reduced_ore_ex_vat": 26.4,
     "source_url": "https://www.skatteverket.se/foretag/skatterochavdrag/punktskatter/nyheterinompunktskatter/2025/nyheterinompunktskatter/sanktskattpael1januari2026.5.1522bf3f19aea8075ba96f.html"},
    {"from": "2027-01-01", "ore_ex_vat": 36.2, "reduced_ore_ex_vat": 26.6,
     "source_url": "https://www.skatteverket.se/5.d2bd3ae1a25c9184657aa.html"},
]

OPERATORS = [
    {
        "id": "ellevio",
        "name": "Ellevio",
        "area": "SE3",
        "tax_reduced": False,
        # Förslag ur ort/postnummer är bara ett förslag: adressen avgör, och
        # nätbolaget står på elnätsfakturan. Användaren bekräftar alltid.
        "orter": ["stockholm", "täby", "danderyd", "lidingö", "vallentuna", "ekerö", "kungsbacka"],
        "postal_prefixes": ["11", "12", "13", "18", "179", "434"],
        "periods": [
            {"from": "2026-06-01", "transfer_ore": 26.0, "effect_kr_kw_month": None,
             "fixed_kr_year": {16: 5400, 20: 7080, 25: 8880, 35: 13560, 50: 20760, 63: 29760},
             "source_url": "https://www.ellevio.se/globalassets/content/priserabonnemang-pdf/2026/sakring/sakringsabonnemang-16-63a_260601.pdf"},
        ],
    },
    {
        "id": "lerum-energi",
        "name": "Lerum Energi",
        "area": "SE3",
        "tax_reduced": False,
        "orter": ["lerum", "stenkullen", "floda", "gråbo"],
        "postal_prefixes": ["443"],
        "periods": [
            # Effektavgift under höglasttid; prislistan anger inte höglasttidens
            # klockslag, så inget fönster gissas in i styrningen.
            {"from": "2026-09-01", "transfer_ore": 6.75, "effect_kr_kw_month": 47.50,
             "fixed_kr_year": {16: 5208.75, 20: 6267.50, 25: 7640, 35: 10345, 50: 14422.50, 63: 17951.25},
             "source_url": "https://www.lerumenergi.se/Filer LE/Bilder 2025/12 December/Prislista effektavgifter 2026.pdf?TS=639013889493889210"},
        ],
    },
    {
        "id": "vasterbergslagens-elnat",
        "name": "Västerbergslagens Elnät",
        "area": "SE3",
        "tax_reduced": False,
        "orter": ["ludvika", "smedjebacken", "grängesberg"],
        "postal_prefixes": ["771", "772", "777"],
        "periods": [
            {"from": "2026-01-01", "transfer_ore": 43.0, "effect_kr_kw_month": None,
             "fixed_kr_year": {16: 5300, 20: 7505, 25: 9335, 35: 13005, 50: 18870, 63: 25460},
             "source_url": "https://www.vbenergi.se/globalassets/bilagor/elnat/avtalsvillkorprislista/prisblad-sakringstariffer-2026-ny.pdf"},
            {"from": "2027-01-01", "transfer_ore": 46.5, "effect_kr_kw_month": None,
             "fixed_kr_year": {16: 5750, 20: 8160, 25: 10160, 35: 14180, 50: 20600, 63: 27815},
             "source_url": "https://www.vbenergi.se/globalassets/bilagor/elnat/avtalsvillkorprislista/prisblad-sakringstariffer-2027.pdf"},
        ],
    },
    {
        "id": "jamtkraft-elnat",
        "name": "Jämtkraft Elnät",
        "area": "SE2",
        "tax_reduced": True,   # Jämtland: energiskatt med 9,6 öre avdrag
        "orter": ["östersund", "krokom", "åre"],
        "postal_prefixes": ["831", "835", "837"],
        "periods": [
            {"from": "2026-01-01", "transfer_ore": 7.5, "effect_kr_kw_month": None,
             "fixed_kr_year": {16: 5700, 20: 9340, 25: 11880, 35: 16940, 50: 24290, 63: 31380},
             "source_url": "https://www.jamtkraft.se/wt/documents/474/Avgiftsbilaga_f%C3%B6r_s%C3%A4kringsabonnemang_fr_o_m_2026-01-01.pdf"},
        ],
    },
    {
        "id": "malarenergi-elnat",
        "name": "Mälarenergi Elnät",
        "area": "SE3",
        "tax_reduced": False,
        "orter": ["västerås", "köping", "arboga", "hallstahammar", "kungsör"],
        "postal_prefixes": ["72", "731", "732", "734", "736"],
        "periods": [
            # Säkringsabonnemang utan effektavgift (effektabonnemanget är
            # för >=80 A). Fast avgift inkl. moms kr/månad x 12.
            {"from": "2026-07-01", "transfer_ore": 54.0, "effect_kr_kw_month": None,
             "fixed_kr_year": {16: 4320, 20: 4620, 25: 5040, 35: 5880, 50: 7200, 63: 8280},
             "source_url": "https://www.malarenergi.se/api/mediaflow/document/15817174?filename=prislista-for-malarenergi-elnat-privat-och-foretagskunder-fran-260701.pdf"},
            # 2027: myndighetsavgifter tillkommer på fasta avgiften enligt
            # prislistan; överföringen (det som styr köpavgiften) är läst.
            {"from": "2027-01-01", "transfer_ore": 50.5, "effect_kr_kw_month": None,
             "fixed_kr_year": {16: 4680, 20: 5280, 25: 5880, 35: 7500, 50: 9300, 63: 10800},
             "source_url": "https://www.malarenergi.se/api/mediaflow/document/19642082?filename=prislista-for-malarenergi-elnat-privat-och-foretagskunder-fran-270101%20-%20final.pdf"},
        ],
    },
    {
        "id": "gotlands-elnat",
        "name": "Gotlands Elnät",
        "area": "SE3",
        "tax_reduced": False,
        "orter": ["visby", "gotland"],
        "postal_prefixes": ["62"],
        "periods": [
            # Enkeltariff E4. Tidstariffen T4 (höglast vardagar 06-22
            # jan/feb/mar/nov/dec, 65,00/37,00 öre inkl. moms) modelleras
            # inte här: förslaget är enkeltariffen och kortet säger att
            # användaren bekräftar mot fakturan.
            {"from": "2026-01-01", "transfer_ore": 52.5, "effect_kr_kw_month": None,
             "fixed_kr_year": {16: 6145, 20: 8830, 25: 11050, 35: 15500, 50: 22650, 63: 30665},
             "source_url": "https://geab.se/elnat/wp-content/uploads/sites/3/2025/11/2026-01-01_Prisblad_sakringskunder_16-200A.pdf"},
        ],
    },
]

_BY_ID = {op["id"]: op for op in OPERATORS}
FUSES = (16, 20, 25, 35, 50, 63)


def _day(on_date):
    if isinstance(on_date, date):
        return on_date
    if on_date:
        return date.fromisoformat(str(on_date)[:10])
    return date.today()


def _period_at(periods, day):
    """(gällande period, nästa period eller None). Före första perioden är
    den första gällande i förslaget, märkt med sitt gäller-från-datum."""
    current, upcoming = periods[0], None
    for period in periods:
        if date.fromisoformat(period["from"]) <= day:
            current = period
        elif upcoming is None:
            upcoming = period
    return current, upcoming


def energy_tax_ore(on_date=None, reduced=False):
    """Energiskatt öre/kWh inklusive moms för datumet."""
    day = _day(on_date)
    period, _ = _period_at(ENERGY_TAX, day)
    ex = period["reduced_ore_ex_vat"] if reduced else period["ore_ex_vat"]
    return round(ex * 1.25, 4), period


def suggest(postal=None, ort=None):
    """Föreslaget nätbolag ur postnummer/ort, eller None. Bara ett förslag:
    samma postnummerområde kan ha flera nätbolag, så användaren bekräftar
    alltid mot elnätsfakturan."""
    ort_norm = str(ort or "").strip().lower()
    if ort_norm:
        for op in OPERATORS:
            if ort_norm in op["orter"]:
                return op["id"]
    digits = "".join(ch for ch in str(postal or "") if ch.isdigit())
    if len(digits) >= 3:
        best, best_len = None, 0
        for op in OPERATORS:
            for prefix in op["postal_prefixes"]:
                if digits.startswith(prefix) and len(prefix) > best_len:
                    best, best_len = op["id"], len(prefix)
        return best
    return None


def proposal(operator_id, fuse_a=20, on_date=None):
    """Förslaget användaren bekräftar: avgifter med källa och datum, eller
    None för okänt bolag/säkring. buy_extra_ore är överföring + energiskatt
    inklusive moms; elhandlarens påslag ingår inte."""
    op = _BY_ID.get(str(operator_id or ""))
    try:
        fuse = int(fuse_a)
    except (TypeError, ValueError):
        return None
    if op is None or fuse not in FUSES:
        return None
    day = _day(on_date)
    period, upcoming = _period_at(op["periods"], day)
    tax_ore, tax_period = energy_tax_ore(day, reduced=op["tax_reduced"])
    out = {
        "operator_id": op["id"], "name": op["name"], "area": op["area"],
        "fuse_a": fuse, "valid_from": period["from"], "checked": CHECKED,
        "source_url": period["source_url"],
        "transfer_ore": period["transfer_ore"],
        "fixed_kr_year": period["fixed_kr_year"].get(fuse),
        "effect_kr_kw_month": period["effect_kr_kw_month"],
        "tax_ore": tax_ore, "tax_source_url": tax_period["source_url"],
        "buy_extra_ore": round(period["transfer_ore"] + tax_ore, 4),
        "next_change": None,
    }
    if upcoming is not None:
        next_tax, _ = energy_tax_ore(upcoming["from"], reduced=op["tax_reduced"])
        out["next_change"] = {
            "from": upcoming["from"], "transfer_ore": upcoming["transfer_ore"],
            "fixed_kr_year": upcoming["fixed_kr_year"].get(fuse),
            "effect_kr_kw_month": upcoming["effect_kr_kw_month"],
            "buy_extra_ore": round(upcoming["transfer_ore"] + next_tax, 4),
            "source_url": upcoming["source_url"],
        }
    return out


def confirm_settings(operator_id, fuse_a=20, on_date=None):
    """Inställningarna en bekräftelse skriver, eller None. Rör aldrig
    nätnytta, tidstariff eller effektvakt: de kräver egna verifierade
    uppgifter och användarens egna val."""
    prop = proposal(operator_id, fuse_a, on_date)
    if prop is None:
        return None
    day = _day(on_date)
    return {
        "price_country": "SE",
        "price_area": prop["area"],
        "price_vat_pct": 25.0,
        "price_buy_extra": round(prop["buy_extra_ore"] / 100.0, 6),
        "grid_operator": {**prop, "confirmed_at": day.isoformat()},
    }


def update_available(confirmed, on_date=None):
    """Nytt förslag när databasen fått en nyare prisperiod än den bekräftade
    (avgiftsändring föreslås i UI i stället för att gamla värden lever
    vidare), annars None."""
    if not isinstance(confirmed, dict):
        return None
    prop = proposal(confirmed.get("operator_id"), confirmed.get("fuse_a") or 20, on_date)
    if prop is None:
        return None
    if str(confirmed.get("valid_from") or "") < prop["valid_from"]:
        return prop
    # Samma prisperiod men ny energiskatt sedan bekräftelsen: också en ändring.
    if confirmed.get("buy_extra_ore") is not None and \
            abs(float(confirmed["buy_extra_ore"]) - prop["buy_extra_ore"]) > 0.001:
        return prop
    return None


def catalogue():
    """Bolagen användaren kan välja mellan, utan avgifter (de hämtas per
    säkring i förslaget)."""
    return [{"id": op["id"], "name": op["name"], "area": op["area"]} for op in OPERATORS]


# ---- Nätnytta (ersättning för såld el) per nätbolag -------------------------
# Nätnyttan bor på ETT ställe i inställningarna: prisinställningarnas
# ersättning vid försäljning (price_sell_extra + datumlista, #965).
# Solåterbetalningen har ingen egen nätnytta längre - två ställen gav
# ett värde som var varken det ena eller det andra (planner-lärdom 3).
# Katalogen här är bara förslag användaren bekräftar med ett tryck;
# bekräftelsen skriver prisinställningarna och märker säljdelen
# bekräftad (price_contract). Värdena är husets nätbolags, aldrig
# kopierade från ett annat hus.
GRID_BENEFIT = [
    {
        "id": "jonkoping-energi",
        "name": "Jönköping Energi",
        "orter": ["jönköping", "bankeryd", "huskvarna", "norrahammar"],
        # 1,7 öre/kWh t.o.m. 2026-12-31, 2,7 öre/kWh från 2027-01-01
        # (Emil 2026-12-23). Datumlistan gör att bytet sker automatiskt
        # på rätt dag i styrning, besparing och solkalkyl.
        "sell_extra_ore": 1.7,
        "sell_extra_schedule": [{"from": "2027-01-01", "ore": 2.7}],
    },
]

_BENEFIT_BY_ID = {op["id"]: op for op in GRID_BENEFIT}


def grid_benefit_catalogue():
    """Nätnytta-förslagen användaren kan bekräfta med ett tryck."""
    return [{"id": op["id"], "name": op["name"],
             "sell_extra_ore": op["sell_extra_ore"],
             "sell_extra_schedule": list(op["sell_extra_schedule"])}
            for op in GRID_BENEFIT]


def grid_benefit_confirm_settings(operator_id, on_date=None):
    """Inställningarna en nätnytta-bekräftelse skriver, eller None.

    Skriver bara försäljningsdelen (det enda stället nätnyttan bor) och
    märker den bekräftad med värdena den gäller. Köptillägget rörs inte:
    det bekräftas mot nätbolagets prislista eller elavtalet separat."""
    op = _BENEFIT_BY_ID.get(str(operator_id or ""))
    if op is None:
        return None
    day = _day(on_date)
    return {
        "price_sell_extra": round(op["sell_extra_ore"] / 100.0, 6),
        "price_sell_extra_schedule": list(op["sell_extra_schedule"]),
        "grid_benefit": {"operator_id": op["id"], "name": op["name"],
                         "sell_extra_ore": op["sell_extra_ore"],
                         "sell_extra_schedule": list(op["sell_extra_schedule"]),
                         "confirmed_at": day.isoformat()},
    }
