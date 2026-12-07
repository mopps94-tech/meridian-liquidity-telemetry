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

# Authorized Cross-Asset Universe (Crypto, FX, Metals)
TARGET_ASSETS = {
    "Crypto.BTC/USD": "BTC/USD",
    "Crypto.SOL/USD": "SOL/USD",
    "FX.EUR/USD": "EUR/USD",
    "FX.USD/JPY": "USD/JPY",
    "Metal.XAU/USD": "XAU/USD",
}

rolling_history = {name: [] for name in TARGET_ASSETS.values()}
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
        conn.execute("CREATE INDEX IF NOT EXISTS idx_asset_ts ON liquidity_ticks (asset, timestamp DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_spikes ON liquidity_ticks (is_spike, timestamp DESC)")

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

    print(f"Resolved {len(id_to_name)}/{len(TARGET_ASSETS)} Pyth Pro feeds: {list(id_to_name.values())}")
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
    spiking_assets = []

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
            spiking_assets.append(f"{name} ({spike_ratio:.2f}x)")

        rows.append((now_iso, name, price, spread, round(stress_bps, 4), round(spike_ratio, 4), is_spike))

    if rows:
        with get_db() as conn:
            conn.executemany("""
                INSERT INTO liquidity_ticks (timestamp, asset, price, conf, stress_bps, spike_ratio, is_spike)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, rows)

    if len(spiking_assets) >= 2:
        print(f"🚨 [CROSS-ASSET CONTAGION ALERT] {datetime.now().strftime('%H:%M:%S')} -> {', '.join(spiking_assets)}")

    return len(rows)

if __name__ == "__main__":
    init_db()
    id_to_name = resolve_feed_ids()
    if not id_to_name:
        print("Could not resolve feed IDs. Check your PYTH_API_KEY in .env.")
        sys.exit(1)

    print(f"Collector running (polling every {POLL_INTERVAL_SECONDS}s). Press Ctrl+C to stop.")
    tick_count = 0

    while running:
        try:
            saved = collect_once(id_to_name)
            tick_count += 1
            if tick_count == 1 or tick_count % 12 == 0:
                print(f"[{datetime.now().strftime('%H:%M:%S')}] Healthy — stored {saved} feeds.")
            if tick_count % 720 == 0:
                prune_old_data()
        except Exception as e:
            print(f"[Warning] Fetch failed: {e}")

        for _ in range(POLL_INTERVAL_SECONDS * 2):
            if not running:
                break
            time.sleep(0.5)

    print("Collector stopped safely.")
    sys.exit(0)
