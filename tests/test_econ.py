import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from econ import backtest as bt  # noqa: E402
from econ import analysis, data, models  # noqa: E402
from econ.fetch_worldbank import parse  # noqa: E402


def synthetic(n=80, seed=0):
    """Random walks for tests only; not economic data."""
    rng = np.random.default_rng(seed)
    index = pd.date_range("2018-01-01", periods=n, freq="MS")
    return pd.DataFrame(rng.normal(size=(n, 2)).cumsum(axis=0) + 10, index=index, columns=["y", "x"])


class DataTests(unittest.TestCase):
    def test_zero_yield_is_not_an_observation(self):
        rows = pd.DataFrame({
            "auction_date": ["2024-01-03", "2024-01-17", "2024-02-07"],
            "maturity_tenor": ["91 Days"] * 3,
            "successful_bids": [5, 0, 0],
            "weighted_average_yield": [8.0, 0.0, 0.0],
            "amount_offered": [100, 100, 100],
            "amount_tendered": [150, None, None],
        })
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "t.csv"
            rows.to_csv(path, index=False)
            out = data.load_tbills(path)
        yields = out[out["indicator"] == "tbill_yield_91d"]
        self.assertEqual(yields["value"].tolist(), [8.0])

    def test_external_rows_need_a_source(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "e.csv"
            path.write_text("indicator,date,value,unit,source,source_url\nm3,2024-01-01,1,x,BoT,none\n")
            with self.assertRaises(ValueError):
                data.load_external(path)

    def test_worldbank_parse_drops_nulls(self):
        payload = [{}, [{"date": "2024", "value": 5.5}, {"date": "2025", "value": None}]]
        self.assertEqual(len(parse(payload, "gdp", "%", "X")), 1)


class AnalysisTests(unittest.TestCase):
    def test_granger_drops_rows_touching_a_gap(self):
        frame = synthetic()
        _, full = analysis.granger_pvalue(frame["x"], frame["y"], max_lag=1)
        frame.loc[frame.index[40], "x"] = np.nan
        _, gappy = analysis.granger_pvalue(frame["x"], frame["y"], max_lag=1)
        # One missing level removes two changes, each used as one lag row.
        self.assertEqual(full - gappy, 2)


class BacktestTests(unittest.TestCase):
    def test_no_future_leakage(self):
        """Changing values after an origin must not change forecasts made at it."""
        frame = synthetic()
        altered = frame.copy()
        altered.iloc[60:] += 100
        for name, model in models.MODELS.items():
            with self.subTest(name=name):
                a = bt.backtest(frame, 60, {name: model})
                b = bt.backtest(altered, 60, {name: model})
                first = frame.index[59]
                np.testing.assert_allclose(a[a["origin"] == first]["forecast"],
                                           b[b["origin"] == first]["forecast"])

    def test_filled_months_are_not_scored(self):
        frame = synthetic()
        gap = frame.index[70]
        frame.loc[gap, "y"] = np.nan
        results = bt.backtest(frame, 60, {"naive": models.naive})
        self.assertNotIn(gap, set(results["date"]))

    def test_selection_ignores_holdout(self):
        results = bt.backtest(synthetic(), 40, {"naive": models.naive, "drift": models.drift})
        before = bt.score(results)
        cutoff = np.sort(results["origin"].unique())[-bt.HOLDOUT_ORIGINS]
        tampered = results.copy()
        late = (tampered["date"] > cutoff) & (tampered["model"] == "drift")
        tampered.loc[late, "forecast"] = tampered.loc[late, "actual"]
        after = bt.score(tampered)
        self.assertEqual(before[before["selected"]]["model"].tolist(),
                         after[after["selected"]]["model"].tolist())


if __name__ == "__main__":
    unittest.main()
