# Privacy

The project maintainers **do not collect, receive, store or process any personal data**.
The integration has no telemetry, analytics, crash reporting or accounts, and it does not
contact any server operated by the maintainers.

## What leaves your Home Assistant

Your Home Assistant sends HTTPS requests **directly** to two public data providers:

| Host | Operator | Purpose |
|---|---|---|
| `dataportal-api.nordpoolgroup.com` | Nord Pool AS | day-ahead prices and flows |
| `api.energy-charts.info` | Fraunhofer ISE | generation, prices, capacity, forecasts |

As with any web request, these providers can see your **IP address**, the request time and the
`User-Agent` header (`ha-nuclear-whatif/<version> (+repository URL)`). No other identifying
information is sent: no account, no location, no Home Assistant data. How the providers handle
this is covered by their own privacy policies.

## What is stored on your machine

* `.storage/nuclear_whatif.<entry_id>.cache`: a reduced copy of the fetched input data.
* `.storage/nuclear_whatif.<entry_id>.results`: the computed prices (at most 60 days plus tomorrow).
* Hourly long-term statistics in the Home Assistant recorder database.

All of this stays on your machine. Removing the integration deletes the two `.storage` files.
The recorder statistics can be deleted under *Developer tools → Statistics*.

## Diagnostics

If you download diagnostics to attach to a bug report, the file contains your integration
settings and model metadata (status, errors, calibration error), but no prices or provider data.
Review it before you share it.
