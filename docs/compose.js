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
      upd: "Uppdateringsvakten: autouppdatering på som standard. Nya versioner installeras på natten 02-05, provas och rullas själv tillbaka om en version krånglar; en version som fallit provas aldrig automatiskt igen. Stäng av i appens inställningar (eller ta bort tjänsten) om du vill uppdatera själv.",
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
      upd: "Update guard: automatic updates on by default. New versions install at night 02-05, are tested and roll back by themselves if a version misbehaves; a version that failed is never retried automatically. Turn it off in the app settings (or remove the service) to update yourself.",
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
    L.push("    volumes:", "      - ./data:/data", "    environment:", `      - TZ=${tzSafe(a.tz)}`, "      - EW_INSTALL_KIND=allinone");
    if (a.mqtt === "new") L.push(`      - MQTT_HOST=${host ? "127.0.0.1" : "mosquitto"}`);
    if (a.mqtt === "ha") L.push(`    # ${t.mqttHa}`);
    if (a.mqtt === "new") L.push("    depends_on:", "      - mosquitto");
    if (a.mqtt === "new") {
      L.push("", `  # ${t.mqttNew}`, "  mosquitto:", "    image: eclipse-mosquitto:2", "    container_name: energywizard-mosquitto",
        "    restart: unless-stopped", "    command: mosquitto -c /mosquitto-no-auth.conf", "    ports:", '      - "1883:1883"',
        "    volumes:", "      - ./mosquitto:/mosquitto/data");
    }
    if (a.update) {
      L.push("", `  # ${t.upd}`, "  updater:", "    image: ghcr.io/murre87/energywizard-updater:latest", "    container_name: energywizard-updater",
        "    restart: unless-stopped", "    volumes:",
        "      - /var/run/docker.sock:/var/run/docker.sock", "      - ./data:/data",
        "    environment:", `      - TZ=${tzSafe(a.tz)}`, "      - EW_INSTALL_KIND=allinone");
    } else {
      L.push(`# ${t.updOff}`);
    }
    return L.join("\n") + "\n";
  }

  if (typeof module !== "undefined") module.exports = { build, tzSafe, ADDON };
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
    let tz = "Europe/Stockholm";
    try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || tz; } catch (e) { /* äldre webbläsare */ }
    function val(name) { const el = form.querySelector(`input[name="${name}"]:checked`); return el ? el.value : ""; }
    function render() {
      const a = { ha: val("ha"), mqtt: val("mqtt"), lan: val("lan") === "yes", update: val("update") === "yes", tz, lang };
      const yml = build(a);
      haos.hidden = yml !== null;
      out.hidden = yml === null;
      form.querySelectorAll(".compose-docker-only").forEach((el) => { el.hidden = yml === null; });
      if (yml === null) return;
      pre.textContent = yml;
      if (dl.dataset.url) URL.revokeObjectURL(dl.dataset.url);
      dl.dataset.url = URL.createObjectURL(new Blob([yml], { type: "text/yaml" }));
      dl.href = dl.dataset.url;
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
