

## Data sources and local reconstruction

See [DATA_SOURCES.md](DATA_SOURCES.md) for official source locations, local data handling, and reconstruction steps. Source and generated datasets are not included in this repository.

## Tanzania Economic Intelligence dashboard

Monitors inflation and Treasury bill data, compares forecasting methods with a
rolling-origin backtest, and explores lead/lag relationships.

```
pip install -r requirements-app.txt
python src/run_pipeline.py
streamlit run app/streamlit_app.py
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
