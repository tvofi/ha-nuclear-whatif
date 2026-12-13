"""ENTSO-E source and Home Assistant Nord Pool adapter, on synthetic data only."""

from __future__ import annotations

import asyncio
import datetime as dt
from unittest.mock import AsyncMock, patch

from defusedxml import DefusedXmlException
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.nuclear_whatif.const import (
    CONF_ACCEPT,
    CONF_AVAILABILITY,
    CONF_BORDER_MODE,
    CONF_ENTSOE_TOKEN,
    CONF_HISTORY_DAYS,
    CONF_SCENARIOS,
    CONF_SOURCE,
    CONF_ZONES,
    DOMAIN,
)
from custom_components.nuclear_whatif.engine import api, cache as K, model, service
from custom_components.nuclear_whatif.engine.api import AccessDenied, ApiError, DataClient
from custom_components.nuclear_whatif.engine.entsoe import (
    ENTSOE_API,
    EntsoeSource,
    parse_series,
)
from custom_components.nuclear_whatif.sources import HaNordPoolPrices

from .synthetic import _ACK, FakeClient, FakeEntsoeClient, _publication, nordpool_prices

DAY = dt.date(2026, 12, 12)
T0 = int(dt.datetime(2026, 12, 11, 23, tzinfo=dt.UTC).timestamp())


# ------------------------------------------------------------------ parser
def test_parse_hourly_and_a03_gaps() -> None:
    xml = _publication(T0, T0 + 4 * 3600, [10.0, 20.0, 30.0, 40.0], "price.amount", 3600)
    xml = xml.replace("<Point><position>3</position><price.amount>30.0</price.amount></Point>", "")
    out = parse_series(xml, "price.amount")
    assert len(out) == 16  # 4 hours on a 15-minute grid
    assert out[T0] == out[T0 + 2700] == 10.0
    assert out[T0 + 2 * 3600] == 20.0  # omitted position repeats the previous value
    assert out[T0 + 3 * 3600] == 40.0


def test_parse_acknowledgement_and_bad_xml() -> None:
    assert parse_series(_ACK, "quantity") == {}
    bomb = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'
    with pytest.raises(DefusedXmlException):  # entity declarations are refused
        parse_series(bomb, "quantity")


# ------------------------------------------------------------------ source vs Nord Pool
def test_entsoe_source_matches_nordpool_shape() -> None:
    np_cache = K.new_cache()
    asyncio.run(service.ensure_data(FakeClient(), np_cache, [DAY], today=DAY))
    client = FakeEntsoeClient()
    source = EntsoeSource(client, "token", interval=0)
    e_cache = K.new_cache()
    asyncio.run(service.ensure_data(client, e_cache, [DAY], today=DAY, source=source))

    key = DAY.isoformat()
    a, b = np_cache["np_prices"][key], e_cache["np_prices"][key]
    assert a["ts"] == b["ts"]
    for zone, vals in a["a"].items():
        assert vals == b["a"][zone], zone
    assert "SK" in b["a"] and "CEPS" in b["a"]  # ENTSO-E also has CZ and SK prices
    assert "CZ" not in e_cache["ec_price"]  # so Energy-Charts prices are not needed
    fa, fb = np_cache["np_flows"][key], e_cache["np_flows"][key]
    assert fa["ts"] == fb["ts"]
    for border, vals in fa["b"].items():
        assert vals == pytest.approx(fb["b"][border], abs=0.11), border

    # no two-month wall: a 90-day-old history day is fetched normally
    assert source.earliest(DAY) < DAY - dt.timedelta(days=90)
    inp = model.build_inputs(e_cache, key, 3600, earliest=source.earliest(DAY).isoformat())
    res = model.run(inp, model.Options(scenarios=("s1",)))
    assert max(res["calibration_error"].values()) < 1.0


# ------------------------------------------------------------------ HTTP details
@pytest.fixture
def fast_sleep():
    async def _sleep(_s):
        return None

    with patch.object(api.asyncio, "sleep", _sleep):
        yield


async def test_entsoe_http(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, fast_sleep
) -> None:
    raw = DataClient(async_get_clientsession(hass), "ua", 0, 0)
    source = EntsoeSource(raw, "secret-token", interval=0)
    aioclient_mock.get(ENTSOE_API, status=400, text=_ACK)
    assert await source.prices(DAY) is None  # "no matching data" -> nothing published
    _, url, _, _ = aioclient_mock.mock_calls[0]
    assert url.query["securityToken"] == "secret-token"
    aioclient_mock.clear_requests()
    aioclient_mock.get(ENTSOE_API, status=401)
    with pytest.raises(AccessDenied) as err:
        await source.check_token(DAY)
    assert "secret-token" not in str(err.value)


