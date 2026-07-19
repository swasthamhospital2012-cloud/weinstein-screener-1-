# Weinstein Stage Analysis Screener — NSE (India)

## Purpose
A local Python-powered tool that screens NSE-listed stocks using Stan Weinstein's
Stage Analysis methodology (30-week EMA based), and displays results on a
near-real-time web UI. Not a broker-integrated auto-trader — this tool identifies
and ranks candidates; the user places GTT orders manually.

## Core Methodology — Stan Weinstein Stage Analysis

### The Process (Forest → Tree, top-down)
1. Check the major trend of the overall market (Nifty 50 / Nifty 500). Only look
   for buys when the market itself is in a Stage 2 uptrend.
2. Identify the few strongest sectors/groups technically (relative strength vs
   the broad market).
3. Build a list of stocks from those strong sectors that show a qualifying base
   formation.
4. Narrow the list — discard stocks with overhead resistance nearby.
5. Narrow further by relative strength (stock vs market, stock vs sector).
6. Record the exact breakout price needed for each remaining stock.
7. (Manual, outside this tool) GTT buy order for half position on breakout.
8. (Manual) Add second half on a volume-confirmed pullback to the breakout point.
9. (Manual) Sell on first rally if breakout volume was weak; dump immediately if
   price falls back below the breakout point.

### Quality of Base (Stage 1 / continuation base)
- Bigger base → bigger potential reward.
- Less overhead resistance → better.
- Favorable patterns: inverse head & shoulders, rounding bottom, double bottom,
  cup & handle.
- Volatility Contraction Pattern (VCP) present.
- Overall volume should contract while base-building.
- Right side of base: more up-volume (green) bars than down-volume (red) bars.

### BUY — ALL conditions must be true
1. Stock is in Stage 2 (uptrend).
2. Price above 30-week MA (EMA).
3. 30-week MA is rising (upsloping).
4. Breakout above defined resistance.
5. Volume expansion on breakout.
6. Strong relative strength (vs Nifty 500 and vs sector).
7. Sector is outperforming the broad market.

Any single condition missing → NOT a buy candidate.

### AVOID
- Below 30-week MA.
- MA falling.
- "Cheap looking" stock (low price ≠ value in this system).
- Positive news arriving after a large run-up (Stage 3 distribution risk).
- Stage 3 (topping) or Stage 4 (declining) stocks.

### SELL — trigger immediately on any of
1. Price falls below 30-week MA.
2. MA turns downward.
3. Stock transitions Stage 3 → Stage 4.
4. Stop-loss hit (8–15% below entry, exact % configurable per trade).
5. Breakdown on expanding volume.

## Stage Definitions (operationalized for the screener)
- **Stage 1 (Basing)**: price chops sideways around a flattish 30-week MA;
  MA slope near zero.
- **Stage 2 (Advancing)**: price > 30-week MA, MA sloping up, stock making
  higher highs/higher lows — the only stage we buy in.
- **Stage 3 (Topping)**: price whipsaws around a flattening/rolling-over MA
  after a Stage 2 advance.
- **Stage 4 (Declining)**: price < 30-week MA, MA sloping down.

## Architecture Decision
Given the user's general preference for web-based tools over raw Python scripts
(see stored tool-preferences), this project is a **Python backend + browser UI**:
- Python (yfinance, pandas) does the heavy lifting: data fetch, EMA calc,
  stage classification, relative strength, base-pattern detection.
- Results are served to a local web page that auto-refreshes — giving a
  "near real-time" experience without requiring the user to touch Python
  directly after setup.
- Two viable implementations were considered: (a) Flask/FastAPI + static HTML/JS
  polling a JSON endpoint, or (b) Streamlit. Final choice pending user input
  (see open questions logged in chat).

## Known Constraints / Honesty Notes
- yfinance data for NSE (.NS tickers) is **end-of-day / delayed**, not
  tick-level real-time. "Near real-time" in this context means: the UI
  refreshes automatically (e.g. every N minutes) and reflects the latest
  data yfinance has, which during market hours is typically delayed
  (commonly ~15 min, sometimes more depending on Yahoo's feed) and end-of-day
  once markets close. This is a data-source limitation, not a bug.
- yfinance's `sector`/`industry` fields for Indian equities are inconsistent —
  the project needs an explicit NSE sector/industry mapping (e.g. NSE indices
  constituents) rather than relying solely on yfinance metadata.
- This tool does NOT place orders. GTT order placement remains a manual,
  user-executed step per THE PROCESS step 7.

## Decisions (confirmed by user)
- Universe: all NSE-listed equities (~2000+), pulled from NSE's EQUITY_L.csv.
- Refresh: once-daily EOD run (batch job) + Streamlit dashboard reads cached
  results; manual "Run Screener Now" button also provided.
- Tech stack: Streamlit.
- Relative strength benchmark: Nifty 500 (market) AND the stock's sector index.
- Port: Streamlit default **8501** (`streamlit run app.py --server.port 8501`).

## Status
- [x] Confirm stock universe (Nifty 500 / F&O list / custom)
- [x] Confirm tech stack for UI (Flask+HTML/JS vs Streamlit) and refresh interval
- [x] Confirm relative strength benchmark(s)
- [ ] Build sector/industry mapping for NSE
- [ ] Build data fetch + EMA/stage classification module
- [ ] Build base-pattern detection (VCP, cup&handle, double bottom, etc.)
- [ ] Build relative strength ranking
- [ ] Build breakout price + volume-confirmation logic
- [ ] Build web UI with auto-refresh
- [ ] Wire up end-to-end, choose port, document run steps
