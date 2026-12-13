# Methodology

This page explains how *Nuclear What-If Prices* turns public market data into counterfactual
prices, and what that does and does not tell you.

## 1. Base case: the actual market

Each delivery day starts from the actual result of the day-ahead auction:

* **Prices** for every modelled zone, per market time unit (15 minutes since October 2025).
* **Day-ahead commercial flows** on every border. From these the model derives each zone's
  net position (export minus import).

Modelled zones: SE1–SE4, NO1–NO5, FI, DK1, DK2, EE, LV, LT, DE-LU, PL and NL, plus the
coupled neighbours FR, BE, AT, CZ and SK. Flows to markets outside the coupling (Great Britain,
Switzerland) are held at today's values. In Nord Pool mode Slovakia has no openly licensed price source, so it
uses the Czech price as a proxy; the two are closely coupled. In ENTSO-E mode, prices for all
zones including CZ and SK come from ENTSO-E, and day-ahead flows are the scheduled commercial
exchanges per border (exports minus imports).

## 2. Supply curves estimated from recent behaviour

Real bids are not public. For each country the model therefore looks at the last 28 days of
15-minute data:

* the output of the **price-responsive** fleet: reservoir hydro, pumped storage, batteries,
  gas, coal, lignite, oil, oil shale and peat, plus French nuclear, which follows load;
* the zone price at the same time.

For history days, the Nord Pool data portal only serves about the last two months without login
(ENTSO-E has no such limit). When the
28 days before a history day reach further back than that, the window starts at the oldest
available day instead and includes days after the history day (never the day itself). This
matters only for days more than about a month back.

Because demand barely reacts to price in the short run, swings in load and wind trace out the
supply curve. Observations are grouped into 24 price bins and a non-decreasing curve is fitted
(isotonic regression). The curve is extended to the minimum and maximum observed output.

Countries with several zones (Sweden, Norway, Denmark) have their curve split over the zones in
proportion to where the flexible capacity is located.

## 3. Net supply curve per zone, anchored to today

For each zone and MTU the model builds a net supply curve:

```
NS(p) = share × Q_flex(p) + demand response(p) − wind/solar curtailment(p) + c
```

* Demand response is a small linear term: 3 % of typical load per 100 €/MWh, plus 1 % generic
  flexibility.
* Curtailment removes wind and solar output at negative prices.
* The constant **c** is chosen so that `NS(actual price) = actual net position`. The curve then
  passes exactly through today's market result. Its shape comes from step 2.

## 4. Grid

Borders are modelled as transport links (ATC). There are two modes:

* **Today's congestion** (default): if today's prices differ across a border, the border was
  congested, so its limit in that direction is today's flow. This approximates the flow-based
  market coupling used in the Nordics since 2024, where the same network elements tend to stay
  binding. Flows that ran against the price difference (flow-based "non-intuitive" flows) are
  held fixed.
* **Typical NTC**: published typical capacities on every border. The grid is looser, so extra
  power spreads further.

Together the two modes give a range for the result.

## 5. Scenarios and clearing

The added reactors enter as must-run blocks bidding 5 €/MWh, multiplied by the availability
setting. For each MTU the model solves a linear programme with SciPy's HiGHS solver: it
minimises the cost of serving the net supply curves subject to the border limits. The zone
prices are the dual values of the zone balance constraints.

If a zone cannot balance within its supply curve and the border limits, which can happen when
a scenario removes border capacity, it sheds load at 4,000 €/MWh or, with a surplus, dumps
supply at −500 €/MWh. These are the ends of the price grid. They keep the calculation from
failing, and a price at either bound means that the scenario pushes the model outside anything
it can describe.

**Delta method:** the reported scenario price is

```
actual price + (model price in scenario − model price in base case)
```

so that any remaining calibration error cancels. The base case usually reproduces actual prices
to within about €0.5/MWh. The *Model status* sensor and diagnostics report the calibration
error.

**Flows** (shown by the map card) use the same delta method: actual day-ahead flow plus the
change in the modelled flow between the scenario and the base case, kept within the border
limits. Moving power across a border carries a negligible cost (0.0001 €/MWh) in the linear
programme. Without it, flows around loops in the grid (for example SE3–NO1–NO2–DK1–SE3) are not
unique and could jump between equally good solutions. Flows are a by-product of a coarse zonal
model: treat them as an indication of direction and rough size, not as a flow forecast.

