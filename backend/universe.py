"""
Builds the tradable universe: the full list of NSE-listed equities, and a
Symbol -> Sector map derived from NSE's published sectoral index constituent
lists. Stocks not covered by any sectoral index fall back to yfinance's
`sector`/`industry` metadata (fetched lazily, only for stocks that survive
early filtering, to avoid ~2000 slow metadata calls up front).
"""
import io
import logging
import os
import time

import pandas as pd
import requests

from backend import config

logger = logging.getLogger("weinstein.universe")

# NSE's site blocks requests without browser-like headers.
_HEADERS = {
       "User-Agent": (
           "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
       ),
       "Accept": "text/csv,application/csv,*/*",
       "Accept-Language": "en-US,en;q=0.9",
       "Referer": "https://www.nseindia.com/market-data/securities-available-for-trading",
   }


   def _get_with_nse_session(url: str) -> requests.Response:
       """NSE requires a warmed-up session (visit homepage first to get cookies)
       before archive/CSV endpoints will respond. Falls back to a plain
       unauthenticated request if the session warm-up itself fails (some
       cloud egress paths can't reach the homepage but can reach the CSV
       endpoint directly)."""
       try:
           session = requests.Session()
           session.headers.update(_HEADERS)
           session.get("https://www.nseindia.com", timeout=10)
           time.sleep(0.5)
           resp = session.get(url, timeout=15)
           resp.raise_for_status()
           return resp
       except Exception:
           resp = requests.get(url, headers=_HEADERS, timeout=15)
           resp.raise_for_status()
           return resp


def fetch_nse_equity_list(force_refresh: bool = False) -> pd.DataFrame:
    """
    Returns a DataFrame with columns: SYMBOL, NAME, SERIES, YF_TICKER.
    Only SERIES == 'EQ' (main board equity, excludes SME/ETFs/etc.) is kept.
    Falls back to the last cached CSV if the live NSE fetch fails.
    """
    if not force_refresh and os.path.exists(config.NSE_EQUITY_LIST_CACHE):
        age_hours = (time.time() - os.path.getmtime(config.NSE_EQUITY_LIST_CACHE)) / 3600
        if age_hours < config.CACHE_MAX_AGE_HOURS:
            df = pd.read_csv(config.NSE_EQUITY_LIST_CACHE)
            logger.info("Using cached NSE equity list (%d symbols, %.1fh old).", len(df), age_hours)
            return df

    try:
        resp = _get_with_nse_session(config.NSE_EQUITY_LIST_URL)
        df = pd.read_csv(io.StringIO(resp.text))
        df.columns = [c.strip() for c in df.columns]
        df = df[df["SERIES"].str.strip() == "EQ"].copy()
        df["SYMBOL"] = df["SYMBOL"].str.strip()
        df["NAME"] = df.get("NAME OF COMPANY", df.get("NAME", "")).astype(str).str.strip()
        df["YF_TICKER"] = df["SYMBOL"] + ".NS"
        df = df[["SYMBOL", "NAME", "SERIES", "YF_TICKER"]].drop_duplicates("SYMBOL")
        df.to_csv(config.NSE_EQUITY_LIST_CACHE, index=False)
        logger.info("Fetched fresh NSE equity list: %d symbols.", len(df))
        return df
    except Exception as e:
        logger.warning("Live NSE equity list fetch failed (%s).", e)
        if os.path.exists(config.NSE_EQUITY_LIST_CACHE):
            logger.warning("Falling back to stale cached equity list.")
            return pd.read_csv(config.NSE_EQUITY_LIST_CACHE)
        raise RuntimeError(
            "Could not fetch the NSE equity list and no cached copy exists. "
            "NSE's archive endpoints sometimes block automated/cloud requests — "
            "if this keeps failing, manually download "
            f"{config.NSE_EQUITY_LIST_URL} and save it to {config.NSE_EQUITY_LIST_CACHE}."
        ) from e


def fetch_sector_map(force_refresh: bool = False) -> pd.DataFrame:
    """
    Returns a DataFrame with columns: SYMBOL, SECTOR — built from NSE's
    published sectoral index constituent CSVs. A symbol belonging to more
    than one sector index keeps the first match. Symbols not covered by any
    sector index are simply absent (handled downstream with an
    'Unmapped' fallback).
    """
    cache_path = os.path.join(config.DATA_DIR, "sector_map.csv")
    if not force_refresh and os.path.exists(cache_path):
        age_hours = (time.time() - os.path.getmtime(cache_path)) / 3600
        if age_hours < config.CACHE_MAX_AGE_HOURS:
            return pd.read_csv(cache_path)

    rows = []
    for sector_name, url in config.SECTOR_INDEX_FILES.items():
        try:
            resp = requests.get(url, headers=_HEADERS, timeout=15)
            resp.raise_for_status()
            df = pd.read_csv(io.StringIO(resp.text))
            symbol_col = next((c for c in df.columns if c.strip().lower() == "symbol"), None)
            if symbol_col is None:
                logger.warning("No SYMBOL column in %s constituent file; skipping.", sector_name)
                continue
            for sym in df[symbol_col].dropna().astype(str).str.strip():
                rows.append({"SYMBOL": sym, "SECTOR": sector_name})
        except Exception as e:
            logger.warning("Could not fetch sector list for %s (%s). Skipping.", sector_name, e)

    if not rows:
        if os.path.exists(cache_path):
            logger.warning("All sector fetches failed; using stale cached sector map.")
            return pd.read_csv(cache_path)
        logger.warning("No sector data available; sector map will be empty. "
                        "Stocks will fall back to yfinance sector metadata.")
        return pd.DataFrame(columns=["SYMBOL", "SECTOR"])

    sector_df = pd.DataFrame(rows).drop_duplicates("SYMBOL", keep="first")
    sector_df.to_csv(cache_path, index=False)
    return sector_df


def build_universe(force_refresh: bool = False) -> pd.DataFrame:
    """
    Full universe table: SYMBOL, NAME, YF_TICKER, SECTOR (may be 'Unmapped').
    """
    equities = fetch_nse_equity_list(force_refresh=force_refresh)
    sectors = fetch_sector_map(force_refresh=force_refresh)
    merged = equities.merge(sectors, on="SYMBOL", how="left")
    merged["SECTOR"] = merged["SECTOR"].fillna("Unmapped")
    return merged
