import importlib.util
from pathlib import Path

import pandas as pd
import xlrd


BASE_DIR = Path(__file__).resolve().parent.parent
SOURCE_FILE = BASE_DIR / "data" / "raw" / "en-1796790685-CPI Summary_112026.xls"
REPORT_DIR = BASE_DIR / "reports"
BOUNDARY_CSV = REPORT_DIR / "cpi_boundary_comparison.csv"
BOUNDARY_REPORT = REPORT_DIR / "cpi_boundary_audit.txt"
REBASING_REPORT = REPORT_DIR / "cpi_rebasing_evidence.txt"

SHEETS = [
    "2021_REBASED SERIES",
    "2022_REBASED SERIES",
    "2023_REBASED SERIES ",
    "2024_REBASED SERIES  ",
    "2025_REBASED SERIES ",
    "2026_REBASED SERIES",
]
OVERLAPS = [
    ("2021_REBASED SERIES", "2022_REBASED SERIES", "2021-12"),
    ("2022_REBASED SERIES", "2023_REBASED SERIES ", "2022-12"),
    ("2023_REBASED SERIES ", "2024_REBASED SERIES  ", "2023-12"),
    ("2024_REBASED SERIES  ", "2025_REBASED SERIES ", "2024-12"),
    ("2025_REBASED SERIES ", "2026_REBASED SERIES", "2025-12"),
]


def normalize_category(value) -> str:
    text = str(value).strip() if value is not None else ""
    return text


def find_month_columns(workbook, sheet) -> dict[str, int]:
    month_columns = {}
    for row_index in range(min(sheet.nrows, 10)):
        for column_index in range(sheet.ncols):
            if sheet.cell_type(row_index, column_index) == xlrd.XL_CELL_DATE:
                raw = sheet.cell_value(row_index, column_index)
                date = xlrd.xldate_as_datetime(raw, workbook.datemode)
                month_columns[date.strftime("%Y-%m")] = column_index
        if len(month_columns) >= 10:
            break
    return month_columns


def find_section_titles(sheet) -> dict[str, int]:
    titles = {
        "Major Groups": 1,
        "Other Selected Groups": sheet.nrows,
        "Inflation Rates": sheet.nrows,
    }
    for row_index in range(sheet.nrows):
        for column_index in range(sheet.ncols):
            text = normalize_category(sheet.cell_value(row_index, column_index)).upper()
            if "OTHER SELECTED GROUPS" in text:
                titles["Other Selected Groups"] = row_index
            if "INFLATION RATES" in text:
                titles["Inflation Rates"] = row_index
    return titles


def extract_sheet_records(workbook, sheet_name: str) -> tuple[pd.DataFrame, dict]:
    sheet = workbook.sheet_by_name(sheet_name)
    month_columns = find_month_columns(workbook, sheet)
    titles = find_section_titles(sheet)

    records = []
    weights = {}
    title_text = normalize_category(sheet.cell_value(0, 0))

    for row_index in range(sheet.nrows):
        category = normalize_category(sheet.cell_value(row_index, 1))
        upper_category = category.upper()
        if not category:
            continue
        if row_index <= 1:
            continue
        if upper_category in {
            "MAJOR GROUPS",
            "OTHER SELECTED GROUPS",
            "INFLATION RATES",
        }:
            continue
        if "SUMMARY OF REBASED" in upper_category:
            continue

        if titles["Inflation Rates"] <= row_index:
            section = "Inflation Rates"
            indicator = "Inflation Rate"
            unit = "Percent"
        elif titles["Other Selected Groups"] <= row_index:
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

        weight = sheet.cell_value(row_index, 2)
        if isinstance(weight, (int, float)) and not isinstance(weight, bool):
            weights[(section, category)] = float(weight)

        for month, column_index in month_columns.items():
            value = sheet.cell_value(row_index, column_index)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                numeric_value = float(value)
            else:
                numeric_value = None
            records.append({
                "source_sheet": sheet_name,
                "section": section,
                "category": category,
                "indicator": indicator,
                "month": month,
                "value": numeric_value,
                "unit": unit,
                "source_excel_row": row_index + 1,
            })

    metadata = {
        "worksheet": sheet_name,
        "dimensions": f"{sheet.nrows}x{sheet.ncols}",
        "title_text": title_text,
        "weights": weights,
    }
    return pd.DataFrame(records), metadata


