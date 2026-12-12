"""Async orchestration: make sure the cache holds what a set of days needs."""

from __future__ import annotations

from collections.abc import Callable, Iterable
import datetime as dt
import logging

from . import cache as K, const as C
from .api import DataClient

_LOGGER = logging.getLogger(__name__)

Progress = Callable[[str], None]


def _span(days: Iterable[dt.date]) -> list[dt.date]:
    return sorted(set(days))


def history_days(day: dt.date) -> list[dt.date]:
    return [day - dt.timedelta(days=k) for k in range(C.HISTORY_DAYS, 0, -1)]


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
) -> None:
    """Fetch everything needed to model `targets` (and their calibration windows).

    Day-ahead flows are fetched only for `flow_days` (default: all targets), so a long
    backfill can prefetch the slow Energy-Charts history in one go and then fetch
    flows day by day.
    """
    say = progress or (lambda _m: None)
    need_hist = _span(d for t in targets for d in history_days(t))
    need_all = _span(need_hist + list(targets))

    # Nord Pool prices: one request per day (all areas at once), cached for good.
    for d in need_all:
        key = d.isoformat()
        if key not in cache["np_prices"] and d <= today + dt.timedelta(days=1):
            say(f"Nord Pool prices {key}")
            payload = await client.nordpool_prices(d, C.NORDPOOL_PRICE_AREAS)
            if not K.ingest_np_prices(cache, key, payload) and d < today:
                cache["np_prices"][key] = {"ts": [], "a": {}}  # no data: don't retry

    # Nord Pool flows: only for the target days (18 requests per day).
    for d in sorted(targets if flow_days is None else flow_days):
        key = d.isoformat()
        if key in cache["np_flows"]:
            continue
        say(f"Nord Pool flows {key}")
        payloads = {a: await client.nordpool_flow(d, a) for a in C.REPORT_ZONES}
        K.ingest_np_flows(cache, key, payloads)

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
    for bzn in C.EC_DAY_PRICE.values():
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


def oldest_needed(today: dt.date, history_days_wanted: int) -> dt.date:
    return today - dt.timedelta(days=history_days_wanted + C.HISTORY_DAYS + 2)
