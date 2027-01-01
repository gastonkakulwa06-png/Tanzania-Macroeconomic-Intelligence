"""Load source datasets into one long-format SQLite table of observations.

Rules: missing months stay missing (never zero), CPI index levels are tagged
with their source worksheet because the six series are not linked, and every
externally supplied row must carry a source URL.
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data"
COLUMNS = ["indicator", "date", "value", "unit", "source", "source_url", "series_group"]
EXTERNAL_REQUIRED = ["indicator", "date", "value", "unit", "source", "source_url"]
# A "successful" yield below this is treated as a non-observation. The archive
# encodes "no successful bids" as 0, and has one near-zero single-bid row.
MIN_VALID_YIELD = 0.1
NBS_URL = "https://www.nbs.go.tz/"
BOT_URL = "https://www.bot.go.tz/TBills"


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _month(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series).dt.to_period("M").dt.to_timestamp()


def load_cpi(path: Path) -> pd.DataFrame:
    raw = pd.read_csv(path)
    headline = (raw["section"] == "Major Groups") & (raw["indicator"] == "Inflation Rate")
    rate = raw["indicator"] == "Inflation Rate"
    names = []
    for is_head, is_rate, category in zip(headline, rate, raw["category"]):
        if is_head:
            names.append("inflation_headline")
        else:
            names.append(("inflation_" if is_rate else "cpi_") + slug(category))
    out = pd.DataFrame({
        "indicator": names,
        "date": _month(raw["observation_date"]),
        "value": pd.to_numeric(raw["value"], errors="coerce"),
        "unit": raw["unit"].map({"Percent": "% year on year", "Index": "index"}),
        "source": "NBS Tanzania CPI workbook",
        "source_url": NBS_URL,
        "series_group": raw["source_worksheet"].astype(str).str.strip(),
    })
    # Some categories appear in two workbook sections with identical values.
    out = out.dropna(subset=["value"])
    conflicts = out.groupby(["indicator", "date"])["value"].agg(lambda v: v.max() - v.min())
    if (conflicts > 1e-6).any():
        raise ValueError(f"Conflicting CPI values: {conflicts[conflicts > 1e-6].head()}")
    return out.drop_duplicates(["indicator", "date"])[COLUMNS]


def load_tbills(path: Path) -> pd.DataFrame:
    """Monthly mean successful-auction yield and bid-to-cover ratio per tenor."""
    raw = pd.read_csv(path)
    raw["date"] = _month(raw["auction_date"])
    raw["tenor"] = raw["maturity_tenor"].str.extract(r"(\d+)", expand=False) + "d"
    frames = []

    sold = raw[(raw["successful_bids"] > 0) & (raw["weighted_average_yield"] >= MIN_VALID_YIELD)]
    yields = sold.groupby(["tenor", "date"])["weighted_average_yield"].mean().reset_index()
    yields["indicator"] = "tbill_yield_" + yields["tenor"]
    yields["unit"] = "% (auction weighted average)"
    frames.append(yields.rename(columns={"weighted_average_yield": "value"}))

    offered = raw[(raw["amount_offered"] > 0) & raw["amount_tendered"].notna()]
    cover = offered.groupby(["tenor", "date"])[["amount_tendered", "amount_offered"]].sum().reset_index()
    cover["value"] = cover["amount_tendered"] / cover["amount_offered"]
    cover["indicator"] = "tbill_bid_cover_" + cover["tenor"]
    cover["unit"] = "ratio (tendered / offered)"
    frames.append(cover)

    out = pd.concat(frames, ignore_index=True)
    out["source"] = "Bank of Tanzania Treasury bill auctions"
    out["source_url"] = BOT_URL
    out["series_group"] = ""
    return out[COLUMNS]


def load_external(path: Path) -> pd.DataFrame:
    """Read a user-supplied CSV (exchange rate, M3, reserves, GDP, bonds...)."""
    raw = pd.read_csv(path)
    missing = [c for c in EXTERNAL_REQUIRED if c not in raw.columns]
    if missing:
        raise ValueError(f"{path.name}: missing columns {missing}")
    if raw[EXTERNAL_REQUIRED].isna().any().any():
        raise ValueError(f"{path.name}: blank cells are not allowed; delete the row instead")
    if not raw["source_url"].astype(str).str.startswith(("http://", "https://")).all():
        raise ValueError(f"{path.name}: every row needs an http(s) source_url")
    out = raw[EXTERNAL_REQUIRED].copy()
    out["indicator"] = out["indicator"].map(slug)
    out["date"] = _month(out["date"])
    out["value"] = pd.to_numeric(out["value"], errors="raise")
    out["series_group"] = ""
    if out.duplicated(["indicator", "date"]).any():
        raise ValueError(f"{path.name}: duplicate indicator/month rows (aggregate first)")
    return out[COLUMNS]


def collect(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    processed = data_dir / "processed"
    frames = []
    for filename, loader in (
        ("tanzania_cpi_master.csv", load_cpi),
        ("bot_treasury_bill_auctions.csv", load_tbills),
    ):
        path = processed / filename
        if path.exists():
            frames.append(loader(path))
        else:
            print(f"Skipped (not found): {path}")
    for path in sorted((data_dir / "external").glob("*.csv")):
        frames.append(load_external(path))
    if not frames:
        raise FileNotFoundError(f"No input data under {data_dir}. See DATA_SOURCES.md.")
    observations = pd.concat(frames, ignore_index=True)
    duplicates = observations[observations.duplicated(["indicator", "date"])]
    if not duplicates.empty:
        raise ValueError(f"Duplicate observations across files:\n{duplicates.head()}")
    return observations.sort_values(["indicator", "date"]).reset_index(drop=True)


def write_table(db: Path, name: str, frame: pd.DataFrame) -> None:
    db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db) as connection:
        frame.to_sql(name, connection, if_exists="replace", index=False)
    connection.close()


def read_table(db: Path, name: str) -> pd.DataFrame:
    connection = sqlite3.connect(db)
    try:
        frame = pd.read_sql_query(f'SELECT * FROM "{name}"', connection)
    finally:
        connection.close()
    for column in ("date", "origin"):
        if column in frame.columns:
            frame[column] = pd.to_datetime(frame[column], format="ISO8601")
    return frame


def monthly_series(observations: pd.DataFrame, indicator: str) -> pd.Series:
    """Regular monthly series with NaN for months that have no observation."""
    rows = observations[observations["indicator"] == indicator]
    if rows.empty:
        return pd.Series(dtype=float, name=indicator)
    series = rows.set_index("date")["value"].sort_index()
    return series.asfreq("MS").rename(indicator)
