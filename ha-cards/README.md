# EnergyWizard-kort för Home Assistant

Sex kort som visar EnergyWizard direkt i Home Assistant: **Hemmet** (energiflöde, elpris med plan, bilar), **Värme** (termostatratt, varmvatten, billiga och dyra pass), **Bil** (laddnivå och planerade pass över elpriset), **Ekonomi** (köpt och såld el, sparat genom tajmning och mot självförbrukning) **Sol och batteri** (produktion, prognos och batteriets plan) och **Varmvatten och spabad** (tank- och badtemperatur, nästa badtid och om uppvärmningen är planerad).
De ser ut som appen och fungerar likadant för **HA-tillägget** och för **Docker**, eftersom de bara läser en sensor,
`sensor.energywizard_kort`, som EnergyWizard publicerar. Kortet når aldrig EnergyWizards egen webb och behöver ingen inloggning.

## Krav

- EnergyWizard med kortsensorn (1.2.125 eller senare). Kontrollera i HA: Utvecklarverktyg → Tillstånd →
  sök `energywizard_kort`. Sensorn uppdateras varje minut.
- Home Assistant 2024.1 eller senare.

## Installera

**Marknadsplatsen (Home Assistant 2026.11 eller senare) – fungerar inte än (#736)**
Lägg **inte** till `https://github.com/murre87/energywizard` i Marknadsplatsen. Samma arkiv är också
tilläggsarkivet för EnergyWizard-appen (`repository.yaml` + `ha-addon/`), och Marknadsplatsen vägrar
arkiv som innehåller appar: den svarar att arkivet "innehåller appar" och att den inte installerar appar.
Ett arkiv kan bara vara en sak i taget, så korten behöver ett eget arkiv utan appen innan de kan
installeras den vägen. Tills dess: installera manuellt nedan (fungerar på alla versioner), eller via
HACS på HA 2026.10 och äldre.

**HACS (HA 2026.10 och äldre)**
1. HACS → ⋮ → Anpassade arkiv → lägg till `https://github.com/murre87/energywizard`, kategori **Dashboard**.
2. Sök efter *EnergyWizard cards* och installera. Det är samma arkiv som EnergyWizard själv; HACS hämtar bara `dist/energywizard-cards.js`.
3. Ladda om webbläsaren (Ctrl+F5).

**Manuellt**
1. Kopiera `dist/energywizard-cards.js` till `/config/www/`.
2. Inställningar → Dashboards → ⋮ → Resurser → lägg till `/local/energywizard-cards.js` som *JavaScript-modul*.

## Lägg till korten

Alla sex korten har en **visuell redigerare**: lägg till kortet i HA:s gränssnitt och ställ in sensor, titel och språk där, plus startflik på Hemmet, bilens id på Bil, startperiod på Ekonomi och **Visa knappar** på korten med knappar. YAML fungerar som förut och redigeraren skriver samma nycklar; standardvärden lämnas ute.

```yaml
type: custom:energywizard-house-card
entity: sensor.energywizard_kort   # valfritt, det här är standard
title: Hemmet                      # valfritt
tab: now                           # now | plan | cars, startflik (valfritt)
language: sv                       # sv | en | cs, annars HA:s språk
controls: true                     # false döljer knapparna
```

**Hemmet** har tre flikar:

- **Nu**: sol, elnät, hemmet och det som drar el, med rörliga prickar dit elen går, och varför motorn gör som den gör.
- **Plan**: dygnets elpris kvart för kvart som en klocka (som i appen) eller som staplar, med bilens laddning och solprognosen.
- **Bilar**: varje bil med laddnivå, effekt och status.

Med MQTT påslaget (Inställningar → Home Assistant via MQTT) får huset väljaren `select.energywizard_away_mode`. **Nu**-fliken visar den som **Hemma** och **Borta**, samma lägen som i appen. Borta frostskyddar huset till 15 °C, stänger varmvatten och låter spabadet svalna. Saknas väljaren, eller `controls: false`, läser kortet bara. Står pumpen i manuellt driftläge, eller är skuggläge på, visas varför börvärdet inte skickas.

**Värme** och **Bil** läggs till på samma sätt:

```yaml
type: custom:energywizard-heat-card
controls: true      # false döljer knapparna
```

Med MQTT påslaget (Inställningar → Home Assistant via MQTT) och en påslagen värmepump får huset väljaren `select.energywizard_heat_mode`. Kortet visar den som **Auto**, **Varm** och **Sänkt**, samma lägen som i appen. Värme-kortet visar också samma **Hemma** och **Borta** när den väljaren finns, och **sommarstrategin** (`select.energywizard_summer_strategy`): **Endast varmvatten**, **Sänkt värmestopp** eller **Av**, samma inställning som motorn läser (`summer_mode_strategy`). Strategin styr pumpen när det är sommar; Av rör ingenting. Saknas väljarna, eller `controls: false`, läser kortet bara. Står pumpen i manuellt driftläge, eller är skuggläge på, visas varför börvärdet inte skickas.

```yaml
type: custom:energywizard-car-card
car: tesla          # bilens id, valfritt (annars visas alla bilar)
```

**Ekonomi** visar köpt och såld el för idag, 7 dagar och den här månaden, med snittpris, sparat genom tajmning och (när det finns ett batteri att jämföra med) sparat mot självförbrukning. Siffrorna är desamma som på Ekonomisidan. En period utan dagar visas tom.

```yaml
type: custom:energywizard-economy-card
period: today       # today | week | month, startperiod (valfritt)
```

**Sol och batteri** visar produktionen nu, prognosen för resten av idag och för imorgon (samma prognos som planen), batteriets laddnivå och om planen laddar, sparar, laddar ur eller säljer.

```yaml
type: custom:energywizard-battery-card
```

**Varmvatten och spabad** visar tankens temperatur, badets temperatur, nästa badtid och om uppvärmningen är planerad. En tid som saknas visas inte som noll. Uppvärmningens exakta starttimme räknas inte på kortet: inom 36 timmar planerar EnergyWizard den, längre bort inte än.

```yaml
type: custom:energywizard-bath-card
```

Bil-kortet kan visa Ladda nu, Pausa och Auto när bilens MQTT-väljare finns. Hemmet och Värme kan visa Hemma och Borta, och Värme dessutom Auto, Varm och Sänkt samt sommarstrategin. Övriga kort läser bara. Varje kommando, även avvisade, journalförs i Historik med källa, enhet och läge.

Tider visas alltid som 24-timmarsklocka (TT:MM), aldrig AM/PM.

## Utveckling

Källan är `ha-cards/energywizard-cards.js`. Efter en ändring kopieras den till `dist/` (det är den filen HACS hämtar), annars stoppar testet `tests/test_ha_cards_dist.py`.

`preview.html` visar kortet med exempeldata, utan Home Assistant. Öppna den i en webbläsare. Parametrar: `?theme=light`,
`?tab=plan`, `?lang=en`, `?empty=1` (ingen data), `?missing=1` (sensorn saknas), `?away=Borta`, `?summer=Av`, `?blocked=shadow` eller `?blocked=manual`, `?fail=1` (kommandot misslyckas), `?controls=0` (inga knappar), `?editor=1` (den visuella redigeraren under kortet, med konfigurationen den skriver).

?card=heat, ?card=car, ?card=economy, ?card=battery och ?card=bath visar de andra korten. `?period=week` och `?nobat=1` hör till ekonomikortet.

Sensorns schema står överst i `smartbox/ha_card_feed.py`.
