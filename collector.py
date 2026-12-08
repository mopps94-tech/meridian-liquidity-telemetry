import os
import signal
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
import requests

if os.path.exists(".env"):
    with open(".env") as f:
        for line in f:
            if "=" in line and not line.startswith("#"):
                k, v = line.strip().split("=", 1)
                os.environ[k] = v

PYTH_API_KEY = os.getenv("PYTH_API_KEY", "")
SYMBOLS_URL = "https://" + "pyth.dourolabs.app/v1/symbols"
LATEST_PRICE_URL = "https://" + "pyth-lazer.dourolabs.app/v1/latest_price"
DB_PATH = "pyth_stress.db"
POLL_INTERVAL_SECONDS = 5
RETENTION_DAYS = 7

TARGET_ASSETS = {
    "Crypto.BTC/USD": "BTC/USD",
    "Crypto.SOL/USD": "SOL/USD",
    "FX.EUR/USD": "EUR/USD",
    "FX.USD/JPY": "USD/JPY",
    "Metal.XAU/USD": "XAU/USD",
}

rolling_history = {name: [] for name in TARGET_ASSETS.values()}

LAST_ALERT_TS = 0

import base64
import threading
import urllib.parse

LAST_X_POST_TS = 0

def post_delayed_x_teaser(spiking_list, nyc_stamp):
    cid = os.getenv("X_CLIENT_ID", "")
    csec = os.getenv("X_CLIENT_SECRET", "")
    rtok = os.getenv("X_REFRESH_TOKEN", "")
    if not all([cid, csec, rtok]):
        print("[X Automation] Missing OAuth credentials in .env")
        return
    try:
        basic_auth = base64.b64encode(f"{cid}:{csec}".encode()).decode()
        tok_url = urllib.parse.urlunparse(("https", "api." + "x.com", "/2/oauth2/token", "", "", ""))
        t_resp = requests.post(
            tok_url,
            headers={"Authorization": f"Basic {basic_auth}", "Content-Type": "application/x-www-form-urlencoded"},
            data={"grant_type": "refresh_token", "refresh_token": rtok},
            timeout=6
        ).json()
        access_token = t_resp.get("access_token")
        new_refresh = t_resp.get("refresh_token")
        if new_refresh:
            os.environ["X_REFRESH_TOKEN"] = new_refresh
            env_lines = [l for l in open(".env").readlines() if not l.startswith("X_REFRESH_TOKEN=")]
            env_lines.append(f"X_REFRESH_TOKEN={new_refresh}\n")
            open(".env", "w").writelines(env_lines)
        if not access_token:
            print(f"[X Token Refresh Failed] {t_resp}")
            return

        clean_assets = ", ".join([s.split(":")[0] for s in spiking_list])
        bot_link = urllib.parse.urlunparse(("https", "t.me", "/meridian_seismic_bot", "", "start=vip", ""))
        tweet_text = (
            f"SEISMIC TELEMETRY RECEIPT ({nyc_stamp} EST)\n\n"
            f"15m ago, institutional market makers pulled order-book liquidity simultaneously across {len(spiking_list)} desks: {clean_assets}.\n\n"
            f"VIP subscribers received this P-wave warning live before repricing.\n\n"
            f"Real-time alerts: {bot_link}"
        )
        post_url = urllib.parse.urlunparse(("https", "api." + "x.com", "/2/tweets", "", "", ""))
        p_resp = requests.post(
            post_url,
            headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
            json={"text": tweet_text},
            timeout=6
        )
        print(f"[X Automation] Status {p_resp.status_code}: {p_resp.text[:140]}")
    except Exception as e:
        print(f"[X Automation Error] {e}")


