"""The map card's websocket API and frontend registration."""

from __future__ import annotations

from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EVENT_COMPONENT_LOADED
from homeassistant.core import HomeAssistant
from homeassistant.setup import ATTR_COMPONENT, async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from custom_components.nuclear_whatif import _async_register_card
from custom_components.nuclear_whatif.const import (
    CARD_FILE,
    CONF_AVAILABILITY,
    CONF_BORDER_MODE,
    CONF_HISTORY_DAYS,
    CONF_SCENARIOS,
    CONF_ZONES,
    DATA_CARD_URL,
    DOMAIN,
    FRONTEND_URL,
    VERSION,
)
from custom_components.nuclear_whatif.engine import const as EC

OPTIONS = {
    CONF_ZONES: ["SE3"],
    CONF_SCENARIOS: ["s1", "s2"],
    CONF_HISTORY_DAYS: 0,
    CONF_BORDER_MODE: "today",
    CONF_AVAILABILITY: 90,
}


async def test_map_data(
    hass: HomeAssistant, hass_ws_client, freezer: FrozenDateTimeFactory, no_worker, fake_client
) -> None:
    # Authenticate first: the test token is issued at the real time, and a token from
    # "the future" would be rejected once the clock is moved back.
    client = await hass_ws_client(hass)
    freezer.move_to("2026-12-12T09:07:00+00:00")
    entry = MockConfigEntry(domain=DOMAIN, options=OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await client.send_json_auto_id({"type": f"{DOMAIN}/map_data"})
    msg = await client.receive_json()
    assert msg["success"]
    res = msg["result"]
    assert res["available"] is False
    assert res["day"] == res["today"] == "2026-12-12"
    assert [s["key"] for s in res["series"]] == ["actual", "s1", "s2"]
    assert res["series"][0]["hypothetical"] is False
    assert res["series"][1]["description"] == EC.SCENARIOS["s1"]

    with patch("homeassistant.components.recorder.statistics.async_add_external_statistics"):
        assert await entry.runtime_data._step() is False

    await client.send_json_auto_id({"type": f"{DOMAIN}/map_data"})
    res = (await client.receive_json())["result"]
    assert res["available"] is True
    assert res["days"] == ["2026-12-12"]
    assert len(res["ts"]) == 96
    assert res["zones"] == list(EC.REPORT_ZONES)
    assert len(res["borders"]) == len(EC.BORDER_LIST)
    assert set(res["prices"]) == set(res["flows"]) == {"actual", "s1", "s2"}
    assert len(res["flows"]["s2"][0]) == len(res["borders"])
    assert all(isinstance(v, int) for v in res["flows"]["s1"][0])

    # an unknown day answers "not available" rather than failing
    await client.send_json_auto_id({"type": f"{DOMAIN}/map_data", "day": "2026-01-01"})
    res = (await client.receive_json())["result"]
    assert res["available"] is False
    assert res["day"] == "2026-01-01"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await client.send_json_auto_id({"type": f"{DOMAIN}/map_data"})
    msg = await client.receive_json()
    assert not msg["success"]
    assert msg["error"]["code"] == "not_loaded"


async def test_card_is_served_when_frontend_is_loaded(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "http", {})
    with patch("homeassistant.components.frontend.add_extra_js_url") as add_url:
        await _async_register_card(hass)  # frontend not loaded: nothing registered
        add_url.assert_not_called()
        hass.config.components.add("frontend")
        await _async_register_card(hass)
        await _async_register_card(hass)  # registered once only
    add_url.assert_called_once_with(hass, f"{FRONTEND_URL}/{CARD_FILE}")
    assert hass.data[DATA_CARD_URL] == f"{FRONTEND_URL}/{CARD_FILE}"
    assert FRONTEND_URL.endswith(f"/{VERSION}")


async def test_card_waits_for_a_late_frontend(hass: HomeAssistant) -> None:
    """If the frontend is set up after the integration, the card is registered then."""
    assert await async_setup_component(hass, "http", {})
    with patch("homeassistant.components.frontend.add_extra_js_url") as add_url:
        assert await async_setup_component(hass, DOMAIN, {})
        add_url.assert_not_called()
        hass.config.components.add("frontend")
        hass.bus.async_fire(EVENT_COMPONENT_LOADED, {ATTR_COMPONENT: "frontend"})
        await hass.async_block_till_done()
    add_url.assert_called_once_with(hass, f"{FRONTEND_URL}/{CARD_FILE}")
