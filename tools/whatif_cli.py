#!/usr/bin/env python3
"""Command-line runner for the what-if engine (no Home Assistant needed).

    python tools/whatif_cli.py --date 2026-12-12 [--scenarios s1,s2,s3] [--borders ntc]

Raw provider responses are cached in ./.whatif_cache.json on YOUR machine only.
For private, non-commercial use; see DISCLAIMER.md.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import pathlib
import sys

import aiohttp

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "custom_components"))

from nuclear_whatif.engine import (
    cache as K,
    const as C,
    model,
    service,
)
from nuclear_whatif.engine.api import DataClient

UA = "nuclear-whatif-cli (+https://github.com/tvofi-seat-author/ha-nuclear-whatif)"


async def fetch(cache: dict, day: dt.date, de_full: bool) -> None:
    today = dt.datetime.now(K.CET).date()
    async with aiohttp.ClientSession(trust_env=True) as session:
        client = DataClient(session, UA)
        await service.ensure_data(
            client,
            cache,
            [day],
            today=today,
            de_full=de_full,
            progress=lambda m: print("  fetching", m, file=sys.stderr),
        )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--date", default=dt.datetime.now(K.CET).date().isoformat())
    ap.add_argument("--scenarios", default="s1,s2,s3")
    ap.add_argument("--borders", choices=["today", "ntc"], default="today")
    ap.add_argument("--resolution", type=int, choices=[900, 3600], default=900)
    ap.add_argument("--cache", default=".whatif_cache.json")
    ap.add_argument("--json", help="write the full result to this file")
    a = ap.parse_args()
    day = dt.date.fromisoformat(a.date)
    scen = tuple(s.strip() for s in a.scenarios.split(",") if s.strip())
    de_full = any(s.endswith("_full") for s in scen)
    path = pathlib.Path(a.cache)
    cache = json.loads(path.read_text()) if path.exists() else K.new_cache()
    try:
        asyncio.run(fetch(cache, day, de_full))
    finally:
        path.write_text(json.dumps(cache, separators=(",", ":")))
    earliest = service.earliest_day(dt.datetime.now(K.CET).date()).isoformat()
    inp = model.build_inputs(
        cache, day.isoformat(), a.resolution, de_full=de_full, earliest=earliest
    )
    res = model.run(inp, model.Options(scenarios=scen, border_mode=a.borders))
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(res))
    keys = ["actual", *scen]
    print(
        f"\nDaily average €/MWh, {day} (borders={a.borders}; calibration error "
        f"<= {max(res['calibration_error'].values()):.2f})"
    )
    print("zone   " + "".join(f"{k:>10}" for k in keys))
    for i, z in enumerate(res["zones"]):
        vals = [sum(row[i] for row in res["prices"][k]) / len(res["ts"]) for k in keys]
        print(f"{z:<7}" + "".join(f"{v:10.1f}" for v in vals))
    for k in scen:
        print(f"  {k}: {C.SCENARIOS[k]}")


if __name__ == "__main__":
    main()
