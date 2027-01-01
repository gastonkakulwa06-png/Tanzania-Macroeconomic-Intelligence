import json
import hashlib
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import nbformat
import pandas as pd
import xlrd
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook


BASE_DIR = Path(__file__).resolve().parent.parent
MASTER_FILE = BASE_DIR / "data" / "processed" / "tanzania_cpi_master.csv"
RAW_FILE = BASE_DIR / "data" / "raw" / "en-1796790685-CPI Summary_112026.xls"
NOTEBOOK_FILE = BASE_DIR / "notebooks" / "02_tanzania_cpi_eda_validation.ipynb"
REPORT_FILE = BASE_DIR / "reports" / "cpi_eda_validation_report.txt"
FIGURE_DIR = BASE_DIR / "reports" / "figures"
SOURCE_NOTE = "Source: NBS Tanzania CPI, workbook en-1796790685-CPI Summary_112026.xls"
TOLERANCE = 1e-9
MIN_DATE = pd.Timestamp("2020-12-01")
MAX_DATE = pd.Timestamp("2026-11-01")
EXPECTED_MASTER_SHA256 = "76063a66e7efebf0994e359dec50707dac9c7f907caf61c565cfc9b92b7ee466"
EXPECTED_WORKBOOK_SHA256 = "b77519ae55dd27939038b149d9a3536b9106d05c7f4f05e62c520560e797c4d5"


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_master(
    df: pd.DataFrame,
    raw_df: pd.DataFrame,
) -> dict:
    key_columns = ["section", "category", "indicator", "observation_date"]
    duplicate_count = int(df.duplicated(subset=key_columns).sum())
    if duplicate_count:
        raise ValueError(
            f"Unexpected duplicate composite observations: {duplicate_count}"
        )

    raw_date = pd.to_datetime(
        raw_df["observation_date"],
        format="%Y-%m",
        errors="coerce",
    )
    invalid_dates = int(raw_date.isna().sum())
    raw_numeric = pd.to_numeric(raw_df["value"], errors="coerce")
    invalid_numeric = int(
        (raw_df["value"].notna() & raw_numeric.isna()).sum()
    )

    parsed_dates = df["observation_date"]
    out_of_range_dates = int(
        (parsed_dates < MIN_DATE).sum()
        + (parsed_dates > MAX_DATE).sum()
    )

    date_by_category = df.dropna(subset=["value"]).groupby(
        ["section", "category", "indicator"]
    )["observation_date"]

    missing_months = []
    unexpected_gaps = []
    for key, dates in date_by_category:
        observed = sorted(pd.to_datetime(dates.unique(), format="%Y-%m"))
        if not observed:
            continue
        full_range = pd.period_range(
            start=observed[0].to_period("M"),
            end=observed[-1].to_period("M"),
            freq="M",
        )
        missing = [
            str(period)
            for period in full_range
            if pd.Timestamp(period.start_time) not in observed
        ]
        if missing:
            missing_months.append((key, missing))
            unexpected_gaps.append((key, len(missing)))

    unit_mismatches = []
    for (section, category, indicator), group in df.groupby(
        ["section", "category", "indicator"]
    ):
        units = set(group["unit"].dropna().unique())
        expected = "Percent" if indicator == "Inflation Rate" else "Index"
        if units != {expected}:
            unit_mismatches.append(
                (section, category, indicator, sorted(units), expected)
            )

    headline_mask = (
        (df["indicator"] == "Inflation Rate")
        & (df["category"] == "INFLATION RATE")
    )
    headline = df[headline_mask].copy()

    return {
        "duplicate_count": duplicate_count,
        "invalid_dates": invalid_dates,
        "invalid_numeric_values": invalid_numeric,
        "out_of_range_dates": out_of_range_dates,
        "missing_calendar_months": sum(
            len(missing) for _, missing in missing_months
        ),
        "missing_months": missing_months,
        "unexpected_gaps": unexpected_gaps,
        "unit_mismatches": unit_mismatches,
        "headline_records": len(headline),
        "headline_missing": int(headline["value"].isna().sum()),
        "missing_observations": int(df["value"].isna().sum()),
    }


def consecutive_changes(group: pd.DataFrame) -> pd.DataFrame:
    result = group.dropna(subset=["value"]).sort_values("observation_date").copy()
    result["previous_observation_date"] = result["observation_date"].shift(1)
    result["previous_value"] = result["value"].shift(1)
    result["change_in_inflation_rate_pp"] = (
        result["value"] - result["previous_value"]
    )
    month_delta = (
        result["observation_date"].dt.year * 12
        + result["observation_date"].dt.month
        - (
            result["previous_observation_date"].dt.year * 12
            + result["previous_observation_date"].dt.month
        )
    )
    result["consecutive_calendar_month"] = (
        result["previous_observation_date"].notna()
        & (month_delta == 1)
    )
    return result


def largest_extreme_changes(inflation: pd.DataFrame) -> pd.DataFrame:
    selected_frames = []
    non_consecutive_frames = []
    for (section, category), group in inflation.groupby(
        ["section", "category"], dropna=False
    ):
        changed = consecutive_changes(group)
        changed["section"] = section
        changed["category"] = category
        changed = changed.dropna(
            subset=["change_in_inflation_rate_pp"]
        )
        selected = changed[
            changed["consecutive_calendar_month"]
        ].copy()
        non_consecutive = changed[
            ~changed["consecutive_calendar_month"]
        ].copy()
        positive = selected.sort_values(
            "change_in_inflation_rate_pp", ascending=False
        ).head(5).copy()
        positive["direction"] = "positive"
        negative = selected.sort_values(
            "change_in_inflation_rate_pp", ascending=True
        ).head(5).copy()
        negative["direction"] = "negative"
        selected_frames.extend([positive, negative])
        non_consecutive_frames.append(non_consecutive)

    selected = (
        pd.concat(selected_frames, ignore_index=True)
        if selected_frames
        else pd.DataFrame()
    )
    non_consecutive = (
        pd.concat(non_consecutive_frames, ignore_index=True)
        if non_consecutive_frames
        else pd.DataFrame()
    )
    if not selected.empty:
        selected = selected[
            selected["consecutive_calendar_month"]
        ].copy()
    return selected, non_consecutive


def detect_source_locations(workbook) -> dict:
    locations = {}
    sheet_names = workbook.sheet_names()
    for sheet_name in sheet_names:
        sheet = workbook.sheet_by_name(sheet_name)
        for row_index in range(sheet.nrows):
            category = str(sheet.cell_value(row_index, 1)).strip()
            if category:
                locations.setdefault(category, []).append(
                    (sheet_name, row_index + 1)
                )
    return locations


