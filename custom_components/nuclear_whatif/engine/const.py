"""Static model data: zones, borders, reactors and splitting shares.

All MW values are public, approximate figures. They are model assumptions,
not authoritative data.
"""

from __future__ import annotations

# Bidding zones whose prices are reported (data-portal area codes).
REPORT_ZONES: tuple[str, ...] = (
    "SE1",
    "SE2",
    "SE3",
    "SE4",
    "NO1",
    "NO2",
    "NO3",
    "NO4",
    "NO5",
    "FI",
    "DK1",
    "DK2",
    "EE",
    "LV",
    "LT",
    "GER",
    "PL",
    "NL",
)
# Coupled neighbours modelled with their own curves (not reported).
OUTER_ZONES: tuple[str, ...] = ("FR", "BE", "AT", "CEPS", "SK")
ALL_ZONES: tuple[str, ...] = REPORT_ZONES + OUTER_ZONES
# Zones whose day-ahead price is read from the Nord Pool data portal.
NORDPOOL_PRICE_AREAS: tuple[str, ...] = (*REPORT_ZONES, "FR", "BE", "AT")
# Zones whose day-ahead price is read from Energy-Charts (bidding-zone code).
# Only zones that Energy-Charts licenses as CC BY 4.0 may appear here: prices for many
# other zones (e.g. SE1-SE3, NO1, FI, the Baltics, SK) are "private and internal use only".
EC_PRICE_ALLOWED: frozenset[str] = frozenset({"CZ"})
EC_DAY_PRICE: dict[str, str] = {"CEPS": "CZ"}
# Zones without a price source of their own use a closely coupled neighbour's price.
PRICE_PROXY: dict[str, str] = {"SK": "CEPS"}

# Day-ahead flows are fetched per area; every border appears in both of its areas' answers.
# These 13 areas cover every border in BORDER_LIST (a minimum vertex cover, plus SE3 and NO2
# so that HVDC borders are read from the same side as before, as losses differ per side).
FLOW_AREAS: tuple[str, ...] = (
    "SE2", "SE3", "SE4", "NO1", "NO2", "NO4", "NO5", "FI", "DK1", "LV", "GER", "PL", "NL",
)  # fmt: skip

ALIASES: dict[str, str] = {"SE4 (SWL)": "SE4", "SE3 (SWL)": "SE3"}


# Country groups. A dispatchable supply curve is fitted per Energy-Charts country and split
# over its zones by `shares`. `load` = typical winter load (MW) per zone (scales elasticity).
# `vre` = share of the country's wind+solar located in each zone.
COUNTRIES: dict[str, dict[str, dict[str, float]]] = {
    "se": {
        "shares": {"SE1": 0.30, "SE2": 0.55, "SE3": 0.15, "SE4": 0.0},
        "vre": {"SE1": 0.12, "SE2": 0.38, "SE3": 0.35, "SE4": 0.15},
        "load": {"SE1": 1500, "SE2": 2300, "SE3": 12000, "SE4": 3500},
    },
    "no": {
        "shares": {"NO1": 0.08, "NO2": 0.36, "NO3": 0.13, "NO4": 0.16, "NO5": 0.27},
        "vre": {"NO1": 0.05, "NO2": 0.20, "NO3": 0.35, "NO4": 0.35, "NO5": 0.05},
        "load": {"NO1": 5800, "NO2": 5000, "NO3": 3600, "NO4": 2400, "NO5": 3400},
    },
    "fi": {"shares": {"FI": 1.0}, "vre": {"FI": 1.0}, "load": {"FI": 12000}},
    "dk": {
        "shares": {"DK1": 0.55, "DK2": 0.45},
        "vre": {"DK1": 0.75, "DK2": 0.25},
        "load": {"DK1": 2800, "DK2": 1900},
    },
    "ee": {"shares": {"EE": 1.0}, "vre": {"EE": 1.0}, "load": {"EE": 1100}},
    "lv": {"shares": {"LV": 1.0}, "vre": {"LV": 1.0}, "load": {"LV": 900}},
    "lt": {"shares": {"LT": 1.0}, "vre": {"LT": 1.0}, "load": {"LT": 1700}},
    "de": {"shares": {"GER": 1.0}, "vre": {"GER": 1.0}, "load": {"GER": 58000}},
    "pl": {"shares": {"PL": 1.0}, "vre": {"PL": 1.0}, "load": {"PL": 21000}},
    "nl": {"shares": {"NL": 1.0}, "vre": {"NL": 1.0}, "load": {"NL": 14000}},
    "fr": {"shares": {"FR": 1.0}, "vre": {"FR": 1.0}, "load": {"FR": 65000}},
    "be": {"shares": {"BE": 1.0}, "vre": {"BE": 1.0}, "load": {"BE": 11000}},
    "at": {"shares": {"AT": 1.0}, "vre": {"AT": 1.0}, "load": {"AT": 9000}},
    "cz": {"shares": {"CEPS": 1.0}, "vre": {"CEPS": 1.0}, "load": {"CEPS": 8500}},
    "sk": {"shares": {"SK": 1.0}, "vre": {"SK": 1.0}, "load": {"SK": 3500}},
}
ZONE_COUNTRY: dict[str, str] = {z: c for c, cfg in COUNTRIES.items() for z in cfg["shares"]}

