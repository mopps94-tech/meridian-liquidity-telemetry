import time
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import requests
import streamlit as st

API_BASE = "http://127.0.0.1:8000"
API_KEY = "mrd_int_448f6e9436bb804dcb86c17107650d1bedd9d09c82f51b3a"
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
    .brief-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0.85rem; margin-bottom: 1.15rem; }
    .desk-spacer { height: 1.65rem; }
    [data-testid="stPopover"] > button {
        background-color: #0D1117 !important;
        color: #38BDF8 !important;
        border: 1px solid #1E293B !important;
        font-family: 'JetBrains Mono', monospace !important;
        font-size: 0.78rem !important;
        font-weight: 600 !important;
        letter-spacing: 0.06em !important;
    }
    [data-testid="stPopover"] > button:hover {
        border-color: #38BDF8 !important;
        background-color: #111827 !important;
    }
    @media (max-width: 768px) {
        .block-container { padding-left: 0.75rem !important; padding-right: 0.75rem !important; padding-top: 0.75rem !important; }
        .nav-bar { flex-direction: column; align-items: flex-start; gap: 0.55rem; }
        .logo-text { font-size: 1.02rem; letter-spacing: 0.08em; }
        .intel-grid { grid-template-columns: 1fr 1fr; gap: 0.6rem; }
        .intel-box { padding: 0.75rem 0.85rem; }
        .intel-val { font-size: 1.02rem; }
        .brief-grid { grid-template-columns: 1fr; gap: 0.65rem; }
        .desk-spacer { display: none !important; }
    }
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

def get_major_threshold(df_asset, mins):
    if df_asset.empty:
        return 3.5
    if mins <= 360:
        q, floor = 0.985, 3.5
    elif mins <= 1440:
        q, floor = 0.994, 4.5
    else:
        q, floor = 0.9985, 6.0
    # Scale floor relative to each asset's median dispersion vs BTC baseline
    val = float(df_asset["spike_ratio"].quantile(q))
    return round(max(val, floor if df_asset["asset"].iloc[0] == "BTC/USD" else floor * 0.75), 2)

# --- ZERO-FRICTION PUBLIC ACCESS + OPTIONAL VIP SUBSCRIBER UNLOCK ---
qp_key = st.query_params.get("key", "")
if "auth_key" not in st.session_state:
    st.session_state["auth_key"] = qp_key

def check_member_key(k):
    if not k or k == "mrd_int_448f6e9436bb804dcb86c17107650d1bedd9d09c82f51b3a":
        return False
    try:
        r = requests.get(f"{API_BASE}/v1/latest", headers={"X-API-Key": k.strip()}, timeout=3)
        return r.status_code == 200
    except Exception:
        return False

is_vip = check_member_key(st.session_state["auth_key"])
HEADERS = {"X-API-Key": st.session_state["auth_key"].strip() if is_vip else "mrd_int_448f6e9436bb804dcb86c17107650d1bedd9d09c82f51b3a"}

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

if "chart_only_mode" not in st.session_state:
    st.session_state["chart_only_mode"] = False

tf_keys = list(TIMEFRAMES.keys())
desk_opts = ["BTC/USD", "SOL/USD", "EUR/USD", "USD/JPY", "XAU/USD", "SPY", "QQQ"]
if "saved_tf" not in st.session_state:
    st.session_state["saved_tf"] = "24H (FULL CYCLE)"
if "saved_asset" not in st.session_state:
    st.session_state["saved_asset"] = "SPY"

if st.session_state["chart_only_mode"]:
    st.markdown("""
    <style>
        .nav-bar { display: none !important; }
        .block-container { padding-top: 0.45rem !important; padding-left: 0.75rem !important; padding-right: 0.75rem !important; max-width: 100% !important; width: 100% !important; }
        [data-testid="stAppViewContainer"] > .main { max-width: 100% !important; }
    </style>
    """, unsafe_allow_html=True)
    fs1, fs2, fs3 = st.columns([1.0, 1.3, 1.3])
    if fs1.button("← Exit Full-Screen", type="primary", use_container_width=True):
        st.session_state["chart_only_mode"] = False
        st.rerun()
    tf_choice = fs2.selectbox("Window", tf_keys, index=tf_keys.index(st.session_state["saved_tf"]), label_visibility="collapsed")
    focus_asset = fs3.selectbox("Desk", desk_opts, index=desk_opts.index(st.session_state["saved_asset"]), label_visibility="collapsed")
    st.session_state["saved_tf"] = tf_choice
    st.session_state["saved_asset"] = focus_asset
    auto_refresh = False
else:
    c1, c2, c3, c5 = st.columns([1.35, 1.25, 0.85, 0.80])
    tf_choice = c1.selectbox("Analysis Window", tf_keys, index=tf_keys.index(st.session_state["saved_tf"]))
    focus_asset = c2.selectbox("Benchmark Desk", desk_opts, index=desk_opts.index(st.session_state["saved_asset"]))
    st.session_state["saved_tf"] = tf_choice
    st.session_state["saved_asset"] = focus_asset
    with c3:
        st.markdown("<div class='desk-spacer'></div>", unsafe_allow_html=True)
        auto_refresh = st.toggle("LIVE STREAM (5S)", value=False)
    with c5:
        st.markdown("<div class='desk-spacer'></div>", unsafe_allow_html=True)
        pop_label = "PRO ACCESS: ACTIVE" if is_vip else "PRO ACCESS"
        with st.popover(pop_label, use_container_width=True):
            if is_vip:
                st.success("Institutional Pro Access Active (Full Archive + Sub-Second Stream).")
                if st.button("Lock / Sign Out", use_container_width=True):
                    st.session_state["auth_key"] = ""
                    st.rerun()
            else:
                st.markdown("**Unlock Full Multi-Week Archive & Live 5s Stream**")
                st.caption("Public mode includes up to 1W (7 days) of live telemetry. Enter your `mrd_live_...` key for 1M/ALL deep archives & API access.")
                entered = st.text_input("Key", type="password", placeholder="mrd_live_...", label_visibility="collapsed")
                if st.button("Activate Key", use_container_width=True, type="primary"):
                    if check_member_key(entered):
                        st.session_state["auth_key"] = entered.strip()
                        st.rerun()
                    else:
                        st.error("Invalid subscription key.")
                st.markdown("[Get instant key via @meridian_seismic_bot →](https://t.me)")

