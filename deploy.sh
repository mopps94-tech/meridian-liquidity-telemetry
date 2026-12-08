#!/bin/bash
set -e
MSG="${1:-Update MERIDIAN engine}"
git add -A
git commit -m "$MSG" || echo "No local changes to commit"
git push origin main
ssh root@159.65.32.154 "cd /opt/pyth_engine && git pull origin main && systemctl restart meridian-collector meridian-api meridian-dashboard"
echo "✅ Deployed & restarted all 3 services."
