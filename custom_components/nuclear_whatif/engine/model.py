"""Calibrated zonal market model (numpy + scipy/HiGHS).

The method is described in docs/methodology.md. In short:

1. Today's actual prices and day-ahead flows are the base case.
2. Each zone gets a net supply curve whose shape comes from 4 weeks of observed
   generation vs. price. It is anchored so that it passes exactly through today's
   price and net position.
3. Congested borders keep today's flow as their limit ("today" mode), or typical NTCs
   are used ("ntc" mode).
4. Scenario capacity is added and the coupled market is re-cleared per MTU.
   Scenario price = actual + (model scenario - model base).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime as dt
from typing import Any

import numpy as np
from scipy import sparse
from scipy.optimize import linprog

from . import const as C, curves
from .cache import CET

GRID = np.unique(
    np.r_[
        [-500.0, -200.0, -100.0, -50.0],
        np.arange(-20.0, 350.0, 1.0),
        np.arange(350.0, 600.0, 5.0),
        np.arange(600.0, 1500.0, 50.0),
        [2000.0, 3000.0, 4000.0],
    ]
)
MID = (GRID[1:] + GRID[:-1]) / 2.0
Z = len(C.ALL_ZONES)
ZI = {z: i for i, z in enumerate(C.ALL_ZONES)}


# Bump when the shape or meaning of run()'s result changes: stored results are recomputed.
RESULT_VERSION = 2

# Price bounds of the clearing: a zone that cannot balance within its curve and the border
# limits sheds load at the top of the grid, or dumps supply at the bottom, instead of failing.
SHED_PRICE = float(GRID[-1])
DUMP_PRICE = float(GRID[0])


class ModelError(Exception):
    """Raised when inputs are insufficient to run the model."""


@dataclass
class Options:
    scenarios: tuple[str, ...] = ("s1", "s2", "s3")
    availability: float = C.DEFAULT_AVAILABILITY
    border_mode: str = "today"  # "today" | "ntc"


@dataclass
class DayInputs:
    day: str
    ts: np.ndarray  # [T] unix seconds, MTU start
    resolution: int  # seconds
    price: np.ndarray  # [T, Z]
    flows: np.ndarray  # [T, B]
    netpos: np.ndarray  # [T, Z]
    curves: dict[str, curves.Curve]
    vre_now: dict[str, float]
    de_full: dict[str, Any] | None = None
    notes: list[str] = field(default_factory=list)


# ------------------------------------------------------------------------ helpers
def _arr(v: list) -> np.ndarray:
    return np.array([np.nan if x is None else x for x in v], float)


def _fill(a: np.ndarray) -> np.ndarray:
    """Forward- then back-fill NaNs along axis 0."""
    a = a.copy()
    for j in range(a.shape[1]) if a.ndim == 2 else [None]:
        col = a[:, j] if j is not None else a
        ok = np.isfinite(col)
        if not ok.any():
            continue
        idx = np.where(ok, np.arange(col.size), 0)
        np.maximum.accumulate(idx, out=idx)
        col[:] = col[idx]
        first = np.argmax(ok)
        col[:first] = col[first]
    return a


def _asof(src_ts: np.ndarray, src_v: np.ndarray, ts: np.ndarray, tol: int = 3600) -> np.ndarray:
    """Value of the last source point at or before each ts (NaN if older than tol)."""
    if src_ts.size == 0:
        return np.full(ts.size, np.nan)
    order = np.argsort(src_ts)
    st, sv = src_ts[order], src_v[order]
    i = np.searchsorted(st, ts, side="right") - 1
    out = np.where(i >= 0, sv[np.clip(i, 0, None)], np.nan)
    stale = (i < 0) | (ts - st[np.clip(i, 0, None)] > tol)
    out[stale] = np.nan
    return out


def calibration_days(day: dt.date, earliest: dt.date | None = None) -> list[dt.date]:
    """The HISTORY_DAYS days used to fit the supply curves for `day`.

    Normally the days just before `day`. When those reach back before `earliest` (the
    oldest day the data source serves), the window starts at `earliest` instead and may
    include days after `day`; `day` itself is never part of its own window.
    """
    start = day - dt.timedelta(days=C.HISTORY_DAYS)
    if earliest is not None and start < earliest:
        start = earliest
    out: list[dt.date] = []
    d = start
    while len(out) < C.HISTORY_DAYS:
        if d != day:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def _to_hourly(ts: np.ndarray, *arrays: np.ndarray):
    hours = ts - ts % 3600
    uh, inv = np.unique(hours, return_inverse=True)
    out = []
    for a in arrays:
        s = np.zeros((uh.size, *a.shape[1:]))
        np.add.at(s, inv, np.nan_to_num(a))
        n = np.bincount(inv, minlength=uh.size).reshape((-1,) + (1,) * (a.ndim - 1))
        out.append(s / n)
    return (uh, *out)


# ------------------------------------------------------------------------ inputs
def _zone_price_series(cache: dict, zone: str, days: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """Price history of `zone`: day-ahead source first, then Energy-Charts, then a proxy."""
    ts, vals = [], []
    for d in days:
        e = cache["np_prices"].get(d)
        if e and zone in e["a"]:
            ts += e["ts"]
            vals += e["a"][zone]
    t, v = np.array(ts, np.int64), _arr(vals)
    if np.isfinite(v).any():
        return t, v
    if zone in C.EC_DAY_PRICE:
        ts, vals = [], []
        for d in days:
            e = cache["ec_price"].get(C.EC_DAY_PRICE[zone], {}).get(d)
            if e and e["ts"]:
                ts += e["ts"]
                vals += e["p"]
        t, v = np.array(ts, np.int64), _arr(vals)
        if np.isfinite(v).any():
            return t, v
    if zone in C.PRICE_PROXY:
        return _zone_price_series(cache, C.PRICE_PROXY[zone], days)
    return t, v


def build_inputs(
    cache: dict,
    day: str,
    resolution: int = 900,
    de_full: bool = False,
    earliest: str | None = None,
) -> DayInputs:
    npp = cache["np_prices"].get(day)
    if not npp:
        raise ModelError(f"no day-ahead prices for {day}")
    ts = np.array(npp["ts"], np.int64)
    price = np.full((ts.size, Z), np.nan)
    for z in C.ALL_ZONES:
        price[:, ZI[z]] = _arr(npp["a"].get(z, [None] * ts.size))
        if z in C.EC_DAY_PRICE and not np.isfinite(price[:, ZI[z]]).any():
            st, sv = _zone_price_series(cache, z, [day])
            price[:, ZI[z]] = _asof(st, sv, ts)
    notes: list[str] = []
    for z, proxy in C.PRICE_PROXY.items():
        if not np.isfinite(price[:, ZI[z]]).any():
            price[:, ZI[z]] = price[:, ZI[proxy]]
            notes.append(f"no price source for {z}; {proxy} price used")
    for z in C.OUTER_ZONES:
        if not np.isfinite(price[:, ZI[z]]).any():
            price[:, ZI[z]] = price[:, ZI["GER"]]
            notes.append(f"no price for {z}; German price used")
    price = _fill(price)
    if not np.isfinite(price).all():
        raise ModelError(f"incomplete prices for {day}")

    fl = cache["np_flows"].get(day)
    if not fl or not fl.get("ts"):
        raise ModelError(f"no day-ahead flows for {day}")
    fts = np.array(fl["ts"], np.int64)
    flows = np.zeros((ts.size, len(C.BORDER_LIST)))
    for j, (a, b) in enumerate(C.BORDER_LIST):
        v = fl["b"].get(f"{a}|{b}")
        if v is not None:
            flows[:, j] = np.nan_to_num(_asof(fts, _arr(v), ts, tol=0))

    if resolution == 3600 and ts.size > 1 and ts[1] - ts[0] < 3600:
        ts, price, flows = _to_hourly(ts, price, flows)
    res = int(ts[1] - ts[0]) if ts.size > 1 else resolution
    netpos = np.zeros((ts.size, Z))
    for j, (a, b) in enumerate(C.BORDER_LIST):
        netpos[:, ZI[a]] += flows[:, j]
        netpos[:, ZI[b]] -= flows[:, j]

    hist = [
        d.isoformat()
        for d in calibration_days(
            dt.date.fromisoformat(day), dt.date.fromisoformat(earliest) if earliest else None
        )
    ]
    fitted: dict[str, curves.Curve] = {}
    vre_now: dict[str, float] = {}
    for c, cfg in C.COUNTRIES.items():
        zones = [z for z, s in cfg["shares"].items() if s > 0]
        w = np.array([cfg["shares"][z] for z in zones])
        pts, pdisp, pvre = [], [], []
        for d in hist:
            e = cache["ec_power"].get(c, {}).get(d)
            if e and e["ts"]:
                pts += e["ts"]
                pdisp += e["disp"]
                pvre += e["vre"]
        pts_a = np.array(pts, np.int64)
        ref = np.zeros(pts_a.size)
        for z, wz in zip(zones, w, strict=True):
            st, sv = _zone_price_series(cache, z, hist)
            ref = ref + wz * _asof(st, sv, pts_a)
        ref = ref / w.sum()
        try:
            fitted[c] = curves.fit(ref, _arr(pdisp))
            v = _arr(pvre)
            v = v[np.isfinite(v)]
            vre_now[c] = float(v[-192:].mean()) if v.size else 0.0
        except ValueError:
            allp = np.concatenate([_zone_price_series(cache, z, hist)[1] for z in zones])
            med = float(np.nanmedian(allp)) if np.isfinite(allp).any() else 80.0
            cap = C.FALLBACK_FLEX_MW.get(c, 0.15 * sum(cfg["load"].values()))
            fitted[c] = curves.fallback(cap, med)
            vre_now[c] = 0.25 * sum(cfg["load"].values())
            notes.append(f"{c}: parametric supply curve (no generation data)")

    inp = DayInputs(day, ts, res, price, flows, netpos, fitted, vre_now, notes=notes)
    if de_full:
        inp.de_full = _de_full_inputs(cache, day, ts, hist)
    return inp


def _de_full_inputs(cache: dict, day: str, ts: np.ndarray, hist: list[str]) -> dict[str, Any]:
    inst = cache.get("de_installed")
    if not inst:
        raise ModelError("German installed capacity not available")
    years = inst["years"]
    year = min(int(day[:4]), max(years))
    iy, i10 = years.index(year), years.index(2010)
    col = inst["types"]
    red = np.zeros(ts.size)
    fc = cache["de_forecast"].get(day, {})
    for name, ptype in C.DE_VRE_COLUMNS:
        now, then = col[name][iy], col[name][i10]
        e = fc.get(ptype)
        if not e or not e["ts"] or not now:
            raise ModelError(f"German {ptype} forecast not available for {day}")
        series = _asof(np.array(e["ts"], np.int64), _arr(e["v"]), ts)
        red += np.nan_to_num(series) * max(0.0, 1.0 - then / now)
    coal_now = sum(col[c][iy] or 0 for c in C.DE_COAL_COLUMNS)
    coal_2010 = sum(col[c][i10] or 0 for c in C.DE_COAL_COLUMNS)
    _, ger = _zone_price_series(cache, "GER", hist)
    med = float(np.nanmedian(ger)) if np.isfinite(ger).any() else 100.0
    return {
        "vre_reduction": red,
        "coal_mw": max(0.0, coal_2010 - coal_now) * 1000.0 * C.COAL_AVAILABILITY,
        "coal_range": (C.COAL_BID_RANGE[0] * med, C.COAL_BID_RANGE[1] * med),
    }


# ------------------------------------------------------------------------ curves per zone
def ns_matrix(inp: DayInputs, zone: str, blocks=(), vre_reduction=None, coal=None) -> np.ndarray:
    """Net supply NS(P) on GRID for every MTU: [T, len(GRID)], non-decreasing in P."""
    c = C.ZONE_COUNTRY[zone]
    cfg = C.COUNTRIES[c]
    share, load = cfg["shares"][zone], cfg["load"][zone]
    vre_z = inp.vre_now[c] * cfg["vre"][zone]
    e = (C.DEMAND_ELASTICITY + C.MIN_FLEX_SLOPE) * load / 100.0
    pobs = inp.price[:, ZI[zone]][:, None]
    curve = inp.curves[c]

    def raw(P):
        return (
            share * curve(P)
            + e * np.clip(P - pobs, -200.0, 300.0)
            - vre_z * np.clip(-P / 10.0, 0.0, 1.0)
        )

    ns = raw(GRID[None, :]) - raw(pobs) + inp.netpos[:, ZI[zone]][:, None]
    for mw, bid in blocks:
        ns = ns + mw * np.clip((GRID - (bid - 1.0)) / 2.0, 0.0, 1.0)[None, :]
    if vre_reduction is not None:
        ns = ns - vre_reduction[:, None] * np.clip((GRID + 10.0) / 10.0, 0.0, 1.0)[None, :]
    if coal is not None:
        mw, (pa, pb) = coal
        ns = ns + mw * np.clip((GRID - pa) / max(pb - pa, 1.0), 0.0, 1.0)[None, :]
    return np.maximum.accumulate(ns, axis=1)


def remove_cables(lo: np.ndarray, hi: np.ndarray, cut: dict) -> tuple[np.ndarray, np.ndarray]:
    """Scale each listed border's limits down by the share of its capacity that is removed.

    cut: border -> MW removed (both directions). The share is taken of the border's typical
    NTC in each direction, so a border's limit today (which may be reduced by an outage or by
    congestion) shrinks in the same proportion. A border whose whole capacity is removed is 0.
    """
    lo, hi = lo.copy(), hi.copy()
    for j, (border, (ab, ba)) in enumerate(C.BORDERS.items()):
        mw = cut.get(border)
        if not mw:
            continue
        f_ab = max(0.0, ab - mw) / ab if ab else 0.0
        f_ba = max(0.0, ba - mw) / ba if ba else 0.0
        for arr in (lo, hi):
            col = arr[:, j]
            arr[:, j] = np.where(col > 0, col * f_ab, col * f_ba)
    return lo, hi


def capacities(inp: DayInputs, mode: str) -> tuple[np.ndarray, np.ndarray]:
    """Lower/upper flow bounds [T, B] for each border (positive = a -> b)."""
    T, B = inp.flows.shape
    lo, hi = np.zeros((T, B)), np.zeros((T, B))
    for j, ((a, b), (ab, ba)) in enumerate(C.BORDERS.items()):
        f = inp.flows[:, j]
        hi[:, j] = np.maximum(ab, np.clip(f, 0, None))
        lo[:, j] = -np.maximum(ba, np.clip(-f, 0, None))
        if mode == "ntc":
            continue
        dp = inp.price[:, ZI[b]] - inp.price[:, ZI[a]]
        cab, cba = dp > 0.5, dp < -0.5
        hi[cab, j] = np.clip(f[cab], 0, None)
        lo[cba, j] = np.clip(f[cba], None, 0)
        adverse = (cab & (f < -1)) | (cba & (f > 1))
        lo[adverse, j] = hi[adverse, j] = f[adverse]
    return lo, hi


# ------------------------------------------------------------------------ clearing
# A tiny cost per MWh moved across a border. Without it, flows around loops in the grid
# are not unique (any split with the same prices is optimal) and the flow map would jump
# between equivalent solutions. It shifts prices by far less than their 0.01 rounding.
FLOW_COST = 1e-4


def clear(
    inp: DayInputs, ns: list[np.ndarray], lo: np.ndarray, hi: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Clear every MTU. ns: per zone [T, G] net supply.

    Returns prices [T, Z] and border flows [T, B] (positive = a -> b, MW).
    """
    T = inp.ts.size
    B = len(C.BORDER_LIST)
    a_idx = np.array([ZI[a] for a, _ in C.BORDER_LIST])
    b_idx = np.array([ZI[b] for _, b in C.BORDER_LIST])
    out = np.zeros((T, Z))
    flows = np.zeros((T, B))
    for t in range(T):
        rows, cols, data, costs, ub = [], [], [], [], []
        n = 0
        rhs = np.zeros(Z)
        for zi in range(Z):
            steps = np.diff(ns[zi][t])
            k = np.nonzero(steps > 1e-6)[0]
            rows.append(np.full(k.size, zi))
            cols.append(np.arange(n, n + k.size))
            data.append(np.ones(k.size))
            costs.append(MID[k])
            ub.append(steps[k])
            n += k.size
            rhs[zi] = -ns[zi][t, 0]
        # load shedding (+1, at SHED_PRICE) and supply dumping (-1, at DUMP_PRICE) per zone
        zr = np.arange(Z)
        rows += [zr, zr]
        cols += [np.arange(n, n + Z), np.arange(n + Z, n + 2 * Z)]
        data += [np.ones(Z), -np.ones(Z)]
        costs += [np.full(Z, SHED_PRICE), np.full(Z, -DUMP_PRICE)]
        ub += [np.full(Z, np.inf), np.full(Z, np.inf)]
        n += 2 * Z
        nx = n
        # flow = forward - backward; each part is +1 at its receiving zone, -1 at its sender
        fwd = np.arange(nx, nx + B)
        bwd = np.arange(nx + B, nx + 2 * B)
        rows += [b_idx, a_idx, a_idx, b_idx]
        cols += [fwd, fwd, bwd, bwd]
        data += [np.ones(B), -np.ones(B), np.ones(B), -np.ones(B)]
        A = sparse.csr_matrix(
            (np.concatenate(data), (np.concatenate(rows), np.concatenate(cols))),
            shape=(Z, nx + 2 * B),
        )
        c = np.concatenate([*costs, np.full(2 * B, FLOW_COST)])  # prices are the duals
        f_lo = np.r_[np.clip(lo[t], 0, None), np.clip(-hi[t], 0, None)]
        f_hi = np.r_[np.clip(hi[t], 0, None), np.clip(-lo[t], 0, None)]
        bounds = np.column_stack([np.r_[np.zeros(nx), f_lo], np.r_[np.concatenate(ub), f_hi]])
        res = linprog(c, A_eq=A, b_eq=rhs, bounds=bounds, method="highs")
        if res.status != 0:
            raise ModelError(f"market clearing failed at MTU {t}: {res.message}")
        out[t] = res.eqlin.marginals
        flows[t] = res.x[nx : nx + B] - res.x[nx + B :]
    return out, flows