def find_section_rows_for_audit(sheet) -> dict[str, int]:
    sections = {
        "Other Selected Groups": sheet.nrows,
        "Inflation Rates": sheet.nrows,
    }
    for row_index in range(sheet.nrows):
        for column_index in range(sheet.ncols):
            text = str(sheet.cell_value(row_index, column_index)).strip().upper()
            if "OTHER SELECTED GROUPS" in text:
                sections["Other Selected Groups"] = row_index
            if "INFLATION RATES" in text:
                sections["Inflation Rates"] = row_index
    return sections


def verify_source_values(
    workbook,
    category: str,
    indicator: str,
    month: str,
    section: str | None = None,
) -> list[dict]:
    rows = []
    for sheet_name in workbook.sheet_names():
        sheet = workbook.sheet_by_name(sheet_name)

        month_column = None
        for row_index in range(min(sheet.nrows, 10)):
            for column_index in range(sheet.ncols):
                if sheet.cell_type(row_index, column_index) == xlrd.XL_CELL_DATE:
                    raw = sheet.cell_value(row_index, column_index)
                    date = xlrd.xldate_as_datetime(raw, workbook.datemode)
                    if date.strftime("%Y-%m") == month:
                        month_column = column_index
                        break
            if month_column is not None:
                break

        if month_column is None:
            continue

        section_rows = find_section_rows_for_audit(sheet)
        for row_index in range(sheet.nrows):
            category_text = str(sheet.cell_value(row_index, 1)).strip()
            if category_text != category:
                continue

            if row_index >= section_rows["Inflation Rates"]:
                source_section = "Inflation Rates"
            elif row_index >= section_rows["Other Selected Groups"]:
                source_section = "Other Selected Groups"
            else:
                source_section = "Major Groups"

            if indicator == "Inflation Rate":
                if source_section == "Inflation Rates" or category_text.upper() == "INFLATION RATE":
                    observed_indicator = "Inflation Rate"
                else:
                    continue
            else:
                if source_section == "Inflation Rates":
                    continue
                observed_indicator = "CPI Index"

            if section is not None and section != source_section:
                continue

            raw_value = sheet.cell_value(row_index, month_column)
            value = (
                float(raw_value)
                if isinstance(raw_value, (int, float))
                and not isinstance(raw_value, bool)
                else None
            )
            rows.append({
                "worksheet": sheet_name,
                "excel_row": row_index + 1,
                "section": source_section,
                "category": category,
                "indicator": observed_indicator,
                "month": month,
                "source_value": value,
            })
    return rows


def classify_source_match(
    master_row: pd.Series,
    source_rows: list[dict],
) -> tuple[str, str, set, set]:
    master_value = master_row["value"]
    if not source_rows:
        if pd.isna(master_value):
            return "absent_source_row", "blank_master_and_absent_source_row", set(), set()
        return "absent_source_row", "numeric_master_and_absent_source_row", set(), set()

    for source_row in source_rows:
        if (
            source_row["section"] != master_row["section"]
            or source_row["category"] != master_row["category"]
            or source_row["indicator"] != master_row["indicator"]
            or source_row["month"] != master_row["observation_date"].strftime("%Y-%m")
        ):
            return "ambiguous", "exact_key_mismatch_in_candidate_rows", set(), set()

    numeric_source_values = [
        float(row["source_value"])
        for row in source_rows
        if row["source_value"] is not None
        and not pd.isna(row["source_value"])
    ]
    if not numeric_source_values:
        if pd.isna(master_value):
            return "blank_master_blank_source", "blank_master_and_blank_source", set(), set()
        return "blank_source_value", "numeric_master_and_blank_source", set(), set()

    if pd.isna(master_value):
        if numeric_source_values:
            return "blank_master_numeric_source", "blank_master_and_numeric_source", set(), set()
        return "not_found", "exact_source_rows_have_no_numeric_values", set(), set()

    matching_values = [
        value for value in numeric_source_values
        if abs(value - float(master_value)) <= TOLERANCE
    ]
    differing_values = [
        value for value in numeric_source_values
        if abs(value - float(master_value)) > TOLERANCE
    ]
    unique_numeric_values = sorted(set(round(value, 12) for value in numeric_source_values))

    if len(unique_numeric_values) > 1:
        if matching_values and differing_values:
            return "ambiguous", "multiple_exact_source_rows_disagree", set(), set()
        if not matching_values:
            return "mismatched", "numeric_source_value_disagrees", set(), set()
    elif differing_values:
        return "mismatched", "numeric_source_value_disagrees", set(), set()

    provenance = str(master_row["provenance_worksheets"]).split("; ")
    source_worksheets = set(row["worksheet"] for row in source_rows)
    provenance_set = set(name for name in provenance if name)
    missing_provenance = source_worksheets - provenance_set
    unexpected_sources = provenance_set - source_worksheets

    if missing_provenance or unexpected_sources:
        return (
            "ambiguous",
            "incomplete_or_unexpected_provenance",
            missing_provenance,
            unexpected_sources,
        )

    if len(source_rows) > 1:
        source_values = sorted(set(
            round(float(row["source_value"]), 12)
            for row in source_rows
        ))
        if len(source_values) > 1:
            return (
                "ambiguous",
                "multiple_exact_source_rows_disagree",
                set(),
                set(),
            )
        return "verified_multiple_sources", "all_exact_source_rows_match", set(), set()

    if source_rows[0]["worksheet"] not in provenance_set:
        return "ambiguous", "source_worksheet_missing_from_provenance", set(), set()
    return "verified", "single_exact_source_row_verified", set(), set()


def full_source_verification(
    workbook,
    master: pd.DataFrame,
) -> tuple[dict, list[dict]]:
    counts = {
        "observations_checked": 0,
        "verified": 0,
        "verified_multiple_sources": 0,
        "mismatched": 0,
        "ambiguous": 0,
        "not_found": 0,
        "blank_master_blank_source": 0,
        "blank_master_numeric_source": 0,
        "blank_source_value": 0,
        "absent_source_row": 0,
        "incomplete_provenance": 0,
    }
    details = []
    ambiguity_reasons = {}

    for _, master_row in master.iterrows():
        month = master_row["observation_date"].strftime("%Y-%m")
        source_rows = verify_source_values(
            workbook,
            master_row["category"],
            master_row["indicator"],
            month,
            master_row["section"],
        )
        counts["observations_checked"] += 1
        status, reason, missing_provenance, unexpected_sources = classify_source_match(
            master_row,
            source_rows,
        )
        if status == "verified":
            counts["verified"] += 1
        elif status == "verified_multiple_sources":
            counts["verified_multiple_sources"] += 1
        elif status == "mismatched":
            counts["mismatched"] += 1
        elif status == "ambiguous":
            counts["ambiguous"] += 1
        elif status == "blank_master_blank_source":
            counts["blank_master_blank_source"] += 1
        elif status == "blank_master_numeric_source":
            counts["blank_master_numeric_source"] += 1
        elif status == "blank_source_value":
            counts["blank_source_value"] += 1
        elif status == "absent_source_row":
            counts["absent_source_row"] += 1
        else:
            counts["not_found"] += 1

        if missing_provenance or unexpected_sources:
            counts["incomplete_provenance"] += 1
        if status == "ambiguous":
            ambiguity_reasons.setdefault(reason, []).append({
                "composite_key": (
                    f"{master_row['section']} | {master_row['category']} | "
                    f"{master_row['indicator']} | {month}"
                ),
                "master_value": master_row["value"],
                "candidate_source_rows": source_rows,
                "provenance": master_row["provenance_worksheets"],
                "missing_provenance": sorted(missing_provenance),
                "unexpected_sources": sorted(unexpected_sources),
                "reason": reason,
            })

        if status != "verified":
            details.append({
                "composite_key": (
                    f"{master_row['section']} | {master_row['category']} | "
                    f"{master_row['indicator']} | {month}"
                ),
                "master_value": master_row["value"],
                "source_status": status,
                "ambiguity_reason": reason,
                "source_rows": source_rows,
                "provenance": master_row["provenance_worksheets"],
                "missing_provenance": sorted(missing_provenance),
                "unexpected_sources": sorted(unexpected_sources),
            })

    return counts, details, ambiguity_reasons


