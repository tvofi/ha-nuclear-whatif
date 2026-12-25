"""Websocket API used by the bundled map card.

`nuclear_whatif/map_data` returns, for one delivery day, the price of every reported zone
and the flow on every border for the actual market and each calculated scenario.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util
import voluptuous as vol

from .const import ACTUAL, DOMAIN, SERIES_LABEL
from .engine import const as EC
from .engine.cache import CET

ACTUAL_DESCRIPTION = "Actual day-ahead prices and flows (model input)"


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register the websocket commands (once per Home Assistant run)."""
    websocket_api.async_register_command(hass, ws_map_data)


def _coordinator(hass: HomeAssistant):
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data
    return None


def build_map_data(coordinator, day: str | None) -> dict[str, Any]:
    """The card's payload for `day` (default: today in CET)."""
    today = dt_util.utcnow().astimezone(CET).date().isoformat()
    days = sorted(k for k, v in coordinator.results.items() if "prices" in v)
    day = day or today
    series = [ACTUAL, *coordinator.scenarios]
    out: dict[str, Any] = {
        "day": day,
        "today": today,
        "days": days,
        "status": coordinator.status,
        "status_detail": coordinator.status_detail,
        "series": [
            {
                "key": s,
                "label": SERIES_LABEL[s],
                "description": EC.SCENARIOS.get(s, ACTUAL_DESCRIPTION),
                "hypothetical": s != ACTUAL,
            }
            for s in series
        ],
        "configured_zones": coordinator.zones,
        "border_mode": coordinator.model_options.border_mode,
        "availability": coordinator.model_options.availability,
    }
    result = coordinator.results.get(day)
    if not result or "prices" not in result:
        out["available"] = False
        return out
    # a provisional day (data provider down) may lack some scenarios
    out["series"] = [s for s in out["series"] if s["key"] in result["prices"]]
    out |= {
        "available": True,
        "resolution": result["resolution"],
        "ts": result["ts"],
        "zones": result["zones"],
        "prices": {s: result["prices"][s] for s in series if s in result["prices"]},
        "borders": result.get("borders", []),
        "flows": {s: result["flows"][s] for s in series if s in result.get("flows", {})},
        "calibration_error": result.get("calibration_error", {}),
        "computed_at": result.get("computed_at"),
    }
    return out


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/map_data", vol.Optional("day"): str}
)
@callback
def ws_map_data(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return prices and flows for the map card."""
    coordinator = _coordinator(hass)
    if coordinator is None:
        connection.send_error(msg["id"], "not_loaded", "Nuclear What-If Prices is not set up")
        return
    connection.send_result(msg["id"], build_map_data(coordinator, msg.get("day")))
