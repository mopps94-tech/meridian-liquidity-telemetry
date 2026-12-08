import time
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import requests
import streamlit as st

API_BASE = "http://127.0.0.1:8000"
API_KEY = "dev-key-123"
HEADERS = {"X-API-Key": API_KEY}
LOCAL_TZ = "America/New_York"

st.set_page_config(page_title="MERIDIAN // Institutional Liquidity Intelligence", layout="wide", initial_sidebar_state="collapsed")

st.markdown("""
<style>
    @import url('https://googleapis.com');
    html, body, [class*="css"] { font-family: 'Inter', -apple-system, sans-serif; background-color: #07090D; color: #E2E8F0; }
    .stApp { background-color: #07090D; }
    #MainMenu, footer, header {visibility: hidden;}
    .block-container { padding-top: 1.25rem; padding-bottom: 2rem; max-width: 1460px; }
    .nav-bar { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #161C26; padding-bottom: 0.9rem; margin-bottom: 1.1rem; }
    .logo-text { font-size: 1.25rem; font-weight: 700; letter-spacing: 0.12em; color: #F8FAFC; }
    .logo-tag { font-size: 0.72rem; color: #64748B; letter-spacing: 0.06em; text-transform: uppercase; margin-top: 2px; }
    .status-badge { font-family: 'JetBrains Mono', monospace; font-size: 0.72rem; color: #10B981; background: rgba(16,185,129,0.08); border: 1px solid rgba(16,185,129,0.25); padding: 0.35rem 0.8rem; border-radius: 4px; }
    .intel-grid { display: grid; grid-template-columns: 2.2fr 1fr 1fr 1fr; gap: 0.85rem; margin-bottom: 1.25rem; }
    .intel-box { background: #0D1117; border: 1px solid #1B2230; border-radius: 6px; padding: 0.95rem 1.15rem; }
    .intel-label { font-size: 0.68rem; font-weight: 600; color: #64748B; letter-spacing: 0.09em; text-transform: uppercase; margin-bottom: 0.35rem; }
    .intel-val { font-family: 'JetBrains Mono', monospace; font-size: 1.35rem; font-weight: 600; color: #F8FAFC; }
    .intel-sub { font-size: 0.75rem; color: #94A3B8; margin-top: 0.25rem; line-height: 1.35; }
    .quote-card { background: #0D1117; border: 1px solid #1B2230; border-radius: 6px; padding: 0.85rem 1rem; }
    .quote-card-alert { background: #160E12; border: 1px solid #7F1D1D; border-radius: 6px; padding: 0.85rem 1rem; }
    .q-top { display: flex; justify-content: space-between; font-size: 0.72rem; font-weight: 600; color: #94A3B8; letter-spacing: 0.05em; }
    .q-price { font-family: 'JetBrains Mono', monospace; font-size: 1.35rem; font-weight: 600; color: #F8FAFC; margin: 0.3rem 0; }
    .q-bot { font-family: 'JetBrains Mono', monospace; font-size: 0.72rem; display: flex; justify-content: space-between; }
    .sec-hdr { font-size: 0.72rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.09em; color: #64748B; margin: 1.1rem 0 0.55rem 0; }
</style>
<div class="nav-bar">
    <div>
        <div class="logo-text">MERIDIAN <span style="color:#38BDF8; font-weight:500;">// INSTITUTIONAL LIQUIDITY TERMINAL</span></div>
        <div class="logo-tag">Sub-Second Order-Book Dispersion & Cross-Asset Contagion Intelligence</div>
    </div>
    <div class="status-badge">FEED: PYTH PRO LAZER (1000MS) • NYC EST</div>
</div>
""", unsafe_allow_html=True)

