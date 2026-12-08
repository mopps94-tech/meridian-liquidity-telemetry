import time
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

API_BASE = "http://127.0.0.1:8000"
API_KEY = "dev-key-123"
HEADERS = {"X-API-Key": API_KEY}

st.set_page_config(
    page_title="MERIDIAN // Institutional Order-Book Seismic Telemetry",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown("""
<style>
    @import url('https://googleapis.com');
    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
        background-color: #0A0D12;
        color: #E2E8F0;
    }
    .stApp { background-color: #0A0D12; }
    #MainMenu, footer, header {visibility: hidden;}
    .block-container { padding-top: 1.5rem; padding-bottom: 2rem; max-width: 1440px; }
    .top-bar {
        display: flex; justify-content: space-between; align-items: center;
        border-bottom: 1px solid #1E2530; padding-bottom: 1rem; margin-bottom: 1.25rem;
    }
    .brand-title { font-size: 1.35rem; font-weight: 700; letter-spacing: 0.08em; color: #F8FAFC; margin: 0; }
    .brand-sub { font-size: 0.78rem; color: #64748B; letter-spacing: 0.04em; margin-top: 0.2rem; }
    .live-pill {
        font-family: 'JetBrains Mono', monospace; font-size: 0.75rem; color: #10B981;
        background: rgba(16, 185, 129, 0.1); border: 1px solid rgba(16, 185, 129, 0.3);
        padding: 0.3rem 0.75rem; border-radius: 4px;
    }
    .asset-card {
        background-color: #11161F; border: 1px solid #1E2633; border-radius: 6px;
        padding: 1rem 1.15rem; margin-bottom: 0.75rem;
    }
    .asset-card-spike {
        background-color: #181216; border: 1px solid #991B1B; border-radius: 6px;
        padding: 1rem 1.15rem; margin-bottom: 0.75rem;
    }
    .card-header {
        display: flex; justify-content: space-between; align-items: center;
        font-size: 0.78rem; font-weight: 600; color: #94A3B8; letter-spacing: 0.05em; margin-bottom: 0.4rem;
    }
    .card-price {
        font-family: 'JetBrains Mono', monospace; font-size: 1.45rem; font-weight: 600;
        color: #F8FAFC; margin-bottom: 0.35rem;
    }
    .card-meta { font-family: 'JetBrains Mono', monospace; font-size: 0.75rem; display: flex; justify-content: space-between; }
    .status-normal { color: #38BDF8; }
    .status-elevated { color: #F59E0B; }
    .status-spike { color: #EF4444; font-weight: 600; }
    .section-label {
        font-size: 0.75rem; font-weight: 600; text-transform: uppercase;
        letter-spacing: 0.09em; color: #64748B; margin: 1rem 0 0.6rem 0;
    }
</style>
""", unsafe_allow_html=True)

st.markdown("""
<div class="top-bar">
    <div>
        <div class="brand-title">MERIDIAN <span style="color:#38BDF8; font-weight:500;">// SEISMIC TELEMETRY</span></div>
        <div class="brand-sub">DETECTING INSTITUTIONAL LIQUIDITY TREMORS BEFORE MARKET REPRICING</div>
    </div>
    <div class="live-pill">STREAM: ACTIVE (1000MS)</div>
</div>
""", unsafe_allow_html=True)

TIMEFRAMES = {"15M (RAW)": 15, "1H (1M BARS)": 60, "6H (1M BARS)": 360, "24H (OVERNIGHT)": 1440, "7D (ARCHIVE)": 10080}

ctrl_col1, ctrl_col2, ctrl_col3 = st.columns([1.2, 1.2, 1])
with ctrl_col1:
    tf_choice = st.selectbox("Telemetry Horizon", list(TIMEFRAMES.keys()), index=3)
with ctrl_col2:
    selected_asset = st.selectbox("Desk Filter", ["ALL ASSETS", "BTC/USD", "SOL/USD", "EUR/USD", "USD/JPY", "XAU/USD"])
with ctrl_col3:
    auto_refresh = st.checkbox("Live Stream Auto-Refresh (5s)", value=True)

try:
    health_resp = requests.get(f"{API_BASE}/health", timeout=3).json()
    latest_resp = requests.get(f"{API_BASE}/v1/latest", headers=HEADERS, timeout=3).json()
    contagion_resp = requests.get(f"{API_BASE}/v1/contagion?limit=20", headers=HEADERS, timeout=3).json()
    hist_resp = requests.get(f"{API_BASE}/v1/history?minutes={TIMEFRAMES[tf_choice]}", headers=HEADERS, timeout=5).json()

    latest_df = pd.DataFrame(latest_resp.get("data", []))
    contagion_df = pd.DataFrame(contagion_resp.get("contagion_events", []))
    hist_df = pd.DataFrame(hist_resp.get("ticks", []))

    total_ticks = health_resp.get("total_ticks_stored", 0)
    total_bars = health_resp.get("permanent_minute_bars", 0)

    if not latest_df.empty:
        avg_ratio = latest_df["spike_ratio"].mean()
        stress_index = min(max(int((avg_ratio / 2.0) * 100), 1), 100)
        regime = "ORDERLY LIQUIDITY" if stress_index < 55 else ("ELEVATED TENSION" if stress_index < 80 else "LIQUIDITY SHOCK")
        regime_color = "#10B981" if stress_index < 55 else ("#F59E0B" if stress_index < 80 else "#EF4444")

        st.markdown(f"""
        <div style="background:#11161F; border:1px solid #1E2633; border-radius:6px; padding:0.85rem 1.25rem; margin-bottom:1.25rem; display:flex; justify-content:space-between; align-items:center;">
            <div>
                <span style="font-size:0.75rem; color:#64748B; letter-spacing:0.08em; font-weight:600;">COMPOSITE MARKET STRESS INDEX</span>
                <div style="font-family:'JetBrains Mono',monospace; font-size:1.3rem; font-weight:600; color:#F8FAFC;">{stress_index} / 100 <span style="font-size:0.85rem; color:{regime_color}; margin-left:0.5rem;">[{regime}]</span></div>
            </div>
            <div style="text-align:right; font-family:'JetBrains Mono',monospace; font-size:0.78rem; color:#94A3B8;">
                RAW TICKS: {total_ticks:,} | 1M BARS: {total_bars:,}<br>
                SEISMIC THRESHOLD: 1.75x BASELINE
            </div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown('<div class="section-label">Live Institutional Quote & Spread Matrix</div>', unsafe_allow_html=True)
        cols = st.columns(len(latest_df))
        for idx, row in latest_df.iterrows():
            is_spike = row["is_spike"] == 1
            card_class = "asset-card-spike" if is_spike else "asset-card"
            price_fmt = f"${row['price']:,.4f}" if row["price"] < 10 else f"${row['price']:,.2f}"

            if is_spike:
                status_html = f'<span class="status-spike">TREMOR {row["spike_ratio"]:.2f}x</span>'
            elif row["spike_ratio"] > 1.25:
                status_html = f'<span class="status-elevated">ELEVATED {row["spike_ratio"]:.2f}x</span>'
            else:
                status_html = f'<span class="status-normal">NORMAL {row["spike_ratio"]:.2f}x</span>'

            with cols[idx]:
                st.markdown(f"""
                <div class="{card_class}">
                    <div class="card-header">
                        <span>{row['asset']}</span>
                        <span>{row['stress_bps']:.2f} BPS</span>
                    </div>
                    <div class="card-price">{price_fmt}</div>
                    <div class="card-meta">
                        <span style="color:#64748B;">SPREAD RATIO</span>
                        {status_html}
                    </div>
                </div>
                """, unsafe_allow_html=True)

    left_col, right_col = st.columns([1.85, 1])

    with left_col:
        st.markdown(f'<div class="section-label">Order-Book Spread Dispersion — {tf_choice}</div>', unsafe_allow_html=True)
        if not hist_df.empty:
            hist_df["timestamp"] = pd.to_datetime(hist_df["timestamp"])
            if selected_asset != "ALL ASSETS":
                hist_df = hist_df[hist_df["asset"] == selected_asset]

            fig = go.Figure()
            palette = {
                "BTC/USD": "#38BDF8",
                "SOL/USD": "#A855F7",
                "EUR/USD": "#10B981",
                "USD/JPY": "#F59E0B",
                "XAU/USD": "#EAB308",
            }

            for asset_name, group in hist_df.groupby("asset"):
                fig.add_trace(go.Scatter(
                    x=group["timestamp"],
                    y=group["spike_ratio"],
                    mode="lines",
                    name=asset_name,
                    line=dict(width=1.8, color=palette.get(asset_name, "#94A3B8")),
                ))

            fig.add_hline(
                y=1.75,
                line_dash="dot",
                line_color="#EF4444",
                annotation_text="1.75x SEISMIC THRESHOLD",
                annotation_font_color="#EF4444",
                annotation_font_size=10,
            )

            fig.update_layout(
                template="plotly_dark",
                paper_bgcolor="#11161F",
                plot_bgcolor="#11161F",
                height=390,
                margin=dict(l=15, r=15, t=20, b=15),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, font=dict(size=11)),
                xaxis=dict(showgrid=True, gridcolor="#1E2633", title=""),
                yaxis=dict(showgrid=True, gridcolor="#1E2633", title="Baseline Multiple (x)"),
                hovermode="x unified",
            )
            st.plotly_chart(fig, use_container_width=True)

    with right_col:
        st.markdown('<div class="section-label">Synchronized Cross-Asset Contagion Waves (2+ Desks)</div>', unsafe_allow_html=True)
        if not contagion_df.empty:
            clean_c = contagion_df[["minute_ts", "assets_spiking", "breakdown", "max_vol_bps"]].copy()
            clean_c["minute_ts"] = pd.to_datetime(clean_c["minute_ts"]).dt.strftime("%H:%M UTC")
            clean_c.columns = ["TIME", "DESKS", "CONTAGION BREAKDOWN", "VOL (BPS)"]
            st.dataframe(clean_c, use_container_width=True, height=390, hide_index=True)
        else:
            st.markdown('<div style="background:#11161F; border:1px solid #1E2633; border-radius:6px; padding:2rem; text-align:center; color:#64748B; font-size:0.8rem;">NO MULTI-ASSET CONTAGION WAVES RECORDED YET</div>', unsafe_allow_html=True)

except Exception as e:
    st.error(f"Telemetry Engine Disconnected: Ensure FastAPI is active on port 8000. ({e})")

if auto_refresh:

```bash
git add . && git commit -m "V2: Permanent 1-minute OHLC+volatility bars, contagion wave detector, and multi-timeframe UI" && git push
ssh root@159.65.32.154 "cd /opt/pyth_engine && git pull && systemctl restart meridian-collector meridian-api meridian-dashboard"
    time.sleep(5)
    st.rerun()
