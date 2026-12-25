# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.3.1] - 2026-12-25

### Fixed
- An outage of Energy-Charts no longer leaves the map card and all price sensors without data. As long as at least half of the four-week calibration window is stored, the day is calculated with the stored generation data, marked as provisional in the *Model status* sensor, and calculated again when the service is back. The two *no Energiewende* scenarios need the day's German forecast and stay unavailable until then.

## [0.3.0] - 2026-12-13

### Added
- Scenario **S4** (optional): S3 without the cross-border cables built after 2010 (NordBalt, LitPol Link, NordLink, COBRAcable, ALEGrO, and the newer parts of Fenno-Skan, Estlink, Skagerrak and the Kriegers Flak link). See [docs/methodology.md](docs/methodology.md#s4-no-cables-built-after-2010).
- [docs/heat-pump-optimizer.md](docs/heat-pump-optimizer.md): the planned *Scenario savings* column in Heat Pump Cost Optimizer (not released yet), and two ways to estimate scenario savings with it today: repricing the energy actually used, or a shadow entry that controls nothing.
- A notice at the top of the README and a new disclaimer section about how the project was built with AI coding assistants, what that risks, and its limits. The README and disclaimer now also say plainly that this is an experimental hobby project built on simplified models and assumptions, and that the counterfactual scenarios are mainly experiments and entertainment.
- Backfilled history now also fills each price sensor's own long-term statistics for the hours before the sensor was created, so the backfilled days show in the sensor's history graph and more-info dialog. Hours after creation are left to the recorder.

### Changed
- The market clearing no longer fails when a zone cannot balance. It sheds load at 4,000 €/MWh, or dumps a surplus at −500 €/MWh. Results that cleared before are unchanged.
- The disclaimer's sections are renumbered: the new section 2 moves the later ones down by one.

## [0.2.1] - 2026-12-13

### Added
- Map card: on wide cards, a ranked list of all zones (by price, or by change in the *Δ vs actual* view) fills the space under the panel. Select a row to show that zone.
- Screenshots of the map card in the README and docs (synthetic example data).

### Fixed
- Map card: better contrast for the price-change chips in dark themes.
- Map card: registered even if Home Assistant's frontend finishes loading after the integration, so the card can't go missing. Its URL is logged at startup and shown in diagnostics (`map_card_url`), and the docs have a "Card not found" checklist.

## [0.2.0] - 2026-12-13

### Added
- **Map card** (`custom:nuclear-whatif-map-card`): prices and power flows for every bidding zone on a map of the Nord Pool area, for the actual market and each calculated scenario. Includes a change-vs-actual view, a timeline with playback, day navigation over the calculated history, a zone panel with net position and the day's curve, and a visual editor. The integration serves and loads the card itself; no dashboard resource is needed. See [docs/map-card.md](docs/map-card.md).
- Websocket command `nuclear_whatif/map_data` with all zones' prices and all borders' flows for a day.
- The model now reports border flows per scenario, calculated like the prices: actual flow plus the modelled change, within the border limits.

### Changed
- The market clearing adds a negligible cost (0.0001 €/MWh) per MWh moved across a border, so that flows around loops are unique. Prices change by far less than their rounding.
- Stored results are recalculated once after the update to add the flows. This happens locally from cached data and needs no new requests for days already fetched.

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
