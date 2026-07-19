#!/usr/bin/env python3
"""
Streamlit dashboard for the Weinstein Stage Analysis NSE screener.

Run with:
    streamlit run app.py --server.port 8501

Then open http://localhost:8501

This UI reads the cached results produced by run_screener.py (the daily EOD
job). It also offers a "Run Screener Now" button to trigger a fresh run
in-process if you'd rather not use the CLI/cron separately. Because NSE
data via yfinance is end-of-day, "near real-time" here means: the dashboard
reflects the latest completed daily run and refreshes as soon as that run
finishes — not intraday tick data.
"""
import datetime as dt

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from backend import config, data_fetch, screener, stage_analysis

st.set_page_config(page_title="Weinstein NSE Screener", layout="wide", page_icon="📈")

# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
st.sidebar.title("⚙️ Controls")
stop_loss_pct = st.sidebar.slider("Stop-loss %", 8, 15, 10, help="Per THE PROCESS sell rules (8-15%).") / 100
force_refresh = st.sidebar.checkbox("Force refresh data (ignore cache)", value=False)

run_clicked = st.sidebar.button("🔄 Run Screener Now", type="primary", use_container_width=True)

st.sidebar.markdown("---")
st.sidebar.caption(
    "Data source: yfinance (Yahoo Finance) for NSE `.NS` tickers — "
    "**end-of-day data**, not intraday real-time. This dashboard is designed "
    "to be run once per day after market close."
)
st.sidebar.caption("Order placement is manual — this tool does not connect to a broker.")

# ---------------------------------------------------------------------------
# Run screener (if requested) or load cached results
# ---------------------------------------------------------------------------
if run_clicked:
    progress_bar = st.sidebar.progress(0, text="Starting...")
    status_text = st.sidebar.empty()

    def _progress(label, done, total):
        status_text.caption(f"{label}")
        if total:
            progress_bar.progress(min(done / total, 1.0), text=f"{label} ({done}/{total})")

    with st.spinner("Running THE PROCESS end to end — this can take a while for the full NSE universe..."):
        result = screener.run_full_screen(progress_callback=_progress, force_refresh=force_refresh)
    progress_bar.empty()
    status_text.empty()
    st.sidebar.success("Run complete.")
else:
    result = screener.load_latest_results()

if not result:
    st.title("📈 Weinstein Stage Analysis — NSE Screener")
    st.info("No results yet. Click **Run Screener Now** in the sidebar, or run "
            "`python run_screener.py` from the command line first.")
    st.stop()

# ---------------------------------------------------------------------------
# Header / Market gate (THE PROCESS step 1)
# ---------------------------------------------------------------------------
st.title("📈 Weinstein Stage Analysis — NSE Screener")
run_at = dt.datetime.fromisoformat(result["run_at"])
st.caption(f"Last run: {run_at.strftime('%Y-%m-%d %H:%M:%S')}")

market = result["market"]
stage_labels = {1: "Stage 1 — Basing", 2: "Stage 2 — Advancing (Uptrend)",
                3: "Stage 3 — Topping", 4: "Stage 4 — Declining", 0: "Unknown"}

col1, col2, col3 = st.columns(3)
with col1:
    if market["stage"] == 2:
        st.success(f"**Market Trend:** {stage_labels.get(market['stage'])}")
    elif market["stage"] == 4:
        st.error(f"**Market Trend:** {stage_labels.get(market['stage'])}")
    else:
        st.warning(f"**Market Trend:** {stage_labels.get(market['stage'])}")
with col2:
    st.metric("Nifty 500 Price", f"{market.get('price', 0):,.0f}" if market.get("price") else "N/A")
with col3:
    st.metric("30-week MA Slope", f"{market.get('slope', 0)*100:.2f}%" if market.get("slope") is not None else "N/A")

st.caption(market.get("message", ""))

if result.get("gated"):
    st.error(f"🚫 **Screening halted per THE PROCESS.** {result.get('gate_reason')}")
    if result.get("sectors"):
        st.subheader("Sector Rankings (for reference)")
        st.dataframe(pd.DataFrame(result["sectors"]), use_container_width=True)
    st.stop()

# ---------------------------------------------------------------------------
# Step 2: Strong sectors
# ---------------------------------------------------------------------------
st.header("Step 2 — Strong Sectors")
sectors_df = pd.DataFrame(result["sectors"])
if not sectors_df.empty:
    st.dataframe(
        sectors_df[["Rank", "Sector", "Stage", "RS_Score", "IsUptrend"]],
        use_container_width=True, hide_index=True,
    )
st.caption(f"Sectors carried forward into stock screening: {', '.join(result.get('strong_sectors', []))}")

# ---------------------------------------------------------------------------
# Steps 3-6: Candidate stocks
# ---------------------------------------------------------------------------
st.header("Steps 3-6 — Qualifying Candidates")
st.caption(
    f"Universe scanned: {result.get('universe_scanned', 0)} stocks in strong sectors → "
    f"{result.get('candidates_before_rs_filter', 0)} passed Stage 2 + base + no-overhead-resistance → "
    f"{len(result['candidates'])} passed the relative-strength cut."
)

candidates = result["candidates"]
if not candidates:
    st.warning("No candidates currently meet all buy criteria. This is normal — Weinstein's method "
               "is selective by design. Check back after the next EOD run.")
    st.stop()

