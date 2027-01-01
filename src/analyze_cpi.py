from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd


BASE_DIR = Path(__file__).resolve().parent.parent
CSV_FILE = BASE_DIR / "data" / "processed" / "tanzania_cpi.csv"
REPORT_DIR = BASE_DIR / "reports"
EDA_REPORT = REPORT_DIR / "cpi_eda_summary.txt"
QUALITY_REPORT = REPORT_DIR / "cpi_data_quality.txt"
HEADLINE_CHART = REPORT_DIR / "cpi_headline_inflation.png"
CATEGORY_CHART = REPORT_DIR / "cpi_category_comparison.png"

SOURCE_NOTE = "Source: NBS Tanzania CPI, workbook 2026_REBASED SERIES"
SELECTED_GROUPS = [
    "Core Index",
    "Non Core Index",
    "Unprocessed Food Index",
    "Energy, Fuel and Utilities Index",
    "Services Index",
    "Goods Index",
]


def format_number(value: float, decimals: int = 2) -> str:
    return f"{value:.{decimals}f}"


def analyze_headline(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    headline = df[
        (df["indicator"] == "Inflation Rate")
        & (df["category"] == "INFLATION RATE")
    ].copy()
    headline["observation_date"] = pd.to_datetime(
        headline["observation_date"], format="%Y-%m"
    )
    headline["value"] = pd.to_numeric(headline["value"], errors="coerce")
    headline = headline.sort_values("observation_date")
    observed = headline.dropna(subset=["value"]).copy()
    observed["change_pp"] = observed["value"].diff()

    lines = [
        "A. HEADLINE INFLATION",
        "Definition: NBS INFLATION RATE record in the Major Groups section.",
        "",
        "Monthly observations:",
    ]
    for _, row in observed.iterrows():
        change = row["change_pp"]
        change_text = "N/A (first observed month)" if pd.isna(change) else (
            f"{format_number(change)} percentage points"
        )
        lines.append(
            f"- {row['observation_date'].strftime('%Y-%m')}: "
            f"{format_number(row['value'])}% (month-to-month change: {change_text})"
        )

    lines.extend([
        "",
        f"Observed monthly count: {len(observed)}",
        f"Missing headline months: {headline['value'].isna().sum()}",
        f"Minimum: {format_number(observed['value'].min())}% "
        f"in {observed.loc[observed['value'].idxmin(), 'observation_date'].strftime('%Y-%m')}",
        f"Maximum: {format_number(observed['value'].max())}% "
        f"in {observed.loc[observed['value'].idxmax(), 'observation_date'].strftime('%Y-%m')}",
        f"Mean: {format_number(observed['value'].mean())}%",
        f"Median: {format_number(observed['value'].median())}%",
        "",
        "Month-to-month changes in percentage points:",
    ])
    for _, row in observed.iloc[1:].iterrows():
        lines.append(
            f"- {row['observation_date'].strftime('%Y-%m')}: "
            f"{format_number(row['change_pp'])} pp"
        )

    return observed, lines


def analyze_categories(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str], pd.DataFrame]:
    cpi = df[df["indicator"] == "CPI Index"].copy()
    cpi["observation_date"] = pd.to_datetime(
        cpi["observation_date"], format="%Y-%m"
    )
    cpi["value"] = pd.to_numeric(cpi["value"], errors="coerce")

    dec_2025 = cpi[cpi["observation_date"] == pd.Timestamp("2025-12-01")][
        ["section", "category", "value"]
    ].rename(columns={"value": "dec_2025"})
    nov_2026 = cpi[cpi["observation_date"] == pd.Timestamp("2026-11-01")][
        ["section", "category", "value"]
    ].rename(columns={"value": "nov_2026"})

    comparison = dec_2025.merge(
        nov_2026,
        on=["section", "category"],
        how="inner",
        validate="one_to_one",
    )
    comparison["dec_2025"] = pd.to_numeric(comparison["dec_2025"], errors="coerce")
    comparison["nov_2026"] = pd.to_numeric(comparison["nov_2026"], errors="coerce")
    comparison = comparison.dropna(subset=["dec_2025", "nov_2026"])
    comparison["category_label"] = comparison["category"]
    duplicate_names = comparison["category"].duplicated(keep=False)
    comparison.loc[duplicate_names, "category_label"] = (
        comparison.loc[duplicate_names, "category"]
        + " ["
        + comparison.loc[duplicate_names, "section"]
        + "]"
    )
    comparison["pct_change"] = (
        (comparison["nov_2026"] - comparison["dec_2025"])
        / comparison["dec_2025"]
        * 100
    )
    comparison = comparison.sort_values("pct_change", ascending=False)

    lines = [
        "B. CPI CATEGORY COMPARISON",
        "Scope: CPI Index observations only; inflation-rate records are excluded.",
        "Comparison: November 2026 versus December 2025.",
        "",
        "Categories ranked by percentage change:",
    ]
    for rank, (_, row) in enumerate(comparison.iterrows(), start=1):
        lines.append(
            f"{rank}. {row['category_label']}: "
            f"{format_number(row['dec_2025'])} (2025-12) to "
            f"{format_number(row['nov_2026'])} (2026-11), "
            f"{format_number(row['pct_change'])}%"
        )

    selected = cpi[
        (cpi["category"].isin(SELECTED_GROUPS))
        & (cpi["observation_date"].isin([
            pd.Timestamp("2025-12-01"),
            pd.Timestamp("2026-11-01"),
        ]))
    ].pivot(index="category", columns="observation_date", values="value")

    lines.extend([
        "",
        "C. SELECTED GROUPS",
        "Comparison: November 2026 versus December 2025.",
    ])
    for name in SELECTED_GROUPS:
        if name not in selected.index:
            lines.append(f"- {name}: not present in the CPI Index records")
            continue
        dec_value = selected.loc[name].get(pd.Timestamp("2025-12-01"))
        nov_value = selected.loc[name].get(pd.Timestamp("2026-11-01"))
        if pd.isna(dec_value) or pd.isna(nov_value) or dec_value == 0:
            lines.append(
                f"- {name}: December 2025 or November 2026 value is missing"
            )
        else:
            pct_change = (nov_value - dec_value) / dec_value * 100
            lines.append(
                f"- {name}: {format_number(dec_value)} (2025-12) to "
                f"{format_number(nov_value)} (2026-11), "
                f"{format_number(pct_change)}%"
            )

    return comparison, lines, cpi


