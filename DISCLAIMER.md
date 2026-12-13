# Disclaimer and important information

**Please read this before you install or use _Nuclear What-If Prices_ (the "Software").**

This document is information for users. It explains what the Software does, what it is not
meant for, and where its data comes from. It **does not change the [license](LICENSE)** and adds
no conditions to it: the code is licensed under the Apache License 2.0, which places no
restrictions on how you use the code. Limits on how the *data* may be used come from the data
providers, not from this project (see section 4). When you set up the integration, it asks you
to confirm that you have understood this.

## 1. The values are hypothetical

The Software estimates what day-ahead electricity prices **might have been** if more nuclear
capacity had been available in Sweden and Germany. These are **counterfactual model estimates**.

* They are **not** real, official, published, forecast or settlement prices.
* They come from a simplified model with many assumptions (see
  [docs/methodology.md](docs/methodology.md)). They may be inaccurate, incomplete or wrong, and
  can differ substantially from what would actually have happened.
* The "Actual" series is the model input as received from the data source. It may be delayed,
  revised or wrong. Do not use this Software as your source of actual prices: use the market
  operator's own publication or a licensed service.

## 2. An experimental hobby project, built with AI

The Software is an **experimental hobby project**. It is not a research product, and no
energy-market expert has validated it.

**How it was built.** Most of the code, the market model, the tests and the documentation were
written with AI coding assistants (large language models), directed by a person. This has
consequences you should know about:

* **Plausible is not correct.** AI-written code and text can read well and still contain
  errors: wrong formulas, wrong units, off-by-one mistakes, or inaccurate or invented figures
  (reactor and cable capacities, commissioning years, market rules).
* **Shared blind spots.** The tests were mostly written with the same tools, so they may miss
  the same mistakes as the code. Passing tests show that the code does what the tests expect,
  not that the model is right.
* **No independent review.** No independent expert has reviewed the model, the data handling
  or this documentation. The cross-check described in the methodology was also done with AI
  help.
* **Legal and licensing text.** The descriptions of the data providers' terms in this
  repository were also written with AI help. They may be incomplete or wrong. Read the
  providers' own terms (section 4).

