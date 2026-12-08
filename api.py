import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import FastAPI, Header, HTTPException, Query

DB_PATH = "pyth_stress.db"
VALID_API_KEYS = {"dev-key-123", "founder-master-key"}

app = FastAPI(title="Meridian Institutional Liquidity & Seismic Telemetry API", version="2.0.0")

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

def verify_key(x_api_key: Optional[str]):
    if not x_api_key or x_api_key not in VALID_API_KEYS:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")

@app.get("/health")
def health():
    with get_db() as conn:
        assets = [r["asset"] for r in conn.execute("SELECT DISTINCT asset FROM liquidity_ticks").fetchall()]
        total_ticks = conn.execute("SELECT COUNT(*) as c FROM liquidity_ticks").fetchone()["c"]
        bar_count = 0
        try:
            bar_count = conn.execute("SELECT COUNT(*) as c FROM minute_bars").fetchone()["c"]
        except Exception:
            pass
    return {"status": "online", "assets": assets, "total_ticks_stored": total_ticks, "permanent_minute_bars": bar_count}

@app.get("/v1/latest")
def latest(x_api_key: Optional[str] = Header(None)):
    verify_key(x_api_key)
    results = []
    with get_db() as conn:
        assets = [r["asset"] for r in conn.execute("SELECT DISTINCT asset FROM liquidity_ticks").fetchall()]
        for asset in sorted(assets):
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
            WHERE spike_ticks > 0
            GROUP BY minute_ts
            HAVING COUNT(DISTINCT asset) >= 2
            ORDER BY minute_ts DESC
            LIMIT ?
        """, (limit,)).fetchall()
    return {"contagion_events": [dict(r) for r in rows]}

@app.get("/v1/history")
def history(minutes: int = Query(1440, ge=5, le=43200), x_api_key: Optional[str] = Header(None)):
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
