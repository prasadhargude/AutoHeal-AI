"""Unified Telemetry Orchestrator.

Coordinates collection across Prometheus, Tempo, and Docker logs
for a specified experiment time interval.
"""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any, Dict
from fault_injector.telemetry.prometheus import PrometheusCollector
from fault_injector.telemetry.tempo import TempoCollector
from fault_injector.telemetry.logs import DockerLogCollector


class TelemetryOrchestrator:
    """Manages coordinated telemetry collection across all observability backends."""

    def __init__(
        self,
        prometheus_url: str = PrometheusCollector.DEFAULT_PROMETHEUS_URL,
        tempo_url: str = TempoCollector.DEFAULT_TEMPO_URL,
    ) -> None:
        self.prom = PrometheusCollector(prometheus_url)
        self.tempo = TempoCollector(tempo_url)
        self.logs = DockerLogCollector()

    def collect(
        self,
        experiment_id: str,
        start_utc_iso: str,
        end_utc_iso: str,
        raw_output_dir: Path | str = "datasets/raw",
    ) -> Dict[str, Any]:
        """Collects telemetry from Prometheus, Tempo, and Docker logs."""
        dt_start = datetime.datetime.fromisoformat(start_utc_iso)
        dt_end = datetime.datetime.fromisoformat(end_utc_iso)
        start_epoch = dt_start.timestamp()
        end_epoch = dt_end.timestamp()

        # Add 5s margin for Prometheus step alignment
        prom_data = self.prom.collect_experiment_telemetry(
            experiment_id=experiment_id,
            start_ts=start_epoch - 5.0,
            end_ts=end_epoch + 5.0,
            raw_output_dir=raw_output_dir,
        )

        tempo_data = self.tempo.collect_experiment_traces(
            experiment_id=experiment_id,
            start_ts=start_epoch,
            end_ts=end_epoch,
            raw_output_dir=raw_output_dir,
        )

        log_summary = self.logs.collect_experiment_logs(
            experiment_id=experiment_id,
            since_iso=start_utc_iso,
            until_iso=end_utc_iso,
            raw_output_dir=raw_output_dir,
        )

        prom_metrics_count = sum(len(v) for v in prom_data.get("metrics", {}).values())

        return {
            "experiment_id": experiment_id,
            "prometheus_series_count": prom_metrics_count,
            "tempo_trace_count": tempo_data.get("trace_count", 0),
            "log_lines_count": log_summary.get("total_lines", 0),
            "log_error_count": log_summary.get("error_lines", 0),
            "telemetry_complete": prom_metrics_count > 0,
        }