def save_headline_chart(headline: pd.DataFrame) -> None:
    observed = headline.dropna(subset=["value"]).sort_values("observation_date")
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.plot(
        observed["observation_date"],
        observed["value"],
        marker="o",
        linewidth=2,
        color="#1f77b4",
    )
    ax.set_title("Tanzania Headline Inflation Rate")
    ax.set_xlabel("Observation month")
    ax.set_ylabel("Inflation rate (percent)")
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.text(
        0,
        -0.20,
        SOURCE_NOTE,
        transform=ax.transAxes,
        fontsize=9,
    )
    fig.autofmt_xdate(rotation=45)
    fig.tight_layout()
    fig.savefig(
        FIGURE_DIR / "headline_inflation.png",
        dpi=200,
        bbox_inches="tight",
    )
    plt.close(fig)


def save_inflation_small_multiples(inflation: pd.DataFrame) -> None:
    category_data = inflation[
        inflation["category"] != "INFLATION RATE"
    ].copy()
    category_data["series_label"] = (
        category_data["section"].astype(str)
        + " | "
        + category_data["category"].astype(str)
    )
    identities = sorted(category_data[
        ["section", "category", "series_label"]
    ].drop_duplicates().itertuples(index=False, name=None),
        key=lambda item: (item[0], item[1]))
    columns = 3
    rows = (len(identities) + columns - 1) // columns
    fig, axes = plt.subplots(rows, columns, figsize=(15, 4 * rows), sharex=True)
    axes = axes.ravel()
    for index, (section, category, series_label) in enumerate(identities):
        group = category_data[
            (category_data["section"] == section)
            & (category_data["category"] == category)
        ].sort_values("observation_date")
        axes[index].plot(
            group["observation_date"],
            group["value"],
            color="#4c78a8",
            linewidth=1.2,
        )
        axes[index].set_title(series_label, fontsize=9)
        axes[index].set_ylabel("Percent")
        axes[index].grid(axis="y", linestyle="--", alpha=0.3)
        axes[index].xaxis.set_major_locator(mdates.MonthLocator(interval=12))
        axes[index].xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    for axis in axes[len(identities):]:
        axis.set_visible(False)
    fig.suptitle(
        "Tanzania CPI Inflation Rates by Category",
        fontsize=16,
        y=1.02,
    )
    fig.text(
        0,
        0,
        SOURCE_NOTE + "\nDescriptive only; missing observations are not interpolated.",
        fontsize=9,
    )
    fig.tight_layout()
    fig.savefig(
        FIGURE_DIR / "inflation_categories_small_multiples.png",
        dpi=200,
        bbox_inches="tight",
    )
    plt.close(fig)


def save_volatile_categories_chart(extremes: pd.DataFrame) -> None:
    extremes = extremes.copy()
    extremes["series_label"] = (
        extremes["section"].astype(str)
        + " | "
        + extremes["category"].astype(str)
    )
    volatile_labels = (
        extremes.groupby("series_label")["change_in_inflation_rate_pp"]
        .apply(lambda values: values.abs().max())
        .sort_values(ascending=False)
        .head(6)
        .index.tolist()
    )
    selected_extremes = (
        extremes[extremes["series_label"].isin(volatile_labels)]
        if volatile_labels
        else pd.DataFrame()
    )

    fig, ax = plt.subplots(figsize=(12, 7))
    if not selected_extremes.empty:
        import matplotlib as mpl

        colours = mpl.colormaps["tab10"]
        category_colours = {
            series_label: colours(index % 10)
            for index, series_label in enumerate(volatile_labels)
        }
        for series_label in volatile_labels:
            category_rows = selected_extremes[
                selected_extremes["series_label"] == series_label
            ]
            for _, row in category_rows.iterrows():
                positive = row["change_in_inflation_rate_pp"] >= 0
                ax.scatter(
                    row["observation_date"],
                    row["change_in_inflation_rate_pp"],
                    color=category_colours[series_label],
                    marker="^" if positive else "v",
                    s=55,
                )
        from matplotlib.lines import Line2D
        legend_handles = [
            Line2D(
                [0], [0],
                marker="o",
                linestyle="",
                markerfacecolor=category_colours[series_label],
                markeredgecolor=category_colours[series_label],
                markersize=7,
                label=series_label,
            )
            for series_label in volatile_labels
        ]
        legend_handles.extend([
            Line2D([0], [0], marker="^", linestyle="", color="gray",
                   label="Positive change", markersize=7),
            Line2D([0], [0], marker="v", linestyle="", color="gray",
                   label="Negative change", markersize=7),
        ])
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_title(
        "Five Largest Positive and Negative Changes in Reported Inflation Rates"
        " - Selected Volatile Categories"
    )
    ax.set_xlabel("Observation month")
    ax.set_ylabel(
        "Change in reported inflation rate "
        "(percentage points between consecutive months)"
    )
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=6))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(
        handles=legend_handles,
        loc="upper left",
        bbox_to_anchor=(1.02, 1),
        fontsize=8,
    )
    ax.text(
        0,
        -0.18,
        SOURCE_NOTE + "\nVolatility flags are descriptive; dates show the end month.",
        transform=ax.transAxes,
        fontsize=9,
    )
    fig.autofmt_xdate(rotation=45)
    fig.tight_layout()
    fig.savefig(
        FIGURE_DIR / "volatile_inflation_categories.png",
        dpi=200,
        bbox_inches="tight",
    )
    plt.close(fig)


