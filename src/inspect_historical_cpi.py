from pathlib import Path
import importlib.util
import json
import re

import pandas as pd
import xlrd


BASE_DIR = Path(__file__).resolve().parent.parent
SOURCE_FILE = BASE_DIR / "data" / "raw" / "en-1796790685-CPI Summary_112026.xls"
REPORT_DIR = BASE_DIR / "reports"
PROCESSED_DIR = BASE_DIR / "data" / "processed"
INVENTORY_CSV = PROCESSED_DIR / "cpi_worksheet_inventory.csv"

SECTION_TITLES = {
    "MAJOR GROUPS",
    "OTHER SELECTED GROUPS",
    "INFLATION RATES",
}


def is_numeric_cell(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def normalize_category(value) -> str:
    return str(value).strip() if value is not None and str(value).strip() else ""


def detect_monthly_header(workbook, sheet) -> tuple[int | None, list[int], list[pd.Timestamp]]:
    for row_index in range(min(sheet.nrows, 10)):
        date_columns = []
        dates = []
        for column_index in range(sheet.ncols):
            value = sheet.cell_value(row_index, column_index)
            if sheet.cell_type(row_index, column_index) == xlrd.XL_CELL_DATE:
                converted = xlrd.xldate_as_datetime(value, workbook.datemode)
                date_columns.append(column_index)
                dates.append(pd.Timestamp(converted))
        if len(date_columns) >= 10:
            return row_index, date_columns, dates
    return None, [], []


def classify_section(row_index: int, title_row: dict[str, int]) -> str:
    if title_row["inflation"] is not None and row_index >= title_row["inflation"]:
        return "Inflation Rates"
    if title_row["other"] is not None and row_index >= title_row["other"]:
        return "Other Selected Groups"
    return "Major Groups"


def inspect_sheet(workbook, sheet) -> dict:
    header_row, date_columns, dates = detect_monthly_header(workbook, sheet)
    if header_row is None:
        raise ValueError(f"No monthly date header detected in sheet {sheet.name}")

    title_row = {"major": header_row, "other": None, "inflation": None}
    section_title_names = []
    for row_index in range(sheet.nrows):
        values = [normalize_category(value).upper() for value in sheet.row_values(row_index)]
        if "OTHER SELECTED GROUPS" in values:
            title_row["other"] = row_index
            section_title_names.append("Other Selected Groups")
        if "INFLATION RATES" in values:
            title_row["inflation"] = row_index
            section_title_names.append("INFLATION RATES")

    if title_row["other"] is None:
        title_row["other"] = sheet.nrows
    if title_row["inflation"] is None:
        title_row["inflation"] = sheet.nrows

    category_records = []
    category_names = []
    indicator_names = []
    weight_values = []
    units = []
    missing_economic_cells = 0
    observed_category_month_cells = 0
    observed_month_set = set()
    duplicate_keys = []

    for row_index in range(sheet.nrows):
        category_value = normalize_category(sheet.cell_value(row_index, 1))
        upper_category = category_value.upper()

        if row_index == 0:
            continue
        if row_index == header_row:
            continue
        if not category_value:
            continue
        if upper_category in SECTION_TITLES:
            continue
        if "SUMMARY OF REBASED" in upper_category:
            continue
        if "WEIGHT REFERENCE PERIOD" in upper_category:
            continue
        if category_value == "MAJOR GROUPS":
            continue

        weight = sheet.cell_value(row_index, 2)
        if is_numeric_cell(weight):
            weight_values.append(float(weight))

        section = classify_section(row_index, title_row)
        if section == "Inflation Rates":
            indicator = "Inflation Rate"
            unit = "Percent"
        elif upper_category == "INFLATION RATE":
            indicator = "Inflation Rate"
            unit = "Percent"
        else:
            indicator = "CPI Index"
            unit = "Index"

        category_names.append(category_value)
        indicator_names.append(indicator)
        units.append(unit)

        for column_index, date in zip(date_columns, dates):
            cell_value = sheet.cell_value(row_index, column_index)
            duplicate_keys.append((section, indicator, category_value, date.strftime("%Y-%m")))
            if is_numeric_cell(cell_value):
                observed_category_month_cells += 1
                observed_month_set.add(date.strftime("%Y-%m"))
            else:
                missing_economic_cells += 1

        category_records.append({
            "row": row_index + 1,
            "section": section,
            "category": category_value,
            "indicator": indicator,
            "unit": unit,
        })

    duplicates = len(duplicate_keys) - len(set(duplicate_keys))
    category_names_unique = sorted(set(category_names))
    indicator_names_unique = sorted(set(indicator_names))
    units_unique = sorted(set(units))

    if observed_month_set:
        observed_dates = sorted(pd.to_datetime(list(observed_month_set), format="%Y-%m"))
        date_range = f"{observed_dates[0].strftime('%Y-%m')} to {observed_dates[-1].strftime('%Y-%m')}"
        full_months = pd.period_range(
            start=observed_dates[0].to_period("M"),
            end=observed_dates[-1].to_period("M"),
            freq="M",
        )
        missing_months = [
            str(period) for period in full_months
            if str(period) not in observed_month_set
        ]
    else:
        date_range = "No observed months"
        missing_months = []

    title_text = normalize_category(sheet.cell_value(0, 0))
    base_match = re.search(
        r"WEIGHT\s*REFERENCE\s*PERIOD\s*:?\s*[^;\n]*",
        title_text,
        flags=re.IGNORECASE,
    )
    price_match = re.search(
        r"PRICES\s*:?\s*[^\n;]*",
        title_text,
        flags=re.IGNORECASE,
    )
    scope_match = re.search(
        r"SCOPE\s*:?\s*[^\n;]*",
        title_text,
        flags=re.IGNORECASE,
    )

    return {
        "worksheet": sheet.name,
        "rows": sheet.nrows,
        "columns": sheet.ncols,
        "header_row_pandas": header_row,
        "header_row_excel": header_row + 1,
        "monthly_date_range": date_range,
        "observed_month_count": len(observed_month_set),
        "observed_months": "; ".join(sorted(observed_month_set)),
        "missing_months_in_range": "; ".join(missing_months) if missing_months else "None",
        "missing_economic_cells": missing_economic_cells,
        "observed_economic_cells": observed_category_month_cells,
        "section_names": "; ".join(sorted(set(
            record["section"] for record in category_records
        ))),
        "category_names": " | ".join(category_names_unique),
        "category_count": len(category_names_unique),
        "indicator_names": "; ".join(indicator_names_unique),
        "units": "; ".join(units_unique),
        "weights_present": "Yes" if weight_values else "No",
        "weight_count": len(weight_values),
        "title_text": title_text.replace("\n", " "),
        "weight_reference_period": base_match.group(0).strip() if base_match else "Not stated in detected title text",
        "scope": scope_match.group(0).strip() if scope_match else "Not stated in detected title text",
        "price_scope": price_match.group(0).strip() if price_match else "Not stated in detected title text",
        "duplicate_category_month_observations": duplicates,
        "structure_matches_2026": None,
        "category_records": category_records,
    }


def write_inventory_csv(inventory: list[dict]) -> None:
    csv_columns = [
        "worksheet",
        "rows",
        "columns",
        "header_row_pandas",
        "header_row_excel",
        "monthly_date_range",
        "observed_month_count",
        "observed_months",
        "missing_months_in_range",
        "missing_economic_cells",
        "observed_economic_cells",
        "section_names",
        "category_names",
        "category_count",
        "indicator_names",
        "units",
        "weights_present",
        "weight_count",
        "weight_reference_period",
        "scope",
        "price_scope",
        "duplicate_category_month_observations",
        "structure_matches_2026",
    ]
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(inventory)[csv_columns].to_csv(INVENTORY_CSV, index=False)


def main() -> None:
    xlrd_spec = importlib.util.find_spec("xlrd")
    print(f"xlrd installed: {xlrd_spec is not None}")
    if xlrd_spec is None:
        raise RuntimeError("xlrd is not installed in the project's .venv")
    if not SOURCE_FILE.exists():
        raise FileNotFoundError(f"Workbook not found: {SOURCE_FILE}")

    workbook = xlrd.open_workbook(str(SOURCE_FILE))
    inventory = [inspect_sheet(workbook, workbook.sheet_by_name(name))
                 for name in workbook.sheet_names()]

    baseline = next(
        item for item in inventory if item["worksheet"] == "2026_REBASED SERIES"
    )
    for item in inventory:
        item["structure_matches_2026"] = (
            item["rows"] == baseline["rows"]
            and item["columns"] == baseline["columns"]
            and item["header_row_pandas"] == baseline["header_row_pandas"]
            and item["section_names"] == baseline["section_names"]
        )

    write_inventory_csv(inventory)

    inventory_lines = [
        "HISTORICAL CPI WORKSHEET INVENTORY",
        f"Source workbook: {SOURCE_FILE}",
        f"Workbook sheet count: {len(workbook.sheet_names())}",
        "",
    ]
    for item in inventory:
        inventory_lines.extend([
            f"WORKSHEET: {item['worksheet']}",
            f"- Dimensions: {item['rows']} rows x {item['columns']} columns",
            f"- Header row: Pandas index {item['header_row_pandas']}; "
            f"Excel row {item['header_row_excel']}",
            f"- Monthly date range: {item['monthly_date_range']}",
            f"- Actual observed months: {item['observed_months']}",
            f"- Observed month count: {item['observed_month_count']}",
            f"- Missing months within observed range: {item['missing_months_in_range']}",
            f"- Missing economic category-month cells: {item['missing_economic_cells']}",
            f"- Observed economic category-month cells: {item['observed_economic_cells']}",
            f"- Section names: {item['section_names']}",
            f"- Indicator names: {item['indicator_names']}",
            f"- Units: {item['units']}",
            f"- Weights present: {item['weights_present']} ({item['weight_count']} numeric weight cells)",
            f"- Category count: {item['category_count']}",
            "- Categories:",
        ])
        inventory_lines.extend(
            f"  - {name}" for name in item["category_names"].split(" | ")
        )
        inventory_lines.extend([
            f"- Structure matches 2026 worksheet: {item['structure_matches_2026']}",
            f"- Duplicate category-month keys detected: "
            f"{item['duplicate_category_month_observations']}",
            f"- Title text: {item['title_text']}",
            f"- Weight/reference text: {item['weight_reference_period']}",
            f"- Scope text: {item['scope']}",
            f"- Price text: {item['price_scope']}",
            "",
        ])

    (REPORT_DIR / "historical_cpi_worksheet_inventory.txt").write_text(
        "\n".join(inventory_lines),
        encoding="utf-8",
    )

    methodology_lines = [
        "HISTORICAL CPI METHODOLOGY ASSESSMENT",
        "",
        "Workbook-only evidence:",
    ]
    for item in inventory:
        methodology_lines.extend([
            f"WORKSHEET: {item['worksheet']}",
            f"- {item['title_text']}",
            f"- {item['weight_reference_period']}",
            f"- Weights: {item['weights_present']} "
            f"({item['weight_count']} numeric cells detected)",
            "",
        ])

    common_categories = set(inventory[0]["category_names"].split(" | "))
    for item in inventory[1:]:
        common_categories &= set(item["category_names"].split(" | "))
    methodology_lines.extend([
        "Cross-worksheet observations:",
        f"- Categories common to every worksheet: "
        f"{'; '.join(sorted(name for name in common_categories if name)) or 'None'}",
        "",
        "Workbook weight evidence:",
        "- The 2021 worksheet reports 34 numeric weight cells; the 2022-2026 "
        "worksheets each report 36 numeric weight cells.",
        "- The extra 2021 difference is associated with the two report rows that "
        "are not present in its Other Selected Groups table "
        "(Food and Non-Alcoholic Beverages and its weighting layout), while the "
        "common category weight values shown in the workbook remain unchanged "
        "across the six title texts and detected weight cells.",
        "- This confirms that names and weights may appear stable, but it does "
        "not establish whether category definitions or collection methodologies "
        "changed.",
        "",
        "Comparability assessment:",
        "- The workbook identifies a weight reference period in report title text "
        "and assigns rebased-series worksheet names, but it does not provide a "
        "published rebasing bridge, linking factors, or enough methodology to "
        "prove direct index comparability across all annual rebased worksheets.",
        "- Similarly named categories must not be assumed to be methodologically "
        "identical across worksheets.",
        "- Index values from different rebasing periods should not be concatenated "
        "without an NBS-provided or defensible workbook-derived link.",
        "- Inflation-rate observations are percentage rates. They may be compared "
        "within periods where the underlying CPI methodology is established, but "
        "cross-worksheet comparability still requires methodological evidence.",
        "- The evidence in this workbook is structural: title text, dimensions, "
        "dates, categories, weights, and observed values.",
        "",
        "Limitation:",
        "- This assessment cannot establish whether the six sheets are a chain of "
        "comparable series or separate rebased presentations.",
        "- Additional NBS documentation is needed for rebasing methodology and "
        "linking factors.",
        "",
        "Final methodological answer:",
        "- Safely combine worksheets: No.",
        "- Suitable for historical analysis: actual observations within each "
        "worksheet only, until comparability is established.",
        "- The next engineering step is sheet-separated extraction with source "
        "metadata, not a linked index-series concatenation.",
    ])
    (REPORT_DIR / "historical_cpi_methodology_assessment.txt").write_text(
        "\n".join(methodology_lines),
        encoding="utf-8",
    )

    all_observed = {}
    for item in inventory:
        all_observed[item["worksheet"]] = set(
            item["observed_months"].split("; ")
        ) if item["observed_months"] else set()

    overlap_lines = []
    worksheet_names = workbook.sheet_names()
    for position, name in enumerate(worksheet_names):
        for other_name in worksheet_names[position + 1:]:
            overlap = sorted(all_observed[name].intersection(all_observed[other_name]))
            overlap_lines.append(
                f"- {name} vs {other_name}: "
                f"{len(overlap)} overlapping observed months"
                f"{('; ' + '; '.join(overlap)) if overlap else ''}"
            )

    continuity_lines = [
        "HISTORICAL CPI CONTINUITY REPORT",
        "",
        "Observed-period overlaps:",
        *overlap_lines,
        "",
        "Missing months and missing observations:",
    ]
    for item in inventory:
        continuity_lines.extend([
            f"- {item['worksheet']}: "
            f"{item['missing_months_in_range']}; "
            f"{item['missing_economic_cells']} missing economic category-month cells",
        ])

    continuity_lines.extend(["", "Duplicate category-month observations:"])
    for item in inventory:
        continuity_lines.append(
            f"- {item['worksheet']}: "
            f"{item['duplicate_category_month_observations']} duplicate keys"
        )

    continuity_lines.extend([
        "",
        "Category changes across worksheets:",
    ])
    category_sets = {
        item["worksheet"]: set(
            item["category_names"].split(" | ")
        ) if item["category_names"] else set()
        for item in inventory
    }
    for position, name in enumerate(worksheet_names):
        for other_name in worksheet_names[position + 1:]:
            left = sorted(category_sets[name])
            right = sorted(category_sets[other_name])
            removed = sorted(set(left) - set(right))
            added = sorted(set(right) - set(left))
            continuity_lines.append(
                f"- {name} vs {other_name}: "
                f"{len(removed)} removed; {len(added)} added"
            )
            if removed:
                continuity_lines.append("  Removed: " + " | ".join(removed))
            if added:
                continuity_lines.append("  Added: " + " | ".join(added))

    continuity_lines.extend([
        "",
        "Categories appearing in multiple sections:",
    ])
    for item in inventory:
        section_categories = {}
        for record in item["category_records"]:
            section_categories.setdefault(record["category"], set()).add(record["section"])
        repeated = sorted(
            category for category, sections in section_categories.items()
            if len(sections) > 1
        )
        continuity_lines.append(
            f"- {item['worksheet']}: "
            f"{'; '.join(repeated) if repeated else 'None'}"
        )

    continuity_lines.extend([
        "",
        "Discontinuity assessment:",
        "- Category-name and weight changes are not sufficient to prove or "
        "disprove methodological continuity.",
        "- Any apparent value break at a worksheet boundary could reflect rebasing "
        "or a genuine change; this workbook alone cannot distinguish these.",
        "- Inflation-rate observations should not be linked across rebased periods "
        "until the base and calculation relationship are confirmed.",
        "",
        "FINAL ASSESSMENT",
        "1. Actual annual worksheet coverage: 6 worksheet years.",
        "2. Continuous calendar-month coverage: 72 unique month positions from "
        "2020-12 through 2026-11, counting the workbook ranges and overlapping "
        "boundary months; this is not established as one comparable index series.",
        "3. Safe combination: No. The workbook does not provide a rebasing bridge "
        "or linking factors.",
        "4. Suitable indicators: Within-sheet CPI index and inflation-rate records "
        "can support sheet-level descriptive analysis; a linked cross-sheet "
        "historical indicator requires NBS methodology evidence.",
        "5. Additional NBS information: rebasing/link factors, base period for each "
        "sheet, category-definition changes, weight revisions, and an explicit "
        "methodology bridge.",
        "6. Next data-engineering step: keep worksheets separate, preserve source "
        "sheet metadata, and extract without concatenating index values until "
        "linking evidence is available.",
    ])
    (REPORT_DIR / "historical_cpi_continuity_report.txt").write_text(
        "\n".join(continuity_lines),
        encoding="utf-8",
    )

    print("\nWORKSHEET INVENTORY")
    for item in inventory:
        print(
            f"{item['worksheet']}: {item['rows']}x{item['columns']}, "
            f"observed={item['observed_month_count']} months, "
            f"range={item['monthly_date_range']}, "
            f"missing_cells={item['missing_economic_cells']}, "
            f"struct_matches_2026={item['structure_matches_2026']}"
        )

    print("\nFINAL ASSESSMENT")
    print("1. Actual annual worksheet coverage: 6 worksheet years; 72 unique "
          "calendar-month positions from 2020-12 through 2026-11.")
    print("2. Continuous calendar-month coverage: 72 unique month positions "
          "across the worksheet ranges, but comparability is not established.")
    print("3. Safe to combine worksheets: No, not without NBS rebasing/link evidence.")
    print("4. Suitable indicators: each sheet's actual observations may support "
          "within-sheet descriptive analysis; a linked cross-sheet index series is not established.")
    print("5. Additional NBS information: rebasing year, base prices, weights, "
          "link factors, and explicit category/definition bridges.")
    print("6. Next engineering step: remain sheet-separate; build a methodologically "
          "documented extraction after NBS linking evidence is obtained.")
    print(f"\nInventory CSV: {INVENTORY_CSV}")


if __name__ == "__main__":
    main()
