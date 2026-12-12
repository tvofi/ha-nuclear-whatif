"""Empirical, monotone supply curves (numpy only)."""

from __future__ import annotations

import numpy as np


def isotonic(y: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Weighted pool-adjacent-violators: the best non-decreasing fit to y."""
    vals: list[float] = []
    wts: list[float] = []
    cnt: list[int] = []
    for yi, wi in zip(y.astype(float), w.astype(float), strict=True):
        vals.append(yi)
        wts.append(wi)
        cnt.append(1)
        while len(vals) > 1 and vals[-2] > vals[-1]:
            wsum = wts[-2] + wts[-1]
            v = (vals[-2] * wts[-2] + vals[-1] * wts[-1]) / wsum
            c = cnt[-2] + cnt[-1]
            vals[-2:], wts[-2:], cnt[-2:] = [v], [wsum], [c]
    return np.repeat(vals, cnt)


class Curve:
    """Monotone curve Q(p) given by knots (linear interpolation, flat outside)."""

    def __init__(self, p, q, source: str) -> None:
        self.p = np.asarray(p, float)
        self.q = np.asarray(q, float)
        self.source = source

    def __call__(self, price):
        return np.interp(price, self.p, self.q)

    def slope_at(self, price: float, dp: float = 10.0) -> float:
        return float((self(price + dp) - self(price - dp)) / (2 * dp))


def fit(price: np.ndarray, quantity: np.ndarray, bins: int = 24) -> Curve:
    """Fit Q(p) from paired observations by quantile binning + isotonic regression."""
    ok = np.isfinite(price) & np.isfinite(quantity)
    p, q = price[ok], quantity[ok]
    if p.size < 200:
        raise ValueError("not enough observations")
    order = np.argsort(p, kind="stable")
    p, q = p[order], q[order]
    chunks = np.array_split(np.arange(p.size), bins)
    bp = np.array([np.median(p[c]) for c in chunks])
    bq = np.array([np.median(q[c]) for c in chunks])
    bn = np.array([c.size for c in chunks], float)
    # merge bins with identical median price
    up, inv = np.unique(bp, return_inverse=True)
    mq = np.array([np.average(bq[inv == i], weights=bn[inv == i]) for i in range(up.size)])
    mn = np.array([bn[inv == i].sum() for i in range(up.size)])
    iq = isotonic(mq, mn)
    qmin, qmax = np.quantile(q, 0.01), np.quantile(q, 0.99)
    lo_p = min(up[0] - 30.0, -10.0)
    hi_p = max(up[-1] * 1.5, up[-1] + 100.0)
    knots_p = np.r_[-500.0, lo_p, up, hi_p, 4000.0]
    base_lo, base_hi = min(iq[0], qmin), max(iq[-1], qmax)
    knots_q = np.r_[base_lo * 0.8, base_lo * 0.9, iq, base_hi * 1.08, base_hi * 1.15]
    keep = np.r_[True, np.diff(knots_p) > 0]
    return Curve(knots_p[keep], np.maximum.accumulate(knots_q[keep]), "empirical")


def fallback(cap_mw: float, median_price: float) -> Curve:
    m = max(float(median_price), 30.0)
    return Curve(
        [-500.0, 0.5 * m, 1.8 * m, 4000.0], [0.0, 0.0, cap_mw, cap_mw * 1.05], "parametric"
    )
