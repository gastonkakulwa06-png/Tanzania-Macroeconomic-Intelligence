# Data sources and reconstruction

This repository contains analysis and pipeline code, not source or generated datasets. Raw observations and processed outputs are intentionally kept outside the publication repository.

## Obtain source data

- CPI: obtain the official monthly CPI workbook from the National Bureau of Statistics Tanzania. Keep the original workbook unchanged and record its download date and source URL locally.
- Treasury bill auctions: use the Bank of Tanzania government securities pages at https://www.bot.go.tz/TBills. The ingestion module documents the index and detail endpoint used by the project. The detail endpoint is browser-facing and is not a documented public API; it may change.
- Other BoT series: consult the source URLs and access notes in `reports/bot_source_inventory.csv` and `reports/bot_source_feasibility_report.md`.

Store downloaded source files under `data/raw/` in a local working copy. Keep credentials and access tokens outside the repository, and do not commit data directories.

## Rebuild outputs

1. Create an environment using Python 3.13 and install dependencies from `requirements.txt`.
2. Place source files in the paths expected by the relevant modules or pass supported path arguments.
3. Run the CPI extraction and build scripts in `src/` for CPI outputs.
4. Run `python src/ingest_bot_treasury_bills.py` to acquire or reuse the BoT auction archive, then `python src/replay_bot_treasury_bills.py` to replay the archived responses offline.
5. Treat generated datasets and reports as local artifacts under `data/processed/` and `reports/`; do not add them to the publication repository unless reviewed and explicitly approved.

The treasury-bill test fixtures in this repository are synthetic examples for parser and validation tests. They are not source observations. The tests that exercise the full replay workflow construct temporary archives and do not need a downloaded archive.

## Source integrity

Do not edit the downloaded raw files to resolve anomalies. The pipeline preserves source values and reports validation issues so a reviewer can distinguish source content from processing behavior.
## Expected local input paths

The CPI scripts currently expect the NBS workbook at `data/raw/en-1796790685-CPI Summary_112026.xls`. Download the corresponding official workbook and place it there unchanged. Historical inspection and audit scripts use this same fixed path.

Run `python src/extract_cpi.py` and `python src/build_cpi_master.py` to generate CPI outputs. The EDA notebooks and notebook builder expect `data/processed/tanzania_cpi_master.csv`, so build the master first. The validation notebook builder also reads the workbook above and the generated master file.

Treasury bill ingestion/replay defaults expect the archived index and responses under `data/raw/bot/treasury_bills/` and the canonical CSV under `data/processed/`. The replay CLI accepts explicit paths. Test replay workflows create temporary archives using only the synthetic fixtures in `tests/fixtures/`.