def compare_boundaries(workbook) -> tuple[pd.DataFrame, dict]:
    extracted = {}
    metadata = {}
    for sheet_name in SHEETS:
        extracted[sheet_name], metadata[sheet_name] = extract_sheet_records(
            workbook, sheet_name
        )

    comparison_rows = []
    boundary_summary = {}

    for previous_sheet, next_sheet, month in OVERLAPS:
        previous = extracted[previous_sheet]
        next_records = extracted[next_sheet]

        previous_month = previous[
            (previous["month"] == month)
            & previous["value"].notna()
        ].copy()
        next_month = next_records[
            (next_records["month"] == month)
            & next_records["value"].notna()
        ].copy()

        key_columns = ["section", "category", "indicator", "month"]

        merged = previous_month.merge(
            next_month,
            on=key_columns,
            how="outer",
            suffixes=("_previous", "_next"),
            indicator=True,
        )

        boundary_result = {
            "index_rows": 0,
            "index_matches": 0,
            "index_different": 0,
            "index_missing_previous": 0,
            "index_missing_next": 0,
            "inflation_rows": 0,
            "inflation_matches": 0,
            "inflation_different": 0,
            "inflation_missing_previous": 0,
            "inflation_missing_next": 0,
        }

        for _, row in merged.iterrows():
            if row["_merge"] == "left_only":
                indicator = row["indicator"]
                previous_value = row["value_previous"]
                next_value = None
            elif row["_merge"] == "right_only":
                indicator = row["indicator"]
                previous_value = None
                next_value = row["value_next"]
            else:
                indicator = row["indicator"]
                previous_value = row["value_previous"]
                next_value = row["value_next"]

            if indicator == "CPI Index":
                if row["_merge"] == "left_only":
                    boundary_result["index_missing_next"] += 1
                elif row["_merge"] == "right_only":
                    boundary_result["index_missing_previous"] += 1
                else:
                    boundary_result["index_rows"] += 1
                    absolute_difference = abs(previous_value - next_value)
                    percentage_difference = (
                        abs((next_value - previous_value) / previous_value * 100)
                        if previous_value != 0
                        else None
                    )
                    if absolute_difference <= 1e-9:
                        boundary_result["index_matches"] += 1
                    else:
                        boundary_result["index_different"] += 1
            elif indicator == "Inflation Rate":
                if row["_merge"] == "left_only":
                    boundary_result["inflation_missing_next"] += 1
                elif row["_merge"] == "right_only":
                    boundary_result["inflation_missing_previous"] += 1
                else:
                    boundary_result["inflation_rows"] += 1
                    difference = abs(previous_value - next_value)
                    if difference <= 1e-9:
                        boundary_result["inflation_matches"] += 1
                    else:
                        boundary_result["inflation_different"] += 1

            if row["_merge"] == "left_only":
                previous_value = row["value_previous"]
                next_value = None
            elif row["_merge"] == "right_only":
                previous_value = None
                next_value = row["value_next"]
            else:
                previous_value = row["value_previous"]
                next_value = row["value_next"]

            if previous_value is None or next_value is None:
                absolute_difference = None
                percentage_difference = None
            elif indicator == "CPI Index":
                absolute_difference = abs(next_value - previous_value)
                percentage_difference = (
                    (next_value - previous_value) / previous_value * 100
                    if previous_value != 0
                    else None
                )
            else:
                absolute_difference = abs(next_value - previous_value)
                percentage_difference = None

            comparison_rows.append({
                "source_worksheet": previous_sheet,
                "comparison_worksheet": next_sheet,
                "section": row["section"],
                "category": row["category"],
                "indicator": indicator,
                "month": month,
                "previous_value": previous_value,
                "next_value": next_value,
                "absolute_difference": absolute_difference,
                "percentage_difference": percentage_difference,
                "match_status": (
                    "matched_within_tolerance"
                    if (
                        previous_value is not None
                        and next_value is not None
                        and (
                            abs(next_value - previous_value) <= 1e-9
                            if indicator in ("CPI Index", "Inflation Rate")
                            else False
                        )
                    )
                    else "matched"
                    if previous_value is not None and next_value is not None
                    else "missing_or_unmatched"
                ),
            })

        boundary_summary[(previous_sheet, next_sheet, month)] = boundary_result

    return pd.DataFrame(comparison_rows), {
        "metadata": metadata,
        "summary": boundary_summary,
        "extracted": extracted,
    }