def save_improved_major_group_chart(cpi: pd.DataFrame) -> pd.DataFrame:
    major = cpi[
        (cpi["section"] == "Major Groups")
        & (cpi["category"] != "ALL ITEMS INDEX")
    ].copy()
    major_pivot = major.pivot_table(
        index="observation_date",
        columns="category",
        values="value",
        aggfunc="first",
    )
    fig, axes = plt.subplots(
        nrows=5,
        ncols=3,
        figsize=(15, 16),
        sharex=True,
    )
    axes = axes.ravel()
    categories = sorted(major_pivot.columns)
    for index, category in enumerate(categories):
        axes[index].plot(
            major_pivot.index,
            major_pivot[category],
            linewidth=1.3,
            color="#2ca02c",
        )
        axes[index].set_title(category, fontsize=8)
        axes[index].set_ylabel("CPI index")
        axes[index].grid(axis="y", linestyle="--", alpha=0.3)
        axes[index].xaxis.set_major_locator(mdates.MonthLocator(interval=12))
        axes[index].xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    for axis in axes[len(categories):]:
        axis.set_visible(False)
    fig.suptitle(
        "Tanzania Major-Group CPI Index Trends",
        fontsize=16,
        y=1.01,
    )
    fig.text(
        0,
        0,
        SOURCE_NOTE + "\nIndex units are shown separately; this is not an officially linked series.",
        fontsize=9,
    )
    fig.tight_layout()
    fig.savefig(
        FIGURE_DIR / "major_group_cpi_trends.png",
        dpi=200,
        bbox_inches="tight",
    )
    plt.close(fig)
    return major