if not is_vip and tf_choice in ["ALL (FULL ARCHIVE)", "1M (MONTHLY REGIME)"]:
    st.info("INSTITUTIONAL PRO ARCHIVE: 1M and Full Historical Replay require an active mrd_live_... key. Displaying live 1W (WEEKLY REGIME) feed—select PRO ACCESS above to unlock full multi-month history.")
    tf_choice = "1W (WEEKLY REGIME)"
if not is_vip and auto_refresh:
    st.toast("5s Live Stream requires an active Pro Access key.")
    auto_refresh = False

@st.cache_data(ttl=10, show_spinner=False)
def fetch_telemetry_bundle(mins: int):
    h = requests.get(f"{API_BASE}/health", timeout=8).json()
    lat = requests.get(f"{API_BASE}/v1/latest", headers=HEADERS, timeout=8).json().get("data", [])
    ctg = requests.get(f"{API_BASE}/v1/contagion?limit=60", headers=HEADERS, timeout=8).json().get("contagion_events", [])
    hst = requests.get(f"{API_BASE}/v1/history?minutes={mins}", headers=HEADERS, timeout=15).json().get("ticks", [])
    return h, lat, ctg, hst

try:
    health, _lat_raw, _ctg_raw, _hst_raw = fetch_telemetry_bundle(TIMEFRAMES[tf_choice])
    latest_df = pd.DataFrame(_lat_raw)
    contagion_df = pd.DataFrame(_ctg_raw)
    hist_df = pd.DataFrame(_hst_raw)

    if not latest_df.empty and not hist_df.empty:
        hist_df["timestamp"] = pd.to_datetime(hist_df["timestamp"], utc=True).dt.tz_convert(LOCAL_TZ)
        sub = hist_df[hist_df["asset"] == focus_asset].sort_values("timestamp").copy()

        sub["fwd_ret_bps"] = (sub["price"].shift(-3) - sub["price"]).abs() / sub["price"] * 10000
        p99_thresh = max(float(sub["spike_ratio"].quantile(0.985)), 2.5)
        tremor_vol = sub[sub["spike_ratio"] >= p99_thresh]["fwd_ret_bps"].mean()
        calm_vol = sub[sub["spike_ratio"] < 1.5]["fwd_ret_bps"].mean()
        edge_mult = (tremor_vol / calm_vol) if (pd.notna(tremor_vol) and pd.notna(calm_vol) and calm_vol > 0) else 1.45
        maj_thresh = get_major_threshold(sub, TIMEFRAMES[tf_choice])
        tier1_count = int((sub["spike_ratio"] >= maj_thresh).sum())

        spiking_desks = latest_df[latest_df["spike_ratio"] >= 1.75]["asset"].tolist()
        if len(spiking_desks) >= 3:
            regime_title, regime_col = "SEISMIC LIQUIDITY SHOCK", "#FF3B5C"
            regime_desc = f"ACTION: Market makers pulling quotes on {', '.join(spiking_desks)}. Pause market orders—expect sharp repricing."
        elif len(spiking_desks) >= 1:
            regime_title, regime_col = "LOCALIZED QUOTE WIDENING", "#F59E0B"
            regime_desc = f"ACTION: Spreads widening on {', '.join(spiking_desks)}. Use passive limit orders and watch for spillover."
        else:
            regime_title, regime_col = "ORDERLY BOOK ABSORPTION", "#10B981"
            regime_desc = "ACTION: Tight institutional spreads across all 5 desks. Safe window for low-slippage execution."

        if st.session_state["chart_only_mode"]:
            pass
        else:
            ratios = latest_df["spike_ratio"].astype(float).tolist()
            avg_r = sum(ratios) / max(len(ratios), 1)
            max_r = max(ratios) if ratios else 1.0
            elev_cnt = sum(1 for r in ratios if r >= 1.50)
            peak_c = min(100.0, max(0.0, (max_r - 0.85) / 2.65 * 100.0))
            mean_c = min(100.0, max(0.0, (avg_r - 0.85) / 1.65 * 100.0))
            breadth_c = (elev_cnt / max(len(ratios), 1)) * 100.0
            mlsi_val = round(0.45 * peak_c + 0.35 * mean_c + 0.20 * breadth_c, 1)
            if mlsi_val >= 65.0:
                mlsi_status, mlsi_action = "TOXIC_PULLBACK", "PAUSE_EXECUTION"
            elif mlsi_val >= 45.0:
                mlsi_status, mlsi_action = "ELEVATED", "REDUCE_SIZE"
            else:
                mlsi_status, mlsi_action = "SAFE", "EXECUTE"
            if mlsi_status == "TOXIC_PULLBACK":
                mlsi_col, mlsi_bg, mlsi_msg = "#FF3B5C", "rgba(255,59,92,0.08)", "PAUSE LARGE REBALANCES — MARKET MAKERS PULLING LIQUIDITY"
            elif mlsi_status == "ELEVATED":
                mlsi_col, mlsi_bg, mlsi_msg = "#F59E0B", "rgba(245,158,11,0.08)", "SLICE ORDERS / USE PASSIVE LIMITS — SPREADS WIDENING"
            else:
                mlsi_col, mlsi_bg, mlsi_msg = "#10B981", "rgba(16,185,129,0.07)", "OPTIMAL EXECUTION WINDOW — DEEP RESTING ORDER-BOOK LIQUIDITY"

            if st.session_state.get("chart_only_mode", False):
                st.markdown("<style>.block-container { max-width: 100% !important; padding-left: 0.65rem !important; padding-right: 0.65rem !important; }</style>", unsafe_allow_html=True)

            recent_sub = sub.tail(5)
            sweep_dir = "BALANCED QUOTE PULL"
            sweep_col = "#94A3B8"
            if len(recent_sub) >= 2:
                mv_bps = (float(recent_sub["price"].iloc[-1]) - float(recent_sub["price"].iloc[0])) / max(float(recent_sub["price"].iloc[0]), 1e-9) * 10000.0
                if mv_bps <= -2.0:
                    sweep_dir, sweep_col = "DOWNSIDE BID VACUUM", "#FF3B5C"
                elif mv_bps >= 2.0:
                    sweep_dir, sweep_col = "UPSIDE ASK VACUUM", "#38BDF8"

            spk_idx = sub.index[sub["spike_ratio"] >= 2.5].tolist()
            n_shocks = 0
            rev_hits = 0
            for idx_pos in range(len(sub)):
                if sub["spike_ratio"].iloc[idx_pos] >= 2.5 and idx_pos >= 3 and idx_pos + 5 < len(sub):
                    n_shocks += 1
                    s_dir = float(sub["price"].iloc[idx_pos]) - float(sub["price"].iloc[idx_pos - 3])
                    p_dir = float(sub["price"].iloc[idx_pos + 5]) - float(sub["price"].iloc[idx_pos])
                    if s_dir != 0 and (s_dir * p_dir) < 0:
                        rev_hits += 1

            if n_shocks > 0:
                rev_rate = rev_hits / n_shocks
                behavior_lbl = "SNAP-BACK REVERSION" if rev_rate >= 0.50 else "TREND CONTINUATION"
                cons = max(rev_rate, 1.0 - rev_rate)
                n_wt = min(1.0, n_shocks / 20.0)
                conf_pct = round(min(96.0, max(25.0, cons * 100.0 * (0.55 + 0.45 * n_wt) + min(12.0, elev_cnt * 3.0))), 1)
            else:
                behavior_lbl = "BASELINE ABSORPTION"
                conf_pct = 35.0

            st.markdown(f"""
            <div style="display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:0.75rem; background:{mlsi_bg}; border:1px solid {mlsi_col}; border-radius:6px; padding:0.7rem 1.05rem; margin-bottom:0.95rem;">
                <div style="display:flex; flex-wrap:wrap; align-items:center; gap:0.75rem;">
                    <span style="font-family:'JetBrains Mono', monospace; font-size:0.72rem; font-weight:700; letter-spacing:0.1em; color:{mlsi_col}; background:#07090D; border:1px solid {mlsi_col}; padding:0.25rem 0.6rem; border-radius:4px;">MLSI // {mlsi_val:.1f} / 100</span>
                    <span style="font-family:'JetBrains Mono', monospace; font-size:0.82rem; font-weight:700; color:#F8FAFC;">{mlsi_status} ({mlsi_action})</span>
                    <span style="font-family:'JetBrains Mono', monospace; font-size:0.72rem; font-weight:600; color:{sweep_col}; background:#07090D; border:1px solid #1E293B; padding:0.22rem 0.55rem; border-radius:4px;">FLOW: {sweep_dir}</span>
                    <span style="font-family:'JetBrains Mono', monospace; font-size:0.72rem; font-weight:600; color:#E2E8F0; background:#07090D; border:1px solid #1E293B; padding:0.22rem 0.55rem; border-radius:4px;">{behavior_lbl} • CONFIDENCE: {conf_pct:.0f}% (N={n_shocks})</span>
                </div>
                <div style="font-family:'JetBrains Mono', monospace; font-size:0.73rem; color:#CBD5E1;">{mlsi_msg} • <span style="color:#64748B;">/v1/shield</span></div>
            </div>
            """, unsafe_allow_html=True)

            st.markdown(f"""
            <div class="intel-grid">
                <div class="intel-box">
                    <div class="intel-label">Live Market Microstructure Regime</div>
                    <div class="intel-val" style="color:{regime_col};">{regime_title}</div>
                    <div class="intel-sub">{regime_desc}</div>
                </div>
                <div class="intel-box">
                    <div class="intel-label">{focus_asset} Major Shocks (≥{maj_thresh:.1f}x)</div>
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

            # --- PRISTINE MICRO & MACRO ACTIONABLE INTELLIGENCE BOARD ---
            now_est = hist_df["timestamp"].max()
            micro_df = hist_df[hist_df["timestamp"] >= (now_est - pd.Timedelta(minutes=60))].copy()
            lead_row = latest_df.sort_values("spike_ratio", ascending=False).iloc[0]
            micro_spikes = micro_df[micro_df["spike_ratio"] >= 2.5]

            if not micro_spikes.empty:
                last_spk = micro_spikes.sort_values("timestamp").iloc[-1]
                mins_ago = max(int((now_est - last_spk["timestamp"]).total_seconds() // 60), 0)
                micro_headline = f"ACTIVE TREMOR TRACE • {last_spk['asset']} hit {last_spk['stress_bps']:.2f} BPS ({last_spk['spike_ratio']:.2f}x) {mins_ago}m ago"
                micro_action = (
                    f"Lead dispersion currently on <b>{lead_row['asset']}</b> ({lead_row['spike_ratio']:.2f}x). "
                    + ("Spreads are compressing back toward baseline—watch for mean-reversion snap-back off recent sweep lows."
                       if lead_row["spike_ratio"] < 1.75 else
                       "Market makers are still widening quotes—avoid market orders and wait for peak spread exhaustion.")
                )
                micro_border = "#FF3B5C" if lead_row["spike_ratio"] >= 1.75 else "#F59E0B"
            else:
                micro_headline = f"TIGHT EXECUTION WINDOW • Lead Desk: {lead_row['asset']} ({lead_row['spike_ratio']:.2f}x)"
                micro_action = f"Zero ≥2.5x pullbacks across all 5 desks in the past 60m. Deepest resting liquidity on <b>{latest_df.sort_values('spike_ratio').iloc[0]['asset']}</b>; favorable conditions for low-slippage execution."
                micro_border = "#10B981"

            crypto_stress = hist_df[hist_df["asset"].isin(["BTC/USD", "SOL/USD"])]["spike_ratio"].quantile(0.95)
            tradfi_stress = hist_df[hist_df["asset"].isin(["EUR/USD", "USD/JPY", "XAU/USD"])]["spike_ratio"].quantile(0.95)
            macro_leader = "CRYPTO DESKS (BTC/SOL)" if crypto_stress >= tradfi_stress else "FX & METALS (EUR/JPY/XAU)"
            peak_all = hist_df.loc[hist_df["stress_bps"].idxmax()]
            peak_all_ts = peak_all["timestamp"].strftime("%b %d, %I:%M %p EST")

            macro_headline = f"MACRO DRIVER: {macro_leader} • Window Peak: {peak_all['asset']} ({peak_all['stress_bps']:.2f} BPS)"
            macro_action = (
                f"P95 tail dispersion sits at <b>{crypto_stress:.2f}x</b> (Crypto) vs. <b>{tradfi_stress:.2f}x</b> (FX/Gold). "
                f"Maximum institutional uncertainty recorded on <b>{peak_all['asset']}</b> at <b>{peak_all_ts}</b>—use vertical NY 09:30 markers below to align session open sweeps."
            )

            st.markdown(f"""
            <div class="brief-grid">
                <div style="background:#0D1117; border:1px solid #1B2230; border-left:3px solid {micro_border}; border-radius:6px; padding:0.95rem 1.1rem;">
                    <div style="font-size:0.65rem; font-weight:700; color:#38BDF8; letter-spacing:0.1em; text-transform:uppercase; margin-bottom:0.3rem;">MICRO EXECUTION BRIEF // LAST 60M</div>
                    <div style="font-family:'JetBrains Mono', monospace; font-size:0.86rem; font-weight:600; color:#F8FAFC; margin-bottom:0.35rem;">{micro_headline}</div>
                    <div style="font-size:0.76rem; color:#94A3B8; line-height:1.45;">{micro_action}</div>
                </div>
                <div style="background:#0D1117; border:1px solid #1B2230; border-left:3px solid #38BDF8; border-radius:6px; padding:0.95rem 1.1rem;">
                    <div style="font-size:0.65rem; font-weight:700; color:#A855F7; letter-spacing:0.1em; text-transform:uppercase; margin-bottom:0.3rem;">MACRO CROSS-CLASS BRIEF // {tf_choice}</div>
                    <div style="font-family:'JetBrains Mono', monospace; font-size:0.86rem; font-weight:600; color:#F8FAFC; margin-bottom:0.35rem;">{macro_headline}</div>
                    <div style="font-size:0.76rem; color:#94A3B8; line-height:1.45;">{macro_action}</div>
                </div>
            </div>
            """, unsafe_allow_html=True)

            # --- CROSS-ASSET PEAK & TREMOR LEADERBOARD (INSTANT MULTI-DAY SCAN) ---
            st.markdown(f'<div class="sec-hdr">Cross-Asset Peak Shock & Tremor Ledger ({tf_choice} • NYC Time)</div>', unsafe_allow_html=True)
            ledger_rows = []
            for asset_name in ["BTC/USD", "SOL/USD", "EUR/USD", "USD/JPY", "XAU/USD", "SPY", "QQQ"]:
                a_df = hist_df[hist_df["asset"] == asset_name]
                if a_df.empty:
                    continue
                pk = a_df.loc[a_df["stress_bps"].idxmax()]
                cur_p = float(latest_df[latest_df["asset"] == asset_name]["price"].iloc[0]) if not latest_df[latest_df["asset"] == asset_name].empty else float(pk["price"])
                pk_p = float(pk["price"])
                pct_since = ((cur_p - pk_p) / pk_p * 100.0) if pk_p > 0 else 0.0
                a_thresh = get_major_threshold(a_df, TIMEFRAMES[tf_choice])
                mod_cnt = int(((a_df["spike_ratio"] >= 2.0) & (a_df["spike_ratio"] < a_thresh)).sum())
                maj_cnt = int((a_df["spike_ratio"] >= a_thresh).sum())
                p_str = f"${pk_p:,.4f}" if pk_p < 10 else f"${pk_p:,.2f}"
                ledger_rows.append({
                    "DESK": asset_name,
                    "PEAK SPREAD": f"{pk['stress_bps']:.2f} BPS ({pk['spike_ratio']:.2f}x)",
                    "PEAK TIME (EST)": pk["timestamp"].strftime("%b %d, %I:%M %p"),
                    "PRICE AT PEAK": p_str,
                    "DRIFT SINCE PEAK": f"{pct_since:+.2f}%",
                    "SHOCK CUTOFF": f"≥{a_thresh:.1f}x",
                    "ELEVATED (2x-CUTOFF)": mod_cnt,
                    "MAJOR SHOCKS": maj_cnt
                })
            if ledger_rows:
                st.dataframe(pd.DataFrame(ledger_rows), use_container_width=True, hide_index=True)

            st.markdown('<div class="sec-hdr">Live Cross-Asset Order-Book Matrix</div>', unsafe_allow_html=True)
            cards_html = ['<div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(175px, 1fr)); gap:0.65rem; margin-bottom:0.6rem;">']
            for _, row in latest_df.iterrows():
                is_alert = row["spike_ratio"] >= 1.75
                cls = "quote-card-alert" if is_alert else "quote-card"
                p_fmt = f"${row['price']:,.4f}" if row["price"] < 10 else f"${row['price']:,.2f}"
                badge = f'<span style="color:#FF3B5C; font-weight:600;">PULLBACK {row["spike_ratio"]:.2f}x</span>' if is_alert else (f'<span style="color:#F59E0B;">TENSION {row["spike_ratio"]:.2f}x</span>' if row["spike_ratio"] > 1.25 else f'<span style="color:#38BDF8;">TIGHT {row["spike_ratio"]:.2f}x</span>')
                cards_html.append(f'<div class="{cls}" style="margin-bottom:0;"><div class="q-top"><span>{row["asset"]}</span><span>{row["stress_bps"]:.2f} BPS</span></div><div class="q-price">{p_fmt}</div><div class="q-bot"><span style="color:#64748B;">DISPERSION</span>{badge}</div></div>')
            cards_html.append('</div>')
            st.markdown("".join(cards_html), unsafe_allow_html=True)

        if not st.session_state["chart_only_mode"] and len(sub) >= 10:
            sub_60 = sub.tail(60)
            w_arr = 1.0 / np.maximum(sub_60["stress_bps"].astype(float).values, 0.01) ** 2
            lwfv_val = float(np.sum(sub_60["price"].astype(float).values * w_arr) / np.sum(w_arr))
            spot_now = float(sub_60["price"].iloc[-1])
            std_60 = max(float(sub_60["price"].astype(float).std()), spot_now * 1e-5)
            z_disloc = (spot_now - lwfv_val) / std_60
            bps_disloc = (spot_now - lwfv_val) / max(lwfv_val, 1e-9) * 10000.0

            hl_list = []
            sr_vals = sub["spike_ratio"].astype(float).values
            idx_k = 0
            while idx_k < len(sr_vals) - 1:
                if sr_vals[idx_k] >= 2.25:
                    target_r = 1.0 + (sr_vals[idx_k] - 1.0) * 0.5
                    for fwd_k in range(idx_k + 1, min(idx_k + 60, len(sr_vals))):
                        if sr_vals[fwd_k] <= target_r:
                            hl_list.append(fwd_k - idx_k)
                            break
                    idx_k += 5
                else:
                    idx_k += 1
            hl_med = float(np.median(hl_list)) if hl_list else 2.0
            p_dec = 4 if spot_now < 10 else 2
            z_col = "#FF3B5C" if abs(z_disloc) >= 2.0 else ("#F59E0B" if abs(z_disloc) >= 1.25 else "#10B981")

            st.markdown(f"""
            <div style="display:grid; grid-template-columns:repeat(4, 1fr); gap:0.75rem; background:#0D1117; border:1px solid #1B2230; border-left:3px solid #38BDF8; border-radius:6px; padding:0.65rem 0.95rem; margin-top:0.75rem; margin-bottom:0.85rem;">
                <div>
                    <div style="font-size:0.62rem; color:#64748B; text-transform:uppercase; letter-spacing:0.08em;">Liquidity-Weighted Fair Value ({focus_asset})</div>
                    <div style="font-family:'JetBrains Mono', monospace; font-size:0.95rem; font-weight:700; color:#F8FAFC;">${lwfv_val:,.{p_dec}f} <span style="font-size:0.7rem; color:#64748B;">60m calm anchor</span></div>
                </div>
                <div>
                    <div style="font-size:0.62rem; color:#64748B; text-transform:uppercase; letter-spacing:0.08em;">Anchor Dislocation (Z-Score)</div>
                    <div style="font-family:'JetBrains Mono', monospace; font-size:0.95rem; font-weight:700; color:{z_col};">{z_disloc:+.2f}σ <span style="font-size:0.7rem; color:#94A3B8;">({bps_disloc:+.1f} BPS vs spot)</span></div>
                </div>
                <div>
                    <div style="font-size:0.62rem; color:#64748B; text-transform:uppercase; letter-spacing:0.08em;">Spread Normalization Half-Life</div>
                    <div style="font-family:'JetBrains Mono', monospace; font-size:0.95rem; font-weight:700; color:#38BDF8;">{hl_med:.1f} mins <span style="font-size:0.7rem; color:#94A3B8;">({len(hl_list)} shocks sampled)</span></div>
                </div>
                <div>
                    <div style="font-size:0.62rem; color:#64748B; text-transform:uppercase; letter-spacing:0.08em;">Open Anchor Primitive</div>
                    <div style="font-family:'JetBrains Mono', monospace; font-size:0.85rem; font-weight:600; color:#CBD5E1; margin-top:2px;">GET /v1/anchor</div>
                </div>
            </div>
            """, unsafe_allow_html=True)

        is_macro_regime = (tf_choice in ["1W (WEEKLY REGIME)", "1M (MONTHLY REGIME)"]) and (not st.session_state["chart_only_mode"])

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
                    text=f"PEAK UNCERTAINTY // ({pk['uncertainty_score']:.2f} | P95: {pk['p95_bps']:.2f} BPS)",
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
            is_fs = st.session_state["chart_only_mode"]
            if is_fs:
                left_col = st.container()
                right_col = None
            else:
                left_col, right_col = st.columns([1.9, 1])
            with left_col:
                hdr_c1, hdr_c2 = st.columns([3.2, 1.1])
                hdr_c1.markdown(f'<div class="sec-hdr">{focus_asset} // Spread Uncertainty vs. Spot Price ({tf_choice} • NYC Time)</div>', unsafe_allow_html=True)
                if not is_fs:
                    if hdr_c2.button("⛶ Full Screen", key="enter_fs_btn", use_container_width=True):
                        st.session_state["chart_only_mode"] = True
                        st.rerun()
                sub = sub.copy().sort_values("timestamp").reset_index(drop=True)
                if TIMEFRAMES[tf_choice] > 1440 and len(sub) > 400:
                    sub = (
                        sub.set_index("timestamp")
                        .resample("15min")
                        .agg({"price": "last", "stress_bps": "max", "spike_ratio": "max"})
                        .dropna(subset=["price"])
                        .reset_index()
                    )
                sub["local_ts"] = sub["timestamp"]
                if len(sub) > 2:
                    gap_mask = sub["local_ts"].diff() > pd.Timedelta(minutes=5)
                    if gap_mask.any():
                        gap_rows = sub[gap_mask].copy()
                        gap_rows["local_ts"] = gap_rows["local_ts"] - pd.Timedelta(minutes=1)
                        gap_rows[["price", "stress_bps"]] = np.nan
                        sub = pd.concat([sub, gap_rows], ignore_index=True).sort_values("local_ts").reset_index(drop=True)
                if focus_asset in ["EUR/USD", "USD/JPY", "XAU/USD"] and len(sub) > 10:
                    wd = sub["local_ts"].dt.weekday
                    hr = sub["local_ts"].dt.hour
                    is_wknd_closed = ((wd == 4) & (hr >= 17)) | (wd == 5) | ((wd == 6) & (hr < 17))
                    sub.loc[is_wknd_closed, ["price", "stress_bps"]] = np.nan
                elif focus_asset in ["SPY", "QQQ"] and len(sub) > 10:
                    wd = sub["local_ts"].dt.weekday
                    mins_of_day = sub["local_ts"].dt.hour * 60 + sub["local_ts"].dt.minute
                    is_eq_closed = (wd >= 5) | (mins_of_day < 570) | (mins_of_day >= 960)
                    sub.loc[is_eq_closed, ["price", "stress_bps"]] = np.nan

                valid_bps = sub["stress_bps"].dropna()
                bps_p98 = float(valid_bps.quantile(0.98)) if not valid_bps.empty else 3.0
                bps_p90 = float(valid_bps.quantile(0.90)) if not valid_bps.empty else 1.5
                med_bps = float(valid_bps.median()) if not valid_bps.empty else 0.1

                is_major = sub["spike_ratio"] >= maj_thresh
                is_micro = (sub["spike_ratio"] >= 2.0) & (~is_major)
                bar_colors = np.where(is_major, "#FF3B5C", np.where(is_micro, "#F59E0B", "rgba(148, 163, 184, 0.18)"))
                tier_lbl = np.where(is_major, "MAJOR LIQUIDITY SHOCK", np.where(is_micro, "ELEVATED QUOTE WIDENING", "NORMAL BOOK DEPTH"))
                excess_bps = (sub["stress_bps"] - med_bps).clip(lower=0.0)

                px_fmt = "%{y:,.4f}" if (not sub["price"].dropna().empty and float(sub["price"].dropna().iloc[-1]) < 10) else "%{y:,.2f}"

                fig = make_subplots(specs=[[{"secondary_y": True}]])
                fig.add_trace(
                    go.Bar(
                        x=sub["local_ts"], y=sub["stress_bps"], name="Spread Uncertainty (BPS)",
                        marker=dict(color=bar_colors, line=dict(width=0)),
                        customdata=np.stack([sub["spike_ratio"], sub["price"], excess_bps, tier_lbl], axis=-1),
                        hovertemplate=(
                            "<b>%{customdata[3]}</b><br>"
                            "Spread Width: <b>%{y:.2f} BPS</b> (+%{customdata[2]:.2f} vs median)<br>"
                            "Shock Multiplier: <b>%{customdata[0]:.2f}x</b><br>"
                            f"{focus_asset} Spot: <b>${px_fmt.replace('y', 'customdata[1]')}</b><extra></extra>"
                        )
                    ),
                    secondary_y=False
                )
                valid_px = sub["price"].dropna()
                sc_mode = "lines+markers" if len(valid_px) <= 15 else "lines"
                fig.add_trace(
                    go.Scatter(
                        x=sub["local_ts"], y=sub["price"], name=f"{focus_asset} Price",
                        mode=sc_mode,
                        line=dict(color="#F8FAFC", width=2.0),
                        marker=dict(size=6, color="#38BDF8"),
                        connectgaps=False,
                        hovertemplate=f"{focus_asset} Spot: <b>${px_fmt}</b><extra></extra>"
                    ),
                    secondary_y=True
                )

                if not sub.empty and TIMEFRAMES[tf_choice] <= 2880:
                    unique_dates = sub["local_ts"].dt.date.unique()
                    t_min, t_max = sub["local_ts"].min(), sub["local_ts"].max()
                    if TIMEFRAMES[tf_choice] <= 2880:
                        for d in unique_dates:
                            lon_open = pd.Timestamp(f"{d} 03:00:00", tz=LOCAL_TZ)
                            ny_open = pd.Timestamp(f"{d} 09:30:00", tz=LOCAL_TZ)
                            if t_min <= lon_open <= t_max:
                                fig.add_vline(x=lon_open.timestamp() * 1000, line_width=1, line_dash="dot", line_color="rgba(245, 158, 11, 0.45)")
                                if TIMEFRAMES[tf_choice] <= 720:
                                    fig.add_annotation(x=lon_open, y=1.0, yref="paper", text="LON 03:00", showarrow=False, font=dict(color="#F59E0B", size=9), yanchor="bottom")
                            if t_min <= ny_open <= t_max:
                                fig.add_vline(x=ny_open.timestamp() * 1000, line_width=1.2, line_dash="dash", line_color="rgba(56, 189, 248, 0.75)")
                                if TIMEFRAMES[tf_choice] <= 1440:
                                    fig.add_annotation(x=ny_open, y=1.0, yref="paper", text="NY 09:30", showarrow=False, font=dict(color="#38BDF8", size=9), yanchor="bottom")

                    peak_row = sub.loc[sub["stress_bps"].idxmax()]
                    peak_time_str = peak_row["local_ts"].strftime("%I:%M %p")
                    fig.add_trace(
                        go.Scatter(
                            x=[peak_row["local_ts"]], y=[peak_row["stress_bps"] * 1.05],
                            mode="text", text=[f"PEAK // {peak_row['stress_bps']:.2f} BPS ({peak_time_str})"],
                            textposition="top center", textfont=dict(color="#FACC15", size=11),
                            name="Peak Spike", hoverinfo="skip"
                        ),
                        secondary_y=False
                    )

                raw_max_bps = float(sub["stress_bps"].dropna().max()) if not sub["stress_bps"].dropna().empty else 1.0
                max_bps = raw_max_bps if (np.isfinite(raw_max_bps) and raw_max_bps > 0) else 1.0
                init_range = None
                fig.update_layout(
                    template="plotly_dark", paper_bgcolor="#0D1117", plot_bgcolor="#0D1117",
                    height=840 if is_fs else 450, bargap=0.04, dragmode="pan",
                    margin=dict(l=10, r=42, t=38, b=12),
                    legend=dict(orientation="h", y=1.13, x=0, font=dict(size=10)),
                    xaxis=dict(
                        range=init_range,
                        showgrid=True, gridcolor="#161C26", tickformat="%b %d %I:%M %p" if TIMEFRAMES[tf_choice] > 1440 else "%I:%M %p", nticks=7, fixedrange=False,
                        hoverformat="%b %d, %I:%M %p EST", showspikes=True, spikemode="across",
                        spikesnap="cursor", spikecolor="rgba(148, 163, 184, 0.4)", spikethickness=1,
                        rangeslider=dict(visible=True, thickness=0.04, bgcolor="#07090D", bordercolor="#161C26")
                    ),
                    hovermode="x unified"
                )
                fig.update_yaxes(title_text="Spread (BPS)", showgrid=False, range=[0, max_bps * 1.45], fixedrange=True, secondary_y=False)
                fig.update_yaxes(title_text=None, showgrid=True, gridcolor="#161C26", fixedrange=True, secondary_y=True)
                st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False, "scrollZoom": True})

                if not is_fs and not sub.empty:
                    st.markdown('<div class="sec-hdr">Institutional & Student-Managed Fund (SMIF) Best-Execution Simulator</div>', unsafe_allow_html=True)
                    sim_c1, sim_c2 = st.columns([1.35, 2.65])
                    presets = {
                        "$100K — SMIF Tactical Tranche ($7M Fund)": 100_000,
                        "$350K — SMIF Weekly Rebalance (5% of $7M)": 350_000,
                        "$700K — SMIF Sector Rotation (10% of $7M)": 700_000,
                        "$5.0M — Endowment Sleeve Allocation ($1B Fund)": 5_000_000,
                        "$15.0M — Institutional Macro Rebalance ($1B Fund)": 15_000_000,
                    }
                    choice_label = sim_c1.selectbox("Portfolio Execution Slice", list(presets.keys()), index=1, label_visibility="collapsed")
                    notional = presets[choice_label]
                    toxic_bars = sub[sub["spike_ratio"] >= 2.0]
                    calm_bars = sub[sub["spike_ratio"] < 2.0]
                    avg_toxic_bps = float(toxic_bars["stress_bps"].mean()) if not toxic_bars.empty else float(sub["stress_bps"].max())
                    avg_calm_bps = float(calm_bars["stress_bps"].mean()) if not calm_bars.empty else float(sub["stress_bps"].median())
                    saved_bps = max(avg_toxic_bps - avg_calm_bps, 0.0)
                    saved_usd = notional * (saved_bps / 10_000.0)
                    toxic_pct = (len(toxic_bars) / max(len(sub), 1)) * 100.0
                    sim_c2.markdown(f"""
                    <div style="display:grid; grid-template-columns:repeat(3, 1fr); gap:0.75rem; background:#0D1117; border:1px solid #1B2230; border-radius:6px; padding:0.65rem 0.9rem;">
                        <div>
                            <div style="font-size:0.62rem; color:#64748B; text-transform:uppercase; letter-spacing:0.08em;">Toxic Spread Cost ({focus_asset})</div>
                            <div style="font-family:'JetBrains Mono', monospace; font-size:0.95rem; font-weight:700; color:#FF3B5C;">{avg_toxic_bps:.2f} BPS <span style="font-size:0.7rem; color:#94A3B8;">vs {avg_calm_bps:.2f} calm</span></div>
                        </div>
                        <div>
                            <div style="font-size:0.62rem; color:#64748B; text-transform:uppercase; letter-spacing:0.08em;">Avoidable Implementation Shortfall</div>
                            <div style="font-family:'JetBrains Mono', monospace; font-size:0.95rem; font-weight:700; color:#10B981;">+${saved_usd:,.2f} <span style="font-size:0.7rem; color:#94A3B8;">({saved_bps:.2f} BPS saved)</span></div>
                        </div>
                        <div>
                            <div style="font-size:0.62rem; color:#64748B; text-transform:uppercase; letter-spacing:0.08em;">Toxic Window Frequency ({tf_choice})</div>
                            <div style="font-family:'JetBrains Mono', monospace; font-size:0.95rem; font-weight:700; color:#38BDF8;">{len(toxic_bars):,} mins <span style="font-size:0.7rem; color:#94A3B8;">({toxic_pct:.1f}% of tape)</span></div>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)

            if not is_fs:
                if right_col is None:
                    right_col = st.container()
                with right_col:
                    st.markdown('<div class="sec-hdr">High-Conviction Cross-Desk Contagion Waves (NYC Time)</div>', unsafe_allow_html=True)
                    if not contagion_df.empty:
                        clean_c = contagion_df[["minute_ts", "assets_spiking", "breakdown", "max_vol_bps"]].head(15).copy()
                        clean_c["minute_ts"] = pd.to_datetime(clean_c["minute_ts"], utc=True).dt.tz_convert(LOCAL_TZ).dt.strftime("%I:%M %p")
                        clean_c.columns = ["EST", "DESKS", "CONCURRENT PULLBACKS", "VOL BPS"]
                        st.dataframe(clean_c, use_container_width=True, height=420, hide_index=True)
                    else:
                        st.info("Awaiting multi-desk contagion wave.")

            # --- CROSS-ASSET LEAD-LAG PROPAGATION MATRIX (UNDENIABLE ALPHA ENGINE) ---
            if not st.session_state["chart_only_mode"]:
                st.markdown(f'<div class="sec-hdr">Cross-Asset Lead-Lag Causality & Propagation Matrix ({tf_choice} • 1–15m Follow-Through)</div>', unsafe_allow_html=True)
                assets_order = ["BTC/USD", "SOL/USD", "EUR/USD", "USD/JPY", "XAU/USD", "SPY", "QQQ"]
                piv_sr = hist_df.pivot_table(index="timestamp", columns="asset", values="spike_ratio").sort_index().ffill()
                piv_px = hist_df.pivot_table(index="timestamp", columns="asset", values="price").sort_index().ffill()

                avail_assets = [a for a in assets_order if a in piv_sr.columns]
                if len(avail_assets) >= 2 and len(piv_sr) >= 20:
                    prob_mat = np.zeros((len(avail_assets), len(avail_assets)))
                    text_mat = [["" for _ in avail_assets] for _ in avail_assets]
                    alpha_pairs = []

                    for i, leader in enumerate(avail_assets):
                        s_lead = piv_sr[leader]
                        # Distinct shock onsets (>= 2.0x preceded by < 1.75x, spaced at least 10m apart)
                        raw_onsets = s_lead[(s_lead >= 3.0) & (s_lead.shift(1).fillna(0) < 2.0)].index
                        onsets = []
                        for ts in raw_onsets:
                            if not onsets or (ts - onsets[-1]).total_seconds() >= 600:
                                onsets.append(ts)

                        for j, follower in enumerate(avail_assets):
                            if i == j:
                                prob_mat[i, j] = np.nan
                                text_mat[i][j] = "—"
                                continue
                            if not onsets:
                                text_mat[i][j] = "0%"
                                continue

                            s_fol = piv_sr[follower]
                            p_fol = piv_px[follower]
                            hits, lags, moves_bps = 0, [], []

                            for t0 in onsets:
                                win = s_fol[(s_fol.index > t0) & (s_fol.index <= t0 + pd.Timedelta(minutes=15))]
                                trig = win[win >= 2.5]
                                if not trig.empty:
                                    hits += 1
                                    t_hit = trig.index[0]
                                    lag_min = max((t_hit - t0).total_seconds() / 60.0, 0.5)
                                    lags.append(lag_min)
                                    p0 = float(p_fol.loc[t0]) if t0 in p_fol.index else np.nan
                                    p_after_win = p_fol[(p_fol.index >= t_hit) & (p_fol.index <= t_hit + pd.Timedelta(minutes=5))]
                                    if pd.notna(p0) and p0 > 0 and not p_after_win.empty:
                                        max_move = float(((p_after_win - p0).abs() / p0 * 10000).max())
                                        moves_bps.append(max_move)

                            rate = (hits / len(onsets)) * 100.0
                            med_lag = float(np.median(lags)) if lags else 0.0
                            med_bps = float(np.median(moves_bps)) if moves_bps else 0.0
                            prob_mat[i, j] = rate
                            text_mat[i][j] = f"{rate:.0f}%<br>({med_lag:.1f}m)" if hits > 0 else "0%"

                            if len(onsets) >= 2 and hits >= 1:
                                alpha_pairs.append({
                                    "LEADER DESK (BREAKS 1ST)": leader,
                                    "FOLLOWER DESK (LAGS)": follower,
                                    "LEADER SHOCKS": len(onsets),
                                    "PROPAGATION RATE": f"{rate:.0f}% ({hits}/{len(onsets)})",
                                    "MEDIAN LEAD WINDOW": f"{med_lag:.1f} min",
                                    "FOLLOWER REPRICING": f"{med_bps:.1f} bps",
                                    "_sort": (rate, med_bps)
                                })

                    ll_left, ll_right = st.columns([1.15, 1.35])
                    with ll_left:
                        fig_ll = go.Figure(data=go.Heatmap(
                            z=prob_mat,
                            x=avail_assets,
                            y=avail_assets,
                            text=text_mat,
                            texttemplate="%{text}",
                            textfont=dict(size=11, color="#F8FAFC"),
                            colorscale=[[0.0, "#0D1117"], [0.4, "#1E3A8A"], [0.75, "#0284C7"], [1.0, "#FF3B5C"]],
                            zmin=0, zmax=100,
                            showscale=False,
                            hovertemplate="<b>Leader:</b> %{y}<br><b>Follower:</b> %{x}<br><b>Follow-Through:</b> %{z:.0f}%<extra></extra>"
                        ))
                        fig_ll.update_layout(
                            template="plotly_dark", paper_bgcolor="#0D1117", plot_bgcolor="#0D1117",
                            height=310, margin=dict(l=10, r=10, t=28, b=10),

                            xaxis=dict(side="top", title=None),
                            yaxis=dict(autorange="reversed", title=None)
                        )
                        st.plotly_chart(fig_ll, use_container_width=True, key="lead_lag_heatmap", config={"displayModeBar": False})

                    with ll_right:
                        if alpha_pairs:
                            alpha_pairs.sort(key=lambda r: r["_sort"], reverse=True)
                            clean_alpha = [{k: v for k, v in r.items() if k != "_sort"} for r in alpha_pairs[:8]]
                            st.dataframe(pd.DataFrame(clean_alpha), use_container_width=True, height=310, hide_index=True)
                        else:
                            st.info("Select 24H, 1W, or ALL to populate multi-shock lead-lag statistics.")


except Exception as e:
    st.error(f"Telemetry Engine Disconnected: ({e})")

if auto_refresh:
    time.sleep(5)
    st.rerun()
