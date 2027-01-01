"""Tanzania Economic Intelligence dashboard.

    python -m streamlit run app/streamlit_app.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ui  # noqa: E402
from econ.analysis import granger_pvalue  # noqa: E402
from econ.data import DATA_DIR, monthly_series, read_table  # noqa: E402

DB = DATA_DIR / "processed" / "econ.db"
MODEL_NAMES = {"naive": "Naive (no change)", "drift": "Drift", "arima": "ARIMA",
               "sarima": "SARIMA", "var": "VAR", "xgboost": "XGBoost"}

st.set_page_config(page_title="Tanzania Economic Intelligence", page_icon="📶", layout="wide")
ui.setup()


@st.cache_data
def load(name: str, _modified: float) -> pd.DataFrame:
    return read_table(DB, name)


def label(indicator: str) -> str:
    return indicator.replace("_", " ").replace("tbill", "T-bill").capitalize()


if not DB.exists():
    st.error("No database yet. Run: python src/run_pipeline.py")
    st.stop()
stamp = DB.stat().st_mtime
try:
    obs, scores, forecasts, results, every = (load(n, stamp) for n in
        ("observations", "scores", "forecasts", "backtest", "all_forecasts"))
except pd.errors.DatabaseError:
    st.error("The database is from an older version. Run: python src/run_pipeline.py")
    st.stop()
names = sorted(obs["indicator"].unique())
monthly = [n for n in names if not n.startswith("cpi_")
           and not n.endswith(("_annual", "_annual_avg", "_annual_usd"))]


def latest(indicator: str):
    """(value, change on previous observation, date) or None."""
    if indicator not in names:
        return None
    s = monthly_series(obs, indicator).dropna()
    return s.iloc[-1], (s.iloc[-1] - s.iloc[-2] if len(s) > 1 else np.nan), s.index[-1]


def card(title: str, indicator: str, colour: str, unit: str = "%"):
    found = latest(indicator)
    if found is None:
        return title, "—", "No data yet", ui.GREY, ui.GREY
    value, change, date = found
    arrow = "↑" if change > 0 else "↓" if change < 0 else "→"
    note = f"{date:%b %Y}" if pd.isna(change) else f"{arrow} {change:+.2f} · {date:%b %Y}"
    text = f"{value:.2f}%" if unit == "%" else f"{value:,.2f}"
    return title, text, note, colour, ui.GREY


def monitor():
    ui.header("Tanzania Economic Intelligence",
              "Independent analysis of public NBS and Bank of Tanzania data. Not an official publication.")
    ui.cards([
        card("Inflation (CPI)", "inflation_headline", ui.TEAL),
        card("T-bill yield (91d)", "tbill_yield_91d", ui.GREEN),
        card("T-bill yield (364d)", "tbill_yield_364d", ui.BLUE),
        card("Interbank (7d)", "interbank_7d", ui.BLUE),
        card("USD/TZS", "usd_tzs", ui.GREEN, unit=""),
        card("GDP growth (y/y)", "gdp_growth_annual", ui.GREEN),
    ])
    left, right = st.columns([3, 2])
    with left.container(border=True):
        st.markdown("**Inflation trend (headline CPI, y/y)**")
        if "inflation_headline" in names:
            s = monthly_series(obs, "inflation_headline").dropna().iloc[-24:]
            figure = go.Figure(go.Scatter(x=s.index, y=s, mode="lines+markers", fill="tozeroy",
                                          line_color=ui.BLUE, fillcolor="rgba(11,99,229,.10)"))
            figure.update_yaxes(range=[s.min() - .4, s.max() + .3], ticksuffix="%")
            st.plotly_chart(ui.style(figure, 260), key="trend")
        else:
            st.info("No inflation data loaded.")
    with right.container(border=True):
        st.markdown("**T-bill yields by tenor**")
        bars = [(t, latest(f"tbill_yield_{t}d")) for t in (91, 182, 364)]
        bars = [(f"{t}-day", v[0], f"{v[2]:%b %y}") for t, v in bars if v]
        if bars:
            x, y, when = zip(*bars)
            figure = go.Figure(go.Bar(x=x, y=y, marker_color=[ui.BLUE, ui.TEAL, ui.GREEN][:len(x)],
                                      text=[f"{v:.2f}%<br>{d}" for v, d in zip(y, when)], textposition="outside"))
            figure.update_yaxes(range=[0, max(y) * 1.35], ticksuffix="%")
            st.plotly_chart(ui.style(figure, 260), key="tenor")
        else:
            st.info("No yield data loaded.")
    left, right = st.columns([3, 2])
    with left.container(border=True):
        st.markdown("**Latest observations**")
        items = []
        for name in ("inflation_headline", "tbill_yield_91d", "tbill_yield_182d", "tbill_yield_364d"):
            found = latest(name)
            if found:
                items.append((f"{label(name)}: {found[0]:.2f}% ({found[1]:+.2f} pts)", f"{found[2]:%b %Y}"))
        ui.rows(items)
        st.write("")
    with right.container(border=True):
        st.markdown("**Quick links**")
        for page in (EXPLORER, REPORTS, METHOD):
            st.page_link(page)


def forecast_page():
    ui.header("Forecast", "Compare methods and see how uncertain each one is.")
    one, two, three = st.columns(3)
    target = one.selectbox("Indicator", list(forecasts["target"].unique()), format_func=label)
    horizon = two.selectbox("Horizon", range(1, 7), index=5, format_func=lambda h: f"{h} month" + "s" * (h > 1))
    options = ["best"] + list(every[every["target"] == target]["model"].unique())
    model = three.selectbox("Model", options,
                            format_func=lambda m: "Best on past data" if m == "best" else MODEL_NAMES[m])
    source = forecasts if model == "best" else every[every["model"] == model]
    ahead = source[(source["target"] == target) & (source["horizon"] <= horizon)].sort_values("date")
    history = monthly_series(obs, target).dropna().iloc[-48:]

    with st.container(border=True):
        figure = go.Figure()
        figure.add_scatter(x=ahead["date"], y=ahead["high_80"], mode="lines", line_width=0, showlegend=False)
        figure.add_scatter(x=ahead["date"], y=ahead["low_80"], mode="lines", line_width=0, fill="tonexty",
                           fillcolor="rgba(11,99,229,.16)", name="80% error range")
        figure.add_scatter(x=history.index, y=history, name="Actual", mode="lines+markers", line_color=ui.RED)
        figure.add_scatter(x=ahead["date"], y=ahead["forecast"], name="Forecast",
                           line=dict(dash="dash", color=ui.NAVY))
        figure.update_yaxes(ticksuffix="%")
        st.plotly_chart(ui.style(figure, 360), key="forecast")

    table = scores[scores["target"] == target]
    picked = table[table["selected"].astype(bool)]
    reliable = picked[(picked["model"] != "naive") & (picked["holdout_vs_naive"] < 1) & (picked["dm_p_all"] < .05)]
    if reliable.empty:
        st.info("No model is reliably better than 'no change' for this series. "
                "Treat the forecast as a baseline, not a signal.", icon=":material/info:")
    st.dataframe(ahead.assign(Month=ahead["date"].dt.strftime("%b %Y"), Model=ahead["model"].map(MODEL_NAMES))[
        ["Month", "Model", "forecast", "low_80", "high_80"]].round(2), hide_index=True, width="stretch")
    with st.expander("How the methods performed on past data"):
        view = table[table["horizon"] == horizon].sort_values("selection_mae")
        st.dataframe(view.drop(columns=["target", "horizon"]).round(3), hide_index=True, width="stretch")
        st.caption("holdout_vs_naive below 1 beats 'no change' on the latest window.")
        past = results[(results["target"] == target) & (results["horizon"] == horizon)]
        shown = st.multiselect("Backtest paths", list(past["model"].unique()), default=["naive"],
                               format_func=MODEL_NAMES.get)
        figure = px.line(past[past["model"].isin(shown)], x="date", y="forecast", color="model")
        actual = past.drop_duplicates("date").sort_values("date")
        figure.add_scatter(x=actual["date"], y=actual["actual"], name="actual", line_color=ui.GREY)
        st.plotly_chart(ui.style(figure), key="backtest")


def relationships():
    ui.header("Relationships", "Do changes in one indicator tend to come before changes in another?")
    one, two, three = st.columns(3)
    x = one.selectbox("Leader (X)", monthly, format_func=label,
                      index=monthly.index("tbill_yield_91d") if "tbill_yield_91d" in monthly else 0)
    y = two.selectbox("Follower (Y)", monthly, format_func=label,
                      index=monthly.index("inflation_headline") if "inflation_headline" in monthly else 0)
    lag = three.selectbox("Lag (months)", range(7))
    if x == y:
        st.info("Pick two different indicators.")
        return
    # Changes, not levels: two trending series look related even when they are not.
    data = pd.concat([monthly_series(obs, x), monthly_series(obs, y)], axis=1, sort=True).asfreq("MS").diff()
    data.columns = ["x", "y"]
    data["x"] = data["x"].shift(lag)
    data = data.dropna()
    if len(data) < 24:
        st.info("Fewer than 24 overlapping monthly changes.")
        return
    r = data["x"].corr(data["y"])
    p, n = granger_pvalue(monthly_series(obs, x), monthly_series(obs, y))
    strength = "Very weak" if abs(r) < .2 else "Weak" if abs(r) < .4 else "Moderate" if abs(r) < .6 else "Strong"
    left, right = st.columns([3, 2])
    with left.container(border=True):
        st.markdown("**Monthly changes (scatter)**")
        slope, intercept = np.polyfit(data["x"], data["y"], 1)
        grid = np.array([data["x"].min(), data["x"].max()])
        figure = go.Figure()
        figure.add_scatter(x=data["x"], y=data["y"], mode="markers", marker_color=ui.BLUE, showlegend=False)
        figure.add_scatter(x=grid, y=slope * grid + intercept, mode="lines", line_color=ui.RED, showlegend=False)
        figure.update_layout(xaxis_title=f"Change in {label(x)}", yaxis_title=f"Change in {label(y)}")
        st.plotly_chart(ui.style(figure, 340), key="scatter")
    with right.container(border=True):
        st.markdown("**Results**")
        ui.rows([("Correlation (r)", f"{r:.2f}"), ("Direction", "Positive" if r > 0 else "Negative"),
                 ("Strength", strength), ("Months used", str(len(data))),
                 ("Granger p (adjusted)", f"{p:.3f}" if pd.notna(p) else "Not enough data")])
        st.info("Association and timing are not causation. Testing many pairs will turn up "
                "some by chance.", icon=":material/info:")


def explorer():
    ui.header("Data Explorer", "Browse, filter and download every series.")
    one, two, three = st.columns([2, 1, 1])
    name = one.selectbox("Indicator", names, format_func=label,
                         index=names.index("inflation_headline") if "inflation_headline" in names else 0)
    rows = obs[obs["indicator"] == name].sort_values("date")
    start = two.date_input("Start date", rows["date"].min(), key=f"start-{name}")
    end = three.date_input("End date", rows["date"].max(), key=f"end-{name}")
    rows = rows[rows["date"].between(pd.Timestamp(start), pd.Timestamp(end))]
    data, meta, source = st.tabs(["Data", "Metadata", "Source"])
    with data:
        st.download_button("Download CSV", rows.to_csv(index=False), f"{name}.csv",
                           icon=":material/download:", type="primary")
        st.dataframe(pd.DataFrame({"Month": rows["date"].dt.strftime("%b %Y"), "Value": rows["value"].round(3),
                                   "Unit": rows["unit"]}), hide_index=True, width="stretch")
    with meta:
        ui.rows([("Observations", str(len(rows))), ("Unit", ", ".join(rows["unit"].unique())),
                 ("Workbook sheets", ", ".join(s for s in rows["series_group"].unique() if s) or "n/a")])
        if name.startswith("cpi_"):
            st.warning("CPI index levels from different workbook sheets are not officially linked.")
    with source:
        for text, url in rows[["source", "source_url"]].drop_duplicates().itertuples(index=False):
            st.markdown(f"[{text}]({url})")


def reports():
    ui.header("Reports", "A one-page summary generated from the loaded data.")
    lines = ["# Tanzania economic summary", "",
             "Independent analysis. Not an official NBS or Bank of Tanzania publication.", "", "## Latest"]
    for name in ("inflation_headline", "tbill_yield_91d", "tbill_yield_182d", "tbill_yield_364d"):
        found = latest(name)
        if found:
            lines.append(f"- {label(name)}: {found[0]:.2f}% in {found[2]:%b %Y} ({found[1]:+.2f} points)")
    lines += ["", "## Next-month forecasts (80% error range)"]
    for row in forecasts[forecasts["horizon"] == 1].itertuples():
        lines.append(f"- {label(row.target)}, {row.date:%b %Y}: {row.forecast:.2f}% "
                     f"({row.low_80:.2f} to {row.high_80:.2f}), method: {MODEL_NAMES[row.model]}")
    lines += ["", "Forecasts are research baselines, not financial advice."]
    report = "\n".join(lines)
    with st.container(border=True):
        st.markdown(report)
    st.download_button("Download report", report, "tanzania_summary.md", icon=":material/download:", type="primary")


def method():
    ui.header("Data & Method", "What is loaded, and what the numbers can and cannot tell you.")
    coverage = obs.groupby(["indicator", "source"])["date"].agg(["min", "max", "count"]).reset_index()
    coverage[["min", "max"]] = coverage[["min", "max"]].apply(lambda c: c.dt.strftime("%b %Y"))
    st.dataframe(coverage, hide_index=True, width="stretch")
    st.markdown("""
- Inflation is the published year-on-year rate. CPI index levels are **not** chained or forecast.
- T-bill values are monthly means of successful auctions. Auctions with no successful bids are excluded.
- Models are tested on past dates they had not seen and compared with "no change".
- Backtests assume data for a month is known at month end. Inflation is actually published later.
- History is short and data revisions are not tracked.
""")


def about():
    ui.header("About", "Tanzania Economic Intelligence & Forecasting System")
    st.markdown("A research tool for monitoring Tanzanian economic indicators and testing how well "
                "they can be forecast. It is independent and not affiliated with any government body.")


EXPLORER = st.Page(explorer, title="Data Explorer", icon=":material/table_chart:")
REPORTS = st.Page(reports, title="Reports", icon=":material/description:")
METHOD = st.Page(method, title="Data & Method", icon=":material/menu_book:")
st.navigation([
    st.Page(monitor, title="Monitor", icon=":material/home:", default=True),
    st.Page(forecast_page, title="Forecast", icon=":material/show_chart:", url_path="forecast"),
    st.Page(relationships, title="Relationships", icon=":material/hub:"),
    EXPLORER, REPORTS, METHOD,
    st.Page(about, title="About", icon=":material/info:"),
]).run()
