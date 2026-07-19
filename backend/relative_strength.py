"""
Relative Strength scoring: stock vs Nifty 500 (market) and stock vs its
sector index, per THE PROCESS step 5.

Method: weighted blend of the stock's excess return over the benchmark
across multiple lookback windows (13/26/52 weeks), similar in spirit to an
IBD-style RS Rating but computed directly rather than percentile-ranked
against a fixed universe size. Cross-sectional percentile ranking against
the actual scanned universe is applied afterward in screener.py.
"""
import numpy as np
import pandas as pd

from backend import config


def _pct_return(close: pd.Series, weeks: int) -> float:
    if len(close) <= weeks:
        return np.nan
    start = close.iloc[-weeks - 1]
    end = close.iloc[-1]
    if start <= 0:
        return np.nan
    return (end / start) - 1.0


def compute_rs_score(stock_df: pd.DataFrame, benchmark_df: pd.DataFrame) -> dict:
    """
    Returns a dict with per-window excess returns and a single blended
    RS score (excess return of stock over benchmark, weighted by recency).
    """
    if stock_df.empty or benchmark_df.empty:
        return {"rs_score": np.nan}

    result = {}
    weighted_sum = 0.0
    weight_total = 0.0
    for label, weeks in config.RS_LOOKBACKS_WEEKS.items():
        stock_ret = _pct_return(stock_df["Close"], weeks)
        bench_ret = _pct_return(benchmark_df["Close"], weeks)
        if pd.isna(stock_ret) or pd.isna(bench_ret):
            result[f"excess_return_{label}"] = np.nan
            continue
        excess = stock_ret - bench_ret
        result[f"excess_return_{label}"] = round(excess * 100, 2)
        w = config.RS_WEIGHTS.get(label, 0)
        weighted_sum += excess * w
        weight_total += w

    result["rs_score"] = round((weighted_sum / weight_total) * 100, 2) if weight_total > 0 else np.nan
    return result


def rank_universe_by_rs(rs_scores: pd.Series) -> pd.Series:
    """Cross-sectional percentile rank (0-100, higher = stronger) of RS
    scores across the currently scanned universe."""
    return rs_scores.rank(pct=True) * 100
