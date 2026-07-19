#!/usr/bin/env python3
"""
CLI entry point for the once-daily EOD Weinstein screener run.

Usage:
    python run_screener.py [--force-refresh]

Intended to be scheduled once per day after NSE close (e.g. via cron/Task
Scheduler around 16:30-18:00 IST, once yfinance's EOD bar for the day has
settled). The Streamlit UI (app.py) then reads the cached results —
you do not need this running in the background for the UI to work; run it,
let it finish, then open the dashboard.
"""
import argparse
import logging
import sys

from backend import screener

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("logs/screener.log"),
    ],
)


def _cli_progress(label, done, total):
    if total:
        pct = done / total * 100
        print(f"\r{label}: {done}/{total} ({pct:.0f}%)", end="", flush=True)
        if done >= total:
            print()
    else:
        print(f"{label}...")


def main():
    parser = argparse.ArgumentParser(description="Run the Weinstein NSE screener (THE PROCESS, steps 1-6).")
    parser.add_argument("--force-refresh", action="store_true",
                         help="Ignore cached data and re-fetch everything from NSE/Yahoo.")
    args = parser.parse_args()

    result = screener.run_full_screen(progress_callback=_cli_progress, force_refresh=args.force_refresh)

    print("\n" + "=" * 70)
    print(f"Run completed at {result['run_at']}")
    print(f"Market stage: {result['market']['stage']}  |  {result['market']['message']}")
    if result.get("gated"):
        print(f"GATED — {result['gate_reason']}")
    else:
        print(f"Strong sectors: {', '.join(result.get('strong_sectors', []))}")
        print(f"Universe scanned: {result.get('universe_scanned')}")
        print(f"Final candidates: {len(result['candidates'])}")
        for c in result["candidates"]:
            print(f"  {c['symbol']:15s} {c['sector']:25s} "
                  f"CMP={c['current_price']:<10} Breakout@{c['breakout_price_needed']:<10} "
                  f"RS%ile={c['rs_percentile_vs_market']:.0f} Base={c['base_pattern']}")
    print("=" * 70)
    print("Results saved to data/results/results_latest.json — open the Streamlit "
          "dashboard (streamlit run app.py) to view them.")


if __name__ == "__main__":
    main()
