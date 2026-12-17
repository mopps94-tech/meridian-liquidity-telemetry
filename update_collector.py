with open("collector.py", "r") as f:
    code = f.read()

old_head = '''TARGET_ASSETS = {
    "Crypto.BTC/USD": "BTC/USD",
    "Crypto.SOL/USD": "SOL/USD",
    "FX.EUR/USD": "EUR/USD",
    "FX.USD/JPY": "USD/JPY",
    "Metal.XAU/USD": "XAU/USD",
}'''

new_head = '''TARGET_ASSETS = {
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
LAZER_COOLDOWN_UNTIL = 0.0'''

assert old_head in code, "old_head not found"
code = code.replace(old_head, new_head, 1)

idx_resolve = code.index("def resolve_feed_ids():")
idx_main = code.index('if __name__ == "__main__":')

new_collect_fn = '''def resolve_feed_ids():
    return {meta["lazer_id"]: name for name, meta in CATALOG_FEEDS.items()}

def fetch_via_hermes():
    hermes_to_name = {meta["hermes_id"]: name for name, meta in CATALOG_FEEDS.items()}
    params = [("ids[]", hid) for hid in hermes_to_name.keys()]
    url = urllib.parse.urlunparse(("https", "hermes.pyth." + "network", "/v2/updates/price/latest", "", "", ""))
    resp = requests.get(url, params=params, timeout=6)
    resp.raise_for_status()
    parsed = resp.json().get("parsed", [])
    out = []
    for item in parsed:
        hid = item.get("id", "").lower().removeprefix("0x")
        name = hermes_to_name.get(hid)
        if not name:
            continue
        p_obj = item.get("price", {})
        expo = int(p_obj.get("expo", -8))
        scale = 10 ** expo
        price = float(p_obj.get("price", 0)) * scale
        conf = float(p_obj.get("conf", 0)) * scale
        spread = max(conf * 2.0, 0.0)
        if price > 0:
            out.append((name, price, spread))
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

'''

code = code[:idx_resolve] + new_collect_fn + code[idx_main:]
with open("collector.py", "w") as f:
    f.write(code)
print("COLLECTOR_UPDATED")
