# DevOps Observability Lab

A complete, production-style observability stack deployable with a single command.

**Stack:** Flask app → Prometheus + Loki → Grafana  
**Log shipping:** Promtail (Docker socket scraper)  
**Alerting:** Prometheus rules → Alertmanager

---

## Quick Start

```bash
git clone <your-repo>
cd observability-lab
docker compose up -d --build
```

| Service | URL | Credentials |
|---|---|---|
| Demo App | http://localhost:5000 | — |
| Prometheus | http://localhost:9090 | — |
| Alertmanager | http://localhost:9093 | — |
| Grafana | http://localhost:3000 | admin / admin123 |
| Loki (API) | http://localhost:3100 | — |

---

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                        demo-app :5000                       │
│  Flask  │  /metrics (Prometheus format)  │  stdout (JSON)  │
└────┬────┴───────────────┬────────────────┴────────┬─────────┘
     │ scrape /metrics    │                          │ Docker logs
     ▼                    │                          ▼
┌─────────┐               │                   ┌──────────┐
│Prometheus│              │                   │ Promtail │
│  :9090  │               │                   │  :9080   │
└────┬────┘               │                   └────┬─────┘
     │ evaluate rules     │                        │ push
     ▼                    │                        ▼
┌────────────┐            │                   ┌─────────┐
│Alertmanager│            │                   │  Loki   │
│   :9093    │            │                   │  :3100  │
└────────────┘            │                   └────┬────┘
                          │                        │
                          ▼                        │
                    ┌──────────┐◄──────────────────┘
                    │ Grafana  │  (queries both Prometheus & Loki)
                    │  :3000   │
                    └──────────┘
```

**Data flow:**
1. `demo-app` exposes `/metrics` in Prometheus format; Prometheus scrapes it every 15 s.
2. `demo-app` writes JSON logs to stdout; Docker captures them; Promtail reads via Docker socket and ships to Loki.
3. Prometheus evaluates alerting rules every 30 s and fires to Alertmanager on threshold breach.
4. Grafana queries Prometheus for metrics and Loki for logs, displayed on the pre-built dashboard.

---

## Implementation Details

### Logging Strategy

The application uses **structured JSON logging** via a custom Python `logging.Formatter`. Every log line emitted to stdout is a valid JSON object with the following fields:

```json
{
  "timestamp": "2026-06-08T19:40:25",
  "level": "INFO",
  "service": "demo-app",
  "message": "Starting demo-app on port 5000",
  "logger": "demo-app"
}
```

**Promtail** runs as a sidecar, reads container logs from the Docker socket (`/var/run/docker.sock`), parses the JSON fields via pipeline stages, extracts `level` and `service` as Loki labels, and pushes log streams to Loki. Grafana then queries Loki to display and filter logs by label.

### Triggering the CRITICAL Alert

The `HighErrorRate` alert fires when `rate(app_errors_total[1m]) * 60 > 5` — i.e. more than 5 errors per minute.

**Option A — provided script:**
```bash
chmod +x trigger-alert.sh
./trigger-alert.sh
```

**Option B — manual curl loop:**
```bash
for i in $(seq 1 50); do curl -s http://localhost:5000/error > /dev/null; done
```

**Option C — bulk endpoint:**
```bash
curl "http://localhost:5000/stress?count=30"
```

After ~30 seconds, the alert transitions from **Normal → Pending → Firing** and is visible at:
- `http://localhost:9090/alerts` (Prometheus native)
- `http://localhost:3000/alerting/list` (Grafana Alerting tab)

---

## Evidence

### Grafana Dashboard — Custom Application Metrics

![Grafana Dashboard](screenshots/obs-dashboard.png)

The dashboard shows the spike triggered by the stress test: error rate peaked at ~110 errors/min (well above the 5/min threshold), error ratio hit 77.3%, and the `/stress` endpoint is visible in both the requests and error rate graphs.

### Log Analysis — Filtered JSON Logs in Grafana (Loki)

![JSON Logs](screenshots/jsonlogs.png)

Grafana Explore with the Loki datasource shows the structured JSON log entry emitted on startup, with parsed fields `timestamp`, `level`, `service`, and `message` fully visible and queryable.

