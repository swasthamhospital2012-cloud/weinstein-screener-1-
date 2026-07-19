"""
Stan Weinstein Stage Analysis, operationalized on weekly OHLCV bars.

Everything here works on a weekly DataFrame with columns:
Open, High, Low, Close, Volume — indexed by week-ending date (yfinance's
'1wk' interval output).

Heuristic disclosure: Stage classification and base-pattern recognition
(cup&handle, double bottom, inverse H&S, VCP) are approximations of visual
chart-reading rules, implemented via price/volume statistics. They are a
reasonable systematic proxy for Weinstein's method, not a guarantee of
matching a discretionary chartist's read on every stock.
"""
import numpy as np
import pandas as pd

from backend import config


def compute_ema(df: pd.DataFrame, span: int = config.EMA_SPAN_WEEKS) -> pd.Series:
    return df["Close"].ewm(span=span, adjust=False).mean()


def ma_slope(ema: pd.Series, lookback: int = config.MA_SLOPE_LOOKBACK_WEEKS) -> float:
    """Fractional change in the EMA over `lookback` weeks. Positive = rising."""
    if len(ema) <= lookback or ema.iloc[-lookback - 1] == 0 or pd.isna(ema.iloc[-lookback - 1]):
        return np.nan
    return (ema.iloc[-1] - ema.iloc[-lookback - 1]) / abs(ema.iloc[-lookback - 1])


def classify_stage(df: pd.DataFrame) -> dict:
    """
    Returns {"stage": int, "slope": float, "weeks_above_ma": int,
             "weeks_below_ma": int, "confidence": str}.
    Stage 2 is the only stage this screener buys into.
    """
    if len(df) < config.EMA_SPAN_WEEKS + config.MA_SLOPE_LOOKBACK_WEEKS + 1:
        return {"stage": 0, "slope": np.nan, "weeks_above_ma": 0,
                "weeks_below_ma": 0, "confidence": "insufficient_data"}

    ema = compute_ema(df)
    slope = ma_slope(ema)
    close = df["Close"]
    above = close > ema

    # Count consecutive weeks (from the end) the price has held on one side of the MA.
    weeks_above_ma = 0
    for v in above.iloc[::-1]:
        if v:
            weeks_above_ma += 1
        else:
            break
    weeks_below_ma = 0
    for v in above.iloc[::-1]:
        if not v:
            weeks_below_ma += 1
        else:
            break

    price_now = close.iloc[-1]
    ema_now = ema.iloc[-1]

    # Was there a substantial prior advance? (context for distinguishing
    # Stage 3 topping from a fresh Stage 1 base.)
    lb = min(config.PRIOR_ADVANCE_LOOKBACK_WEEKS, len(df) - 1)
    prior_low = close.iloc[-lb:-max(1, config.MA_SLOPE_LOOKBACK_WEEKS)].min() if lb > 5 else close.min()
    had_big_advance = (price_now / prior_low - 1) > 0.25 if prior_low > 0 else False

    if price_now > ema_now and slope >= config.MA_RISING_THRESHOLD and weeks_above_ma >= config.STAGE2_MIN_WEEKS_ABOVE_MA:
        stage = 2
    elif price_now < ema_now and slope <= config.MA_FALLING_THRESHOLD:
        stage = 4
    elif had_big_advance and abs(slope) < config.MA_RISING_THRESHOLD:
        # Flattening MA after a big run-up = topping, not a fresh base.
        stage = 3
    else:
        stage = 1

    return {
        "stage": stage,
        "slope": slope,
        "weeks_above_ma": weeks_above_ma,
        "weeks_below_ma": weeks_below_ma,
        "price": price_now,
        "ema30w": ema_now,
        "confidence": "ok",
    }


