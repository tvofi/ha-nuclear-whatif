# Map card

The integration includes a dashboard card that shows the price of every bidding zone and the
power flow on every border, on a map of the Nord Pool area. You can switch between the actual
market and each scenario you calculate, and step through the day.

![The map card showing scenario S2 with prices, flows, the zone panel and the zone ranking](images/map-card-light.png)

*Screenshots use synthetic example data, not real prices.*

> [!IMPORTANT]
> Scenario prices and flows are **hypothetical model estimates**, not real or forecast
> values. See the [disclaimer](../DISCLAIMER.md).

## Adding the card

The card is installed with the integration. You don't need to add a dashboard resource.

1. Open a dashboard, select **Edit dashboard → Add card**.
2. Search for **Nuclear What-If map**.

Or in YAML:

```yaml
type: custom:nuclear-whatif-map-card
```

If the card is not found right after installing or updating, reload the browser page.

## What it shows

* **Zone colours**: the price of each zone in the selected time slot. One colour scale is
  used for every series of the day, so switching between *Actual*, *S1*, *S2* and so on
  compares like with like.
* **Δ vs actual**: colours show how much cheaper (teal) or dearer (red) a zone is in the
  scenario than in reality. The flow lines then show the *change* in flow: teal where less
  power flows in that direction, orange where more does.
* **Flows**: moving dots run in the direction of the flow. Thicker, faster lines carry more
  power. Hover over or tap a line for the exact MW. Selecting a zone labels all of its
  borders. Borders to France, Belgium, Austria, Czechia and Slovakia end at those countries,
  which are modelled but not reported.
* **Side panel**: price, change and daily average for the selected zone, its net import or
  export, the model's calibration error for that zone, and the day's price curve. The
  dashed line is the actual price.
* **All zones** (wide cards): every zone ranked by price, or by change in the *Δ vs actual*
  view, in the map's colours. Select a row to show that zone in the panel.
* **Timeline**: drag the slider or the curve, press ▶ to play through the day, or *Now* to
  return to the current time. The arrows at the top switch between days. Past days are
  available for as many days as you calculate history for.

Scenario flows are calculated like scenario prices: the actual day-ahead flow plus the
change the model finds when the scenario's reactors are added. They never exceed the
border limits of the selected cross-border assumption.

## Options

All options can be set in the card editor.

| Option | Default | Description |
|---|---|---|
| `title` | `Nordic prices · what if?` | Card title. Empty hides it. |
| `scenario` | first calculated scenario | Series shown first: `actual`, `s1`, `s2`, `s3`, `s2_full` or `s3_full`. |
| `mode` | `price` | `price` or `delta` (change vs. actual). |
| `zone` | first zone in the integration's settings | Zone shown in the side panel, e.g. `SE4`. |
| `unit` | `eur_mwh` | `eur_mwh` (€/MWh) or `cent_kwh` (euro cent per kWh). |
| `hide_flows` | `false` | Hide the power flows. |
| `no_animation` | `false` | Don't animate the flows. Animation is also off when the device asks for reduced motion. |
| `hide_neighbours` | `false` | Hide France, Belgium, Austria, Czechia and Slovakia and their borders. |
| `price_min`, `price_max` | from the day's data | Fix the colour scale, in €/MWh. YAML only. |

Example:

```yaml
type: custom:nuclear-whatif-map-card
title: What if we had kept nuclear?
scenario: s3
mode: delta
zone: SE4
unit: cent_kwh
```

## Notes

* The zone outlines are drawn from whole counties (Natural Earth, public domain) and are
  approximate. The real borders between bidding zones do not always follow county lines.
* The card reads its data through the websocket command `nuclear_whatif/map_data`. It
  refreshes every five minutes and when the day changes.
