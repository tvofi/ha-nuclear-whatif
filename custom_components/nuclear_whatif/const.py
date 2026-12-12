"""Constants for the Nuclear What-If Prices integration."""

from __future__ import annotations

from typing import Final

from .engine.const import REPORT_ZONES, SCENARIOS

DOMAIN: Final = "nuclear_whatif"
NAME: Final = "Nuclear What-If Prices"
VERSION: Final = "0.1.0"
REPO_URL: Final = "https://github.com/tvofi-seat-author/ha-nuclear-whatif"
USER_AGENT: Final = f"ha-nuclear-whatif/{VERSION} (+{REPO_URL})"

CONF_ZONES: Final = "zones"
CONF_SCENARIOS: Final = "scenarios"
CONF_HISTORY_DAYS: Final = "history_days"
CONF_BORDER_MODE: Final = "border_mode"
CONF_AVAILABILITY: Final = "availability"
CONF_ACCEPT: Final = "accept_terms"

DEFAULT_ZONES: Final = ["SE3", "SE4"]
DEFAULT_SCENARIOS: Final = ["s1", "s2", "s3"]
DEFAULT_HISTORY_DAYS: Final = 30
MAX_HISTORY_DAYS: Final = 60
DEFAULT_BORDER_MODE: Final = "today"
DEFAULT_AVAILABILITY: Final = 90

ZONE_OPTIONS: Final = list(REPORT_ZONES)
SCENARIO_OPTIONS: Final = list(SCENARIOS)
BORDER_MODES: Final = ["today", "ntc"]

# Series shown per zone: the actual market price plus every selected scenario.
ACTUAL: Final = "actual"
SERIES_LABEL: Final = {
    "actual": "Actual",
    "s1": "S1",
    "s2": "S2",
    "s3": "S3",
    "s2_full": "S2-full",
    "s3_full": "S3-full",
}

UNIT: Final = "EUR/MWh"
UPDATE_INTERVAL_S: Final = 900
TOMORROW_AFTER_HOUR_CET: Final = 13

ATTRIBUTION: Final = (
    "Hypothetical model output. Inputs: day-ahead data from the Nord Pool data portal and "
    "Energy-Charts (Fraunhofer ISE; some series CC BY 4.0 from Bundesnetzagentur | SMARD.de). "
    "For private, non-commercial use only. Not affiliated with or endorsed by these providers."
)
