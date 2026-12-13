# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-13

### Added
- First release.
- Counterfactual day-ahead prices for 18 bidding zones under the scenarios S1, S2 and S3, plus the optional "no Energiewende" variants S2-full and S3-full.
- A sensor per zone and series with the current price and today/tomorrow attributes.
- Up to 60 days of history as long-term statistics, backfilled in the background. Calibration windows for older history days stay within the openly available period.
- Config and options flow, with explicit acknowledgement of the disclaimer. The setup checkbox is an acknowledgement, not an acceptance of terms.
- Optional ENTSO-E mode: day-ahead prices and scheduled exchanges from the ENTSO-E Transparency Platform with the user's own token, checked when saved. No two-month history limit.
- When Home Assistant's built-in Nord Pool integration is set up, prices are read through its `nordpool.get_prices_for_date` action instead of a separate request.
- Diagnostics, English and Swedish translations, and local brand images.
- Disclaimer, README, privacy and security notes, written after a review of the data providers' terms and of EU, Swedish and Norwegian law. The disclaimer is purely informational and adds no conditions to the Apache-2.0 license. NOTICE holds only the attribution notice required by the license.

### Data access
- Day-ahead flows are fetched from 13 areas that together cover every border.
- Nord Pool requests are spaced at least 5 seconds apart. HTTP 401/403 is never retried for past days and pauses the integration for 6 hours for current data. Days older than the data portal serves openly are not requested, and raw cached data older than needed is deleted.
- Slovakia's price is not fetched (Energy-Charts licenses it for private and internal use only); the Czech price is used as a proxy. Energy-Charts price data is only accepted if the response is labelled CC BY 4.0.
- A random delay of up to 2 minutes spreads installations apart.

### Fixed
- Hassfest validation: zone selector keys are lowercase, and the disclaimer link is passed as a translation placeholder (#4).
