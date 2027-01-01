# Bank of Tanzania Macroeconomic Data Dictionary

## USD/TZS indicative exchange rate

- **What it measures:** Officially displayed indicative Tanzanian shilling exchange rate for US dollars.
- **Economic meaning:** A reference indicator for currency value and external-finance conditions.
- **Unit:** Tanzanian shillings per US dollar.
- **Observation frequency:** Unknown from the current official page.
- **Difference:** This is distinct from the IFEM weighted-average exchange rate, which describes actual interbank transactions.
- **Potential use:** Exchange-rate trend analysis and descriptive links to inflation or external-sector conditions.
- **Limitation:** The current official page reported unavailable exchange rates, and no historical series was established.

## IFEM turnover and weighted-average exchange rate

- **What it measures:** IFEM transaction value/turnover and high, low and weighted-average exchange-rate values for actual interbank foreign-exchange transactions.
- **Economic meaning:** Shows traded foreign-exchange liquidity and the price at which interbank transactions occurred.
- **Unit:** Turnover/volume in the currency stated by the source table and TZS per foreign-currency unit.
- **Observation frequency:** Trading-date observations; not every calendar day.
- **Difference:** Unlike an indicative rate, the IFEM weighted average is derived from traded interbank transactions.
- **Potential use:** Liquidity, exchange-market stress and FX pressure analysis.
- **Limitation:** The displayed page showed a EUR-labelled volume header; exact currency labeling requires BoT confirmation.

## Seven-day IBCM rate

- **What it measures:** The market rate for seven-day interbank cash transactions, including traded volume and high, low and weighted-average rates.
- **Economic meaning:** A short-maturity wholesale funding rate reflecting one-week interbank liquidity conditions.
- **Unit:** Percent per annum; volume in million TZS.
- **Observation frequency:** Trading dates.
- **Difference:** The seven-day IBCM is a fixed seven-day tenor, unlike the overnight IBCM.
- **Potential use:** Short-term liquidity and monetary-condition analysis.
- **Limitation:** Trading dates are irregular and should not be forward-filled.

## Overnight interbank rate

- **What it measures:** Overnight interbank cash-market volume and high, low and weighted-average rates.
- **Economic meaning:** Signals day-to-day wholesale funding pressure and liquidity tightness.
- **Unit:** Percent per annum; volume in million TZS.
- **Observation frequency:** Trading dates.
- **Difference:** It is one-business-day tenor, not a seven-day IBCM rate.
- **Potential use:** High-frequency liquidity and monetary-policy transmission analysis.
- **Limitation:** Absence of a date can mean no published transaction or an access gap; it must not be converted to zero.

## Treasury bill auction yields

- **What it measures:** Treasury bill maturity-specific yields, bid prices and weighted-average successful-bid prices.
- **Economic meaning:** Measures short-term government borrowing costs and market expectations.
- **Unit:** Percent per annum for yield; price per 100 for prices.
- **Observation frequency:** Auction date and 35-, 91-, 182- and 364-day tenors.
- **Difference:** Yield is a maturity-annualized return measure; the tender price is the quoted bid or successful price per 100.
- **Potential use:** Yield-curve, monetary-policy and short-term government-financing analysis.
- **Limitation:** Auction date, settlement date and maturity date are different fields and must remain separate.

## Treasury bill auction volumes and bids

- **What it measures:** Number of bids, successful bids, amount offered, tendered, over/under subscription and successful amount.
- **Economic meaning:** Measures demand and allotment for short-term government securities.
- **Unit:** TZS million for amounts; bid counts are counts.
- **Observation frequency:** Auction date and maturity-tenor specific.
- **Difference:** Offered amount is the amount sought; tendered amount is bids received; successful amount is allotted demand.
- **Potential use:** Public-financing demand and auction absorption analysis.
- **Limitation:** Never combine offered, tendered and successful amounts as if they were the same quantity.

## Government bond auction yields and results

- **What it measures:** Bond coupon, maturity, bid counts, prices, weighted-average yield-to-maturity, weighted-average coupon yield and amount fields.
- **Economic meaning:** Measures medium- and long-term government borrowing costs and auction demand.
- **Unit:** Percent for coupon and yields; TZS million for amounts.
- **Observation frequency:** Auction date and bond maturity/coupon specific.
- **Difference:** Treasury bonds differ from Treasury bills in maturity, coupon structure and yield conventions.
- **Potential use:** Term structure, fiscal-financing and duration-sensitive analysis.
- **Limitation:** Coupon yield, yield-to-maturity and price per 100 must not be combined as one variable.

## Government securities yield curve

- **What it measures:** Government-security yields across maturities/time to maturity.
- **Economic meaning:** Describes the term structure of Tanzanian government borrowing costs.
- **Unit:** Yield percent; tenor in years or days depending on the application.
- **Observation frequency:** Unknown.
- **Difference:** The yield curve summarizes multiple maturities, whereas individual auction yields are single-auction observations.
- **Potential use:** Macroeconomic term-premium and monetary-condition analysis after methodology confirmation.
- **Limitation:** The public page exports XLSX through the client app, but direct coverage and methodology require clarification.

## Supporting weekly financial-market reports

- **What it measures:** A recurring narrative and table summary of financial-market conditions.
- **Economic meaning:** Provides contextual cross-validation for exchange, interbank and government-securities measures.
- **Unit:** Mixed.
- **Observation frequency:** Reporting tables may contain daily or weekly observations.
- **Difference:** It is a publication series, not a clean observation-level dataset.
- **Potential use:** Context and cross-source revision checks.
- **Limitation:** PDF table structures may change and rows may repeat observations published elsewhere.

## Supporting Monthly Economic Reviews

- **What it measures:** Monthly economic and financial-sector summaries.
- **Economic meaning:** Provides contextual macroeconomic interpretation and aggregate market statistics.
- **Unit:** Mixed.
- **Observation frequency:** Monthly publication with mixed underlying table frequencies.
- **Difference:** It is a publication, not a raw transaction or auction dataset.
- **Potential use:** Contextual integration with inflation and external-sector indicators.
- **Limitation:** Publication dates differ from observation dates and tables require PDF extraction.
