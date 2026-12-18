"""Ticker screening, historical CAD prices and exact-date trade valuation."""

import csv
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd


@dataclass
class Universe:
    prices: pd.DataFrame
    sectors: dict
    currencies: dict
    rejected: pd.DataFrame


def read_tickers(path):
    """Read a one-column CSV, with or without a header. Preserve first occurrence."""
    symbols, seen, skipped = [], set(), []
    first = True
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        for line, row in enumerate(csv.reader(stream), 1):
            if not row or not any(x.strip() for x in row):
                continue
            if len(row) != 1:
                raise ValueError(f"Expected one symbol on CSV line {line}")
            symbol = row[0].strip().upper()
            if first and symbol in {"TICKER", "TICKERS", "SYMBOL"}:
                first = False
                continue
            first = False
            if symbol in seen:
                skipped.append((symbol, f"duplicate on line {line}"))
                continue
            seen.add(symbol)
            symbols.append(symbol)
    if not symbols:
        raise ValueError("No ticker symbols in the input file")
    return symbols, skipped


def daily_frame(frame, columns, start, end):
    """Preserve local calendar dates. Drop unusable dates before monthly grouping."""
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        raise ValueError("empty price history")
    missing = set(columns).difference(frame.columns)
    if missing:
        raise ValueError("missing fields: " + ", ".join(sorted(missing)))
    if pd.api.types.is_numeric_dtype(frame.index):
        raise ValueError("expected calendar dates, received numeric row numbers")
    dates = pd.to_datetime(frame.index, errors="coerce", format="mixed")
    if not isinstance(dates, pd.DatetimeIndex):
        raise ValueError("unrecognized date index")
    data = frame.loc[:, columns].copy()
    data.index = dates.tz_localize(None).normalize()
    data = data.loc[(data.index >= pd.Timestamp(start)) & (data.index < pd.Timestamp(end))]
    data = data.loc[~data.index.duplicated(keep="last")].sort_index()
    data = data.apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan)
    data = data.loc[data["Close"] > 0]
    if data.empty:
        raise ValueError("no usable dated closing prices")
    return data


def history(asset, start, end, *, volume=False, adjusted=True):
    fields = ["Close", "Volume"] if volume else ["Close"]
    raw = asset.history(start=start, end=end, auto_adjust=adjusted)
    return daily_frame(raw, fields, start, end)


def screen_stock(asset, start, end, min_days, min_volume):
    info = asset.info or {}
    currency = str(info.get("currency", "")).strip().upper()
    if (info.get("quoteType") != "EQUITY"
            or info.get("market") not in {"ca_market", "us_market"}
            or currency not in {"CAD", "USD"}):
        raise ValueError("ineligible security type, listing market or currency")
    sector = str(info.get("sector") or "").strip()
    if not sector:
        raise ValueError("missing sector")
    prices = history(asset, start, end, volume=True)
    volume = prices["Volume"]
    volume = volume[volume >= 0]
    if volume.empty:
        raise ValueError("no usable volume")
    counts = volume.groupby(volume.index.to_period("M")).transform("size")
    qualified = volume[counts >= min_days]
    if qualified.empty:
        raise ValueError(f"no month with {min_days} usable days")
    if qualified.mean() < min_volume:
        raise ValueError(f"average eligible volume below {min_volume}")
    return prices["Close"], currency, sector


def prepare(path, ticker, start, end, *, min_days=18, min_volume=5000):
    """Use a supplied ticker factory so the same code runs with offline fixtures."""
    symbols, rejected = read_tickers(path)
    closes, currencies, sectors = {}, {}, {}
    for symbol in symbols:
        # Isolate failures from the provider to this symbol and record the cause.
        try:
            close, currency, sector = screen_stock(
                ticker(symbol), start, end, min_days, min_volume
            )
        except Exception as exc:
            rejected.append((symbol, f"{type(exc).__name__}: {exc}"))
            continue
        closes[symbol], currencies[symbol], sectors[symbol] = close, currency, sector

    if not closes:
        raise ValueError(f"No eligible stocks. First exclusions: {rejected[:5]}")
    if "USD" in currencies.values():
        # CADUSD=X quotes USD per CAD. A missing common FX series is a run-level error.
        fx = history(ticker("CADUSD=X"), start, end, adjusted=False)["Close"]
        for symbol, currency in currencies.items():
            if currency == "USD":
                closes[symbol] = closes[symbol].div(fx).dropna()
    prices = pd.concat(closes, axis=1, join="inner").sort_index()
    if len(prices) < 3:
        raise ValueError("Need at least three common price dates for sample volatility")
    return Universe(prices, sectors, currencies,
                    pd.DataFrame(rejected, columns=["Ticker", "Reason"]))


def closing_price(ticker, symbol, date):
    """Use the exact unadjusted closing quote. Never substitute a current price."""
    day = pd.Timestamp(date).normalize()
    end = (day + pd.Timedelta(days=1)).date().isoformat()
    try:
        prices = history(ticker(symbol), day.date().isoformat(), end, adjusted=False)
        return float(prices.at[day, "Close"])
    except Exception as exc:
        raise ValueError(f"Cannot value {symbol} on {date}: {exc}") from exc


def trade_prices(symbols, currencies, date, ticker, usd_to_cad, cache):
    """Reuse purchase-day quotes across clients, after selection is complete."""
    native, cad, units = {}, {}, {}
    for symbol in symbols:
        key = (symbol, date)
        if key not in cache:
            cache[key] = closing_price(ticker, symbol, date)
        native[symbol] = cache[key]
        units[symbol] = currencies[symbol]
        cad[symbol] = native[symbol] * (usd_to_cad if units[symbol] == "USD" else 1)
    return native, cad, units
