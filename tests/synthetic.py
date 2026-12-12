"""Synthetic, provider-shaped API payloads for tests.

All numbers are generated here from a simple made-up market. They are NOT real market
data. Real provider responses must never be committed (see CONTRIBUTING.md).
"""

from __future__ import annotations

import datetime as dt
import math
import random
import zlib

from custom_components.nuclear_whatif.engine import const as C
from custom_components.nuclear_whatif.engine.cache import CET

MTU = 900


def day_ts(day: dt.date, step: int = MTU) -> list[int]:
    start = dt.datetime.combine(day, dt.time(), CET)
    end = start + dt.timedelta(days=1)
    t0, t1 = int(start.timestamp()), int(end.timestamp())
    return list(range(t0, t1, step))


def _iso(ts: int) -> str:
    return dt.datetime.fromtimestamp(ts, dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def zone_price(zone: str, ts: int) -> float:
    """A made-up but structured price: zone level + daily shape + slow drift."""
    base = {"SE1": 40, "SE2": 42, "SE3": 90, "SE4": 120, "FI": 45, "NO4": 30, "NO3": 110}.get(
        zone, 150
    )
    h = (ts % 86400) / 3600
    shape = 1 + 0.25 * math.sin((h - 7) / 24 * 2 * math.pi)
    drift = 1 + 0.15 * math.sin(ts / 86400 / 5)
    rnd = random.Random(zlib.crc32(f"{zone}{ts}".encode())).uniform(-3, 3)
    return round(base * shape * drift + rnd, 2)


def nordpool_prices(day: dt.date) -> dict:
    ts = day_ts(day)
    return {
        "deliveryDateCET": day.isoformat(),
        "multiAreaEntries": [
            {
                "deliveryStart": _iso(t),
                "deliveryEnd": _iso(t + MTU),
                "entryPerArea": {a: zone_price(a, t) for a in C.NORDPOOL_PRICE_AREAS},
            }
            for t in ts
        ],
    }


def border_flow(a: str, b: str, ts: int) -> float:
    """Flow a->b: from cheap to expensive, at 80 % of the NTC when prices differ."""
    pa, pb = zone_price(a, ts), zone_price(b, ts)
    ab, ba = C.BORDERS[(a, b)]
    if pb > pa + 0.5:
        return 0.8 * ab
    if pa > pb + 0.5:
        return -0.8 * ba
    return 0.0


def nordpool_flow(day: dt.date, area: str) -> dict:
    ts = day_ts(day)
    flows = []
    for t in ts:
        by = {}
        for a, b in C.BORDER_LIST:
            if area not in (a, b):
                continue
            f = border_flow(a, b, t)
            other = b if area == a else a
            imp = -f if area == a else f  # positive = import into `area`
            by[other] = {"import": max(imp, 0.0), "export": max(-imp, 0.0), "netPosition": imp}
        flows.append(
            {"deliveryStart": _iso(t), "deliveryEnd": _iso(t + MTU), "byConnectionArea": by}
        )
    return {"deliveryArea": area, "flows": flows}


def _country_ref(country: str, t: int) -> float:
    shares = C.COUNTRIES[country]["shares"]
    zones = [z for z, s in shares.items() if s > 0]
    w = sum(shares[z] for z in zones)
    return sum(shares[z] * _any_price(z, t) for z in zones) / w


def _any_price(zone: str, t: int) -> float:
    return zone_price(zone, t)


def ec_public_power(country: str, start: dt.date, end: dt.date) -> dict | None:
    if country == "dk":
        return None  # like the real API: no generation data for Denmark
    ts: list[int] = []
    d = start
    while d <= end:
        ts += day_ts(d)
        d += dt.timedelta(days=1)
    load = sum(C.COUNTRIES[country]["load"].values())
    rng = random.Random(zlib.crc32(country.encode()))
    disp, vre, nuc = [], [], []
    for t in ts:
        p = _country_ref(country, t)
        # made-up monotone supply response + noise
        disp.append(round(0.3 * load * (1 - math.exp(-max(p, 0) / 120)) + rng.uniform(-50, 50), 1))
        vre.append(round(0.2 * load * (1 + math.sin(t / 40000)), 1))
        nuc.append(round(0.1 * load, 1))
    return {
        "unix_seconds": ts,
        "production_types": [
            {"name": "Hydro water reservoir", "data": disp},
            {"name": "Wind onshore", "data": vre},
            {"name": "Nuclear", "data": nuc},
            {"name": "Load", "data": [load] * len(ts)},
        ],
    }


def ec_price(bzn: str, start: dt.date, end: dt.date) -> dict:
    zone = next(z for z, b in C.EC_DAY_PRICE.items() if b == bzn)
    ts: list[int] = []
    d = start
    while d <= end:
        ts += day_ts(d, 3600)
        d += dt.timedelta(days=1)
    return {
        "license_info": "CC BY 4.0 (creativecommons.org/licenses/by/4.0) from synthetic test data",
        "unix_seconds": ts,
        "price": [zone_price(zone, t) for t in ts],
    }


def ec_installed_de() -> dict:
    years = list(range(2010, 2028))

    def ramp(a, b):
        return [round(a + (b - a) * i / (len(years) - 1), 2) for i in range(len(years))]

    return {
        "time": [str(y) for y in years],
        "production_types": [
            {"name": "Wind onshore", "data": ramp(27, 75)},
            {"name": "Wind offshore", "data": ramp(0.1, 12)},
            {"name": "Solar AC", "data": ramp(17, 125)},
            {"name": "Fossil brown coal / lignite", "data": ramp(21, 15)},
            {"name": "Fossil hard coal", "data": ramp(28, 15)},
        ],
    }


def ec_forecast_de(ptype: str, day: dt.date) -> dict:
    ts = day_ts(day)
    return {"unix_seconds": ts, "forecast_values": [5000.0 + 1000 * math.sin(t / 9000) for t in ts]}


class FakeClient:
    """Drop-in replacement for engine.api.DataClient using synthetic payloads."""

    def __init__(self) -> None:
        self.requests_made = 0

    async def nordpool_prices(self, day, areas):
        self.requests_made += 1
        return nordpool_prices(day)

    async def nordpool_flow(self, day, area):
        self.requests_made += 1
        return nordpool_flow(day, area)

    async def ec_public_power(self, country, start, end):
        self.requests_made += 1
        return ec_public_power(country, start, end)

    async def ec_price(self, bzn, start, end):
        self.requests_made += 1
        return ec_price(bzn, start, end)

    async def ec_installed_de(self):
        self.requests_made += 1
        return ec_installed_de()

    async def ec_forecast_de(self, ptype, day):
        self.requests_made += 1
        return ec_forecast_de(ptype, day)


# ---------------------------------------------------------------------- ENTSO-E
_NS = "urn:iec62325.351:tc57wg16:451-3:publicationdocument:7:3"
_ACK = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Acknowledgement_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-1:'
    'acknowledgementdocument:7:0"><Reason><code>999</code>'
    "<text>No matching data found for Data item ...</text></Reason>"
    "</Acknowledgement_MarketDocument>"
)