def create_headline_chart(observed: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(11, 6))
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
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    fig.autofmt_xdate(rotation=45)
    ax.text(
        0.0,
        -0.22,
        SOURCE_NOTE,
        transform=ax.transAxes,
        fontsize=9,
    )
    fig.tight_layout()
    fig.savefig(HEADLINE_CHART, dpi=200, bbox_inches="tight")
    plt.close(fig)


def create_category_chart(comparison: pd.DataFrame) -> None:
    chart_data = comparison.sort_values("pct_change", ascending=True)
    fig, ax = plt.subplots(figsize=(11, 12))
    colors = ["#2ca02c" if value >= 0 else "#d62728"
              for value in chart_data["pct_change"]]
    ax.barh(
        chart_data["category_label"],
        chart_data["pct_change"],
        color=colors,
    )
    ax.axvline(0, color="black", linewidth=0.8)
    ax.set_title(
        "CPI Category Index Change\nNovember 2026 versus December 2025"
    )
    ax.set_xlabel("Percentage change in index (percent)")
    ax.set_ylabel("CPI category")
    ax.grid(axis="x", linestyle="--", alpha=0.35)
    ax.text(
        0.0,
        -0.10,
        SOURCE_NOTE,
        transform=ax.transAxes,
        fontsize=9,
    )
    fig.tight_layout()
    fig.savefig(CATEGORY_CHART, dpi=200, bbox_inches="tight")
    plt.close(fig)


