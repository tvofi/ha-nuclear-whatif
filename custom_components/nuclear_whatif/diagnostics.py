"""Diagnostics. Contains settings and model metadata only, never provider data."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import WhatIfConfigEntry
from .const import CONF_ENTSOE_TOKEN, DATA_CARD_URL, VERSION


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: WhatIfConfigEntry
) -> dict[str, Any]:
    c = entry.runtime_data
    days = {
        k: {
            "resolution": v.get("resolution"),
            "skipped": v.get("skipped"),
            "calibration_error_max": max((v.get("calibration_error") or {0: None}).values()),
            "curves": v.get("curves"),
            "notes": v.get("notes"),
            "computed_at": v.get("computed_at"),
        }
        for k, v in sorted(c.results.items())
    }
    return {
        "version": VERSION,
        "map_card_url": hass.data.get(DATA_CARD_URL),
        "options": async_redact_data(dict(entry.options), {CONF_ENTSOE_TOKEN}),
        "day_ahead_source": c.source_name,
        "prices_via_home_assistant_nord_pool": getattr(c.client, "prices_via_core", 0),
        "status": c.status,
        "status_detail": c.status_detail,
        "last_error": c.last_error,
        "requests_made_since_start": c.client.requests_made,
        "cached_days": {k: len(v) for k, v in c.cache.items() if isinstance(v, dict)},
        "days": days,
    }