History days are computed at hourly resolution to save CPU. Today and tomorrow use the native
15-minute resolution.

### "No Energiewende" variants (S2-full, S3-full)

On top of S2/S3, Germany's wind and solar output for the day is scaled down to 2010 installed
capacity, using the day-ahead forecast and installed capacity from Energy-Charts. The coal
capacity retired since 2010 is added back at 85 % availability. It bids between 55 % and 95 % of
the recent median German price.

### S4: no cables built after 2010

S4 is S3 with the capacity of every cross-border cable commissioned after 2010 taken away. Only
cables on modelled borders count:

| Cable | Border | MW | In service |
|---|---|---|---|
| Fenno-Skan 2 | SE3–FI | 800 | 2011 |
| Estlink 2 | FI–EE | 650 | 2014 |
| Skagerrak 4 | NO2–DK1 | 700 | 2014 |
| LitPol Link | LT–PL | 500 | 2015 |
| NordBalt | SE4–LT | 700 | 2016 |
| COBRAcable | DK1–NL | 700 | 2019 |
| NordLink | NO2–DE | 1,400 | 2020 |
| Kriegers Flak CGS | DK2–DE | 400 | 2020 |
| ALEGrO | DE–BE | 1,000 | 2020 |

On each of these borders the model scales today's limit in each direction by the share of the
border's typical capacity that remains. NordBalt, LitPol Link, NordLink, COBRAcable and ALEGrO
are the only links on their borders, so those borders close entirely. On the others the older
cables stay (for example Fenno-Skan 1, Estlink 1, Skagerrak 1–3 and Kontek).

Not included:

* cables to Great Britain (North Sea Link, Viking Link), because Great Britain is not modelled
  and its flows stay as they are today;
* the Great Belt link (DK1–DK2), which entered service in 2010, not after;
* reinforcements of AC lines and links inside a country, such as the SE3–SE4 South West Link.

The figures are approximate public values, see `CABLES_SINCE_2010` in `engine/const.py`.

S4 shows **today's** market without those cables. Without them, the region would also have
built and kept other plants and lines, and traded differently. The model captures none of
that. The Baltic states depend most on the removed cables, so their prices change most. In an
hour where a zone cannot balance at all, its price goes to the 4,000 €/MWh bound (see above).
That means the model has no answer for that hour, not that the price would really have been
4,000 €/MWh. *Today's congestion* also keeps the remaining borders at today's flows where they
were congested, so the two border modes can differ more for S4 than for the other scenarios.

## 6. Reactors

| Reactor | Zone | Net MW | Closed |
|---|---|---|---|
| Oskarshamn 1 | SE3 | 473 | 2017 |
| Oskarshamn 2 | SE3 | 638 | 2015/2016 |
| Ringhals 2 | SE3 | 904 | 2019 |
| Ringhals 1 | SE3 | 881 | 2020 |
| Barsebäck 1 | SE4 | 600 | 1999 |
| Barsebäck 2 | SE4 | 600 | 2005 |
| German fleet of 2010 (17 units) | DE-LU | 20,496 | 2011–2023 |

The figures are approximate public values. See `engine/const.py`.

## 7. Validation

The engine was cross-checked against an independent implementation that uses the
[PyPSA](https://pypsa.org) power-system library with the same method. For 12 December 2026,
daily averages agreed to within about €1/MWh in all 18 zones and 5 scenarios. The automated
tests in `tests/` run on synthetic data and check calibration, monotonicity (adding supply never
raises prices) and the integration's behaviour.

## 8. Limitations: read before quoting a number

* **Short run only.** Fuel and CO₂ prices, hydro water values, interconnector build-out and the
  rest of the fleet stay as they are today. Decades of extra nuclear, or of fewer cables, would
  have changed all of these. S4 removes cables but builds nothing in their place.
* **Hydro behaviour.** Nordic hydro producers would bid differently if nuclear output were
  higher (water values). The empirical curves capture only recent behaviour.
* **Grid.** The transport model approximates flow-based coupling. The two border modes bracket
  the effect, but neither is exact.
* **Unobserved ranges.** Large scenario shifts can push a zone into price ranges outside the
  last four weeks. The curves are then extrapolated.
* **Data quality.** Inputs can be revised or missing. Where Energy-Charts has no generation data
  (currently Denmark), a parametric curve is used and noted in diagnostics.

The model is meant to give an order-of-magnitude feel for the question, not an authoritative
answer.
