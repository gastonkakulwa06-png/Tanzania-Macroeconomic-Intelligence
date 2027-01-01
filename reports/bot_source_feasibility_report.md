# Bank of Tanzania Source Feasibility Report

## 1. Executive summary

BoT provides official HTML pages for exchange rates, IFEM, overnight IBCM, seven-day IBCM and government-securities auction lists. Treasury-bill and treasury-bond detail pages expose official browser POST endpoints. A yield-curve application provides a browser-generated XLSX download. The Monthly Economic Review and Weekly Financial Markets Report are downloadable PDFs.

No official BoT CSV or official API was established for the ordinary exchange, IFEM or IBCM tables. The auction detail endpoints are browser services rather than documented public APIs. The yield-curve app may provide an XLSX export, but its direct data API and complete historical coverage require clarification.

## 2. Official sources discovered

- https://www.bot.go.tz/
- https://www.bot.go.tz/FinancialMarket/Instruments?lang=en
- https://www.bot.go.tz/ExchangeRate/excRates?lang=en
- https://www.bot.go.tz/ExchangeRate/previous_rates
- https://www.bot.go.tz/FinancialMarket/ifem
- https://www.bot.go.tz/ibcm
- https://www.bot.go.tz/ibcm/ibcm7daysList
- https://www.bot.go.tz/TBills
- https://www.bot.go.tz/TBonds
- https://market-yields.bot.go.tz/
- https://www.bot.go.tz/publications/Filter/54?dir=5
- https://www.bot.go.tz/Publications/Filter/1

## 3. Indicator coverage

The inventory covers:

1. Indicative USD/TZS exchange rate
2. IFEM turnover and weighted-average exchange rate
3. Seven-day IBCM rate
4. Overnight interbank rate
5. Treasury-bill auction yields
6. Treasury-bill bid and volume results
7. Government-bond auction yields and results
8. Government-securities yield curve

It also documents the two supporting publication sources.

## 4. Machine-readable data availability

### Strongest confirmed machine-readable candidates

- Treasury-bill auction details: official browser POST endpoint at `Tbills/getTbillsDetails`, with a JSON response.
- Treasury-bond auction details: official browser POST endpoint at `TBonds/AuctionSummaries`, with a JSON response.
- Yield curve: client-generated `YieldCurve.xlsx` download.

### HTML-table candidates

- IFEM summary
- Overnight IBCM
- Seven-day IBCM
- Auction index pages

These require HTML parsing. No direct CSV or spreadsheet download was established for them.

### PDF candidates

- Weekly Financial Markets Report
- Monthly Economic Review

No direct structured tables were established for these PDFs.

## 5. Extraction difficulties

- The exchange-rate page currently reported unavailable observations.
- The IFEM page has an inconsistent or unclear currency-label context and needs BoT confirmation.
- HTML table layouts and DataTable behavior may vary.
- Auction detail endpoints are browser-facing and can change without an official API contract.
- Auction dates, settlement dates and maturity dates are not interchangeable.
- Weekly and monthly PDFs require table identification and OCR/table parsing.
- Yield-curve direct API, revision policy and historical coverage are not established.
- Missing dates may reflect no trading/auction or no publication; they must not be filled with zero.

## 6. Important methodological differences

- Indicative USD/TZS exchange rates are not the same as IFEM weighted-average transaction rates.
- Overnight IBCM and seven-day IBCM are different tenors.
- Treasury-bill yields, Treasury-bond coupon yields and yield-to-maturity are different concepts.
- Amount offered, bids received/tendered, successful bids and successful amount must remain separate fields.
- Auction date, settlement date and maturity/redemption date must remain separate.
- Weekly and monthly publications may repeat or revise underlying observations.

## 7. Recommended ingestion priority

1. Treasury-bill auction results and maturity-tenor yields
2. Treasury-bond auction results and yield-to-maturity
3. Overnight and seven-day IBCM HTML tables
4. IFEM turnover and weighted-average rates
5. Yield curve
6. Indicative USD/TZS exchange rates
7. Weekly and monthly PDFs as contextual/validation sources

Priority reflects the observed official structure and relative source separateness, not a forecast of analytical value.

## 8. Unresolved questions requiring BoT clarification

- Does BoT publish an official API or supported export for exchange rates, IFEM and IBCM?
- What is the exact currency/field meaning of the IFEM turnover column?
- What is the complete historical coverage of each IFEM and IBCM series?
- Is the exchange-rate page's previous-rate service available for historical access, and are there missing-date/revision rules?
- Are auction endpoint parameters stable and documented?
- How should competitive and non-competitive bond quantities be combined or retained separately?
- What is the yield-curve methodology, revision policy and direct data endpoint?
- Are weekly and monthly publications revised after release?
- How should auction dates be mapped to settlement and observation dates?

## 9. Historical coverage evidence

- Treasury-bill archive: visible at least 2012-09-12 to 2026-12-16.
- Treasury-bond archive: visible at least 2018-12-19 to 2026-12-10.
- IFEM table: visible at least 2025-09-01 to 2026-06-04.
- Weekly report archive: visible 2026 publication entries.
- Monthly Economic Review: visible at least January 2020 to November 2026.
- Older coverage for IFEM, IBCM, exchange rates and yield curve remains Unknown.

## 10. Verification date

Official sources were inspected on 2026-12-27. Page availability and coverage can change.
