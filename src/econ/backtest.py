"""Rolling-origin backtest, model selection, holdout scoring and forecasts."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from econ.models import MODELS

MAX_HORIZON = 6
HOLDOUT_ORIGINS = 12


def prepare(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """Trim to the target's observed span and forward-fill gaps.

    Returns the filled frame and a mask of months where the target was really
    observed; only those months are scored.
    """
    target = frame.columns[0]
    frame = frame.loc[frame[target].first_valid_index():frame[target].last_valid_index()]
    observed = frame[target].notna()
    filled = frame.ffill().dropna()
    return filled, observed.loc[filled.index]


def backtest(frame: pd.DataFrame, min_train: int, models: dict = MODELS) -> pd.DataFrame:
    filled, observed = prepare(frame)
    rows = []
    for end in range(min_train, len(filled)):
        history = filled.iloc[:end]          # strictly up to the origin
        origin = history.index[-1]
        steps = min(MAX_HORIZON, len(filled) - end)
        for name, model in models.items():
            if name == "var" and filled.shape[1] < 2:
                continue
            try:
                predicted = model(history, steps)
            except (ValueError, np.linalg.LinAlgError):
                continue
            for h in range(1, steps + 1):
                date = filled.index[end + h - 1]
                if observed.loc[date] and np.isfinite(predicted[h - 1]):
                    rows.append((name, origin, date, h,
                                 float(predicted[h - 1]), float(filled.iloc[end + h - 1, 0])))
    return pd.DataFrame(rows, columns=["model", "origin", "date", "horizon", "forecast", "actual"])


def dm_pvalue(model_error: np.ndarray, naive_error: np.ndarray, horizon: int) -> float:
    """Diebold-Mariano on absolute errors with the Harvey small-sample fix."""
    d = np.abs(model_error) - np.abs(naive_error)
    n = len(d)
    if n < horizon + 8 or np.allclose(d, 0):
        return np.nan
    c = d - d.mean()
    variance = c @ c / n
    for lag in range(1, horizon):
        variance += 2 * (c[lag:] @ c[:-lag]) / n
    if variance <= 0:
        return np.nan
    statistic = d.mean() / np.sqrt(variance / n)
    statistic *= np.sqrt((n + 1 - 2 * horizon + horizon * (horizon - 1) / n) / n)
    return float(2 * stats.t.sf(abs(statistic), df=n - 1))


def score(results: pd.DataFrame) -> pd.DataFrame:
    """Score on the selection window and, separately, on the last origins.

    The model is chosen on selection-window MAE only, so holdout MAE of the
    chosen model is not flattered by the choice.
    """
    origins = np.sort(results["origin"].unique())
    cutoff = origins[-HOLDOUT_ORIGINS] if len(origins) > HOLDOUT_ORIGINS else origins[-1]
    rows = []
    for horizon, group in results.groupby("horizon"):
        # Compare every model on the same (origin) rows.
        errors = group.assign(error=group["forecast"] - group["actual"]).pivot(
            index=["origin", "date"], columns="model", values="error").dropna()
        origin = errors.index.get_level_values("origin")
        # Selection targets must be known before the holdout starts.
        selection = errors[errors.index.get_level_values("date") <= cutoff]
        holdout = errors[origin >= cutoff]
        if selection.empty or holdout.empty:
            continue
        chosen = selection.abs().mean().idxmin()
        for name in errors.columns:
            rows.append({
                "horizon": int(horizon), "model": name,
                "selection_mae": selection[name].abs().mean(),
                "holdout_mae": holdout[name].abs().mean(),
                "holdout_rmse": float(np.sqrt((holdout[name] ** 2).mean())),
                "holdout_vs_naive": holdout[name].abs().mean() / holdout["naive"].abs().mean(),
                "all_vs_naive": errors[name].abs().mean() / errors["naive"].abs().mean(),
                "dm_p_all": dm_pvalue(errors[name].to_numpy(), errors["naive"].to_numpy(), int(horizon)),
                "n_selection": len(selection), "n_holdout": len(holdout),
                "selected": name == chosen,
            })
    return pd.DataFrame(rows)


def forecast(frame: pd.DataFrame, results: pd.DataFrame, scores: pd.DataFrame) -> pd.DataFrame:
    """Forecast with the selected model per horizon and empirical 80% ranges."""
    filled, _ = prepare(frame)
    cache, rows = {}, []
    for choice in scores[scores["selected"]].itertuples():
        if choice.model not in cache:
            cache[choice.model] = MODELS[choice.model](filled, MAX_HORIZON)
        past = results[(results["model"] == choice.model) & (results["horizon"] == choice.horizon)]
        point = float(cache[choice.model][choice.horizon - 1])
        width = float(np.quantile((past["actual"] - past["forecast"]).abs(), 0.8))
        rows.append({
            "date": filled.index[-1] + pd.DateOffset(months=choice.horizon),
            "horizon": choice.horizon, "model": choice.model, "forecast": point,
            "low_80": point - width, "high_80": point + width,
        })
    return pd.DataFrame(rows)


def forecast_all(frame: pd.DataFrame, results: pd.DataFrame) -> pd.DataFrame:
    """Every model's forecast with its own empirical 80% range, for comparison."""
    filled, _ = prepare(frame)
    rows = []
    for name in results["model"].unique():
        path = MODELS[name](filled, MAX_HORIZON)
        for h in range(1, MAX_HORIZON + 1):
            past = results[(results["model"] == name) & (results["horizon"] == h)]
            if past.empty:
                continue
            width = float(np.quantile((past["actual"] - past["forecast"]).abs(), 0.8))
            point = float(path[h - 1])
            rows.append({"date": filled.index[-1] + pd.DateOffset(months=h), "horizon": h,
                         "model": name, "forecast": point,
                         "low_80": point - width, "high_80": point + width})
    return pd.DataFrame(rows)
