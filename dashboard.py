import time
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import requests
import streamlit as st

API_BASE = "http://127.0.0.1:8000"
API_KEY = "dev-key-123"
HEADERS = {"X-API-Key": API_KEY}
LOCAL_TZ = "America/New_York"

st.set_page_config(page_title="MERIDIAN // Seismic Telemetry", layout="wide", initial_sidebar_state="collapsed")

st.markdown("""
<style>
    html, body, [class*="css"] { font-family: 'Inter', -apple-system, sans-serif; background-color: #0A0D12; color: #E2E8F0; }
    .stApp { background-color: #0A0D12; }
    #MainMenu, footer, header {visibility: hidden;}
    .block-container { padding-top: 1.5rem; padding-bottom: 2rem; max-width: 1440px; }
    .top-bar { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #1E2530; padding-bottom: 1rem; margin-bottom: 1.25rem; }
    .brand-title { font-size: 1.35rem; font-weight: 700; letter-spacing: 0.08em; color: #F8FAFC; }
    .brand-sub { font-size: 0.78rem; color: #64748B; letter-spacing: 0.04em; margin-top: 0.2rem; }
    .live-pill { font-family: monospace; font-size: 0.75rem; color: #10B981; background: rgba(16,185,129,0.1); border: 1px solid rgba(16,185,129,0.3); padding: 0.3rem 0.75rem; border-radius: 4px; }
    .asset-card { background-color: #11161F; border: 1px solid #1E2633; border-radius: 6px; padding: 1rem 1.15rem; margin-bottom: 0.75rem; }
    .asset-card-spike { background-color: #181216; border: 1px solid #991B1B; border-radius: 6px; padding: 1rem 1.15rem; margin-bottom: 0.75rem; }
    .card-header { display: flex; justify-content: space-between; font-size: 0.78rem; font-weight: 600; color: #94A3B8; margin-bottom: 0.4rem; }
    .card-price { font-family: monospace; font-size: 1.45rem; font-weight: 600; color: #F8FAFC; margin-bottom: 0.35rem; }
    .card-meta { font-family: monospace; font-size: 0.75rem; display: flex; justify-content: space-between; }
    .status-normal { color: #38BDF8; }
    .status-elevated { color: #F59E0B; }
    .status-spike { color: #EF4444; font-weight: 600; }
    .section-label { font-size: 0.75rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.09em; color: #64748B; margin: 1rem 0 0.6rem 0; }
</style>
<div class="top-bar">
    <div>
        <div class="brand-title">MERIDIAN <span style="color:#38BDF8; font-weight:500;">// SEISMIC TELEMETRY</span></div>
        <div class="brand-sub">DETECTING INSTITUTIONAL LIQUIDITY TREMORS BEFORE MARKET REPRICING</div>
    </div>
    <div class="live-pill">STREAM: ACTIVE (NYC / EST)</div>
</div>
""", unsafe_allow_html=True)