def analyze_quality(df: pd.DataFrame) -> list[str]:
    required_columns = [
        "source_institution",
        "source_file",
        "source_sheet",
        "section",
        "indicator",
        "category",
        "observation_date",
        "value",
        "unit",
    ]
    missing_required = [
        column for column in required_columns
        if column not in df.columns
    ]

    df = df.copy()
    df["observation_date"] = pd.to_datetime(
        df["observation_date"], format="%Y-%m", errors="coerce"
    )
    numeric_value = pd.to_numeric(df["value"], errors="coerce")

    duplicate_keys = [
        "source_sheet",
        "section",
        "indicator",
        "category",
        "observation_date",
    ]
    duplicate_count = int(df.duplicated(subset=duplicate_keys).sum())

    dates = df["observation_date"].dropna()
    invalid_dates = int(df["observation_date"].isna().sum())
    non_numeric = int(df["value"].notna().sum() - numeric_value.notna().sum())
    missing_values = int(df["value"].isna().sum())

    category_strings = df["category"].dropna().astype(str)
    whitespace_categories = int(category_strings.str.strip().ne(category_strings).sum())
    exact_categories = category_strings.nunique()
    stripped_categories = category_strings.str.strip().nunique()
    repeated_category_sections = (
        df[df["indicator"] == "CPI Index"]
        .drop_duplicates(subset=["section", "category"])
        .groupby("category", dropna=False)["section"]
        .nunique()
    )
    repeated_category_count = int(
        repeated_category_sections.gt(1).sum()
    )

    lines = [
        "CPI DATA QUALITY REPORT",
        "",
        f"CSV records: {len(df)}",
        f"Missing required metadata columns: "
        f"{missing_required if missing_required else 'None'}",
        f"Missing value observations: {missing_values}",
        f"Duplicate records by key: {duplicate_count}",
        f"Invalid dates: {invalid_dates}",
        f"Non-numeric nonblank values: {non_numeric}",
        f"Date coverage: {dates.min().strftime('%Y-%m')} to "
        f"{dates.max().strftime('%Y-%m')}",
        f"Distinct normalized month values: {dates.nunique()}",
        f"Distinct source institutions: {df['source_institution'].nunique(dropna=True)}",
        f"Distinct source files: {df['source_file'].nunique(dropna=True)}",
        f"Distinct source sheets: {df['source_sheet'].nunique(dropna=True)}",
        "",
        "Units:",
    ]
    for unit, count in df.groupby("unit", dropna=False).size().items():
        lines.append(f"- {unit}: {count} records")

    lines.append("")
    lines.append("Indicators:")
    for indicator, count in df.groupby("indicator", dropna=False).size().items():
        lines.append(f"- {indicator}: {count} records")

    lines.extend([
        "",
        "Category consistency:",
        f"- Exact unique category strings: {exact_categories}",
        f"- Unique category strings after trimming: {stripped_categories}",
        f"- Categories with leading or trailing whitespace: "
        f"{whitespace_categories}",
        f"- CPI category names appearing in more than one section: "
        f"{repeated_category_count}",
        "- December 2026 is present as a date column but 37 extracted "
        "observation records remain missing.",
        "- Blank cells were preserved; no imputation or zero substitution occurred.",
    ])
    return lines


def main() -> None:
    if not CSV_FILE.exists():
        raise FileNotFoundError(f"Processed CPI CSV not found: {CSV_FILE}")

    df = pd.read_csv(CSV_FILE)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    headline, headline_lines = analyze_headline(df)
    comparison, category_lines, cpi = analyze_categories(df)
    quality_lines = analyze_quality(df)

    create_headline_chart(headline)
    create_category_chart(comparison)

    summary_lines = [
        "CPI EXPLORATORY DATA ANALYSIS SUMMARY",
        "",
        "Scope and limitations:",
        "- This analysis covers only the 2026_REBASED SERIES worksheet.",
        "- The data spans December 2025 through December 2026.",
        "- December 2026 has no observed values in this workbook; it is excluded "
        "from descriptive statistics and charts.",
        "- There are 12 actual headline monthly observations.",
        "- Small-sample descriptive results should not be generalized or used "
        "for forecasting.",
        "- Descriptive differences do not establish causal relationships.",
        "",
        *headline_lines,
        "",
        *category_lines,
        "",
        "D. RESEARCH INTERPRETATION",
        "- The ranking describes observed CPI index changes only.",
        "- Percentage changes compare actual endpoint observations and do not "
        "represent causal effects.",
        "- Missing observations are retained as missing and are never plotted as zero.",
        "",
        "Limitations:",
        "- Only 12 actual headline observations are available.",
        "- The short period may reflect normal month-to-month volatility and "
        "does not support trend or forecast claims.",
        "- The workbook's December 2026 blanks cannot be assumed to mean a zero change.",
        "",
        SOURCE_NOTE,
    ]

    EDA_REPORT.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
    QUALITY_REPORT.write_text("\n".join(quality_lines) + "\n", encoding="utf-8")

    print("EDA SUMMARY")
    print("\n".join(headline_lines))
    print("\n" + "\n".join(category_lines))

    print("\nDATA QUALITY SUMMARY")
    print("\n".join(quality_lines))

    print("\nOUTPUTS")
    print(f"- {EDA_REPORT}")
    print(f"- {HEADLINE_CHART}")
    print(f"- {CATEGORY_CHART}")
    print(f"- {QUALITY_REPORT}")


if __name__ == "__main__":
    main()
