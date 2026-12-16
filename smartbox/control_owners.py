"""Vem styr vad? — ett enkelt ägarval per sak i huset (wd, Inställningar → Styrning).

Emil 2026-12-16: en icke-teknisk användare ska kunna se vem som styr varje sak
och byta med ett tryck, utan formulär och utan Spara-knapp. Bil och husbatteri
ägs via grid_rewards (EnergyWizard/Tibber/ingen); värmepump, varmvatten,
spabad och lampor sparas här i ew_settings. Batteriets läge (styr/samarbete/av)
kan sättas här i stället för bara i house_config.yaml.

Motorn läser valen varje varv: "pumpen sköter sig själv" betyder att
EnergyWizard inte skriver rumsbörvärde, varmvattenbörvärden eller
kurvförskjutning (förskjutningen nollställs en gång vid bytet), och
av-lägena stoppar skrivningar mot spabad och lampscheman. Säkringsskyddet
räknar alltid uppmätt effekt, oavsett vem som styr vad.
"""
import ew_settings

KEY = "control_owners"

CHOICES = {
    "pump": ("ew", "self"),
    "hotwater": ("ew", "off"),
    "spa": ("ew", "off"),
    "lamps": ("ew", "off"),
    "battery_mode": ("styr", "samarbete", "av"),
}
DEFAULTS = {"pump": "ew", "hotwater": "ew", "spa": "ew", "lamps": "ew",
            "battery_mode": None}


class ControlOwnersError(ValueError):
    """Fel med text som går att visa för användaren."""


def normalize(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULTS)
    for key, allowed in CHOICES.items():
        value = raw.get(key)
        if value in allowed:
            out[key] = value
    return out


def load() -> dict:
    return normalize(ew_settings.get(KEY))


def save(raw) -> dict:
    config = normalize(raw)
    ew_settings.update(**{KEY: config})
    return config


def set_choice(key, value) -> dict:
    if key not in CHOICES:
        raise ControlOwnersError("Okänd sak")
    if value not in CHOICES[key]:
        raise ControlOwnersError("Okänt val")
    config = load()
    config[key] = value
    return save(config)


def pump_self(config=None) -> bool:
    return (config or load())["pump"] == "self"


def hotwater_off(config=None) -> bool:
    """Varmvatten av, eller pumpen sköter sig själv (då rörs inte varmvattnet heller)."""
    config = config or load()
    return config["pump"] == "self" or config["hotwater"] == "off"


def spa_off(config=None) -> bool:
    return (config or load())["spa"] == "off"


def lamps_off(config=None) -> bool:
    return (config or load())["lamps"] == "off"


def battery_mode(config=None):
    """Batteriläget valt i wd, eller None = house_config.yaml gäller som förut."""
    return (config or load())["battery_mode"]
