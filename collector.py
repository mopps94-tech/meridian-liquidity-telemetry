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
    "Equity.US.SPY/USD": "SPY",
    "Equity.US.QQQ/USD": "QQQ",
}

CATALOG_FEEDS = {
    "BTC/USD": {"lazer_id": 1, "hermes_id": "e62df6c8b4a85fe1a67db44dc12de5db330f7ac66b72dc658afedf0f4a415b43"},
    "SOL/USD": {"lazer_id": 6, "hermes_id": "ef0d8b6fda2ceba41da15d4095d1da392a0d2f8ed0c6c7bc0f4cfac8c280b56d"},
    "EUR/USD": {"lazer_id": 327, "hermes_id": "a995d00bb36a63cef7fd2c287dc105fc8f3d93779f062f09551b0af3e81ec30b"},
    "USD/JPY": {"lazer_id": 340, "hermes_id": "ef2c98c804ba503c6a707e38be4dfbb16683775f195b091252bf24693042fd52"},
    "XAU/USD": {"lazer_id": 346, "hermes_id": "765d2ba906dbc32ca17cc11f5310a89e9ee1f6420508c63861f2f8ba4ee34bb2"},
    "SPY": {"lazer_id": 1398, "hermes_id": "19e09bb805456ada3979a7d1cbb4b6d63babc3a0f8e8a9509f68afa5c4c11cd5"},
    "QQQ": {"lazer_id": 1363, "hermes_id": "9695e2b96ea7b3859da9ed25b7a46a920a776e2fdae19a7bcfdf2b219230452d"},
}
LAZER_COOLDOWN_UNTIL = 0.0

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

        desk_lines = "\n".join([f"• {s.replace(':', ' —', 1)}" for s in spiking_list[:5]])
        term_link = urllib.parse.urlunparse(("https", "meridianliquidity.com", "", "", "", ""))
        tweet_text = (
            f"MERIDIAN SEISMIC TRACE // {nyc_stamp} EST\n"
            f"Cross-desk liquidity withdrawal ({len(spiking_list)}/5 desks):\n\n"
            f"{desk_lines}\n\n"
            f"Live terminal (no login wall): {term_link}"
        )[:278]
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
    ratios = [float(s.split(": ")[1].split("x")[0]) for s in spiking_list]
    avg_mult = sum(ratios) / len(ratios) if ratios else 0.0
    is_dramatic = (len(spiking_list) >= 4) or (len(spiking_list) >= 3 and avg_mult >= 2.50)
    if is_dramatic and (now_ts - LAST_X_POST_TS >= 2700):
        LAST_X_POST_TS = now_ts
        from zoneinfo import ZoneInfo
        nyc_stamp = datetime.now(ZoneInfo("America/New_York")).strftime("%I:%M %p")
        threading.Timer(900.0, post_delayed_x_teaser, args=(list(spiking_list), nyc_stamp)).start()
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
    return {meta["lazer_id"]: name for name, meta in CATALOG_FEEDS.items()}

def fetch_via_hermes():
    out = []
    hdr = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}

    # 1. Coinbase Exchange L1 Order Book (BTC/USD, SOL/USD)
    for sym, prod in [("BTC/USD", "BTC-USD"), ("SOL/USD", "SOL-USD")]:
        try:
            u = urllib.parse.urlunparse(("https", "coinbase.com", f"/products/{prod}/ticker", "", "", ""))
            r = requests.get(u, headers=hdr, timeout=4).json()
            px = float(r.get("price", 0))
            bid = float(r.get("bid", px))
            ask = float(r.get("ask", px))
            if px > 0:
                out.append((sym, px, max(ask - bid, 0.0)))
        except Exception:
            pass

    # 2. Kraken L1 Order Book (EUR/USD, USD/JPY, XAU/USD via PAXGUSD)
    try:
        u_kr = urllib.parse.urlunparse(("https", "kraken.com", "/0/public/Ticker", "", "pair=EURUSD,USDJPY,PAXGUSD", ""))
        kr_res = requests.get(u_kr, headers=hdr, timeout=4).json().get("result", {})
        kr_map = {"EUR/USD": ["ZEURZUSD", "EURUSD"], "USD/JPY": ["ZUSDZJPY", "USDJPY"], "XAU/USD": ["PAXGUSD"]}
        for sym, keys in kr_map.items():
            for k in keys:
                if k in kr_res:
                    d = kr_res[k]
                    ask = float(d["a"][0])
                    bid = float(d["b"][0])
                    px = float(d["c"][0])
                    if px > 0:
                        out.append((sym, px, max(ask - bid, 0.0)))
                    break
    except Exception:
        pass

    # 3. US Equities L1 Quotes (SPY, QQQ)
    for sym in ["SPY", "QQQ"]:
        try:
            u_eq = urllib.parse.urlunparse(("https", "yahoo.com", f"/v8/finance/chart/{sym}", "", "interval=1m&range=1d", ""))
            meta = requests.get(u_eq, headers=hdr, timeout=4).json()["chart"]["result"][0]["meta"]
            px = float(meta.get("regularMarketPrice", 0))
            bid = float(meta.get("bid") or px)
            ask = float(meta.get("ask") or px)
            spread = max(ask - bid, px * 0.0001)
            if px > 0:
                out.append((sym, px, spread))
        except Exception:
            pass

    return out

def collect_once(id_to_name):
    global LAZER_COOLDOWN_UNTIL
    observations = []
    now_mono = time.time()

    if now_mono >= LAZER_COOLDOWN_UNTIL and PYTH_API_KEY:
        try:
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
            if resp.status_code == 429:
                LAZER_COOLDOWN_UNTIL = now_mono + 60.0
                raise RuntimeError("Lazer 429 -> switching to Hermes stream for 60s")
            if not resp.ok:
                raise RuntimeError(f"HTTP {resp.status_code}")
            feeds = resp.json().get("parsed", {}).get("priceFeeds", [])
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
                if price > 0:
                    observations.append((name, price, spread))
        except Exception:
            observations = fetch_via_hermes()
    else:
        observations = fetch_via_hermes()

    now_iso = datetime.now(timezone.utc).isoformat()
    rows = []
    spiking_now = []

    for name, price, spread in observations:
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