def detect_base(df: pd.DataFrame) -> dict:
    """
    Scans back from the most recent bar for the longest recent consolidation
    (base) satisfying a max range threshold, and characterizes it:
    resistance/support, length, volume contraction, and a rough
    volatility-contraction-pattern (VCP) check.
    Returns {} if no qualifying base is found.
    """
    n = len(df)
    if n < config.BASE_MIN_WEEKS + 10:
        return {}

    highs = df["High"]
    lows = df["Low"]
    vols = df["Volume"]

    best = None
    max_lb = min(config.BASE_MAX_LOOKBACK_WEEKS, n - 1)
    for window in range(config.BASE_MIN_WEEKS, max_lb + 1):
        seg_high = highs.iloc[-window:]
        seg_low = lows.iloc[-window:]
        resistance = seg_high.max()
        support = seg_low.min()
        if support <= 0:
            continue
        range_pct = (resistance - support) / support
        if range_pct <= config.BASE_MAX_RANGE_PCT:
            best = {
                "window": window,
                "resistance": resistance,
                "support": support,
                "range_pct": range_pct,
            }
        # keep extending window as long as range stays tight; the loop
        # naturally favors the *largest* qualifying window since we
        # overwrite `best` on every success and only fail to update once
        # the range blows out.
        elif best is not None:
            break

    if best is None:
        return {}

    window = best["window"]
    base_vol_avg = vols.iloc[-window:].mean()
    pre_base_window = min(window, n - window)
    pre_base_vol_avg = vols.iloc[-window - pre_base_window:-window].mean() if pre_base_window > 0 else np.nan
    volume_contracted = bool(pre_base_vol_avg and base_vol_avg < config.VOLUME_CONTRACTION_RATIO * pre_base_vol_avg)

    # Right-side up/down volume bar count (last half of the base).
    half = window // 2 if window >= 4 else window
    right_side = df.iloc[-half:]
    up_weeks = (right_side["Close"] >= right_side["Open"]).sum()
    down_weeks = half - up_weeks

    vcp = _detect_vcp(df.iloc[-window:])
    pattern = _guess_pattern(df.iloc[-window:])

    return {
        "base_length_weeks": window,
        "resistance": round(float(best["resistance"]), 2),
        "support": round(float(best["support"]), 2),
        "range_pct": round(float(best["range_pct"]) * 100, 1),
        "volume_contracted": volume_contracted,
        "base_avg_volume": float(base_vol_avg),
        "right_side_up_weeks": int(up_weeks),
        "right_side_down_weeks": int(down_weeks),
        "right_side_favorable": bool(up_weeks > down_weeks),
        "vcp": vcp,
        "pattern_guess": pattern,
    }


def _detect_vcp(base_df: pd.DataFrame) -> bool:
    """Splits the base into thirds and checks whether the high-low swing
    range shrinks across successive segments — a simple proxy for a
    Volatility Contraction Pattern."""
    n = len(base_df)
    if n < 6:
        return False
    cut1, cut2 = n // 3, 2 * n // 3
    thirds = [base_df.iloc[:cut1], base_df.iloc[cut1:cut2], base_df.iloc[cut2:]]
    ranges = []
    for seg in thirds:
        if seg.empty or seg["Low"].min() <= 0:
            return False
        ranges.append((seg["High"].max() - seg["Low"].min()) / seg["Low"].min())
    contractions = sum(1 for i in range(1, len(ranges)) if ranges[i] < ranges[i - 1])
    return contractions >= config.VCP_MIN_CONTRACTIONS - 1


