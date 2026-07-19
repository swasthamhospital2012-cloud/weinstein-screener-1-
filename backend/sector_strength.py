"""
THE PROCESS — Step 2: Uncover the few strong sectors/groups that look best
technically. Ranks each NSE sectoral index by its own Stage/RS-vs-market
profile, and returns the top N.
"""
import logging

import pandas as pd

from backend import config, data_fetch, relative_strength, stage_analysis

logger = logging.getLogger("weinstein.sector_strength")


def rank_sectors(market_df: pd.DataFrame) -> pd.DataFrame:
    """
    Returns a DataFrame: Sector, Stage, RS_Score, Slope, IsUptrend —
    sorted strongest-first. Only sectors currently in Stage 2 with
    positive RS vs the market are considered "strong" for step 3.
    """
    rows = []
    for sector_name, yf_ticker in config.SECTOR_INDEX_YF_TICKERS.items():
        df = data_fetch.get_benchmark_history(yf_ticker)
        if df.empty:
            logger.info("No data for sector index %s (%s); skipping from ranking.", sector_name, yf_ticker)
            continue

        stage_info = stage_analysis.classify_stage(df)
        rs = relative_strength.compute_rs_score(df, market_df)

        rows.append({
            "Sector": sector_name,
            "Stage": stage_info["stage"],
            "Slope": stage_info.get("slope"),
            "RS_Score": rs.get("rs_score"),
            "IsUptrend": stage_info["stage"] == 2,
        })

    if not rows:
        return pd.DataFrame(columns=["Sector", "Stage", "Slope", "RS_Score", "IsUptrend"])

    df_out = pd.DataFrame(rows)
    df_out = df_out.sort_values(["IsUptrend", "RS_Score"], ascending=[False, False]).reset_index(drop=True)
    df_out["Rank"] = df_out.index + 1
    return df_out


def top_sectors(ranked: pd.DataFrame, n: int = config.SECTOR_TOP_N) -> list:
    strong = ranked[ranked["IsUptrend"]]
    if strong.empty:
        # No sector is in a confirmed uptrend — return empty; screener.py
        # will surface this clearly rather than silently buying weak sectors.
        return []
    return strong.head(n)["Sector"].tolist()
