"""Nuclear What-If Prices: counterfactual day-ahead prices for Nordic/Baltic bidding zones.

The integration computes *hypothetical* prices. See DISCLAIMER.md in the repository.
"""

from __future__ import annotations

import logging
import pathlib

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_COMPONENT_LOADED, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.setup import ATTR_COMPONENT

from . import websocket
from .const import CARD_FILE, DATA_CARD_URL, DOMAIN, FRONTEND_URL
from .coordinator import WhatIfCoordinator

_LOGGER = logging.getLogger(__name__)
PLATFORMS: list[Platform] = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type WhatIfConfigEntry = ConfigEntry[WhatIfCoordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the websocket API and serve the map card."""
    websocket.async_register(hass)
    if _frontend_ready(hass):
        await _async_register_card(hass)
    else:
        # The frontend is normally set up first (after_dependencies). If it is not yet,
        # register the card as soon as it is, so the card never goes missing.
        @callback
        def _component_loaded(event: Event) -> None:
            if event.data.get(ATTR_COMPONENT) == "frontend" and _frontend_ready(hass):
                unsub()
                hass.async_create_task(_async_register_card(hass), eager_start=True)

        unsub = hass.bus.async_listen(EVENT_COMPONENT_LOADED, _component_loaded)
    return True


def _frontend_ready(hass: HomeAssistant) -> bool:
    return "frontend" in hass.config.components and hasattr(hass, "http")


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve the bundled map card and load it on every dashboard.

    The URL contains the version, so browsers fetch the new card after an update.
    Skipped on installations without a frontend (e.g. headless or tests).
    """
    if hass.data.get(DATA_CARD_URL) or not _frontend_ready(hass):
        return
    from homeassistant.components.frontend import add_extra_js_url
    from homeassistant.components.http import StaticPathConfig

    path = pathlib.Path(__file__).parent / "frontend"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(FRONTEND_URL, str(path), cache_headers=True)]
    )
    url = f"{FRONTEND_URL}/{CARD_FILE}"
    add_extra_js_url(hass, url)
    hass.data[DATA_CARD_URL] = url
    _LOGGER.info("Map card (custom:nuclear-whatif-map-card) loaded from %s", url)


async def async_setup_entry(hass: HomeAssistant, entry: WhatIfConfigEntry) -> bool:
    """Set up the integration from a config entry."""
    coordinator = WhatIfCoordinator(hass, entry)
    await coordinator.async_load()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    coordinator.start()
    return True


async def _async_reload(hass: HomeAssistant, entry: WhatIfConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: WhatIfConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_shutdown()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: WhatIfConfigEntry) -> None:
    """Delete the locally stored cache and results when the integration is removed."""
    from homeassistant.helpers.storage import Store

    from .const import DOMAIN

    for suffix in ("results", "cache"):
        await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.{suffix}").async_remove()