# Flexible capacity (MW) assumed where Energy-Charts has no generation data.
FALLBACK_FLEX_MW: dict[str, float] = {"dk": 3500.0}

DISPATCHABLE_KEYS: tuple[str, ...] = (
    "hydro water reservoir",
    "hydro pumped storage",
    "fossil",
    "battery",
)
DISPATCHABLE_EXTRA: dict[str, tuple[str, ...]] = {
    "fr": ("nuclear",),
    "fi": ("hydro run-of-river",),
    "lv": ("hydro run-of-river",),
}
VRE_KEYS: tuple[str, ...] = ("wind", "solar")

# Typical NTCs in MW: (a, b): (a->b, b->a). Each MTU uses max(table, observed flow).
BORDERS: dict[tuple[str, str], tuple[float, float]] = {
    ("SE1", "SE2"): (3300, 3300),
    ("SE2", "SE3"): (7300, 7300),
    ("SE3", "SE4"): (6600, 2000),
    ("SE1", "FI"): (1500, 1100),
    ("SE3", "FI"): (1200, 1200),
    ("SE1", "NO4"): (600, 700),
    ("SE2", "NO4"): (300, 250),
    ("SE2", "NO3"): (1000, 600),
    ("SE3", "NO1"): (2145, 2095),
    ("SE3", "DK1"): (715, 740),
    ("SE4", "DK2"): (1300, 1700),
    ("SE4", "GER"): (615, 615),
    ("SE4", "PL"): (600, 600),
    ("SE4", "LT"): (700, 700),
    ("NO1", "NO2"): (3500, 2200),
    ("NO1", "NO3"): (500, 500),
    ("NO1", "NO5"): (600, 3900),
    ("NO2", "NO5"): (500, 600),
    ("NO3", "NO4"): (700, 1200),
    ("NO3", "NO5"): (500, 500),
    ("NO4", "FI"): (0, 0),
    ("NO2", "DK1"): (1632, 1632),
    ("NO2", "GER"): (1400, 1400),
    ("NO2", "NL"): (723, 723),
    ("FI", "EE"): (1016, 1016),
    ("EE", "LV"): (1000, 900),
    ("LV", "LT"): (1200, 1500),
    ("LT", "PL"): (500, 500),
    ("DK1", "DK2"): (590, 600),
    ("DK1", "GER"): (2500, 3000),
    ("DK1", "NL"): (700, 700),
    ("DK2", "GER"): (1000, 1000),
    ("GER", "NL"): (5000, 5000),
    ("GER", "PL"): (2000, 3000),
    ("GER", "FR"): (4800, 4800),
    ("GER", "BE"): (1000, 1000),
    ("GER", "AT"): (5000, 5000),
    ("GER", "CEPS"): (2500, 2500),
    ("PL", "CEPS"): (1000, 1000),
    ("PL", "SK"): (1700, 1700),
    ("NL", "BE"): (3400, 3400),
}
BORDER_LIST: tuple[tuple[str, str], ...] = tuple(BORDERS)

