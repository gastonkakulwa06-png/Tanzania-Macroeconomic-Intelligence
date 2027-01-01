import importlib.util
from pathlib import Path

import pandas as pd
import xlrd


BASE_DIR = Path(__file__).resolve().parent.parent
SOURCE_FILE = BASE_DIR / "data" / "raw" / "en-1796790685-CPI Summary_112026.xls"
PROCESSED_DIR = BASE_DIR / "data" / "processed"
REPORT_DIR = BASE_DIR / "reports"
MASTER_FILE = PROCESSED_DIR / "tanzania_cpi_master.csv"
OVERLAP_FILE = PROCESSED_DIR / "tanzania_cpi_overlap_audit.csv"
QUALITY_REPORT = REPORT_DIR / "cpi_master_quality_report.txt"

SHEETS = [
    "2021_REBASED SERIES",
    "2022_REBASED SERIES",
    "2023_REBASED SERIES ",
    "2024_REBASED SERIES  ",
    "2025_REBASED SERIES ",
    "2026_REBASED SERIES",
]
TOLERANCE = 1e-9
MIN_DATE = pd.Timestamp("2020-12-01")
MAX_DATE = pd.Timestamp("2026-11-01")


def normalize_category(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def find_month_columns(workbook, sheet) -> dict[str, int]:
    monthly_columns = {}
    for row_index in range(min(sheet.nrows, 10)):
        for column_index in range(sheet.ncols):
            if sheet.cell_type(row_index, column_index) == xlrd.XL_CELL_DATE:
                raw_date = sheet.cell_value(row_index, column_index)
                date = xlrd.xldate_as_datetime(raw_date, workbook.datemode)
                monthly_columns[date.strftime("%Y-%m")] = column_index
        if len(monthly_columns) >= 10:
            break
    return monthly_columns


def find_section_rows(sheet) -> dict[str, int]:
    sections = {
        "Major Groups": 1,
        "Other Selected Groups": sheet.nrows,
        "Inflation Rates": sheet.nrows,
    }
    for row_index in range(sheet.nrows):
        for column_index in range(sheet.ncols):
            text = normalize_category(
                sheet.cell_value(row_index, column_index)
            ).upper()
            if "OTHER SELECTED GROUPS" in text:
                sections["Other Selected Groups"] = row_index
            if "INFLATION RATES" in text:
                sections["Inflation Rates"] = row_index
    return sections


def extract_worksheet(
    workbook,
    worksheet_name: str,
) -> list[dict]:
    sheet = workbook.sheet_by_name(worksheet_name)
    monthly_columns = find_month_columns(workbook, sheet)
    section_rows = find_section_rows(sheet)
    records = []

    for row_index in range(sheet.nrows):
        category = normalize_category(sheet.cell_value(row_index, 1))
        upper_category = category.upper()

        if row_index <= 1:
            continue
        if not category:
            continue
        if upper_category in {
            "MAJOR GROUPS",
            "OTHER SELECTED GROUPS",
            "INFLATION RATES",
        }:
            continue
        if "SUMMARY OF REBASED" in upper_category:
            continue

        if row_index >= section_rows["Inflation Rates"]:
            section = "Inflation Rates"
            indicator = "Inflation Rate"
            unit = "Percent"
        elif row_index >= section_rows["Other Selected Groups"]:
            section = "Other Selected Groups"
            indicator = "CPI Index"
            unit = "Index"
        else:
            section = "Major Groups"
            if upper_category == "INFLATION RATE":
                indicator = "Inflation Rate"
                unit = "Percent"
            else:
                indicator = "CPI Index"
                unit = "Index"

        raw_weight = sheet.cell_value(row_index, 2)
        weight = (
            float(raw_weight)
            if isinstance(raw_weight, (int, float))
            and not isinstance(raw_weight, bool)
            else None
        )

        for observation_date, column_index in monthly_columns.items():
            raw_value = sheet.cell_value(row_index, column_index)
            value = (
                float(raw_value)
                if isinstance(raw_value, (int, float))
                and not isinstance(raw_value, bool)
                else None
            )
            records.append({
                "source_institution": "National Bureau of Statistics of Tanzania",
                "source_file": SOURCE_FILE.name,
                "source_worksheet": worksheet_name,
                "section": section,
                "indicator": indicator,
                "category": category,
                "observation_date": observation_date,
                "value": value,
                "unit": unit,
                "weight": weight,
                "source_excel_row": row_index + 1,
            })

    return records


def resolve_composite_keys(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    key_columns = [
        "section",
        "category",
        "indicator",
        "observation_date",
    ]
    raw["value"] = pd.to_numeric(raw["value"], errors="coerce")
    raw["weight"] = pd.to_numeric(raw["weight"], errors="coerce")

    duplicate_count_before = int(raw.duplicated(subset=key_columns).sum())
    master_rows = []
    audit_rows = []

    grouped = raw.groupby(key_columns, dropna=False, sort=True)
    for key, group in grouped:
        section, category, indicator, observation_date = key
        sources = sorted(group["source_worksheet"].dropna().unique().tolist())
        valid_values = group["value"].dropna()
        missing_sources = sorted(
            group.loc[group["value"].isna(), "source_worksheet"]
            .dropna()
            .unique()
            .tolist()
        )
        unique_valid_values = sorted(set(valid_values.tolist()))

        if len(unique_valid_values) == 0:
            resolution = "missing_in_all_source_worksheets"
            final_value = None
            final_source = "none"
            retained_source = "none"
            difference = None
            unresolved_conflict = False
        else:
            base_value = unique_valid_values[0]
            differences = [
                abs(float(value) - base_value)
                for value in unique_valid_values
            ]
            maximum_difference = max(differences)

            if len(unique_valid_values) == 1:
                resolution = "single_valid_value"
            elif max(differences) <= TOLERANCE:
                resolution = "matched_within_tolerance"
            else:
                resolution = "unresolved_conflict"

            valid_group = group[group["value"].notna()]
            if resolution == "unresolved_conflict":
                final_value = None
                final_source = "unresolved"
                retained_source = "none"
            else:
                retained_row = valid_group.iloc[0]
                final_value = float(retained_row["value"])
                final_source = str(retained_row["source_worksheet"])
                retained_source = str(retained_row["source_worksheet"])

            difference = (
                maximum_difference
                if len(unique_valid_values) > 1
                else 0.0
            )
            unresolved_conflict = resolution == "unresolved_conflict"

        weights = group["weight"].dropna().unique().tolist()
        final_weight = (
            float(sorted(set(weights))[0])
            if len(set(weights)) > 0
            else None
        )

        master_rows.append({
            "source_institution": "National Bureau of Statistics of Tanzania",
            "source_file": SOURCE_FILE.name,
            "source_worksheet": retained_source,
            "provenance_worksheets": "; ".join(sources),
            "section": section,
            "indicator": indicator,
            "category": category,
            "observation_date": observation_date,
            "value": final_value,
            "unit": (
                "Percent" if indicator == "Inflation Rate" else "Index"
            ),
            "weight": final_weight,
            "resolution": resolution,
        })

        if len(group) > 1:
            audit_rows.append({
                "composite_key": (
                    f"{section} | {category} | {indicator} | "
                    f"{observation_date}"
                ),
                "section": section,
                "category": category,
                "indicator": indicator,
                "observation_date": observation_date,
                "source_worksheets": "; ".join(sources),
                "values_compared": "; ".join(
                    f"{source}={value}"
                    for source, value in zip(
                        group["source_worksheet"].tolist(),
                        group["value"].tolist(),
                    )
                ),
                "difference": difference,
                "resolution": resolution,
                "final_retained_source": final_source,
                "missing_source_worksheets": (
                    "; ".join(missing_sources) if missing_sources else "none"
                ),
                "unresolved_conflict": unresolved_conflict,
            })

    master = pd.DataFrame(master_rows)
    overlap_audit = pd.DataFrame(audit_rows)
    return master, overlap_audit


def validate(master: pd.DataFrame, overlap_audit: pd.DataFrame, raw: pd.DataFrame) -> dict:
    key_columns = [
        "section",
        "category",
        "indicator",
        "observation_date",
    ]

    duplicate_keys = int(master.duplicated(subset=key_columns).sum())
    invalid_dates = int(
        pd.to_datetime(master["observation_date"], format="%Y-%m", errors="coerce")
        .isna()
        .sum()
    )
    numeric_values = pd.to_numeric(master["value"], errors="coerce")
    non_numeric_values = int(
        master["value"].notna().sum()
        - numeric_values.notna().sum()
    )
    missing_values = int(master["value"].isna().sum())
    unresolved_conflicts = int(
        overlap_audit["unresolved_conflict"].sum()
        if "unresolved_conflict" in overlap_audit
        else 0
    )
    duplicate_count_before = int(raw.duplicated(
        subset=key_columns
    ).sum())

    parsed_dates = pd.to_datetime(
        master["observation_date"],
        format="%Y-%m",
        errors="coerce",
    )
    outside_range = int(
        ((parsed_dates < MIN_DATE) | (parsed_dates > MAX_DATE)).sum()
    )

    mixed_indicators = int(
        (
            ((master["indicator"] == "CPI Index") & (master["unit"] != "Index"))
            | ((master["indicator"] == "Inflation Rate") & (master["unit"] != "Percent"))
        ).sum()
    )

    return {
        "duplicate_keys_remaining": duplicate_keys,
        "duplicate_keys_before_resolution": duplicate_count_before,
        "invalid_dates": invalid_dates,
        "out_of_range_dates": outside_range,
        "non_numeric_values": non_numeric_values,
        "missing_values": missing_values,
        "unresolved_conflicts": unresolved_conflicts,
        "mixed_indicator_units": mixed_indicators,
    }


def main() -> None:
    xlrd_spec = importlib.util.find_spec("xlrd")
    print(f"xlrd installed: {xlrd_spec is not None}")
    if xlrd_spec is None:
        raise RuntimeError("xlrd is not installed in the project's .venv")
    if not SOURCE_FILE.exists():
        raise FileNotFoundError(f"Workbook not found: {SOURCE_FILE}")

    workbook = xlrd.open_workbook(str(SOURCE_FILE))
    raw_records = []
    worksheet_contribution = {}

    for worksheet_name in SHEETS:
        extracted = extract_worksheet(workbook, worksheet_name)
        worksheet_contribution[worksheet_name] = len(extracted)
        raw_records.extend(extracted)

    raw = pd.DataFrame(raw_records)
    master, overlap_audit = resolve_composite_keys(raw)

    master = master[
        master["observation_date"].apply(
            lambda value: MIN_DATE
            <= pd.Timestamp(value + "-01")
            <= MAX_DATE
        )
    ].copy()

    master["value"] = pd.to_numeric(master["value"], errors="coerce")
    master["weight"] = pd.to_numeric(master["weight"], errors="coerce")
    master = master.sort_values(
        ["observation_date", "section", "indicator", "category"]
    ).reset_index(drop=True)

    validation = validate(master, overlap_audit, raw)

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    master.to_csv(MASTER_FILE, index=False)
    overlap_audit.to_csv(OVERLAP_FILE, index=False)

    dates = pd.to_datetime(
        master["observation_date"], format="%Y-%m", errors="coerce"
    )

    lines = [
        "TANZANIA CPI MASTER DATA QUALITY REPORT",
        "",
        "Methodology status:",
        "- This is a provisional source-traceable master dataset.",
        "- Empirical December boundary agreement is not official NBS "
        "methodological confirmation.",
        "- The dataset is suitable for descriptive and exploratory research.",
        "- It is not a confirmed linked historical index series.",
        "- It should not support econometric causal analysis or ML forecasting "
        "until rebasing and linking evidence is confirmed.",
        "",
        f"Date coverage: {dates.min().strftime('%Y-%m')} to "
        f"{dates.max().strftime('%Y-%m')}",
        f"Total master records: {len(master)}",
        f"Unique categories: {master['category'].nunique()}",
        f"Unique indicators: {master['indicator'].nunique()}",
        f"Missing observations: {master['value'].isna().sum()}",
        "",
        "Records by section:",
    ]
    for section, count in master.groupby("section").size().items():
        lines.append(f"- {section}: {count}")

    lines.extend([
        "",
        "Records by contributing worksheet:",
    ])
    for worksheet_name in SHEETS:
        count = int(
            master["source_worksheet"]
            .fillna("")
            .eq(worksheet_name)
            .sum()
        )
        lines.append(
            f"- {worksheet_name}: {count} retained master records"
        )

    lines.extend([
        "",
        "Observations contributed before overlap resolution:",
    ])
    for worksheet_name, count in worksheet_contribution.items():
        lines.append(f"- {worksheet_name}: {count}")

    lines.extend([
        "",
        "Overlap resolution:",
        f"- Composite duplicate keys before resolution: "
        f"{validation['duplicate_keys_before_resolution']}",
        f"- Duplicate keys in master after resolution: "
        f"{validation['duplicate_keys_remaining']}",
        f"- Overlap audit rows: {len(overlap_audit)}",
        f"- Unresolved conflicts: {validation['unresolved_conflicts']}",
        f"- Numerical tolerance: {TOLERANCE}",
        "",
        "Validation results:",
    ])
    for key, value in validation.items():
        lines.append(f"- {key}: {value}")

    lines.extend([
        "",
        "Suitability assessment:",
        "- Historical descriptive analysis: Suitable as a provisional "
        "sheet-traceable dataset, with rebasing caveats.",
        "- CPI category trend analysis: Suitable for descriptive inspection "
        "within periods and at overlaps, but cross-rebasing trends require "
        "official linking.",
        "- Inflation trend analysis: Suitable for descriptive within-sheet "
        "analysis; still requires caution across methodological periods.",
        "- Econometric analysis: Not suitable until NBS confirmation of "
        "index comparability and official link factors.",
        "- Machine learning forecasting: Not suitable at this stage; no "
        "models have been built.",
        "",
        "Limitations:",
        "- December 2020 may have partial missing category observations.",
        "- December 2026 and later months are outside the requested master "
        "date window and are not included.",
        "- Blank source cells remain missing values.",
        "- Duplicate keys were resolved only for agreement within tolerance;",
        " material conflicts remain flagged and are not averaged.",
    ])
    QUALITY_REPORT.write_text("\n".join(lines), encoding="utf-8")

    print("MASTER DATASET SUMMARY")
    print(f"Raw records extracted: {len(raw)}")
    print(f"Master records: {len(master)}")
    print(f"Overlap audit rows: {len(overlap_audit)}")
    print(f"Date coverage: {dates.min().strftime('%Y-%m')} to "
          f"{dates.max().strftime('%Y-%m')}")

    print("\nWORKSHEET CONTRIBUTIONS")
    for worksheet_name, count in worksheet_contribution.items():
        print(f"- {worksheet_name}: {count}")

    print("\nVALIDATION SUMMARY")
    for key, value in validation.items():
        print(f"- {key}: {value}")

    print("\nOUTPUTS")
    print(f"- {MASTER_FILE}")
    print(f"- {OVERLAP_FILE}")
    print(f"- {QUALITY_REPORT}")


if __name__ == "__main__":
    main()
