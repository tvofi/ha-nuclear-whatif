"""Setup, worker, sensors, statistics and diagnostics on synthetic data."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.nuclear_whatif.const import (
    CONF_AVAILABILITY,
    CONF_BORDER_MODE,
    CONF_HISTORY_DAYS,
    CONF_SCENARIOS,
    CONF_ZONES,
    DOMAIN,
)
from custom_components.nuclear_whatif.diagnostics import async_get_config_entry_diagnostics
from custom_components.nuclear_whatif.engine.api import ApiError
from custom_components.nuclear_whatif.websocket import build_map_data

OPTIONS = {
    CONF_ZONES: ["SE3", "SE4"],
    CONF_SCENARIOS: ["s1", "s3"],
    CONF_HISTORY_DAYS: 1,
    CONF_BORDER_MODE: "today",
    CONF_AVAILABILITY: 90,
}


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, options=OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_full_cycle(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, no_worker, fake_client
) -> None:
    freezer.move_to("2026-12-12T09:07:00+00:00")
    hass.config.components.add("recorder")
    entry = await _setup(hass)
    assert entry.state is ConfigEntryState.LOADED
    coord = entry.runtime_data

    status = hass.states.get("sensor.nuclear_what_if_prices_model_status")
    assert status is not None and status.state == "starting"
    price = "sensor.nuclear_what_if_prices_se3_s1_price"
    assert hass.states.get(price).state == "unavailable"

    with (
        patch(
            "homeassistant.components.recorder.statistics.async_add_external_statistics"
        ) as add_stats,
        patch("homeassistant.components.recorder.statistics.async_import_statistics"),
    ):
        assert await coord._step() is True  # today computed, one history day pending
        assert await coord._step() is False  # history done
    assert coord.status == "ready"
    assert add_stats.called
    meta = add_stats.call_args_list[0].args[1]
    assert meta["source"] == DOMAIN and meta["statistic_id"].startswith(f"{DOMAIN}:")
    assert "mean_type" in meta
    assert "unit_class" in meta
    # only hours that have started are imported (09:07 UTC -> hours 23:00..09:00 UTC)
    today_calls = [
        c for c in add_stats.call_args_list if c.args[1]["statistic_id"] == f"{DOMAIN}:se3_s1"
    ]
    assert all(s["start"].timestamp() <= 1797066420 for c in today_calls for s in c.args[2])

    # later in the day, the next cycle adds the new hours
    freezer.move_to("2026-12-12T20:30:00+00:00")
    with (
        patch(
            "homeassistant.components.recorder.statistics.async_add_external_statistics"
        ) as add_later,
        patch("homeassistant.components.recorder.statistics.async_import_statistics"),
    ):
        coord.history_days = 1
        assert await coord._step() is False
    starts = [
        s["start"].hour
        for c in add_later.call_args_list
        if c.args[1]["statistic_id"] == f"{DOMAIN}:se3_s1"
        for s in c.args[2]
    ]
    assert 20 in starts

    coord.async_update_listeners()
    await hass.async_block_till_done()
    state = hass.states.get(price)
    assert state.state not in ("unavailable", "unknown")
    assert state.attributes["unit_of_measurement"] == "EUR/MWh"
    assert len(state.attributes["today"]) == 96
    assert state.attributes["hypothetical"] is True
    assert state.attributes["change_vs_actual_today"] < 0
    actual = hass.states.get("sensor.nuclear_what_if_prices_se3_actual_price")
    assert actual.attributes["hypothetical"] is False
    assert float(state.state) <= float(actual.state) + 0.6
    assert coord.history_available() == 1

    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["status"] == "ready"
    assert "prices" not in str(diag["days"])  # no price data in diagnostics

    # results persist across a reload without new requests for finished days
    made = fake_client.requests_made
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    coord = entry.runtime_data
    with (
        patch("homeassistant.components.recorder.statistics.async_add_external_statistics"),
        patch("homeassistant.components.recorder.statistics.async_import_statistics"),
    ):
        assert await coord._step() is False
    assert fake_client.requests_made == made

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    await hass.config_entries.async_remove(entry.entry_id)


async def test_tomorrow_and_errors(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, no_worker, fake_client
) -> None:
    freezer.move_to("2026-12-12T13:30:00+00:00")  # after the auction publication
    entry = await _setup(hass)
    coord = entry.runtime_data
    coord.history_days = 0
    assert await coord._step() is False
    assert "2026-12-13" in coord.results
    state = hass.states.get("sensor.nuclear_what_if_prices_se4_s3_price")
    coord.async_update_listeners()
    await hass.async_block_till_done()
    state = hass.states.get("sensor.nuclear_what_if_prices_se4_s3_price")
    assert len(state.attributes["tomorrow"]) == 96

    with patch.object(type(fake_client), "nordpool_prices", side_effect=ApiError("boom")):
        coord.results.clear()
        coord.cache["np_prices"].clear()
        with pytest.raises(ApiError, match="boom"):
            await coord._step()


async def test_energy_charts_outage(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, no_worker, fake_client
) -> None:
    """With stored history an outage gives provisional results, replaced when it is over."""
    freezer.move_to("2026-12-12T09:07:00+00:00")
    entry = MockConfigEntry(
        domain=DOMAIN, options={**OPTIONS, CONF_SCENARIOS: ["s1", "s2_full"], CONF_HISTORY_DAYS: 0}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coord = entry.runtime_data

    def down():
        names = ("ec_public_power", "ec_price", "ec_forecast_de")
        err = ApiError("HTTP 503")
        return patch.multiple(type(fake_client), **{n: AsyncMock(side_effect=err) for n in names})

    # nothing stored: the error is still reported
    with down(), pytest.raises(ApiError, match="503"):
        await coord._step()

    assert await coord._step() is False
    assert coord.outage is None
    assert set(coord.results["2026-12-12"]["prices"]) == {"actual", "s1", "s2_full"}

    freezer.move_to("2026-12-13T09:07:00+00:00")
    with down():
        assert await coord._step() is False
        first = coord.results["2026-12-13"]
        assert await coord._step() is False
    assert coord.results["2026-12-13"] is first  # not calculated again while it is down
    assert coord.status == "ready"
    assert "provisional" in coord.status_detail
    assert "503" in coord.outage
    assert first["provisional"] is True
    assert set(first["prices"]) == {"actual", "s1"}
    data = build_map_data(coord, None)
    assert data["available"] is True
    assert [s["key"] for s in data["series"]] == ["actual", "s1"]
    coord.async_update_listeners()
    await hass.async_block_till_done()
    price = "sensor.nuclear_what_if_prices_se3_"
    assert hass.states.get(price + "s1_price").state not in ("unavailable", "unknown")

    # the service is back
    assert await coord._step() is False
    assert coord.outage is None
    assert coord.status_detail == ""
    assert "provisional" not in coord.results["2026-12-13"]
    assert set(coord.results["2026-12-13"]["prices"]) == {"actual", "s1", "s2_full"}


async def test_provisional_past_day_is_recalculated(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, no_worker, fake_client
) -> None:
    freezer.move_to("2026-12-12T09:07:00+00:00")
    entry = await _setup(hass)
    coord = entry.runtime_data
    while await coord._step():
        pass
    coord.results["2026-12-12"]["provisional"] = True
    freezer.move_to("2026-12-13T09:07:00+00:00")
    while await coord._step():
        pass
    past = coord.results["2026-12-12"]
    assert "provisional" not in past
    assert past["resolution"] == 900
    assert coord.status == "ready"


async def test_worker_survives_errors(hass: HomeAssistant, fake_client) -> None:
    """The real worker loop catches errors and reports them in the status sensor."""
    entry = MockConfigEntry(domain=DOMAIN, options=OPTIONS)
    entry.add_to_hass(hass)
    with (
        patch(
            "custom_components.nuclear_whatif.coordinator.WhatIfCoordinator._step",
            side_effect=ApiError("provider down"),
        ),
        patch("custom_components.nuclear_whatif.coordinator.UPDATE_INTERVAL_S", 3600),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        coord = entry.runtime_data
        for _ in range(5):
            await hass.async_block_till_done()
        assert coord.status == "error"
        assert "provider down" in coord.last_error
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_backfill_fills_sensor_history_before_creation(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, no_worker, fake_client
) -> None:
    import datetime as dt

    freezer.move_to("2026-12-12T09:07:00+00:00")
    hass.config.components.add("recorder")
    entry = await _setup(hass)
    coord = entry.runtime_data
    price = "sensor.nuclear_what_if_prices_se3_s1_price"
    cutoff = dt.datetime(2026, 12, 12, 9, 0, tzinfo=dt.UTC)

    with (
        patch("homeassistant.components.recorder.statistics.async_add_external_statistics"),
        patch("homeassistant.components.recorder.statistics.async_import_statistics") as imp,
    ):
        assert await coord._step() is True  # today
        assert await coord._step() is False  # yesterday, from history
    calls = {c.args[1]["statistic_id"]: c.args for c in imp.call_args_list}
    assert price in calls
    assert "sensor.nuclear_what_if_prices_se4_actual_price" in calls
    meta = calls[price][1]
    assert meta["source"] == "recorder"
    assert meta["unit_of_measurement"] == "EUR/MWh"
    starts = [
        s["start"]
        for c in imp.call_args_list
        if c.args[1]["statistic_id"] == price
        for s in c.args[2]
    ]
    # yesterday in full, and today's hours before the sensor was created, never later ones
    assert min(starts) <= dt.datetime(2026, 12, 11, 0, 0, tzinfo=dt.UTC)
    assert max(starts) < cutoff
    assert all(s < cutoff for s in starts)

    # without a known creation time nothing is written to the sensor's own statistics
    imp.reset_mock()
    with (
        patch("homeassistant.components.recorder.statistics.async_add_external_statistics"),
        patch("homeassistant.components.recorder.statistics.async_import_statistics") as imp,
        patch(
            "custom_components.nuclear_whatif.statistics.sensor_backfill_cutoff",
            return_value=None,
        ),
    ):
        await coord._import_all_statistics()
    imp.assert_not_called()
