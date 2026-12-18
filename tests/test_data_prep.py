"""Regression checks with local fixtures. No market data connection required."""

import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from data_prep import closing_price, prepare, read_tickers, screen_stock, trade_prices


START, END = "2025-10-01", "2026-10-01"
DATE = "2026-11-27"


def bars(n=18, volume=5000, close=80.0):
    index = pd.bdate_range(START, periods=n, tz="America/Toronto")
    return pd.DataFrame({"Close": close, "Volume": volume}, index=index)


class Fixture:
    def __init__(self, frame=None, **overrides):
        self.frame = bars() if frame is None else frame
        self.info = dict(quoteType="EQUITY", currency="CAD", market="ca_market",
                         sector="Utilities")
        self.info.update(overrides)
        self.calls = []

    def history(self, **kwargs):
        self.calls.append(kwargs)
        return self.frame.copy()


class DataPrepTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "Tickers.csv"

    def test_headerless_first_symbol_and_duplicates(self):
        self.path.write_text("\ufeff aapl \nAAPL\n\nRy.To\n ry.to  \nBRK-B\n", encoding="utf-8")
        names, rejected = read_tickers(self.path)
        self.assertEqual(names, ["AAPL", "RY.TO", "BRK-B"])
        self.assertEqual(len(rejected), 2)

    def test_optional_header_and_empty_file(self):
        self.path.write_text(" Ticker \n ry.to \n")
        self.assertEqual(read_tickers(self.path)[0], ["RY.TO"])
        self.path.write_text(" \n")
        with self.assertRaisesRegex(ValueError, "No ticker"):
            read_tickers(self.path)

    def test_bad_rows_do_not_abort_screening(self):
        self.path.write_text("VOID\nBADCLOSE\nBADDATES\nBADVOL\nNOFIELD\nOUTAGE\n Good \nGOOD\n")
        assets = {
            "VOID": Fixture(pd.DataFrame(columns=["Volume", "Close"], index=pd.Index([], dtype=object))),
            "BADCLOSE": Fixture(bars(close=0)),
            "BADDATES": Fixture(bars().set_axis(["bad"] * 18)),
            "BADVOL": Fixture(bars(volume=np.nan)),
            "NOFIELD": Fixture(bars().drop(columns="Volume")),
            "GOOD": Fixture(),
        }

        def provider(s):
            if s == "OUTAGE":
                raise ConnectionError("test outage")
            return assets[s]

        u = prepare(self.path, provider, START, END)
        self.assertEqual(list(u.prices), ["GOOD"])
        self.assertEqual(len(u.rejected), 7)
        self.assertEqual(len(assets["GOOD"].calls), 1)
        self.assertIn("ConnectionError", " ".join(u.rejected.Reason))

    def test_reject_ineligible_metadata(self):
        for fields in ({"quoteType": "ETF"}, {"market": "uk_market"},
                       {"currency": "EUR"}, {"sector": None}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                screen_stock(Fixture(**fields), START, END, 18, 5000)

    def test_18_days_and_5000_inclusive(self):
        prices, _, _ = screen_stock(Fixture(), START, END, 18, 5000)
        self.assertEqual(len(prices), 18)
        for data in (bars(17), bars(volume=4999), pd.concat([bars(17), bars(1)])):
            with self.assertRaises(ValueError):
                screen_stock(Fixture(data), START, END, 18, 5000)

    def test_short_month_does_not_enter_volume_average(self):
        short = bars(2, volume=100000).set_axis(pd.date_range("2025-11-03", periods=2,
                                                               tz="America/Toronto"))
        frame = pd.concat([bars(volume=4900), short])
        with self.assertRaisesRegex(ValueError, "below"):
            screen_stock(Fixture(frame), START, END, 18, 5000)

    def test_string_dates(self):
        data = bars()
        data.index = data.index.strftime("%Y-%m-%d")
        close, _, _ = screen_stock(Fixture(data), START, END, 18, 5000)
        self.assertIsInstance(close.index, pd.DatetimeIndex)

    def test_conversion_uses_currency_and_shared_dates(self):
        self.path.write_text("a\nb.to\n")
        assets = {"A": Fixture(), "B.TO": Fixture(currency="USD"),
                  "CADUSD=X": Fixture(bars(17, close=.8))}
        u = prepare(self.path, assets.__getitem__, START, END)
        self.assertEqual(len(u.prices), 17)
        self.assertTrue((u.prices["A"] == 80).all())
        self.assertTrue((u.prices["B.TO"] == 100).all())

    def test_exact_date_and_cache(self):
        day = pd.DataFrame({"Close": [30., 50.]},
                           index=pd.to_datetime(["2026-11-26", DATE]))
        stock = Fixture(day)
        cache = {}
        for _ in range(2):
            _, cad, _ = trade_prices(["ABC"], {"ABC": "USD"}, DATE,
                                     lambda _: stock, 1.4, cache)
            self.assertAlmostEqual(cad["ABC"], 70.)
        self.assertEqual(stock.calls, [dict(start=DATE, end="2026-11-28", auto_adjust=False)])
        with self.assertRaisesRegex(ValueError, "2026-11-27"):
            closing_price(lambda _: Fixture(day.iloc[:1]), "ABC", DATE)

    def test_all_bad_tickers(self):
        self.path.write_text("FAKE\n")
        with self.assertRaisesRegex(ValueError, "No eligible"):
            prepare(self.path, lambda _: Fixture(pd.DataFrame()), START, END)


if __name__ == "__main__":
    unittest.main()
