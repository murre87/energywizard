#!/usr/bin/env bash
# EnergyWizard: installera med en rad. Resten görs i webben.
#
#   curl -fsSL https://raw.githubusercontent.com/murre87/energywizard/main/install.sh | bash
#
# Lägger docker-compose.yml i ~/energywizard (eller EW_DIR) och startar. Går att köra igen
# för att uppdatera; datamappen ./data behålls.
set -euo pipefail
DIR="${EW_DIR:-$HOME/energywizard}"
URL="https://raw.githubusercontent.com/murre87/energywizard/main/docker-compose.enkel.yml"

say() { printf '\033[1;32m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mFel:\033[0m %s\n' "$*" >&2; exit 1; }

command -v docker >/dev/null || die "Docker saknas. Installera det först: https://docs.docker.com/engine/install/"
docker compose version >/dev/null 2>&1 || die "'docker compose' saknas. Installera Docker Compose v2."
docker info >/dev/null 2>&1 || die "Docker svarar inte. Kör som en användare i gruppen docker, eller med sudo."

mkdir -p "$DIR/data"
cd "$DIR"
# Punkt 35: skriv aldrig tyst över en befintlig docker-compose.yml.
# Ladda ner till tempfil först; skiljer den sig från den befintliga
# sparas en tidsstämplad backup innan den ersätts, och det sägs rakt ut.
say "Hämtar docker-compose.yml till $DIR"
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
curl -fsSL "$URL" -o "$tmp"
if [ -f docker-compose.yml ] && ! cmp -s "$tmp" docker-compose.yml; then
  backup="docker-compose.yml.backup-$(date +%Y%m%d-%H%M%S)"
  cp -p docker-compose.yml "$backup"
  say "Din befintliga docker-compose.yml sparades som $backup innan den ersattes."
  say "Har du egna ändringar i den, för över dem till den nya filen."
fi
mv "$tmp" docker-compose.yml
trap - EXIT
say "Startar EnergyWizard (första gången tar det någon minut)"
docker compose pull -q
docker compose up -d

ip=$(hostname -I 2>/dev/null | awk '{print $1}'); ip="${ip:-den-här-datorn}"
echo
say "Klart! Öppna http://$ip:8503 och följ startguiden."
echo "    Den frågar efter en engångskod (står i loggen: docker compose logs),"
echo "    ett lösenord, Home Assistants adress och en token,"
echo "    och sedan väljer du dina prylar. Ingen fil behöver ändras."
echo "    Obs: den medföljande Watchtower uppdaterar EnergyWizard var sjätte timme"
echo "    till senaste versionen, utan automatisk återställning. Vill du uppdatera"
echo "    själv, ta bort watchtower-tjänsten ur docker-compose.yml (se kommentarerna"
echo "    i filen). Telemetrin är alltid på — se docs/telemetri.md i repot."