def _guess_pattern(base_df: pd.DataFrame) -> str:
    """Very rough heuristic classification of the base shape."""
    closes = base_df["Close"].values
    if len(closes) < 6:
        return "undefined"
    n = len(closes)
    first_third = closes[: n // 3]
    mid_third = closes[n // 3: 2 * n // 3]
    last_third = closes[2 * n // 3:]

    min_first, min_mid, min_last = first_third.min(), mid_third.min(), last_third.min()
    max_first, max_last = first_third.max(), last_third.max()

    # Double bottom: two comparable lows separated by a higher middle.
    if min_mid > min_first * 1.03 and min_mid > min_last * 1.03 and abs(min_first - min_last) / min_first < 0.06:
        return "double_bottom"

    # Rounding bottom: lows roughly U-shaped (mid is the lowest).
    if min_mid <= min_first and min_mid <= min_last and (min_first - min_mid) / min_first > 0.03:
        return "rounding_bottom"

    # Cup & handle: U-shape (like rounding bottom) followed by a small
    # pullback (handle) in the final ~15% of the base near the highs.
    handle = closes[int(n * 0.85):]
    if len(handle) >= 2 and min_mid < min_first and min_mid < min_last:
        handle_dip = (handle.max() - handle.min()) / handle.max() if handle.max() > 0 else 0
        if 0.02 < handle_dip < 0.15:
            return "cup_and_handle"

    # Inverse head & shoulders: middle low is meaningfully lower than two
    # comparable shoulder lows on either side.
    if min_mid < min_first * 0.95 and min_mid < min_last * 0.95 and abs(max_first - max_last) / max_first < 0.08:
        return "inverse_head_and_shoulders"

    return "flat_base"


def check_breakout(df: pd.DataFrame, base: dict) -> dict:
    """
    Determines whether the latest week is a breakout above the base
    resistance, and whether volume confirms it.
    """
    if not base:
        return {"breakout": False}

    last = df.iloc[-1]
    resistance = base["resistance"]
    breakout_level = resistance * (1 + config.BREAKOUT_BUFFER_PCT)
    is_breakout = last["Close"] > breakout_level

    base_avg_vol = base.get("base_avg_volume", np.nan)
    volume_expansion = bool(base_avg_vol and last["Volume"] >= config.VOLUME_EXPANSION_MULTIPLE * base_avg_vol)

    return {
        "breakout": bool(is_breakout),
        "breakout_price_needed": round(float(breakout_level), 2),
        "current_price": round(float(last["Close"]), 2),
        "distance_to_breakout_pct": round(float((breakout_level - last["Close"]) / last["Close"] * 100), 2),
        "volume_expansion": volume_expansion,
        "last_week_volume": float(last["Volume"]),
        "base_avg_volume": float(base_avg_vol) if not pd.isna(base_avg_vol) else None,
    }


def check_overhead_resistance(df: pd.DataFrame, base: dict) -> dict:
    """
    THE PROCESS step 4: discard stocks with overhead resistance nearby —
    i.e. a prior significant swing high sitting just above current price
    that ISN'T the base's own resistance (which we already account for).
    Looks further back than the base window for older resistance shelves.
    """
    if not base or df.empty:
        return {"has_overhead_resistance": False}

    current_price = df["Close"].iloc[-1]
    base_window = base["base_length_weeks"]
    lookback = min(len(df) - base_window, config.PRIOR_ADVANCE_LOOKBACK_WEEKS)
    if lookback <= 0:
        return {"has_overhead_resistance": False}

    older = df.iloc[-(base_window + lookback):-base_window]
    if older.empty:
        return {"has_overhead_resistance": False}

    nearby_ceiling = current_price * (1 + config.RESISTANCE_NEARBY_PCT)
    older_highs_nearby = older["High"][(older["High"] > current_price) & (older["High"] <= nearby_ceiling)]

    return {
        "has_overhead_resistance": bool(len(older_highs_nearby) > 0),
        "nearest_overhead_level": round(float(older_highs_nearby.min()), 2) if len(older_highs_nearby) else None,
    }


def suggest_stop_loss(entry_price: float, pct: float = config.STOP_LOSS_DEFAULT_PCT) -> float:
    pct = min(max(pct, config.STOP_LOSS_MIN_PCT), config.STOP_LOSS_MAX_PCT)
    return round(entry_price * (1 - pct), 2)


def check_sell_signal(df: pd.DataFrame, entry_price: float = None,
                       stop_loss_pct: float = config.STOP_LOSS_DEFAULT_PCT) -> dict:
    """Evaluates the SELL RULES against the latest bar for a position already held."""
    stage_info = classify_stage(df)
    last_close = df["Close"].iloc[-1]
    ema = compute_ema(df)
    reasons = []

    if last_close < ema.iloc[-1]:
        reasons.append("Price fell below 30-week MA")
    if stage_info["slope"] is not np.nan and stage_info["slope"] < config.MA_FALLING_THRESHOLD:
        reasons.append("30-week MA turned downward")
    if stage_info["stage"] == 4:
        reasons.append("Stock is in Stage 4 (declining)")
    if entry_price:
        stop_price = suggest_stop_loss(entry_price, stop_loss_pct)
        if last_close <= stop_price:
            reasons.append(f"Stop-loss hit (below {stop_price})")

    return {"sell_signal": len(reasons) > 0, "reasons": reasons}
