import sqlite3
from typing import Optional
from fastapi import FastAPI, Header, HTTPException, Query

DB_PATH = "pyth_stress.db"
VALID_API_KEYS = {"dev-key-123", "founder-master-key"}

app = FastAPI(title="Pyth Institutional Liquidity & Stress API", version="1.1.0")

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
    return {"status": "online", "assets": assets}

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

@app.get("/v1/history")
def history(limit: int = Query(300, ge=10, le=2000), x_api_key: Optional[str] = Header(None)):
    verify_key(x_api_key)
    with get_db() as conn:
        rows = conn.execute(
            "SELECT timestamp, asset, price, stress_bps, spike_ratio, is_spike "
            "FROM liquidity_ticks ORDER BY id DESC LIMIT ?",
            (limit,)
        ).fetchall()
    return {"ticks": [dict(r) for r in reversed(rows)]}
