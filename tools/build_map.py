#!/usr/bin/env python3
"""Build the map card's zone outlines from Natural Earth (public domain).

    pip install shapely>=2.1
    python tools/build_map.py ne_10m_admin_0_countries.geojson \\
        ne_10m_admin_1_states_provinces.geojson

The GeoJSON files come from https://github.com/nvkelso/natural-earth-vector (geojson/).
Bidding zones are approximated by merging whole counties/regions, so the outlines are
schematic: real zone borders do not follow county lines everywhere.

Writes custom_components/nuclear_whatif/frontend/map-geometry.js.
"""

from __future__ import annotations

import json
import math
import pathlib
import sys

import shapely
from shapely.geometry import box, shape
from shapely.ops import polylabel, unary_union

OUT = (
    pathlib.Path(__file__).resolve().parents[1]
    / "custom_components/nuclear_whatif/frontend/map-geometry.js"
)

# Admin-1 regions -> bidding zone (Natural Earth names).
ADMIN1 = {
    "SWE": {
        "SE1": ["Norrbotten"],
        "SE2": ["Västerbotten", "Jämtland", "Västernorrland", "Gävleborg"],
        "SE4": ["Skåne", "Blekinge", "Kronoberg", "Halland"],
        "SE3": "*",
    },
    "NOR": {
        "NO4": ["Nordland", "Troms", "Finnmark"],
        "NO3": ["Møre og Romsdal", "Sør-Trøndelag", "Nord-Trøndelag"],
        "NO5": ["Hordaland", "Sogn og Fjordane"],
        "NO2": ["Telemark", "Aust-Agder", "Vest-Agder", "Rogaland"],
        "NO1": "*",
    },
    "DNK": {"DK2": ["Sjaælland", "Hovedstaden"], "DK1": "*"},
}
# Whole countries (ADM0_A3) -> zone.
COUNTRY_ZONES = {
    "FIN": "FI",
    "ALD": "FI",  # Åland
    "EST": "EE",
    "LVA": "LV",
    "LTU": "LT",
    "DEU": "GER",
    "LUX": "GER",
    "POL": "PL",
    "NLD": "NL",
}
# Coupled neighbours that are modelled but not reported: drawn as context, flows end there.
OUTER = {"FRA": "FR", "BEL": "BE", "AUT": "AT", "CZE": "CEPS", "SVK": "SK"}
# Further land shown for orientation only.
LAND = ["GBR", "IRL", "CHE", "LIE", "RUS", "BLR", "UKR", "HUN", "SVN", "ITA", "HRV", "IMN"]

LON0, LAT0 = 15.0, 60.0
WIDTH = 1000.0
# Label anchors that read better than the pole of inaccessibility (lon, lat).
LABEL_LONLAT = {
    "SE1": (20.3, 66.9),
    "SE2": (16.3, 63.6),
    "SE3": (15.0, 59.4),
    "SE4": (14.0, 56.4),
    "NO1": (10.5, 60.5),
    "NO2": (7.6, 59.0),
    "NO3": (10.6, 63.0),
    "NO4": (15.4, 67.4),
    "NO5": (6.4, 61.0),
    "FI": (26.0, 63.0),
    "DK1": (9.1, 56.2),
    "DK2": (11.9, 55.4),
    "EE": (25.7, 58.7),
    "LV": (25.0, 56.85),
    "LT": (23.9, 55.3),
    "GER": (10.3, 51.3),
    "PL": (19.3, 52.1),
    "NL": (5.6, 52.3),
    "FR": (4.3, 48.3),
    "BE": (4.6, 50.6),
    "AT": (14.3, 47.6),
    "CEPS": (15.4, 49.8),
    "SK": (19.4, 48.7),
}


def laea(lon: float, lat: float) -> tuple[float, float]:
    """Lambert azimuthal equal-area projection centred on (LON0, LAT0), unit sphere."""
    l, p = math.radians(lon - LON0), math.radians(lat)
    p0 = math.radians(LAT0)
    k = math.sqrt(2 / (1 + math.sin(p0) * math.sin(p) + math.cos(p0) * math.cos(p) * math.cos(l)))
    x = k * math.cos(p) * math.sin(l)
    y = k * (math.cos(p0) * math.sin(p) - math.sin(p0) * math.cos(p) * math.cos(l))
    return x, -y


