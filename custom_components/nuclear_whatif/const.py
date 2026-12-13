"""Constants for the Nuclear What-If Prices integration."""

from __future__ import annotations

from typing import Final

from .engine.const import REPORT_ZONES, SCENARIOS

DOMAIN: Final = "nuclear_whatif"
NAME: Final = "Nuclear What-If Prices"
VERSION: Final = "0.2.1"
REPO_URL: Final = "https://github.com/tvofi/ha-nuclear-whatif"
USER_AGENT: Final = f"ha-nuclear-whatif/{VERSION} (+{REPO_URL})"
# The bundled map card is served from a versioned URL, so updates bypass browser caches.
FRONTEND_URL: Final = f"/{DOMAIN}_frontend/{VERSION}"
CARD_FILE: Final = "nuclear-whatif-map-card.js"
DATA_CARD_URL: Final = f"{DOMAIN}_card_url"

CONF_ZONES: Final = "zones"
CONF_SCENARIOS: Final = "scenarios"
CONF_HISTORY_DAYS: Final = "history_days"
CONF_BORDER_MODE: Final = "border_mode"
CONF_AVAILABILITY: Final = "availability"
CONF_ACCEPT: Final = "accept_terms"
CONF_SOURCE: Final = "data_source"
CONF_ENTSOE_TOKEN: Final = "entsoe_token"

SOURCE_NORDPOOL: Final = "nordpool"
SOURCE_ENTSOE: Final = "entsoe"
SOURCES: Final = [SOURCE_NORDPOOL, SOURCE_ENTSOE]
DEFAULT_SOURCE: Final = SOURCE_NORDPOOL

DEFAULT_ZONES: Final = ["SE3", "SE4"]
DEFAULT_SCENARIOS: Final = ["s1", "s2", "s3"]
DEFAULT_HISTORY_DAYS: Final = 30
MAX_HISTORY_DAYS: Final = 60
DEFAULT_BORDER_MODE: Final = "today"
DEFAULT_AVAILABILITY: Final = 90

# Selector option values must be lowercase (translation keys); options store the
# uppercase area codes. The config flow converts between the two.
ZONE_OPTIONS: Final = [z.lower() for z in REPORT_ZONES]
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
    "s4": "S4",
}

UNIT: Final = "EUR/MWh"
UPDATE_INTERVAL_S: Final = 900
TOMORROW_AFTER_HOUR_CET: Final = 13

ATTRIBUTION: Final = (
    "Hypothetical model output, not real prices. Sources: Nord Pool data portal or "
    "ENTSO-E Transparency Platform (as configured); "
    "Energy-Charts.info (Fraunhofer ISE), CC BY 4.0, modified; CZ price: "
    "Bundesnetzagentur | SMARD.de, CC BY 4.0. Provider terms apply: private use, "
    "do not republish. Not affiliated with or endorsed by these providers."
)
