"""Check the saved portfolio tables offline. Run with Python 3.9 or later."""

import csv
import json
from statistics import median
from fees import FeeSchedule, allocate
from collections import defaultdict
from math import isclose
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def check_snapshot(client, budget, schedule):
    """Use displayed CAD values to check weights, concentration and spending."""
    with (ROOT / "snapshot" / "original_tickers.csv").open(encoding="utf-8") as stream:
        universe = {line.strip() for line in stream}
    with (ROOT / "snapshot" / f"portfolio_{client}.csv").open(encoding="utf-8") as stream:
        holdings = list(csv.DictReader(stream))

    names = {row["ticker"] for row in holdings}
    if not (10 <= len(names) == len(holdings) <= 20 and names <= universe):
        raise ValueError("Unexpected holdings, duplicate symbols or invalid count")

    purchases = sum(float(row["value_cad"]) for row in holdings)
    # Infer the historical FX rate from rounded USD snapshot values.
    # The revised notebook fetches a date-specific FX close instead.
    prices = {r["ticker"]: float(r["value_cad"]) / float(r["shares"]) for r in holdings}
    fx = median(prices[r["ticker"]] / float(r["price_native"])
                for r in holdings if r["currency"] == "USD")
    fees = sum(schedule.cad(float(r["shares"]), fx) for r in holdings)
    if purchases + fees > budget:
        raise ValueError("Original budget exceeded")
    weights = {r["ticker"]: float(r["value_cad"]) / purchases for r in holdings}
    revised = allocate(weights, prices, budget, fx, schedule)
    print(f"{client.upper()} | original cash CAD {budget - purchases - fees:.2f} | "
          f"revised cash CAD {budget - revised.total:.8f} | "
          f"revised fees CAD {revised.fees:.4f}")

    by_sector = defaultdict(float)
    for row in holdings:
        weight = float(row["value_cad"]) / purchases
        if not (0 < weight <= 0.15 + 1e-9 and float(row["shares"]) > 0):
            raise ValueError(f"Invalid position in {row['ticker']}")
        if not isclose(weight, float(row["weight"]), abs_tol=5.1e-7):
            raise ValueError(f"Inconsistent weight for {row['ticker']}")
        by_sector[row["sector"]] += weight

    largest = max(by_sector.values())
    if largest > 0.40 + 1e-9 or not isclose(sum(by_sector.values()), 1.0):
        raise ValueError("Sector or allocation check failed")
    print(f"{client.upper()} passed | {len(names)} holdings | "
          f"largest sector {largest:.2%} | purchases CAD {purchases:,.2f}")


if __name__ == "__main__":
    rules = json.loads((ROOT / "trading_rules.json").read_text())
    schedule = FeeSchedule(**rules["fees"])
    for client in ("a", "b"):
        check_snapshot(client, rules["budgets_cad"][client.upper()], schedule)
