"""Long-term statistics: hourly mean/min/max per zone and series, for up to 60 days.

Results are written as *external statistics* (``nuclear_whatif:<zone>_<series>``) so
that history can be backfilled for days before the integration was installed. Use
them with the built-in *Statistics graph* card.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from homeassistant.core import HomeAssistant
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


async def async_import_day(
    hass: HomeAssistant, result: dict[str, Any], zones: list[str], series: list[str]
) -> None:
    """Import (or overwrite) the hourly statistics of one computed day."""
    if "recorder" not in hass.config.components or "prices" not in result:
        return
    from homeassistant.components.recorder.models import (
        StatisticData,
        StatisticMeanType,
        StatisticMetaData,
    )
    from homeassistant.components.recorder.statistics import (
        async_add_external_statistics,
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
