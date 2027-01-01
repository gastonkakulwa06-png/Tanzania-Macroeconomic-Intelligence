"""Relationships between indicators, computed on monthly changes."""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm


def lead_lag(x: pd.Series, y: pd.Series, max_lag: int = 6) -> pd.DataFrame:
    """Correlation of change in y at t with change in x at t-lag."""
    data = pd.concat([x.diff(), y.diff()], axis=1, keys=["x", "y"], sort=True).asfreq("MS")
    rows = []
    for lag in range(-max_lag, max_lag + 1):
        pair = pd.concat([data["x"].shift(lag), data["y"]], axis=1).dropna()
        if len(pair) >= 24:
            rows.append((lag, pair.corr().iloc[0, 1], len(pair)))
    return pd.DataFrame(rows, columns=["lag_months", "correlation", "n"])


def granger_pvalue(cause: pd.Series, effect: pd.Series, max_lag: int = 3) -> tuple[float, int]:
    """Smallest Granger F-test p-value over lags 1..max_lag, Bonferroni adjusted.

    Lags are built on the calendar grid before incomplete rows are dropped, so a
    gap never makes two distant months look adjacent. No filling.
    """
    data = pd.concat([effect, cause], axis=1, keys=["effect", "cause"], sort=True).asfreq("MS").diff()
    p_values, sizes = [], []
    for lags in range(1, max_lag + 1):
        design = pd.concat({f"{c}{k}": data[c].shift(k) for c in data for k in range(1, lags + 1)}, axis=1)
        design["y"] = data["effect"]
        design = design.dropna()
        if len(design) < 30 or (design.std() == 0).any():
            continue
        full = sm.OLS(design["y"], sm.add_constant(design.drop(columns="y"))).fit()
        own = [c for c in design if c.startswith("effect")]
        restricted = sm.OLS(design["y"], sm.add_constant(design[own])).fit()
        p_values.append(full.compare_f_test(restricted)[1])
        sizes.append(len(design))
    if not p_values:
        return np.nan, 0
    best = int(np.argmin(p_values))
    return float(min(p_values[best] * len(p_values), 1.0)), sizes[best]
