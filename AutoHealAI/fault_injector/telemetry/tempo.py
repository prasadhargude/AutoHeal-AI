"""Grafana Tempo Distributed Trace Collector.

Queries Tempo TraceQL search API to retrieve trace summaries, span counts,
and cross-service dependency edges during the experiment interval.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests


class TempoCollector:
    """Collects distributed traces from local Grafana Tempo on :3200."""

    DEFAULT_TEMPO_URL = "http://localhost:3200"

    def __init__(self, base_url: str = DEFAULT_TEMPO_URL) -> None:
        self.base_url = base_url.rstrip("/")

    def search_traces(
        self,
        start_ts: int,
        end_ts: int,
        limit: int = 50,
        timeout: float = 5.0,
    ) -> Dict[str, Any]:
        """Queries /api/search for traces ingested within [start_ts, end_ts]."""
        url = f"{self.base_url}/api/search"
        params = {
            "start": str(start_ts),
            "end": str(end_ts),
            "limit": str(limit),
        }
        try:
            resp = requests.get(url, params=params, timeout=timeout)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            return {"error": str(e), "traces": []}

    def collect_experiment_traces(
        self,
        experiment_id: str,
        start_ts: float,
        end_ts: float,
        raw_output_dir: Path | str = "datasets/raw",
    ) -> Dict[str, Any]:
        """Collects trace metadata and stores raw payload."""
        data = self.search_traces(int(start_ts), int(end_ts))
        traces = data.get("traces", [])

        out_dir = Path(raw_output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f"{experiment_id}_tempo.json"
        with out_file.open("w", encoding="utf-8") as f:
            json.dump({
                "experiment_id": experiment_id,
                "start_ts": start_ts,
                "end_ts": end_ts,
                "trace_count": len(traces),
                "traces": traces,
            }, f, indent=2)

        return {"trace_count": len(traces), "traces": traces}
