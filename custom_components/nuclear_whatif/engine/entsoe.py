"""Optional day-ahead source: the ENTSO-E Transparency Platform RESTful API.

ENTSO-E offers this machine-to-machine interface for automated access. Each user needs a
personal security token (free registration). Used instead of the Nord Pool data portal for:

* day-ahead prices per bidding zone (document type A44, Regulation 543/2013 art. 12.1.d);
* day-ahead scheduled commercial exchanges per border and direction (A09 with
  contract type A01, art. 12.1.f), used as day-ahead flows.

The parsed data is returned in the same cache format as the Nord Pool data, so the model
does not care where it came from. Generation data still comes from Energy-Charts.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from typing import Any
from xml.etree.ElementTree import Element

from defusedxml import DefusedXmlException, ElementTree as ET

from . import const as C
from .api import ApiError, DataClient, _Pacer
from .cache import CET

_LOGGER = logging.getLogger(__name__)

ENTSOE_API = "https://web-api.tp.entsoe.eu/api"
ENTSOE_MIN_INTERVAL = 1.0  # ENTSO-E allows 400 requests per minute per user
ENTSOE_HISTORY_DAYS = 400  # no login wall for older data; bounded only to limit the cache

# EIC codes of the bidding zones.
EIC: dict[str, str] = {
    "SE1": "10Y1001A1001A44P",
    "SE2": "10Y1001A1001A45N",
    "SE3": "10Y1001A1001A46L",
    "SE4": "10Y1001A1001A47J",
    "NO1": "10YNO-1--------2",
    "NO2": "10YNO-2--------T",
    "NO3": "10YNO-3--------J",
    "NO4": "10YNO-4--------9",
    "NO5": "10Y1001A1001A48H",
    "FI": "10YFI-1--------U",
    "DK1": "10YDK-1--------W",
    "DK2": "10YDK-2--------M",
    "EE": "10Y1001A1001A39I",
    "LV": "10YLV-1001A00074",
    "LT": "10YLT-1001A0008Q",
    "GER": "10Y1001A1001A82H",
    "PL": "10YPL-AREA-----S",
    "NL": "10YNL----------L",
    "FR": "10YFR-RTE------C",
    "BE": "10YBE----------2",
    "AT": "10YAT-APG------L",
    "CEPS": "10YCZ-CEPS-----N",
    "SK": "10YSK-SEPS-----K",
}
PRICE_ZONES: tuple[str, ...] = C.ALL_ZONES

_RES = re.compile(r"^PT(\d+)M$")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(el: Element, name: str) -> Element | None:
    for c in el:
        if _local(c.tag) == name:
            return c
    return None


def _children(el: Element, name: str) -> list[Element]:
    return [c for c in el if _local(c.tag) == name]


def _text(el: Element | None, *path: str) -> str | None:
    for name in path:
        if el is None:
            return None
        el = _child(el, name)
    return el.text.strip() if el is not None and el.text else None


def _ts(s: str) -> int:
    return int(dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())


def parse_series(xml: str, value_tag: str) -> dict[int, float]:
    """Parse a Publication_MarketDocument into {start_ts: value} on a 15-minute grid.

    Handles PT15M/PT30M/PT60M resolutions and curve type A03 (omitted positions repeat the
    previous value). Returns {} for an Acknowledgement_MarketDocument ("no matching data").
    """
    root = ET.fromstring(xml)
    if _local(root.tag).startswith("Acknowledgement"):
        reason = _text(root, "Reason", "text") or ""
        if "No matching data" not in reason:
            _LOGGER.debug("ENTSO-E acknowledgement: %s", reason)
        return {}
    out: dict[int, float] = {}
    for series in _children(root, "TimeSeries"):
        for period in _children(series, "Period"):
            start = _text(period, "timeInterval", "start")
            end = _text(period, "timeInterval", "end")
            m = _RES.match(_text(period, "resolution") or "")
            if not (start and end and m):
                continue
            step = int(m.group(1)) * 60
            t0, t1 = _ts(start), _ts(end)
            points: dict[int, float] = {}
            for p in _children(period, "Point"):
                pos, val = _text(p, "position"), _text(p, value_tag)
                if pos is not None and val is not None:
                    points[int(pos)] = float(val)
            last: float | None = None
            for i in range(1, (t1 - t0) // step + 1):
                last = points.get(i, last)
                if last is None:
                    continue
                for sub in range(0, step, 900):
                    out.setdefault(t0 + (i - 1) * step + sub, last)
    return out


def _day_bounds(day: dt.date) -> tuple[int, int]:
    start = dt.datetime.combine(day, dt.time(), CET)
    end = dt.datetime.combine(day + dt.timedelta(days=1), dt.time(), CET)
    return int(start.timestamp()), int(end.timestamp())


def _fmt(ts: int) -> str:
    return dt.datetime.fromtimestamp(ts, dt.UTC).strftime("%Y%m%d%H%M")


class EntsoeSource:
    """Day-ahead prices and scheduled exchanges from ENTSO-E, in the cache's format."""

    name = "entsoe"
    price_zones = frozenset(PRICE_ZONES)

    def __init__(self, client: DataClient, token: str, interval: float = ENTSOE_MIN_INTERVAL):
        self._client = client  # shares the HTTP session, User-Agent and request counter
        self._token = token
        self._pacer = _Pacer(interval)

    def earliest(self, today: dt.date) -> dt.date:
        return today - dt.timedelta(days=ENTSOE_HISTORY_DAYS)

    async def _xml(self, params: dict[str, str]) -> str | None:
        return await self._client.get_text(
            self._pacer,
            ENTSOE_API,
            {"securityToken": self._token, **params},
            acknowledgement_400=True,
        )

    async def check_token(self, day: dt.date) -> None:
        """Raise AccessDenied for an invalid token, ApiError if ENTSO-E is unreachable."""
        await self._series(day, {"documentType": "A44", "in_Domain": EIC["SE3"],
                                 "out_Domain": EIC["SE3"]}, "price.amount")  # fmt: skip

    async def _series(self, day: dt.date, params: dict[str, str], tag: str) -> dict[int, float]:
        t0, t1 = _day_bounds(day)
        xml = await self._xml({**params, "periodStart": _fmt(t0), "periodEnd": _fmt(t1)})
        if not xml:
            return {}
        try:
            values = parse_series(xml, tag)
        except (ET.ParseError, DefusedXmlException) as err:
            raise ApiError(f"ENTSO-E: invalid XML ({err})") from err
        return {t: v for t, v in values.items() if t0 <= t < t1}

    async def prices(self, day: dt.date) -> dict[str, Any] | None:
        """{"ts": [...], "a": {zone: [...]}} or None if nothing is published."""
        per_zone: dict[str, dict[int, float]] = {}
        for zone in PRICE_ZONES:
            per_zone[zone] = await self._series(
                day,
                {"documentType": "A44", "in_Domain": EIC[zone], "out_Domain": EIC[zone]},
                "price.amount",
            )
        ts = sorted({t for v in per_zone.values() for t in v})
        if not ts:
            return None
        return {
            "ts": ts,
            "a": {z: [_round(v.get(t)) for t in ts] for z, v in per_zone.items()},
        }

    async def flows(self, day: dt.date) -> dict[str, Any] | None:
        """{"ts": [...], "b": {"A|B": [...]}}: day-ahead scheduled exchange A -> B (MW)."""
        directed: dict[tuple[str, str], dict[int, float]] = {}
        for a, b in C.BORDER_LIST:
            for src, dst in ((a, b), (b, a)):
                directed[(src, dst)] = await self._series(
                    day,
                    {
                        "documentType": "A09",
                        "contract_MarketAgreement.Type": "A01",
                        "out_Domain": EIC[src],
                        "in_Domain": EIC[dst],
                    },
                    "quantity",
                )
        ts = sorted({t for v in directed.values() for t in v})
        if not ts:
            return None
        borders: dict[str, list[float]] = {}
        for a, b in C.BORDER_LIST:
            ab, ba = directed[(a, b)], directed[(b, a)]
            if ab or ba:
                borders[f"{a}|{b}"] = [round(ab.get(t, 0.0) - ba.get(t, 0.0), 1) for t in ts]
        return {"ts": ts, "b": borders}


def _round(v: float | None) -> float | None:
    return None if v is None else round(v, 2)
