"""
THE PROCESS — Step 1: Check the major trend of the overall market.
Only look for buys when the market (Nifty 500, with Nifty 50 as fallback)
is itself in a Stage 2 uptrend.
"""
from backend import config, data_fetch, stage_analysis


def get_market_trend() -> dict:
    df = data_fetch.get_benchmark_history(
        config.MARKET_BENCHMARK_YF_TICKER,
        fallback_ticker=config.MARKET_BENCHMARK_FALLBACK_YF_TICKER,
    )
    if df.empty:
        return {
            "stage": 0,
            "market_is_buyable": False,
            "message": "Could not fetch market benchmark data.",
        }

    stage_info = stage_analysis.classify_stage(df)
    stage = stage_info["stage"]
    market_is_buyable = stage == 2

    messages = {
        2: "Market is in a Stage 2 uptrend — favorable for new buys.",
        1: "Market is basing (Stage 1) — wait for a confirmed uptrend before buying.",
        3: "Market is topping (Stage 3) — caution, avoid new buys.",
        4: "Market is in a Stage 4 downtrend — do not buy.",
        0: "Insufficient data to classify the market stage.",
    }

    return {
        "stage": stage,
        "market_is_buyable": market_is_buyable,
        "price": stage_info.get("price"),
        "ema30w": stage_info.get("ema30w"),
        "slope": stage_info.get("slope"),
        "message": messages.get(stage, ""),
    }
