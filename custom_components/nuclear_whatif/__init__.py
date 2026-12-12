"""Nuclear What-If Prices: counterfactual day-ahead prices for Nordic/Baltic bidding zones.

The integration computes *hypothetical* prices. See DISCLAIMER.md in the repository.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import WhatIfCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR]

type WhatIfConfigEntry = ConfigEntry[WhatIfCoordinator]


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
