"""
Orchestrates THE PROCESS, steps 1-6, end to end:

1. Market trend gate (market_trend.py)
2. Strong sector identification (sector_strength.py)
3. Base-formation candidates within those sectors (stage_analysis.py)
4. Discard candidates with nearby overhead resistance
5. Narrow by relative strength (relative_strength.py)
6. Record each survivor's exact breakout price

Steps 7-9 (GTT order placement, pullback add, volume-failure exit) are
manual actions the user takes in their broker — this tool surfaces the
data needed to execute them, it does not place orders.
"""
import datetime as dt
import json
import logging
import os

import pandas as pd

from backend import (config, data_fetch, market_trend, relative_strength,
                      sector_strength, stage_analysis, universe)

logger = logging.getLogger("weinstein.screener")


def run_full_screen(progress_callback=None, force_refresh=False) -> dict:
    """
    Runs the complete pipeline and returns a result dict, also persisted to
    data/results/results_latest.json (and a timestamped copy) for the
    Streamlit UI to read.

    progress_callback(stage_label: str, done: int, total: int) is optional,
    used by the UI to show live status during the run.
    """
    def _report(label, done=0, total=0):
        if progress_callback:
            progress_callback(label, done, total)
        logger.info("[%s] %d/%d", label, done, total)

    run_started = dt.datetime.now()

    # --- Step 1: Market trend gate ------------------------------------
    _report("Checking overall market trend")
    market = market_trend.get_market_trend()
    market_df = data_fetch.get_benchmark_history(
        config.MARKET_BENCHMARK_YF_TICKER,
        fallback_ticker=config.MARKET_BENCHMARK_FALLBACK_YF_TICKER,
        force_refresh=force_refresh,
    )

    if not market["market_is_buyable"]:
        result = {
            "run_at": run_started.isoformat(),
            "market": market,
            "sectors": [],
            "candidates": [],
            "gated": True,
            "gate_reason": market["message"],
        }
        _persist(result)
        return result

    # --- Step 2: Strong sectors ----------------------------------------
    _report("Ranking sectors by strength")
    sector_rank_df = sector_strength.rank_sectors(market_df)
    strong_sectors = sector_strength.top_sectors(sector_rank_df)

    if not strong_sectors:
        result = {
            "run_at": run_started.isoformat(),
            "market": market,
            "sectors": sector_rank_df.to_dict(orient="records"),
            "candidates": [],
            "gated": True,
            "gate_reason": "No sector is currently in a confirmed Stage 2 uptrend.",
        }
        _persist(result)
        return result

    # --- Build universe restricted to strong sectors --------------------
    _report("Building NSE universe")
    uni = universe.build_universe(force_refresh=force_refresh)
    uni = uni[uni["SECTOR"].isin(strong_sectors)].copy()
    tickers = uni["YF_TICKER"].tolist()
    logger.info("Scanning %d stocks across %d strong sectors: %s",
                len(tickers), len(strong_sectors), strong_sectors)

    # --- Fetch weekly history for the restricted universe ---------------
    _report(f"Fetching price history for {len(tickers)} stocks", 0, len(tickers))
    hist = data_fetch.get_weekly_history_batch(
        tickers, force_refresh=force_refresh,
        progress_callback=lambda done, total: _report(
            f"Fetching price history ({len(tickers)} stocks)", done, total)
    )

    # --- Sector benchmark series, needed for step 5 RS-vs-sector -------
    sector_hist = {}
    for sector in strong_sectors:
        yft = config.SECTOR_INDEX_YF_TICKERS.get(sector)
        if yft:
            sector_hist[sector] = data_fetch.get_benchmark_history(yft, force_refresh=force_refresh)

    # --- Steps 3 & 4: base formation + overhead resistance filter -------
    _report("Evaluating base formations", 0, len(hist))
    candidates = []
    for i, (ticker, df) in enumerate(hist.items(), start=1):
        row = uni[uni["YF_TICKER"] == ticker]
        if row.empty or df is None or len(df) < config.EMA_SPAN_WEEKS + 10:
            continue
        symbol = row.iloc[0]["SYMBOL"]
        sector = row.iloc[0]["SECTOR"]
        name = row.iloc[0]["NAME"]

        stage_info = stage_analysis.classify_stage(df)
        if stage_info["stage"] != 2:
            continue  # BUY RULE 1: must be Stage 2

        base = stage_analysis.detect_base(df)
        if not base:
            continue

        overhead = stage_analysis.check_overhead_resistance(df, base)
        if overhead["has_overhead_resistance"]:
            continue  # step 4: discard — resistance nearby

        breakout = stage_analysis.check_breakout(df, base)

        # Step 5: relative strength vs market and vs sector
        rs_market = relative_strength.compute_rs_score(df, market_df)
        sec_df = sector_hist.get(sector)
        rs_sector = relative_strength.compute_rs_score(df, sec_df) if sec_df is not None and not sec_df.empty else {"rs_score": None}

        candidates.append({
            "symbol": symbol,
            "name": name,
            "sector": sector,
            "stage": stage_info["stage"],
            "ma_slope_pct": round(stage_info["slope"] * 100, 2) if stage_info["slope"] == stage_info["slope"] else None,
            "current_price": breakout.get("current_price"),
            "ema30w": round(float(stage_info["ema30w"]), 2) if stage_info.get("ema30w") is not None else None,
            "base_length_weeks": base["base_length_weeks"],
            "base_range_pct": base["range_pct"],
            "base_pattern": base["pattern_guess"],
            "vcp": base["vcp"],
            "volume_contracted_in_base": base["volume_contracted"],
            "right_side_favorable_volume": base["right_side_favorable"],
            "resistance": base["resistance"],
            "support": base["support"],
            "breakout_price_needed": breakout.get("breakout_price_needed"),
            "distance_to_breakout_pct": breakout.get("distance_to_breakout_pct"),
            "breakout_now": breakout.get("breakout"),
            "volume_expansion_on_breakout": breakout.get("volume_expansion"),
            "rs_score_vs_market": rs_market.get("rs_score"),
            "rs_score_vs_sector": rs_sector.get("rs_score"),
            "suggested_stop_loss": stage_analysis.suggest_stop_loss(breakout.get("current_price") or 0),
        })

        if progress_callback and i % 25 == 0:
            _report("Evaluating base formations", i, len(hist))

    if not candidates:
        result = {
            "run_at": run_started.isoformat(),
            "market": market,
            "sectors": sector_rank_df.to_dict(orient="records"),
            "candidates": [],
            "gated": False,
            "gate_reason": "No stocks in the strong sectors currently qualify "
                            "(Stage 2 + valid base + no overhead resistance).",
        }
        _persist(result)
        return result

    cand_df = pd.DataFrame(candidates)

    # --- Step 5 (continued): cross-sectional RS percentile rank ---------
    cand_df["rs_percentile_vs_market"] = relative_strength.rank_universe_by_rs(
        cand_df["rs_score_vs_market"].fillna(cand_df["rs_score_vs_market"].min() if cand_df["rs_score_vs_market"].notna().any() else 0)
    )
    rs_cutoff = cand_df["rs_percentile_vs_market"].quantile(1 - config.RS_TOP_PERCENTILE)
    cand_df["strong_relative_strength"] = cand_df["rs_percentile_vs_market"] >= rs_cutoff

    final_df = cand_df[cand_df["strong_relative_strength"]].copy()
    final_df = final_df.sort_values(
        ["breakout_now", "rs_percentile_vs_market"], ascending=[False, False]
    ).reset_index(drop=True)

    result = {
        "run_at": run_started.isoformat(),
        "market": market,
        "sectors": sector_rank_df.to_dict(orient="records"),
        "strong_sectors": strong_sectors,
        "universe_scanned": len(tickers),
        "candidates_before_rs_filter": len(cand_df),
        "candidates": final_df.to_dict(orient="records"),
        "gated": False,
        "gate_reason": None,
    }
    _persist(result)
    _report("Done", len(hist), len(hist))
    return result


def _persist(result: dict):
    latest_path = os.path.join(config.RESULTS_DIR, "results_latest.json")
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    ts_path = os.path.join(config.RESULTS_DIR, f"results_{ts}.json")
    with open(latest_path, "w") as f:
        json.dump(result, f, indent=2, default=str)
    with open(ts_path, "w") as f:
        json.dump(result, f, indent=2, default=str)


def load_latest_results() -> dict:
    latest_path = os.path.join(config.RESULTS_DIR, "results_latest.json")
    if not os.path.exists(latest_path):
        return {}
    with open(latest_path) as f:
        return json.load(f)