**Simplified models and assumptions.** The model is a coarse, short-run zonal market model
that rests on many simplifying assumptions (see
[docs/methodology.md](docs/methodology.md#8-limitations-read-before-quoting-a-number)). It keeps
today's fuel prices, hydro behaviour, power fleet and grid, and changes only what each scenario
names. In reality, history would have changed far more than that.

**Experiments and entertainment.** Each counterfactual scenario ("what if the reactors had not
closed", "what if these cables had not been built") is a hypothesis that can never be tested
against what really happened. Its results should mainly be viewed as **experiments and/or
entertainment**: a way to explore the question, not an answer to it. Do not quote them as
evidence in a debate, a report or a decision.

## 3. Purpose: information and education. Not advice

The Software is made for **personal information and education**. Its output is **not**
financial, investment, trading, energy-procurement, legal, regulatory or policy advice. It was
not designed, tested or validated for any use where a wrong or missing value matters. In
particular, it is not suitable for:

* trading, bidding, hedging, pricing, billing, invoicing, settlement or contracts;
* regulatory reporting, or public-policy claims presented as fact;
* any decision with financial, legal or safety consequences;
* controlling equipment (heating, charging, appliances) where a wrong or missing value could
  cause damage, cost or harm.

Nobody should rely on the values. If you use them in automations or decisions anyway, you do so
entirely at your own risk.

## 4. Data sources and their terms (your responsibility)

The repository and the Software **contain no market data**. Each installation fetches data
**directly from the providers' interfaces, on behalf of its user**. If Home Assistant's built-in
Nord Pool integration is set up, day-ahead prices are read through it instead of a separate
request, so the same terms apply. **This project has no
agreement with, licence from or permission of any data provider.** The providers' terms apply
to you when your installation fetches and uses their data. You are responsible for deciding
whether your use is allowed and for complying with those terms. They can change at any time.

| Provider | What is fetched | Terms, as we understand them (check the source) |
|---|---|---|
| **Nord Pool data portal** (Nord Pool AS) | Day-ahead prices and day-ahead flows, for recent days only | The data is read from the same unauthenticated data-portal interface that Home Assistant's built-in Nord Pool integration uses. Nord Pool does not document it as a public API and may change, restrict or block it at any time. Nord Pool's [website terms of use](https://www.nordpoolgroup.com/en/About-us/terms-and-conditions-for-useofwebsite/) (Norwegian law) permit use of its content "in connection with trading on the Nord Pool market, and for analysis or research of your firm or company". They prohibit republishing or redistributing it without Nord Pool's express prior written consent, and state that "Nord Pool does not permit automatic extraction of data or other usage that reduces the performance of the website". Whether and how those terms apply to your installation is for you to assess. Licensed access, including redistribution rights, is sold through Nord Pool's [data services](https://www.nordpoolgroup.com/en/services/power-market-data-services/). |
| **ENTSO-E Transparency Platform** (optional, instead of Nord Pool; ENTSO-E AISBL) | Day-ahead prices and day-ahead scheduled commercial exchanges, with **your own security token** | ENTSO-E provides a machine-to-machine interface for automated access by registered users. Its [terms of use](https://transparencyplatform.zendesk.com/hc/en-us/articles/40921911218961-Legal-Terms-and-Conditions) (Belgian law) require you to mention the ENTSO-E Transparency Platform as the source, prohibit using the ENTSO-E name in a way that suggests sponsorship or endorsement, and require respect for the rights of the "primary owners" of the data. Day-ahead prices and scheduled exchanges are **not** on ENTSO-E's list of data available for free re-use under CC BY 4.0, so publishing them, or results derived from them, may need the primary owner's consent. Your token is personal: do not share it. |
| **Energy-Charts API** (Fraunhofer ISE, [api.energy-charts.info](https://api.energy-charts.info/)) | Generation by type for 15 countries, installed capacity and day-ahead forecasts for Germany, and the day-ahead price for the Czech bidding zone | The API documentation states: "Unless stated otherwise, the data provided by the Energy-Charts API is licensed under the CC BY 4.0 license. Proper attribution to Energy-Charts.info as the source is required." The Czech price is labelled CC BY 4.0 from *Bundesnetzagentur \| SMARD.de*. Day-ahead prices for many other bidding zones (for example SE1–SE3, NO1, FI, EE, LV, LT and SK) are licensed by Energy-Charts for **"private and internal use only"**. **The Software does not request those zones**, and it discards any price response that is not labelled CC BY 4.0. Energy-Charts compiles its data from the ENTSO-E Transparency Platform, the German transmission system operators, EEX and other sources, and rights of those original providers may also apply. The API is rate-limited per IP address and endpoint. Higher limits and commercial access need an agreement with Fraunhofer ISE. |

In practice this means: **use the fetched data, and the prices calculated from it, privately
and non-commercially, and do not republish them**, unless you have obtained the rights you need
from the providers. This limit comes from the providers' terms for their data. It is not a
condition of the Software's license.

To keep its footprint small, the Software:

* only runs on the user's own Home Assistant, for that user. It identifies itself honestly in
  its User-Agent, so a provider can recognise, contact or block it;
* does not upload, share, mirror or redistribute provider data or model output anywhere;
* requests each day's data once and spaces requests several seconds apart. It backs off when
  told to and never retries an authentication or authorisation refusal (HTTP 401/403);
* only requests recent days that the provider serves without login. It deletes cached raw
  provider data once it is no longer needed, so it does not build an archive;
* uses Energy-Charts data only as model input; no Energy-Charts value is shown as such;
* shows source attribution on every sensor.

These measures reduce load. They do not amount to a licence, and the maintainers do not claim
that they make your use compliant with any provider's terms.

**Attribution for Energy-Charts data (CC BY 4.0).**

* Generation, installed-capacity and forecast data: © Fraunhofer ISE,
  [energy-charts.info](https://energy-charts.info), licensed under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
* Czech day-ahead prices: Bundesnetzagentur | SMARD.de, licensed under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), obtained via energy-charts.info.
* Original data partly comes from the ENTSO-E Transparency Platform.
* In ENTSO-E mode, day-ahead prices and scheduled exchanges: source ENTSO-E Transparency
  Platform.

The Software modifies this data: it is aggregated, resampled and used to fit a model. The
displayed values are model output, not provider data. The licensors provide the data without
warranties.

**Do not share provider data.** Publishing the "Actual" series, or anything from which the
providers' prices can be read or reconstructed (screenshots, public dashboards, exports), is
redistribution under the providers' terms and needs their written consent. The hypothetical
scenario values are derived from provider data, and providers may regard publishing them as
redistribution of derived data too. Where a CC BY 4.0 source is involved, give the required
attribution.

If a provider tells us that it objects to this use, we will change or withdraw the affected
functionality, and we will not try to evade a block. Rights holders can reach the maintainers
through the contact options in [SECURITY.md](SECURITY.md) or by opening an issue.

## 5. No affiliation, endorsement or sponsorship

This is an independent community project. It is **not** affiliated with, endorsed, sponsored,
licensed or approved by:

* Nord Pool AS or Euronext;
* Fraunhofer ISE / Energy-Charts;
* EPEX SPOT;
* ENTSO-E;
* the Bundesnetzagentur / SMARD;
* any transmission system operator, or any reactor owner or operator;
* Home Assistant, Nabu Casa, the Open Home Foundation or HACS.

All product names, trademarks and registered trademarks are the property of their respective
owners. They are used only to identify data sources, places and compatibility, and their use
does not imply any endorsement. Reactor and bidding-zone names refer to public facts.

## 6. No warranty, no liability

The Software is licensed under the [Apache License 2.0](LICENSE). Sections 7 (Disclaimer of
Warranty) and 8 (Limitation of Liability) of the license apply. This section only restates them
in plain words; where they differ, the license text prevails.

* The Software and its output are provided **"AS IS", WITHOUT WARRANTIES OR CONDITIONS OF ANY
  KIND**, express or implied. Nobody promises that the values are accurate, complete, timely or
  available, or that the Software is fit for any particular purpose.
* To the **extent permitted by applicable law**, the authors, maintainers and contributors are
  **not liable for any damages** arising from the use of, or inability to use, the Software or
  its output. This includes financial loss, energy costs and lost data, whether direct,
  indirect, incidental or consequential.

Nothing in this document or in the license excludes or limits liability that cannot be excluded
or limited under mandatory law, for example for intent or gross negligence.

## 7. Non-commercial open-source project

The Software is free and open-source software, developed by volunteers in their spare time and
supplied **outside the course of any commercial activity**. The maintainers:

* charge nothing for it;
* do not sell support or services around it;
* accept no payments or donations for it;
* do not require or collect personal data (see [PRIVACY.md](PRIVACY.md)).

It is not a commercial product, carries no CE marking, and comes with no commitment to support
or security updates.

## 8. Availability and changes

Data providers can change, restrict or shut down their interfaces at any time, and the Software
may stop working without notice. The maintainers have no obligation to provide support, updates,
fixes or continued availability.

---

*This document is not legal advice. If you need certainty about your own use, consult a
qualified lawyer.*
