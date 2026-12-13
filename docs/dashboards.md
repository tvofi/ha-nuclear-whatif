# Dashboard examples

All examples use built-in cards unless stated otherwise. Replace the zone (`se3`) and series to
match your setup. Entity IDs follow the pattern
`sensor.nuclear_what_if_prices_<zone>_<series>_price`. Statistic IDs follow
`nuclear_whatif:<zone>_<series>`, where `<series>` is `actual`, `s1`, `s2`, `s3`, `s2_full`, `s3_full` or `s4`.

## 60-day history (daily mean)

```yaml
type: statistics-graph
title: SE3 – actual vs. what-if, daily mean
period: day
days_to_show: 60
chart_type: line
stat_types: [mean]
entities:
  - nuclear_whatif:se3_actual
  - nuclear_whatif:se3_s1
  - nuclear_whatif:se3_s2
  - nuclear_whatif:se3_s3
```

## Last 7 days, hourly

```yaml
type: statistics-graph
title: SE4 – hourly
period: hour
days_to_show: 7
stat_types: [mean]
entities:
  - nuclear_whatif:se4_actual
  - nuclear_whatif:se4_s3
```

## Current prices

```yaml
type: entities
title: Right now (€/MWh)
entities:
  - sensor.nuclear_what_if_prices_se3_actual_price
  - sensor.nuclear_what_if_prices_se3_s1_price
  - sensor.nuclear_what_if_prices_se3_s3_price
  - sensor.nuclear_what_if_prices_model_status
```

## Today's average change, in a Markdown card

```yaml
type: markdown
content: >
  **SE3 today:** actual
  {{ state_attr('sensor.nuclear_what_if_prices_se3_actual_price', 'average_today') }} €/MWh,
  S1 {{ state_attr('sensor.nuclear_what_if_prices_se3_s1_price', 'average_today') }} €/MWh
  ({{ state_attr('sensor.nuclear_what_if_prices_se3_s1_price', 'change_vs_actual_today') }}).
  *Hypothetical model estimate, see the disclaimer.*
```

## Today's 15-minute curve (third-party ApexCharts card)

This needs the community [apexcharts-card](https://github.com/RomRider/apexcharts-card), which
is not part of this project:

```yaml
type: custom:apexcharts-card
header: { show: true, title: SE3 today (€/MWh) }
graph_span: 1d
span: { start: day }
series:
  - entity: sensor.nuclear_what_if_prices_se3_actual_price
    name: Actual
    curve: stepline
    data_generator: |
      return entity.attributes.today.map(p => [new Date(p.start).getTime(), p.value]);
  - entity: sensor.nuclear_what_if_prices_se3_s1_price
    name: S1
    curve: stepline
    data_generator: |
      return entity.attributes.today.map(p => [new Date(p.start).getTime(), p.value]);
```

> If you share screenshots publicly, check the data providers' terms first. Some input data is
> licensed for private use only. See [DISCLAIMER.md](../DISCLAIMER.md).