# ------------------------------------------------------------------------ scenarios
def scenario_specs(opt: Options) -> dict[str, dict[str, Any]]:
    av, b = opt.availability, C.NUCLEAR_BID
    se = sum(C.SE_CLOSED_EXCL_BARSEBACK.values()) * av
    bb = sum(C.SE_BARSEBACK.values()) * av
    de = sum(C.DE_CLOSED_SINCE_2010.values()) * av
    specs = {
        "s1": {"blocks": {"SE3": [(se, b)]}},
        "s2": {"blocks": {"SE3": [(se, b)], "GER": [(de, b)]}},
        "s3": {"blocks": {"SE3": [(se, b)], "SE4": [(bb, b)], "GER": [(de, b)]}},
        "s2_full": {"blocks": {"SE3": [(se, b)], "GER": [(de, b)]}, "de_full": True},
        "s3_full": {
            "blocks": {"SE3": [(se, b)], "SE4": [(bb, b)], "GER": [(de, b)]},
            "de_full": True,
        },
        "s4": {
            "blocks": {"SE3": [(se, b)], "SE4": [(bb, b)], "GER": [(de, b)]},
            "cables_removed": {k: v[2] for k, v in C.CABLES_SINCE_2010.items()},
        },
    }
    return {k: specs[k] for k in opt.scenarios}


