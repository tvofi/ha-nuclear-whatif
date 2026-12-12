# Privacy

The integration **sends nothing to the project maintainers**. It has no telemetry, analytics,
crash reporting or accounts, and it does not contact any server operated by the maintainers.
The maintainers therefore do not receive or process personal data through the integration.

## What leaves your Home Assistant

Your Home Assistant sends HTTPS requests **directly** to these data providers:

| Host | Operator | Purpose |
|---|---|---|
| `dataportal-api.nordpoolgroup.com` | Nord Pool AS | day-ahead prices and flows |
| `api.energy-charts.info` | Fraunhofer ISE | generation, CZ price, capacity, forecasts |
| `web-api.tp.entsoe.eu` | ENTSO-E | only in ENTSO-E mode, instead of Nord Pool: prices and day-ahead flows |

In ENTSO-E mode your personal security token is sent to ENTSO-E with each request, as ENTSO-E
requires. It is stored in your Home Assistant configuration, never written to logs, and removed
from diagnostics. If Home Assistant's built-in Nord Pool integration is set up, prices are
fetched through it, under the same conditions.

As with any web request, these providers can see your **IP address**, the request time and the
`User-Agent` header (`ha-nuclear-whatif/<version> (+repository URL)`). No other identifying
information is sent: no account, no location, no Home Assistant data. How the providers handle
this is covered by their own privacy policies.

Installing or updating the integration is done by Home Assistant itself, which downloads the
code from GitHub and the SciPy library from PyPI. Those services see your IP address in the
same way, under their own privacy policies.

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

## Issues and reports on GitHub

If you open an issue, pull request or security report, your GitHub username and whatever you
post are visible to the maintainers (and, for public issues, to everyone) and are stored by
GitHub under GitHub's privacy statement. Do not post personal data you do not want to share.
