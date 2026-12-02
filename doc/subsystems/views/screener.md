# View: Market Screener (`/screener`)

**Status**: implemented (BE 0.39.0 / FE 0.45.0).
**Source** (planned): `frontend/src/routes/screener/+page.svelte`,
`lib/components/modals/StockAnalysisModal.svelte`,
`lib/components/Sparkline.svelte`.

Design record: `doc/plans/market_screener.md`. UC-64 to UC-66.

## Layout

```text
Market Screener                              [Refresh fundamentals]  Native currencies

+----------------+----------------+----------------+----------------+
| Market assets  | Analysed       | Below fair     | Average score  |
| 12             | 9              | value 4        | 5.4 / 8        |
+----------------+----------------+----------------+----------------+

[ Search ] [ Type: All ] [ Held only ] [ Analysed only ] [ Verdict: All ]

Ticker / Name      Type   Held  Price   Fair value  Margin   P/E   ROE    Score  Trend    Verdict
AAPL  Apple Inc.   STOCK  Held  250.00  280.00      +10.7%   30    150%   5/8    Growing  Good
MSFT  Microsoft    STOCK  -     420.00  450.00      +6.7%    35    30%    5/8    Stable   Fair
VOO   Vanguard     ETF    Held  --      --          --       --    --     --     --       Not analysed
```

Below 900px the summary cards stack, the filters wrap, and the table scrolls
horizontally.

## Data

- `GET /market/screener` — summary counts and one item per market asset.
- `GET /market/screener/{market_code}` — the detail.
- `POST /market/sync-fundamentals` — bulk or per-asset refresh.

The page does not apply the global display currency. The asset currency is shown
next to the monetary values. The Held badge is profile-specific.

## Summary cards

| Card | Value |
|---|---|
| Market assets | Number of rows in the watchlist |
| Analysed | Stocks with cached fundamentals |
| Below fair value | Items with a positive margin of safety |
| Average score | Mean checklist score of the analysed stocks |

## Filters and sort

- Search by ticker or name.
- Type filter: All, Stock, ETF, ETC, Fund, Index fund, Crypto, Other.
- Held only.
- Analysed only.
- Verdict filter: All, Strong, Good, Fair, Weak, Insufficient, Not analysed.
- Sortable columns. Default: score descending, then margin of safety.

## Table

| Column | Content |
|---|---|
| Ticker / Name | Ticker and company name |
| Type | Asset type badge |
| Held | Profile open position badge |
| Price | Latest price, native currency |
| Fair value | Intrinsic value, or `—` |
| Margin | Discount to fair value |
| P/E | Trailing P/E |
| ROE | Return on equity |
| Score | Passed / available criteria |
| Trend | Overall five-year trend |
| Verdict | Checklist verdict |

Non-stock assets and stocks without fundamentals show `—` in the analysis
columns, with *Not analysed* or *Not fetched* in the verdict.

## Detail modal

```text
Apple Inc.  AAPL                         STOCK · USD · Held
Price 120.00   Fair value 142.50   Margin of safety +15.8%

+-- Fundamentals -------------------------------------------+
| Market cap 30.0B   P/E 24.0   Forward P/E 18.0   P/B 4.8 |
| ROE 20%   ROIC 15%   Debt/equity 30%                     |
| Net margin 12%   Revenue growth 8%   Earnings growth 10% |
| FCF 5.0B   Dividend yield 1.0%   Payout 20%   Beta 1.1   |
| 52-week 100.00 - 130.00   Analyst target 135.00          |
+----------------------------------------------------------+

+-- Fair value ---------------------------------------------+
| EPS 5.00   Growth 10.0%   Formula EPS x (8.5 + 2 x G x 100)|
| Fair value 142.50   Price 120.00   Margin of safety 15.8%  |
+-----------------------------------------------------------+

+-- Buffett-style checklist --------------------------------+
| ROE >= 15%             20.0%   Pass                        |
| ROIC >= 12%            15.0%   Pass                        |
| Debt/equity <= 50%     30.0%   Pass                        |
| Net margin >= 10%      12.0%   Pass                        |
| FCF > 0                5.0B    Pass                        |
| Growth > 0             8.0% / 10.0%  Pass                  |
| Margin of safety >= 25% 15.8%  Fail                        |
| Forward P/E <= 20      18.0    Pass                        |
| Score 7 / 8 · Strong                                      |
+-----------------------------------------------------------+

+-- Five-year trends ---------------------------------------+
| Metric          FY21  FY22  FY23  FY24  FY25  CAGR / D  Trend     |
| Revenue         100   112   126   139   154   +11.4%    Growing   |
| Net income       12    14    15    18    21   +15.0%    Growing   |
| Free cash flow    9    11    12    15    18   +18.9%    Growing   |
| Net margin     12.0% 12.5% 11.9% 12.9% 13.6%  +1.6 pp   Stable    |
| ROE            18.0% 19.0% 18.5% 20.0% 21.0%  +3.0 pp   Improving |
| Overall: Growing                                           |
+-----------------------------------------------------------+

Fetched 01/12/2026 · Price from 02/12/2026 · [Refresh this asset]
Educational analysis, not investment advice.
```

- The checklist shows value, threshold and pass/fail/unknown.
- The trends table shows a small sparkline per row.
- Monetary values are masked in privacy mode. Percentages and sparklines stay
  visible.
- The modal offers a per-asset refresh.

## Behaviour

- **Load**: the page reads the cache. It never syncs on open.
- **Refresh fundamentals**: calls the bulk sync with the 7-day freshness window.
  The button shows a spinner. The page reloads after the response.
- **Refresh this asset**: calls the sync with one `market_code`.
- **Refresh summary**: after a sync, the page reports updated, skipped and failed
  items. A circuit-open response shows a warning and keeps the cache.
- **Stale**: a payload older than 7 days shows a stale badge. The data stays
  visible.
- **Not fetched**: a stock with no payload shows *Not fetched* and is included in
  the next refresh.
- **Privacy**: monetary values are masked; ratios and percentages stay visible.
- **Error**: an API failure shows an error card with Retry. Cached rows stay
  visible when the screener request itself succeeds.

## Edge cases

| Case | Behaviour |
|---|---|
| Empty watchlist | Empty state with a link to Market Assets. |
| No fundamentals | *Not fetched*; the refresh fetches it. |
| Stale fundamentals | Badge with the fetch date; keep the cache. |
| Circuit open | Warning; keep cached data; the refresh reports the state. |
| Non-stock asset | *Not analysed*; the analysis columns are empty. |
| No price | Use `info.currentPrice`; if none, show `—`. |
| Fair value unavailable | Show `—` and the reason in the detail. |
| Fewer than three trend years | Trend shows *Insufficient*. |
| Privacy mode | Amounts masked; ratios and sparklines visible. |
| Display currency | The page keeps native currencies. |
| Profile switch | The watchlist stays; the Held badge changes with the profile. |

## Out of scope

- Whole-market discovery.
- ETF, fund and crypto fundamentals.
- Top picks or a ranking model.
- Automatic refresh on page open.
- Display-currency conversion of per-share values.
- Intraday analysis or price prediction.