def send_telegram_contagion_alert(spiking_list):
    global LAST_ALERT_TS
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        return
    now_ts = time.time()
    if now_ts - LAST_ALERT_TS < 180:
        return
    LAST_ALERT_TS = now_ts
    lines = "\n".join([f"• {item}" for item in spiking_list])
    msg = (
        f"⚡ MERIDIAN // CROSS-ASSET LIQUIDITY TREMOR\n"
        f"Desks Pulling Liquidity: {len(spiking_list)} / 5\n\n"
        f"{lines}\n\n"
        f"Telemetry Desk: http://159.65.32.154:8501"
    )
    global LAST_X_POST_TS
    ratios = [float(s.split(": ")[1].split("x")[0]) for s in spiking_now]
    avg_mult = sum(ratios) / len(ratios) if ratios else 0.0
    is_dramatic = (len(spiking_now) >= 4) or (len(spiking_now) >= 3 and avg_mult >= 2.50)
    if is_dramatic and (now_ts - LAST_X_POST_TS >= 2700):
        LAST_X_POST_TS = now_ts
        nyc_stamp = datetime.now(timezone.utc).astimezone().strftime("%I:%M %p")
        threading.Timer(900.0, post_delayed_x_teaser, args=(list(spiking_now), nyc_stamp)).start()
    tg_url = "https://" + "api.telegram.org/bot" + token + "/sendMessage"
    try:
        requests.post(tg_url, json={"chat_id": chat_id, "text": msg}, timeout=4)
    except Exception as e:
        print(f"[Telegram Alert Error] {e}")

running = True

def handle_exit(signum, frame):
    global running
    print("\nShutting down collector cleanly...")
    running = False

signal.signal(signal.SIGINT, handle_exit)
signal.signal(signal.SIGTERM, handle_exit)

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn

def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS liquidity_ticks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                asset TEXT NOT NULL,
                price REAL NOT NULL,
                conf REAL NOT NULL,
                stress_bps REAL NOT NULL,
                spike_ratio REAL NOT NULL,
                is_spike INTEGER NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS minute_bars (
                minute_ts TEXT NOT NULL,
                asset TEXT NOT NULL,
                open_price REAL NOT NULL,
                high_price REAL NOT NULL,
                low_price REAL NOT NULL,
                close_price REAL NOT NULL,
                avg_stress_bps REAL NOT NULL,
                max_stress_bps REAL NOT NULL,
                avg_spike_ratio REAL NOT NULL,
                max_spike_ratio REAL NOT NULL,
                spike_ticks INTEGER NOT NULL,
                volatility_bps REAL NOT NULL,
                PRIMARY KEY (minute_ts, asset)
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_asset_ts ON liquidity_ticks (asset, timestamp DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_spikes ON liquidity_ticks (is_spike, timestamp DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_bars_ts ON minute_bars (minute_ts DESC)")

def aggregate_minute_bars(full_backfill=False):
    with get_db() as conn:
        base_sql = """
            SELECT
                strftime('%Y-%m-%dT%H:%M:00Z', timestamp) AS minute_ts,
                asset,
                FIRST_VALUE(price) OVER (PARTITION BY strftime('%Y-%m-%dT%H:%M', timestamp), asset ORDER BY id ASC) AS open_p,
                MAX(price) OVER (PARTITION BY strftime('%Y-%m-%dT%H:%M', timestamp), asset) AS high_p,
                MIN(price) OVER (PARTITION BY strftime('%Y-%m-%dT%H:%M', timestamp), asset) AS low_p,
                LAST_VALUE(price) OVER (PARTITION BY strftime('%Y-%m-%dT%H:%M', timestamp), asset ORDER BY id ASC RANGE BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS close_p,
                AVG(stress_bps) OVER (PARTITION BY strftime('%Y-%m-%dT%H:%M', timestamp), asset) AS avg_bps,
                MAX(stress_bps) OVER (PARTITION BY strftime('%Y-%m-%dT%H:%M', timestamp), asset) AS max_bps,
                AVG(spike_ratio) OVER (PARTITION BY strftime('%Y-%m-%dT%H:%M', timestamp), asset) AS avg_ratio,
                MAX(spike_ratio) OVER (PARTITION BY strftime('%Y-%m-%dT%H:%M', timestamp), asset) AS max_ratio,
                SUM(is_spike) OVER (PARTITION BY strftime('%Y-%m-%dT%H:%M', timestamp), asset) AS spike_cnt
            FROM liquidity_ticks
        """
        if full_backfill:
            rows = conn.execute(base_sql).fetchall()
        else:
            lookback = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat()
            rows = conn.execute(base_sql + " WHERE timestamp >= ?", (lookback,)).fetchall()

        bars = {}
        for r in rows:
            key = (r[0], r[1])
            vol_bps = ((r[3] - r[4]) / r[2]) * 10000 if r[2] > 0 else 0.0
            bars[key] = (
                r[0], r[1], r[2], r[3], r[4], r[5],
                round(r[6], 4), round(r[7], 4), round(r[8], 4), round(r[9], 4),
                int(r[10]), round(vol_bps, 4)
            )

        if bars:
            conn.executemany("""
                INSERT OR REPLACE INTO minute_bars (
                    minute_ts, asset, open_price, high_price, low_price, close_price,
                    avg_stress_bps, max_stress_bps, avg_spike_ratio, max_spike_ratio,
                    spike_ticks, volatility_bps
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, list(bars.values()))
        return len(bars)

def prune_old_data():
    cutoff = (datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)).isoformat()
    with get_db() as conn:
        conn.execute("DELETE FROM liquidity_ticks WHERE timestamp < ?", (cutoff,))

def resolve_feed_ids():
    headers = {"Authorization": f"Bearer {PYTH_API_KEY}"}
    resp = requests.get(SYMBOLS_URL, headers=headers, timeout=10)
    resp.raise_for_status()
    catalog = resp.json()
    items = catalog if isinstance(catalog, list) else catalog.get("symbols", catalog.get("data", []))

    id_to_name = {}
    for entry in items:
        sym = entry.get("symbol") or entry.get("name")
        fid = entry.get("price_feed_id") or entry.get("id") or entry.get("pyth_lazer_id")
        if sym in TARGET_ASSETS and fid is not None:
            id_to_name[int(fid)] = TARGET_ASSETS[sym]
    return id_to_name

def collect_once(id_to_name):
    headers = {
        "Authorization": f"Bearer {PYTH_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "channel": "fixed_rate@1000ms",
        "formats": ["leUnsigned"],
        "properties": ["price", "bestBidPrice", "bestAskPrice", "exponent"],
        "priceFeedIds": list(id_to_name.keys()),
        "parsed": True,
    }
    resp = requests.post(LATEST_PRICE_URL, headers=headers, json=payload, timeout=5)
    if not resp.ok:
        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:150]}")
    data = resp.json()

    feeds = data.get("parsed", {}).get("priceFeeds", [])
    now_iso = datetime.now(timezone.utc).isoformat()
    rows = []
    spiking_now = []

    for f in feeds:
        fid = int(f["priceFeedId"])
        name = id_to_name.get(fid)
        if not name:
            continue

        expo = int(f.get("exponent", -8))
        scale = 10 ** expo
        price = float(f.get("price", 0)) * scale
        bid = float(f.get("bestBidPrice", price / scale)) * scale
        ask = float(f.get("bestAskPrice", price / scale)) * scale

        spread = max(ask - bid, 0.0)
        stress_bps = (spread / price) * 10000 if price > 0 else 0.0

        rolling_history[name].append(stress_bps)
        if len(rolling_history[name]) > 60:
            rolling_history[name].pop(0)

        avg_stress = sum(rolling_history[name]) / len(rolling_history[name])
        spike_ratio = stress_bps / avg_stress if avg_stress > 0 else 1.0
        is_spike = 1 if (len(rolling_history[name]) >= 10 and spike_ratio > 1.75) else 0

        if is_spike:
            spiking_now.append(f"{name}: {spike_ratio:.2f}x ({stress_bps:.2f} bps)")
        rows.append((now_iso, name, price, spread, round(stress_bps, 4), round(spike_ratio, 4), is_spike))

    if rows:
        with get_db() as conn:
            conn.executemany("""
                INSERT INTO liquidity_ticks (timestamp, asset, price, conf, stress_bps, spike_ratio, is_spike)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, rows)
    if len(spiking_now) >= 3:
        send_telegram_contagion_alert(spiking_now)
    return len(rows)

if __name__ == "__main__":
    init_db()
    backfilled = aggregate_minute_bars(full_backfill=True)
    print(f"Backfilled {backfilled} permanent 1-minute institutional bars.")
    id_to_name = resolve_feed_ids()
    if not id_to_name:
        sys.exit(1)

    tick_count = 0
    while running:
        try:
            saved = collect_once(id_to_name)
            tick_count += 1
            if tick_count % 12 == 0:
                aggregate_minute_bars(full_backfill=False)
            if tick_count % 720 == 0:
                prune_old_data()
        except Exception as e:
            print(f"[Warning] Fetch failed: {e}")

        for _ in range(POLL_INTERVAL_SECONDS * 2):
            if not running:
                break
            time.sleep(0.5)
    sys.exit(0)
