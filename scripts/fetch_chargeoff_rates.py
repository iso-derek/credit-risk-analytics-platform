"""Refresh the Federal Reserve credit-card charge-off series used to estimate default correlation.

Source: Board of Governors of the Federal Reserve System, "Charge-Off and Delinquency Rates on
Loans and Leases at Commercial Banks", seasonally adjusted, annualised, net of recoveries.
Retrieved through FRED (series CORCCACBS). The Board states that information on its website is in
the public domain unless otherwise indicated and asks to be cited as the source.

Run: python scripts/fetch_chargeoff_rates.py
"""
import io
from pathlib import Path

import pandas as pd
import requests

URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CORCCACBS"
OUTPUT = Path(__file__).resolve().parents[1] / "src" / "reference_data" / "fed_card_chargeoff_rates.csv"


def main() -> None:
    response = requests.get(URL, timeout=60)
    response.raise_for_status()
    frame = pd.read_csv(io.StringIO(response.text))
    if list(frame.columns) != ["observation_date", "CORCCACBS"]:
        raise ValueError(f"Unexpected columns: {list(frame.columns)}")
    frame = frame.rename(columns={"observation_date": "quarter_start", "CORCCACBS": "charge_off_rate_percent"})
    frame["charge_off_rate_percent"] = pd.to_numeric(frame.charge_off_rate_percent, errors="coerce")
    frame = frame.dropna()
    if len(frame) < 160 or not frame.charge_off_rate_percent.between(0, 30).all():
        raise ValueError("The downloaded series is incomplete or out of range.")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(OUTPUT, index=False, lineterminator="\n")
    print(f"Wrote {len(frame)} quarters ({frame.quarter_start.iloc[0]} to {frame.quarter_start.iloc[-1]}) to {OUTPUT}")


if __name__ == "__main__":
    main()
