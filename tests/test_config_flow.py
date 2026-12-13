"""Config and options flow tests."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from custom_components.nuclear_whatif.const import (
    CONF_ACCEPT,
    CONF_AVAILABILITY,
    CONF_BORDER_MODE,
    CONF_HISTORY_DAYS,
    CONF_SCENARIOS,
    CONF_ZONES,
    DOMAIN,
)

USER_INPUT = {
    CONF_ZONES: ["SE3"],
    CONF_SCENARIOS: ["s1", "s3"],
    CONF_HISTORY_DAYS: 7.0,
    CONF_BORDER_MODE: "today",
    CONF_AVAILABILITY: 90.0,
}
# The form offers lowercase zone values; options store the area codes.
FORM_INPUT = {**USER_INPUT, CONF_ZONES: ["se3"]}


async def test_user_flow_requires_acceptance(hass: HomeAssistant, no_worker, fake_client) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**FORM_INPUT, CONF_ACCEPT: False}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_ACCEPT: "must_accept"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, CONF_ZONES: [], CONF_ACCEPT: True}
    )
    assert result["errors"] == {CONF_ZONES: "no_zones"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**FORM_INPUT, CONF_ACCEPT: True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"][CONF_HISTORY_DAYS] == 7
    assert CONF_ACCEPT not in result["options"]
    assert result["options"][CONF_ZONES] == ["SE3"]
    await hass.async_block_till_done()


async def test_single_instance(hass: HomeAssistant) -> None:
    MockConfigEntry(domain=DOMAIN, options=USER_INPUT).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_options_flow(hass: HomeAssistant, no_worker, fake_client) -> None:
    entry = MockConfigEntry(domain=DOMAIN, options={**USER_INPUT, CONF_HISTORY_DAYS: 7})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**FORM_INPUT, CONF_SCENARIOS: []}
    )
    assert result["errors"] == {CONF_SCENARIOS: "no_scenarios"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**FORM_INPUT, CONF_BORDER_MODE: "ntc"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options[CONF_BORDER_MODE] == "ntc"
    assert entry.options[CONF_ZONES] == ["SE3"]
