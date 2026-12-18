# Minimum-volatility robo-advisor

**[1st place · Portfolio B · University of Waterloo CFM 101 Case Competition · Fall 2026](https://uwaterloo.ca/computing-financial-management/news/cfm-101-case-competition-winners-fall-2026)**

Our four-person team built a Python application that constructed two portfolios from an unseen list of stocks. My role was to design and implement the stock selection and weight optimization for **Portfolio B**, a CAD 750,000 portfolio built to minimize the volatility of daily returns. Waterloo evaluated the portfolios over five trading days.

[Run the revised notebook](robo_advisor.ipynb) · [Review data preparation](data_prep.py) · [Inspect the Portfolio B holdings](snapshot/portfolio_b.csv) · [Check the saved portfolios](verify_snapshot.py)

## What changed when we adjusted the weights?

In the original team submission, changing the weights of the same 17 stocks lowered daily volatility by **about 13%**. The lower-risk allocation also earned a lower historical return.

| Historical measure | Optimized weights | Equal weights |
| --- | ---: | ---: |
| Daily volatility in CAD | **0.58%** | 0.67% |
| Full-period return in CAD | 16.78% | 22.34% |
| Holdings | 17 | 17 |

These figures come from the saved in-sample run covering October 2025 through September 2026. The relative reduction uses the displayed values, (0.67 − 0.58) / 0.67. Holding the stock list fixed isolates the effect of weighting. The competition used a separate stock universe, and Waterloo reports the ranking without a volatility figure.

## How I built Portfolio B

1. **Choose candidates.** Start with the lowest-variance stock. Add the stock with the lowest covariance with the current equally weighted basket. Recompute the basket after each addition until it contains 20 names.
2. **Generate starting weights.** The example run tested five allocations. One used equal weights. Each of the other four put a different group of five stocks at the 15% cap and spread the remaining capital across the other names.
3. **Search for lower volatility.** For each start, test transfers between pairs of stocks. Reduce the step from 5 to 1, 0.5 and finally 0.1 percentage points as improvements stall. Reject allocations with short positions, fewer than 10 or more than 20 holdings, more than 15% in one stock or more than 40% in one sector.
4. **Choose the best run.** Keep the lowest sample standard deviation found across the starts. Drop zero-weight positions before sizing trades. The saved run screened 35 eligible stocks, selected 20 candidates and retained 17 holdings across seven sectors.

The five starts all finished near 0.579% daily volatility. That agreement is useful evidence about this run, but the search can miss better stock combinations. The selection step only passes one 20-stock basket to the optimizer. A useful next test would compare the strategy with equal weights on rolling, unseen periods.

## Data preparation after the competition

The [revised notebook](robo_advisor.ipynb) calls [data_prep.py](data_prep.py) before either client selects stocks. The saved results above belong to the original run. Revised results depend on provider data and the optimizer’s starting weights.

- **Input quality.** Normalize case and surrounding whitespace, keep the first occurrence of each symbol, and report duplicates. The current CSV has 64 entries and 59 distinct symbols before eligibility screening. The archived run used a [different input file](snapshot/original_tickers.csv).
- **Eligibility.** Require a US or Canadian equity quoted in CAD or USD with a sector label. Record symbol-level errors and continue screening. Count distinct dates with valid closes and nonnegative volume. Only months with at least 18 such days enter the average daily volume test of 5,000 shares.
- **Historical prices.** Use adjusted closes from October 2025 through September 2026. Convert USD prices using the same day’s CADUSD=X quote and keep shared observation dates. Inspect the dates before interpreting the comparison, since an incomplete history can shorten the common sample.
- **Trade valuation.** Use unadjusted closing prices and FX rates on November 27, 2026, the purchase date configured in the original notebook. Missing purchase quotes produce an explicit error to avoid substituting current prices. Both clients share the same quote cache.
- **Portfolio checks.** Validate unique symbols against the screened universe and reuse its sector labels. Portfolio A ranks on positive momentum. Portfolio B passes the full candidate basket to its weight search.

## Buying fractional shares after fees

[Trading rules](trading_rules.json) specify both budgets, the purchase date and the fee schedule. Each client buys a stock once. For each order, the fee is the smaller of USD 2.15 and USD 0.001 times the fractional share count. The cap applies at 2,150 shares. A CAD listing also incurs a USD fee. The notebook converts every fee to CAD using the same purchase-day exchange rate.

The [allocation routine](fees.py) uses bisection to find how much capital can go into the stocks. For every trial, it recomputes fractional shares and per-stock fees while holding the target weights constant. It keeps the highest feasible trial and checks that the remaining cash is below one cent. Only the displayed figures are rounded. The notebook shows separate fee tables and exports fixed share counts, with no rebalancing or dividend credits during the competition.

| Original basket | Old cash reserve left after fees | Cash left after resizing |
| --- | ---: | ---: |
| A | CAD 52.44 | Under CAD 0.01 |
| B | CAD 41.86 | Under CAD 0.01 |

This comparison uses the archived holdings with prices and FX inferred from the rounded snapshot values. It isolates the effect of the sizing change. A new run on the current CSV can select different stocks.

## Team contributions

| Contributor | Work on the shared application |
| --- | --- |
| [Mark (Duong Hoang Dai)](https://github.com/duonghoangdai112) | Portfolio B covariance selection, constrained weight search, multiple starts and shared data preparation |
| [Ishandeep](https://github.com/ishandeepk) | Portfolio A growth strategy, market data, portfolio outputs and final integration |
| [Samarth](https://github.com/samarthx22) | Eligibility screening, equal-weight comparisons and portfolio validation |
| [Alice](https://github.com/AliceZhang1112) | Transaction fees and alternative strategies for Portfolio B |

### AI Assistance
The original competition code was designed and implemented by our team without the help of AI.

After the competition, AI assistance was used to strengthen stock eligibility
checks and portfolio validation. The original stock selection and all portfolio
optimization algorithms remain unchanged.

## Review or run the project

**Offline review.** Open the notebook on GitHub or run the following command with Python 3.9 or later. It uses only the standard library.

```bash
python verify_snapshot.py
```

The checker verifies both saved portfolios against the archived ticker list, position and sector limits, displayed weights and budgets. It recomputes fees from share counts and resizes each basket. It does not fetch prices or recompute the historical return series.

**Tests and live run.** The [data tests](tests/test_data_prep.py) and [fee tests](tests/test_fees.py) use offline fixtures. The notebook requires network access. In a fresh Python environment, run these commands from the repository root.

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m jupyter lab robo_advisor.ipynb
```

Run the cells in order with [Tickers.csv](Tickers.csv) beside the notebook. The file contains one symbol per line, without a header. The notebook retrieves market data through yfinance and writes two local share-count CSVs. Allow time for the pairwise search. Provider revisions, data availability, sector classifications and unseeded starts can change the result. The [growth](snapshot/portfolio_a.csv) and [low-volatility](snapshot/portfolio_b.csv) snapshots preserve the original example for comparison.
