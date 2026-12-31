// #1023: Docker-compose från webbsidan. Tre frågor (HA? MQTT? LAN?) och host-nätverk
// rätt från början, så sökningen i hemmet ser Husdata, Modbus och mDNS direkt.
// Allt räknas i webbläsaren: inga svar skickas någonstans.
(function () {
  "use strict";

  const IMAGE = "ghcr.io/murre87/energywizard:latest";
  const ADDON = "https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fmurre87%2Fenergywizard";

  const TXT = {
    sv: {
      head: "EnergyWizard, genererad på murre87.github.io/energywizard",
      run: "Spara som docker-compose.yml i en tom mapp och kör: docker compose up -d",
      open: "Öppna sedan http://<datorns-adress>:8503. Startguiden frågar efter resten.",
      host: "host-nätverk: sökningen i hemmet ser Husdata, Modbus och mDNS på ditt LAN",
      bridge: "bridge-nät: bara de portar som står här syns, sökningen ser inte ditt LAN",
      ha: (w) => w === "docker" ? "Home Assistant i Docker på samma dator: guiden hittar den själv"
        : w === "other" ? "Home Assistant på en annan dator: guiden letar upp den på nätet"
        : "ingen Home Assistant: styrning direkt mot utrustningen",
      mqttHa: "MQTT: guiden föreslår Home Assistants broker, lösenordet stannar på servern",
      mqttNew: "egen MQTT-broker utan lösenord, bara för ditt LAN. Sätt lösenord om nätet delas med andra.",
      upd: "Watchtower: uppdaterar EnergyWizard var sjätte timme till senaste versionen, utan att fråga och utan automatisk återställning. Ta bort tjänsten (och etiketten) om du vill uppdatera själv, eller pinna en version i image-raden för att kunna gå tillbaka.",
      updOff: "Uppdatera själv: docker compose pull && docker compose up -d",
      haos: "Du kör Home Assistant OS eller Supervised. Använd tillägget i stället för Docker: en knapp, och token sköts automatiskt. Ärligt märkt: tillägget stöder amd64 och aarch64 (inte 32-bitars armv7) och har ännu inte körts mot en riktig Supervisor-installation — fungerar det inte, öppna ett GitHub-ärende med loggen.",
      addon: "Lägg till i Home Assistant",
      copied: "Kopierad",
    },
    en: {
      head: "EnergyWizard, generated at murre87.github.io/energywizard",
      run: "Save as docker-compose.yml in an empty folder and run: docker compose up -d",
      open: "Then open http://<computer-address>:8503. The setup guide asks for the rest.",
      host: "host network: the home search sees Husdata, Modbus and mDNS on your LAN",
      bridge: "bridge network: only the ports listed here are reachable, the search cannot see your LAN",
      ha: (w) => w === "docker" ? "Home Assistant in Docker on the same computer: the guide finds it itself"
        : w === "other" ? "Home Assistant on another computer: the guide looks for it on the network"
        : "no Home Assistant: control talks to the equipment directly",
      mqttHa: "MQTT: the guide suggests Home Assistant's broker, the password stays on the server",
      mqttNew: "own MQTT broker without a password, for your LAN only. Set a password if the network is shared.",
      upd: "Watchtower: updates EnergyWizard every six hours to the latest version, without asking and without automatic rollback. Remove the service (and the label) to update yourself, or pin a version in the image line so you can go back.",
      updOff: "Update yourself: docker compose pull && docker compose up -d",
      haos: "You run Home Assistant OS or Supervised. Use the add-on instead of Docker: one button, and the token is handled automatically. Honestly labelled: the add-on supports amd64 and aarch64 (not 32-bit armv7) and has not yet been run against a real Supervisor installation — if it does not work, open a GitHub issue with the log.",
      addon: "Add to Home Assistant",
      copied: "Copied",
    },
  };

  function tzSafe(tz) {
    return /^[A-Za-z_]+(\/[A-Za-z0-9_+-]+)*$/.test(tz || "") ? tz : "Europe/Stockholm";
  }

  // a = {ha: "haos"|"docker"|"other"|"none", mqtt: "ha"|"new"|"none", lan: bool, update: bool, tz, lang}
  function build(a) {
    const t = TXT[a.lang === "en" ? "en" : "sv"];
    if (a.ha === "haos") return null;
    const host = !!a.lan;
    const L = [];
    L.push(`# ${t.head}`, `# ${t.run}`, `# ${t.open}`, `# ${t.ha(a.ha)}`);
    L.push("services:", "  energywizard:", `    image: ${IMAGE}`, "    container_name: energywizard", "    restart: unless-stopped");
    if (host) {
      L.push(`    network_mode: host   # ${t.host}`);
    } else {
      L.push(`    # ${t.bridge}`, "    ports:", '      - "8503:8503"', '      - "8502:8502"');
    }
    L.push("    volumes:", "      - ./data:/data", "    environment:", `      - TZ=${tzSafe(a.tz)}`);
    if (a.mqtt === "new") L.push(`      - MQTT_HOST=${host ? "127.0.0.1" : "mosquitto"}`);
    if (a.mqtt === "ha") L.push(`    # ${t.mqttHa}`);
    if (a.mqtt === "new") L.push("    depends_on:", "      - mosquitto");
    if (a.update) L.push("    labels:", "      - com.centurylinklabs.watchtower.enable=true");
    if (a.mqtt === "new") {
      L.push("", `  # ${t.mqttNew}`, "  mosquitto:", "    image: eclipse-mosquitto:2", "    container_name: energywizard-mosquitto",
        "    restart: unless-stopped", "    command: mosquitto -c /mosquitto-no-auth.conf", "    ports:", '      - "1883:1883"',
        "    volumes:", "      - ./mosquitto:/mosquitto/data");
    }
    if (a.update) {
      L.push("", `  # ${t.upd}`, "  watchtower:", "    image: nickfedor/watchtower:latest", "    container_name: energywizard-watchtower",
        "    restart: unless-stopped", "    command: --label-enable --cleanup --interval 21600", "    volumes:",
        "      - /var/run/docker.sock:/var/run/docker.sock");
    } else {
      L.push(`# ${t.updOff}`);
    }
    return L.join("\n") + "\n";
  }

  // Samma compose-fil, med en rad om var den klistras in. Inte provad på riktig Unraid/TrueNAS/Portainer/Proxmox.
  function platforms(a) {
    const yml = build(a);
    if (yml === null) return null;
    const note = {
      portainer: "# Portainer: Stacks → Add stack → klistra in. Samma fil som docker-compose.yml.",
      unraid: "# Unraid: Compose Manager, eller spara som docker-compose.yml. Inte en Community Applications-mall.",
      truenas: "# TrueNAS SCALE: Apps → Custom App / Install via YAML. Samma tjänster som docker-compose.yml.",
    };
    const stamp = (line) => line + "\n" + yml;
    return {
      "docker-compose.yml": yml,
      "portainer-stack.yml": stamp(note.portainer),
      "unraid-compose.yml": stamp(note.unraid),
      "truenas-compose.yml": stamp(note.truenas),
      "proxmox-lxc.sh": proxmoxScript(a, yml),
    };
  }

  function proxmoxScript(a, yml) {
    return [
      "#!/bin/bash",
      "# EnergyWizard på Proxmox: Debian-LXC med Docker. Kör som root på värden.",
      "# Inte provad mot en riktig Proxmox-värd. Nätverk: " + (a.lan ? "brygga med värdens LAN, host-nät i containern." : "bara publicerade portar."),
      "set -euo pipefail",
      "CTID=${CTID:-120}",
      "HOSTNAME=${HOSTNAME:-energywizard}",
      "STORAGE=${STORAGE:-local-lvm}",
      "TEMPLATE=${TEMPLATE:-local:vztmpl/debian-12-standard_amd64.tar.zst}",
      "pct create \"$CTID\" \"$TEMPLATE\" --hostname \"$HOSTNAME\" --memory 2048 --cores 2 --rootfs \"${STORAGE}:8\" --net0 name=eth0,bridge=vmbr0,ip=dhcp --unprivileged 1 --features nesting=1,keyctl=1",
      "pct start \"$CTID\"",
      "pct exec \"$CTID\" -- bash -lc 'apt-get update && apt-get install -y ca-certificates curl && install -m 0755 -d /etc/apt/keyrings && curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc && chmod a+r /etc/apt/keyrings/docker.asc && echo \"deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian $(. /etc/os-release && echo \"$VERSION_CODENAME\") stable\" > /etc/apt/sources.list.d/docker.list && apt-get update && apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin'",
      "pct exec \"$CTID\" -- mkdir -p /opt/energywizard",
      "cat > /tmp/energywizard-compose.yml <<'EWCOMPOSE'",
      yml.replace(/\n$/, ""),
      "EWCOMPOSE",
      "pct push \"$CTID\" /tmp/energywizard-compose.yml /opt/energywizard/docker-compose.yml",
      "pct exec \"$CTID\" -- bash -lc 'cd /opt/energywizard && docker compose up -d'",
      "echo \"Öppna http://<lxc-adress>:8503 när containern har en adress.\"",
      "",
    ].join("\n");
  }

  // Före installation: vad huset kan få, utan att låtsas att något redan är inkopplat.
  // Nivåerna följer den ärliga märkeslistan: styr, skugga först, eller bara läsning.
  const COMPAT = {
    pump: {
      none: "none",
      thermia: "control",
      climate: "control",
      nibe: "shadow",
      sigrin: "shadow",
      qvantum: "shadow",
      other: "unknown",
    },
    battery: {
      none: "none",
      solax: "control",
      growatt: "control",
      solis: "control",
      fronius: "control",
      foxess: "control",
      ferroamp: "shadow",
      solaredge: "read",
      other: "read",
    },
    car: {
      none: "none",
      tesla: "control",
      nissan: "control",
      polestar: "read",
      zeekr: "read",
      other: "read",
    },
    charger: {
      none: "none",
      easee: "control",
      ocpp: "shadow",
      zaptec: "shadow",
      other: "shadow",
    },
    meter: {
      none: "none",
      tibber: "read",
      homewizard: "read",
      p1: "read",
    },
  };

  function compat(a) {
    const pick = (kind) => COMPAT[kind][a[kind] || "none"] || "unknown";
    const meter = pick("meter");
    return {
      overview: meter === "read",
      pump: pick("pump"),
      battery: pick("battery"),
      car: pick("car"),
      charger: pick("charger"),
      meter: meter,
    };
  }

  if (typeof module !== "undefined") module.exports = { build, tzSafe, ADDON, platforms, compat };
  if (typeof document === "undefined") return;

  function mount() {
    const form = document.getElementById("composeForm");
    if (!form) return;
    const lang = document.documentElement.lang === "en" ? "en" : "sv";
    const t = TXT[lang];
    const out = document.getElementById("composeOut");
    const pre = document.getElementById("composeYaml");
    const haos = document.getElementById("composeHaos");
    const dl = document.getElementById("composeDownload");
    const platformsBox = document.getElementById("composePlatforms");
    let tz = "Europe/Stockholm";
    try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || tz; } catch (e) { /* äldre webbläsare */ }
    function val(name) { const el = form.querySelector(`input[name="${name}"]:checked`); return el ? el.value : ""; }
    function render() {
      const a = { ha: val("ha"), mqtt: val("mqtt"), lan: val("lan") === "yes", update: val("update") === "yes", tz, lang };
      const yml = build(a);
      haos.hidden = yml !== null;
      out.hidden = yml === null;
      form.querySelectorAll(".compose-docker-only").forEach((el) => { el.hidden = yml === null; });
      if (platformsBox) platformsBox.hidden = yml === null;
      if (yml === null) return;
      pre.textContent = yml;
      if (dl.dataset.url) URL.revokeObjectURL(dl.dataset.url);
      dl.dataset.url = URL.createObjectURL(new Blob([yml], { type: "text/yaml" }));
      dl.href = dl.dataset.url;
      const files = platforms(a);
      if (files && platformsBox) {
        platformsBox.querySelectorAll("[data-platform]").forEach((el) => {
          const name = el.getAttribute("data-platform");
          const body = files[name];
          if (!body) return;
          if (el.dataset.url) URL.revokeObjectURL(el.dataset.url);
          el.dataset.url = URL.createObjectURL(new Blob([body], { type: name.endsWith(".sh") ? "text/x-shellscript" : "text/yaml" }));
          el.href = el.dataset.url;
          el.download = name;
        });
      }
    }
    const compatForm = document.getElementById("compatForm");
    const compatOut = document.getElementById("compatOut");
    function renderCompat() {
      if (!compatForm || !compatOut) return;
      const val = (id) => { const el = document.getElementById(id); return el ? el.value : "none"; };
      const r = compat({ pump: val("compatPump"), battery: val("compatBattery"), car: val("compatCar"), charger: val("compatCharger"), meter: val("compatMeter") });
      const line = compatOut.getAttribute("data-lines");
      const labels = line ? JSON.parse(line) : null;
      if (!labels) return;
      const word = (level) => labels[level] || level;
      compatOut.textContent = [
        labels.overview + ": " + (r.overview ? labels.yes : labels.needMeter),
        labels.pump + ": " + word(r.pump),
        labels.battery + ": " + word(r.battery),
        labels.car + ": " + word(r.car),
        labels.charger + ": " + word(r.charger),
        labels.honest,
      ].join(" · ");
    }
    if (compatForm) {
      compatForm.addEventListener("change", renderCompat);
      renderCompat();
    }
    form.addEventListener("change", render);
    document.getElementById("composeCopy").addEventListener("click", (ev) => {
      const btn = ev.currentTarget;
      if (navigator.clipboard) navigator.clipboard.writeText(pre.textContent).then(() => { btn.textContent = t.copied; }).catch(() => {});
    });
    document.getElementById("composeAddon").href = ADDON;
    haos.querySelector("[data-haos-text]").textContent = t.haos;
    render();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount); else mount();
})();
