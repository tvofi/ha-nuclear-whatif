<p align="center">
  <img src="custom_components/nuclear_whatif/brand/icon@2x.png" alt="" width="96">
</p>

# Nuclear What-If Prices

[![CI](https://github.com/tvofi/ha-nuclear-whatif/actions/workflows/ci.yml/badge.svg)](https://github.com/tvofi/ha-nuclear-whatif/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/tvofi/ha-nuclear-whatif)](https://github.com/tvofi/ha-nuclear-whatif/releases)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

> [!WARNING]
> **This is an experimental hobby project, built with AI.** Most of the code, the model and
> the documentation were written with AI coding assistants (large language models), directed
> by a person. AI-written code and text can look right and still be wrong. The calculations,
> the reactor and cable figures, the dates, and how the data providers' terms are read may
> all contain errors nobody has noticed. The tests were mostly written the same way, so they
> may miss the same mistakes. No independent expert has reviewed any of it.
>
> The model is deliberately simple and rests on many assumptions (see
> [methodology](docs/methodology.md#8-limitations-read-before-quoting-a-number)). Each
> counterfactual scenario is a **thought experiment**. Treat the results as experiments or
> entertainment, not as evidence of what prices would have been. More in the
> [disclaimer](DISCLAIMER.md#2-an-experimental-hobby-project-built-with-ai).

**What would today's electricity price be if Sweden had kept its closed reactors and Germany
hadn't phased out nuclear power?** This Home Assistant integration shows today's actual
day-ahead price next to model estimates for several "what-if" scenarios, for every Nordic and
Baltic bidding zone plus Germany, Poland and the Netherlands. It also keeps up to 60 days of
history.

<p align="center">
  <img src="docs/images/map-card-light.png" alt="The map card: bidding zones coloured by price under scenario S2, with animated power flows, a zone panel with the day's price curve, and all zones ranked by price" width="900">
  <br><sub>The included map card. Screenshots use synthetic example data, not real prices.</sub>
</p>

> [!IMPORTANT]
> The scenario prices are **hypothetical model estimates**, not real or forecast prices, and
> they can be wrong. They are meant for information and education. Do not rely on them for
> trading, billing, automations or any decision with financial consequences. The data
> providers' terms limit their data, and prices derived from it, to private, non-commercial
> use. This is an independent project, not affiliated with, endorsed by or licensed by
> Nord Pool, Fraunhofer ISE, Home Assistant or anyone else. Read the [disclaimer](DISCLAIMER.md).

## Scenarios

| | What changes | Extra capacity |
|---|---|---|
| **S1** | Sweden still has Ringhals 1–2 and Oskarshamn 1–2 (closed 2015–2020) | +2.9 GW in SE3 |
| **S2** | S1, and Germany never phased out nuclear: all 17 reactors running in 2010 | +20.5 GW in DE |
| **S3** | S2, plus Barsebäck 1–2 (closed 1999/2005) | +1.2 GW in SE4 |
| S2-full *(optional)* | Like S2, but Germany also skips the rest of the *Energiewende*: wind and solar at 2010 levels, retired coal kept | |
| S3-full *(optional)* | S2-full + Barsebäck | |
| S4 *(optional)* | S3, but none of the cross-border cables built after 2010 exist: NordBalt, LitPol Link, NordLink, COBRAcable and ALEGrO, and the newer parts of Fenno-Skan, Estlink, Skagerrak and the Kriegers Flak link | −6.85 GW of cross-border capacity |

All added reactors are assumed to be 90 % available (configurable) and to bid 5 €/MWh.
S4 takes away the cables' capacity and changes nothing else. It shows how today's market
would cope without them. It does not show how a market that never built them would have
developed. The list of cables is in the
[methodology](docs/methodology.md#s4-no-cables-built-after-2010).

## What you get

* **A price sensor for each bidding zone and series** you choose, e.g. `sensor.nuclear_what_if_prices_se3_s1_price`.
  * The state is the price of the current 15-minute period, in €/MWh.
  * Attributes: `today` and `tomorrow` (lists of `start`/`end`/`value`, ready for chart cards), `average_today`, `min_today`, `max_today` and `change_vs_actual_today`.
  * An **"Actual"** sensor per zone shows the real day-ahead price, for comparison.
* **History for up to 60 days** as long-term statistics (`nuclear_whatif:se3_s1` and so on). It is backfilled in the background, even for days before you installed the integration. The same backfilled hours also go into each price sensor's own long-term statistics, for the time before the sensor existed, so they show in the sensor's history graph too. That graph shows hourly averages for those days and the recorded states from installation on.
* **A "Model status" sensor** that shows `ready`, `calculating`, `calculating history` or `error`, with details as attributes.
* Tomorrow's scenario prices once the day-ahead auction has been published (around 13:00 CET).
* **A map card** that shows the price of every zone and the power flow on every border, for
  the actual market or any scenario, and lets you step through the day. See [Map card](#map-card).

## Requirements

* Home Assistant **2026.11 or newer**, on 64-bit hardware (x86-64 or ARM64), with internet access.
* The [Recorder](https://www.home-assistant.io/integrations/recorder/) (enabled by default) for history.
* About 30 MB of disk space for the SciPy library, which is installed automatically.

## Installation

### From the Marketplace (recommended)

1. Click this button. It opens the repository in your Home Assistant Marketplace and offers to add it if needed:

   [![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=tvofi&repository=ha-nuclear-whatif&category=integration)

2. Select **Download**, then restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration** and search for **Nuclear What-If Prices**.

> On Home Assistant versions before 2026.11, which have the separate HACS add-on, add
> `https://github.com/tvofi/ha-nuclear-whatif` as a custom repository of type
> *Integration* in HACS.

### Manual

Copy `custom_components/nuclear_whatif` from the [latest release](https://github.com/tvofi/ha-nuclear-whatif/releases)
into the `custom_components` folder of your Home Assistant configuration, then restart.

## Configuration

Setup is done in the UI. You will be asked for:

| Option | Default | Description |
|---|---|---|
| Bidding zones | SE3, SE4 | Zones to create sensors for. All zones are always modelled together. |
| Scenarios | S1, S2, S3 | Scenarios to calculate. |
| History to calculate | 30 days | 0–60 past days to backfill into statistics. Days older than the data portal serves without login (about two months) are skipped. |
| Cross-border capacity assumption | Today's congestion | *Today's congestion* keeps today's congested borders at today's flow. *Typical NTC* lets power spread more freely. The two give a range. |
| Reactor availability | 90 % | Share of the added reactor capacity assumed to be running. |
| Day-ahead data source | Nord Pool | *Nord Pool* needs no account. *ENTSO-E* uses the Transparency Platform's official machine interface with your own free token, and has no two-month history limit. See [ENTSO-E mode](#entso-e-mode-optional). |
| ENTSO-E security token | – | Only for ENTSO-E mode. Checked once when you save. |

You are also asked to confirm that you understand the values are hypothetical and that the
data providers' terms apply to your use of their data. You can change everything later under **Configure**. Changing scenarios,
the border assumption or availability recalculates the history locally, without fetching the
data again.

### Fewer requests with the built-in Nord Pool integration

If you also use Home Assistant's built-in **Nord Pool** integration, this integration reads
day-ahead prices through it instead of asking the data portal itself. You don't need to set
anything up. When the built-in integration already holds the day (today and tomorrow for the
areas it is set up with, in EUR), no extra request is made at all. Day-ahead flows are not
available through it and are still fetched, from 13 areas that together cover every border.

### ENTSO-E mode (optional)

Instead of Nord Pool, prices and day-ahead flows can come from the
[ENTSO-E Transparency Platform](https://transparency.entsoe.eu/), which offers an official
machine-to-machine interface for registered users:

1. Register at [transparency.entsoe.eu](https://transparency.entsoe.eu/) and confirm your
   email address.
2. Email transparency@entsoe.eu with the subject "Restful API access" and your account's
   email address in the body.
3. Once access is granted, open *My Account Settings* and generate a *Web API Security Token*.
4. In this integration's settings, choose *ENTSO-E* as the data source and paste the token.

The token is stored only in your Home Assistant and is removed from diagnostics. ENTSO-E has no
two-month limit, so all 60 history days use their normal calibration window. ENTSO-E's terms
apply (see the [disclaimer](DISCLAIMER.md#4-data-sources-and-their-terms-your-responsibility)).

### First run: please be patient

The data providers limit how fast data may be fetched, and this integration stays well below
those limits on purpose:

* **Today's prices** are ready about **10 minutes** after setup. This includes four weeks of
  calibration data.
* **History** then fills in at about 2 minutes per day, so 30 days take roughly an hour.

Both steps happen in the background. Follow the progress in the *Model status* sensor.

## Map card

The integration includes a card that draws prices and power flows on a map of the Nord Pool
area. Pick *Actual* or a scenario, switch to *Δ vs actual* to see what changes, and drag the
timeline or press ▶ to play through the day. Add it from **Add card → Nuclear What-If map**,
or in YAML:

```yaml
type: custom:nuclear-whatif-map-card
scenario: s2
zone: SE3
```

<table>
  <tr>
    <td width="68%"><img src="docs/images/map-card-dark-delta.png" alt="Change-vs-actual view for scenario S3 in a dark theme: zones coloured by how much cheaper they get, flows showing how they change, and zones ranked by change"></td>
    <td width="32%"><img src="docs/images/map-card-mobile.png" alt="The map card on a phone in a dark theme"></td>
  </tr>
  <tr>
    <td align="center"><sub><i>Δ vs actual</i> for S3, dark theme</sub></td>
    <td align="center"><sub>On a phone</sub></td>
  </tr>
</table>

No dashboard resource is needed; the integration loads the card itself. Options and details
are in [docs/map-card.md](docs/map-card.md).

## Dashboards

**History graph** (built-in *Statistics graph* card):

```yaml
type: statistics-graph
title: SE3 – actual vs. what-if (daily mean)
period: day
days_to_show: 60
chart_type: line
stat_types: [mean]
entities:
  - nuclear_whatif:se3_actual
  - nuclear_whatif:se3_s1
  - nuclear_whatif:se3_s3
```

See [docs/dashboards.md](docs/dashboards.md) for more examples, including today's curve with
the `today` attribute.

## Scenario savings with Heat Pump Cost Optimizer

[Heat Pump Cost Optimizer](https://github.com/tvofi/heatpump_optimizer) plans an opt-in
*Scenario savings* column on its Savings tab, which can use these scenario sensors as one of its
price sources. That feature is not released yet. Until it is, there are two ways to estimate what
heating your house would have cost at a scenario's prices: reprice the energy your heat pump
actually used, or let a second optimizer entry that controls nothing plan on the scenario
prices. Never price the entry that controls your heat pump on a scenario. See
[docs/heat-pump-optimizer.md](docs/heat-pump-optimizer.md).

## How it works (short version)

1. Today's actual day-ahead prices and cross-border flows are fetched from the Nord Pool data
   portal.
2. Four weeks of generation data from Energy-Charts (Fraunhofer ISE) show how flexible
   generation in each country responds to price. From this the integration builds a supply
   curve for each zone, calibrated so that it reproduces today's actual prices.
3. The missing reactors are added and the coupled market is cleared again, with
   transmission limits between zones, using SciPy's HiGHS solver.

Full details and limitations: [docs/methodology.md](docs/methodology.md).

**Limitations, in brief.** This is a short-run view. Fuel prices, hydro water values and the
rest of the power fleet stay as they are today. The grid is a simplified approximation of
flow-based coupling. Real bids are not public, so supply curves are estimated from recent
behaviour.

## Troubleshooting

| Symptom | What to do |
|---|---|
| Sensors are *unavailable* right after setup | Normal for the first ~10 minutes. Check *Model status*. |
| *Model status* = `error`, `last_error` mentions 429 or timeout | A data provider is busy or rate-limiting. The integration retries automatically every 15 minutes. |
| `last_error` mentions `access refused` or HTTP 401/403 | The data provider no longer serves this data openly. The integration waits 6 hours before trying again and never tries to get around a refusal. |
| `no day-ahead prices published` | Prices for the day aren't available yet, or the data portal is down. |
| A sensor's history starts at installation | Backfilled days appear in a sensor's history graph as hourly long-term statistics, not as recorded states. Restart Home Assistant once after updating so all stored days are written. The `nuclear_whatif:<zone>_<series>` statistics always hold all calculated days: use them in a *Statistics graph* card, or step through days on the map card. *Model status* shows how many days are calculated (`history_days_available`). |
| SciPy fails to install | You are probably on 32-bit hardware, which is not supported. |
| Something else | Download diagnostics from the integration page. They contain no price data. Then [open an issue](https://github.com/tvofi/ha-nuclear-whatif/issues). |

## Data sources and attribution

* Day-ahead prices and flows: **Nord Pool data portal** (prices through Home Assistant's
  built-in Nord Pool integration when it is set up), or in ENTSO-E mode the
  **ENTSO-E Transparency Platform**.
* Generation by type (15 countries), installed capacity and day-ahead forecasts (Germany):
  **[Energy-Charts](https://energy-charts.info), Fraunhofer ISE**, licensed
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Original data partly from the
  ENTSO-E Transparency Platform.
* Day-ahead price for the Czech bidding zone: **Bundesnetzagentur | SMARD.de**, licensed
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), obtained through the Energy-Charts API.
  Slovakia uses the Czech price as a proxy.

The Energy-Charts and SMARD data is used in modified form, only as input to the model. The
integration shows no Energy-Charts values, only its own estimates. It does not request the
price series that Energy-Charts licenses for "private and internal use only".

Your Home Assistant fetches the data directly; this repository contains no market data. The
project has **no agreement with Nord Pool, ENTSO-E or Fraunhofer ISE**. Nord Pool's website terms say
that it does not permit automatic extraction of data, and that its content may not be
redistributed without written consent. The integration reads the same data-portal interface
as Home Assistant's built-in Nord Pool integration, with a handful of slow requests per day.
That is not a licence, and Nord Pool may block it at any time. You decide whether your use is
allowed, and you must not republish the data or the results. See
[DISCLAIMER.md](DISCLAIMER.md#4-data-sources-and-their-terms-your-responsibility).

The map card's zone outlines are derived from [Natural Earth](https://www.naturalearthdata.com/)
boundaries (public domain) by merging counties, so they are approximate.

### Dependencies (installed separately, not bundled)

SciPy (BSD-3-Clause), NumPy (BSD-3-Clause), HiGHS via SciPy (MIT), defusedxml (PSF-2.0),
Home Assistant (Apache-2.0).

## Privacy

There is no telemetry and no data is sent to the maintainers. Your Home Assistant only talks to
the data providers (Nord Pool or ENTSO-E, and Energy-Charts). See [PRIVACY.md](PRIVACY.md).

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). To report a
security problem, see [SECURITY.md](SECURITY.md).

## License

[Apache License 2.0](LICENSE), see also [NOTICE](NOTICE). The license covers the code only, not
the data your installation fetches from the providers. The software is provided **"as is",
without warranty of any kind**. See [DISCLAIMER.md](DISCLAIMER.md).
