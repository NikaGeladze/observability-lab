#!/usr/bin/env bash
# trigger-alert.sh — floods /error to push errors/min above the 5/min threshold
# Usage: ./trigger-alert.sh [host] [requests_per_batch] [batches]

HOST="${1:-http://localhost:5000}"
RPS="${2:-20}"    # errors per batch
BATCHES="${3:-6}" # repeat 6 times (one per ~10 seconds) to stay above threshold

echo "============================================"
echo "  TRIGGERING CRITICAL ALERT"
echo "  Target : $HOST"
echo "  Sending: $RPS errors × $BATCHES batches"
echo "============================================"

for i in $(seq 1 $BATCHES); do
  echo ""
  echo "Batch $i / $BATCHES ..."
  curl -s "${HOST}/stress?count=${RPS}" | python3 -c "import sys,json; d=json.load(sys.stdin); print(f\"  ✓ Generated {d['errors_generated']} errors\")"
  sleep 10
done

echo ""
echo "Done. Check Prometheus Alerts → http://localhost:9090/alerts"
echo "Check Grafana Alerting     → http://localhost:3000/alerting/list"
