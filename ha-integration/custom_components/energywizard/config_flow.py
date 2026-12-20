"""Installationsdörren: checklista direkt i HA + knapp till WD.

Flödet frågar aldrig efter token. Som tillägg på HAOS ger Supervisor
EnergyWizard åtkomst automatiskt; i Docker skapas token i HA och
klistras bara in lokalt i EnergyWizard, aldrig här och aldrig i molnet.
"""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback

from .brand_guide import guide_markdown
from .checklist import build_checklist, summary
from .const import CONF_WD_URL, DEFAULT_WD_URL, DOMAIN, NAME
from .snapshot import take_snapshot


def checklist_markdown(rows) -> str:
    lines = []
    for row in rows:
        mark = "✅" if row["ok"] is True else ("❌" if row["ok"] is False else "➖")
        line = f"{mark} {row['detail']}"
        if row["action"]:
            line += f"\n   → {row['action']}"
        lines.append(line)
    return "\n".join(lines)


class EnergyWizardConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        rows = build_checklist(**take_snapshot(self.hass))
        result = summary(rows)
        if user_input is not None:
            return self.async_create_entry(
                title=NAME,
                data={CONF_WD_URL: (user_input.get(CONF_WD_URL) or DEFAULT_WD_URL).strip()},
            )
        schema = vol.Schema({
            vol.Optional(CONF_WD_URL, default=DEFAULT_WD_URL): str,
        })
        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            description_placeholders={
                "checklist": checklist_markdown(rows) + "\n\n" + guide_markdown(),
                "state": result["state"],
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return EnergyWizardOptionsFlow(config_entry)


class EnergyWizardOptionsFlow(config_entries.OptionsFlow):
    def __init__(self, config_entry):
        self._entry = config_entry

    async def async_step_init(self, user_input=None):
        rows = build_checklist(**take_snapshot(self.hass))
        if user_input is not None:
            data = dict(self._entry.data)
            data[CONF_WD_URL] = (user_input.get(CONF_WD_URL) or DEFAULT_WD_URL).strip()
            self.hass.config_entries.async_update_entry(self._entry, data=data)
            return self.async_create_entry(title="", data={})
        current = self._entry.data.get(CONF_WD_URL, DEFAULT_WD_URL)
        schema = vol.Schema({vol.Optional(CONF_WD_URL, default=current): str})
        return self.async_show_form(
            step_id="init",
            data_schema=schema,
            description_placeholders={"checklist": checklist_markdown(rows)},
        )