cand_df = pd.DataFrame(candidates)

display_cols = {
    "symbol": "Symbol", "sector": "Sector", "current_price": "CMP",
    "breakout_price_needed": "Breakout Price", "distance_to_breakout_pct": "Dist. to Breakout %",
    "breakout_now": "Breakout Now?", "volume_expansion_on_breakout": "Vol. Expansion?",
    "base_pattern": "Base Pattern", "base_length_weeks": "Base (wks)",
    "vcp": "VCP?", "rs_percentile_vs_market": "RS %ile", "suggested_stop_loss": "Stop-Loss",
}
show_df = cand_df[list(display_cols.keys())].rename(columns=display_cols)
st.dataframe(show_df, use_container_width=True, hide_index=True)

st.download_button(
    "⬇️ Download candidates as CSV",
    show_df.to_csv(index=False).encode("utf-8"),
    file_name=f"weinstein_candidates_{run_at.strftime('%Y%m%d')}.csv",
    mime="text/csv",
)

# ---------------------------------------------------------------------------
# Per-stock detail view with chart
# ---------------------------------------------------------------------------
st.header("Stock Detail")
selected_symbol = st.selectbox("Select a candidate to inspect", cand_df["symbol"].tolist())
sel_row = cand_df[cand_df["symbol"] == selected_symbol].iloc[0]

col1, col2, col3, col4 = st.columns(4)
col1.metric("CMP", sel_row["current_price"])
col2.metric("Breakout Price Needed", sel_row["breakout_price_needed"], f"{sel_row['distance_to_breakout_pct']}%")
col3.metric("Suggested Stop-Loss", sel_row["suggested_stop_loss"])
col4.metric("RS Percentile vs Market", f"{sel_row['rs_percentile_vs_market']:.0f}")

st.markdown(
    f"**Base pattern:** {sel_row['base_pattern']}  |  **VCP:** {sel_row['vcp']}  |  "
    f"**Volume contracted in base:** {sel_row['volume_contracted_in_base']}  |  "
    f"**Right-side volume favorable:** {sel_row['right_side_favorable_volume']}  |  "
    f"**Volume expansion on breakout:** {sel_row['volume_expansion_on_breakout']}"
)

yf_ticker = f"{selected_symbol}.NS"
hist = data_fetch.get_weekly_history(yf_ticker)

if not hist.empty:
    ema = stage_analysis.compute_ema(hist)
    fig = go.Figure()
    fig.add_trace(go.Candlestick(
        x=hist.index, open=hist["Open"], high=hist["High"], low=hist["Low"], close=hist["Close"],
        name=selected_symbol,
    ))
    fig.add_trace(go.Scatter(x=hist.index, y=ema, name="30-week EMA", line=dict(color="orange", width=2)))
    fig.add_hline(y=sel_row["resistance"], line_dash="dash", line_color="red",
                   annotation_text="Base Resistance / Breakout Level")
    fig.add_hline(y=sel_row["support"], line_dash="dot", line_color="grey",
                   annotation_text="Base Support")
    fig.add_hline(y=sel_row["suggested_stop_loss"], line_dash="dash", line_color="purple",
                   annotation_text="Suggested Stop-Loss")
    fig.update_layout(height=550, xaxis_rangeslider_visible=False,
                       title=f"{selected_symbol} — Weekly, 30-week EMA, Base Zone")
    st.plotly_chart(fig, use_container_width=True)

    vol_fig = go.Figure()
    colors = ["green" if c >= o else "red" for o, c in zip(hist["Open"], hist["Close"])]
    vol_fig.add_trace(go.Bar(x=hist.index, y=hist["Volume"], marker_color=colors, name="Volume"))
    vol_fig.update_layout(height=200, title="Weekly Volume")
    st.plotly_chart(vol_fig, use_container_width=True)
else:
    st.warning("Could not load chart data for this symbol.")

# ---------------------------------------------------------------------------
# Manual next-steps reminder (THE PROCESS steps 7-9)
# ---------------------------------------------------------------------------
with st.expander("📋 THE PROCESS — Steps 7-9 (manual, execute in your broker)"):
    st.markdown("""
    7. **GTT buy order for half position** on the stocks above, at their breakout price.
    8. If volume is favorable on breakout and contracts on any decline, **add the second half on a pullback** toward the breakout point.
    9. If breakout volume was weak, **sell on the first rally**. If price falls back below the breakout point without rallying, **exit immediately**.
    """)

with st.expander("🩺 Sell Rule Checker — evaluate an existing holding"):
    sell_symbol = st.text_input("NSE Symbol (without .NS)", "")
    entry_price = st.number_input("Your entry price (optional)", min_value=0.0, value=0.0, step=0.5)
    if sell_symbol:
        sdf = data_fetch.get_weekly_history(f"{sell_symbol.upper()}.NS")
        if sdf.empty:
            st.error("Could not fetch data for that symbol.")
        else:
            sell_check = stage_analysis.check_sell_signal(
                sdf, entry_price=entry_price or None, stop_loss_pct=stop_loss_pct)
            if sell_check["sell_signal"]:
                st.error("🔴 SELL — " + "; ".join(sell_check["reasons"]))
            else:
                st.success("🟢 No sell signal triggered.")
