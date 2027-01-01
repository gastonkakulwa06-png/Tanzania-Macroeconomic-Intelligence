"""Build the SQLite store, run backtests and write forecasts.

    python src/run_pipeline.py
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from econ.backtest import backtest, forecast, forecast_all, score  # noqa: E402
from econ.data import DATA_DIR, collect, monthly_series, write_table  # noqa: E402

# target: (extra series used by VAR/XGBoost, minimum training months)
TARGETS = {
    "inflation_headline": (["tbill_yield_91d", "tbill_yield_364d"], 36),
    "tbill_yield_91d": (["tbill_yield_364d"], 60),
    "tbill_yield_182d": (["tbill_yield_364d"], 60),
    "tbill_yield_364d": (["tbill_yield_91d"], 60),
}


def model_frame(observations: pd.DataFrame, target: str, extras: list[str]) -> pd.DataFrame:
    series = [monthly_series(observations, name) for name in [target, *extras]]
    series = [s for s in series if not s.empty]
    return pd.concat(series, axis=1, sort=True).asfreq("MS")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    args = parser.parse_args()
    db = args.data_dir / "processed" / "econ.db"

    observations = collect(args.data_dir)
    write_table(db, "observations", observations)

    all_results, all_scores, all_forecasts, every = [], [], [], []
    for target, (extras, min_train) in TARGETS.items():
        if monthly_series(observations, target).notna().sum() < min_train + 24:
            print(f"Skipped {target}: not enough history")
            continue
        print(f"Backtesting {target} ...")
        frame = model_frame(observations, target, extras)
        results = backtest(frame, min_train)
        scores = score(results)
        every.append(forecast_all(frame, results).assign(target=target))
        for table, bucket in ((results, all_results), (scores, all_scores),
                              (forecast(frame, results, scores), all_forecasts)):
            bucket.append(table.assign(target=target))

    if not all_results:
        raise SystemExit("No target had enough history to model.")
    scores = pd.concat(all_scores, ignore_index=True)
    forecasts = pd.concat(all_forecasts, ignore_index=True)
    write_table(db, "backtest", pd.concat(all_results, ignore_index=True))
    write_table(db, "scores", scores)
    write_table(db, "forecasts", forecasts)
    write_table(db, "all_forecasts", pd.concat(every, ignore_index=True))
    write_table(db, "run", pd.DataFrame([{"built_utc": datetime.now(timezone.utc).isoformat()}]))

    columns = ["target", "horizon", "model", "holdout_mae", "holdout_vs_naive", "all_vs_naive", "dm_p_all", "n_holdout"]
    print("\nSelected models (chosen before the holdout window):")
    print(scores[scores["selected"]][columns].round(3).to_string(index=False))
    print("\nForecasts:")
    print(forecasts.assign(date=forecasts["date"].dt.strftime("%Y-%m")).to_string(index=False, float_format="%.2f"))
    print(f"\nWritten: {db}")


if __name__ == "__main__":
    main()
