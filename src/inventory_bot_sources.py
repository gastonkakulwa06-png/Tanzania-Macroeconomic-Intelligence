import csv
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
REPORT_DIR = BASE_DIR / "reports"
INVENTORY_FILE = REPORT_DIR / "bot_source_inventory.csv"
DICTIONARY_FILE = REPORT_DIR / "bot_data_dictionary.md"
FEASIBILITY_FILE = REPORT_DIR / "bot_source_feasibility_report.md"


def file_sha256(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


INVENTORY_ROWS = [
    {
        "indicator_name": "USD/TZS indicative exchange rate",
        "source_institution": "Bank of Tanzania",
        "source_title": "Exchange Rates",
        "source_url": "https://www.bot.go.tz/ExchangeRate/excRates?lang=en",
        "source_type": "Official dynamic HTML page",
        "publication_format": "HTML",
        "observation_frequency": "Unknown",
        "publication_frequency": "Unknown",
        "historical_coverage": "Unknown; the current official page reported Exchange Rates Unavailable and the previous-rates page had no displayed records.",
        "latest_observation_date": "Unknown",
        "unit": "TZS per USD",
        "currency": "USD; TZS",
        "data_fields_available": "Indicative USD/TZS exchange rate; displayed fields on the current page unavailable.",
        "machine_readable": "Unknown",
        "download_available": "No direct download established",
        "access_method": "HTML page / manual date selection",
        "extraction_complexity": "Access method not yet established",
        "reliability_notes": "Official BoT source; page currently unavailable for observations.",
        "limitations": "Do not treat IFEM weighted-average rates as the same measure as an indicative exchange rate.",
        "verification_status": "Official URL verified; live observations unavailable",
    },
    {
        "indicator_name": "IFEM turnover and weighted-average exchange rate",
        "source_institution": "Bank of Tanzania",
        "source_title": "Interbank Foreign Exchange Market Summary",
        "source_url": "https://www.bot.go.tz/FinancialMarket/ifem",
        "source_type": "Official HTML table",
        "publication_format": "HTML",
        "observation_frequency": "Trading-date observations; not every calendar day",
        "publication_frequency": "Official page updates; exact publication cadence Unknown",
        "historical_coverage": "Visible table: at least 2025-09-01 to 2026-06-04; earlier coverage Unknown",
        "latest_observation_date": "2026-06-04",
        "unit": "Volume in the source table; TZS per traded foreign currency unit",
        "currency": "Source table header showed Million EUR, while the page text describes transactions against the Tanzanian shilling; currency labeling requires clarification.",
        "data_fields_available": "Date; turnover/volume; low; high; weighted average",
        "machine_readable": "Partial - HTML table",
        "download_available": "No direct CSV or Excel download established",
        "access_method": "HTML table extraction",
        "extraction_complexity": "Medium",
        "reliability_notes": "Official BoT IFEM source. BoT describes IFEM transactions as actual traded transactions.",
        "limitations": "Currency column label and table field units require confirmation; possible duplicate or missing trading dates must be checked.",
        "verification_status": "Official URL and visible table fields verified",
    },
    {
        "indicator_name": "Seven-day Interbank Cash Market rate",
        "source_institution": "Bank of Tanzania",
        "source_title": "7 Day IBCM",
        "source_url": "https://www.bot.go.tz/ibcm/ibcm7daysList",
        "source_type": "Official HTML table",
        "publication_format": "HTML",
        "observation_frequency": "Trading-date observations",
        "publication_frequency": "Official page updates; exact publication cadence Unknown",
        "historical_coverage": "Unknown; visible records extend into 2025",
        "latest_observation_date": "2026-12-24",
        "unit": "Percent per annum",
        "currency": "TZS",
        "data_fields_available": "Trade date; traded volume in million TZS; maximum rate; minimum rate; weighted average",
        "machine_readable": "Partial - HTML table",
        "download_available": "No direct CSV or Excel download established",
        "access_method": "HTML table extraction",
        "extraction_complexity": "Medium",
        "reliability_notes": "Official BoT IBCM table.",
        "limitations": "Distinguish seven-day tenor from overnight; trading days can be irregular.",
        "verification_status": "Official URL and visible table fields verified",
    },
    {
        "indicator_name": "Overnight interbank rate",
        "source_institution": "Bank of Tanzania",
        "source_title": "Overnight IBCM",
        "source_url": "https://www.bot.go.tz/ibcm",
        "source_type": "Official HTML table",
        "publication_format": "HTML",
        "observation_frequency": "Trading-date observations",
        "publication_frequency": "Official page updates; exact publication cadence Unknown",
        "historical_coverage": "Unknown; visible records extend into 2025",
        "latest_observation_date": "2026-12-23",
        "unit": "Percent per annum",
        "currency": "TZS",
        "data_fields_available": "Trade date; traded volume in million TZS; maximum rate; minimum rate; weighted average",
        "machine_readable": "Partial - HTML table",
        "download_available": "No direct CSV or Excel download established",
        "access_method": "HTML table extraction",
        "extraction_complexity": "Medium",
        "reliability_notes": "Official BoT IBCM table.",
        "limitations": "Do not combine with seven-day IBCM rates; they have different tenors.",
        "verification_status": "Official URL and visible table fields verified",
    },
    {
        "indicator_name": "Treasury bill auction yields",
        "source_institution": "Bank of Tanzania",
        "source_title": "Treasury Bills Auction Results",
        "source_url": "https://www.bot.go.tz/TBills",
        "source_type": "Official HTML list plus official browser AJAX detail endpoint",
        "publication_format": "HTML table and JSON response from Tbills/getTbillsDetails",
        "observation_frequency": "Auction date and maturity-tenor specific",
        "publication_frequency": "Auction schedule; exact publication cadence Unknown",
        "historical_coverage": "Visible auction archive at least 2012-09-12 to 2026-12-16; earlier coverage Unknown",
        "latest_observation_date": "2026-12-16",
        "unit": "Percent per annum for weighted-average yield; price/100 for bid and successful-bid prices",
        "currency": "TZS",
        "data_fields_available": "Auction number; auction date; maturity date; maturity tenor; bid prices; minimum successful price; weighted-average price; weighted-average yield",
        "machine_readable": "Partial - auction list HTML and JSON detail response",
        "download_available": "No direct CSV or Excel download established",
        "access_method": "HTML auction index plus official AJAX POST",
        "extraction_complexity": "Medium - endpoint parameter au_no",
        "reliability_notes": "Official BoT auction archive. The browser handler POSTs au_no to Tbills/getTbillsDetails.",
        "limitations": "Auction date differs from maturity and settlement dates. Preserve tenure and price/yield fields separately.",
        "verification_status": "Official page and auction-detail endpoint verified for auction 1212",
    },
    {
        "indicator_name": "Treasury bill auction volumes and bids",
        "source_institution": "Bank of Tanzania",
        "source_title": "Treasury Bills Auction Results",
        "source_url": "https://www.bot.go.tz/TBills",
        "source_type": "Official HTML list plus official browser AJAX detail endpoint",
        "publication_format": "HTML table and JSON response",
        "observation_frequency": "Auction date and maturity-tenor specific",
        "publication_frequency": "Auction schedule; exact publication cadence Unknown",
        "historical_coverage": "Visible auction archive at least 2012-09-12 to 2026-12-16; earlier coverage Unknown",
        "latest_observation_date": "2026-12-16",
        "unit": "TZS million",
        "currency": "TZS",
        "data_fields_available": "Number of bids; successful bids; amount offered; amount tendered; over/under subscription; successful bid amount",
        "machine_readable": "Partial - auction list HTML and JSON detail response",
        "download_available": "No direct CSV or Excel download established",
        "access_method": "HTML auction index plus official AJAX POST",
        "extraction_complexity": "Medium - endpoint parameter au_no",
        "reliability_notes": "Official BoT auction detail endpoint.",
        "limitations": "Do not use amount tendered or successful bid amount as offered amount or vice versa.",
        "verification_status": "Official page and auction-detail endpoint verified for auction 1212",
    },
    {
        "indicator_name": "Government bond auction yields and results",
        "source_institution": "Bank of Tanzania",
        "source_title": "Treasury Bonds Auction Results",
        "source_url": "https://www.bot.go.tz/TBonds",
        "source_type": "Official HTML list plus official browser AJAX detail endpoint",
        "publication_format": "HTML table and JSON response",
        "observation_frequency": "Auction date and maturity/coupon specific",
        "publication_frequency": "Auction schedule; exact publication cadence Unknown",
        "historical_coverage": "Visible auction archive at least 2018-12-19 to 2026-12-10; earlier coverage Unknown",
        "latest_observation_date": "2026-12-10",
        "unit": "Percent for coupon and weighted-average yields; TZS million for amounts",
        "currency": "TZS",
        "data_fields_available": "Bond title and coupon; auction number; issue; auction date; ISIN; maturity/redemption date; competitive/non-competitive bids; bid counts; weighted-average price; weighted-average yield-to-maturity; weighted-average coupon yield; offered/tendered/under-or-over subscribed/successful amounts",
        "machine_readable": "Partial - auction list HTML and JSON detail response",
        "download_available": "No direct CSV or Excel download established",
        "access_method": "HTML auction index plus official AJAX POST",
        "extraction_complexity": "Medium to High - endpoint parameters au_no and au_days",
        "reliability_notes": "Official BoT auction archive. Browser handler POSTs au_no and au_days to TBonds/AuctionSummaries.",
        "limitations": "Coupon, weighted-average coupon yield and yield-to-maturity are different measures. Competitive and non-competitive fields have scheme-dependent availability.",
        "verification_status": "Official page and auction-detail endpoint verified for auction 700",
    },
    {
        "indicator_name": "Government securities yield curve",
        "source_institution": "Bank of Tanzania",
        "source_title": "Market Yield Curve",
        "source_url": "https://market-yields.bot.go.tz/",
        "source_type": "Official JavaScript yield-curve application",
        "publication_format": "Interactive chart and client-generated XLSX",
        "observation_frequency": "Unknown",
        "publication_frequency": "Unknown",
        "historical_coverage": "Unknown",
        "latest_observation_date": "Unknown",
        "unit": "Yield percent by tenor/time to maturity",
        "currency": "TZS securities; no foreign-currency exchange rate",
        "data_fields_available": "Tenor/time to maturity; yield curve values; date; chart data; XLSX export",
        "machine_readable": "Yes via UI-generated XLSX; direct API not established",
        "download_available": "Yes - UI Download button generates YieldCurve.xlsx",
        "access_method": "Official JavaScript application / manual XLSX download",
        "extraction_complexity": "Medium to High",
        "reliability_notes": "Official BoT subdomain. The current app includes a client-side XLSX export.",
        "limitations": "Direct data endpoint and historical coverage are not established from the public bundle; confirm curve methodology and data revisions.",
        "verification_status": "Official subdomain and XLSX export behavior verified; data API Unknown",
    },
    {
        "indicator_name": "Supporting domestic financial market observations",
        "source_institution": "Bank of Tanzania",
        "source_title": "Weekly Financial Markets Report",
        "source_url": "https://www.bot.go.tz/publications/Filter/54?dir=5",
        "source_type": "Official PDF publication archive",
        "publication_format": "PDF",
        "observation_frequency": "Mixed; use the date/period recorded in each table",
        "publication_frequency": "Weekly",
        "historical_coverage": "Visible archive includes 2026; earlier coverage not established",
        "latest_observation_date": "2026-12-22 (archive publication date; report covered 21 Dec 2026)",
        "unit": "Mixed by table",
        "currency": "TZS and USD as table-specific",
        "data_fields_available": "IFEM, interbank rates, government securities, exchange-related and other financial-market tables",
        "machine_readable": "No direct spreadsheet or CSV established",
        "download_available": "Yes - PDF download links",
        "access_method": "Manual or automated PDF download; PDF table extraction",
        "extraction_complexity": "High",
        "reliability_notes": "Official BoT weekly publication archive.",
        "limitations": "PDF table boundaries and page numbers vary. Weekly data can repeat monthly publication observations.",
        "verification_status": "Official archive and visible download links verified",
    },
    {
        "indicator_name": "Supporting monthly macroeconomic and financial observations",
        "source_institution": "Bank of Tanzania",
        "source_title": "Monthly Economic Review",
        "source_url": "https://www.bot.go.tz/Publications/Filter/1",
        "source_type": "Official PDF publication archive",
        "publication_format": "PDF",
        "observation_frequency": "Monthly and mixed table frequencies",
        "publication_frequency": "Monthly",
        "historical_coverage": "Visible archive at least 2020-01 to 2026-11; earlier coverage not established",
        "latest_observation_date": "2026-11-30 (November 2026 review; archive publication 2026-12-03)",
        "unit": "Mixed by table",
        "currency": "TZS and USD as table-specific",
        "data_fields_available": "Macroeconomic and financial-market summaries, including financial market indicators where reported",
        "machine_readable": "No direct spreadsheet or CSV established",
        "download_available": "Yes - PDF download links",
        "access_method": "Manual or automated PDF download; PDF table extraction",
        "extraction_complexity": "High",
        "reliability_notes": "Official BoT monthly publication archive.",
        "limitations": "PDF tables can use publication date, observation period and revisions differently across releases.",
        "verification_status": "Official archive and visible download links verified",
    },
]


COLUMNS = [
    "indicator_name",
    "source_institution",
    "source_title",
    "source_url",
    "source_type",
    "publication_format",
    "observation_frequency",
    "publication_frequency",
    "historical_coverage",
    "latest_observation_date",
    "unit",
    "currency",
    "data_fields_available",
    "machine_readable",
    "download_available",
    "access_method",
    "extraction_complexity",
    "reliability_notes",
    "limitations",
    "verification_status",
]


def write_inventory() -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    with INVENTORY_FILE.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(INVENTORY_ROWS)


def write_dictionary() -> None:
    content = """# Bank of Tanzania Macroeconomic Data Dictionary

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
"""
    DICTIONARY_FILE.write_text(content, encoding="utf-8")


def write_feasibility() -> None:
    content = """# Bank of Tanzania Source Feasibility Report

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
"""
    FEASIBILITY_FILE.write_text(content, encoding="utf-8")


def main() -> None:
    write_inventory()
    write_dictionary()
    write_feasibility()
    print("BoT source inventory created")
    print(f"- {INVENTORY_FILE}")
    print(f"- {DICTIONARY_FILE}")
    print(f"- {FEASIBILITY_FILE}")
    print(f"Indicator/source rows: {len(INVENTORY_ROWS)}")
    print("Core indicator rows: 8")
    print("Supporting publication rows: 2")


if __name__ == "__main__":
    main()
