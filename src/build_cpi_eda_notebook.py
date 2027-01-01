import json
from pathlib import Path

import nbformat
import pandas as pd
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook


BASE_DIR = Path(__file__).resolve().parent.parent
MASTER_FILE = BASE_DIR / "data" / "processed" / "tanzania_cpi_master.csv"
NOTEBOOK_FILE = BASE_DIR / "notebooks" / "01_tanzania_cpi_eda.ipynb"
SUMMARY_FILE = BASE_DIR / "reports" / "cpi_eda_summary.txt"
FIGURE_DIR = BASE_DIR / "reports" / "figures"


def main() -> None:
    if not MASTER_FILE.exists():
        raise FileNotFoundError(f"Master dataset not found: {MASTER_FILE}")

    NOTEBOOK_FILE.parent.mkdir(parents=True, exist_ok=True)
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(MASTER_FILE)
    df["observation_date"] = pd.to_datetime(
        df["observation_date"], format="%Y-%m", errors="coerce"
    )
    df["value"] = pd.to_numeric(df["value"], errors="coerce")

    cpi = df[df["indicator"] == "CPI Index"].copy()
    inflation = df[df["indicator"] == "Inflation Rate"].copy()

    missing_count = int(df["value"].isna().sum())
    date_min = df["observation_date"].min()
    date_max = df["observation_date"].max()

    headline = inflation[inflation["category"] == "INFLATION RATE"].copy()
    headline = headline.sort_values("observation_date")
    headline["month_to_month_pp"] = headline["value"].diff()

    if headline["value"].notna().sum():
        headline_observed = headline.dropna(subset=["value"])
        highest = headline_observed.loc[
            headline_observed["value"].idxmax()
        ]
        lowest = headline_observed.loc[
            headline_observed["value"].idxmin()
        ]
        headline_mean = headline_observed["value"].mean()
        headline_median = headline_observed["value"].median()
    else:
        highest = lowest = None
        headline_mean = headline_median = None

    category_counts = (
        cpi.dropna(subset=["value"])
        .groupby("category")["observation_date"]
        .nunique()
        .sort_values(ascending=False)
    )

    cpi_major = cpi[
        cpi["section"] == "Major Groups"
    ].copy()
    available_categories = sorted(
        inflation["category"].dropna().unique().tolist()
    )

    unusual_lines = []
    for category, category_data in inflation.groupby("category"):
        observed = category_data.dropna(subset=["value"]).sort_values(
            "observation_date"
        )
        if len(observed) < 2:
            continue
        changes = observed["value"].diff().dropna()
        if not changes.empty:
            max_change = changes.max()
            min_change = changes.min()
            if abs(max_change) >= 2.0:
                month = observed.loc[
                    observed["value"].diff().idxmax(),
                    "observation_date",
                ]
                unusual_lines.append(
                    f"- {category}: largest positive month-to-month change "
                    f"{max_change:.2f} percentage points in "
                    f"{month.strftime('%Y-%m')}."
                )
            if abs(min_change) >= 2.0:
                month = observed.loc[
                    observed["value"].diff().idxmin(),
                    "observation_date",
                ]
                unusual_lines.append(
                    f"- {category}: largest negative month-to-month change "
                    f"{min_change:.2f} percentage points in "
                    f"{month.strftime('%Y-%m')}."
                )

    weights = df.drop_duplicates(
        subset=["section", "category", "weight"]
    )[["section", "category", "weight"]].dropna(subset=["weight"])
    distinct_weight_pairs = weights[
        weights["weight"].notna()
    ].drop_duplicates(subset=["section", "category"])

    summary_lines = [
        "Tanzania CPI Master Dataset - Exploratory Data Analysis",
        "",
        "Scope and limitations:",
        "- Descriptive analysis only; no causal claims or forecasts.",
        "- The data is a provisional master assembled across workbook sheets.",
        "- Boundary agreement does not establish official NBS series linkage.",
        "- Missing observations are retained as missing and were not interpolated.",
        "- A short or rebasing-sensitive historical period limits trend interpretation.",
        "",
        "Dataset inspection:",
        f"- Rows: {len(df)}",
        f"- Date coverage: {date_min.strftime('%Y-%m')} to {date_max.strftime('%Y-%m')}",
        f"- Missing values: {missing_count}",
        f"- CPI Index records: {len(cpi)}",
        f"- Inflation Rate records: {len(inflation)}",
        f"- Unique CPI categories: {cpi['category'].nunique()}",
        f"- Unique inflation categories: {inflation['category'].nunique()}",
        "",
        "Headline inflation:",
    ]

    if headline_observed is not None:
        summary_lines.extend([
            f"- Observed headline months: {len(headline_observed)}",
            f"- Minimum: {headline_observed['value'].min():.2f}% "
            f"in {lowest['observation_date'].strftime('%Y-%m')}",
            f"- Maximum: {headline_observed['value'].max():.2f}% "
            f"in {highest['observation_date'].strftime('%Y-%m')}",
            f"- Mean: {headline_mean:.2f}%",
            f"- Median: {headline_median:.2f}%",
        ])

    summary_lines.extend([
        "",
        "Category coverage:",
        "- CPI categories with the highest observed-month counts:",
    ])
    for category, count in category_counts.head(10).items():
        summary_lines.append(f"  - {category}: {count} observed months")

    summary_lines.extend([
        "",
        "Unusual inflation movements (absolute month-to-month change >= 2 pp):",
        *(
            unusual_lines
            if unusual_lines
            else ["- None identified by the 2 percentage-point screening threshold."]
        ),
        "",
        "Weight assessment:",
        f"- Category/section weight records available: {len(distinct_weight_pairs)}",
        "- Weights should not be used to calculate category contributions "
        "without official basket and methodology documentation.",
        "- Similarly named categories in different sections should not be "
        "assumed to share the same treatment.",
        "- The workbook title reports a 2017/18 weight reference period and "
        "2020 price update, but no official cross-period linking bridge "
        "is provided.",
        "",
        "Potential data-quality issues:",
        "- December 2020 may contain missing inflation observations.",
        "- December 2026 is outside the master date window.",
        "- Category names repeated across sections are retained separately.",
        "- Boundary agreement does not prove methodological comparability.",
        "",
        "Source: National Bureau of Statistics of Tanzania; ",
        "source workbook en-1796790685-CPI Summary_112026.xls.",
    ])

    SUMMARY_FILE.write_text("\n".join(summary_lines), encoding="utf-8")

    notebook = new_notebook()
    notebook["metadata"] = {
        "kernelspec": {
            "display_name": "Python 3",
            "language": "python",
            "name": "python3",
        },
        "language_info": {
            "name": "python",
            "version": "3",
        },
    }

    cells = [
        new_markdown_cell(
            "# Tanzania CPI Exploratory Data Analysis\n"
            "\n"
            "This notebook performs descriptive analysis only. "
            "Missing observations remain missing, and no forecasting or imputation "
            "is performed."
        ),
        new_code_cell(
            "from pathlib import Path\n"
            "import pandas as pd\n"
            "import matplotlib.pyplot as plt\n"
            "import matplotlib.dates as mdates\n"
            "\n"
            "BASE_DIR = Path.cwd().resolve().parent\n"
            "MASTER_FILE = BASE_DIR / 'data' / 'processed' / 'tanzania_cpi_master.csv'\n"
            "FIGURE_DIR = BASE_DIR / 'reports' / 'figures'\n"
            "FIGURE_DIR.mkdir(parents=True, exist_ok=True)\n"
            "SOURCE_NOTE = 'Source: NBS Tanzania; en-1796790685-CPI Summary_112026.xls'\n"
        ),
        new_code_cell(
            "df = pd.read_csv(MASTER_FILE)\n"
            "df['observation_date'] = pd.to_datetime("
            "df['observation_date'], format='%Y-%m', errors='coerce')\n"
            "df['value'] = pd.to_numeric(df['value'], errors='coerce')\n"
            "cpi = df[df['indicator'] == 'CPI Index'].copy()\n"
            "inflation = df[df['indicator'] == 'Inflation Rate'].copy()\n"
            "print('Shape:', df.shape)\n"
            "print('Date coverage:', df['observation_date'].min(), "
            "'to', df['observation_date'].max())\n"
            "print('Missing observations:', df['value'].isna().sum())\n"
            "print('CPI Index / Inflation Rate rows:', "
            "len(cpi), '/', len(inflation))"
        ),
        new_markdown_cell(
            "## Missing observations and category coverage"
        ),
        new_code_cell(
            "missing_by_indicator = df.groupby('indicator')['value'].apply("
            "lambda s: s.isna().sum())\n"
            "print('Missing values by indicator:\\n', missing_by_indicator)\n"
            "coverage = cpi.dropna(subset=['value']).groupby('category')['observation_date'].nunique().sort_values()\n"
            "print('CPI category coverage (observed month count):\\n', coverage)"
        ),
        new_markdown_cell(
            "## Headline inflation"
        ),
        new_code_cell(
            "headline = inflation[inflation['category'] == 'INFLATION RATE'].copy()\n"
            "headline = headline.sort_values('observation_date')\n"
            "observed_headline = headline.dropna(subset=['value'])\n"
            "print(observed_headline[['observation_date', 'value']].to_string(index=False))\n"
            "\n"
            "fig, ax = plt.subplots(figsize=(11, 6))\n"
            "ax.plot(observed_headline['observation_date'], observed_headline['value'], marker='o', color='#1f77b4')\n"
            "ax.set_title('Tanzania Headline Inflation Rate')\n"
            "ax.set_xlabel('Observation month')\n"
            "ax.set_ylabel('Inflation rate (percent)')\n"
            "ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))\n"
            "ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m'))\n"
            "ax.grid(axis='y', linestyle='--', alpha=0.35)\n"
            "fig.autofmt_xdate(rotation=45)\n"
            "ax.text(0, -0.22, SOURCE_NOTE, transform=ax.transAxes, fontsize=9)\n"
            "fig.tight_layout()\n"
            "fig.savefig(FIGURE_DIR / 'headline_inflation.png', dpi=200, bbox_inches='tight')\n"
            "plt.show()"
        ),
        new_markdown_cell(
            "## Inflation rates for available categories"
        ),
        new_code_cell(
            "plot_inflation = inflation[inflation['category'] != 'INFLATION RATE'].copy()\n"
            "pivot_inflation = plot_inflation.pivot_table(index='observation_date', columns='category', values='value', aggfunc='first')\n"
            "\n"
            "fig, ax = plt.subplots(figsize=(12, 8))\n"
            "for category in pivot_inflation.columns:\n"
            "    ax.plot(pivot_inflation.index, pivot_inflation[category], linewidth=1.2, label=category)\n"
            "ax.set_title('Tanzania CPI Inflation Rates by Category')\n"
            "ax.set_xlabel('Observation month')\n"
            "ax.set_ylabel('Inflation rate (percent)')\n"
            "ax.legend(loc='upper left', bbox_to_anchor=(1.02, 1), fontsize=8)\n"
            "ax.grid(axis='y', linestyle='--', alpha=0.35)\n"
            "fig.autofmt_xdate(rotation=45)\n"
            "ax.text(0, -0.15, SOURCE_NOTE, transform=ax.transAxes, fontsize=9)\n"
            "fig.tight_layout()\n"
            "fig.savefig(FIGURE_DIR / 'inflation_categories.png', dpi=200, bbox_inches='tight')\n"
            "plt.show()"
        ),
        new_markdown_cell(
            "## Category-level inflation pattern comparison"
        ),
        new_code_cell(
            "inflation_change = plot_inflation.sort_values(['category', 'observation_date']).copy()\n"
            "inflation_change['month_change_pp'] = inflation_change.groupby('category')['value'].diff()\n"
            "change_summary = inflation_change.groupby('category')['month_change_pp'].agg(['mean', 'median', 'min', 'max']).sort_values('mean', ascending=False)\n"
            "print(change_summary)"
        ),
        new_markdown_cell(
            "## CPI index trends for major groups"
        ),
        new_code_cell(
            "major = cpi[cpi['section'] == 'Major Groups'].copy()\n"
            "major = major[major['category'] != 'ALL ITEMS INDEX']\n"
            "major_pivot = major.pivot_table(index='observation_date', columns='category', values='value', aggfunc='first')\n"
            "\n"
            "fig, ax = plt.subplots(figsize=(13, 9))\n"
            "for category in major_pivot.columns:\n"
            "    ax.plot(major_pivot.index, major_pivot[category], linewidth=1.2, label=category)\n"
            "ax.set_title('Tanzania CPI Major-Group Index Trends')\n"
            "ax.set_xlabel('Observation month')\n"
            "ax.set_ylabel('CPI index')\n"
            "ax.legend(loc='upper left', bbox_to_anchor=(1.02, 1), fontsize=8)\n"
            "ax.grid(axis='y', linestyle='--', alpha=0.35)\n"
            "fig.autofmt_xdate(rotation=45)\n"
            "ax.text(0, -0.15, SOURCE_NOTE, transform=ax.transAxes, fontsize=9)\n"
            "fig.tight_layout()\n"
            "fig.savefig(FIGURE_DIR / 'major_group_cpi_trends.png', dpi=200, bbox_inches='tight')\n"
            "plt.show()"
        ),
        new_markdown_cell(
            "## Weights and limitations\n"
            "\n"
            "The repeated weight values describe the workbook's reported basket weights. "
            "They do not by themselves justify category contribution calculations or "
            "cross-period index linking. Formal contributions require the NBS "
            "aggregation methodology and confirmed base/weight revisions."
        ),
        new_code_cell(
            "weight_summary = df.dropna(subset=['weight']).drop_duplicates(['section', 'category', 'weight'])[['section', 'category', 'weight']].sort_values(['section', 'category'])\n"
            "print(weight_summary.to_string(index=False))"
        ),
        new_markdown_cell(
            "## Unusual movements and data-quality review\n"
            "\n"
            "The following screen identifies absolute month-to-month inflation movements "
            "of at least 2 percentage points. These are descriptive candidate flags, "
            "not evidence of errors or causal explanations."
        ),
        new_code_cell(
            "screen = inflation.sort_values(['category', 'observation_date']).copy()\n"
            "screen['month_change_pp'] = screen.groupby('category')['value'].diff()\n"
            "print(screen.loc[screen['month_change_pp'].abs() >= 2.0, "
            "['category', 'observation_date', 'value', 'month_change_pp']].to_string(index=False))"
        ),
        new_markdown_cell(
            "## Conclusions\n"
            "\n"
            "- Findings are descriptive.\n"
            "- No interpolation or missing-value filling was used.\n"
            "- No forecasting or machine-learning model was built.\n"
            "- Cross-period interpretation remains provisional until NBS rebasing/link "
            "documentation is confirmed."
        ),
    ]

    notebook["cells"] = cells
    NOTEBOOK_FILE.write_text(
        json.dumps(notebook, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )

    print("EDA NOTEBOOK CREATED")
    print(f"- {NOTEBOOK_FILE}")
    print(f"- {SUMMARY_FILE}")
    print(f"- Figure directory: {FIGURE_DIR}")
    print(f"Rows: {len(df)}")
    print(f"CPI Index records: {len(cpi)}")
    print(f"Inflation Rate records: {len(inflation)}")
    print(f"Missing observations: {missing_count}")
    print(f"Date coverage: {date_min.strftime('%Y-%m')} to {date_max.strftime('%Y-%m')}")


if __name__ == "__main__":
    main()
