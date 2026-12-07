# MERIDIAN // Institutional Cross-Asset Liquidity & Contagion Telemetry

MERIDIAN is a real-time market microstructure engine that monitors institutional order-book bid-ask spreads across Crypto, FX, and Precious Metals to detect cross-asset liquidity pullbacks and contagion regimes before major price volatility occurs.

## Architecture & Stack
- **Ingestion Engine (`collector.py`):** Fault-tolerant Python ETL worker streaming institutional quotes (`1000ms` resolution) via Pyth Pro Lazer, computing basis-point spread ratios against rolling baselines, and enforcing automated data retention.
- **Storage Layer (`SQLite WAL`):** Concurrent read/write persistence using Write-Ahead Logging and composite indexing (`idx_asset_ts`, `idx_spikes`) for sub-millisecond telemetry queries.
- **REST API (`api.py`):** Stateless, API-key-authenticated FastAPI backend serving latest snapshots, anomaly logs, and historical time-series endpoints.
- **Visual Terminal (`dashboard.py`):** Custom-styled institutional dark-mode interface built with Streamlit and Plotly featuring a live Composite Market Stress Index (0–100) and threshold contagion tracking.
- **Infrastructure:** Deployed on Ubuntu 24.04 LTS using self-healing `systemd` daemons.

## Quickstart
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Configure PYTH_API_KEY in .env, then run:
python collector.py
uvicorn api:app --host 127.0.0.1 --port 8000
streamlit run dashboard.py
```
