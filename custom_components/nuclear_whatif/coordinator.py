"""Coordinator: background worker that fetches data, runs the model and keeps history."""

from __future__ import annotations

import asyncio
import dataclasses
import datetime as dt
import logging
import random
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    ACTUAL,
    CONF_AVAILABILITY,
    CONF_BORDER_MODE,
    CONF_ENTSOE_TOKEN,
    CONF_HISTORY_DAYS,
    CONF_SCENARIOS,
    CONF_SOURCE,
    CONF_ZONES,
    DEFAULT_AVAILABILITY,
    DEFAULT_BORDER_MODE,
    DEFAULT_HISTORY_DAYS,
    DEFAULT_SCENARIOS,
    DEFAULT_SOURCE,
    DEFAULT_ZONES,
    DOMAIN,
    SOURCE_ENTSOE,
    TOMORROW_AFTER_HOUR_CET,
    UPDATE_INTERVAL_S,
    USER_AGENT,
)
from .engine import cache as K, const as C, model, service
from .engine.api import AccessDenied, ApiError, DataClient
from .engine.entsoe import EntsoeSource
from .sources import HaNordPoolPrices
from .statistics import async_import_day

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

_LOGGER = logging.getLogger(__name__)
STORAGE_VERSION = 1
ACCESS_DENIED_RETRY_S = 6 * 3600


class WhatIfCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Holds computed results per delivery day: {"YYYY-MM-DD": result}."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=None)
        opts = {**entry.data, **entry.options}
        self.zones: list[str] = list(opts.get(CONF_ZONES, DEFAULT_ZONES))
        self.scenarios: list[str] = list(opts.get(CONF_SCENARIOS, DEFAULT_SCENARIOS))
        self.history_days: int = int(opts.get(CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS))
        self.model_options = model.Options(
            scenarios=tuple(self.scenarios),
            availability=float(opts.get(CONF_AVAILABILITY, DEFAULT_AVAILABILITY)) / 100.0,
            border_mode=str(opts.get(CONF_BORDER_MODE, DEFAULT_BORDER_MODE)),
        )
        self.signature = (
            f"{','.join(sorted(self.scenarios))}|{self.model_options.border_mode}|"
            f"{self.model_options.availability:.3f}|{model.__name__}|v{model.RESULT_VERSION}"
        )
        self._results_store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.results"
        )
        self._cache_store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.cache"
        )
        self.cache: dict[str, Any] = K.new_cache()
        self.results: dict[str, Any] = {}
        self.status = "starting"
        self.status_detail = ""
        self.last_error: str | None = None
        self.outage: str | None = None  # Energy-Charts is down, results are provisional
        self.source_name = str(opts.get(CONF_SOURCE, DEFAULT_SOURCE))
        raw = DataClient(async_get_clientsession(hass), USER_AGENT)
        self.source: EntsoeSource | None = None
        if self.source_name == SOURCE_ENTSOE and opts.get(CONF_ENTSOE_TOKEN):
            self.source = EntsoeSource(raw, str(opts[CONF_ENTSOE_TOKEN]))
            self.client: Any = raw
        else:
            self.source_name = "nordpool"
            # prefer Home Assistant's built-in Nord Pool integration for prices, if set up
            self.client = HaNordPoolPrices(hass, raw)
        self._tick_unsub = None

    # ------------------------------------------------------------------ lifecycle
    async def async_load(self) -> None:
        stored = await self._results_store.async_load() or {}
        if stored.get("signature") == self.signature:
            self.results = stored.get("days", {})
        self.cache = await self._cache_store.async_load() or K.new_cache()
        for key, val in K.new_cache().items():
            self.cache.setdefault(key, val)
        if self.cache.get("day_ahead_source") != self.source_name:
            # days one source could not deliver may be available from the other
            for key in ("np_prices", "np_flows"):
                for d in [d for d, e in self.cache[key].items() if not e.get("ts")]:
                    del self.cache[key][d]
            self.cache["day_ahead_source"] = self.source_name
        self.async_set_updated_data(self.results)

    async def _async_update_data(self) -> dict[str, Any]:
        return self.results

    async def async_shutdown(self) -> None:
        if self._tick_unsub:
            self._tick_unsub()
            self._tick_unsub = None
        await super().async_shutdown()

    @callback
    def start(self) -> None:
        """Start the background worker and the 15-minute state tick."""
        self.config_entry.async_create_background_task(
            self.hass, self._worker(), f"{DOMAIN}_worker"
        )
        self._schedule_tick()

    @callback
    def _schedule_tick(self) -> None:
        now = dt_util.utcnow()
        nxt = (now + dt.timedelta(minutes=15)).replace(second=0, microsecond=0)
        nxt = nxt.replace(minute=nxt.minute // 15 * 15)
        self._tick_unsub = async_track_point_in_utc_time(self.hass, self._tick, nxt)

    async def _tick(self, _now: dt.datetime) -> None:
        self._schedule_tick()
        self.async_update_listeners()

    # ------------------------------------------------------------------ worker
    @property
    def _entry_id(self) -> str:
        return self.config_entry.entry_id

    def _today(self) -> dt.date:
        return dt_util.utcnow().astimezone(K.CET).date()

    async def _worker(self) -> None:
        if self.results:
            await self._import_all_statistics()
        while True:
            pause = UPDATE_INTERVAL_S + random.uniform(0, 120)  # spread installs apart
            try:
                more = await self._step()
                self.last_error = self.outage
            except AccessDenied as err:
                # The provider refuses current data: do not hammer it, try again much later.
                self.last_error = f"access refused by data provider: {err}"
                self.status = "error"
                _LOGGER.warning("Nuclear what-if: %s; next attempt in 6 hours", err)
                more, pause = False, ACCESS_DENIED_RETRY_S
            except (ApiError, model.ModelError) as err:
                self.last_error = str(err)
                self.status = "error"
                _LOGGER.warning("Nuclear what-if: %s", err)
                more = False
            except asyncio.CancelledError:
                raise
            except Exception as err:
                self.last_error = repr(err)
                self.status = "error"
                _LOGGER.exception("Nuclear what-if: unexpected error")
                more = False
            self.async_update_listeners()
            await asyncio.sleep(1 if more else pause)

    def _progress(self, message: str) -> None:
        self.status_detail = message
        self.async_update_listeners()

    async def _step(self) -> bool:
        """Do one unit of work. Returns True if more work is pending right away."""
        today = self._today()
        now_cet = dt_util.utcnow().astimezone(K.CET)
        de_full = any(s.endswith("_full") for s in self.scenarios)

        self.outage = None
        current = [today]
        if now_cet.hour >= TOMORROW_AFTER_HOUR_CET:
            current.append(today + dt.timedelta(days=1))
        for day in current:
            key = day.isoformat()
            old = self.results.get(key)
            if old and old["resolution"] < 3600 and not old.get("provisional"):
                continue
            self.status = "calculating"
            outage = await service.ensure_data(
                self.client,
                self.cache,
                [day],
                today=today,
                de_full=de_full,
                progress=self._progress,
                source=self.source,
                allow_outage=True,
            )
            self.outage = outage or self.outage
            await self._cache_store.async_save(self.cache)
            if key not in self.cache["np_prices"] or not self.cache["np_prices"][key]["ts"]:
                if day == today:
                    raise model.ModelError(f"no day-ahead prices published for {key}")
                continue  # tomorrow not published yet
            if outage and old and old.get("provisional"):
                continue  # still down, nothing new to calculate with
            await self._compute(day, 900, de_full, provisional=bool(outage))

        # Hours that have started since the last cycle (today, and the end of yesterday
        # just after midnight) are added to the long-term statistics. Idempotent.
        for day in (today - dt.timedelta(days=1), today):
            result = self.results.get(day.isoformat())
            if result and "prices" in result:
                await async_import_day(
                    self.hass, result, self.zones, [ACTUAL, *self.scenarios], self._entry_id
                )

        if self.outage:
            _LOGGER.info("Energy-Charts is unavailable, using stored data: %s", self.outage)
            self._prune(today)
            self.status = "ready"
            self.status_detail = (
                "provisional: Energy-Charts is unavailable, stored generation data used"
            )
            return False

        earliest = service.earliest_day(today, self.source)
        missing = [
            today - dt.timedelta(days=k)
            for k in range(1, self.history_days + 1)
            if self._needs_history(today - dt.timedelta(days=k))
            and today - dt.timedelta(days=k) >= earliest
        ]
        self._prune(today)
        if not missing:
            self.status, self.status_detail = "ready", ""
            return False
        self.status = "backfilling"
        # Prefetch the slow Energy-Charts history for every missing day in one pass
        await service.ensure_data(
            self.client,
            self.cache,
            missing,
            today=today,
            de_full=False,
            flow_days=[],
            progress=self._progress,
            source=self.source,
        )
        day = missing[0]
        await service.ensure_data(
            self.client,
            self.cache,
            [day],
            today=today,
            de_full=de_full,
            progress=self._progress,
            source=self.source,
        )
        await self._cache_store.async_save(self.cache)
        old = self.results.get(day.isoformat())
        try:
            await self._compute(day, old["resolution"] if old else 3600, de_full)
        except model.ModelError as err:
            _LOGGER.info("Skipping %s: %s", day, err)
            if old:  # keep the provisional result, but do not try again
                old.pop("provisional", None)
                return True
            self.results[day.isoformat()] = {
                "day": day.isoformat(),
                "resolution": 3600,
                "skipped": str(err),
            }
        return True

    def _needs_history(self, day: dt.date) -> bool:
        result = self.results.get(day.isoformat())
        return result is None or bool(result.get("provisional"))

    def _computable(self, key: str) -> model.Options:
        """The options without the scenarios whose German forecast for `key` is missing."""
        forecast = self.cache["de_forecast"].get(key, {})
        if self.cache.get("de_installed") and all(
            (forecast.get(ptype) or {}).get("ts") for _, ptype in C.DE_VRE_COLUMNS
        ):
            return self.model_options
        return dataclasses.replace(
            self.model_options,
            scenarios=tuple(s for s in self.scenarios if not s.endswith("_full")),
        )

    async def _compute(
        self, day: dt.date, resolution: int, de_full: bool, *, provisional: bool = False
    ) -> None:
        self._progress(f"modelling {day}")
        key = day.isoformat()
        options = self._computable(key) if provisional else self.model_options
        with_full = de_full and any(s.endswith("_full") for s in options.scenarios)

        def work() -> dict[str, Any]:
            inp = model.build_inputs(
                self.cache,
                key,
                resolution,
                de_full=with_full,
                earliest=service.earliest_day(self._today(), self.source).isoformat(),
            )
            return model.run(inp, options)

        result = await self.hass.async_add_executor_job(work)
        if provisional:
            result["provisional"] = True
            result["notes"].append(
                "Energy-Charts is unavailable: supply curves use older stored generation data"
            )
        self.results[key] = result
        await self._results_store.async_save({"signature": self.signature, "days": self.results})
        await async_import_day(
            self.hass, result, self.zones, [ACTUAL, *self.scenarios], self._entry_id
        )
        self.async_set_updated_data(self.results)

    def _prune(self, today: dt.date) -> None:
        oldest = today - dt.timedelta(days=self.history_days)
        for key in [k for k in self.results if k < oldest.isoformat()]:
            del self.results[key]
        K.prune(self.cache, service.oldest_needed(today, self.history_days, self.source))

    async def _import_all_statistics(self) -> None:
        for result in self.results.values():
            if "prices" in result:
                await async_import_day(
                    self.hass, result, self.zones, [ACTUAL, *self.scenarios], self._entry_id
                )

    # ------------------------------------------------------------------ accessors
    def series(self, day: dt.date, zone: str, key: str) -> list[tuple[int, int, float]] | None:
        """[(start_ts, end_ts, price)] for one zone/series and day, or None."""
        r = self.results.get(day.isoformat())
        if not r or "prices" not in r or key not in r["prices"]:
            return None
        zi = r["zones"].index(zone)
        res = r["resolution"]
        return [(t, t + res, row[zi]) for t, row in zip(r["ts"], r["prices"][key], strict=True)]

    def history_available(self) -> int:
        today = self._today().isoformat()
        return sum(1 for k, v in self.results.items() if k < today and "prices" in v)
