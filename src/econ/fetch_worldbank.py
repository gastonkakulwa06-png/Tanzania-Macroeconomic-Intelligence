"""Download annual World Bank indicators for Tanzania into data/external/.

    python src/econ/fetch_worldbank.py

Annual data is for context charts only; it is too short-spaced to model here.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import requests

OUTPUT = Path(__file__).resolve().parents[2] / "data" / "external" / "worldbank_annual.csv"
API = "https://api.worldbank.org/v2/country/TZA/indicator/{code}"
INDICATORS = {
    "gdp_growth_annual": ("NY.GDP.MKTP.KD.ZG", "% year on year"),
    "broad_money_growth_annual": ("FM.LBL.BMNY.ZG", "% year on year"),
    "fx_usd_tzs_annual_avg": ("PA.NUS.FCRF", "TZS per USD"),
    "fx_reserves_annual_usd": ("FI.RES.TOTL.CD", "USD"),
    "lending_rate_annual": ("FR.INR.LEND", "%"),
}


def parse(payload: list, name: str, unit: str, code: str) -> pd.DataFrame:
    if len(payload) < 2 or not payload[1]:
        raise ValueError(f"No data returned for {code}: {payload[:1]}")
    return pd.DataFrame([{
        "indicator": name, "date": f"{row['date']}-01-01", "value": row["value"],
        "unit": unit, "source": f"World Bank WDI {code}",
        "source_url": f"https://data.worldbank.org/indicator/{code}?locations=TZ",
    } for row in payload[1] if row["value"] is not None])


def main() -> None:
    frames = []
    for name, (code, unit) in INDICATORS.items():
        try:
            response = requests.get(API.format(code=code), timeout=30,
                                    params={"format": "json", "per_page": 100, "date": "2000:2026"})
            response.raise_for_status()
            frames.append(parse(response.json(), name, unit, code))
            print(f"{name}: {len(frames[-1])} years")
        except (requests.RequestException, ValueError) as error:
            print(f"FAILED {name}: {error}")
    if not frames:
        raise SystemExit("Nothing downloaded; existing file left unchanged.")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    pd.concat(frames, ignore_index=True).to_csv(OUTPUT, index=False)
    print(f"Written: {OUTPUT}")


if __name__ == "__main__":
    main()