# Cross-border cables commissioned after 2010 on modelled borders: border -> (name, year, MW).
# Scenario S4 removes their share of the border's capacity. Cables to Great Britain (North Sea
# Link, Viking Link) are not here: GB is not modelled and its flows stay as they are today.
# The Great Belt link (DK1-DK2, 2010) is not after 2010 and is kept.
CABLES_SINCE_2010: dict[tuple[str, str], tuple[str, int, float]] = {
    ("SE3", "FI"): ("Fenno-Skan 2", 2011, 800),
    ("FI", "EE"): ("Estlink 2", 2014, 650),
    ("NO2", "DK1"): ("Skagerrak 4", 2014, 700),
    ("LT", "PL"): ("LitPol Link", 2015, 500),
    ("SE4", "LT"): ("NordBalt", 2016, 700),
    ("DK1", "NL"): ("COBRAcable", 2019, 700),
    ("NO2", "GER"): ("NordLink", 2020, 1400),
    ("DK2", "GER"): ("Kriegers Flak CGS", 2020, 400),
    ("GER", "BE"): ("ALEGrO", 2020, 1000),
}

# ---- Scenario capacity (net MW) ------------------------------------------------------
SE_CLOSED_EXCL_BARSEBACK: dict[str, float] = {  # SE3
    "Oskarshamn 1": 473,
    "Oskarshamn 2": 638,
    "Ringhals 1": 881,
    "Ringhals 2": 904,
}
SE_BARSEBACK: dict[str, float] = {"Barsebäck 1": 600, "Barsebäck 2": 600}  # SE4
DE_CLOSED_SINCE_2010: dict[str, float] = {
    "Biblis A": 1167,
    "Biblis B": 1240,
    "Neckarwestheim 1": 785,
    "Brunsbüttel": 771,
    "Isar 1": 878,
    "Unterweser": 1345,
    "Philippsburg 1": 890,
    "Krümmel": 1346,
    "Grafenrheinfeld": 1275,
    "Gundremmingen B": 1284,
    "Philippsburg 2": 1402,
    "Brokdorf": 1410,
    "Grohnde": 1360,
    "Gundremmingen C": 1288,
    "Isar 2": 1410,
    "Emsland": 1335,
    "Neckarwestheim 2": 1310,
}
NUCLEAR_BID = 5.0  # €/MWh

COAL_AVAILABILITY = 0.85
COAL_BID_RANGE = (0.55, 0.95)  # share of the German median price over the window
DE_COAL_COLUMNS = ("Fossil brown coal / lignite", "Fossil hard coal")
DE_VRE_COLUMNS = (
    ("Wind onshore", "wind_onshore"),
    ("Wind offshore", "wind_offshore"),
    ("Solar AC", "solar"),
)

# ---- Model parameters ------------------------------------------------------------------
DEMAND_ELASTICITY = 0.03  # share of load given up per +100 €/MWh
MIN_FLEX_SLOPE = 0.01  # generic flexibility, share of load per 100 €/MWh
HISTORY_DAYS = 28  # calibration window for the supply curves
# The Nord Pool data portal serves recent days without login and answers HTTP 401 for
# older ones (observed boundary: about 61 days). Never ask for anything older than this.
NORDPOOL_FREE_DAYS = 60
DEFAULT_AVAILABILITY = 0.90

SCENARIOS: dict[str, str] = {
    "s1": "Sweden keeps all reactors except Barsebäck",
    "s2": "S1 + Germany keeps its 2010 nuclear fleet",
    "s3": "S2 + Barsebäck 1 & 2",
    "s2_full": "S1 + Germany without the Energiewende (nuclear, 2010 wind/solar, coal kept)",
    "s3_full": "S2-full + Barsebäck 1 & 2",
    "s4": "S3 without the cross-border cables built after 2010",
}
