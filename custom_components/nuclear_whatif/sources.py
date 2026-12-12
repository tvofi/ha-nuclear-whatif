"""Day-ahead data sources that live inside Home Assistant.

``HaNordPoolPrices`` wraps the engine's ``DataClient``. When the user has set up Home
Assistant's built-in Nord Pool integration, day-ahead prices are read through its
``nordpool.get_prices_for_date`` action instead of a separate request from this integration.
That action answers from the built-in integration's own data when it already holds the day
(today/tomorrow for the areas it is set up with) and otherwise makes the request itself, so
Home Assistant asks Nord Pool once instead of twice. Without that integration the wrapped
client is used directly.
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .engine.api import AccessDenied, ApiError

_LOGGER = logging.getLogger(__name__)

NORDPOOL_DOMAIN = "nordpool"
NORDPOOL_SERVICE = "get_prices_for_date"


class HaNordPoolPrices:
    """Delegates everything to `client`, but asks HA's Nord Pool integration for prices."""

    def __init__(self, hass: HomeAssistant, client: Any) -> None:
        self._hass = hass
        self._client = client
        self.prices_via_core = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)

    def _entry_id(self) -> str | None:
        if not self._hass.services.has_service(NORDPOOL_DOMAIN, NORDPOOL_SERVICE):
            return None
        for entry in self._hass.config_entries.async_entries(NORDPOOL_DOMAIN):
            if entry.state is ConfigEntryState.LOADED:
                return entry.entry_id
        return None

    async def nordpool_prices(self, day: dt.date, areas: tuple[str, ...]) -> Any | None:
        entry_id = self._entry_id()
        if entry_id is None:
            return await self._client.nordpool_prices(day, areas)
        try:
            response = await self._hass.services.async_call(
                NORDPOOL_DOMAIN,
                NORDPOOL_SERVICE,
                {
                    "config_entry": entry_id,
                    "date": day.isoformat(),
                    "areas": list(areas),
                    "currency": "EUR",
                },
                blocking=True,
                return_response=True,
            )
        except ServiceValidationError as err:
            if getattr(err, "translation_key", None) == "authentication_error":
                raise AccessDenied(f"Nord Pool integration: {err}") from err
            raise ApiError(f"Nord Pool integration: {err}") from err
        except HomeAssistantError as err:
            raise ApiError(f"Nord Pool integration: {err}") from err
        self.prices_via_core += 1
        return to_nordpool_payload(response or {})


def to_nordpool_payload(response: dict[str, Any]) -> dict[str, Any] | None:
    """{area: [{start, end, price}]} -> the data portal's DayAheadPrices shape."""
    entries: dict[str, dict[str, Any]] = {}
    for area, rows in response.items():
        for row in rows or []:
            e = entries.setdefault(
                row["start"], {"deliveryStart": row["start"], "entryPerArea": {}}
            )
            e["entryPerArea"][area] = row["price"]
    if not entries:
        return None
    return {"multiAreaEntries": [entries[k] for k in sorted(entries)]}
