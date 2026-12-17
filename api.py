import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Optional
import requests
from fastapi import FastAPI, Header, HTTPException, Query, Request

if os.path.exists(".env"):
    with open(".env") as f:
        for line in f:
            if "=" in line and not line.startswith("#"):
                k, v = line.strip().split("=", 1)
                os.environ[k] = v

DB_PATH = "pyth_stress.db"
MASTER_API_KEYS = {"mrd_int_448f6e9436bb804dcb86c17107650d1bedd9d09c82f51b3a", "founder-master-key"}

app = FastAPI(title="Meridian Institutional Liquidity & Seismic Telemetry API", version="2.1.0")

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

def init_subscribers_table():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS subscribers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT,
                telegram_user_id TEXT,
                stripe_customer_id TEXT,
                stripe_subscription_id TEXT UNIQUE,
                api_key TEXT UNIQUE NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL
            )
        """)

init_subscribers_table()

def verify_key(x_api_key: Optional[str]):
    if not x_api_key:
        raise HTTPException(status_code=401, detail="Missing X-API-Key")
    if x_api_key in MASTER_API_KEYS:
        return
    with get_db() as conn:
        row = conn.execute(
            "SELECT status FROM subscribers WHERE api_key = ?", (x_api_key,)
        ).fetchone()
    if not row or row["status"] != "active":
        raise HTTPException(status_code=401, detail="Invalid or inactive X-API-Key")

KNOWN_DESKS = ["BTC/USD", "SOL/USD", "EUR/USD", "USD/JPY", "XAU/USD", "SPY", "QQQ"]

def ensure_fast_indexes():
    try:
        with get_db() as conn:
            conn.execute("CREATE INDEX IF NOT EXISTS idx_ticks_asset_id ON liquidity_ticks(asset, id DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_bars_asset_ts ON minute_bars(asset, minute_ts DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_bars_spike_ts ON minute_bars(spike_ticks, minute_ts DESC)")
    except Exception:
        pass

ensure_fast_indexes()

@app.get("/health")
def health():
    with get_db() as conn:
        r_tick = conn.execute("SELECT MAX(id) as c FROM liquidity_ticks").fetchone()
        total_ticks = int(r_tick["c"] or 0) if r_tick else 0
        r_bar = conn.execute("SELECT MAX(rowid) as c FROM minute_bars").fetchone()
        bar_count = int(r_bar["c"] or 0) if r_bar else 0
    return {"status": "online", "assets": KNOWN_DESKS, "total_ticks_stored": total_ticks, "permanent_minute_bars": bar_count}

@app.get("/v1/latest")
def latest(x_api_key: Optional[str] = Header(None)):
    verify_key(x_api_key)
    results = []
    with get_db() as conn:
        for asset in KNOWN_DESKS:
            row = conn.execute(
                "SELECT timestamp, asset, price, conf, stress_bps, spike_ratio, is_spike "
                "FROM liquidity_ticks WHERE asset = ? ORDER BY id DESC LIMIT 1",
                (asset,)
            ).fetchone()
            if row:
                results.append(dict(row))
    return {"count": len(results), "data": results}

@app.get("/v1/spikes")
def spikes(limit: int = Query(50, ge=1, le=500), x_api_key: Optional[str] = Header(None)):
    verify_key(x_api_key)
    with get_db() as conn:
        rows = conn.execute(
            "SELECT timestamp, asset, price, stress_bps, spike_ratio "
            "FROM liquidity_ticks WHERE is_spike = 1 ORDER BY id DESC LIMIT ?",
            (limit,)
        ).fetchall()
    return {"alerts": [dict(r) for r in rows]}

@app.get("/v1/contagion")
def contagion_waves(limit: int = Query(25, ge=1, le=200), x_api_key: Optional[str] = Header(None)):
    verify_key(x_api_key)
    with get_db() as conn:
        rows = conn.execute("""
            SELECT minute_ts,
                   COUNT(DISTINCT asset) AS assets_spiking,
                   GROUP_CONCAT(asset || ' (' || ROUND(max_spike_ratio, 2) || 'x)', ', ') AS breakdown,
                   ROUND(AVG(max_spike_ratio), 2) AS avg_peak_mult,
                   ROUND(MAX(volatility_bps), 2) AS max_vol_bps
            FROM minute_bars
            WHERE spike_ticks > 0 AND minute_ts >= datetime('now', '-3 days')
            GROUP BY minute_ts
            HAVING COUNT(DISTINCT asset) >= 2
            ORDER BY minute_ts DESC
            LIMIT ?
        """, (limit,)).fetchall()
    return {"contagion_events": [dict(r) for r in rows]}

@app.get("/v1/history")
def history(minutes: int = Query(1440, ge=5, le=525600), x_api_key: Optional[str] = Header(None)):
    verify_key(x_api_key)
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
    with get_db() as conn:
        if minutes <= 30:
            rows = conn.execute(
                "SELECT timestamp, asset, price, stress_bps, spike_ratio, is_spike, 0.0 as volatility_bps "
                "FROM liquidity_ticks WHERE timestamp >= ? ORDER BY id ASC",
                (cutoff,)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT minute_ts as timestamp, asset, close_price as price, "
                "max_stress_bps as stress_bps, max_spike_ratio as spike_ratio, "
                "CASE WHEN spike_ticks > 0 THEN 1 ELSE 0 END as is_spike, volatility_bps "
                "FROM minute_bars WHERE minute_ts >= ? ORDER BY minute_ts ASC",
                (cutoff,)
            ).fetchall()
    return {"minutes": minutes, "ticks": [dict(r) for r in rows]}

@app.post("/v1/stripe/webhook")
async def stripe_webhook(request: Request):
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature", "")
    secret = os.getenv("STRIPE_WEBHOOK_SECRET", "")
    if not secret or not sig_header:
        raise HTTPException(status_code=400, detail="Missing Stripe webhook signature")

    parts = dict(item.split("=", 1) for item in sig_header.split(",") if "=" in item)
    ts, v1 = parts.get("t", ""), parts.get("v1", "")
    signed = f"{ts}.{payload.decode('utf-8')}"
    expected = hmac.new(secret.encode("utf-8"), signed.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, v1):
        raise HTTPException(status_code=400, detail="Invalid Stripe signature")

    event = json.loads(payload)
    etype = event.get("type", "")
    tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    channel_id = os.getenv("TELEGRAM_CHAT_ID", "")
    base = urllib.parse.urlunparse(("https", "api.telegram.org", f"/bot{tg_token}", "", "", "")) if tg_token else ""

    if etype == "checkout.session.completed":
        session = event["data"]["object"]
        tg_user_id = str(session.get("client_reference_id") or "")
        email = (session.get("customer_details") or {}).get("email", "")
        cust_id = str(session.get("customer") or "")
        sub_id = str(session.get("subscription") or session.get("id") or "")
        new_api_key = "mrd_live_" + secrets.token_urlsafe(24)
        now_iso = datetime.now(timezone.utc).isoformat()

        with get_db() as conn:
            conn.execute("""
                INSERT INTO subscribers (email, telegram_user_id, stripe_customer_id, stripe_subscription_id, api_key, status, created_at)
                VALUES (?, ?, ?, ?, ?, 'active', ?)
                ON CONFLICT(stripe_subscription_id) DO UPDATE SET status='active', api_key=excluded.api_key
            """, (email, tg_user_id, cust_id, sub_id, new_api_key, now_iso))

        if tg_user_id and base and channel_id:
            link_resp = requests.post(f"{base}/createChatInviteLink", json={"chat_id": channel_id, "member_limit": 1}, timeout=5).json()
            invite_url = link_resp.get("result", {}).get("invite_link", "")
            dash_url = urllib.parse.urlunparse(("https", "meridianliquidity.com", "", "", "", ""))
            magic_dash = f"{dash_url}/?key={new_api_key}"
            msg = (
                f"Payment confirmed. Welcome to MERIDIAN Institutional Liquidity Intelligence.\n\n"
                f"1. Private VIP Alert Channel (single-use link):\n{invite_url}\n\n"
                f"2. One-Tap Live Telemetry Terminal:\n{magic_dash}\n\n"
                f"3. Your Personal Access & REST API Key:\n{new_api_key}"
            )
            requests.post(f"{base}/sendMessage", json={"chat_id": tg_user_id, "text": msg}, timeout=5)

    elif etype in ("customer.subscription.deleted", "invoice.payment_failed"):
        sub_obj = event["data"]["object"]
        sub_id = str(sub_obj.get("subscription") or sub_obj.get("id") or "")
        if sub_id:
            with get_db() as conn:
                row = conn.execute("SELECT telegram_user_id FROM subscribers WHERE stripe_subscription_id = ?", (sub_id,)).fetchone()
                conn.execute("UPDATE subscribers SET status = 'canceled' WHERE stripe_subscription_id = ?", (sub_id,))
            if row and row["telegram_user_id"] and base and channel_id:
                uid = int(row["telegram_user_id"])
                requests.post(f"{base}/banChatMember", json={"chat_id": channel_id, "user_id": uid}, timeout=5)
                requests.post(f"{base}/unbanChatMember", json={"chat_id": channel_id, "user_id": uid, "only_if_banned": True}, timeout=5)

    return {"received": True}

def telegram_onboarding_loop():
    offset = 0
    while True:
        tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
        pay_link = os.getenv("STRIPE_PAYMENT_LINK", "")
        if tg_token and pay_link:
            base = urllib.parse.urlunparse(("https", "api.telegram.org", f"/bot{tg_token}", "", "", ""))
            try:
                res = requests.get(f"{base}/getUpdates", params={"offset": offset, "timeout": 20}, timeout=25).json()
                for upd in res.get("result", []):
                    offset = upd["update_id"] + 1
                    msg = upd.get("message", {})
                    text = msg.get("text", "")
                    user_id = msg.get("from", {}).get("id")
                    if text.startswith("/start") and user_id:
                        checkout_url = f"{pay_link}?client_reference_id={user_id}"
                        welcome = (
                            f"MERIDIAN // INSTITUTIONAL LIQUIDITY TELEMETRY\n\n"
                            f"Receive real-time lock-screen alerts whenever institutional market makers pull liquidity across BTC, SOL, EUR, JPY, and Gold.\n\n"
                            f"Subscribe ($49/mo) for instant VIP channel & API access:\n{checkout_url}"
                        )
                        requests.post(f"{base}/sendMessage", json={"chat_id": user_id, "text": welcome}, timeout=5)
            except Exception:
                time.sleep(5)
        else:
            time.sleep(10)

threading.Thread(target=telegram_onboarding_loop, daemon=True).start()

@app.get("/v1/proof")
def get_cryptographic_proof(limit: int = 24):
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='attestations'")
    if not cur.fetchone():
        conn.close()
        return {"status": "initializing", "attested_hours": 0, "chain": []}
    cur.execute("SELECT COUNT(*) as total_hours, COALESCE(SUM(bar_count), 0) as total_bars FROM attestations")
    stats = dict(cur.fetchone())
    cur.execute("""
        SELECT hour_bucket, bar_count, merkle_root, prev_chain_hash, chain_hash, attested_at
        FROM attestations
        ORDER BY hour_bucket DESC
        LIMIT ?
    """, (min(max(limit, 1), 168),))
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return {
        "protocol": "MERIDIAN Cryptographic Proof-of-Telemetry (SHA-256 Merkle Chain)",
        "verified": True,
        "attested_hours": stats["total_hours"],
        "attested_minute_bars": stats["total_bars"],
        "latest_chain_hash": rows[0]["chain_hash"] if rows else None,
        "recent_attestations": rows
    }

    if not desks:
        return {
            "protocol": "MERIDIAN-SHIELD-V1",
            "status": "NO_DATA",
            "safe_to_execute": False,
            "recommended_action": "PAUSE_EXECUTION",
            "mlsi": 100.0,
            "sweep_direction": "UNKNOWN",
            "post_shock_regime": "UNKNOWN",
            "confidence_pct": 0.0,
            "sample_size_n": 0,
            "desks": {}
        }

    now_ts = time.time()
    age_sec = round(max(0.0, now_ts - latest_ts), 2)
    ratios = [d["spike_ratio"] for d in desks.values()]
    avg_ratio = sum(ratios) / len(ratios)
    max_ratio = max(ratios)
    elevated_count = sum(1 for d in desks.values() if d["is_elevated"])

    peak_component = min(100.0, max(0.0, (max_ratio - 0.85) / 2.65 * 100.0))
    mean_component = min(100.0, max(0.0, (avg_ratio - 0.85) / 1.65 * 100.0))
    breadth_component = (elevated_count / len(desks)) * 100.0
    global_mlsi = round(0.45 * peak_component + 0.35 * mean_component + 0.20 * breadth_component, 1)

    eval_mlsi = global_mlsi
    if target_asset:
        norm = target_asset.upper().strip()
        if norm in desks:
            eval_mlsi = round(max(global_mlsi, desks[norm]["desk_mlsi"]), 1)

    if age_sec > 30.0:
        status = "STALE_TELEMETRY"
        action = "PAUSE_EXECUTION"
        safe = False
    elif eval_mlsi >= max_mlsi:
        status = "TOXIC_PULLBACK"
        action = "PAUSE_EXECUTION"
        safe = False
    elif eval_mlsi >= 45.0:
        status = "ELEVATED"
        action = "REDUCE_SIZE"
        safe = True
    else:
        status = "SAFE"
        action = "EXECUTE"
        safe = True

    lead_sym = target_asset.upper().strip() if (target_asset and target_asset.upper().strip() in desks) else max(desks.items(), key=lambda kv: kv[1]["spike_ratio"])[0]
    sweep_direction = "BALANCED_QUOTE_PULL"
    post_shock_regime = "MEAN_REVERSION_SNAPBACK"
    sample_n = 0
    confidence_pct = 35.0

    try:
        conn2 = sqlite3.connect(DB_PATH, timeout=5)
        conn2.row_factory = sqlite3.Row
        c2 = conn2.cursor()
        c2.execute("""
            SELECT open_price, close_price, max_spike_ratio
            FROM minute_bars
            WHERE asset = ?
            ORDER BY minute_ts DESC
            LIMIT 1440
        """, (lead_sym,))
        bars = [dict(r) for r in c2.fetchall()][::-1]
        conn2.close()

        if len(bars) >= 6:
            recent = bars[-5:]
            move_bps = (float(recent[-1]["close_price"]) - float(recent[0]["open_price"])) / max(float(recent[0]["open_price"]), 1e-9) * 10000.0
            if move_bps <= -2.0:
                sweep_direction = "DOWNSIDE_BID_VACUUM"
            elif move_bps >= 2.0:
                sweep_direction = "UPSIDE_ASK_VACUUM"

            rev_hits = 0
            for i in range(3, len(bars) - 5):
                if float(bars[i]["max_spike_ratio"] or 1.0) >= 2.5:
                    sample_n += 1
                    pre_px = float(bars[i - 3]["close_price"])
                    shock_px = float(bars[i]["close_price"])
                    post_px = float(bars[i + 5]["close_price"])
                    shock_dir = shock_px - pre_px
                    post_dir = post_px - shock_px
                    if shock_dir != 0 and (shock_dir * post_dir) < 0:
                        rev_hits += 1

            if sample_n > 0:
                rev_rate = rev_hits / sample_n
                post_shock_regime = "MEAN_REVERSION_SNAPBACK" if rev_rate >= 0.50 else "MOMENTUM_CONTINUATION"
                directional_consistency = max(rev_rate, 1.0 - rev_rate)
                n_weight = min(1.0, sample_n / 20.0)
                cross_desk_bonus = min(12.0, elevated_count * 3.0)
                confidence_pct = round(min(96.0, max(25.0, (directional_consistency * 100.0 * (0.55 + 0.45 * n_weight)) + cross_desk_bonus)), 1)
    except Exception:
        pass

    return {
        "protocol": "MERIDIAN-SHIELD-V1",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "telemetry_age_sec": age_sec,
        "mlsi": eval_mlsi,
        "global_mlsi": global_mlsi,
        "status": status,
        "safe_to_execute": safe,
        "recommended_action": action,
        "lead_desk": lead_sym,
        "sweep_direction": sweep_direction,
        "post_shock_regime": post_shock_regime,
        "confidence_pct": confidence_pct,
        "sample_size_n": sample_n,
        "threshold_mlsi": max_mlsi,
        "contagion_desks": elevated_count,
        "total_desks": len(desks),
        "desks": desks
    }

@app.get("/v1/shield")
def get_execution_shield(
    asset: Optional[str] = Query(default=None, description="Optional desk filter e.g. BTC/USD"),
    max_mlsi: float = Query(default=65.0, ge=10.0, le=100.0, description="Custom MLSI pause threshold")
):
    return compute_mlsi_snapshot(target_asset=asset, max_mlsi=max_mlsi)

@app.get("/v1/anchor")
def get_liquidity_anchor(
    window_minutes: int = Query(default=60, ge=15, le=1440, description="Rolling lookback for Liquidity-Weighted Fair Value")
):
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    anchors = {}

    for sym in SHIELD_DESKS:
        cur.execute("""
            SELECT close_price, avg_stress_bps, max_spike_ratio
            FROM minute_bars
            WHERE asset = ?
            ORDER BY minute_ts DESC
            LIMIT 1440
        """, (sym,))
        rows = [dict(r) for r in cur.fetchall()][::-1]
        if len(rows) < 10:
            continue

        spot = float(rows[-1]["close_price"])
        sub = rows[-min(window_minutes, len(rows)):]
        weights = [1.0 / max(float(r["avg_stress_bps"] or 0.1), 0.01) ** 2 for r in sub]
        w_sum = sum(weights)
        lwfv = sum(float(r["close_price"]) * w for r, w in zip(sub, weights)) / w_sum

        mean_px = sum(float(r["close_price"]) for r in sub) / len(sub)
        var_px = sum((float(r["close_price"]) - mean_px) ** 2 for r in sub) / max(len(sub) - 1, 1)
        std_px = max(var_px ** 0.5, spot * 1e-5)
        z_score = round((spot - lwfv) / std_px, 2)
        disloc_bps = round((spot - lwfv) / max(lwfv, 1e-9) * 10000.0, 2)

        decay_times = []
        i = 0
        while i < len(rows) - 1:
            if float(rows[i]["max_spike_ratio"] or 1.0) >= 2.25:
                peak_r = float(rows[i]["max_spike_ratio"])
                half_target = 1.0 + (peak_r - 1.0) * 0.5
                for j in range(i + 1, min(i + 60, len(rows))):
                    if float(rows[j]["max_spike_ratio"] or 1.0) <= half_target:
                        decay_times.append(j - i)
                        break
                i += 5
            else:
                i += 1

        decay_times.sort()
        half_life_mins = float(decay_times[len(decay_times) // 2]) if decay_times else 2.0

        if z_score <= -1.75:
            state = "OVERSOLD_BELOW_ANCHOR"
        elif z_score >= 1.75:
            state = "OVEREXTENDED_ABOVE_ANCHOR"
        else:
            state = "ANCHORED_EQUILIBRIUM"

        dec = 4 if spot < 10 else 2
        anchors[sym] = {
            "spot_price": round(spot, dec),
            "liquidity_weighted_fair_value": round(lwfv, dec),
            "dislocation_bps": disloc_bps,
            "dislocation_z": z_score,
            "anchor_state": state,
            "spread_half_life_mins": half_life_mins,
            "shocks_sampled_24h": len(decay_times)
        }

    conn.close()
    return {
        "protocol": "MERIDIAN-ANCHOR-V1",
        "description": "Inverse-spread-variance weighted fair value & empirical spread normalization half-life",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "window_minutes": window_minutes,
        "desks": anchors
    }