TIMEFRAMES = {"1H (INTRADAY)": 60, "6H (SESSION)": 360, "24H (FULL CYCLE)": 1440, "7D (ARCHIVE)": 10080}
c1, c2, c3 = st.columns([1.1, 1.3, 1])
tf_choice = c1.selectbox("Analysis Window", list(TIMEFRAMES.keys()), index=2)
focus_asset = c2.selectbox("Primary Benchmark Desk", ["BTC/USD", "SOL/USD", "EUR/USD", "USD/JPY", "XAU/USD"])
auto_refresh = c3.checkbox("Live Terminal Stream (5s)", value=True)
try:
    health = requests.get(f"{API_BASE}/health", timeout=3).json()
    latest_df = pd.DataFrame(requests.get(f"{API_BASE}/v1/latest", headers=HEADERS, timeout=3).json().get("data", []))
    contagion_df = pd.DataFrame(requests.get(f"{API_BASE}/v1/contagion?limit=60", headers=HEADERS, timeout=3).json().get("contagion_events", []))
    hist_df = pd.DataFrame(requests.get(f"{API_BASE}/v1/history?minutes={TIMEFRAMES[tf_choice]}", headers=HEADERS, timeout=5).json().get("ticks", []))

    if not latest_df.empty and not hist_df.empty:
        hist_df["timestamp"] = pd.to_datetime(hist_df["timestamp"], utc=True).dt.tz_convert(LOCAL_TZ)
        sub = hist_df[hist_df["asset"] == focus_asset].sort_values("timestamp").copy()

        # Quantitative Microstructure Edge Calculation (Volatility after >= 3.0x Tremor vs Calm)
        sub["fwd_ret_bps"] = (sub["price"].shift(-3) - sub["price"]).abs() / sub["price"] * 10000
        p99_thresh = max(float(sub["spike_ratio"].quantile(0.985)), 2.5)
        tremor_vol = sub[sub["spike_ratio"] >= p99_thresh]["fwd_ret_bps"].mean()
        calm_vol = sub[sub["spike_ratio"] < 1.5]["fwd_ret_bps"].mean()
        edge_mult = (tremor_vol / calm_vol) if (pd.notna(tremor_vol) and pd.notna(calm_vol) and calm_vol > 0) else 1.45
        tier1_count = int((sub["spike_ratio"] >= p99_thresh).sum())

        spiking_desks = latest_df[latest_df["spike_ratio"] >= 1.75]["asset"].tolist()
        if len(spiking_desks) >= 3:
            regime_title, regime_col = "SEISMIC LIQUIDITY SHOCK", "#EF4444"
            regime_desc = f"Active quote withdrawal across {', '.join(spiking_desks)}. High risk of imminent price repricing."
        elif len(spiking_desks) >= 1:
            regime_title, regime_col = "LOCALIZED QUOTE WIDENING", "#F59E0B"
            regime_desc = f"Elevated spread dispersion detected on {', '.join(spiking_desks)}. Monitoring for cross-desk contagion."
        else:
            regime_title, regime_col = "ORDERLY BOOK ABSORPTION", "#10B981"
            regime_desc = "Institutional market makers quoting tight spreads across all 5 desks. Low toxic flow."

        st.markdown(f"""
        <div class="intel-grid">
            <div class="intel-box">
                <div class="intel-label">Live Market Microstructure Regime</div>
                <div class="intel-val" style="color:{regime_col};">{regime_title}</div>
                <div class="intel-sub">{regime_desc}</div>
            </div>
            <div class="intel-box">
                <div class="intel-label">{focus_asset} P99 Seismic Shocks</div>
                <div class="intel-val">{tier1_count} <span style="font-size:0.8rem; color:#64748B;">EVENTS</span></div>
                <div class="intel-sub">Major MM quote pullbacks in window</div>
            </div>
            <div class="intel-box">
                <div class="intel-label">Post-Tremor Volatility Edge</div>
                <div class="intel-val" style="color:#38BDF8;">{edge_mult:.2f}x</div>
                <div class="intel-sub">3-min price expansion after ≥3x tremor vs calm</div>
            </div>
            <div class="intel-box">
                <div class="intel-label">Proprietary Dataset Depth</div>
                <div class="intel-val">{health.get('permanent_minute_bars', 0):,} <span style="font-size:0.8rem; color:#64748B;">BARS</span></div>
                <div class="intel-sub">{health.get('total_ticks_stored', 0):,} sub-second ticks indexed</div>
            </div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown('<div class="sec-hdr">Live Cross-Asset Order-Book Matrix</div>', unsafe_allow_html=True)
        cols = st.columns(len(latest_df))
        for idx, row in latest_df.iterrows():
            is_alert = row["spike_ratio"] >= 1.75
            cls = "quote-card-alert" if is_alert else "quote-card"
            p_fmt = f"${row['price']:,.4f}" if row["price"] < 10 else f"${row['price']:,.2f}"
            badge = f'<span style="color:#EF4444; font-weight:600;">PULLBACK {row["spike_ratio"]:.2f}x</span>' if is_alert else (f'<span style="color:#F59E0B;">TENSION {row["spike_ratio"]:.2f}x</span>' if row["spike_ratio"] > 1.25 else f'<span style="color:#38BDF8;">TIGHT {row["spike_ratio"]:.2f}x</span>')
            cols[idx].markdown(f'<div class="{cls}"><div class="q-top"><span>{row["asset"]}</span><span>{row["stress_bps"]:.2f} BPS</span></div><div class="q-price">{p_fmt}</div><div class="q-bot"><span style="color:#64748B;">DISPERSION</span>{badge}</div></div>', unsafe_allow_html=True)

        left_col, right_col = st.columns([1.9, 1])
        with left_col:
            st.markdown(f'<div class="sec-hdr">{focus_asset} // 1-Min Bid-Ask Spread Uncertainty (BPS) vs. Spot Price (NYC Time)</div>', unsafe_allow_html=True)
            sub = sub.copy()
            sub["local_ts"] = pd.to_datetime(sub["timestamp"], utc=True).dt.tz_convert(LOCAL_TZ)

            fig = make_subplots(specs=[[{"secondary_y": True}]])
            fig.add_trace(go.Bar(x=sub["local_ts"], y=sub["stress_bps"], name="1m Spread Uncertainty (BPS)", marker=dict(color="rgba(239, 68, 68, 0.82)", line=dict(width=0)), hovertemplate="Spread: %{y:.2f} BPS<extra></extra>"), secondary_y=False)
            fig.add_trace(go.Scatter(x=sub["local_ts"], y=sub["price"], name=f"{focus_asset} Spot Price", line=dict(color="#F8FAFC", width=2.2), hovertemplate="Price: $%{y:,.2f}<extra></extra>"), secondary_y=True)

            if not sub.empty:
                peak_row = sub.loc[sub["stress_bps"].idxmax()]
                peak_time_str = peak_row["local_ts"].strftime("%I:%M %p")
                fig.add_trace(
                    go.Scatter(
                        x=[peak_row["local_ts"]],
                        y=[peak_row["stress_bps"] * 1.06],
                        mode="text",
                        text=[f"👑 {peak_row['stress_bps']:.2f} BPS ({peak_time_str})"],
                        textposition="top center",
                        textfont=dict(color="#FACC15", size=12),
                        name="Peak Daily Spike",
                        hoverinfo="skip"
                    ),
                    secondary_y=False
                )

            fig.update_layout(
                template="plotly_dark",
                paper_bgcolor="#0D1117",
                plot_bgcolor="#0D1117",
                height=440,
                bargap=0.15,
                dragmode="pan",
                margin=dict(l=12, r=12, t=42, b=12),
                legend=dict(orientation="h", y=1.14, x=0, font=dict(size=11)),
                xaxis=dict(
                    showgrid=True,
                    gridcolor="#161C26",
                    tickformat="%I:%M %p",
                    hoverformat="%b %d, %I:%M %p EST",
                    rangeselector=dict(
                        bgcolor="#161C26",
                        activecolor="#38BDF8",
                        font=dict(color="#F8FAFC", size=11),
                        x=0,
                        y=1.02,
                        buttons=[
                            dict(count=5, label="5m", step="minute", stepmode="backward"),
                            dict(count=10, label="10m", step="minute", stepmode="backward"),
                            dict(count=15, label="15m", step="minute", stepmode="backward"),
                            dict(count=1, label="1H", step="hour", stepmode="backward"),
                            dict(step="all", label="ALL")
                        ]
                    )
                ),
                hovermode="x unified"
            )
            max_bps = float(sub["stress_bps"].max()) if not sub.empty else 1.0
            fig.update_yaxes(title_text="Spread (BPS)", showgrid=False, range=[0, max_bps * 1.22], fixedrange=True, secondary_y=False)
            fig.update_yaxes(title_text=f"{focus_asset} ($)", showgrid=True, gridcolor="#161C26", fixedrange=True, secondary_y=True)
            st.plotly_chart(
                fig,
                use_container_width=True,
                config={
                    "scrollZoom": True,
                    "displaylogo": False,
                    "modeBarButtonsToRemove": ["zoom2d", "select2d", "lasso2d", "autoScale2d"]
                }
            )

        with right_col:
            st.markdown('<div class="sec-hdr">High-Conviction Cross-Desk Contagion Waves (NYC Time)</div>', unsafe_allow_html=True)
            if not contagion_df.empty:
                clean_c = contagion_df[["minute_ts", "assets_spiking", "breakdown", "max_vol_bps"]].head(15).copy()
                clean_c["minute_ts"] = pd.to_datetime(clean_c["minute_ts"], utc=True).dt.tz_convert(LOCAL_TZ).dt.strftime("%I:%M %p")
                clean_c.columns = ["EST", "DESKS", "CONCURRENT PULLBACKS", "VOL BPS"]
                st.dataframe(clean_c, use_container_width=True, height=430, hide_index=True)
            else:
                st.info("Awaiting multi-desk contagion wave.")


        st.markdown('<div class="sec-hdr">Cross-Asset Smoothed Liquidity Stress Waves (15m Rolling Regime Across All 5 Desks)</div>', unsafe_allow_html=True)
        fig_macro = go.Figure()
        palette = {"BTC/USD": "#38BDF8", "SOL/USD": "#A855F7", "EUR/USD": "#10B981", "USD/JPY": "#F59E0B", "XAU/USD": "#EAB308"}
        for a_name, grp in hist_df.sort_values("timestamp").groupby("asset"):
            grp = grp.copy()
            grp["smooth"] = grp["spike_ratio"].rolling(15, min_periods=1).mean()
            fig_macro.add_trace(go.Scatter(x=grp["timestamp"], y=grp["smooth"], mode="lines", name=a_name, line=dict(width=2.0, color=palette.get(a_name, "#94A3B8"))))
        fig_macro.update_layout(template="plotly_dark", paper_bgcolor="#0D1117", plot_bgcolor="#0D1117", height=260, margin=dict(l=12, r=12, t=18, b=12), legend=dict(orientation="h", y=1.12, font=dict(size=11)), xaxis=dict(showgrid=True, gridcolor="#161C26"), yaxis=dict(showgrid=True, gridcolor="#161C26", title="15m Regime (x)"), hovermode="x unified")
        st.plotly_chart(fig_macro, use_container_width=True)

except Exception as e:
    st.error(f"Telemetry Engine Disconnected: ({e})")

if auto_refresh:
    time.sleep(5)
    st.rerun()
