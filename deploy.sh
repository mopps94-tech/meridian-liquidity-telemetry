#!/bin/bash
set -e
MSG="${1:-Update MERIDIAN engine}"
git add -A
git commit -m "$MSG" || echo "No local changes to commit"
git push origin main
rsync -avz --exclude='.git' --exclude='venv' --exclude='.env' --exclude='*.db*' ~/pyth_engine/ root@159.65.32.154:/opt/pyth_engine/
ssh root@159.65.32.154 "systemctl restart meridian-collector meridian-api meridian-dashboard"
echo "✅ Pushed to GitHub, synced to VPS, and restarted all 3 services."
