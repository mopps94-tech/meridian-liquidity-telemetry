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
    html, body, [class*="css"] { font-family: 'Inter', -apple-system, sans-serif; background-color: #07090D; color: #E2E8F0; }
    .stApp { background-color: #07090D; }
    #MainMenu, footer, header {visibility: hidden;}
    .block-container { padding-top: 1.1rem; padding-bottom: 2rem; max-width: 1460px; }
    .nav-bar { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #161C26; padding-bottom: 0.85rem; margin-bottom: 1.0rem; }
    .logo-text { font-size: 1.2rem; font-weight: 700; letter-spacing: 0.12em; color: #F8FAFC; }
    .logo-tag { font-size: 0.7rem; color: #64748B; letter-spacing: 0.06em; text-transform: uppercase; margin-top: 2px; }
    .status-badge { font-family: 'JetBrains Mono', monospace; font-size: 0.7rem; color: #10B981; background: rgba(16,185,129,0.08); border: 1px solid rgba(16,185,129,0.25); padding: 0.3rem 0.75rem; border-radius: 4px; }
    .intel-grid { display: grid; grid-template-columns: 2.2fr 1fr 1fr 1fr; gap: 0.85rem; margin-bottom: 1.15rem; }
    @media (max-width: 900px) { .intel-grid { grid-template-columns: 1fr 1fr; } }
    .intel-box { background: #0D1117; border: 1px solid #1B2230; border-radius: 6px; padding: 0.9rem 1.05rem; }
    .intel-label { font-size: 0.66rem; font-weight: 600; color: #64748B; letter-spacing: 0.09em; text-transform: uppercase; margin-bottom: 0.3rem; }
    .intel-val { font-family: 'JetBrains Mono', monospace; font-size: 1.3rem; font-weight: 600; color: #F8FAFC; }
    .intel-sub { font-size: 0.73rem; color: #94A3B8; margin-top: 0.22rem; line-height: 1.35; }
    .quote-card { background: #0D1117; border: 1px solid #1B2230; border-radius: 6px; padding: 0.8rem 0.95rem; margin-bottom: 0.5rem; }
    .quote-card-alert { background: #160E12; border: 1px solid #7F1D1D; border-radius: 6px; padding: 0.8rem 0.95rem; margin-bottom: 0.5rem; }
    .q-top { display: flex; justify-content: space-between; font-size: 0.7rem; font-weight: 600; color: #94A3B8; letter-spacing: 0.05em; }
    .q-price { font-family: 'JetBrains Mono', monospace; font-size: 1.3rem; font-weight: 600; color: #F8FAFC; margin: 0.25rem 0; }
    .q-bot { font-family: 'JetBrains Mono', monospace; font-size: 0.7rem; display: flex; justify-content: space-between; }
    .sec-hdr { font-size: 0.7rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.09em; color: #64748B; margin: 1.05rem 0 0.5rem 0; }
</style>
<div class="nav-bar">
    <div>
        <div class="logo-text">MERIDIAN <span style="color:#38BDF8; font-weight:500;">// INSTITUTIONAL LIQUIDITY INTELLIGENCE</span></div>
        <div class="logo-tag">Sub-Second Order-Book Dispersion & Cross-Asset Contagion Telemetry</div>
    </div>
    <div class="status-badge">FEED: PYTH PRO LAZER (1000MS) • NYC EST</div>
</div>
""", unsafe_allow_html=True)

TIMEFRAMES = {
    "1H (SCALP)": 60,
    "4H (SESSION)": 240,
    "6H (OVERLAP)": 360,
    "12H (HALF-DAY)": 720,
    "24H (FULL CYCLE)": 1440,
    "ALL (FULL ARCHIVE)": 500000,
    "1W (WEEKLY REGIME)": 10080,
    "1M (MONTHLY REGIME)": 43200
}

c1, c2, c3 = st.columns([1.2, 1.2, 0.9])
tf_choice = c1.selectbox("Analysis Window", list(TIMEFRAMES.keys()), index=1)
focus_asset = c2.selectbox("Benchmark Desk", ["BTC/USD", "SOL/USD", "EUR/USD", "USD/JPY", "XAU/USD"])
auto_refresh = c3.checkbox("Live Stream (5s)", value=True)

try:
    health = requests.get(f"{API_BASE}/health", timeout=3).json()
    latest_df = pd.DataFrame(requests.get(f"{API_BASE}/v1/latest", headers=HEADERS, timeout=3).json().get("data", []))
    contagion_df = pd.DataFrame(requests.get(f"{API_BASE}/v1/contagion?limit=60", headers=HEADERS, timeout=3).json().get("contagion_events", []))
    hist_df = pd.DataFrame(requests.get(f"{API_BASE}/v1/history?minutes={TIMEFRAMES[tf_choice]}", headers=HEADERS, timeout=15).json().get("ticks", []))

    if not latest_df.empty and not hist_df.empty:
        hist_df["timestamp"] = pd.to_datetime(hist_df["timestamp"], utc=True).dt.tz_convert(LOCAL_TZ)
        sub = hist_df[hist_df["asset"] == focus_asset].sort_values("timestamp").copy()

        sub["fwd_ret_bps"] = (sub["price"].shift(-3) - sub["price"]).abs() / sub["price"] * 10000
        p99_thresh = max(float(sub["spike_ratio"].quantile(0.985)), 2.5)
        tremor_vol = sub[sub["spike_ratio"] >= p99_thresh]["fwd_ret_bps"].mean()
        calm_vol = sub[sub["spike_ratio"] < 1.5]["fwd_ret_bps"].mean()
        edge_mult = (tremor_vol / calm_vol) if (pd.notna(tremor_vol) and pd.notna(calm_vol) and calm_vol > 0) else 1.45
        tier1_count = int(((sub["stress_bps"] >= 3.5) | (sub["spike_ratio"] >= 3.5)).sum())

        spiking_desks = latest_df[latest_df["spike_ratio"] >= 1.75]["asset"].tolist()
        if len(spiking_desks) >= 3:
            regime_title, regime_col = "SEISMIC LIQUIDITY SHOCK", "#FF3B5C"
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
                <div class="intel-label">{focus_asset} Major Tremors (≥3.5)</div>
                <div class="intel-val">{tier1_count} <span style="font-size:0.78rem; color:#64748B;">BARS</span></div>
                <div class="intel-sub">High-conviction MM pullbacks in window</div>
            </div>
            <div class="intel-box">
                <div class="intel-label">Post-Tremor Volatility Edge</div>
                <div class="intel-val" style="color:#38BDF8;">{edge_mult:.2f}x</div>
                <div class="intel-sub">3-min price expansion after tremor vs calm</div>
            </div>
            <div class="intel-box">
                <div class="intel-label">Proprietary Dataset Depth</div>
                <div class="intel-val">{health.get('permanent_minute_bars', 0):,} <span style="font-size:0.78rem; color:#64748B;">BARS</span></div>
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
            badge = f'<span style="color:#FF3B5C; font-weight:600;">PULLBACK {row["spike_ratio"]:.2f}x</span>' if is_alert else (f'<span style="color:#F59E0B;">TENSION {row["spike_ratio"]:.2f}x</span>' if row["spike_ratio"] > 1.25 else f'<span style="color:#38BDF8;">TIGHT {row["spike_ratio"]:.2f}x</span>')
            cols[idx].markdown(f'<div class="{cls}"><div class="q-top"><span>{row["asset"]}</span><span>{row["stress_bps"]:.2f} BPS</span></div><div class="q-price">{p_fmt}</div><div class="q-bot"><span style="color:#64748B;">DISPERSION</span>{badge}</div></div>', unsafe_allow_html=True)
        is_macro_regime = tf_choice in ["1W (WEEKLY REGIME)", "1M (MONTHLY REGIME)"]

        if is_macro_regime:
            st.markdown(f'<div class="sec-hdr">{focus_asset} // Aggregated Basis-Point Spread Uncertainty Regime ({tf_choice})</div>', unsafe_allow_html=True)
            sub = sub.copy()
            baseline_bps = float(sub["stress_bps"].median()) if not sub.empty else 0.1
            sub["excess_bps"] = (sub["stress_bps"] - baseline_bps).clip(lower=0)
            sub["is_major"] = (sub["stress_bps"] >= 3.5) | (sub["spike_ratio"] >= 3.5)

            freq = "D" if tf_choice == "1W (WEEKLY REGIME)" else "W-MON"
            sub["bucket"] = sub["timestamp"].dt.to_period(freq).dt.start_time

            agg = sub.groupby("bucket").agg(
                active_mins=("stress_bps", "count"),
                p95_bps=("stress_bps", lambda x: float(np.percentile(x, 95))),
                max_bps=("stress_bps", "max"),
                excess_sum=("excess_bps", "sum"),
                major_mins=("is_major", "sum")
            ).reset_index()

            agg["active_hours"] = (agg["active_mins"] / 60.0).clip(lower=0.25)
            agg["norm_excess_hr"] = agg["excess_sum"] / agg["active_hours"]
            agg["uncertainty_score"] = (0.60 * agg["p95_bps"]) + (0.40 * agg["norm_excess_hr"])
            agg["label"] = agg["bucket"].dt.strftime("%b %d" if freq == "D" else "Wk of %b %d")

            peak_idx = agg["uncertainty_score"].idxmax() if not agg.empty else None
            bar_colors = [
                "#FF3B5C" if idx == peak_idx else ("#F59E0B" if row["p95_bps"] >= 2.0 else "rgba(148, 163, 184, 0.25)")
                for idx, row in agg.iterrows()
            ]

            fig_reg = go.Figure()
            fig_reg.add_trace(go.Bar(
                x=agg["label"],
                y=agg["uncertainty_score"],
                marker=dict(color=bar_colors, line=dict(width=0)),
                customdata=np.stack([agg["p95_bps"], agg["max_bps"], agg["major_mins"], agg["active_hours"]], axis=-1),
                hovertemplate=(
                    "<b>%{x}</b><br>"
                    "Uncertainty Index: <b>%{y:.2f}</b><br>"
                    "P95 Tail Spread: %{customdata[0]:.2f} BPS<br>"
                    "Peak Spike: %{customdata[1]:.2f} BPS<br>"
                    "Major Shock Mins (≥3.5): %{customdata[2]:.0f}<br>"
                    "Coverage: %{customdata[3]:.1f} hrs<extra></extra>"
                )
            ))

            if peak_idx is not None:
                pk = agg.loc[peak_idx]
                fig_reg.add_annotation(
                    x=pk["label"], y=pk["uncertainty_score"],
                    text=f"👑 Peak Uncertainty ({pk['uncertainty_score']:.2f} | P95: {pk['p95_bps']:.2f} BPS)",
                    showarrow=True, arrowhead=2, arrowcolor="#FACC15",
                    font=dict(color="#FACC15", size=12), ay=-28
                )

            fig_reg.update_layout(
                template="plotly_dark", paper_bgcolor="#0D1117", plot_bgcolor="#0D1117",
                height=390, margin=dict(l=12, r=12, t=35, b=15),
                yaxis=dict(title="Aggregated Spread Uncertainty Score", showgrid=True, gridcolor="#161C26"),
                xaxis=dict(title=None, showgrid=False), showlegend=False
            )
            st.plotly_chart(fig_reg, use_container_width=True, config={"displayModeBar": False})

            st.markdown('<div class="sec-hdr">Period Uncertainty Ranking (Normalized for Sample Coverage)</div>', unsafe_allow_html=True)
            rank_df = agg.sort_values("uncertainty_score", ascending=False)[["label", "uncertainty_score", "p95_bps", "max_bps", "major_mins", "active_hours"]].copy()
            rank_df["uncertainty_score"] = rank_df["uncertainty_score"].map("{:.2f}".format)
            rank_df["p95_bps"] = rank_df["p95_bps"].map("{:.2f} BPS".format)
            rank_df["max_bps"] = rank_df["max_bps"].map("{:.2f} BPS".format)
            rank_df["active_hours"] = rank_df["active_hours"].map("{:.1f}h".format)
            rank_df.columns = ["PERIOD", "UNCERTAINTY SCORE", "P95 TAIL SPREAD", "PEAK SPIKE", "SHOCK MINS (≥3.5)", "COVERAGE"]
            st.dataframe(rank_df, use_container_width=True, hide_index=True)
        else:
            left_col, right_col = st.columns([1.9, 1])
            with left_col:
                st.markdown(f'<div class="sec-hdr">{focus_asset} // Spread Uncertainty vs. Spot Price ({tf_choice} • NYC Time)</div>', unsafe_allow_html=True)
                sub = sub.copy()
                sub["local_ts"] = sub["timestamp"]

                is_spike = (sub["stress_bps"] >= 3.5) | (sub["spike_ratio"] >= 3.5)
                bar_colors = np.where(is_spike, "#FF3B5C", "rgba(148, 163, 184, 0.14)")

                fig = make_subplots(specs=[[{"secondary_y": True}]])
                fig.add_trace(
                    go.Bar(
                        x=sub["local_ts"], y=sub["stress_bps"], name="Spread Uncertainty (BPS)",
                        marker=dict(color=bar_colors, line=dict(width=0)),
                        customdata=sub["spike_ratio"],
                        hovertemplate="Spread: <b>%{y:.2f} BPS</b> (%{customdata:.2f}x)<extra></extra>"
                    ),
                    secondary_y=False
                )
                fig.add_trace(
                    go.Scatter(
                        x=sub["local_ts"], y=sub["price"], name=f"{focus_asset} Price",
                        line=dict(color="#F8FAFC", width=2.0),
                        hovertemplate="Price: <b>$%{y:,.2f}</b><extra></extra>"
                    ),
                    secondary_y=True
                )

                if not sub.empty:
                    unique_dates = sub["local_ts"].dt.date.unique()
                    t_min, t_max = sub["local_ts"].min(), sub["local_ts"].max()
                    for d in unique_dates:
                        lon_open = pd.Timestamp(f"{d} 03:00:00", tz=LOCAL_TZ)
                        ny_open = pd.Timestamp(f"{d} 09:30:00", tz=LOCAL_TZ)
                        if t_min <= lon_open <= t_max:
                            fig.add_vline(x=lon_open.timestamp() * 1000, line_width=1, line_dash="dot", line_color="rgba(245, 158, 11, 0.55)")
                            fig.add_annotation(x=lon_open, y=1.0, yref="paper", text="LON 03:00", showarrow=False, font=dict(color="#F59E0B", size=9), yanchor="bottom")
                        if t_min <= ny_open <= t_max:
                            fig.add_vline(x=ny_open.timestamp() * 1000, line_width=1.2, line_dash="dash", line_color="rgba(56, 189, 248, 0.75)")
                            fig.add_annotation(x=ny_open, y=1.0, yref="paper", text="NY OPEN 09:30", showarrow=False, font=dict(color="#38BDF8", size=9), yanchor="bottom")

                    peak_row = sub.loc[sub["stress_bps"].idxmax()]
                    peak_time_str = peak_row["local_ts"].strftime("%I:%M %p")
                    fig.add_trace(
                        go.Scatter(
                            x=[peak_row["local_ts"]], y=[peak_row["stress_bps"] * 1.05],
                            mode="text", text=[f"👑 {peak_row['stress_bps']:.2f} BPS ({peak_time_str})"],
                            textposition="top center", textfont=dict(color="#FACC15", size=11),
                            name="Peak Spike", hoverinfo="skip"
                        ),
                        secondary_y=False
                    )

                max_bps = float(sub["stress_bps"].max()) if not sub.empty else 1.0
                fig.update_layout(
                    template="plotly_dark", paper_bgcolor="#0D1117", plot_bgcolor="#0D1117",
                    height=430, bargap=0.12, dragmode="pan",
                    margin=dict(l=10, r=42, t=38, b=12),
                    legend=dict(orientation="h", y=1.13, x=0, font=dict(size=10)),
                    xaxis=dict(
                        showgrid=True, gridcolor="#161C26", tickformat="%I:%M %p",
                        hoverformat="%b %d, %I:%M %p EST", showspikes=True, spikemode="across",
                        spikesnap="cursor", spikecolor="rgba(148, 163, 184, 0.4)", spikethickness=1
                    ),
                    hovermode="x unified"
                )
                fig.update_yaxes(title_text="Spread (BPS)", showgrid=False, range=[0, max_bps * 1.45], fixedrange=True, secondary_y=False)
                fig.update_yaxes(title_text=None, showgrid=True, gridcolor="#161C26", fixedrange=True, secondary_y=True)
                st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False, "scrollZoom": True})

            with right_col:
                st.markdown('<div class="sec-hdr">High-Conviction Cross-Desk Contagion Waves (NYC Time)</div>', unsafe_allow_html=True)
                if not contagion_df.empty:
                    clean_c = contagion_df[["minute_ts", "assets_spiking", "breakdown", "max_vol_bps"]].head(15).copy()
                    clean_c["minute_ts"] = pd.to_datetime(clean_c["minute_ts"], utc=True).dt.tz_convert(LOCAL_TZ).dt.strftime("%I:%M %p")
                    clean_c.columns = ["EST", "DESKS", "CONCURRENT PULLBACKS", "VOL BPS"]
                    st.dataframe(clean_c, use_container_width=True, height=420, hide_index=True)
                else:
                    st.info("Awaiting multi-desk contagion wave.")

except Exception as e:
    st.error(f"Telemetry Engine Disconnected: ({e})")

if auto_refresh:
    time.sleep(5)
    st.rerun()
