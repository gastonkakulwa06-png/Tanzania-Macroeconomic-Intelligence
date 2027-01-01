# Tanzania Economic Intelligence

A dashboard for tracking Tanzanian inflation and Treasury bill yields, testing
how well they can be forecast, and exploring how indicators move together.

Independent project using public NBS and Bank of Tanzania data. Not an official
publication and not financial advice.

![Dashboard](docs/dashboard.png)

## What it does

- Monitors headline inflation and 91, 182 and 364-day Treasury bill yields
- Compares naive, drift, ARIMA, SARIMA, VAR and XGBoost on past data
- Shows forecasts with empirical 80% error ranges
- Explores lead/lag relationships between indicators
- Filters and downloads the data, with a short summary report

## What we found so far

No model is reliably better than assuming "no change". The dashboard says so on
the forecast page. Inflation history here is short (December 2020 onwards).

## Run it

```
pip install -r requirements-app.txt
python src/run_pipeline.py
python -m streamlit run app/streamlit_app.py
```

Inputs (not committed): `data/processed/tanzania_cpi_master.csv` and
`data/processed/bot_treasury_bill_auctions.csv` (see DATA_SOURCES.md).

### Adding more indicators

Optional annual context from the World Bank: `python src/econ/fetch_worldbank.py`.

For USD/TZS, money supply, reserves, GDP or bond yields, put a CSV in
`data/external/` with the columns `indicator,date,value,unit,source,source_url`
(one row per indicator per month), then rerun the pipeline. They appear in the
Monitor and Relationships tabs. Forecasting a new series also needs an entry in
`TARGETS` in `src/run_pipeline.py`.

### Limits

CPI index levels are not linked across workbook series, so only published
inflation rates are forecast. Check the "Forecast" tab against the naive
baseline before relying on any model.

## Data

Source and generated datasets are not included. See [DATA_SOURCES.md](DATA_SOURCES.md)
for official source locations and reconstruction steps.
