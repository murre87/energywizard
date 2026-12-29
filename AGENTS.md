# AGENTS.md — EnergyWizard

## Språk (Emil 2026-12-20)

EnergyWizard är publicerad på svenska, engelska, tjeckiska, franska,
italienska, hebreiska, japanska, rumänska, traditionell kinesiska (zh)
isländska, tyska, arabiska, indonesiska, vietnamesiska och portugisiska. Alla dessa språk underhålls vid varje textändring:

- Ny eller ändrad användartext översätts till **alla** språk i samma PR.
- Språkfilerna ligger i `smartbox/i18n/<språk>.json` (svensk nyckel ->
  översättning); språken listas i `smartbox/i18n/languages.json`.
- Nyckeltestet `tests/test_i18n_coverage.py` ska vara grönt — det
  kontrollerar att alla synliga texter finns på alla språk.
- Platshållare (`#`, `{namn}`) behålls exakt i antal och namn.
- Inga löften ändras i översättning: aktiv styrning som standard med
  skuggläge som synligt val (Emil 2026-12-27), gratis beta,
  låg avgift på sikt för premium, lås/larm/garage rörs aldrig.
- fr/it/he/ja/ro/zh/is/de/ar/id/vi/pt är maskinöversatta (2026-12-20) och inte
  granskade av modersmålstalare; rättningar välkomnas via TRANSLATING.md.

## Provkörningar (2026-12-29)
Starta aldrig smartbox/ewapp i provkörning utan  i miljön.
Utan den skickar provkörningen telemetri och skapar falska "hus" i samlaren
(333 st 27–29 dec) som förorenar digest, statistik och loggbegäranden.
