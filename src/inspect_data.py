
import importlib.util
import io
from pathlib import Path

import pandas as pd
import xlrd


BASE_DIR = Path(__file__).resolve().parent.parent
FILE_PATH = (
    BASE_DIR
    / "data"
    / "raw"
    / "en-1796790685-CPI Summary_112026.xls"
)
SHEET_NAME = "2026_REBASED SERIES"


def main() -> None:
    xlrd_spec = importlib.util.find_spec("xlrd")
    print("xlrd installed:", xlrd_spec is not None)

    if xlrd_spec is None:
        raise RuntimeError("xlrd is not installed in the project's .venv")

    if not FILE_PATH.exists():
        raise FileNotFoundError(f"Dataset not found: {FILE_PATH}")

    excel = pd.ExcelFile(FILE_PATH, engine="xlrd")

    print("\nAVAILABLE WORKSHEETS")
    for name in excel.sheet_names:
        print(name)

    if SHEET_NAME not in excel.sheet_names:
        raise ValueError(
            f"Worksheet not found: {SHEET_NAME}. "
            f"Available sheets: {excel.sheet_names}"
        )

    df = pd.read_excel(
        FILE_PATH,
        sheet_name=SHEET_NAME,
        header=None,
        engine="xlrd",
    )

    workbook = xlrd.open_workbook(str(FILE_PATH))
    sheet = workbook.sheet_by_name(SHEET_NAME)

    # Pandas and xlrd both use zero-based indices for rows and columns.
    report = io.StringIO()

    def emit(text: str = "") -> None:
        print(text)
        report.write(text + "\n")

    emit("CPI STRUCTURAL ANALYSIS REPORT")
    emit(f"Workbook: {FILE_PATH}")
    emit(f"Worksheet: {SHEET_NAME}")
    emit(f"xlrd installed: {xlrd_spec is not None}")
    emit(f"Dimensions: {df.shape[0]} rows x {df.shape[1]} columns")

    emit("\nAVAILABLE WORKSHEETS")
    for name in excel.sheet_names:
        emit(name)

    emit("\nROW AND COLUMN INDEX CONVENTION")
    emit("Pandas row index is zero-based.")
    emit("Original Excel row number is Pandas row index + 1.")
    emit("Pandas column index is zero-based.")

    emit("\nALL 41 ROWS AND 16 COLUMNS (PANDAS REPRESENTATION)")
    table = df.copy()
    table.insert(0, "Excel_Row", [index + 1 for index in table.index])
    table.insert(0, "Pandas_Row", table.index)
    emit(table.to_string(index=False))

    emit("\nRAW CELLS: EVERY ROW 0-40 AND EVERY COLUMN 0-15")
    emit("Empty xlrd cells are shown as <EMPTY>; text and numbers use repr().")
    for row_index in range(df.shape[0]):
        excel_row = row_index + 1
        emit(
            f"Pandas row {row_index}, Excel row {excel_row}: "
            + repr(sheet.row_values(row_index))
        )

    emit("\nEXACT HEADER AND SECTION BOUNDARY ANALYSIS")
    emit(
        "Column-header row: Pandas index 1, Excel row 2 "
        "(values: S/N, MAJOR GROUPS, Weights, monthly dates)."
    )
    emit(
        "Main CPI section: Pandas rows 1-16, Excel rows 2-17 "
        "(header row 2 plus INFLATION RATE, ALL ITEMS INDEX, and major-group category rows)."
    )
    emit(
        "Main CPI category rows: Pandas 2-16, Excel 3-17 "
        "(category name is in column 1)."
    )
    emit(
        "Other Selected Groups section: Pandas rows 17-28, Excel rows 18-29 "
        "(section title row 17/18 plus category rows through Pandas row 28/Excel row 29)."
    )
    emit(
        "Inflation Rates section: Pandas rows 29-40, Excel rows 30-41 "
        "(section title row 29/30 plus category rows through Pandas row 40/Excel row 41)."
    )

    emit("\nSECTION TITLES AND CATEGORY NAMES OBSERVED")
    emit("Report/title: Pandas row 0, Excel row 1")
    emit("  SUMMARY OF REBASED NATIONAL CONSUMER PRICE INDEX (NCPI),...")
    emit("Main CPI section title/label: Pandas row 1, Excel row 2")
    emit("  MAJOR GROUPS")
    emit("Main CPI metric/category rows:")
    for row_index in range(2, 17):
        emit(f"  Pandas {row_index}, Excel {row_index + 1}: {sheet.row_values(row_index)[1]!r}")
    emit("Other Selected Groups title:")
    emit("  Pandas 17, Excel 18: Other Selected Groups")
    emit("Other Selected Groups category rows:")
    for row_index in range(18, 29):
        emit(f"  Pandas {row_index}, Excel {row_index + 1}: {sheet.row_values(row_index)[1]!r}")
    emit("Inflation Rates title:")
    emit("  Pandas 29, Excel 30: INFLATION RATES")
    emit("Inflation Rates category rows:")
    for row_index in range(30, 41):
        emit(f"  Pandas {row_index}, Excel {row_index + 1}: {sheet.row_values(row_index)[1]!r}")

    emit("\nMONTHLY DATE COLUMNS")
    for col_index in range(3, 16):
        raw_value = sheet.cell_value(1, col_index)
        date_value = xlrd.xldate_as_datetime(raw_value, workbook.datemode)
        emit(
            f"  Pandas column {col_index}: Excel column "
            f"{xlrd.formula.colname(col_index)}; date={date_value.date().isoformat()}"
        )

    emit("\nDECEMBER 2026 COLUMN")
    december_col = 15
    emit("Pandas column 15; Excel column P; header date 2026-12-01")
    emit("Missing cells in December 2026 (Pandas index / Excel row / row label):")
    for row_index in range(df.shape[0]):
        if df.iloc[row_index, december_col] is pd.NaT or pd.isna(df.iloc[row_index, december_col]):
            row_label = sheet.row_values(row_index)[1]
            emit(
                f"  Pandas {row_index}, Excel {row_index + 1}: "
                f"{row_label if row_label != '' else '<blank/section text>'}"
            )

    emit("\nDECEMBER 2026 NON-MISSING CELLS")
    for row_index in range(df.shape[0]):
        value = df.iloc[row_index, december_col]
        if not pd.isna(value):
            emit(
                f"  Pandas {row_index}, Excel {row_index + 1}: "
                f"{sheet.row_values(row_index)[1]!r} = {value!r}"
            )

    emit("\nMISSING-VALUE INTERPRETATION")
    emit(
        "The December 2026 column contains a header date in Pandas row 1 and no numerical "
        "December observation in the main CPI or Other Selected Groups report rows. "
        "The workbook itself shows December 2026 cells as blank in the observed report area."
    )
    emit(
        "These 39 missing appearances are blank report cells rather than evidence that an "
        "observation was set to zero or estimated. The only non-title/non-header meaning "
        "that can be confirmed is that no value is stored in those xlrd cells."
    )

    emit("\nMISSING VALUE COUNTS BY PANDAS COLUMN")
    for col_index, count in df.isna().sum().items():
        emit(f"  Column {col_index}: {count}")

    emit("\nPROPOSED SAFE EXTRACTION SCHEMA (NOT IMPLEMENTED)")
    emit("  Dataset grain: one CPI observation per category and reference month.")
    emit("  Columns:")
    emit("    period (normalized date)")
    emit("    section (Major Groups, Other Selected Groups, Inflation Rates)")
    emit("    category_name (as printed in the workbook)")
    emit("    serial_number (when present; nullable)")
    emit("    weight (when present; nullable)")
    emit("    measure (Inflation Rate, All Items Index, or category-specific Index)")
    emit("    observation_value (decimal/float; preserve NA as NA)")
    emit("    source_sheet")
    emit("    source_excel_row")
    emit("  Preserve blank observations exactly as missing; do not fill or estimate.")
    emit("  Keep reporting structure separate from machine-ready observations until future validation.")

    report_text = report.getvalue()
    REPORT_PATH = BASE_DIR / "reports" / "cpi_structure_analysis.txt"
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(report_text, encoding="utf-8")
    emit(f"\nReport saved to: {REPORT_PATH}")


if __name__ == "__main__":
    main()
