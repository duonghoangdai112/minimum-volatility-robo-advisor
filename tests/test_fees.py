"""Check fees using independent formulas and both original portfolios."""
import csv
import json
import math
import unittest
from pathlib import Path
from statistics import median

from fees import FeeSchedule, allocate

ROOT = Path(__file__).resolve().parents[1]
RULES = json.loads((ROOT / "trading_rules.json").read_text())
SCHEDULE = FeeSchedule(**RULES["fees"])


class FeeTests(unittest.TestCase):
    def test_cap_and_fractional_shares(self):
        for q, amount in [(0, 0), (0.5, .0005), (2149, 2.149),
                          (2150, 2.15), (2151, 2.15), (10000, 2.15)]:
            with self.subTest(shares=q):
                self.assertAlmostEqual(SCHEDULE.usd(q), amount)
                self.assertAlmostEqual(SCHEDULE.cad(q, 1.34), amount * 1.34)

    def test_single_uncapped_order(self):
        a = allocate({"X": 1}, {"X": 100}, 5000, 1.25, SCHEDULE)
        self.assertAlmostEqual(a.shares["X"], 5000 / (100 + .001 * 1.25), places=7)

    def test_capped_order(self):
        a = allocate({"X": 1}, {"X": 5}, 100000, 1.3, SCHEDULE)
        self.assertAlmostEqual(a.fees, 2.15 * 1.3)
        self.assertAlmostEqual(a.purchases, 100000 - 2.15 * 1.3, places=6)

    def test_fee_per_position_in_both_currencies(self):
        # A is quoted in CAD. B is a USD stock converted to CAD before sizing.
        a = allocate({"A": .5, "B": .5, "C": 0}, {"A": 5, "B": 200 * 1.25},
                     100000, 1.25, SCHEDULE)
        self.assertEqual(set(a.shares), {"A", "B"})
        self.assertAlmostEqual(a.fees_cad["A"], 2.15 * 1.25)
        self.assertAlmostEqual(a.fees_cad["B"], a.shares["B"] * .001 * 1.25)
        self.assertAlmostEqual(a.values_cad["A"], a.values_cad["B"])
        self.assertTrue(0 <= 100000 - a.total < .01)

    def test_changed_fee_schedule(self):
        schedule = FeeSchedule(cap_usd_per_stock=3, usd_per_share=.02)
        a = allocate({"A": .4, "B": .6}, {"A": 1, "B": 1000},
                     1000, 1.2, schedule)
        self.assertAlmostEqual(a.fees, (3 + .02 * a.shares["B"]) * 1.2)
        self.assertTrue(0 <= 1000 - a.total < .01)

    def test_reject_invalid_inputs(self):
        for weights, price, budget, fx in [
            ({"X": 1.1}, 1, 1, 1), ({"X": -1}, 1, 1, 1),
            ({"X": 1}, 0, 1, 1), ({"X": 1}, 1, -1, 1),
            ({"X": 1}, 1, 1, 0), ({"X": 1}, math.nan, 1, 1),
        ]:
            with self.assertRaises(ValueError):
                allocate(weights, {"X": price}, budget, fx, SCHEDULE)

    def test_original_client_baskets(self):
        for key in ("A", "B"):
            with (ROOT / "snapshot" / f"portfolio_{key.lower()}.csv").open() as stream:
                rows = list(csv.DictReader(stream))
            budget = RULES["budgets_cad"][key]
            values = {r["ticker"]: float(r["value_cad"]) for r in rows}
            weights = {s: value / sum(values.values()) for s, value in values.items()}
            prices = {r["ticker"]: float(r["value_cad"]) / float(r["shares"]) for r in rows}
            fx = median(prices[r["ticker"]] / float(r["price_native"])
                        for r in rows if r["currency"] == "USD")
            a = allocate(weights, prices, budget, fx, SCHEDULE)
            self.assertGreater(a.purchases, sum(values.values()))
            for symbol, target in weights.items():
                self.assertAlmostEqual(a.values_cad[symbol] / a.purchases, target)
            cost = math.fsum(q * prices[s] + min(.001 * q, 2.15) * fx
                             for s, q in a.shares.items())
            self.assertTrue(0 <= budget - cost < .01)
