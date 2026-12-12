# Disclaimer

**Please read this before you install or use _Nuclear What-If Prices_ (the "Software").**
By installing or using the Software you confirm that you have read and accepted this
disclaimer, the [license](LICENSE) and the terms of the data providers listed below.
The integration asks you to confirm this when you set it up.

## 1. The values are hypothetical

The Software estimates what day-ahead electricity prices **might have been** if more nuclear
capacity had been available in Sweden and Germany. These are **counterfactual model estimates**.

* They are **not** real, official, published, forecast or settlement prices.
* They come from a simplified model with many assumptions (see
  [docs/methodology.md](docs/methodology.md)). They may be inaccurate, incomplete or wrong, and
  can differ substantially from what would actually have happened.
* The "Actual" series is the model input as received from the data source. It may be delayed,
  revised or wrong. For authoritative prices, always use the official publication of the market
  operator.

## 2. Not advice. Not for commercial, financial or critical use

The Software and its output are for **private, personal and non-commercial information and
education only**. They are **not** financial, investment, trading, energy-procurement, legal,
regulatory or policy advice. Do **not** use them:

* for trading, bidding, hedging, pricing, billing, invoicing, settlement or contracts;
* for commercial purposes of any kind, including resale, publication or redistribution of
  the output;
* for regulatory reporting, public-policy claims presented as fact, or any decision with
  financial, legal or safety consequences;
* to control equipment where a wrong or missing value could cause damage, cost or harm.

If you use the values in automations anyway, you do so entirely at your own risk.

## 3. Data sources and their terms (your responsibility)

The repository and the Software **contain no market data**. Each installation fetches data
**directly from the providers' public interfaces on behalf of its user**. You are solely
responsible for making sure that your use complies with each provider's terms, which can change
at any time:

| Provider | What is fetched | Terms, as we understand them (check the source) |
|---|---|---|
| **Nord Pool data portal** (Nord Pool AS) | Day-ahead prices and day-ahead flows | The [website terms of use](https://www.nordpoolgroup.com/en/About-us/terms-and-conditions-for-useofwebsite/) allow use for internal analysis and research. They prohibit republishing or redistributing content without Nord Pool's express prior written consent, and "automatic extraction of data, or other usage that reduces the performance of the website". Commercial and redistribution use needs a [paid licence](https://www.nordpoolgroup.com/en/services/power-market-data-services/). |
| **Energy-Charts** (Fraunhofer ISE) | Generation by type, prices for some zones, installed capacity, forecasts | Each [API](https://api.energy-charts.info/) response names its licence. Several bidding zones are licensed for **"private and internal use only"**, and external or commercial use is prohibited. Other series are **CC BY 4.0** with attribution to *energy-charts.info* and/or *Bundesnetzagentur \| SMARD.de*. The API is rate-limited per IP address. |

To respect these terms, the Software:

* only runs on the user's own Home Assistant, for that user;
* does not upload, share, mirror or redistribute provider data or model output anywhere;
* throttles requests well below the published limits, caches finished days permanently, and
  only fetches what is missing;
* shows source attribution on every price sensor.

**Sharing output publicly** (for example screenshots, dashboards or exports on the internet)
may count as redistributing data or derived data under the providers' terms. Check those terms
first. Where a CC BY 4.0 source is involved, give the required attribution.

If a provider tells us that it objects to this use, we will change or withdraw the affected
functionality. Rights holders can reach the maintainers through the contact options in
[SECURITY.md](SECURITY.md) or by opening an issue.

## 4. No affiliation, endorsement or sponsorship

This is an independent community project. It is **not** affiliated with, endorsed, sponsored or
approved by Nord Pool AS or Euronext, Fraunhofer ISE / Energy-Charts, EPEX SPOT, the
Bundesnetzagentur / SMARD, any transmission system operator, any reactor owner or operator,
Home Assistant, Nabu Casa, the Open Home Foundation or HACS.

All product names, trademarks and registered trademarks are the property of their respective
owners. They are used only to identify data sources, places and compatibility (nominative use).
Their use does not imply any endorsement. Reactor and bidding-zone names refer to public facts.

## 5. No warranty and limitation of liability

The Software is licensed under the [Apache License 2.0](LICENSE). It is provided **"AS IS",
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND**, express or implied. This includes, without
limitation, any warranties of title, non-infringement, merchantability, fitness for a particular
purpose, accuracy, completeness, timeliness or availability (License, section 7).

To the **maximum extent permitted by applicable law**, in no event shall the authors,
maintainers, contributors or copyright holders be liable for any damages arising from the use of
or inability to use the Software or its output. This covers direct, indirect, special,
incidental, consequential and punitive damages, including financial loss, lost profits, lost data,
energy costs, and costs of substitute goods or services. It applies under any legal theory, even if
advised of the possibility of such damages (License, section 8).

Nothing in this disclaimer excludes or limits liability that cannot be excluded or limited under
mandatory applicable law (for example liability for intent or gross negligence, or for death or
personal injury, where such limits are not permitted). If any part of this disclaimer is held
unenforceable, the rest remains in effect.

## 6. Non-commercial open-source project

The Software is free and open-source software. It is developed and supplied **outside the course
of any commercial activity**. The maintainers charge nothing for it, do not sell support or
services around it, do not accept payment for it, and do not use it to collect personal data (see
[PRIVACY.md](PRIVACY.md)).

## 7. Availability and changes

Data providers can change, restrict or shut down their interfaces at any time, and the Software
may stop working without notice. The maintainers have no obligation to provide support, updates,
fixes or continued availability.

---

*This disclaimer is not legal advice. If you need certainty about your own use, consult a
qualified lawyer.*
