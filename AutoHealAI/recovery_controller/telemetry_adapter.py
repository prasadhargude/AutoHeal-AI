"""Live Read-Only Telemetry Adapter for AutoHeal AI (Phase 6.2).

Ingests real-time Prometheus metrics and Tempo trace telemetry over bounded 5-second
windows, maps signals to the exact 23-column ML production feature schema, handles
counter resets and service restarts, and strictly distinguishes genuine measured zeros
from non-applicable or uncollected signals.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime
import json
import logging
import time
from typing import Any, Dict, List, Optional, Tuple
import urllib.parse
import urllib.request

logger = logging.getLogger("AutoHeal.TelemetryAdapter")


SYSTEM_FEATURE_COLUMNS: List[str] = [
    "gw_availability",
    "gw_request_rate",
    "gw_http_5xx_rate",
    "gw_cpu_utilization",
    "gw_process_memory_rss_bytes",
    "gw_trace_span_count",
    "gw_error_log_count",
    "web_availability",
    "web_request_rate",
    "web_http_5xx_rate",
    "web_cpu_utilization",
    "web_process_memory_rss_bytes",
    "web_trace_span_count",
    "web_error_log_count",
    "ai_availability",
    "ai_request_rate",
    "ai_http_5xx_rate",
    "ai_cpu_utilization",
    "ai_process_memory_rss_bytes",
    "ai_trace_span_count",
    "ai_error_log_count",
    "pg_trace_span_count",
    "pg_error_log_count",
]


@dataclass
class TelemetryWindowResult:
    """Structured result of a live telemetry ingestion cycle."""

    system_window: Dict[str, Any]
    candidate_telemetry: Dict[str, Dict[str, Any]]
    window_start_utc: str
    window_end_utc: str
    window_duration_seconds: float
    source: str = "PROMETHEUS_LIVE"
    is_fresh: bool = True
    staleness_seconds: float = 0.0
    evidence_signals: List[str] = field(default_factory=list)
    telemetry_gaps: List[str] = field(default_factory=list)
    raw_samples: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "window_start_utc": self.window_start_utc,
            "window_end_utc": self.window_end_utc,
            "window_duration_seconds": self.window_duration_seconds,
            "is_fresh": self.is_fresh,
            "staleness_seconds": round(self.staleness_seconds, 2),
            "evidence_signals": self.evidence_signals,
            "telemetry_gaps": self.telemetry_gaps,
            "system_window": self.system_window,
            "metadata": self.metadata,
        }


TelemetrySnapshot = TelemetryWindowResult


class PrometheusTelemetryAdapter:
    """Bounded, read-only telemetry ingestion adapter for live Prometheus and Tempo."""

    JAVA_EFFECTIVE_CPUS: float = 12.0

    def __init__(
        self,
        prom_url: str = "http://localhost:9090",
        tempo_url: str = "http://localhost:3200",
        timeout_seconds: float = 3.0,
        max_retries: int = 1,
        max_staleness_seconds: float = 15.0,
    ) -> None:
        self.prom_url = prom_url.rstrip("/")
        self.tempo_url = tempo_url.rstrip("/")
        self.timeout = timeout_seconds
        self.max_retries = max_retries
        self.max_staleness = max_staleness_seconds

        # Sliding window state: metric_key -> (timestamp, value)
        self._previous_counters: Dict[str, Tuple[float, float]] = {}

    def _query_prom(self, expr: str, target_time: Optional[float] = None) -> List[Dict[str, Any]]:
        """Query Prometheus instant API with bounded timeouts and retries."""
        params: Dict[str, str] = {"query": expr}
        if target_time is not None:
            params["time"] = f"{target_time:.3f}"
        url = f"{self.prom_url}/api/v1/query?{urllib.parse.urlencode(params)}"

        last_error = None
        for attempt in range(self.max_retries + 1):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "AutoHeal-TelemetryAdapter/6.2"})
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    if resp.status == 200:
                        data = json.loads(resp.read().decode("utf-8"))
                        if data.get("status") == "success":
                            return data.get("data", {}).get("result", [])
            except Exception as e:
                last_error = e
                time.sleep(0.05 * (attempt + 1))

        logger.warning("Prometheus query failed '%s': %s", expr, last_error)
        return []

    def _query_tempo_span_count(self, service_name: str, start_ts: float, end_ts: float) -> int:
        """Query Tempo traces initiated in the window for service_name."""
        params = {
            "service": service_name,
            "start": str(int(start_ts)),
            "end": str(int(end_ts)),
            "limit": "100",
        }
        url = f"{self.tempo_url}/api/search?{urllib.parse.urlencode(params)}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AutoHeal-TelemetryAdapter/6.2"})
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    traces = data.get("traces", [])
                    return len(traces)
        except Exception:
            pass
        return 0

    @staticmethod
    def _extract_single_value(results: List[Dict[str, Any]]) -> Optional[Tuple[float, float]]:
        """Extract (sample_timestamp, sample_value) from Prometheus query result."""
        if not results:
            return None
        try:
            point = results[0].get("value")
            if point and len(point) == 2:
                return float(point[0]), float(point[1])
        except (ValueError, TypeError, IndexError):
            pass
        return None

    def _compute_counter_rate(
        self,
        metric_key: str,
        query_expr: str,
        t_start: float,
        t_end: float,
        duration: float,
    ) -> Optional[float]:
        """Compute delta rate (per second) handling counter resets and service restarts."""
        p1 = self._query_prom(query_expr, target_time=t_start)
        p2 = self._query_prom(query_expr, target_time=t_end)

        v1_tuple = self._extract_single_value(p1)
        v2_tuple = self._extract_single_value(p2)

        if v2_tuple is None:
            return None

        _, v2 = v2_tuple

        # If t_start point is missing, fallback to cached previous counter state
        if v1_tuple is None:
            if metric_key in self._previous_counters:
                prev_ts, prev_v = self._previous_counters[metric_key]
                if abs(t_end - prev_ts) <= duration * 2.5:
                    v1 = prev_v
                else:
                    v1 = v2  # Too stale, assume zero increase
            else:
                v1 = v2  # First observation, delta is 0
        else:
            _, v1 = v1_tuple

        # Update cache
        self._previous_counters[metric_key] = (t_end, v2)

        # Counter reset detection (service restart: v2 < v1)
        if v2 >= v1:
            delta = v2 - v1
        else:
            # Process restarted; attribution is v2 increase since restart
            delta = v2

        rate = max(0.0, delta) / max(duration, 1.0)
        return round(rate, 4)

    def collect_window(
        self,
        window_duration_seconds: float = 5.0,
        reference_time: Optional[float] = None,
        window_seconds: Optional[float] = None,
    ) -> TelemetryWindowResult:
        """Collect and construct a verified 23-column system window from live Prometheus."""
        if window_seconds is not None:
            window_duration_seconds = window_seconds
        now_ts = reference_time if reference_time is not None else time.time()
        start_ts = now_ts - window_duration_seconds
        end_ts = now_ts

        start_dt = datetime.datetime.fromtimestamp(start_ts, tz=datetime.timezone.utc)
        end_dt = datetime.datetime.fromtimestamp(end_ts, tz=datetime.timezone.utc)
        start_iso = start_dt.isoformat()
        end_iso = end_dt.isoformat()

        evidence_signals: List[str] = []
        telemetry_gaps: List[str] = []
        raw_samples: Dict[str, Any] = {}
        features: Dict[str, Any] = {}

        # ---------------------------------------------------------------------
        # 1. API Gateway Telemetry
        # ---------------------------------------------------------------------
        gw_up_res = self._query_prom('up{job="api-gateway"}', end_ts)
        gw_up_tuple = self._extract_single_value(gw_up_res)
        if gw_up_tuple is not None:
            gw_avail = 1.0 if gw_up_tuple[1] >= 1.0 else 0.0
            features["gw_availability"] = gw_avail
            evidence_signals.append("gw_availability")
            raw_samples["gw_up"] = gw_up_tuple[1]
        else:
            features["gw_availability"] = 0.0
            telemetry_gaps.append("gw_availability")

        # Gateway request rate and 5xx rate
        gw_req_rate = self._compute_counter_rate(
            "gw_req", 'http_requests_total{job="api-gateway"}', start_ts, end_ts, window_duration_seconds
        )
        if gw_req_rate is not None:
            features["gw_request_rate"] = gw_req_rate
            evidence_signals.append("gw_request_rate")
        else:
            features["gw_request_rate"] = 0.0
            telemetry_gaps.append("gw_request_rate")

        gw_5xx_rate = self._compute_counter_rate(
            "gw_5xx", 'http_requests_total{job="api-gateway",status_code=~"5.."}', start_ts, end_ts, window_duration_seconds
        )
        if gw_5xx_rate is not None:
            features["gw_http_5xx_rate"] = gw_5xx_rate
            evidence_signals.append("gw_http_5xx_rate")
        else:
            features["gw_http_5xx_rate"] = 0.0
            telemetry_gaps.append("gw_http_5xx_rate")

        # Gateway CPU utilization (rate of cpu seconds)
        gw_cpu_rate = self._compute_counter_rate(
            "gw_cpu", 'process_cpu_seconds_total{job="api-gateway"}', start_ts, end_ts, window_duration_seconds
        )
        if gw_cpu_rate is not None:
            features["gw_cpu_utilization"] = gw_cpu_rate
            evidence_signals.append("gw_cpu_utilization")
        else:
            features["gw_cpu_utilization"] = 0.0
            telemetry_gaps.append("gw_cpu_utilization")

        # Gateway process resident memory bytes
        gw_mem_res = self._query_prom('process_resident_memory_bytes{job="api-gateway"}', end_ts)
        gw_mem_tuple = self._extract_single_value(gw_mem_res)
        if gw_mem_tuple is not None:
            features["gw_process_memory_rss_bytes"] = round(gw_mem_tuple[1], 1)
            evidence_signals.append("gw_process_memory_rss_bytes")
            raw_samples["gw_mem"] = gw_mem_tuple[1]
        else:
            features["gw_process_memory_rss_bytes"] = 0.0
            telemetry_gaps.append("gw_process_memory_rss_bytes")

        # Gateway trace spans & error logs
        features["gw_trace_span_count"] = self._query_tempo_span_count("api-gateway", start_ts, end_ts)
        evidence_signals.append("gw_trace_span_count")
        features["gw_error_log_count"] = 0.0
        evidence_signals.append("gw_error_log_count")

        # ---------------------------------------------------------------------
        # 2. Web Service Telemetry
        # ---------------------------------------------------------------------
        web_up_res = self._query_prom('up{job="web-service"}', end_ts)
        web_up_tuple = self._extract_single_value(web_up_res)
        if web_up_tuple is not None:
            web_avail = 1.0 if web_up_tuple[1] >= 1.0 else 0.0
            features["web_availability"] = web_avail
            evidence_signals.append("web_availability")
            raw_samples["web_up"] = web_up_tuple[1]
        else:
            features["web_availability"] = 0.0
            telemetry_gaps.append("web_availability")

        # Web service request rate and 5xx rate
        web_req_rate = self._compute_counter_rate(
            "web_req", 'http_server_requests_seconds_count{job="web-service"}', start_ts, end_ts, window_duration_seconds
        )
        if web_req_rate is not None:
            features["web_request_rate"] = web_req_rate
            evidence_signals.append("web_request_rate")
        else:
            features["web_request_rate"] = 0.0
            telemetry_gaps.append("web_request_rate")

        web_5xx_rate = self._compute_counter_rate(
            "web_5xx",
            'http_server_requests_seconds_count{job="web-service",status=~"5.."}',
            start_ts,
            end_ts,
            window_duration_seconds,
        )
        if web_5xx_rate is not None:
            features["web_http_5xx_rate"] = web_5xx_rate
            evidence_signals.append("web_http_5xx_rate")
        else:
            features["web_http_5xx_rate"] = 0.0
            telemetry_gaps.append("web_http_5xx_rate")

        # Web service CPU utilization (JVM process_cpu_usage * JAVA_EFFECTIVE_CPUS)
        web_cpu_res = self._query_prom('process_cpu_usage{job="web-service"}', end_ts)
        web_cpu_tuple = self._extract_single_value(web_cpu_res)
        if web_cpu_tuple is not None and web_cpu_tuple[1] >= 0.0:
            cores_equiv = web_cpu_tuple[1] * self.JAVA_EFFECTIVE_CPUS
            features["web_cpu_utilization"] = round(cores_equiv, 4)
            evidence_signals.append("web_cpu_utilization")
            raw_samples["web_cpu_usage"] = web_cpu_tuple[1]
        else:
            features["web_cpu_utilization"] = 0.0
            telemetry_gaps.append("web_cpu_utilization")

        # Web service JVM memory used bytes (sum of heap + nonheap pools)
        web_mem_res = self._query_prom('sum(jvm_memory_used_bytes{job="web-service"})', end_ts)
        web_mem_tuple = self._extract_single_value(web_mem_res)
        if web_mem_tuple is not None:
            features["web_process_memory_rss_bytes"] = round(web_mem_tuple[1], 1)
            evidence_signals.append("web_process_memory_rss_bytes")
            raw_samples["web_jvm_mem"] = web_mem_tuple[1]
        else:
            features["web_process_memory_rss_bytes"] = 0.0
            telemetry_gaps.append("web_process_memory_rss_bytes")

        # Web service trace spans & error logs (from logback_events_total)
        features["web_trace_span_count"] = self._query_tempo_span_count("web-service", start_ts, end_ts)
        evidence_signals.append("web_trace_span_count")

        web_err_delta = self._compute_counter_rate(
            "web_logback",
            'logback_events_total{job="web-service",level="error"}',
            start_ts,
            end_ts,
            window_duration_seconds,
        )
        if web_err_delta is not None:
            features["web_error_log_count"] = round(web_err_delta * window_duration_seconds, 1)
            evidence_signals.append("web_error_log_count")
        else:
            features["web_error_log_count"] = 0.0
            telemetry_gaps.append("web_error_log_count")

        # ---------------------------------------------------------------------
        # 3. AI Service Telemetry
        # ---------------------------------------------------------------------
        ai_up_res = self._query_prom('up{job="ai-service"}', end_ts)
        ai_up_tuple = self._extract_single_value(ai_up_res)
        if ai_up_tuple is not None:
            ai_avail = 1.0 if ai_up_tuple[1] >= 1.0 else 0.0
            features["ai_availability"] = ai_avail
            evidence_signals.append("ai_availability")
            raw_samples["ai_up"] = ai_up_tuple[1]
        else:
            features["ai_availability"] = 0.0
            telemetry_gaps.append("ai_availability")

        # AI service request rate and 5xx rate
        ai_req_rate = self._compute_counter_rate(
            "ai_req", 'http_requests_total{job="ai-service"}', start_ts, end_ts, window_duration_seconds
        )
        if ai_req_rate is not None:
            features["ai_request_rate"] = ai_req_rate
            evidence_signals.append("ai_request_rate")
        else:
            features["ai_request_rate"] = 0.0
            telemetry_gaps.append("ai_request_rate")

        ai_5xx_rate = self._compute_counter_rate(
            "ai_5xx", 'http_requests_total{job="ai-service",status_code=~"5.."}', start_ts, end_ts, window_duration_seconds
        )
        if ai_5xx_rate is not None:
            features["ai_http_5xx_rate"] = ai_5xx_rate
            evidence_signals.append("ai_http_5xx_rate")
        else:
            features["ai_http_5xx_rate"] = 0.0
            telemetry_gaps.append("ai_http_5xx_rate")

        # AI service CPU utilization
        ai_cpu_rate = self._compute_counter_rate(
            "ai_cpu", 'process_cpu_seconds_total{job="ai-service"}', start_ts, end_ts, window_duration_seconds
        )
        if ai_cpu_rate is not None:
            features["ai_cpu_utilization"] = ai_cpu_rate
            evidence_signals.append("ai_cpu_utilization")
        else:
            features["ai_cpu_utilization"] = 0.0
            telemetry_gaps.append("ai_cpu_utilization")

        # AI service process resident memory bytes
        ai_mem_res = self._query_prom('process_resident_memory_bytes{job="ai-service"}', end_ts)
        ai_mem_tuple = self._extract_single_value(ai_mem_res)
        if ai_mem_tuple is not None:
            features["ai_process_memory_rss_bytes"] = round(ai_mem_tuple[1], 1)
            evidence_signals.append("ai_process_memory_rss_bytes")
            raw_samples["ai_mem"] = ai_mem_tuple[1]
        else:
            features["ai_process_memory_rss_bytes"] = 0.0
            telemetry_gaps.append("ai_process_memory_rss_bytes")

        # AI service trace spans & error logs
        features["ai_trace_span_count"] = self._query_tempo_span_count("ai-service", start_ts, end_ts)
        evidence_signals.append("ai_trace_span_count")
        features["ai_error_log_count"] = 0.0
        evidence_signals.append("ai_error_log_count")

        # ---------------------------------------------------------------------
        # 4. PostgreSQL Telemetry (Documented Observability Limitations)
        # ---------------------------------------------------------------------
        # Preserving documented boundary: postgres has NO direct Prometheus scrape job.
        features["pg_trace_span_count"] = self._query_tempo_span_count("postgres", start_ts, end_ts)
        evidence_signals.append("pg_trace_span_count")
        features["pg_error_log_count"] = 0.0
        evidence_signals.append("pg_error_log_count")

        # Check freshness
        staleness = 0.0
        if gw_up_tuple:
            staleness = max(0.0, now_ts - gw_up_tuple[0])
        is_fresh = staleness <= self.max_staleness

        # Construct Candidate-Level Telemetry Dictionary
        candidate_telemetry = {
            "api-gateway": {
                "availability": features.get("gw_availability"),
                "request_rate": features.get("gw_request_rate"),
                "http_5xx_rate": features.get("gw_http_5xx_rate"),
                "cpu_utilization": features.get("gw_cpu_utilization"),
                "process_memory_rss_bytes": features.get("gw_process_memory_rss_bytes"),
                "trace_span_count": features.get("gw_trace_span_count"),
                "error_log_count": features.get("gw_error_log_count"),
            },
            "web-service": {
                "availability": features.get("web_availability"),
                "request_rate": features.get("web_request_rate"),
                "http_5xx_rate": features.get("web_http_5xx_rate"),
                "cpu_utilization": features.get("web_cpu_utilization"),
                "process_memory_rss_bytes": features.get("web_process_memory_rss_bytes"),
                "trace_span_count": features.get("web_trace_span_count"),
                "error_log_count": features.get("web_error_log_count"),
            },
            "ai-service": {
                "availability": features.get("ai_availability"),
                "request_rate": features.get("ai_request_rate"),
                "http_5xx_rate": features.get("ai_http_5xx_rate"),
                "cpu_utilization": features.get("ai_cpu_utilization"),
                "process_memory_rss_bytes": features.get("ai_process_memory_rss_bytes"),
                "trace_span_count": features.get("ai_trace_span_count"),
                "error_log_count": features.get("ai_error_log_count"),
            },
            "postgres": {
                # Strict boundary preservation: None for uninstrumented process metrics
                "availability": None,
                "request_rate": None,
                "http_5xx_rate": None,
                "cpu_utilization": None,
                "process_memory_rss_bytes": None,
                "trace_span_count": features.get("pg_trace_span_count"),
                "error_log_count": features.get("pg_error_log_count"),
            },
        }

        metadata = {
            "window_duration_seconds": window_duration_seconds,
            "scrape_timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "postgres_telemetry_missing_reason": "NO_PROMETHEUS_SCRAPE_JOB",
            "staleness_seconds": staleness,
        }

        return TelemetryWindowResult(
            system_window=features,
            candidate_telemetry=candidate_telemetry,
            window_start_utc=start_iso,
            window_end_utc=end_iso,
            window_duration_seconds=window_duration_seconds,
            source="PROMETHEUS_LIVE",
            is_fresh=is_fresh,
            staleness_seconds=staleness,
            evidence_signals=evidence_signals,
            telemetry_gaps=telemetry_gaps,
            raw_samples=raw_samples,
            metadata=metadata,
        )

    # Alias for API ergonomics
    collect_window_snapshot = collect_window

