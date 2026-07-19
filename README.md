# Weinstein Stage Analysis — NSE Screener

A Python screener that scans **all NSE-listed equities (~2000+)** using Stan
Weinstein's Stage Analysis (30-week EMA), following THE PROCESS top-down:
market trend → strong sectors → base-formation candidates → overhead
resistance filter → relative strength → breakout price. Results are shown
on a Streamlit web dashboard.

## 1. Setup

```bash
cd weinstein-screener
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

## 2. Run the daily screen

NSE/yfinance data is **end-of-day** — this is designed as a once-a-day job,
run after market close (e.g. 16:30–18:00 IST):

```bash
python run_screener.py
```

First run scans the full universe (~2000 stocks) and will take a while
(rate-limited batched downloads). Subsequent same-day runs reuse the cache
and are fast. Use `--force-refresh` to ignore the cache.

To automate it, schedule this via cron (Linux/Mac) or Task Scheduler
(Windows), e.g. cron entry for 17:00 IST every weekday:
```
0 17 * * 1-5 cd /path/to/weinstein-screener && ./venv/bin/python run_screener.py
```

## 3. Launch the dashboard

```bash
streamlit run app.py --server.port 8501
```

Open **http://localhost:8501** in your browser. The dashboard also has a
**"Run Screener Now"** button in the sidebar if you'd rather trigger a run
from the UI instead of the CLI/cron.

## What "near real-time" means here

yfinance's NSE (`.NS`) data is not tick-level live data — it's end-of-day
(and often delayed intraday). "Near real-time" in this project means: the
dashboard reflects the most recent completed run and updates as soon as
that run finishes, refreshed once daily. It is **not** a live intraday
feed. If you need true intraday data you'd need a paid broker/data API
(Zerodha Kite Connect, Upstox, TrueData, etc.) — out of scope here since
you asked for yfinance specifically.

## What this tool does and does not do

- ✅ Screens the full NSE universe against Weinstein's Stage 2 buy rules
- ✅ Ranks sectors, detects base patterns (rounding bottom, double bottom,
  cup & handle, inverse H&S — heuristic pattern matching), checks volume
  contraction/expansion, computes relative strength vs Nifty 500 and vs
  sector, and prints the exact breakout price for each candidate
- ✅ Includes a sell-rule checker for positions you already hold
- ❌ Does **not** place GTT orders or connect to any broker — steps 7-9 of
  THE PROCESS (GTT order, pullback add, volume-failure exit) remain manual
  actions you take yourself, informed by this tool's output

## Project layout

```
backend/
  config.py            all tunable thresholds
  universe.py           NSE equity list + sector mapping
  data_fetch.py          batched/cached yfinance weekly OHLCV
  stage_analysis.py      30w EMA, stage classification, base/VCP detection, breakout logic
  relative_strength.py   RS vs market/sector
  market_trend.py         THE PROCESS step 1
  sector_strength.py      THE PROCESS step 2
  screener.py             orchestrates steps 1-6, persists results
run_screener.py         CLI entry point (daily EOD run)
app.py                  Streamlit dashboard
data/                   cache + results (auto-created)
logs/                   run logs
CLAUDE.md               full spec / methodology this project encodes
```

## Known limitations / honesty notes

- NSE's `EQUITY_L.csv` and NIFTY sector-index constituent endpoints
  sometimes block automated requests (bot-detection). The code retries
  with browser-like headers and falls back to the last cached copy — if
  both fail on a fresh machine with no cache yet, you may need to
  manually download `EQUITY_L.csv` from the NSE archives once.
- Base-pattern classification (cup & handle, double bottom, etc.) and
  Stage 3 detection are systematic **heuristics**, not a substitute for
  visually reading a chart — treat the `base_pattern` field as a
  starting point for your own confirmation, not gospel.
- yfinance's `sector`/`industry` metadata for Indian stocks is unreliable,
  so sector mapping instead uses NSE's own published sectoral index
  constituent lists; stocks outside all sectoral indices are labeled
  "Unmapped" and won't be picked up by the sector-strength filter.
