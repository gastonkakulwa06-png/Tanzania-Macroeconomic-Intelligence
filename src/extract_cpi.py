import importlib.util
from pathlib import Path

import pandas as pd


BASE_DIR = Path(__file__).resolve().parent.parent
SOURCE_FILE = BASE_DIR / "data" / "raw" / "en-1796790685-CPI Summary_112026.xls"
OUTPUT_FILE = BASE_DIR / "data" / "processed" / "tanzania_cpi.csv"
SOURCE_SHEET = "2026_REBASED SERIES"

MAIN_CPI_ROWS = range(2, 17)
OTHER_SELECTED_ROWS = range(18, 29)
INFLATION_RATE_ROWS = range(30, 41)
MONTHLY_COLUMNS = range(3, 16)


def section_records(
    df: pd.DataFrame,
    row_indices: range,
    section: str,
    indicator: str,
    unit: str,
) -> list[dict]:
    records = []

    for row_index in row_indices:
        category = df.iloc[row_index, 1]

        if pd.isna(category):
            raise ValueError(
                f"Missing category in worksheet {SOURCE_SHEET}, "
                f"Excel row {row_index + 1}"
            )

        category = str(category).strip()

        for column_index in MONTHLY_COLUMNS:
            raw_date = df.iloc[1, column_index]
            raw_value = df.iloc[row_index, column_index]

            try:
                observation_date = pd.to_datetime(raw_date)
                date_text = observation_date.strftime("%Y-%m")
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(
                    f"Invalid monthly date in worksheet {SOURCE_SHEET}, "
                    f"Excel column {column_index + 1}, Excel row 2"
                ) from exc

            records.append(
                {
                    "source_institution": "National Bureau of Statistics of Tanzania",
                    "source_file": SOURCE_FILE.name,
                    "source_sheet": SOURCE_SHEET,
                    "section": section,
                    "indicator": indicator,
                    "category": category,
                    "observation_date": date_text,
                    "value": raw_value,
                    "unit": unit,
                }
            )

    return records


def validate(records: pd.DataFrame) -> dict:
    duplicate_columns = [
        "source_sheet",
        "section",
        "indicator",
        "category",
        "observation_date",
    ]

    duplicate_count = int(records.duplicated(subset=duplicate_columns).sum())

    parsed_dates = pd.to_datetime(
        records["observation_date"],
        format="%Y-%m",
        errors="coerce",
    )
    invalid_date_count = int(parsed_dates.isna().sum())

    numeric_values = pd.to_numeric(records["value"], errors="coerce")
    non_numeric_count = int(
        records["value"].notna().sum()
        - numeric_values.notna().sum()
    )
    missing_count = int(records["value"].isna().sum())

    return {
        "records": len(records),
        "duplicate_observations": duplicate_count,
        "invalid_dates": invalid_date_count,
        "non_numeric_values": non_numeric_count,
        "missing_observations": missing_count,
    }


def main() -> None:
    xlrd_spec = importlib.util.find_spec("xlrd")
    print(f"xlrd installed: {xlrd_spec is not None}")

    if xlrd_spec is None:
        raise RuntimeError("xlrd is not installed in the project's .venv")

    if not SOURCE_FILE.exists():
        raise FileNotFoundError(f"Dataset not found: {SOURCE_FILE}")

    df = pd.read_excel(
        SOURCE_FILE,
        sheet_name=SOURCE_SHEET,
        header=None,
        engine="xlrd",
    )

    if df.shape != (41, 16):
        raise ValueError(
            f"Unexpected worksheet dimensions: {df.shape}. "
            "Expected (41, 16)."
        )

    records = []

    # The first row in the Main CPI section is an inflation rate, not an index.
    records.extend(
        section_records(
            df,
            range(2, 3),
            section="Major Groups",
            indicator="Inflation Rate",
            unit="Percent",
        )
    )
    records.extend(
        section_records(
            df,
            range(3, 17),
            section="Major Groups",
            indicator="CPI Index",
            unit="Index",
        )
    )
    records.extend(
        section_records(
            df,
            OTHER_SELECTED_ROWS,
            section="Other Selected Groups",
            indicator="CPI Index",
            unit="Index",
        )
    )
    records.extend(
        section_records(
            df,
            INFLATION_RATE_ROWS,
            section="Inflation Rates",
            indicator="Inflation Rate",
            unit="Percent",
        )
    )

    extracted = pd.DataFrame(
        records,
        columns=[
            "source_institution",
            "source_file",
            "source_sheet",
            "section",
            "indicator",
            "category",
            "observation_date",
            "value",
            "unit",
        ],
    )

    # Preserve original blanks while normalizing actual numeric observations.
    extracted["value"] = pd.to_numeric(extracted["value"], errors="coerce")

    if extracted["category"].isna().any():
        raise ValueError("Category names contain missing values")

    extracted["observation_date"] = pd.to_datetime(
        extracted["observation_date"],
        format="%Y-%m",
        errors="coerce",
    ).dt.strftime("%Y-%m")

    validation = validate(extracted)

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    extracted.to_csv(OUTPUT_FILE, index=False, encoding="utf-8")

    print("\nSTRUCTURAL ASSUMPTIONS")
    print("- Header row: Pandas index 1.")
    print("- Main CPI observations: Pandas indices 3-16.")
    print("- Pandas index 2 is INFLATION RATE in the Major Groups section.")
    print("- Other Selected Groups observations: Pandas indices 18-28.")
    print("- Inflation Rates observations: Pandas indices 30-40.")
    print("- Monthly columns: Pandas indices 3-15.")
    print("- Blank workbook cells remain missing values.")

    print("\nEXTRACTED DATA PREVIEW")
    print(extracted.head(20).to_string(index=False))

    print("\nVALIDATION SUMMARY")
    for key, value in validation.items():
        print(f"{key}: {value}")

    print(f"\nSaved output: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
