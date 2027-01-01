"""Forecasting models with one signature: f(history, horizon) -> array.

`history` is a DataFrame ending at the forecast origin, target in column 0.
Gaps are forward-filled by the caller (past values only). Specifications are
fixed in advance; nothing is tuned on the evaluation window.
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from statsmodels.tsa.api import VAR
from statsmodels.tsa.statespace.sarimax import SARIMAX
from xgboost import XGBRegressor

LAGS = (0, 1, 2, 5, 11)


def naive(history: pd.DataFrame, horizon: int) -> np.ndarray:
    return np.repeat(history.iloc[-1, 0], horizon)


def drift(history: pd.DataFrame, horizon: int) -> np.ndarray:
    """Last value plus the mean monthly change over the past 12 months."""
    y = history.iloc[:, 0].to_numpy()
    window = min(12, len(y) - 1)
    slope = (y[-1] - y[-1 - window]) / window
    return y[-1] + slope * np.arange(1, horizon + 1)


def _sarimax(history, horizon, order, seasonal_order=(0, 0, 0, 0)):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model = SARIMAX(history.iloc[:, 0].to_numpy(), order=order,
                        seasonal_order=seasonal_order,
                        enforce_stationarity=True, enforce_invertibility=True)
        return np.asarray(model.fit(disp=False).forecast(horizon))


def arima(history: pd.DataFrame, horizon: int) -> np.ndarray:
    return _sarimax(history, horizon, (1, 1, 1))


def sarima(history: pd.DataFrame, horizon: int) -> np.ndarray:
    return _sarimax(history, horizon, (1, 1, 0), (1, 0, 0, 12))


def var(history: pd.DataFrame, horizon: int) -> np.ndarray:
    """VAR on first differences, lag order by AIC (max 3)."""
    if history.shape[1] < 2:
        raise ValueError("VAR needs at least two series")
    diff = history.diff().dropna()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fitted = VAR(diff.to_numpy()).fit(maxlags=3, ic="aic")
    if fitted.k_ar == 0:
        changes = np.repeat(diff.mean().to_numpy()[None, :], horizon, axis=0)
    else:
        changes = fitted.forecast(diff.to_numpy()[-fitted.k_ar:], horizon)
    return history.iloc[-1, 0] + np.cumsum(changes[:, 0])


def xgboost(history: pd.DataFrame, horizon: int) -> np.ndarray:
    """Direct multi-step: one shallow model per horizon, predicting the change."""
    diff = history.diff()
    features = pd.concat(
        {f"{c}_lag{lag}": diff[c].shift(lag) for c in history.columns for lag in LAGS}, axis=1)
    features["level"] = history.iloc[:, 0]
    target = history.iloc[:, 0]
    output = []
    for step in range(1, horizon + 1):
        # Rows whose t+step value lies beyond the origin are NaN and dropped,
        # so no training label uses information from after the origin.
        label = target.shift(-step) - target
        usable = features.notna().all(axis=1) & label.notna()
        model = XGBRegressor(n_estimators=100, max_depth=2, learning_rate=0.05,
                             subsample=0.8, reg_lambda=2.0, random_state=0, n_jobs=1)
        model.fit(features[usable], label[usable])
        output.append(target.iloc[-1] + float(model.predict(features.iloc[[-1]])[0]))
    return np.array(output)


MODELS = {"naive": naive, "drift": drift, "arima": arima,
          "sarima": sarima, "var": var, "xgboost": xgboost}
