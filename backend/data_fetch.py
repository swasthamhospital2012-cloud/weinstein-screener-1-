"""
Batched, cached weekly OHLCV fetching via yfinance for the whole NSE universe.

Design notes:
- yfinance is happiest fetching many tickers at once (yf.download with a
  ticker list) rather than one Ticker() object per stock — for ~2000 symbols
  we chunk into batches (config.BATCH_SIZE) to keep each call reasonable.
- Weekly bars are cached per-symbol as parquet under data/cache/. A cache
  hit is honored for CACHE_MAX_AGE_HOURS, matching the once-daily EOD
  refresh cadence this project runs on — re-running the screener twice in
  the same day won't re-hit the network for unchanged data.
"""
import logging
import os
import time

import pandas as pd
import yfinance as yf

from backend import config

logger = logging.getLogger("weinstein.data_fetch")


def _cache_path(ticker: str) -> str:
    safe = ticker.replace("^", "_INDEX_").replace(".", "_")
    return os.path.join(config.CACHE_DIR, f"{safe}.parquet")


def _is_cache_fresh(path: str) -> bool:
    if not os.path.exists(path):
        return False
    age_hours = (time.time() - os.path.getmtime(path)) / 3600
    return age_hours < config.CACHE_MAX_AGE_HOURS


def get_weekly_history(ticker: str, force_refresh: bool = False) -> pd.DataFrame:
    """Fetch (or load from cache) weekly OHLCV for a single ticker."""
    path = _cache_path(ticker)
    if not force_refresh and _is_cache_fresh(path):
        try:
            return pd.read_parquet(path)
        except Exception:
            pass  # fall through to re-fetch on any read error

    df = yf.download(
        ticker,
        period=config.HISTORY_PERIOD,
        interval=config.WEEKLY_INTERVAL,
        progress=False,
        auto_adjust=True,
        threads=False,
    )
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.dropna(how="all")
    if not df.empty:
        df.to_parquet(path)
    return df


def get_weekly_history_batch(tickers: list, force_refresh: bool = False,
                              progress_callback=None) -> dict:
    """
    Fetch weekly OHLCV for many tickers efficiently, returning
    {ticker: DataFrame}. Uses cache where possible; only network-fetches
    the tickers that are missing/stale, in batches.

    progress_callback(done, total) is called after each batch if provided —
    used by the Streamlit UI to show a live progress bar during the EOD run.
    """
    results = {}
    to_fetch = []
    for t in tickers:
        path = _cache_path(t)
        if not force_refresh and _is_cache_fresh(path):
            try:
                results[t] = pd.read_parquet(path)
                continue
            except Exception:
                pass
        to_fetch.append(t)

    total_batches = max(1, (len(to_fetch) + config.BATCH_SIZE - 1) // config.BATCH_SIZE)
    for i in range(0, len(to_fetch), config.BATCH_SIZE):
        batch = to_fetch[i:i + config.BATCH_SIZE]
        try:
            data = yf.download(
                batch,
                period=config.HISTORY_PERIOD,
                interval=config.WEEKLY_INTERVAL,
                progress=False,
                auto_adjust=True,
                group_by="ticker",
                threads=True,
            )
        except Exception as e:
            logger.warning("Batch download failed for batch starting at %d (%s). "
                            "Falling back to per-ticker fetch for this batch.", i, e)
            data = None

        for t in batch:
            try:
                if data is not None and isinstance(data.columns, pd.MultiIndex) and t in data.columns.get_level_values(0):
                    sub = data[t].dropna(how="all")
                elif data is not None and len(batch) == 1:
                    sub = data.dropna(how="all")
                else:
                    sub = pd.DataFrame()

                if sub.empty:
                    sub = get_weekly_history(t, force_refresh=force_refresh)

                if not sub.empty:
                    sub.to_parquet(_cache_path(t))
                    results[t] = sub
            except Exception as e:
                logger.warning("Could not fetch %s: %s", t, e)

        if progress_callback:
            batch_num = i // config.BATCH_SIZE + 1
            progress_callback(batch_num, total_batches)

    return results


def get_benchmark_history(ticker: str, fallback_ticker: str = None,
                           force_refresh: bool = False) -> pd.DataFrame:
    """Fetch a benchmark/index series, with an optional fallback ticker if
    the primary one is unavailable on Yahoo (common for niche NSE sector
    indices)."""
    df = get_weekly_history(ticker, force_refresh=force_refresh)
    if df.empty and fallback_ticker:
        logger.warning("Benchmark %s returned no data, trying fallback %s.", ticker, fallback_ticker)
        df = get_weekly_history(fallback_ticker, force_refresh=force_refresh)
    return df
