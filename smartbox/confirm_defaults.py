"""Standardvärden som ingen valt: pristillägg och huvudsäkring.

Veckokollen 2026-12-30, punkterna 1+2: pristillägget var obekräftat i
200 av 274 aktiva hus och säkringen obekräftad i 171 (94 på standard
25 A). Rotorsakerna var kopiering vid källan:

- Prisformuläret är förifyllt med landets standardvärde (Sverige
  62,675 öre/kWh). Tryckte ägaren Spara av vilken anledning som helst
  skrevs standardvärdet in som ett explicit val
  (price_buy_extra), fast ingen kontrollerat det mot elräkningen.
- Guidens genererade house_config.yaml skrev alltid
  ``fuse: main_fuse_a: 25  # FYLL I``. Filen räknades sedan som
  "säkringen är vald" (_fuse_in_file), fast 25 A var en platshållare.
- Motorn och planeraren räknade dessutom med 25 A (inställningens
  fabriksvärde) även när ingen valt storleken. Sitter det 16 A i
  elcentralen ger det en farlig plan: säkringsskyddet släpper igenom
  ström som den riktiga säkringen inte tål.

Reglerna här, en enda sanning för webben, motorn och planeraren:

- Obekräftad säkring: planen och säkringsskyddet räknar med högst
  16 A (minsta vanliga huvudsäkring) tills ägaren valt storleken i
  bekräftelsekortet. Det kan bara göra laddningen långsammare,
  aldrig farligare. Vald säkring rörs aldrig.
- Obekräftat pristillägg: standardvärdet används som uppskattning
  (tajmningen påverkas inte av ett konstant tillägg), men det märks
  obekräftat överallt — bekräftelsekort med faktiskt värde på
  Översikt, intervall i stället för exakt besparing, och en rad i
  beslutsloggen. Ett tryck ("Detta är mitt avtal") bekräftar.
- Standardvärdet kopieras aldrig in som explicit val vid sparande:
  sparas exakt landets standardvärde lagras det som "inget inskrivet"
  (None) tills ägaren bekräftat det. Effektivt värde är detsamma.

Ren logik utan I/O — testas i tests/test_veckokoll_pris_sakring.py.
Samma tak (16 A) finns i planerarens server.py som försvar på djupet:
ett hus som explicit säger fuse_confirmed=False får aldrig en plan
över taket, även om en äldre motor skickar 25 A.
"""
from __future__ import annotations

# Minsta vanliga huvudsäkring (verification.FUSE_SIZES_A börjar på 16).
# Obekräftat 25 A får aldrig ge en plan över det här taket.
UNCONFIRMED_FUSE_CAP_A = 16.0

# Beslutsloggens ärliga rader (översätts i appen via i18n, 15 språk).
FUSE_CAP_LOG = "Planen räknar med högst 16 A tills huvudsäkringen är vald."
PRICE_UNCONFIRMED_LOG = (
    "Pristilläggen är obekräftade — planen räknar med standardvärden "
    "tills du bekräftar ditt avtal.")


def _d(v) -> dict:
    return v if isinstance(v, dict) else {}


def fuse_chosen(cfg, settings) -> bool:
    """Har ägaren valt huvudsäkringens storlek för det här huset?

    Vald = står i house_config.yaml (installationen angav den själv)
    eller vald i bekräftelsekortet/verifieringen (ew_settings
    fuse_choice). Standardvärdet 25 A som ingen valt är inte valt.
    """
    if _d(cfg).get("_fuse_in_file"):
        return True
    choice = _d(_d(settings).get("fuse_choice"))
    return choice.get("a") is not None


def effective_fuse_a(fuse_a, chosen) -> float:
    """Säkringen planen och skyddet får räkna med.

    Vald storlek gäller som den är. Obekräftad storlek kläms till
    taket 16 A — även ett inskrivet 25 A som ingen bekräftat.
    Ogiltigt/saknat värde blir taket, aldrig 25 A ur tomma intet.
    """
    try:
        value = float(fuse_a)
    except (TypeError, ValueError):
        return UNCONFIRMED_FUSE_CAP_A
    if not (0 < value <= 200):
        return UNCONFIRMED_FUSE_CAP_A
    if chosen:
        return value
    return min(value, UNCONFIRMED_FUSE_CAP_A)


def price_unconfirmed(settings, cost) -> bool:
    """Är pristilläggen obekräftade på ett sätt ägaren ska se?

    Bekräftat avtal/nätbolag (price_contract) är aldrig obekräftat.
    Utanför Sverige är 0 utan inskrivet värde ett aktivt läge, inte
    ett kopierat standardvärde (samma regel som sanity_flags) — de
    husen jagas inte. Inskrivna men obekräftade värden visas alltid,
    och Sveriges standardvärde visas tills det bekräftats.
    """
    cost = _d(cost)
    import price_contract
    st = price_contract.status(_d(settings), cost)
    if st.get("confirmed"):
        return False
    if st.get("source") == "unconfirmed":
        return True
    if str(cost.get("country") or "SE").upper() == "SE":
        return True
    try:
        return bool(float(cost.get("buy_extra") or 0.0)
                    or float(cost.get("sell_extra_base",
                                     cost.get("sell_extra")) or 0.0))
    except (TypeError, ValueError):
        return False


def strip_copied_standard(upd, preset_buy, preset_sell,
                          has_sell_schedule=False,
                          buy_env_set=False, sell_env_set=False):
    """Stoppa kopieringen vid källan när prisinställningar sparas.

    Formuläret är förifyllt med landets standardvärde. Sparas exakt
    det värdet lagras det som None (inget inskrivet, standard gäller
    som uppskattning) i stället för ett explicit val ingen gjort.
    Det effektiva värdet ändras inte; bekräftelsekortet är det enda
    som gör värdet till husets eget. Avvikande värden, datumstyrd
    nätnytta och miljövariabel-styrda hus rörs aldrig: där kan
    värdet vara ägarens eget eller komma från miljön.
    """
    out = dict(upd or {})
    for key, preset, env_set in (
            ("price_buy_extra", preset_buy, buy_env_set),
            ("price_sell_extra", preset_sell, sell_env_set)):
        if env_set or preset is None:
            continue
        if key == "price_sell_extra" and has_sell_schedule:
            continue
        value = out.get(key)
        if isinstance(value, (int, float)) and abs(float(value) - float(preset)) < 1e-9:
            out[key] = None
    return out
