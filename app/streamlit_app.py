"""Tanzania Economic Intelligence dashboard.

    streamlit run app/streamlit_app.py
"""
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from econ.analysis import granger_pvalue, lead_lag  # noqa: E402
from econ.data import DATA_DIR, monthly_series, read_table  # noqa: E402

DB = DATA_DIR / "processed" / "econ.db"

st.set_page_config(page_title="Tanzania Economic Intelligence", layout="wide")


@st.cache_data
def load(name: str, _modified: float) -> pd.DataFrame:
    return read_table(DB, name)


def label(indicator: str) -> str:
    return indicator.replace("_", " ").replace("tbill", "T-bill").capitalize()


st.title("Tanzania Economic Intelligence")
if not DB.exists():
    st.error("No database yet. Run: python src/run_pipeline.py")
    st.stop()

stamp = DB.stat().st_mtime
obs = load("observations", stamp)
scores = load("scores", stamp)
forecasts = load("forecasts", stamp)
results = load("backtest", stamp)
names = sorted(obs["indicator"].unique())

monitor, predict, relate, about = st.tabs(["Monitor", "Forecast", "Relationships", "Data & method"])

with monitor:
    headline = [i for i in ("inflation_headline", "tbill_yield_91d", "tbill_yield_364d") if i in names]
    for column, name in zip(st.columns(max(len(headline), 1)), headline):
        series = monthly_series(obs, name).dropna()
        column.metric(f"{label(name)} ({series.index[-1]:%b %Y})", f"{series.iloc[-1]:.2f}%",
                      f"{series.iloc[-1] - series.iloc[-2]:+.2f} pts", delta_color="off")
    chosen = st.multiselect("Indicators", names, default=headline[:1], format_func=label)
    for unit, group in obs[obs["indicator"].isin(chosen)].groupby("unit"):
        if unit == "index":
            st.warning("CPI index series from different workbook sheets are not officially linked. "
                       "Compare levels only within one sheet (one line style).")
        regular = pd.concat([
            g.set_index("date")["value"].asfreq("MS" if len(g) < 3 or g["date"].diff().median().days < 90 else "YS")
            .reset_index().assign(indicator=label(i), sheet=s)
            for (i, s), g in group.groupby(["indicator", "series_group"])
        ])
        st.plotly_chart(px.line(regular, x="date", y="value", color="indicator",
                                line_dash="sheet" if unit == "index" else None,
                                labels={"value": unit, "date": ""}), key=f"monitor-{unit}")
    if chosen:
        st.download_button("Download selected data (CSV)",
                           obs[obs["indicator"].isin(chosen)].to_csv(index=False), "indicators.csv")

with predict:
    target = st.selectbox("Series", list(forecasts["target"].unique()), format_func=label)
    history = monthly_series(obs, target).dropna()
    ahead = forecasts[forecasts["target"] == target].sort_values("date")
    figure = go.Figure()
    figure.add_scatter(x=ahead["date"], y=ahead["high_80"], mode="lines", line_width=0, showlegend=False)
    figure.add_scatter(x=ahead["date"], y=ahead["low_80"], mode="lines", line_width=0, fill="tonexty",
                       name="Typical 80% error range")
    figure.add_scatter(x=history.index[-48:], y=history.iloc[-48:], name="Actual", mode="lines+markers")
    figure.add_scatter(x=ahead["date"], y=ahead["forecast"], name="Forecast", line_dash="dash")
    figure.update_layout(yaxis_title="%")
    st.plotly_chart(figure, key="forecast")

    table = scores[scores["target"] == target]
    picked = table[table["selected"].astype(bool)]
    better = picked[(picked["model"] != "naive") & (picked["holdout_vs_naive"] < 1) & (picked["dm_p_all"] < 0.05)]
    if better.empty:
        st.info("No model is reliably better than 'no change' for this series. "
                "Treat the forecast as a baseline, not a signal.")
    st.dataframe(ahead.assign(month=ahead["date"].dt.strftime("%b %Y"))[
        ["month", "model", "forecast", "low_80", "high_80"]].round(2), hide_index=True)

    st.subheader("Compare methods")
    horizon = st.slider("Months ahead", 1, int(table["horizon"].max()), 1)
    view = table[table["horizon"] == horizon].sort_values("selection_mae")
    st.dataframe(view.drop(columns=["target", "horizon"]).round(3), hide_index=True)
    st.caption("selected = lowest error before the holdout window. holdout_vs_naive below 1 beats 'no change'. "
               "dm_p_all tests whether the difference is more than noise, in either direction.")
    past = results[(results["target"] == target) & (results["horizon"] == horizon)]
    compare = st.multiselect("Backtest paths", sorted(past["model"].unique()), default=["naive"])
    figure = px.line(past[past["model"].isin(compare)], x="date", y="forecast", color="model")
    actual = past.drop_duplicates("date").sort_values("date")
    figure.add_scatter(x=actual["date"], y=actual["actual"], name="actual", line_color="grey")
    st.plotly_chart(figure, key="backtest")

with relate:
    monthly = [n for n in names if not n.startswith("cpi_") and not n.endswith(("_annual", "_annual_avg", "_annual_usd"))]
    left, right = st.columns(2)
    x = left.selectbox("Possible leader", monthly, index=monthly.index("tbill_yield_91d") if "tbill_yield_91d" in monthly else 0, format_func=label)
    y = right.selectbox("Possible follower", monthly, index=monthly.index("inflation_headline") if "inflation_headline" in monthly else 0, format_func=label)
    if x == y:
        st.info("Pick two different series.")
    else:
        xs, ys = monthly_series(obs, x), monthly_series(obs, y)
        table = lead_lag(xs, ys)
        if table.empty:
            st.info("Fewer than 24 overlapping monthly changes.")
        else:
            st.plotly_chart(px.bar(table, x="lag_months", y="correlation", hover_data=["n"],
                                   labels={"lag_months": "Months the leader is ahead"}), key="leadlag")
            p, n = granger_pvalue(xs, ys)
            st.write("Granger test: " + (f"adjusted p = {p:.3f} on {n} usable months."
                                         if pd.notna(p) else "not enough data."))
        st.caption("Correlation and Granger precedence are not causation. Trying many pairs will "
                   "produce some 'significant' results by chance.")

with about:
    coverage = obs.groupby(["indicator", "source", "unit"])["date"].agg(["min", "max", "count"]).reset_index()
    st.dataframe(coverage, hide_index=True)
    st.markdown("""
- Inflation is the published year-on-year rate. CPI index levels are **not** chained or forecast.
- T-bill values are monthly means of successful auctions. Zero-yield (no successful bid) rows are excluded.
- Missing months are not plotted as zero. Models carry the last value forward but are never scored on filled months.
- Backtests assume data for month *t* is known at the end of *t*. Inflation is published the following month,
  so the real lead time is shorter than the horizon suggests.
- History is short and revisions are not tracked (no real-time vintages).
- Research tool, not financial advice.
""")