### Grafana Alerting Tab — Active Alert Rule

![Alert Rules](screenshots/alert-rules.png)

Three alert rules are configured under `demo_app_alerts`:
- **HighErrorRate** — 🔴 **Firing** — CRITICAL: error rate exceeded 5/min
- **ElevatedErrorRate** — 🟡 **Pending** — WARNING: error rate exceeded 2/min
- **DemoAppDown** — 🟢 **Normal** — app is reachable

---

## Analysis

### Why is JSON-structured logging more efficient than plain text?

JSON logs are machine-parseable without regex. Every field (`level`, `timestamp`, `message`, `service`) is a first-class key, so log aggregators like Loki can index, filter, and query individual fields directly — for example `{service="demo-app", level="ERROR"}` with no parsing required at query time. Plain-text logs require fragile, maintenance-heavy regex patterns to extract the same data, and any format change silently breaks those parsers downstream. JSON also compresses better in bulk storage and integrates naturally with alerting rules that need to match on specific field values.

### What is the fundamental technical difference between Prometheus and Loki?

**Prometheus** stores *numeric time-series*: it scrapes counters, gauges, and histograms at a fixed interval and compresses them in a custom TSDB (time-series database). Every data point is a `float64 + timestamp + label set`. Queries (PromQL) perform math on those numbers — rates, quantiles, averages. It answers: *"how many?"* and *"how fast?"*

**Loki** stores *raw log lines* indexed only by labels (not by content). It uses chunk-based compression similar to object storage and performs full-text search with LogQL at query time rather than at ingestion time. Loki deliberately avoids full-text indexing to keep storage costs low.

In short: **Prometheus aggregates numbers efficiently; Loki stores raw events cheaply.** They are complementary — metrics tell you *something is wrong*, logs tell you *why*.

### How would you handle 6-month log retention without depleting disk resources?

1. **Tiered storage**: Keep recent logs (0–30 days) on fast local SSD; automatically offload older chunks to object storage (S3, GCS, Azure Blob). Loki's `common.storage` config supports this natively with no application changes.
2. **Retention policy**: Set `limits_config.retention_period: 4320h` (180 days) in Loki so old chunks are automatically expired and deleted.
3. **Log sampling**: Retain 100% of `ERROR`/`WARN` logs but sample `INFO`/`DEBUG` at 10–20% using Promtail pipeline `drop` stages on high-volume noise.
4. **Compression tuning**: Loki uses Snappy/zstd compression by default. Tuning `chunk_target_size` and enabling `chunk_encoding: snappy` can reduce raw storage by 3–5×.
5. **Aggregation at source**: Use structured logging and Promtail pipeline stages to drop known-noisy lines (health check polls, `/metrics` scrapes) before they reach Loki at all — as seen in this lab where Promtail filters by container label.

---

## Project Structure

```
observability-lab/
├── app/
│   ├── app.py                   # Flask app: /metrics, /error, /stress, /health
│   ├── requirements.txt
│   └── Dockerfile
├── prometheus/
│   ├── prometheus.yml           # Scrape config (demo-app, node-exporter)
│   └── rules/
│       └── alerts.yml           # HighErrorRate CRITICAL rule (>5 errors/min)
├── alertmanager/
│   └── alertmanager.yml
├── loki/
│   └── loki-config.yml
├── promtail/
│   └── promtail-config.yml      # Docker socket scraper with JSON pipeline
├── grafana/
│   ├── provisioning/
│   │   ├── datasources/         # Auto-provisions Prometheus + Loki
│   │   └── dashboards/
│   └── dashboards/
│       └── demo-app.json        # Pre-built dashboard (auto-loads)
├── screenshots/
│   ├── obs-dashboard.png
│   ├── jsonlogs.png
│   └── alert-rules.png
├── docker-compose.yml
└── trigger-alert.sh             # One-command alert simulator
```

---

## Useful Commands

```bash
# Start everything
docker compose up -d --build

# Watch live app logs
docker compose logs -f demo-app

# Reload Prometheus config without restart
curl -X POST http://localhost:9090/-/reload

# Stop and remove all volumes
docker compose down -v

# Check Prometheus scrape targets
curl http://localhost:9090/api/v1/targets | python3 -m json.tool
```