def project(geom):
    return shapely.transform(geom, lambda a: _proj_array(a))


def _proj_array(a):
    import numpy as np

    return np.array([laea(x, y) for x, y in a])


def main(countries_path: str, admin1_path: str) -> None:
    countries = json.loads(pathlib.Path(countries_path).read_text())["features"]
    admin1 = json.loads(pathlib.Path(admin1_path).read_text())["features"]
    parts: dict[str, list] = {}
    for f in admin1:
        p = f["properties"]
        rules = ADMIN1.get(p["adm0_a3"])
        if not rules or p["name"] in ("Svalbard", "Bouvet Island", "Jan Mayen"):
            continue
        zone = next((z for z, names in rules.items() if names != "*" and p["name"] in names), None)
        zone = zone or next(z for z, names in rules.items() if names == "*")
        parts.setdefault(zone, []).append(shape(f["geometry"]))
    outer: dict[str, list] = {}
    land: list = []
    for f in countries:
        a3 = f["properties"]["ADM0_A3"]
        g = shape(f["geometry"])
        if a3 in COUNTRY_ZONES:
            parts.setdefault(COUNTRY_ZONES[a3], []).append(g)
        elif a3 in OUTER:
            outer.setdefault(OUTER[a3], []).append(g)
        elif a3 in LAND:
            land.append(g)
    # Keep the mainland part of the map (drops Svalbard, overseas territories etc.)
    clip = box(1.5, 45.6, 33.5, 71.6)
    zones = {z: project(unary_union(g).intersection(clip)) for z, g in parts.items()}
    outers = {z: project(unary_union(g).intersection(clip)) for z, g in outer.items()}
    landg = project(unary_union(land).intersection(box(-6, 44, 40, 72)))

    allg = unary_union([*zones.values(), *outers.values()])
    minx, miny, maxx, maxy = allg.bounds
    pad = 0.012
    minx, miny, maxx, maxy = minx - pad, miny - pad, maxx + pad, maxy + pad
    scale = WIDTH / (maxx - minx)
    height = (maxy - miny) * scale

    def to_view(g):
        return shapely.transform(g, lambda a: (a - [minx, miny]) * scale)

    view = box(0, 0, WIDTH, height)
    names = list(zones) + list(outers)
    geoms = [to_view(g) for g in [*zones.values(), *outers.values()]]
    # coverage_simplify keeps shared borders shared, so neighbouring zones stay gap-free
    simple = shapely.coverage_simplify(geoms, tolerance=1.3)
    land_v = shapely.simplify(to_view(landg).intersection(view.buffer(40)), 1.5)

    def path(g) -> str:
        polys = getattr(g, "geoms", [g])
        out = []
        for poly in polys:
            if poly.geom_type != "Polygon" or poly.area < 2.0:
                continue
            for ring in [poly.exterior, *poly.interiors]:
                pts = list(ring.coords)[:-1]
                out.append("M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + "Z")
        return "".join(out)

    def label(code: str, g) -> list[float]:
        if code in LABEL_LONLAT:
            x, y = laea(*LABEL_LONLAT[code])
            return [round((x - minx) * scale, 1), round((y - miny) * scale, 1)]
        big = max(getattr(g, "geoms", [g]), key=lambda p: p.area)
        pt = polylabel(big, 0.5)
        return [round(pt.x, 1), round(pt.y, 1)]

    data = {
        "width": WIDTH,
        "height": round(height, 1),
        "zones": {},
        "outer": {},
        "land": path(land_v),
    }
    for name, g in zip(names, simple, strict=True):
        key = "zones" if name in zones else "outer"
        data[key][name] = {"d": path(g), "label": label(name, g)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        "// Generated by tools/build_map.py from Natural Earth (public domain).\n"
        "// Bidding zones are approximated by whole counties and are schematic.\n"
        f"export const GEOMETRY = {json.dumps(data, separators=(',', ':'))};\n"
    )
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KiB), {WIDTH:.0f}x{height:.0f}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
