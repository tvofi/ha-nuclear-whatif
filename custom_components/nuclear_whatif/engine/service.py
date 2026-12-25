"""Async orchestration: make sure the cache holds what a set of days needs."""

from __future__ import annotations

from collections.abc import Callable, Iterable
import datetime as dt
import logging
from typing import Any, Protocol

from . import cache as K, const as C
from .api import AccessDenied, ApiError, DataClient
from .model import calibration_days

_LOGGER = logging.getLogger(__name__)

Progress = Callable[[str], None]


class DayAheadSource(Protocol):
    """An alternative to the Nord Pool data portal for day-ahead prices and flows."""

    name: str
    price_zones: frozenset[str]

    def earliest(self, today: dt.date) -> dt.date: ...
    async def prices(self, day: dt.date) -> dict[str, Any] | None: ...
    async def flows(self, day: dt.date) -> dict[str, Any] | None: ...


def _span(days: Iterable[dt.date]) -> list[dt.date]:
    return sorted(set(days))


def earliest_day(today: dt.date, source: DayAheadSource | None = None) -> dt.date:
    """Oldest delivery day the day-ahead source is ever asked for."""
    if source is not None:
        return source.earliest(today)
    return today - dt.timedelta(days=C.NORDPOOL_FREE_DAYS)


def history_days(day: dt.date, earliest: dt.date | None = None) -> list[dt.date]:
    return calibration_days(day, earliest)


def _missing(store: dict, days: list[dt.date], today: dt.date) -> list[dt.date]:
    out = []
    for d in days:
        e = store.get(d.isoformat())
        if e is None:
            out.append(d)
        elif not e.get("complete", True) and d >= today - dt.timedelta(days=2):
            out.append(d)  # recent and incomplete: try again
    return out


async def ensure_data(
    client: DataClient,
    cache: dict,
    targets: list[dt.date],
    *,
    today: dt.date,
    de_full: bool = False,
    flow_days: list[dt.date] | None = None,
    progress: Progress | None = None,
    source: DayAheadSource | None = None,
    allow_outage: bool = False,
) -> str | None:
    """Fetch everything needed to model `targets` (and their calibration windows).

    Day-ahead flows are fetched only for `flow_days` (default: all targets), so a long
    backfill can prefetch the slow Energy-Charts history in one go and then fetch
    flows day by day. With `source` (e.g. ENTSO-E), day-ahead prices and flows come from
    there instead of the Nord Pool data portal.

    With `allow_outage`, an Energy-Charts outage is not fatal as long as the cache holds
    enough generation history: the error text is returned instead of raised, and the caller
    decides what can be modelled without the missing data. Returns None when all is there.
    """
    say = progress or (lambda _m: None)
    earliest = earliest_day(today, source)
    targets = [t for t in targets if t >= earliest]
    need_hist = _span(d for t in targets for d in history_days(t, earliest))
    need_all = _span(need_hist + list(targets))

    # Nord Pool prices: one request per day (all areas at once), cached for good.
    for d in need_all:
        key = d.isoformat()
        if key not in cache["np_prices"] and earliest <= d <= today + dt.timedelta(days=1):
            if source is not None:
                say(f"{source.name} prices {key}")
                entry = await source.prices(d)
                if entry:
                    cache["np_prices"][key] = entry
                elif d < today:
                    cache["np_prices"][key] = {"ts": [], "a": {}}
                continue
            say(f"Nord Pool prices {key}")
            try:
                payload = await client.nordpool_prices(d, C.NORDPOOL_PRICE_AREAS)
            except AccessDenied:
                if d >= today:
                    raise
                payload = None  # not openly available (any more): never ask again
            if not K.ingest_np_prices(cache, key, payload) and d < today:
                cache["np_prices"][key] = {"ts": [], "a": {}}  # no data: don't retry

    # Nord Pool flows: only for the target days (13 requests per day, see FLOW_AREAS).
    for d in sorted(targets if flow_days is None else flow_days):
        key = d.isoformat()
        if key in cache["np_flows"] or d < earliest:
            continue
        if source is not None:
            say(f"{source.name} flows {key}")
            entry = await source.flows(d)
            if entry:
                cache["np_flows"][key] = entry
            elif d < today:
                cache["np_flows"][key] = {"ts": [], "b": {}}
            continue
        say(f"Nord Pool flows {key}")
        try:
            payloads = {a: await client.nordpool_flow(d, a) for a in C.FLOW_AREAS}
        except AccessDenied:
            if d >= today:
                raise
            cache["np_flows"][key] = {"ts": [], "b": {}}  # not available: never ask again
            continue
        K.ingest_np_flows(cache, key, payloads)

    try:
        await _ensure_energy_charts(
            client, cache, targets, need_hist, need_all, today, de_full, say, source
        )
    except AccessDenied:
        raise
    except ApiError as err:
        if not allow_outage or not has_enough_history(cache, need_hist):
            raise
        return str(err)
    return None


