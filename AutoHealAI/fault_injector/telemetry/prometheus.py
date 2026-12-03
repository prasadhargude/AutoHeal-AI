"""Prometheus Range Telemetry Collector.

Queries active Prometheus metrics over an experiment interval using 5-second
aligned resolution, capturing HTTP Golden Signals, resource utilization, and availability.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests


class PrometheusCollector:
    """Collects range metric vectors from the local Prometheus instance."""

    DEFAULT_PROMETHEUS_URL = "http://localhost:9090"
    DEFAULT_STEP = "5s"  # Matches global Prometheus scrape interval

    # Verified metrics catalogue from Phase 3 documentation & empirical audit
    CANONICAL_METRICS = [
        "up",
        "http_requests_total",
        "gateway_downstream_duration_seconds_count",
        "gateway_downstream_duration_seconds_bucket",
        "http_request_duration_seconds_count",
        "http_server_requests_seconds_count",
        "process_resident_memory_bytes",
        "process_cpu_user_seconds_total",
        "process_cpu_seconds_total",
        "process_cpu_usage",
        "jvm_memory_used_bytes",
    ]

    def __init__(self, base_url: str = DEFAULT_PROMETHEUS_URL) -> None:
        self.base_url = base_url.rstrip("/")

    def query_range(
        self,
        query: str,
        start_ts: float,
        end_ts: float,
        step: str = DEFAULT_STEP,
        timeout: float = 5.0,
    ) -> Dict[str, Any]:
        """Issues an HTTP GET /api/v1/query_range to Prometheus."""
        url = f"{self.base_url}/api/v1/query_range"
        params = {
            "query": query,
            "start": str(start_ts),
            "end": str(end_ts),
            "step": step,
        }
        try:
            resp = requests.get(url, params=params, timeout=timeout)
            resp.raise_for_status()
            data = resp.json()
            if data.get("status") == "success":
                return data.get("data", {})
            return {"error": data.get("error", "Unknown Prometheus error")}
        except Exception as e:
            return {"error": str(e), "resultType": "matrix", "result": []}

    def collect_experiment_telemetry(
        self,
        experiment_id: str,
        start_ts: float,
        end_ts: float,
        raw_output_dir: Path | str = "datasets/raw",
    ) -> Dict[str, Any]:
        """Collects all canonical metrics over [start_ts, end_ts] and persists raw JSON."""
        collected: Dict[str, Any] = {
            "experiment_id": experiment_id,
            "query_start_ts": start_ts,
            "query_end_ts": end_ts,
            "step": self.DEFAULT_STEP,
            "metrics": {},
        }

        for metric in self.CANONICAL_METRICS:
            res = self.query_range(metric, start_ts, end_ts)
            collected["metrics"][metric] = res.get("result", [])

        out_dir = Path(raw_output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f"{experiment_id}_prometheus.json"
        with out_file.open("w", encoding="utf-8") as f:
            json.dump(collected, f, indent=2)

        return collected