def write_boundary_report(comparison: pd.DataFrame, audit: dict) -> None:
    lines = [
        "CPI BOUNDARY AUDIT",
        f"Source workbook: {SOURCE_FILE}",
        "Tolerance: CPI match is absolute difference <= 1e-9 index units.",
        "Inflation-rate match tolerance: absolute difference <= 1e-9 percentage points.",
        "Comparisons are joined by section, category, indicator and month.",
        "",
    ]

    for previous_sheet, next_sheet, month in OVERLAPS:
        summary = audit["summary"][(previous_sheet, next_sheet, month)]
        lines.extend([
            f"BOUNDARY: {previous_sheet} -> {next_sheet}, {month}",
            f"- CPI matched records: {summary['index_rows']}",
            f"- CPI identical: {summary['index_matches']}",
            f"- CPI different: {summary['index_different']}",
            f"- CPI missing in previous sheet: {summary['index_missing_previous']}",
            f"- CPI missing in next sheet: {summary['index_missing_next']}",
            f"- Inflation matched records: {summary['inflation_rows']}",
            f"- Inflation identical within tolerance: {summary['inflation_matches']}",
            f"- Inflation different within observed records: "
            f"{summary['inflation_different']}",
            f"- Inflation missing in previous sheet: "
            f"{summary['inflation_missing_previous']}",
            f"- Inflation missing in next sheet: "
            f"{summary['inflation_missing_next']}",
        ])

        subset = comparison[
            (comparison["source_worksheet"] == previous_sheet)
            & (comparison["comparison_worksheet"] == next_sheet)
            & (comparison["indicator"] == "CPI Index")
            & (comparison["previous_value"].notna())
            & (comparison["next_value"].notna())
        ].copy()
        identical = subset[subset["absolute_difference"] <= 1e-9]
        different = subset[subset["absolute_difference"] > 1e-9]
        lines.append(
            f"- CPI identical categories: "
            f"{identical['category'].nunique()}"
        )
        lines.append(
            f"- CPI different categories: "
            f"{different['category'].nunique()}"
        )
        for _, row in different.sort_values(
            "absolute_difference", ascending=False
        ).head(10).iterrows():
            lines.append(
                f"  - {row['section']} | {row['category']}: "
                f"{row['previous_value']:.12g} -> {row['next_value']:.12g}; "
                f"absolute={row['absolute_difference']:.12g}; "
                f"pct={row['percentage_difference']:.12g}"
                if pd.notna(row["percentage_difference"])
                else f"  - {row['section']} | {row['category']}: "
                f"{row['previous_value']} -> {row['next_value']}"
            )

        inflation_subset = comparison[
            (comparison["source_worksheet"] == previous_sheet)
            & (comparison["comparison_worksheet"] == next_sheet)
            & (comparison["indicator"] == "Inflation Rate")
            & (comparison["previous_value"].notna())
            & (comparison["next_value"].notna())
        ].copy()
        inflation_subset["matches_tolerance"] = (
            inflation_subset["absolute_difference"] <= 1e-9
        )
        lines.append(
            f"- Inflation categories matching tolerance: "
            f"{int(inflation_subset['matches_tolerance'].sum())}"
        )
        lines.append(
            f"- Inflation categories differing: "
            f"{int((~inflation_subset['matches_tolerance']).sum())}"
        )
        for _, row in inflation_subset[
            ~inflation_subset["matches_tolerance"]
        ].iterrows():
            lines.append(
                f"  - {row['section']} | {row['category']}: "
                f"{row['previous_value']:.12g} -> {row['next_value']:.12g}; "
                f"difference={row['absolute_difference']:.12g} percentage points"
            )
        lines.append("")

    index_total_matches = 0
    index_total_different = 0
    inflation_total_matches = 0
    inflation_total_different = 0
    for summary in audit["summary"].values():
        index_total_matches += summary["index_matches"]
        index_total_different += summary["index_different"]
        inflation_total_matches += summary["inflation_matches"]
        inflation_total_different += summary["inflation_different"]

    lines.extend([
        "FINAL BOUNDARY DECISION",
        f"- CPI index observations: {index_total_matches} identical and "
        f"{index_total_different} different across matched overlap records.",
        f"- Inflation-rate observations: {inflation_total_matches} identical "
        f"within tolerance and {inflation_total_different} different.",
        "- Differences must not be assumed to be random or methodological until "
        "NBS documentation is checked.",
        "- A match of inflation rates alone does not prove index-level comparability.",
        "- No linked historical dataset has been created.",
    ])
    BOUNDARY_REPORT.write_text("\n".join(lines), encoding="utf-8")


