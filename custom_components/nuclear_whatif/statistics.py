"""Long-term statistics: hourly mean/min/max per zone and series, for up to 60 days.

Results are written as *external statistics* (``nuclear_whatif:<zone>_<series>``) so
that history can be backfilled for days before the integration was installed. Use
them with the built-in *Statistics graph* card.

The same hours are also written into each price sensor's own long-term statistics, but only
for hours before the sensor was created. Home Assistant's history graph and the sensor's
more-info dialog show those statistics where no recorded states exist, so the backfilled days
appear in the sensor's own history. Hours from the sensor's creation on are left to the
recorder, which compiles them from the sensor's states.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SERIES_LABEL, UNIT


def statistic_id(zone: str, series: str) -> str:
    return f"{DOMAIN}:{zone.lower()}_{series}"


def hourly(
    result: dict[str, Any], zone: str, series: str, until: dt.datetime
) -> list[tuple[dt.datetime, float, float, float]]:
    """Aggregate one series of a day result into (hour_start, mean, min, max)."""
    zi = result["zones"].index(zone)
    buckets: dict[int, list[float]] = {}
    for t, row in zip(result["ts"], result["prices"][series], strict=True):
        buckets.setdefault(t - t % 3600, []).append(row[zi])
    out = []
    for h, vals in sorted(buckets.items()):
        start = dt.datetime.fromtimestamp(h, dt.UTC)
        if start > until:
            break
        out.append((start, sum(vals) / len(vals), min(vals), max(vals)))
    return out


def sensor_unique_id(entry_id: str, zone: str, series: str) -> str:
    """The unique ID of the price sensor for one zone and series (see sensor.py)."""
    return f"{entry_id}_{zone.lower()}_{series}"


def sensor_backfill_cutoff(hass: HomeAssistant, entity_id: str) -> dt.datetime | None:
    """Start of the hour in which the sensor was created, or None if it is unknown.

    Hours before it have no recorded states, so the integration may fill them. From it on,
    the recorder compiles the sensor's statistics itself.
    """
    entry = er.async_get(hass).async_get(entity_id)
    created = getattr(entry, "created_at", None) if entry else None
    if not isinstance(created, dt.datetime):
        return None
    created = dt_util.as_utc(created)
    return created.replace(minute=0, second=0, microsecond=0)


async def async_import_day(
    hass: HomeAssistant,
    result: dict[str, Any],
    zones: list[str],
    series: list[str],
    entry_id: str | None = None,
) -> None:
    """Import (or overwrite) the hourly statistics of one computed day.

    With `entry_id`, hours before each price sensor was created are also written into that
    sensor's own statistics.
    """
    if "recorder" not in hass.config.components or "prices" not in result:
        return
    from homeassistant.components.recorder.models import (
        StatisticData,
        StatisticMeanType,
        StatisticMetaData,
    )
    from homeassistant.components.recorder.statistics import (
        async_add_external_statistics,
        async_import_statistics,
    )

    now = dt_util.utcnow()
    for zone in zones:
        if zone not in result["zones"]:
            continue
        for key in series:
            if key not in result["prices"]:
                continue
            rows = hourly(result, zone, key, now)
            if not rows:
                continue
            meta = StatisticMetaData(
                mean_type=StatisticMeanType.ARITHMETIC,
                has_sum=False,
                name=f"{zone} {SERIES_LABEL.get(key, key)} what-if price",
                source=DOMAIN,
                statistic_id=statistic_id(zone, key),
                unit_class=None,
                unit_of_measurement=UNIT,
            )
            stats = [StatisticData(start=s, mean=m, min=lo, max=hi) for s, m, lo, hi in rows]
            async_add_external_statistics(hass, meta, stats)
            if entry_id is None:
                continue
            entity_id = er.async_get(hass).async_get_entity_id(
                "sensor", DOMAIN, sensor_unique_id(entry_id, zone, key)
            )
            cutoff = sensor_backfill_cutoff(hass, entity_id) if entity_id else None
            if cutoff is None:
                continue
            before = [s for s in stats if s["start"] < cutoff]
            if not before:
                continue
            own = StatisticMetaData(
                mean_type=StatisticMeanType.ARITHMETIC,
                has_sum=False,
                name=None,
                source="recorder",
                statistic_id=entity_id,
                unit_class=None,
                unit_of_measurement=UNIT,
            )
            async_import_statistics(hass, own, before)
