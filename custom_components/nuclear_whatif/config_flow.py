"""Config and options flow."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.util import dt as dt_util
import voluptuous as vol

from .const import (
    BORDER_MODES,
    CONF_ACCEPT,
    CONF_AVAILABILITY,
    CONF_BORDER_MODE,
    CONF_ENTSOE_TOKEN,
    CONF_HISTORY_DAYS,
    CONF_SCENARIOS,
    CONF_SOURCE,
    CONF_ZONES,
    DEFAULT_AVAILABILITY,
    DEFAULT_BORDER_MODE,
    DEFAULT_HISTORY_DAYS,
    DEFAULT_SCENARIOS,
    DEFAULT_SOURCE,
    DEFAULT_ZONES,
    DOMAIN,
    MAX_HISTORY_DAYS,
    NAME,
    REPO_URL,
    SCENARIO_OPTIONS,
    SOURCE_ENTSOE,
    SOURCES,
    USER_AGENT,
    ZONE_OPTIONS,
)
from .engine.api import AccessDenied, ApiError, DataClient
from .engine.cache import CET
from .engine.entsoe import EntsoeSource

# Translations may not contain URLs; the link is passed as a placeholder.
DISCLAIMER_URL = f"{REPO_URL}/blob/main/DISCLAIMER.md"


def _settings_schema(values: dict[str, Any]) -> dict[Any, Any]:
    return {
        vol.Required(
            CONF_ZONES, default=[z.lower() for z in values.get(CONF_ZONES, DEFAULT_ZONES)]
        ): SelectSelector(
            SelectSelectorConfig(
                options=ZONE_OPTIONS,
                multiple=True,
                mode=SelectSelectorMode.DROPDOWN,
                translation_key="zone",
            )
        ),
        vol.Required(
            CONF_SCENARIOS, default=values.get(CONF_SCENARIOS, DEFAULT_SCENARIOS)
        ): SelectSelector(
            SelectSelectorConfig(
                options=SCENARIO_OPTIONS,
                multiple=True,
                mode=SelectSelectorMode.LIST,
                translation_key="scenario",
            )
        ),
        vol.Required(
            CONF_HISTORY_DAYS, default=values.get(CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS)
        ): NumberSelector(
            NumberSelectorConfig(
                min=0,
                max=MAX_HISTORY_DAYS,
                step=1,
                mode=NumberSelectorMode.SLIDER,
                unit_of_measurement="d",
            )
        ),
        vol.Required(
            CONF_BORDER_MODE, default=values.get(CONF_BORDER_MODE, DEFAULT_BORDER_MODE)
        ): SelectSelector(
            SelectSelectorConfig(options=BORDER_MODES, translation_key="border_mode")
        ),
        vol.Required(
            CONF_AVAILABILITY, default=values.get(CONF_AVAILABILITY, DEFAULT_AVAILABILITY)
        ): NumberSelector(
            NumberSelectorConfig(
                min=50, max=100, step=1, mode=NumberSelectorMode.SLIDER, unit_of_measurement="%"
            )
        ),
        vol.Required(CONF_SOURCE, default=values.get(CONF_SOURCE, DEFAULT_SOURCE)): SelectSelector(
            SelectSelectorConfig(options=SOURCES, translation_key="data_source")
        ),
        vol.Optional(
            CONF_ENTSOE_TOKEN,
            description={"suggested_value": values.get(CONF_ENTSOE_TOKEN, "")},
        ): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
    }


def _validate(user_input: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    if not user_input.get(CONF_ZONES):
        errors[CONF_ZONES] = "no_zones"
    if not user_input.get(CONF_SCENARIOS):
        errors[CONF_SCENARIOS] = "no_scenarios"
    return errors


async def _validate_source(hass: HomeAssistant, user_input: dict[str, Any]) -> dict[str, str]:
    """With ENTSO-E selected, a token is required and is checked with one request."""
    if user_input.get(CONF_SOURCE) != SOURCE_ENTSOE:
        return {}
    token = (user_input.get(CONF_ENTSOE_TOKEN) or "").strip()
    if not token:
        return {CONF_ENTSOE_TOKEN: "token_required"}
    source = EntsoeSource(DataClient(async_get_clientsession(hass), USER_AGENT), token)
    try:
        await source.check_token(dt_util.utcnow().astimezone(CET).date())
    except AccessDenied:
        return {CONF_ENTSOE_TOKEN: "invalid_token"}
    except ApiError:
        return {"base": "cannot_connect"}
    return {}


def _clean(user_input: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in user_input.items() if k != CONF_ACCEPT}
    if out.get(CONF_SOURCE) != SOURCE_ENTSOE:
        out.pop(CONF_ENTSOE_TOKEN, None)
    elif CONF_ENTSOE_TOKEN in out:
        out[CONF_ENTSOE_TOKEN] = out[CONF_ENTSOE_TOKEN].strip()
    out[CONF_ZONES] = [z.upper() for z in out[CONF_ZONES]]
    out[CONF_HISTORY_DAYS] = int(out[CONF_HISTORY_DAYS])
    out[CONF_AVAILABILITY] = int(out[CONF_AVAILABILITY])
    return out


class WhatIfConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up the integration. The user must acknowledge the terms first."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate(user_input)
            if not user_input.get(CONF_ACCEPT):
                errors[CONF_ACCEPT] = "must_accept"
            if not errors:
                errors = await _validate_source(self.hass, user_input)
            if not errors:
                return self.async_create_entry(title=NAME, data={}, options=_clean(user_input))
        schema = _settings_schema(user_input or {})
        schema[vol.Required(CONF_ACCEPT, default=False)] = BooleanSelector()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(schema),
            errors=errors,
            description_placeholders={"disclaimer_url": DISCLAIMER_URL},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return WhatIfOptionsFlow()


class WhatIfOptionsFlow(OptionsFlow):
    """Change zones, scenarios, history length and model settings."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate(user_input)
            if not errors:
                errors = await _validate_source(self.hass, user_input)
            if not errors:
                return self.async_create_entry(data=_clean(user_input))
        values = {**self.config_entry.options, **(user_input or {})}
        return self.async_show_form(
            step_id="init", data_schema=vol.Schema(_settings_schema(values)), errors=errors
        )