def _solve(inp: DayInputs, spec: dict[str, Any], lo, hi) -> tuple[np.ndarray, np.ndarray]:
    ns = []
    for z in C.ALL_ZONES:
        kw: dict[str, Any] = {"blocks": spec.get("blocks", {}).get(z, ())}
        if z == "GER" and spec.get("de_full"):
            if inp.de_full is None:
                raise ModelError("'no Energiewende' inputs missing")
            kw["vre_reduction"] = inp.de_full["vre_reduction"]
            kw["coal"] = (inp.de_full["coal_mw"], inp.de_full["coal_range"])
        ns.append(ns_matrix(inp, z, **kw))
    return clear(inp, ns, lo, hi)


def run(inp: DayInputs, opt: Options) -> dict[str, Any]:
    """Run base + scenarios. Returns a JSON-serialisable result for the report zones.

    Prices and border flows of a scenario are both "actual + (model scenario - model base)",
    so the model's own calibration error cancels out. Flows stay within the border limits.
    """
    lo, hi = capacities(inp, opt.border_mode)
    base, base_flows = _solve(inp, {}, lo, hi)
    rep = [ZI[z] for z in C.REPORT_ZONES]
    actual = inp.price[:, rep]
    calib = np.abs(base[:, rep] - actual).mean(axis=0)
    prices = {"actual": actual}
    flows = {"actual": inp.flows}
    for name, spec in scenario_specs(opt).items():
        slo, shi = lo, hi
        if spec.get("cables_removed"):
            slo, shi = remove_cables(lo, hi, spec["cables_removed"])
        sp, sf = _solve(inp, spec, slo, shi)
        prices[name] = actual + (sp[:, rep] - base[:, rep])
        flows[name] = np.clip(inp.flows + (sf - base_flows), slo, shi)
    return {
        "day": inp.day,
        "resolution": inp.resolution,
        "ts": [int(t) for t in inp.ts],
        "zones": list(C.REPORT_ZONES),
        "prices": {k: np.round(v, 2).tolist() for k, v in prices.items()},
        "borders": [f"{a}|{b}" for a, b in C.BORDER_LIST],
        "flows": {k: np.rint(v).astype(int).tolist() for k, v in flows.items()},
        "calibration_error": {
            z: round(float(e), 2) for z, e in zip(C.REPORT_ZONES, calib, strict=True)
        },
        "curves": {c: v.source for c, v in inp.curves.items()},
        "options": {"availability": opt.availability, "border_mode": opt.border_mode},
        "notes": inp.notes,
        "computed_at": dt.datetime.now(CET).isoformat(timespec="seconds"),
    }
