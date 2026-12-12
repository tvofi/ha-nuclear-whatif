"""Async HTTP client for the public data sources.

The client is deliberately slow and polite:

* Every request is serialised per host and spaced by a minimum interval.
* Energy-Charts documents a per-IP limit of roughly 2 requests per minute per endpoint.
  We therefore wait at least 31 s between Energy-Charts requests and honour
  ``Retry-After`` on HTTP 429.
* Responses are cached by the caller (see ``cache.py``); finished days are never fetched again.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import time
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

NORDPOOL_API = "https://dataportal-api.nordpoolgroup.com/api"
ENERGY_CHARTS_API = "https://api.energy-charts.info"

NORDPOOL_MIN_INTERVAL = 2.0  # seconds between Nord Pool data-portal requests
ENERGY_CHARTS_MIN_INTERVAL = 31.0  # seconds between Energy-Charts requests


class ApiError(Exception):
    """Raised when a data source cannot be reached or returns garbage."""


class _Pacer:
    def __init__(self, interval: float) -> None:
        self.interval = interval
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def __aenter__(self) -> None:
        await self._lock.acquire()
        wait = self._last + self.interval - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)

    async def __aexit__(self, *exc: object) -> None:
        self._last = time.monotonic()
        self._lock.release()


class DataClient:
    """Fetches raw JSON from Nord Pool's data portal and the Energy-Charts API."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        user_agent: str,
        nordpool_interval: float = NORDPOOL_MIN_INTERVAL,
        energy_charts_interval: float = ENERGY_CHARTS_MIN_INTERVAL,
    ) -> None:
        self._session = session
        self._headers = {"User-Agent": user_agent, "Accept": "application/json"}
        self._np = _Pacer(nordpool_interval)
        self._ec = _Pacer(energy_charts_interval)
        self.requests_made = 0

    async def _get(self, pacer: _Pacer, url: str, params: dict[str, str]) -> Any | None:
        last = "no response"
        for attempt in range(5):
            text: str | None = None
            async with pacer:
                try:
                    async with self._session.get(
                        url,
                        params=params,
                        headers=self._headers,
                        timeout=aiohttp.ClientTimeout(total=90),
                    ) as resp:
                        self.requests_made += 1
                        status = resp.status
                        if status == 429:
                            retry = float(resp.headers.get("Retry-After", 60))
                            last = "rate limited"
                            _LOGGER.debug("429 from %s, waiting %.0f s", url, retry)
                            await asyncio.sleep(min(retry, 300))
                            continue
                        if status in (204, 404):
                            return None
                        if 400 <= status < 500:
                            raise ApiError(f"{url}: HTTP {status}")
                        if status >= 500:
                            last = f"HTTP {status}"
                        else:
                            text = await resp.text()
                except (aiohttp.ClientError, TimeoutError) as err:
                    last = str(err) or type(err).__name__
            if text is None:
                if attempt < 4:
                    await asyncio.sleep(5 * 2**attempt)
                continue
            if not text or text.lstrip()[:1] not in "{[":
                # Energy-Charts answers e.g. "no content available" as plain text
                return None
            try:
                return json.loads(text)
            except ValueError as err:
                raise ApiError(f"{url}: invalid JSON") from err
        raise ApiError(f"{url}: {last}")

    # ------------------------------------------------------------------ Nord Pool
    async def nordpool_prices(self, day: dt.date, areas: tuple[str, ...]) -> Any | None:
        return await self._get(
            self._np,
            f"{NORDPOOL_API}/DayAheadPrices",
            {
                "date": day.isoformat(),
                "market": "DayAhead",
                "deliveryArea": ",".join(areas),
                "currency": "EUR",
            },
        )

    async def nordpool_flow(self, day: dt.date, area: str) -> Any | None:
        return await self._get(
            self._np,
            f"{NORDPOOL_API}/DayAheadFlow",
            {"date": day.isoformat(), "deliveryArea": area},
        )

    # ------------------------------------------------------------------ Energy-Charts
    async def ec_public_power(self, country: str, start: dt.date, end: dt.date) -> Any | None:
        return await self._get(
            self._ec,
            f"{ENERGY_CHARTS_API}/public_power",
            {"country": country, "start": start.isoformat(), "end": end.isoformat()},
        )

    async def ec_price(self, bzn: str, start: dt.date, end: dt.date) -> Any | None:
        return await self._get(
            self._ec,
            f"{ENERGY_CHARTS_API}/price",
            {"bzn": bzn, "start": start.isoformat(), "end": end.isoformat()},
        )

    async def ec_installed_de(self) -> Any | None:
        return await self._get(
            self._ec,
            f"{ENERGY_CHARTS_API}/installed_power",
            {"country": "de", "time_step": "yearly"},
        )

    async def ec_forecast_de(self, production_type: str, day: dt.date) -> Any | None:
        return await self._get(
            self._ec,
            f"{ENERGY_CHARTS_API}/public_power_forecast",
            {
                "country": "de",
                "production_type": production_type,
                "forecast_type": "day-ahead",
                "start": day.isoformat(),
                "end": day.isoformat(),
            },
        )