def has_enough_history(cache: dict, days: list[dt.date]) -> bool:
    """Whether every country has stored generation for at least half of `days`."""
    return all(
        2 * sum(d.isoformat() in cache["ec_power"].get(c, {}) for d in days) >= len(days)
        for c in C.COUNTRIES
    )


async def _ensure_energy_charts(
    client: DataClient,
    cache: dict,
    targets: list[dt.date],
    need_hist: list[dt.date],
    need_all: list[dt.date],
    today: dt.date,
    de_full: bool,
    say: Progress,
    source: DayAheadSource | None,
) -> None:
    # Energy-Charts generation: one request per country covering all missing days.
    for country in C.COUNTRIES:
        store = cache["ec_power"].setdefault(country, {})
        miss = [d for d in _missing(store, need_hist, today) if d < today]
        if not miss:
            continue
        say(f"Energy-Charts generation {country} {miss[0]}..{miss[-1]}")
        payload = await client.ec_public_power(country, miss[0], miss[-1])
        K.ingest_ec_power(cache, country, payload, [d.isoformat() for d in miss])

    # Energy-Charts prices for zones the data portal does not cover.
    covered = source.price_zones if source is not None else frozenset()
    for zone, bzn in C.EC_DAY_PRICE.items():
        if zone in covered:
            continue
        store = cache["ec_price"].setdefault(bzn, {})
        miss = [d for d in _missing(store, need_all, today) if d <= today + dt.timedelta(days=1)]
        if not miss:
            continue
        say(f"Energy-Charts prices {bzn} {miss[0]}..{miss[-1]}")
        payload = await client.ec_price(bzn, miss[0], miss[-1])
        K.ingest_ec_price(cache, bzn, payload, [d.isoformat() for d in miss if d < today])

    if de_full:
        inst = cache.get("de_installed")
        if not inst or dt.date.fromisoformat(inst["fetched"]) < today - dt.timedelta(days=7):
            say("Energy-Charts installed capacity DE")
            K.ingest_de_installed(cache, await client.ec_installed_de(), today.isoformat())
        for d in targets:
            fc = cache["de_forecast"].get(d.isoformat(), {})
            for _, ptype in C.DE_VRE_COLUMNS:
                if not (fc.get(ptype) or {}).get("ts"):
                    say(f"Energy-Charts DE {ptype} forecast {d}")
                    K.ingest_de_forecast(
                        cache, d.isoformat(), ptype, await client.ec_forecast_de(ptype, d)
                    )


def oldest_needed(
    today: dt.date, history_days_wanted: int, source: DayAheadSource | None = None
) -> dt.date:
    """Raw provider data older than this is deleted from the cache (no archive is kept)."""
    return max(
        today - dt.timedelta(days=history_days_wanted + C.HISTORY_DAYS + 1),
        earliest_day(today, source),
    )
