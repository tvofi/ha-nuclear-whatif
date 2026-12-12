"""A JSON-serialisable cache of the raw inputs the model needs.

Everything is stored per delivery day (CET/CEST calendar date), in reduced form:

* ``np_prices[day]``  Nord Pool day-ahead prices for all areas.
* ``np_flows[day]``   Nord Pool day-ahead flows, per configured border.
* ``ec_power[c][day]`` Energy-Charts generation, reduced to the price-responsive
  ("disp") and wind+solar ("vre") sums for country ``c``.
* ``ec_price[bzn][day]`` Energy-Charts prices for zones missing from the data portal.
* ``de_installed`` / ``de_forecast[day]``: inputs for the "no Energiewende" variant.

The cache only lives on the user's own machine. It is never redistributed.
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Any
from zoneinfo import ZoneInfo

from . import const as C

_LOGGER = logging.getLogger(__name__)

CET = ZoneInfo("Europe/Berlin")
EMPTY: dict[str, Any] = {
    "np_prices": {},
    "np_flows": {},
    "ec_power": {},
    "ec_price": {},
    "de_installed": None,
    "de_forecast": {},
}


def new_cache() -> dict[str, Any]:
    return {k: (v.copy() if isinstance(v, dict) else v) for k, v in EMPTY.items()}


def day_of(ts: int) -> str:
    return dt.datetime.fromtimestamp(ts, CET).date().isoformat()


def _iso_to_ts(s: str) -> int:
    return int(dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())


def _r(v: Any, nd: int = 2) -> float | None:
    return None if v is None else round(float(v), nd)


# ---------------------------------------------------------------------- Nord Pool
def ingest_np_prices(cache: dict, day: str, payload: Any) -> bool:
    entries = (payload or {}).get("multiAreaEntries") or []
    if not entries:
        return False
    areas = C.NORDPOOL_PRICE_AREAS
    cache["np_prices"][day] = {
        "ts": [_iso_to_ts(e["deliveryStart"]) for e in entries],
        "a": {a: [_r(e["entryPerArea"].get(a)) for e in entries] for a in areas},
    }
    return True


def ingest_np_flows(cache: dict, day: str, payloads: dict[str, Any]) -> bool:
    """`payloads` maps delivery area -> DayAheadFlow response."""
    per_pair: dict[tuple[str, str], dict[int, float]] = {}
    all_ts: set[int] = set()
    for area, payload in payloads.items():
        for e in (payload or {}).get("flows") or []:
            t = _iso_to_ts(e["deliveryStart"])
            all_ts.add(t)
            for other, v in e["byConnectionArea"].items():
                other = C.ALIASES.get(other, other)
                if other == area:
                    continue
                d = per_pair.setdefault((area, other), {})
                # netPosition > 0 means import into `area`, i.e. flow other -> area
                d[t] = d.get(t, 0.0) - float(v.get("netPosition") or 0.0)
    if not all_ts:
        return False
    ts = sorted(all_ts)
    borders: dict[str, list[float]] = {}
    for a, b in C.BORDER_LIST:
        if (a, b) in per_pair:
            src, sign = per_pair[(a, b)], 1.0
        elif (b, a) in per_pair:
            src, sign = per_pair[(b, a)], -1.0
        else:
            continue
        borders[f"{a}|{b}"] = [round(sign * src.get(t, 0.0), 1) for t in ts]
    cache["np_flows"][day] = {"ts": ts, "b": borders}
    return True


# ---------------------------------------------------------------------- Energy-Charts
def _split_days(unix: list[int], cols: dict[str, list]) -> dict[str, dict[str, list]]:
    out: dict[str, dict[str, list]] = {}
    for i, t in enumerate(unix):
        d = out.setdefault(day_of(t), {"ts": [], **{k: [] for k in cols}})
        d["ts"].append(int(t))
        for k, v in cols.items():
            d[k].append(v[i])
    return out


def _sum_cols(types: list[dict], match) -> list[float | None]:
    sel = [p["data"] for p in types if match(p["name"].lower())]
    if not sel:
        return []
    n = len(sel[0])
    res: list[float | None] = []
    for i in range(n):
        vals = [s[i] for s in sel if i < len(s) and s[i] is not None]
        res.append(round(sum(vals), 1) if vals else None)
    return res


def ingest_ec_power(
    cache: dict, country: str, payload: Any, days: list[str], expected_per_day: int = 90
) -> None:
    """Store reduced generation series; mark requested days without data as empty."""
    store = cache["ec_power"].setdefault(country, {})
    keys = C.DISPATCHABLE_KEYS + C.DISPATCHABLE_EXTRA.get(country, ())
    if payload and payload.get("production_types"):
        types = payload["production_types"]
        disp = _sum_cols(types, lambda n: any(k in n for k in keys))
        vre = _sum_cols(types, lambda n: any(k in n for k in C.VRE_KEYS) and "share" not in n)
        n = len(payload["unix_seconds"])
        cols = {"disp": disp or [None] * n, "vre": vre or [None] * n}
        for day, d in _split_days(payload["unix_seconds"], cols).items():
            d["complete"] = sum(v is not None for v in d["disp"]) >= expected_per_day
            store[day] = d
    for day in days:
        store.setdefault(day, {"ts": [], "disp": [], "vre": [], "complete": True})


def ec_price_licence_ok(bzn: str, payload: Any) -> bool:
    """Fail closed: accept only zones we allow AND that the response labels CC BY 4.0."""
    licence = str((payload or {}).get("license_info") or (payload or {}).get("license") or "")
    return bzn in C.EC_PRICE_ALLOWED and licence.startswith("CC BY 4.0")


def ingest_ec_price(cache: dict, bzn: str, payload: Any, days: list[str]) -> None:
    store = cache["ec_price"].setdefault(bzn, {})
    if payload and not ec_price_licence_ok(bzn, payload):
        _LOGGER.warning(
            "Energy-Charts price data for %s is not licensed CC BY 4.0 (%r); discarded",
            bzn,
            str(payload.get("license_info") or payload.get("license") or "")[:80],
        )
        payload = None
    if payload and payload.get("price"):
        for day, d in _split_days(payload["unix_seconds"], {"p": payload["price"]}).items():
            d["complete"] = sum(v is not None for v in d["p"]) >= 23
            store[day] = d
    for day in days:
        store.setdefault(day, {"ts": [], "p": [], "complete": True})


def ingest_de_installed(cache: dict, payload: Any, today: str) -> None:
    if not payload:
        return
    cache["de_installed"] = {
        "fetched": today,
        "years": [int(t) for t in payload["time"]],
        "types": {p["name"]: p["data"] for p in payload["production_types"]},
    }


def ingest_de_forecast(cache: dict, day: str, ptype: str, payload: Any) -> None:
    d = cache["de_forecast"].setdefault(day, {})
    if payload and payload.get("forecast_values"):
        d[ptype] = {"ts": payload["unix_seconds"], "v": payload["forecast_values"]}
    else:
        d[ptype] = {"ts": [], "v": []}


# ---------------------------------------------------------------------- housekeeping
def prune(cache: dict, keep_from: dt.date) -> None:
    """Drop cached days older than `keep_from`, and any data we no longer may use."""
    for bzn in [b for b in cache["ec_price"] if b not in C.EC_PRICE_ALLOWED]:
        del cache["ec_price"][bzn]
    k = keep_from.isoformat()
    for key in ("np_prices", "np_flows", "de_forecast"):
        for d in [d for d in cache[key] if d < k]:
            del cache[key][d]
    for key in ("ec_power", "ec_price"):
        for store in cache[key].values():
            for d in [d for d in store if d < k]:
                del store[d]