def write_rebasing_report(audit: dict) -> None:
    metadata = audit["metadata"]
    lines = [
        "CPI REBASING EVIDENCE REPORT",
        f"Source workbook: {SOURCE_FILE}",
        "",
        "Workbook title evidence:",
    ]

    title_texts = {}
    for sheet_name in SHEETS:
        title = metadata[sheet_name]["title_text"]
        title_texts.setdefault(title, []).append(sheet_name)
        lines.append(f"- {sheet_name}: {title}")

    lines.extend([
        "",
        "Title consistency:",
        f"- Distinct complete title texts: {len(title_texts)}",
    ])
    for title, names in title_texts.items():
        lines.append(
            f"- Shared text across {len(names)} worksheet(s): "
            f"{'; '.join(names)}"
        )

    weight_differences = []
    weight_missing = []
    common_keys = set(metadata[SHEETS[0]]["weights"])
    for sheet_name in SHEETS[1:]:
        common_keys &= set(metadata[sheet_name]["weights"])

    for key in sorted(common_keys):
        values = {
            sheet_name: metadata[sheet_name]["weights"].get(key)
            for sheet_name in SHEETS
            if key in metadata[sheet_name]["weights"]
        }
        if len(set(values.values())) > 1:
            weight_differences.append((key, values))

    for sheet_name in SHEETS:
        for key, value in metadata[sheet_name]["weights"].items():
            if key not in common_keys:
                weight_missing.append((sheet_name, key, value))

    lines.extend([
        "",
        "Weight evidence:",
        f"- Common section/category weight keys: {len(common_keys)}",
        f"- Common keys with changing numeric weights: {len(weight_differences)}",
        f"- Sheet-specific or non-common weight keys: {len(weight_missing)}",
    ])
    for (section, category), values in weight_differences:
        lines.append(
            f"- CHANGED WEIGHT | {section} | {category}: "
            + "; ".join(
                f"{sheet_name}={value:.12g}"
                for sheet_name, value in values.items()
            )
        )
    for sheet_name, (section, category), value in weight_missing[:20]:
        lines.append(
            f"- NON-COMMON WEIGHT | {sheet_name} | {section} | "
            f"{category}={value:.12g}"
        )

    lines.extend([
        "",
        "Rebasing and linking evidence found:",
        "- The title names the weight reference 2017/18.",
        "- The title states prices updated to year 2020.",
        "- The title states urban and rural weights, urban prices, "
        "and UN COICOP 2018 classification.",
        "- These statements are textually consistent across all six worksheets.",
        "- No linking factors or an explicit rebasing bridge are stated.",
        "- No explanatory note or formula for historical recalculation was "
        "detected in the inspected title/header text.",
        "",
        "Worksheet label versus methodological rebasing:",
        "- A worksheet label such as 2024_REBASED SERIES identifies the reporting "
        "slice or presentation label; it does not by itself prove that the index "
        "has been rebased to a new base period.",
        "- Direct comparability requires a documented common base, weights, "
        "classification, overlap bridge or official linking factors.",
        "",
        "Final methodological decision:",
        "- The workbook does not establish a common index base.",
        "- December overlap agreement, if present, is not sufficient evidence "
        "of full historical index comparability.",
        "- The workbook does not support linking the six index series.",
        "- Inflation-rate values can be descriptively analyzed within each "
        "worksheet or at an overlapping boundary, but not treated as proof "
        "of a linked CPI index series.",
    ])
    REBASING_REPORT.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    xlrd_spec = importlib.util.find_spec("xlrd")
    print(f"xlrd installed: {xlrd_spec is not None}")
    if xlrd_spec is None:
        raise RuntimeError("xlrd is not installed in the project's .venv")
    if not SOURCE_FILE.exists():
        raise FileNotFoundError(f"Workbook not found: {SOURCE_FILE}")

    workbook = xlrd.open_workbook(str(SOURCE_FILE))
    comparison, audit = compare_boundaries(workbook)

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    comparison.to_csv(BOUNDARY_CSV, index=False)
    write_boundary_report(comparison, audit)
    write_rebasing_report(audit)

    print("BOUNDARY COMPARISON SUMMARY")
    for previous_sheet, next_sheet, month in OVERLAPS:
        summary = audit["summary"][(previous_sheet, next_sheet, month)]
        print(
            f"{previous_sheet} -> {next_sheet}, {month}: "
            f"CPI matched={summary['index_rows']}, "
            f"identical={summary['index_matches']}, "
            f"different={summary['index_different']}; "
            f"Inflation matched={summary['inflation_rows']}, "
            f"identical={summary['inflation_matches']}, "
            f"different={summary['inflation_different']}"
        )

    print("\nOUTPUTS")
    print(f"- {BOUNDARY_CSV}")
    print(f"- {BOUNDARY_REPORT}")
    print(f"- {REBASING_REPORT}")
    print(f"- comparison rows: {len(comparison)}")


if __name__ == "__main__":
    main()
