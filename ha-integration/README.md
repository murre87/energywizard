# EnergyWizard för Home Assistant — installationsdörren

En tunn HACS-integration som vinner första minuten inne i Home Assistant:
installera från HACS, lägg till under **Inställningar → Enheter och tjänster**,
få checklistan direkt där och en knapp vidare till EnergyWizards
webbgränssnitt (WD). Ingen YAML, ingen omstart att förstå, **ingen token**.

Själva EnergyWizard kör som **tillägg** på Home Assistant OS eller i
**Docker**. Dörren dubblerar ingenting: den läser bara det Home Assistant
redan vet (integrationer och entiteter), visar vad som finns och vad som
saknas, och pekar vidare till **Sök i mitt hem** i WD. Det börjar i
skuggläge — du ser planen i 14 dagar innan något styrs skarpt.

## Hur fungerar token?

- **Dörren (den här integrationen):** kör inne i Home Assistant och
  behöver ingen token alls. Den frågar aldrig efter en.
- **EnergyWizard som tillägg (HAOS):** Supervisor ger åtkomst
  automatiskt (`homeassistant_api: true` i tillägget). Ingen token
  att skapa eller kopiera, och HA:s inloggning gäller för panelen
  i sidomenyn (Ingress).
- **EnergyWizard i Docker:** en långlivad token skapas i Home Assistant
  och klistras bara in lokalt i EnergyWizard på ditt hemnätverk.
  Den skickas aldrig till något moln och aldrig hit till dörren.

## Installera

1. HACS → ⋮ → Anpassade arkiv → lägg till
   `https://github.com/murre87/energywizard-ha`, kategori **Integration**.
2. Installera *EnergyWizard* och starta om Home Assistant.
3. Inställningar → Enheter och tjänster → Lägg till integration →
   *EnergyWizard*. Läs checklistan.
4. Saknas motorn: installera EnergyWizard-tillägget
   (Inställningar → Tillägg → ⋮ → Arkiv →
   `https://github.com/murre87/energywizard`) eller kör Docker-varianten.
5. Öppna EnergyWizard från panelen i sidomenyn (tillägg) eller
   Besök-knappen på enhetssidan (Docker) och kör **Sök i mitt hem**.

Korten installeras separat som Dashboard från
`https://github.com/murre87/energywizard-cards`.

## Ärligt om läget

Version 0.1.0: checklistan och knappen är byggda och testade mot
logiken, men ännu inte provade i en riktig Home Assistant-installation
av en testare. Checklistan säger okänt när något inte går att se —
den låtsas aldrig att allt är klart.

## Autouppdatering

Autouppdatering är på som standard i EnergyWizard (opt-out i
Inställningar → Appen i appen/webben): nya versioner installeras på
natten (02–05), som tillägg via Home Assistants update-entitet med
backup först, i Docker av uppdateringsvakten med provkörning och
automatisk återgång vid fel. I tillägget finns ingen automatisk
återgång — går något fel återställs backupen i Home Assistant.
Själva HACS-integrationen (den här dörren) uppdateras av
HACS/Home Assistant; slå på automatiska uppdateringar för den i HA
(Inställningar → Enheter och tjänster → EnergyWizard) om du vill
slippa trycka själv. Tills vidare är autouppdateringen grindad av en
flagga och kör bara i testhuset — brytaren är på som standard men
vilande tills den aktiveras för alla hus.
