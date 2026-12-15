# EnergyWizard

Minut-för-minut styrning av elbil, värmepump, solcellsexport, spabad och
huvudsäkring efter spotpriset - som ett vanligt Home Assistant-tillägg,
ingen docker-compose krävs.

Tillägget innehåller allt i en container: huvudmotorn, webdashboarden
(port 8503, med entitetsväljaren, även som panel i Home Assistants
sidomeny via Ingress) och mobilappen (port 8502). Anslutningen till
Home Assistant sköts av tillägget själv, ingen token behöver klistras in.

Se [DOCS.md](DOCS.md) för installation och begränsningar och
[CHANGELOG.md](CHANGELOG.md) för ändringar. Fullständig dokumentation:
[huvudrepot](https://github.com/murre87/energywizard).