TIMEFRAMES = {"15M (RAW)": 15, "1H (1M BARS)": 60, "6H (1M BARS)": 360, "24H (OVERNIGHT)": 1440, "7D (ARCHIVE)": 10080}
c1, c2, c3 = st.columns([1.2, 1.2, 1])
tf_choice = c1.selectbox("Telemetry Horizon", list(TIMEFRAMES.keys()), index=3)
selected_asset = c2.selectbox("Desk Filter (Select 1 Asset for Price Overlay)", ["ALL ASSETS", "BTC/USD", "SOL/USD", "EUR/USD", "USD/JPY", "XAU/USD"])
auto_refresh = c3.checkbox("Live Stream Auto-Refresh (5s)", value=True)
try:
    health_resp = requests.get(f"{API_BASE}/health", timeout=3).json()
    latest_resp = requests.get(f"{API_BASE}/v1/latest", headers=HEADERS, timeout=3).json()
    contagion_resp = requests.get(f"{API_BASE}/v1/contagion?limit=25", headers=HEADERS, timeout=3).json()
    hist_resp = requests.get(f"{API_BASE}/v1/history?minutes={TIMEFRAMES[tf_choice]}", headers=HEADERS, timeout=5).json()

    latest_df = pd.DataFrame(latest_resp.get("data", []))
    contagion_df = pd.DataFrame(contagion_resp.get("contagion_events", []))
    hist_df = pd.DataFrame(hist_resp.get("ticks", []))

    if not latest_df.empty:
        avg_ratio = latest_df["spike_ratio"].mean()
        stress_index = min(max(int((avg_ratio / 2.0) * 100), 1), 100)
        regime = "ORDERLY LIQUIDITY" if stress_index < 55 else ("ELEVATED TENSION" if stress_index < 80 else "LIQUIDITY SHOCK")
        regime_color = "#10B981" if stress_index < 55 else ("#F59E0B" if stress_index < 80 else "#EF4444")

        st.markdown(f"""
        <div style="background:#11161F; border:1px solid #1E2633; border-radius:6px; padding:0.85rem 1.25rem; margin-bottom:1.25rem; display:flex; justify-content:space-between; align-items:center;">
            <div>
                <span style="font-size:0.75rem; color:#64748B; letter-spacing:0.08em; font-weight:600;">COMPOSITE MARKET STRESS INDEX</span>
                <div style="font-family:monospace; font-size:1.3rem; font-weight:600; color:#F8FAFC;">{stress_index} / 100 <span style="font-size:0.85rem; color:{regime_color}; margin-left:0.5rem;">[{regime}]</span></div>
            </div>
            <div style="text-align:right; font-family:monospace; font-size:0.78rem; color:#94A3B8;">
                RAW TICKS: {health_resp.get('total_ticks_stored', 0):,} | 1M BARS: {health_resp.get('permanent_minute_bars', 0):,}<br>
                SEISMIC THRESHOLD: 1.75x BASELINE
            </div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown('<div class="section-label">Live Institutional Quote & Spread Matrix</div>', unsafe_allow_html=True)
        cols = st.columns(len(latest_df))
        for idx, row in latest_df.iterrows():
            card_cls = "asset-card-spike" if row["is_spike"] == 1 else "asset-card"
            p_fmt = f"${row['price']:,.4f}" if row["price"] < 10 else f"${row['price']:,.2f}"
            st_html = f'<span class="status-spike">TREMOR {row["spike_ratio"]:.2f}x</span>' if row["is_spike"] == 1 else (f'<span class="status-elevated">ELEVATED {row["spike_ratio"]:.2f}x</span>' if row["spike_ratio"] > 1.25 else f'<span class="status-normal">NORMAL {row["spike_ratio"]:.2f}x</span>')
            cols[idx].markdown(f'<div class="{card_cls}"><div class="card-header"><span>{row["asset"]}</span><span>{row["stress_bps"]:.2f} BPS</span></div><div class="card-price">{p_fmt}</div><div class="card-meta"><span style="color:#64748B;">SPREAD RATIO</span>{st_html}</div></div>', unsafe_allow_html=True)
    left_col, right_col = st.columns([1.85, 1])
    with left_col:
        if not hist_df.empty:
            hist_df["timestamp"] = pd.to_datetime(hist_df["timestamp"], utc=True).dt.tz_convert(LOCAL_TZ)
            if selected_asset == "ALL ASSETS":
                st.markdown(f'<div class="section-label">Peak Cross-Desk Liquidity Stress // Maximum Desk Multiple (NYC Time) — {tf_choice}</div>', unsafe_allow_html=True)
                piv = hist_df.pivot_table(index="timestamp", columns="asset", values="spike_ratio").sort_index().ffill().dropna()
                peak_val = piv.max(axis=1)
                spiking_cnt = (piv >= 1.75).sum(axis=1)
                lead_desk = piv.idxmax(axis=1) + " (" + peak_val.map("{:.2f}x".format) + ") | " + spiking_cnt.astype(str) + "/5 Desks Spiking"

                fig_peak = go.Figure()
                fig_peak.add_trace(go.Scatter(
                    x=piv.index, y=peak_val, mode="lines", name="Peak Desk Stress",
                    line=dict(width=2.2, color="#38BDF8"),
                    fill="tozeroy", fillcolor="rgba(56, 189, 248, 0.08)",
                    customdata=lead_desk,
                    hovertemplate="<b>Peak Stress:</b> %{y:.2f}x<br><b>Breakdown:</b> %{customdata}<extra></extra>"
                ))
                fig_peak.add_hline(y=1.75, line_dash="dot", line_color="#EF4444", annotation_text="1.75x TREMOR THRESHOLD", annotation_font_color="#EF4444", annotation_font_size=10)
                fig_peak.update_layout(template="plotly_dark", paper_bgcolor="#11161F", plot_bgcolor="#11161F", height=215, margin=dict(l=15, r=15, t=15, b=10), showlegend=False, xaxis=dict(showgrid=True, gridcolor="#1E2633"), yaxis=dict(showgrid=True, gridcolor="#1E2633", title="Peak Multiple (x)"), hovermode="x unified")
                st.plotly_chart(fig_peak, use_container_width=True)

                st.markdown(f'<div class="section-label">Anchor Desk Benchmark // BTC/USD Price Action vs. Spread Tremors (NYC Time)</div>', unsafe_allow_html=True)
                btc_df = hist_df[hist_df["asset"] == "BTC/USD"].copy()
                fig_btc = make_subplots(specs=[[{"secondary_y": True}]])
                norm_btc = btc_df[btc_df["spike_ratio"] < 1.75]
                spike_btc = btc_df[btc_df["spike_ratio"] >= 1.75]
                fig_btc.add_trace(go.Bar(x=norm_btc["timestamp"], y=norm_btc["spike_ratio"], name="Normal (<1.75x)", marker_color="rgba(56,189,248,0.25)"), secondary_y=False)
                fig_btc.add_trace(go.Bar(x=spike_btc["timestamp"], y=spike_btc["spike_ratio"], name="Tremor (>=1.75x)", marker_color="#EF4444"), secondary_y=False)
                fig_btc.add_trace(go.Scatter(x=btc_df["timestamp"], y=btc_df["price"], mode="lines", name="BTC/USD Price", line=dict(width=2.2, color="#F8FAFC")), secondary_y=True)
                fig_btc.update_layout(template="plotly_dark", paper_bgcolor="#11161F", plot_bgcolor="#11161F", height=255, margin=dict(l=15, r=15, t=15, b=15), legend=dict(orientation="h", y=1.12), xaxis=dict(showgrid=True, gridcolor="#1E2633"), yaxis=dict(showgrid=True, gridcolor="#1E2633", title="Spread (x)"), yaxis2=dict(showgrid=False, title="BTC/USD ($)"), hovermode="x unified")
                st.plotly_chart(fig_btc, use_container_width=True)
            else:
                st.markdown(f'<div class="section-label">{selected_asset} // Price Action vs. Spread Tremors (NYC Time)</div>', unsafe_allow_html=True)
                sub_df = hist_df[hist_df["asset"] == selected_asset].copy()
                fig = make_subplots(specs=[[{"secondary_y": True}]])
                norm_df = sub_df[sub_df["spike_ratio"] < 1.75]
                spike_df = sub_df[sub_df["spike_ratio"] >= 1.75]
                fig.add_trace(go.Bar(x=norm_df["timestamp"], y=norm_df["spike_ratio"], name="Normal (<1.75x)", marker_color="rgba(56,189,248,0.25)"), secondary_y=False)
                fig.add_trace(go.Bar(x=spike_df["timestamp"], y=spike_df["spike_ratio"], name="Tremor (>=1.75x)", marker_color="#EF4444"), secondary_y=False)
                fig.add_trace(go.Scatter(x=sub_df["timestamp"], y=sub_df["price"], mode="lines", name=f"{selected_asset} Price", line=dict(width=2.2, color="#F8FAFC")), secondary_y=True)
                fig.add_hline(y=1.75, line_dash="dot", line_color="#EF4444", secondary_y=False)
                fig.update_layout(template="plotly_dark", paper_bgcolor="#11161F", plot_bgcolor="#11161F", height=390, margin=dict(l=15, r=15, t=20, b=15), legend=dict(orientation="h", y=1.08), xaxis=dict(showgrid=True, gridcolor="#1E2633"), hovermode="x unified")
                fig.update_yaxes(title_text="Spread Multiple (x)", showgrid=True, gridcolor="#1E2633", secondary_y=False)
                fig.update_yaxes(title_text="Price ($)", showgrid=False, secondary_y=True)
                st.plotly_chart(fig, use_container_width=True)

    with right_col:
        st.markdown('<div class="section-label">Synchronized Cross-Asset Contagion Waves (NYC Time)</div>', unsafe_allow_html=True)
        if not contagion_df.empty:
            clean_c = contagion_df[["minute_ts", "assets_spiking", "breakdown", "max_vol_bps"]].copy()
            clean_c["minute_ts"] = pd.to_datetime(clean_c["minute_ts"], utc=True).dt.tz_convert(LOCAL_TZ).dt.strftime("%I:%M %p EST")
            clean_c.columns = ["TIME (EST)", "DESKS", "CONTAGION BREAKDOWN", "VOL (BPS)"]
            st.dataframe(clean_c, use_container_width=True, height=390, hide_index=True)
        else:
            st.markdown('<div style="background:#11161F; border:1px solid #1E2633; border-radius:6px; padding:2rem; text-align:center; color:#64748B; font-size:0.8rem;">NO CONTAGION WAVES RECORDED YET</div>', unsafe_allow_html=True)

except Exception as e:
    st.error(f"Telemetry Engine Disconnected: ({e})")

if auto_refresh:
    time.sleep(5)
    st.rerun()
