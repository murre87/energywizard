# Installation, development and structure

[← Back to README](../../README.en.md)

## Local learning, not a black box

For Docker and Kubernetes image update status, scheduled checks and a manual check
button, see [Image update checks](../image-updates.md).

The core is a deterministic priority engine (`smartbox/gpm.py`), not a guessing AI - but it is helped by
simple machine learning trained locally on **your own house's** history (`smartbox/learning.py`): how fast
the house and the spa heat up and cool down depending on outdoor temperature and sunshine. The models are
retrained automatically and used by `smartbox/mpc.py` to predict how much heating is actually needed before
power gets expensive. The battery plan learns the battery's real efficiency, capacity and power the same way.
No data is shared between installations.


## Run as a Home Assistant add-on (Supervisor/HAOS)

[![Open your Home Assistant instance and show the add-on repository dialog with a specific repository URL pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fmurre87%2Fenergywizard)

Includes everything: the engine, the web dashboard (port 8503, with the entity picker) and the mobile app
(port 8502), plus its own database. Just set a `dashboard_password` in the add-on options. See
[ha-addon/smartbox/DOCS.md](../../ha-addon/smartbox/DOCS.md) for what is verified and what is not
(never run against a real Supervisor installation; amd64/aarch64 only, not 32-bit armv7).


## Getting started (Docker, one line)

Running Home Assistant OS? Use the add-on above instead.

Otherwise, on any computer with Docker (a Raspberry Pi, NUC or NAS):

```bash
curl -fsSL https://raw.githubusercontent.com/murre87/energywizard/main/install.sh | bash
```

Then open `http://your-computer:8503`. The setup wizard does the rest (pick **English** on the first screen):

1. **Choose a password.**
2. **Connect Home Assistant.** Enter the address and paste a token. The wizard tests the connection before saving.
3. **Pick your devices.** The entity picker finds them in Home Assistant. Tick what you have and press **Save and start**.

No file needs editing. Everything is stored in `~/energywizard/data`. The bundled
Watchtower updates EnergyWizard every six hours to the latest version, without
asking and without automatic rollback if a version misbehaves. To decide
yourself: remove the `watchtower` service and the
`com.centurylinklabs.watchtower.enable=true` label from `docker-compose.yml` and
update with `docker compose pull && docker compose up -d`, or pin a version in
the image line (e.g. `ghcr.io/murre87/energywizard:1.2.355`) so you can go
back. The website generates a compose file where automatic updates are an
explicit choice (default: no). The same answers also give templates for
Portainer, Unraid and TrueNAS and a Proxmox script. They have not been
tried on those hosts yet. Before installing, the site lets you pick
equipment and see what can be controlled, what is only read, and what
starts in shadow mode.

🕶️ **Want to try it safely first?** Turn on **Shadow mode** under Settings. EnergyWizard then calculates and plans as usual
next to your current system, but sends nothing to your devices, and shows a list of what it *would* have done.

Prefer doing it yourself? `docker-compose.enkel.yml` is enough - save it as `docker-compose.yml` and run
`docker compose up -d`. Or without compose:

**Developers, running from the clone:** copy `.env.example` to `.env`, create `config/house_config.yaml`
(see `config/house_config.example.yaml`) and set `HOUSE_CONFIG_HOST_PATH=./config/house_config.yaml`.
Then `docker compose --profile webdashboard up -d --build`. Without `--build` Docker runs the published
image and ignores the clone. Do not run Watchtower against these containers while testing your own code,
or it replaces the local image. A driver you added has to be registered in `smartbox/house_config.py`
under the same name as `heat_pump.driver` (or the matching registry), with `enabled: true`. An unknown
name is read and then does nothing. In the wizard, **Create house_config.yaml from these choices** builds
a new file from the ticks. It is not the file the engine reads. Heat pump and fuse written in
`config/house_config.yaml` are in **Download the file the engine reads**.

```bash
docker run -d --name energywizard --restart unless-stopped -p 8503:8503 -p 8502:8502 -v energywizard:/data ghcr.io/murre87/energywizard:latest
```

**From source:** use `docker-compose.yml`, not `docker-compose.enkel.yml`. Run
`docker compose --profile webdashboard up -d --build`. Without `--build` Compose uses the
published image, so edits in your checkout are not what runs. Point `HOUSE_CONFIG_HOST_PATH`
in `.env` at your `config/house_config.yaml`. The engine reads that file, and its log starts with `📄 Husets konfiguration:` naming the file, the house_id and what is switched on, so you can see that it is yours. A main fuse changed in the app afterwards wins over the file. The guide's
download includes the heat pump and fuse already in it, not only the boxes you tick.

**Australia / Amber:** select Australia (AUD) in price settings and choose your Home Assistant price sensor.
See [Australian prices and dynamic forecast refreshes](../australian-prices.md) for GST, timezone, and current-price setup.


## 🌍 Translate

The web and the mobile app are available in Swedish and English. The language is chosen in the setup wizard and
can be changed under Settings. Anyone can fix a text or add a new language directly on GitHub, without
programming: see [TRANSLATING.md](../../TRANSLATING.md).


## ❤️ Support the project

The open base is free and works locally without a subscription. Premium planning is free during the open beta and will then carry a low monthly fee. No ads, no sale of user data. The most expensive part is not the
code but **verifying against real hardware**.

Much of the code is written, reviewed and tested together with Claude, an AI that costs money for every hour it
works. Over the past few weeks, developing EnergyWizard has cost around €1,000, and everything is shared for free
with everyone who uses it. If you think the project is worth it, we would be very grateful for a sponsorship, big
or small.

<p>
  <a href="https://github.com/sponsors/murre87"><img src="https://img.shields.io/badge/Sponsor_on_GitHub-%E2%9D%A4-db61a2?style=for-the-badge&logo=githubsponsors&logoColor=white" alt="Sponsor on GitHub"></a>
</p>

- ⭐ **Star the repo** - it makes the project easier to find.
- 🙋 **Become a beta tester** - [open a "Beta tester: my house" issue](https://github.com/murre87/energywizard/issues) and tell us what you have.
- 🐛 **Report bugs** with the log - [open an issue](https://github.com/murre87/energywizard/issues).


## License

EnergyWizard Open is free software under the [GNU Affero General Public License v3.0](../../LICENSE) (AGPL-3.0).
You may use, modify and share the code freely. Anyone who distributes a modified version, or runs it as a service
for others, must share their source code under the same license.

That includes the telemetry: it is on in our own builds and has no off switch, but it is not a condition of
use. You may modify it away and use and distribute the modified version under AGPL-3.0.

The Lua drivers in `smartbox/ftw_drivers/` come from
[srcfl/device-drivers](https://github.com/srcfl/device-drivers) (Sourceful/FTW) and are used and distributed
under the upstream AGPL-3.0, with the upstream license text and notices included unchanged (`UPSTREAM-*` in
the same folder). No separate permission from Sourceful exists or is claimed; an earlier wording about an "OK"
was an over-interpretation and has been removed (see #231). Local changes against upstream are listed in
`smartbox/ftw_drivers/NOTICE.md`, and fixes are sent back to the source as pull requests first.

**The boundary to the closed parts.** The Homey app and the private planner (premium) are separate programs
that contain no code from this AGPL base: the Homey app is a thin client with its own drivers, and the planner
is a separate service the base talks to over the network. Safety and local control always live in the open
base. This is a code boundary, not a legal opinion: if AGPL code is ever copied into a closed part, AGPL-3.0
applies to that part, and that must then be said plainly instead of hidden.


## Structure

- `smartbox/` – the control engine (main loop, drivers, priority engine).
- `webdashboard/` – desktop/tablet dashboard. `ewapp/` – the mobile app (PWA).
- `docs/` – the public site (GitHub Pages), in Swedish and English.
- Images are built by GitHub (`.github/workflows/docker.yml`) to `ghcr.io/murre87/energywizard-*`.

## Uninstalling — release control first

Do not just remove the container/add-on while EnergyWizard controls sharply: a
charger, pump or battery can be left in the state the system last set (e.g.
lowered charge current or eco mode). First turn on **shadow mode** (or switch
control off per device under Who controls what), wait a minute so devices are
released back to their own schedules, then remove the container/add-on. Your
data stays in the data folder until you delete it yourself.

## Monthly report by email needs your own SMTP

Archive, reading, PDF and manual sending of the monthly report are open to
everyone. The automatic notification and automatic email on the 2nd require
registration/premium, and the email is sent through **your own SMTP server**
(configured in the web UI or with `EW_SMTP_*` environment variables) — there is
no external mail service. Without SMTP the email is queued honestly instead of
pretending to be sent.

## The Android app lives in its own repository

The real Android app (QR pairing, widgets, push notifications via UnifiedPush
with a distributor app such as ntfy) is developed in
[murre87/energywizard-android](https://github.com/murre87/energywizard-android)
and downloaded as a signed APK from the website. The `android/` folder in this
repository is an old duplicate (0.1.0, without push) kept only as history — do
not build from it.
