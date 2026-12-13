# Scenario savings with Heat Pump Cost Optimizer

[Heat Pump Cost Optimizer](https://github.com/tvofi/heatpump_optimizer) (`heatpump_optimizer`)
plans a heat pump's space heating and hot water against electricity prices. This page is about
one question: *what would heating my house have cost at a scenario's prices?*

## Planned: a "Scenario savings" column in the optimizer

Heat Pump Cost Optimizer **does not have this feature yet**. It is planned in the optimizer's
current development round and is still at the design stage, so the details below can change
before it ships. As planned:

* An opt-in **Scenario savings** column on the optimizer card's *Savings* tab, with a
  hypothetical saving for each month.
* Off by default. It is offered during setup, can be changed later in the integration's
  options, and can be switched on and off on the *Savings* tab itself.
* Two kinds of source: price scenarios the optimizer builds itself (for example a flat price, or
  a scaled or shifted copy of the actual day-ahead prices), or a price sensor from this
  integration, such as `sensor.nuclear_what_if_prices_se3_s1_price`.
* Each month's actual consumption and plan are repriced at the scenario's prices, using the same
  definition of savings the tab already uses.

Once it ships, the optimizer's own documentation will describe it, and this page will link
there. Until then, the two methods below work with the released versions of both integrations.

## Until then: two ways that work today

Both ways are experiments. The scenario prices are hypothetical model output (see the
[disclaimer](../DISCLAIMER.md)), so the "savings" they give are hypothetical too. Use them out
of curiosity, not to judge a contract, a bill or an investment.

> [!CAUTION]
> **Never use a what-if sensor as the price source of the optimizer entry that controls your
> heat pump.** The heat pump would then run on prices that do not exist: it could heat in the
> hours that really are expensive, and your bill would follow the real prices. Both methods
> below leave the controlling entry alone.

| | A. Reprice what you used | B. A shadow plan |
|---|---|---|
| Question | What would the energy my heat pump actually used have cost at scenario prices? | What would the optimizer have planned, and what would that plan cost, if the scenario prices were real? |
| Consumption | As it really happened, planned on real prices | Re-planned on scenario prices |
| Needs | A heat pump power sensor, and three helpers | A second optimizer entry with no actuators |
| CPU | None to speak of | A second solve every planning interval |
| History | From the day you create the helpers | Today's and tomorrow's plan only |

Method A is simpler and cheaper to run, and closest to what the planned column is meant to
show. It slightly understates what the scenario would give, because under different prices the
optimizer would also have moved some heating to other hours. Method B includes that shift, but it only plans: nothing ever runs on the shadow plan, so
it is never measured.

The examples use SE3 and scenario S1. Replace the zone and series in the entity IDs
(`sensor.nuclear_what_if_prices_<zone>_<series>_price`) to match your setup, and use your own
heat pump power sensor.

### A. Reprice the energy you actually used

This keeps a running total of how much more or less your heat pump's real consumption would
have cost at the scenario price than at the actual price.

**1. A cost-rate template sensor.** Add it under **Settings → Devices & services → Helpers →
Create helper → Template → Template a sensor**, or in YAML:

```yaml
template:
  - sensor:
      - name: "Heat pump cost rate, S1 minus actual"
        unique_id: heat_pump_cost_rate_se3_s1_minus_actual
        unit_of_measurement: "EUR/h"
        state: >
          {% set w = states('sensor.heat_pump_power') | float(none) %}
          {% set actual = states('sensor.nuclear_what_if_prices_se3_actual_price') | float(none) %}
          {% set s1 = states('sensor.nuclear_what_if_prices_se3_s1_price') | float(none) %}
          {% if w is not none and actual is not none and s1 is not none %}
            {{ (w / 1000 * (s1 - actual) / 1000) | round(5) }}
          {% endif %}
```

`sensor.heat_pump_power` is your heat pump's electrical power **in W**. If it reports kW, drop
the first `/ 1000`. The what-if prices are in EUR/MWh, so the second `/ 1000` gives EUR/kWh.

**2. An integral helper** (*Integral sensor*, also called Riemann sum) on that sensor, with
method *Left*, time unit *Hours* and precision 3. Its value in EUR is the running difference.
A negative value means the scenario would have been cheaper.

**3. Optionally, a utility meter helper** on the integral, with a monthly reset, for one figure
per month.

Notes:

* Only the spot price changes between the scenarios. Energy tax, grid fees and supplier
  surcharges cancel out of the difference. VAT does not: multiply the result by your VAT factor
  (for example 1.25) to get the difference on a consumer bill.
* The result is in euros. To show SEK, multiply the cost rate by an exchange rate, for example
  from an `input_number` you update yourself.
* The total starts when you create the helpers. Past days are not repriced.
* While a what-if sensor is unavailable (for example in the first minutes after a restart) the
  cost rate is unknown and that time is not counted.

### B. A shadow plan priced on a scenario

The optimizer can have several entries. An entry without an on/off switch, a heat curve, a
set-point or frequency control writes nothing: it only publishes its plan on sensors. A second
entry like that, priced on a what-if sensor, shows the plan the optimizer would make if the
scenario prices were real.

**1. Add a second entry** under **Settings → Devices & services → Add integration → Heat Pump
Cost Optimizer**, with a name that makes its purpose clear, such as *Shadow S1*:

* Price source: **Price entity**, and as price sensor the what-if sensor, for example
  `sensor.nuclear_what_if_prices_se3_s1_price`. The optimizer reads its `today` and `tomorrow`
  attributes and converts EUR/MWh to EUR/kWh by itself.
* The same weather entity and the same room, tank and outdoor sensors as your real entry.
* **The same heat pump power meter** (and heat meter, if you have one), so that the shadow
  entry's learners learn from what the pump really drew, not from a plan the house never
  followed.
* **No** on/off switch, heat curve, set-point entity, frequency control, circulation pump or
  other actuator.
* The same comfort settings, VAT multiplier, surcharge and time-of-use fees as the real entry.

**2. Compare** the shadow entry's *Cost Predicted* with the real entry's *Cost Predicted* for
the same 24 hours. *Plan Predicted Savings* and *Cost Baseline* on the shadow entry give the same
comparison against a plain thermostat at scenario prices.

**3. For a like-for-like comparison**, add a second shadow entry priced on the *Actual*
what-if sensor (`sensor.nuclear_what_if_prices_se3_actual_price`). The two shadow entries then
differ only in price, not in what they have learned or when they last planned.

Notes:

* **Currency.** The optimizer converts the unit but never the currency. A shadow entry on a
  what-if sensor plans in EUR, so its surcharge and fees must be in EUR as well. To plan in SEK,
  point the entry at a template sensor that copies the what-if sensor's rows and converts them:

  ```yaml
  template:
    - sensor:
        - name: "SE3 S1 price SEK"
          unique_id: nuclear_whatif_se3_s1_price_sek
          unit_of_measurement: "SEK/kWh"
          state: >
            {% set rate = states('input_number.eur_sek') | float(11.0) %}
            {% set p = states('sensor.nuclear_what_if_prices_se3_s1_price') | float(none) %}
            {{ (p * rate / 1000) | round(4) if p is not none else none }}
          attributes:
            today: >
              {% set rate = states('input_number.eur_sek') | float(11.0) %}
              {% set ns = namespace(rows=[]) %}
              {% for r in state_attr('sensor.nuclear_what_if_prices_se3_s1_price', 'today') or [] %}
                {% set ns.rows = ns.rows + [{'start': r.start, 'end': r.end, 'value': (r.value * rate / 1000) | round(4)}] %}
              {% endfor %}
              {{ ns.rows }}
            tomorrow: >
              {% set rate = states('input_number.eur_sek') | float(11.0) %}
              {% set ns = namespace(rows=[]) %}
              {% for r in state_attr('sensor.nuclear_what_if_prices_se3_s1_price', 'tomorrow') or [] %}
                {% set ns.rows = ns.rows + [{'start': r.start, 'end': r.end, 'value': (r.value * rate / 1000) | round(4)}] %}
              {% endfor %}
              {{ ns.rows }}
  ```

  `input_number.eur_sek` is an exchange rate you keep up to date; 11.0 is only the fallback.
* **Only the plan sensors mean something.** Use *Cost Predicted*, *Cost Baseline* and *Plan
  Predicted Savings*. The shadow entry's monthly savings, receipts and lifetime costs combine
  real metered energy with a plan that never ran, so ignore them.
* **Tomorrow.** Scenario prices for tomorrow exist only once the day-ahead auction is published
  and this integration has run its model, a little after 13:00 CET. Until then the shadow entry
  estimates tomorrow's prices, as it does for any price source.
* **CPU.** Each shadow entry solves its own plan on the same schedule as the real one. On a
  Raspberry Pi, one shadow entry is usually the sensible limit.
* **Notifications and automations.** A shadow entry publishes the same events and sensors as a
  real one. Exclude it from automations that act on the optimizer's plan.

## What the numbers mean

Both methods inherit every limit of the scenario model: a short-run view of today's market in
which only the scenario's reactors (or cables) change. A figure such as "S1 would have saved
120 kr this month" is the result of a chain of simplified models, the optimizer's on top of this
one. Treat it as an experiment, and do not quote or publish it: the scenario prices are derived
from provider data that may only be used privately (see the
[disclaimer](../DISCLAIMER.md#4-data-sources-and-their-terms-your-responsibility)).
