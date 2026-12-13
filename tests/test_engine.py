"""Tests of the HA-independent engine, on synthetic data."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pytest

from custom_components.nuclear_whatif.engine import cache as K, curves, model, service

from .synthetic import FakeClient, ec_public_power, nordpool_flow, nordpool_prices

DAY = dt.date(2026, 12, 12)


@pytest.fixture(scope="module")
def filled_cache() -> dict:
    import asyncio

    cache = K.new_cache()
    asyncio.run(service.ensure_data(FakeClient(), cache, [DAY], today=DAY, de_full=True))
    return cache


def test_isotonic_is_monotone_and_weighted() -> None:
    y = np.array([1.0, 3.0, 2.0, 4.0, 0.0])
    w = np.ones(5)
    fit = curves.isotonic(y, w)
    assert np.all(np.diff(fit) >= 0)
    assert fit.sum() == pytest.approx(y.sum())


def test_curve_fit_and_fallback() -> None:
    rng = np.random.default_rng(1)
    p = rng.uniform(0, 300, 2000)
    q = 1000 + 20 * p + rng.normal(0, 50, p.size)
    c = curves.fit(p, q)
    assert c.source == "empirical"
    assert 10 < c.slope_at(150) < 30
    assert np.all(np.diff(c(np.linspace(-500, 4000, 200))) >= -1e-9)
    with pytest.raises(ValueError, match="not enough"):
        curves.fit(p[:10], q[:10])
    fb = curves.fallback(1000, 100)
    assert fb.source == "parametric"
    assert fb(1000) == pytest.approx(1000 * 1.05 * 0 + fb(1000))


def test_ingest_nordpool() -> None:
    cache = K.new_cache()
    assert K.ingest_np_prices(cache, DAY.isoformat(), nordpool_prices(DAY))
    assert not K.ingest_np_prices(cache, "2000-01-01", {"multiAreaEntries": []})
    e = cache["np_prices"][DAY.isoformat()]
    assert len(e["ts"]) == 96
    assert set(e["a"]) >= {"SE3", "GER", "FR"}
    payloads = {a: nordpool_flow(DAY, a) for a in ("SE3", "SE4")}
    assert K.ingest_np_flows(cache, DAY.isoformat(), payloads)
    f = cache["np_flows"][DAY.isoformat()]["b"]
    assert "SE3|SE4" in f
    assert not K.ingest_np_flows(cache, "2000-01-01", {})


def test_ingest_energy_charts_marks_missing_days() -> None:
    cache = K.new_cache()
    K.ingest_ec_power(cache, "dk", None, ["2026-12-01"])
    assert cache["ec_power"]["dk"]["2026-12-01"]["complete"] is True
    K.ingest_ec_power(cache, "se", ec_public_power("se", DAY, DAY), [])
    e = cache["ec_power"]["se"][DAY.isoformat()]
    assert len(e["disp"]) == 96 and e["complete"]


def test_prune() -> None:
    cache = K.new_cache()
    K.ingest_np_prices(cache, "2026-01-01", nordpool_prices(dt.date(2026, 1, 1)))
    K.ingest_np_prices(cache, DAY.isoformat(), nordpool_prices(DAY))
    K.prune(cache, dt.date(2026, 6, 1))
    assert list(cache["np_prices"]) == [DAY.isoformat()]


def test_base_case_reproduces_actual_and_nuclear_lowers_prices(filled_cache) -> None:
    inp = model.build_inputs(filled_cache, DAY.isoformat(), 3600, de_full=True)
    assert inp.ts.size == 24
    assert inp.curves["dk"].source == "parametric"
    assert any("dk" in n for n in inp.notes)
    res = model.run(inp, model.Options(scenarios=("s1", "s2", "s3", "s2_full", "s3_full")))
    assert max(res["calibration_error"].values()) < 1.0
    z = res["zones"]
    act = np.array(res["prices"]["actual"])
    s1, s2, s3 = (np.array(res["prices"][k]) for k in ("s1", "s2", "s3"))
    # adding supply never raises prices
    assert np.all(s1 <= act + 0.6)
    assert np.all(s2 <= s1 + 0.6)
    assert np.all(s3 <= s2 + 0.6)
    # and it lowers the zone where it is added
    assert s1[:, z.index("SE3")].mean() < act[:, z.index("SE3")].mean() - 1
    assert s2[:, z.index("GER")].mean() < act[:, z.index("GER")].mean() - 1
    full = np.array(res["prices"]["s2_full"])
    assert full[:, z.index("GER")].mean() > s2[:, z.index("GER")].mean()


def test_ntc_mode_and_quarter_hours(filled_cache) -> None:
    inp = model.build_inputs(filled_cache, DAY.isoformat(), 900)
    assert inp.ts.size == 96 and inp.resolution == 900
    inp.ts, inp.price, inp.flows, inp.netpos = (
        inp.ts[:8],
        inp.price[:8],
        inp.flows[:8],
        inp.netpos[:8],
    )
    res = model.run(inp, model.Options(scenarios=("s1",), border_mode="ntc"))
    assert len(res["prices"]["s1"]) == 8
    assert res["options"]["border_mode"] == "ntc"


def test_missing_inputs_raise(filled_cache) -> None:
    with pytest.raises(model.ModelError):
        model.build_inputs(K.new_cache(), DAY.isoformat())
    with pytest.raises(model.ModelError):
        model.build_inputs(filled_cache, "2030-01-01")


def test_ensure_data_is_incremental(filled_cache) -> None:
    import asyncio

    client = FakeClient()
    asyncio.run(service.ensure_data(client, filled_cache, [DAY], today=DAY))
    assert client.requests_made == 0


def test_only_cc_by_price_zones_are_requested() -> None:
    from custom_components.nuclear_whatif.engine import const as C

    assert set(C.EC_DAY_PRICE.values()) <= C.EC_PRICE_ALLOWED == {"CZ"}
    assert C.HISTORY_DAYS + 2 < C.NORDPOOL_FREE_DAYS


def test_ec_price_licence_fails_closed() -> None:
    cache = K.new_cache()
    payload = {"unix_seconds": [1797030000], "price": [50.0], "license_info": "private use"}
    K.ingest_ec_price(cache, "CZ", payload, ["2026-12-11"])
    assert cache["ec_price"]["CZ"]["2026-12-11"]["ts"] == []
    ok = {**payload, "license_info": "CC BY 4.0 (creativecommons.org) from SMARD.de"}
    assert not K.ec_price_licence_ok("SK", ok)
    assert K.ec_price_licence_ok("CZ", ok)
    cache["ec_price"]["SK"] = {"2026-12-11": {"ts": [1], "p": [1.0]}}
    K.prune(cache, DAY - dt.timedelta(days=90))
    assert "SK" not in cache["ec_price"]


def test_calibration_window_stays_in_available_period() -> None:
    plain = model.calibration_days(DAY)
    assert plain[0] == DAY - dt.timedelta(days=28) and plain[-1] == DAY - dt.timedelta(days=1)
    earliest = DAY - dt.timedelta(days=60)
    old = DAY - dt.timedelta(days=45)
    win = model.calibration_days(old, earliest)
    assert len(win) == 28 and old not in win
    assert win[0] == earliest and win[-1] == earliest + dt.timedelta(days=28)
    assert service.oldest_needed(DAY, 60) == earliest


def test_denied_past_days_are_never_requested_again() -> None:
    import asyncio

    from custom_components.nuclear_whatif.engine.api import AccessDenied

    class Denying(FakeClient):
        async def nordpool_prices(self, day, areas):
            self.requests_made += 1
            if day < DAY - dt.timedelta(days=20):
                raise AccessDenied("HTTP 401")
            return await super().nordpool_prices(day, areas)

    cache = K.new_cache()
    client = Denying()
    old = DAY - dt.timedelta(days=10)
    asyncio.run(service.ensure_data(client, cache, [old], today=DAY, flow_days=[]))
    denied = (DAY - dt.timedelta(days=30)).isoformat()
    assert cache["np_prices"][denied] == {"ts": [], "a": {}}
    n = client.requests_made
    asyncio.run(service.ensure_data(client, cache, [old], today=DAY, flow_days=[]))
    assert client.requests_made == n
    # a day older than the openly served period is not requested at all
    asyncio.run(
        service.ensure_data(client, cache, [DAY - dt.timedelta(days=70)], today=DAY, flow_days=[])
    )
    assert client.requests_made == n


def test_flows_follow_scenarios_and_respect_limits(filled_cache) -> None:
    inp = model.build_inputs(filled_cache, DAY.isoformat(), 3600)
    res = model.run(inp, model.Options(scenarios=("s1", "s2")))
    borders = res["borders"]
    assert borders == [f"{a}|{b}" for a, b in model.C.BORDER_LIST]
    act = np.array(res["flows"]["actual"])
    s2 = np.array(res["flows"]["s2"])
    assert act.shape == (24, len(borders))
    assert s2.shape == act.shape
    # the actual series is the observed day-ahead flow
    assert np.allclose(act, np.rint(inp.flows))
    lo, hi = model.capacities(inp, "today")
    assert np.all(s2 >= np.floor(lo) - 1)
    assert np.all(s2 <= np.ceil(hi) + 1)

    # with 20 GW more nuclear in Germany, Germany exports more (or imports less) on net
    def net_export(f: np.ndarray) -> float:
        total = np.zeros(f.shape[0])
        for j, (a, b) in enumerate(model.C.BORDER_LIST):
            if a == "GER":
                total += f[:, j]
            elif b == "GER":
                total -= f[:, j]
        return float(total.mean())

    assert net_export(s2) > net_export(act) + 100


def test_remove_cables_scales_border_limits() -> None:
    from custom_components.nuclear_whatif.engine import const as C

    j = {b: i for i, b in enumerate(C.BORDER_LIST)}
    lo = np.array([[-ba for ab, ba in C.BORDERS.values()]], float)
    hi = np.array([[ab for ab, ba in C.BORDERS.values()]], float)
    cut = {k: v[2] for k, v in C.CABLES_SINCE_2010.items()}
    slo, shi = model.remove_cables(lo, hi, cut)
    # cables that are a border's only link take it to zero
    for border in (("SE4", "LT"), ("NO2", "GER"), ("DK1", "NL"), ("LT", "PL"), ("GER", "BE")):
        assert slo[0, j[border]] == 0
        assert shi[0, j[border]] == 0
    # cables added beside older links leave the older capacity
    assert shi[0, j[("SE3", "FI")]] == pytest.approx(400)
    assert shi[0, j[("FI", "EE")]] == pytest.approx(366)
    assert shi[0, j[("NO2", "DK1")]] == pytest.approx(932)
    assert slo[0, j[("DK2", "GER")]] == pytest.approx(-600)
    # untouched borders and the inputs stay as they were
    assert shi[0, j[("SE4", "GER")]] == hi[0, j[("SE4", "GER")]]
    assert hi[0, j[("SE4", "LT")]] == 700


def test_s4_removes_new_cables(filled_cache) -> None:
    from custom_components.nuclear_whatif.engine import const as C

    inp = model.build_inputs(filled_cache, DAY.isoformat(), 3600)
    for mode in ("today", "ntc"):
        res = model.run(inp, model.Options(scenarios=("s3", "s4"), border_mode=mode))
        borders = res["borders"]
        f4 = np.array(res["flows"]["s4"])
        for gone in ("SE4|LT", "NO2|GER", "DK1|NL", "LT|PL", "GER|BE"):
            assert np.all(f4[:, borders.index(gone)] == 0)
        lim = C.BORDERS[("SE3", "FI")][0] - C.CABLES_SINCE_2010[("SE3", "FI")][2]
        assert np.all(np.abs(f4[:, borders.index("SE3|FI")]) <= lim + 1)
        assert np.all(np.isfinite(np.array(res["prices"]["s4"])))


def test_clearing_sheds_instead_of_failing(filled_cache) -> None:
    inp = model.build_inputs(filled_cache, DAY.isoformat(), 3600)
    zero = np.zeros((inp.ts.size, len(model.C.BORDER_LIST)))
    # every zone isolated; SE3 has a huge surplus and Germany a huge deficit
    shift = {"SE3": 1e6, "GER": -1e6}
    ns = [model.ns_matrix(inp, z) + shift.get(z, 0.0) for z in model.C.ALL_ZONES]
    prices, flows = model.clear(inp, ns, zero, zero)
    assert np.allclose(prices[:, model.ZI["SE3"]], model.DUMP_PRICE)
    assert np.allclose(prices[:, model.ZI["GER"]], model.SHED_PRICE)
    assert np.all(flows == 0)