async def test_token_redacted_from_connection_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, fast_sleep
) -> None:
    import aiohttp

    raw = DataClient(async_get_clientsession(hass), "ua", 0, 0)
    aioclient_mock.get(ENTSOE_API, exc=aiohttp.ClientError("failed ?securityToken=s3cr3t"))
    with pytest.raises(ApiError) as err:
        await EntsoeSource(raw, "s3cr3t", interval=0).check_token(DAY)
    assert "s3cr3t" not in str(err.value)


# ------------------------------------------------------------------ HA Nord Pool adapter
async def test_prices_via_builtin_nord_pool(hass: HomeAssistant) -> None:
    inner = FakeClient()
    wrapped = HaNordPoolPrices(hass, inner)
    # without the built-in integration: the wrapped client is used
    assert await wrapped.nordpool_prices(DAY, ("SE3",))
    assert inner.requests_made == 1

    calls: list[dict] = []
    synthetic = nordpool_prices(DAY)["multiAreaEntries"]

    async def handler(call: ServiceCall):
        calls.append(dict(call.data))
        if call.data["date"] == "2000-01-01":
            raise ServiceValidationError(
                translation_domain="nordpool", translation_key="authentication_error"
            )
        return {
            area: [
                {
                    "start": e["deliveryStart"],
                    "end": e["deliveryEnd"],
                    "price": e["entryPerArea"][area],
                }
                for e in synthetic
            ]
            for area in call.data["areas"]
        }

    hass.services.async_register(
        "nordpool", "get_prices_for_date", handler, supports_response=SupportsResponse.ONLY
    )
    # registered action but no loaded Nord Pool entry: still the wrapped client
    assert await wrapped.nordpool_prices(DAY, ("SE3",))
    assert inner.requests_made == 2
    # a loaded entry of the built-in integration (its setup needs pynordpool, so fake it)
    entry = MockConfigEntry(domain="nordpool", entry_id="np_entry")
    with patch.object(hass.config_entries, "async_entries", return_value=[entry]):
        object.__setattr__(entry, "state", ConfigEntryState.LOADED)
        payload = await wrapped.nordpool_prices(DAY, ("SE3", "SE4"))
        with pytest.raises(AccessDenied):
            await wrapped.nordpool_prices(dt.date(2000, 1, 1), ("SE3",))
    assert inner.requests_made == 2  # not called again
    assert wrapped.prices_via_core == 1
    assert calls[0]["currency"] == "EUR" and calls[0]["config_entry"] == entry.entry_id
    cache = K.new_cache()
    assert K.ingest_np_prices(cache, DAY.isoformat(), payload)
    assert cache["np_prices"][DAY.isoformat()]["a"]["SE3"][0] == synthetic[0]["entryPerArea"]["SE3"]


# ------------------------------------------------------------------ config flow
USER_INPUT = {
    CONF_ZONES: ["se3"],
    CONF_SCENARIOS: ["s1"],
    CONF_HISTORY_DAYS: 7.0,
    CONF_BORDER_MODE: "today",
    CONF_AVAILABILITY: 90.0,
    CONF_ACCEPT: True,
}


async def test_config_flow_entsoe_token(hass: HomeAssistant, no_worker, fake_client) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, CONF_SOURCE: "entsoe"}
    )
    assert result["errors"] == {CONF_ENTSOE_TOKEN: "token_required"}

    check = "custom_components.nuclear_whatif.config_flow.EntsoeSource.check_token"
    with patch(check, AsyncMock(side_effect=AccessDenied("401"))):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**USER_INPUT, CONF_SOURCE: "entsoe", CONF_ENTSOE_TOKEN: "bad"}
        )
    assert result["errors"] == {CONF_ENTSOE_TOKEN: "invalid_token"}

    with patch(check, AsyncMock(side_effect=ApiError("down"))):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**USER_INPUT, CONF_SOURCE: "entsoe", CONF_ENTSOE_TOKEN: "x"}
        )
    assert result["errors"] == {"base": "cannot_connect"}

    with patch(check, AsyncMock(return_value=None)):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**USER_INPUT, CONF_SOURCE: "entsoe", CONF_ENTSOE_TOKEN: " good "}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"][CONF_ENTSOE_TOKEN] == "good"
    assert result["options"][CONF_ZONES] == ["SE3"]  # stored as the area code
    await hass.async_block_till_done()

    from custom_components.nuclear_whatif.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["options"][CONF_ENTSOE_TOKEN] == "**REDACTED**"
    assert diag["day_ahead_source"] == "entsoe"