def _publication(t0: int, t1: int, values: list[float], tag: str, step: int = MTU) -> str:
    def iso(t: int) -> str:
        return dt.datetime.fromtimestamp(t, dt.UTC).strftime("%Y-%m-%dT%H:%MZ")

    pts = "".join(
        f"<Point><position>{i + 1}</position><{tag}>{v}</{tag}></Point>"
        for i, v in enumerate(values)
    )
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><Publication_MarketDocument xmlns="{_NS}">'
        f"<TimeSeries><curveType>A03</curveType><Period><timeInterval><start>{iso(t0)}</start>"
        f"<end>{iso(t1)}</end></timeInterval><resolution>PT{step // 60}M</resolution>{pts}"
        "</Period></TimeSeries></Publication_MarketDocument>"
    )


def entsoe_response(params: dict[str, str]) -> str:
    """Synthetic ENTSO-E answer for an A44 (prices) or A09 (scheduled exchange) query."""
    from custom_components.nuclear_whatif.engine.entsoe import EIC

    zone_of = {v: k for k, v in EIC.items()}
    t0 = int(
        dt.datetime.strptime(params["periodStart"], "%Y%m%d%H%M").replace(tzinfo=dt.UTC).timestamp()
    )
    t1 = int(
        dt.datetime.strptime(params["periodEnd"], "%Y%m%d%H%M").replace(tzinfo=dt.UTC).timestamp()
    )
    ts = list(range(t0, t1, MTU))
    if params["documentType"] == "A44":
        zone = zone_of[params["in_Domain"]]
        return _publication(t0, t1, [zone_price(zone, t) for t in ts], "price.amount")
    src, dst = zone_of[params["out_Domain"]], zone_of[params["in_Domain"]]
    if (src, dst) in C.BORDERS:
        q = [max(0.0, border_flow(src, dst, t)) for t in ts]
    elif (dst, src) in C.BORDERS:
        q = [max(0.0, -border_flow(dst, src, t)) for t in ts]
    else:
        return _ACK
    return _publication(t0, t1, q, "quantity")


class FakeEntsoeClient(FakeClient):
    """FakeClient that also answers ENTSO-E text requests."""

    async def get_text(self, pacer, url, params, *, acknowledgement_400=False):
        self.requests_made += 1
        return entsoe_response(params)
