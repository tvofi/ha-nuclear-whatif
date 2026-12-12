"""HTTP client behaviour: pacing, 429 handling, empty answers, errors. No real network."""

from __future__ import annotations

import datetime as dt
from unittest.mock import patch

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import pytest
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.nuclear_whatif.engine import api
from custom_components.nuclear_whatif.engine.api import ApiError, DataClient

DAY = dt.date(2026, 12, 12)


def _client(hass: HomeAssistant) -> DataClient:
    return DataClient(
        async_get_clientsession(hass), "test-agent", nordpool_interval=0, energy_charts_interval=0
    )


@pytest.fixture(autouse=True)
def fast_sleep():
    waits: list[float] = []

    async def _sleep(s):
        waits.append(s)

    with patch.object(api.asyncio, "sleep", _sleep):
        yield waits


async def test_json_and_user_agent(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(f"{api.NORDPOOL_API}/DayAheadPrices", json={"multiAreaEntries": []})
    c = _client(hass)
    assert await c.nordpool_prices(DAY, ("SE3",)) == {"multiAreaEntries": []}
    assert c.requests_made == 1
    _, url, _, headers = aioclient_mock.mock_calls[0]
    assert url.query["deliveryArea"] == "SE3"
    assert headers["User-Agent"] == "test-agent"


async def test_empty_answers(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{api.NORDPOOL_API}/DayAheadFlow", status=204)
    aioclient_mock.get(f"{api.ENERGY_CHARTS_API}/public_power", text="no content available")
    aioclient_mock.get(f"{api.ENERGY_CHARTS_API}/price", status=404)
    c = _client(hass)
    assert await c.nordpool_flow(DAY, "SE3") is None
    assert await c.ec_public_power("dk", DAY, DAY) is None
    assert await c.ec_price("CZ", DAY, DAY) is None


async def test_rate_limit_then_give_up(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(
        f"{api.ENERGY_CHARTS_API}/installed_power", status=429, headers={"Retry-After": "1"}
    )
    with pytest.raises(ApiError, match="rate limited"):
        await _client(hass).ec_installed_de()
    assert aioclient_mock.call_count == 5


async def test_server_errors_raise(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(f"{api.ENERGY_CHARTS_API}/public_power_forecast", status=503)
    with pytest.raises(ApiError):
        await _client(hass).ec_forecast_de("solar", DAY)


async def test_connection_errors_raise(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(f"{api.NORDPOOL_API}/DayAheadPrices", exc=aiohttp.ClientError("down"))
    with pytest.raises(ApiError, match="down"):
        await _client(hass).nordpool_prices(DAY, ("SE3",))


async def test_invalid_json(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{api.ENERGY_CHARTS_API}/price", text="{not json")
    with pytest.raises(ApiError, match="invalid JSON"):
        await _client(hass).ec_price("SK", DAY, DAY)


async def test_pacer_spaces_requests(fast_sleep) -> None:
    pacer = api._Pacer(31.0)
    for _ in range(3):
        async with pacer:
            pass
    assert len(fast_sleep) == 2
    assert all(30 < w <= 31 for w in fast_sleep)


async def test_access_denied_is_not_retried(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, fast_sleep
) -> None:
    aioclient_mock.get(f"{api.NORDPOOL_API}/DayAheadPrices", status=401)
    c = _client(hass)
    with pytest.raises(api.AccessDenied):
        await c.nordpool_prices(DAY, ("SE3",))
    assert c.requests_made == 1
    assert fast_sleep == []


def test_nordpool_pacing_is_conservative() -> None:
    assert api.NORDPOOL_MIN_INTERVAL >= 5
    assert api.ENERGY_CHARTS_MIN_INTERVAL >= 30