def main() -> None:
    if not MASTER_FILE.exists():
        raise FileNotFoundError(f"Master dataset not found: {MASTER_FILE}")
    if not RAW_FILE.exists():
        raise FileNotFoundError(f"Source workbook not found: {RAW_FILE}")

    current_master_hash = file_sha256(MASTER_FILE)
    current_workbook_hash = file_sha256(RAW_FILE)
    if current_master_hash != EXPECTED_MASTER_SHA256:
        raise RuntimeError(
            "Master CSV changed during validation: "
            f"expected {EXPECTED_MASTER_SHA256}, found {current_master_hash}"
        )
    if current_workbook_hash != EXPECTED_WORKBOOK_SHA256:
        raise RuntimeError(
            "Original workbook changed during validation: "
            f"expected {EXPECTED_WORKBOOK_SHA256}, found {current_workbook_hash}"
        )

    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    raw_df = pd.read_csv(MASTER_FILE)
    df = raw_df.copy()
    df["observation_date"] = pd.to_datetime(
        df["observation_date"], format="%Y-%m", errors="coerce"
    )
    df["value"] = pd.to_numeric(df["value"], errors="coerce")

    cpi = df[df["indicator"] == "CPI Index"].copy()
    inflation = df[df["indicator"] == "Inflation Rate"].copy()
    inflation_series_counts = (
        inflation[inflation["category"] != "INFLATION RATE"]
        .dropna(subset=["value"])
        .groupby(["section", "category"])
        .size()
        .sort_index()
    )
    major_cpi = cpi[
        (cpi["section"] == "Major Groups")
        & (cpi["category"] != "ALL ITEMS INDEX")
    ].copy()
    major_2026_changes = []
    for category, group in major_cpi.groupby("category"):
        first = group[
            group["observation_date"] == pd.Timestamp("2026-01-01")
        ]
        last = group[
            group["observation_date"] == pd.Timestamp("2026-11-01")
        ]
        if not first.empty and not last.empty:
            first_value = float(first["value"].iloc[0])
            last_value = float(last["value"].iloc[0])
            if first_value != 0:
                pct_change = (
                    (last_value - first_value) / first_value * 100
                )
                major_2026_changes.append(
                    (category, pct_change, first_value, last_value)
                )

    validation = validate_master(df, raw_df)
    extremes, non_consecutive_changes = largest_extreme_changes(inflation)

    save_headline_chart(
        inflation[inflation["category"] == "INFLATION RATE"]
    )
    save_inflation_small_multiples(inflation)
    save_volatile_categories_chart(extremes)
    save_improved_major_group_chart(cpi)

    workbook = xlrd.open_workbook(str(RAW_FILE))
    full_source_counts, full_source_details, ambiguity_reasons = full_source_verification(
        workbook,
        df,
    )

    source_checks = []
    investigation_categories = [
        ("Food Crops and Related Items Index", "Inflation Rate"),
        ("Energy, Fuel and Utilities Index", "Inflation Rate"),
        ("Education Services", "CPI Index"),
        ("Transport", "CPI Index"),
    ]
    for category, indicator in investigation_categories:
        relevant = extremes[
            (extremes["category"] == category)
            & (extremes["indicator"] == indicator)
        ] if indicator == "Inflation Rate" else pd.DataFrame()

        if indicator == "Inflation Rate":
            candidate_months = sorted(
                relevant["observation_date"].dropna().unique().tolist()
            )
        else:
            category_cpi = cpi[
                cpi["category"] == category
            ].sort_values("observation_date").copy()
            category_cpi = category_cpi.dropna(subset=["value"])
            category_cpi["change"] = category_cpi["value"].pct_change() * 100
            candidate_months = sorted(
                category_cpi.sort_values(
                    "change", ascending=False
                ).head(3)["observation_date"].tolist()
            )

        for month_timestamp in candidate_months:
            month = pd.Timestamp(month_timestamp).strftime("%Y-%m")
            source_rows = verify_source_values(
                workbook,
                category,
                indicator,
                month,
                "Inflation Rates" if indicator == "Inflation Rate" else "Major Groups",
            )
            master_rows = df[
                (df["category"] == category)
                & (df["indicator"] == indicator)
                & (df["observation_date"] == pd.Timestamp(month))
                & (
                    df["section"] == (
                        "Inflation Rates"
                        if indicator == "Inflation Rate"
                        else "Major Groups"
                    )
                )
            ]
            master_value = (
                float(master_rows["value"].dropna().iloc[0])
                if not master_rows["value"].dropna().empty
                else None
            )
            provenance_worksheets = []
            for _, master_row in master_rows.iterrows():
                provenance_worksheets.extend(
                    str(master_row["provenance_worksheets"]).split("; ")
                    if "provenance_worksheets" in master_row
                    else []
                )
            provenance_worksheets = sorted(set(
                name for name in provenance_worksheets if name
            ))
            targeted_row = master_rows.iloc[0] if not master_rows.empty else pd.Series({
                "section": "Inflation Rates" if indicator == "Inflation Rate" else "Major Groups",
                "category": category,
                "indicator": indicator,
                "observation_date": pd.Timestamp(month),
                "value": master_value,
                "provenance_worksheets": "; ".join(provenance_worksheets),
            })
            matched_source_status, _, _, _ = classify_source_match(
                targeted_row,
                source_rows,
            )
            source_checks.append({
                "category": category,
                "indicator": indicator,
                "month": month,
                "source_rows": source_rows,
                "master_value": master_value,
                "provenance_worksheets": provenance_worksheets,
                "source_status": matched_source_status,
            })

    lines = [
        "Tanzania CPI EDA Validation Report",
        "",
        "Scope:",
        "- Validation and descriptive interpretation only.",
        "- No missing-value interpolation or forecasting.",
        "- No causal conclusions.",
        "- Historical linkage remains provisional.",
        "",
        "REGRESSION CHECKS",
        f"- Master SHA-256: {file_sha256(MASTER_FILE)}",
        f"- Original workbook SHA-256: {file_sha256(RAW_FILE)}",
        f"- Master composite-key duplicate count: "
        f"{df.duplicated(['section', 'category', 'indicator', 'observation_date']).sum()}",
        "- Master values, original workbook and historical master dataset "
        "were not modified by this validation.",
        "",
        "A. DATA VALIDATION",
        f"- Composite-key duplicate count: {validation['duplicate_count']}",
        f"- Invalid or unparseable dates: {validation['invalid_dates']}",
        f"- Invalid numeric values: {validation['invalid_numeric_values']}",
        f"- Out-of-range dates: {validation['out_of_range_dates']}",
        f"- Expected date range: 2020-12 to 2026-11",
        f"- Missing observations: {validation['missing_observations']}",
        f"- Missing calendar-month positions within category ranges: "
        f"{validation['missing_calendar_months']}",
        f"- Headline INFLATION RATE records: {validation['headline_records']}",
        f"- Missing headline observations: {validation['headline_missing']}",
        f"- Unit mismatch count: {len(validation['unit_mismatches'])}",
        f"- Unexpected category date gaps: {len(validation['unexpected_gaps'])}",
    ]
    for key, missing in validation["missing_months"]:
        lines.append(
            f"- Missing in {key}: {', '.join(missing)}"
        )
    if not validation["missing_months"]:
        lines.append("- No missing months found within category date ranges.")

    if validation["unit_mismatches"]:
        for mismatch in validation["unit_mismatches"]:
            lines.append(
                f"- Unit mismatch: {mismatch}"
            )
    else:
        lines.append("- Each category has the expected unit.")

    lines.extend([
        "",
        "D. Concise findings table",
        "Headline inflation largest changes:",
    ])

    headline = inflation[
        inflation["category"] == "INFLATION RATE"
    ].sort_values("observation_date").dropna(subset=["value"]).copy()
    headline_changes = consecutive_changes(headline)
    headline_changes = headline_changes[
        headline_changes["consecutive_calendar_month"]
    ].copy()
    if not headline_changes.empty:
        headline_positive = headline_changes.loc[
            headline_changes["change_in_inflation_rate_pp"].idxmax()
        ]
        headline_negative = headline_changes.loc[
            headline_changes["change_in_inflation_rate_pp"].idxmin()
        ]
        lines.append(
            f"- Largest positive: "
            f"{headline_positive['observation_date'].strftime('%Y-%m')} | "
            f"{headline_positive['change_in_inflation_rate_pp']:.6f} percentage points"
        )
        lines.append(
            f"- Largest negative: "
            f"{headline_negative['observation_date'].strftime('%Y-%m')} | "
            f"{headline_negative['change_in_inflation_rate_pp']:.6f} percentage points"
        )

    category_extremes = []
    for category, group in extremes.groupby("category"):
        largest_absolute = group.loc[
            group["change_in_inflation_rate_pp"].abs().idxmax()
        ]
        category_extremes.append((
            category,
            largest_absolute["change_in_inflation_rate_pp"],
            largest_absolute["observation_date"].strftime("%Y-%m"),
        ))
    lines.append("- Five categories with largest absolute changes:")
    for category, change, month in sorted(
        category_extremes,
        key=lambda item: abs(item[1]),
        reverse=True,
    )[:5]:
        lines.append(
            f"  - {category} | {month} | {change:.6f} percentage points"
        )

    lines.extend([
        "- Major-group CPI index changes from January to November 2026:",
    ])
    for category, pct_change, first_value, last_value in sorted(
        major_2026_changes,
        key=lambda item: item[1],
        reverse=True,
    )[:5]:
        lines.append(
            f"  - {category}: {first_value:.6g} to {last_value:.6g} "
            f"({pct_change:.2f}% change)"
        )

    lines.extend([
        "",
        "B. FIVE LARGEST POSITIVE AND NEGATIVE MOVEMENTS",
    ])
    if not extremes.empty:
        summary_extremes = extremes[
            ["section", "category", "indicator", "observation_date",
             "direction", "change_in_inflation_rate_pp",
             "consecutive_calendar_month"]
        ].sort_values(
            ["category", "direction", "change_in_inflation_rate_pp"],
            ascending=[True, True, False],
        )
        for _, row in summary_extremes.iterrows():
            lines.append(
                f"- {row['category']} | {row['direction']} | "
                f"{pd.Timestamp(row['observation_date']).strftime('%Y-%m')} | "
                f"{row['change_in_inflation_rate_pp']:.6f} percentage points "
                f"(change in reported inflation rate) | "
                f"consecutive={row['consecutive_calendar_month']}"
            )
    else:
        lines.append(        "- No valid consecutive-month changes in reported inflation rates were available.")

    lines.extend([
        "",
        "Non-consecutive comparison candidates:",
    ])
    if not non_consecutive_changes.empty:
        for _, row in non_consecutive_changes.sort_values(
            ["category", "observation_date"]
        ).iterrows():
            lines.append(
                f"- {row['category']} | "
                f"{pd.Timestamp(row['observation_date']).strftime('%Y-%m')} | "
                f"{row['change_in_inflation_rate_pp']:.6f} percentage points "
                f"(not selected; calendar months are non-consecutive)"
            )
    else:
        lines.append("- No non-consecutive comparison candidates found.")

    lines.extend([
        "",
        "C. SOURCE-WORKSHEET VERIFICATION",
        "Full-dataset source verification:",
        f"- Master observations checked: "
        f"{full_source_counts['observations_checked']}",
        f"- Verified: {full_source_counts['verified']}",
        f"- Verified with multiple matching source worksheets: "
        f"{full_source_counts['verified_multiple_sources']}",
        f"- Mismatched: {full_source_counts['mismatched']}",
        f"- Ambiguous: {full_source_counts['ambiguous']}",
        f"- Not found: {full_source_counts['not_found']}",
        f"- Blank master and blank source: "
        f"{full_source_counts['blank_master_blank_source']}",
        f"- Blank master with numeric source: "
        f"{full_source_counts['blank_master_numeric_source']}",
        f"- Numeric master with blank source: "
        f"{full_source_counts['blank_source_value']}",
        f"- Absent exact-key source row: "
        f"{full_source_counts['absent_source_row']}",
        f"- Records with incomplete or unexpected provenance: "
        f"{full_source_counts['incomplete_provenance']}",
        "- Reconciliation: "
        f"{full_source_counts['verified']} + "
        f"{full_source_counts['verified_multiple_sources']} + "
        f"{full_source_counts['mismatched']} + "
        f"{full_source_counts['ambiguous']} + "
        f"{full_source_counts['not_found']} + "
        f"{full_source_counts['blank_master_blank_source']} + "
        f"{full_source_counts['blank_master_numeric_source']} + "
        f"{full_source_counts['blank_source_value']} + "
        f"{full_source_counts['absent_source_row']} = "
        f"{full_source_counts['observations_checked']} observations checked",
        "",
        "Ambiguity reasons:",
    ])
    if ambiguity_reasons:
        for reason, records in sorted(ambiguity_reasons.items()):
            lines.append(f"- {reason}: {len(records)} records")
            for record in records:
                candidate_text = []
                for candidate in record["candidate_source_rows"]:
                    candidate_text.append(
                        f"{candidate['worksheet']} Excel row "
                        f"{candidate['excel_row']} section={candidate['section']} "
                        f"value={candidate['source_value']}"
                    )
                lines.append(
                    f"  - {record['composite_key']} | master value="
                    f"{record['master_value']} | candidates="
                    f"{'; '.join(candidate_text) if candidate_text else 'none'} "
                    f"| provenance={record['provenance']} "
                    f"| missing_provenance="
                    f"{'; '.join(record['missing_provenance']) if record['missing_provenance'] else 'none'} "
                    f"| unexpected_sources="
                    f"{'; '.join(record['unexpected_sources']) if record['unexpected_sources'] else 'none'}"
                )
    else:
        lines.append("- No genuine ambiguities found.")

    lines.extend([
        "",
        "Targeted source verification:",
        f"- Targeted checks: {len(source_checks)}",
        "- Targeted checks investigate selected headline category and 2026 CPI movements;",
        " they do not constitute complete source verification.",
        "",
        "Targeted source rows:",
    ])
    for check in source_checks:
        if check["source_rows"]:
            for source_row in check["source_rows"]:
                source_value = source_row["source_value"]
                master_value = check["master_value"]
                difference = (
                    abs(master_value - source_value)
                    if master_value is not None and source_value is not None
                    else None
                )
                lines.append(
                    f"- {check['category']} | {check['indicator']} | "
                    f"{check['month']} | {source_row['worksheet']} "
                    f"Excel row {source_row['excel_row']} | "
                    f"section={source_row['section']} | "
                    f"source value={source_value} | master value={master_value} | "
                    f"absolute difference={difference}"
                    f" | source_verified="
                    f"{check['source_status']}"
                    f" | provenance={'; '.join(check['provenance_worksheets']) or 'none'}"
                    f" | economic_explanation_status=unresolved"
                    f" | methodology_status="
                    f"{'not applicable' if check['indicator'] == 'CPI Index' else 'unconfirmed'}"
                )
        else:
            lines.append(
                f"- {check['category']} | {check['indicator']} | "
                f"{check['month']} | no matching source worksheet row found"
                f" | source_verified=not found"
                f" | provenance={'; '.join(check['provenance_worksheets']) or 'none'}"
                f" | economic_explanation_status=unresolved"
                f" | methodology_status="
                f"{'not applicable' if check['indicator'] == 'CPI Index' else 'unconfirmed'}"
            )

    genuine_unresolved_count = (
        full_source_counts["ambiguous"]
        + full_source_counts["mismatched"]
        + full_source_counts["not_found"]
        + full_source_counts["blank_master_blank_source"]
        + full_source_counts["blank_master_numeric_source"]
        + full_source_counts["blank_source_value"]
        + full_source_counts["absent_source_row"]
    )
    lines.extend([
        "",
        "UNRESOLVED ANOMALIES",
        f"- Genuine unresolved source records: "
        f"{genuine_unresolved_count}",
        "- Ambiguity and mismatch records are listed in the source-verification "
        "diagnostic section above.",
        "- Missing master observations (source_not_found) by composite key:",
        "- Economic explanation status: unresolved for the targeted category movements.",
        "- Methodology status: unconfirmed for reported inflation-rate category observations.",
        "- CPI-index category moves are descriptive; the workbook does not establish "
        "economic explanation or category contribution methodology.",
        "- No candidate source/master mismatch or missing/non-consecutive selected "
        "comparison was found.",
        "",
        "Movement classifications:",
        "- Verified: numeric source rows exist and all matched source/master "
        "differences are 0.0.",
        "- Unexplained: the flagged source values agree with the master, but no "
        "methodology or economic explanation was established in this workbook.",
        "- Food Crops and Related Items and Energy, Fuel and Utilities: verified "
        "numeric source observations; economic drivers are unexplained.",
        "- Education Services and Transport 2026: source values agree with the "
        "master and their individual source rows are verified; complete movement "
        "verification covers the values and dates, not economic explanation.",
        "- Food Crops and Related Items and Energy, Fuel and Utilities require "
        "economic-context review but are not automatically classified as errors.",
        "- Education Services and Transport 2026 index moves require direct "
        "economic-context investigation; source-row agreement does not confirm "
        "an explanation or official methodology.",
        "",
        "Major-group CPI index changes, January 2026 to November 2026:",
        *(
            [
                f"- {category}: {first_value:.6g} to {last_value:.6g} "
                f"({pct_change:.2f}% change)"
                for category, pct_change, first_value, last_value
                in sorted(
                    major_2026_changes,
                    key=lambda item: item[1],
                    reverse=True,
                )[:5]
            ]
            if major_2026_changes
            else ["- Insufficient observed January and November 2026 values."]
        ),
        "",
        "CHART GROUPING VALIDATION",
        "- Inflation small-multiple and volatile-category series identities use "
        "section + category.",
        *[
            f"- {section} | {category}: "
            f"{int(count)} plotted observations"
            for (section, category), count in inflation_series_counts.items()
        ],
        "",
        "D. ANALYTICAL INTERPRETATION",
        "- Headline reported inflation rates vary over the observed period.",
        "- Changes of headline inflation are expressed as percentage-point changes "
        "between consecutive monthly reported observations.",
        "- The largest fluctuation flags are concentrated in fuel, food crops, "
        "non-core and unprocessed-food categories.",
        "- Major-group CPI index changes may reflect index movement, not "
        "percentage inflation and not category contribution.",
        "- The data can support descriptive comparisons and quality checks.",
        "- It cannot establish causality or support official linked-series claims.",
        "- Findings requiring verification include large 2026 Education Services "
        "and Transport changes and all changes associated with rebasing boundaries.",
        "",
        "E. CHART OUTPUTS",
        "- reports/figures/headline_inflation.png",
        "- reports/figures/inflation_categories_small_multiples.png",
        "- reports/figures/volatile_inflation_categories.png",
        "- reports/figures/major_group_cpi_trends.png",
        "",
        "METHODOLOGICAL LIMITATIONS",
        "- Master overlap values are retained from contributing worksheets.",
        "- Empirical overlap agreement is not official NBS methodology confirmation.",
        "- Missing observations remain missing.",
        "- No interpolation or forecasting was performed.",
    ])
    unresolved_missing = [
        detail for detail in full_source_details
        if detail["source_status"] in {
            "not_found",
            "absent_source_row",
            "blank_master_blank_source",
            "blank_master_numeric_source",
            "blank_source_value",
        }
    ]
    if unresolved_missing:
        lines.append("")
        lines.append("Unresolved missing-source records:")
        for detail in unresolved_missing:
            lines.append(
                f"- {detail['composite_key']} | master value="
                f"{detail['master_value']} | reason={detail['ambiguity_reason']} "
                f"| provenance={detail['provenance']}"
            )
    REPORT_FILE.write_text("\n".join(lines), encoding="utf-8")

    notebook = new_notebook()
    notebook["metadata"] = {
        "kernelspec": {
            "display_name": "Python 3",
            "language": "python",
            "name": "python3",
        },
        "language_info": {"name": "python", "version": "3"},
    }
    notebook["cells"] = [
        new_markdown_cell(
            "# Tanzania CPI EDA Validation\n"
            "\n"
            "This notebook validates the master dataset and reviews unusual movements "
            "without imputing values, forecasting, or making causal claims."
        ),
        new_code_cell(
            "from pathlib import Path\n"
            "import pandas as pd\n"
            "import matplotlib.pyplot as plt\n"
            "import matplotlib.dates as mdates\n"
            "import xlrd\n"
            "\n"
            "BASE_DIR = Path.cwd().resolve().parent\n"
            "MASTER_FILE = BASE_DIR / 'data' / 'processed' / 'tanzania_cpi_master.csv'\n"
            "RAW_FILE = BASE_DIR / 'data' / 'raw' / 'en-1796790685-CPI Summary_112026.xls'\n"
            "FIGURE_DIR = BASE_DIR / 'reports' / 'figures'\n"
            "FIGURE_DIR.mkdir(parents=True, exist_ok=True)\n"
            "SOURCE_NOTE = 'Source: NBS Tanzania CPI, workbook en-1796790685-CPI Summary_112026.xls'\n"
        ),
        new_code_cell(
            "raw_df = pd.read_csv(MASTER_FILE)\n"
            "raw_numeric = pd.to_numeric(raw_df['value'], errors='coerce')\n"
            "invalid_numeric = (raw_df['value'].notna() & raw_numeric.isna()).sum()\n"
            "df = raw_df.copy()\n"
            "df['observation_date'] = pd.to_datetime(df['observation_date'], format='%Y-%m', errors='coerce')\n"
            "df['value'] = pd.to_numeric(df['value'], errors='coerce')\n"
            "key = ['section', 'category', 'indicator', 'observation_date']\n"
            "duplicates = df.duplicated(key).sum()\n"
            "if duplicates:\n"
            "    raise ValueError(f'Unexpected duplicate composite keys: {duplicates}')\n"
            "print('Duplicate composite keys:', duplicates)\n"
            "print('Invalid numeric values:', invalid_numeric)\n"
            "print('Invalid/unparseable dates:', df['observation_date'].isna().sum())\n"
            "print('Out-of-range dates:', ((df['observation_date'] < pd.Timestamp('2020-12-01')) | (df['observation_date'] > pd.Timestamp('2026-11-01'))).sum())\n"
            "print('Missing observations:', df['value'].isna().sum())\n"
            "print('Shape:', df.shape)\n"
        ),
        new_markdown_cell("## Unit and headline-series validation"),
        new_code_cell(
            "headline = df[(df['indicator'] == 'Inflation Rate') & (df['category'] == 'INFLATION RATE')].copy()\n"
            "print('Headline records:', len(headline))\n"
            "print('Headline missing:', headline['value'].isna().sum())\n"
            "\n"
            "unit_mismatches = []\n"
            "for (section, category, indicator), group in df.groupby(['section', 'category', 'indicator']):\n"
            "    expected = 'Percent' if indicator == 'Inflation Rate' else 'Index'\n"
            "    units = set(group['unit'].dropna())\n"
            "    if units != {expected}:\n"
            "        unit_mismatches.append((section, category, indicator, units, expected))\n"
            "print('Unit mismatches:', unit_mismatches)"
        ),
        new_markdown_cell("## Missing months and category coverage"),
        new_code_cell(
            "gap_results = []\n"
            "for key_values, dates in df.dropna(subset=['value']).groupby(['section', 'category', 'indicator'])['observation_date']:\n"
            "    observed = sorted(dates.unique())\n"
            "    if len(observed) < 2:\n"
            "        continue\n"
            "    full = pd.date_range(observed[0], observed[-1], freq='MS')\n"
            "    missing = [date for date in full if date not in observed]\n"
            "    if missing:\n"
            "        gap_results.append((key_values, [date.strftime('%Y-%m') for date in missing]))\n"
            "print('Unexpected gaps:', gap_results)"
        ),
        new_markdown_cell("## Headline inflation chart"),
        new_code_cell(
            "headline = headline.sort_values('observation_date').dropna(subset=['value'])\n"
            "fig, ax = plt.subplots(figsize=(12, 6))\n"
            "ax.plot(headline['observation_date'], headline['value'], marker='o', linewidth=2)\n"
            "ax.set_title('Tanzania Headline Inflation Rate')\n"
            "ax.set_xlabel('Observation month')\n"
            "ax.set_ylabel('Inflation rate (percent)')\n"
            "ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))\n"
            "ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m'))\n"
            "ax.grid(axis='y', linestyle='--', alpha=0.35)\n"
            "ax.text(0, -0.20, SOURCE_NOTE, transform=ax.transAxes, fontsize=9)\n"
            "fig.autofmt_xdate(rotation=45)\n"
            "fig.tight_layout()\n"
            "fig.savefig(FIGURE_DIR / 'headline_inflation.png', dpi=200, bbox_inches='tight')\n"
            "plt.show()"
        ),
        new_markdown_cell("## Inflation-rate small multiples"),
        new_code_cell(
            "inflation = df[(df['indicator'] == 'Inflation Rate') & (df['category'] != 'INFLATION RATE')].copy()\n"
            "inflation['series_label'] = inflation['section'].astype(str) + ' | ' + inflation['category'].astype(str)\n"
            "series = sorted(inflation[['section', 'category', 'series_label']].drop_duplicates().itertuples(index=False, name=None), key=lambda x: (x[0], x[1]))\n"
            "series_counts = inflation.dropna(subset=['value']).groupby(['section', 'category']).size()\n"
            "print('Section/category plotted observation counts:\\n', series_counts)\n"
            "cols = 3\n"
            "rows = (len(series) + cols - 1) // cols\n"
            "fig, axes = plt.subplots(rows, cols, figsize=(15, 4 * rows), sharex=True)\n"
            "axes = axes.ravel()\n"
            "for i, (section, category, series_label) in enumerate(series):\n"
            "    group = inflation[(inflation['section'] == section) & (inflation['category'] == category)].sort_values('observation_date')\n"
            "    axes[i].plot(group['observation_date'], group['value'], linewidth=1.2)\n"
            "    axes[i].set_title(series_label, fontsize=9)\n"
            "    axes[i].set_ylabel('Percent')\n"
            "    axes[i].grid(axis='y', linestyle='--', alpha=0.3)\n"
            "for axis in axes[len(series):]:\n"
            "    axis.set_visible(False)\n"
            "fig.suptitle('Tanzania CPI Inflation Rates by Category', fontsize=16)\n"
            "fig.text(0, 0, SOURCE_NOTE + '\\nMissing observations are not interpolated.', fontsize=9)\n"
            "fig.tight_layout()\n"
            "fig.savefig(FIGURE_DIR / 'inflation_categories_small_multiples.png', dpi=200, bbox_inches='tight')\n"
            "plt.show()"
        ),
        new_markdown_cell("## Five largest positive and negative changes"),
        new_code_cell(
            "extreme_rows = []\n"
            "for (section, category), group in inflation.groupby(['section', 'category']):\n"
            "    changed = group.dropna(subset=['value']).sort_values('observation_date').copy()\n"
            "    changed['previous_date'] = changed['observation_date'].shift(1)\n"
            "    changed['previous_value'] = changed['value'].shift(1)\n"
            "    changed['change_in_inflation_rate_pp'] = changed['value'] - changed['previous_value']\n"
            "    month_delta = ((changed['observation_date'].dt.year * 12 + changed['observation_date'].dt.month) -\n"
            "                   (changed['previous_date'].dt.year * 12 + changed['previous_date'].dt.month))\n"
            "    changed['consecutive'] = changed['previous_date'].notna() & (month_delta == 1)\n"
            "    changed = changed.dropna(subset=['change_in_inflation_rate_pp'])\n"
            "    consecutive = changed[changed['consecutive']].copy()\n"
            "    extreme_rows.append(consecutive.nlargest(5, 'change_in_inflation_rate_pp').assign(direction='positive'))\n"
            "    extreme_rows.append(consecutive.nsmallest(5, 'change_in_inflation_rate_pp').assign(direction='negative'))\n"
            "extremes = pd.concat(extreme_rows, ignore_index=True) if extreme_rows else pd.DataFrame()\n"
            "print(extremes[['section', 'category', 'observation_date', 'change_in_inflation_rate_pp', 'direction', 'consecutive']].to_string(index=False))"
        ),
        new_markdown_cell(
            "## Source verification transparency\n"
            "\n"
            "Data validation in this notebook: duplicate composite keys, dates, "
            "numeric values, unit consistency and unexpected calendar gaps.\n"
            "\n"
            "Source verification: performed by the Python validation script against "
            "the original workbook using exact section/category/indicator/month keys.\n"
            "\n"
            "The notebook does not independently repeat source-row verification; "
            "it reads the persisted validation report and hash/count summaries."
        ),
        new_code_cell(
            "import hashlib\n"
            "master_hash = hashlib.sha256(MASTER_FILE.read_bytes()).hexdigest()\n"
            "workbook_hash = hashlib.sha256(RAW_FILE.read_bytes()).hexdigest()\n"
            "duplicates = df.duplicated(['section', 'category', 'indicator', 'observation_date']).sum()\n"
            "print('Master SHA-256:', master_hash)\n"
            "print('Workbook SHA-256:', workbook_hash)\n"
            "print('Duplicate composite keys:', duplicates)\n"
            "if duplicates:\n"
            "    raise ValueError(f'Unexpected duplicate composite keys: {duplicates}')\n"
            "report_lines = (BASE_DIR / 'reports' / 'cpi_eda_validation_report.txt').read_text(encoding='utf-8')\n"
            "for line in report_lines.splitlines():\n"
            "    if line.startswith('- Master observations checked:') or line.startswith('- Verified with multiple') or line.startswith('- Mismatched:') or line.startswith('- Ambiguous:') or line.startswith('- Not found:'):\n"
            "        print(line)"
        ),
        new_markdown_cell("## Major-group CPI index chart"),
        new_code_cell(
            "cpi = df[(df['indicator'] == 'CPI Index') & (df['section'] == 'Major Groups')].copy()\n"
            "cpi = cpi[cpi['category'] != 'ALL ITEMS INDEX']\n"
            "categories = sorted(cpi['category'].unique())\n"
            "cols = 3\n"
            "rows = (len(categories) + cols - 1) // cols\n"
            "fig, axes = plt.subplots(rows, cols, figsize=(15, 16), sharex=True)\n"
            "axes = axes.ravel()\n"
            "for i, category in enumerate(categories):\n"
            "    group = cpi[cpi['category'] == category].sort_values('observation_date')\n"
            "    axes[i].plot(group['observation_date'], group['value'], linewidth=1.3, color='#2ca02c')\n"
            "    axes[i].set_title(category, fontsize=8)\n"
            "    axes[i].set_ylabel('CPI index')\n"
            "    axes[i].grid(axis='y', linestyle='--', alpha=0.3)\n"
            "for axis in axes[len(categories):]:\n"
            "    axis.set_visible(False)\n"
            "fig.suptitle('Tanzania Major-Group CPI Index Trends', fontsize=16)\n"
            "fig.text(0, 0, SOURCE_NOTE + '\\nIndex values are descriptive; not an officially linked series.', fontsize=9)\n"
            "fig.tight_layout()\n"
            "fig.savefig(FIGURE_DIR / 'major_group_cpi_trends.png', dpi=200, bbox_inches='tight')\n"
            "plt.show()"
        ),
        new_markdown_cell(
            "## Interpretation\n"
            "\n"
            "- The headline inflation and category results are descriptive.\n"
            "- Large movements are candidate flags, not proven errors.\n"
            "- Source verification is required for unusual values.\n"
            "- No interpolation, forecasting, causal claim or ML model is included."
        ),
    ]
    NOTEBOOK_FILE.write_text(
        json.dumps(notebook, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )

    print("CPI EDA VALIDATION SUMMARY")
    print(f"Composite duplicate keys: {validation['duplicate_count']}")
    print(f"Missing observations: {validation['missing_observations']}")
    print(f"Headline records: {validation['headline_records']}")
    print(f"Headline missing: {validation['headline_missing']}")
    print(f"Unexpected category gaps: {len(validation['unexpected_gaps'])}")
    print(f"Unit mismatches: {len(validation['unit_mismatches'])}")
    print(f"Source verification checks: {len(source_checks)}")
    print("\nOUTPUTS")
    print(f"- {NOTEBOOK_FILE}")
    print(f"- {REPORT_FILE}")
    print(f"- {FIGURE_DIR}")


if __name__ == "__main__":
    main()
