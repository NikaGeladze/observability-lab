import time
import random
import logging
import json
import os
from flask import Flask, Response, jsonify, request
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST

# --- JSON Structured Logger ---
class JSONFormatter(logging.Formatter):
    def format(self, record):
        log_record = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "service": "demo-app",
            "message": record.getMessage(),
            "logger": record.name,
        }
        if record.exc_info:
            log_record["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_record)

handler = logging.StreamHandler()
handler.setFormatter(JSONFormatter())
logger = logging.getLogger("demo-app")
logger.setLevel(logging.INFO)
logger.addHandler(handler)
logger.propagate = False

# --- Flask App ---
app = Flask(__name__)

# --- Prometheus Metrics ---
REQUEST_COUNTER = Counter(
    "app_requests_total",
    "Total number of requests received",
    ["method", "endpoint", "status"]
)
ERROR_COUNTER = Counter(
    "app_errors_total",
    "Total number of errors",
    ["endpoint"]
)
REQUEST_LATENCY = Histogram(
    "app_request_duration_seconds",
    "Request latency in seconds",
    ["endpoint"]
)

# --- Routes ---
@app.route("/")
def index():
    start = time.time()
    logger.info("Handling request", extra={})
    REQUEST_COUNTER.labels(method="GET", endpoint="/", status="200").inc()
    duration = time.time() - start
    REQUEST_LATENCY.labels(endpoint="/").observe(duration)
    return jsonify({"status": "ok", "message": "Demo app is running"})

@app.route("/error")
def error():
    start = time.time()
    logger.error("Simulated error triggered on /error endpoint")
    ERROR_COUNTER.labels(endpoint="/error").inc()
    REQUEST_COUNTER.labels(method="GET", endpoint="/error", status="500").inc()
    REQUEST_LATENCY.labels(endpoint="/error").observe(time.time() - start)
    return jsonify({"status": "error", "message": "Simulated error"}), 500

@app.route("/stress")
def stress():
    """Hit this to flood errors and trigger the CRITICAL alert."""
    count = int(request.args.get("count", 10))
    for i in range(count):
        logger.error(f"Stress error #{i+1} — simulating high error rate")
        ERROR_COUNTER.labels(endpoint="/stress").inc()
        REQUEST_COUNTER.labels(method="GET", endpoint="/stress", status="500").inc()
    return jsonify({"status": "stress", "errors_generated": count}), 200

@app.route("/metrics")
def metrics():
    return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)

@app.route("/health")
def health():
    REQUEST_COUNTER.labels(method="GET", endpoint="/health", status="200").inc()
    return jsonify({"status": "healthy"})

if __name__ == "__main__":
    logger.info("Starting demo-app on port 5000")
    app.run(host="0.0.0.0", port=5000)
