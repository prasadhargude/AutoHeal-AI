"""Feature Extractor for Observable Service Telemetry.

Extracts normalized, bounded Golden Signals and resource features from
raw Prometheus, Tempo, and log artifacts for each temporal window.

Strict Telemetry Semantics & Units:
- availability: Dimensionless fraction [0.0, 1.0] from Prometheus 'up' metric.
- request_rate: Rate of HTTP request counter changes over window duration (delta / dt) in req/s.
- http_5xx_rate: Rate of HTTP 5xx error counter changes over window duration (delta / dt) in errors/s.
- latency_seconds: Average HTTP request duration in seconds (delta_sum / delta_count).
- cpu_utilization: Normalized CPU usage fraction [0.0, 1.0] representing fraction of 1 core,
  derived from process_cpu_usage (Java) or rate of process_cpu_seconds_total (Node/Python).
- process_memory_rss_bytes: Resident / committed memory footprint in bytes.
- trace_span_count: Discrete count of distributed trace spans initiated in the specific window.
- error_log_count: Discrete count of container error log lines emitted in the specific window.

Data Quality & Applicability Semantics:
- Explicit metadata fields: feature_applicable, feature_available, telemetry_missing_reason.
- Non-applicable telemetry (uninstrumented services like postgres, dedicated-worker)
  is represented as empty strings (""), NEVER fabricated as numeric zero.
- Counter resets and service restarts are handled strictly via positive delta / reset detection.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, Dict, List, Optional
from fault_injector.dataset.windowing import TemporalWindow


class FeatureExtractor:
    """Computes service-level telemetry feature vectors for temporal windows."""

    # Universal cross-service predictive feature columns
    UNIVERSAL_FEATURE_COLUMNS = [
        "availability",
        "request_rate",
        "http_5xx_rate",
        "latency_seconds",
        "cpu_utilization",
        "process_memory_rss_bytes",
        "trace_span_count",
        "error_log_count",
    ]

    # Effective container CPU capacity for Spring Boot JVM (host NCPU in unconstrained Docker Compose)
    # Used to convert JVM OperatingSystemMXBean process load fraction [0.0, 1.0] to equivalent CPU cores
    JAVA_EFFECTIVE_CPUS: float = 12.0

    # Explicit telemetry data-quality metadata columns (NOT ML features)
    METADATA_COLUMNS = [
        "feature_applicable",
        "feature_available",
        "telemetry_missing_reason",
    ]

    # Full set of exported columns for tabular serialization
    FEATURE_COLUMNS = [
        "experiment_id",
        "window_index",
        "window_start_utc",
        "window_end_utc",
        "service_name",
        "feature_applicable",
        "feature_available",
        "telemetry_missing_reason",
        "availability",
        "request_rate",
        "http_5xx_rate",
        "latency_seconds",
        "cpu_utilization",
        "process_memory_rss_bytes",
        "trace_span_count",
        "error_log_count",
    ]

    # Services configured with Prometheus scrape endpoints
    SCRAPED_SERVICES = {"api-gateway", "web-service", "ai-service"}

    LOG_ERROR_RE = re.compile(r"(error|exception|fail|503|down)", re.IGNORECASE)

    @staticmethod
    def _find_metric_series(raw_prom: Dict[str, Any], metric_name: str, service_name: str) -> List[Dict[str, Any]]:
        """Finds matching series in Prometheus data for a specific service."""
        metrics_dict = raw_prom.get("metrics", {})
        results = metrics_dict.get(metric_name, [])
        matches = []
        for r in results:
            metric_labels = r.get("metric", {})
            svc_label = metric_labels.get("service") or metric_labels.get("job") or metric_labels.get("application")
            if svc_label == service_name or (service_name in str(metric_labels.values())):
                matches.append(r)
        return matches

    @staticmethod
    def _get_metric_value_near(series_list: List[Dict[str, Any]], target_ts: float, max_diff: float = 5.0) -> Optional[float]:
        """Finds sample value closest to target_ts in the series list within max_diff seconds."""
        best_val: Optional[float] = None
        min_diff = float("inf")
        for s in series_list:
            values = s.get("values", [])
            for pt in values:
                try:
                    ts = float(pt[0])
                    val = float(pt[1])
                    diff = abs(ts - target_ts)
                    if diff < min_diff and diff <= max_diff:
                        min_diff = diff
                        best_val = val
                except (ValueError, TypeError, IndexError):
                    continue
        return best_val

    @staticmethod
    def _get_counter_delta(
        series_list: List[Dict[str, Any]],
        w_start: float,
        w_end: float,
        tolerance: float = 2.5,
        default: Optional[float] = 0.0,
    ) -> Optional[float]:
        """Computes true monotonic counter change across [w_start, w_end].

        Handles counter resets (e.g. process restart) by detecting when v2 < v1
        and attributing the reset increase as v2, matching Prometheus rate() semantics.
        Returns default if no series or points match within tolerance.
        """
        if not series_list:
            return default

        total_delta = 0.0
        found_point = False
        for s in series_list:
            pts = s.get("values", [])
            if not pts:
                continue

            pt_start = min(pts, key=lambda p: abs(float(p[0]) - w_start))
            pt_end = min(pts, key=lambda p: abs(float(p[0]) - w_end))

            ts_start = float(pt_start[0])
            ts_end = float(pt_end[0])

            if abs(ts_start - w_start) <= tolerance and abs(ts_end - w_end) <= tolerance and ts_end > ts_start:
                try:
                    v1 = float(pt_start[1])
                    v2 = float(pt_end[1])
                    if v2 >= v1:
                        total_delta += (v2 - v1)
                    else:
                        # Counter reset occurred (process restarted)
                        total_delta += v2
                    found_point = True
                except (ValueError, TypeError):
                    continue
        return total_delta if found_point else default

    @classmethod
    def _get_jvm_memory_used(cls, raw_prom: Dict[str, Any], target_ts: float) -> Optional[float]:
        """Sums all JVM memory pools (heap and nonheap) for web-service to get total used bytes."""
        jvm_series = cls._find_metric_series(raw_prom, "jvm_memory_used_bytes", "web-service")
        if not jvm_series:
            return None
        total_bytes = 0.0
        found_any = False
        for s in jvm_series:
            v = cls._get_metric_value_near([s], target_ts, max_diff=5.0)
            if v is not None:
                total_bytes += v
                found_any = True
        return total_bytes if found_any else None

    @classmethod
    def extract_features(
        cls,
        window: TemporalWindow,
        raw_prom: Dict[str, Any],
        raw_tempo: Dict[str, Any],
        raw_logs: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Computes a normalized feature record with strict operational semantics."""
        mid_ts = (window.start_ts + window.end_ts) / 2.0
        window_duration = max(window.end_ts - window.start_ts, 1.0)
        service_name = window.service_name

        features: Dict[str, Any] = {
            "experiment_id": window.experiment_id,
            "window_index": window.window_index,
            "window_start_utc": window.start_utc_iso,
            "window_end_utc": window.end_utc_iso,
            "service_name": service_name,
        }

        # ------------------------------------------------------------------
        # 1. Uninstrumented Services (postgres, dedicated-worker)
        # ------------------------------------------------------------------
        if service_name not in cls.SCRAPED_SERVICES:
            features["feature_applicable"] = 0
            features["feature_available"] = 0
            features["telemetry_missing_reason"] = "NO_PROMETHEUS_SCRAPE_JOB"

            # Universal signals requiring Prometheus are not applicable
            features["availability"] = ""
            features["request_rate"] = ""
            features["http_5xx_rate"] = ""
            features["latency_seconds"] = ""
            features["cpu_utilization"] = ""
            features["process_memory_rss_bytes"] = ""

            # Tempo traces for root service
            trace_count = sum(
                1 for t in raw_tempo.get("traces", [])
                if t.get("rootServiceName") == service_name
                and (window.start_ts <= float(t.get("startTimeUnixNano", 0)) / 1e9 < window.end_ts)
            )
            features["trace_span_count"] = trace_count

            # Window-aligned Docker container error logs
            container_key = f"autoheal-{service_name}"
            container_logs = raw_logs.get("containers", {}).get(container_key, {})
            if not container_logs and service_name == "dedicated-worker":
                container_logs = (
                    raw_logs.get("containers", {}).get("autoheal-stress-cpu")
                    or raw_logs.get("containers", {}).get("autoheal-stress-mem")
                    or {}
                )
            
            error_lines_count = 0
            lines = container_logs.get("lines", [])
            for line in lines:
                if cls.LOG_ERROR_RE.search(line):
                    # Check timestamp if available (Docker logs --timestamps)
                    parts = line.split(maxsplit=1)
                    if parts:
                        try:
                            line_ts = datetime.datetime.fromisoformat(parts[0].replace("Z", "+00:00")).timestamp()
                            if window.start_ts <= line_ts < window.end_ts:
                                error_lines_count += 1
                        except (ValueError, TypeError):
                            # Fallback if unparseable
                            error_lines_count += 1
            features["error_log_count"] = error_lines_count

            return features

        # ------------------------------------------------------------------
        # 2. Scraped Services (api-gateway, web-service, ai-service)
        # ------------------------------------------------------------------
        features["feature_applicable"] = 1

        # Availability (Prometheus 'up' metric)
        up_series = cls._find_metric_series(raw_prom, "up", service_name)
        up_val = cls._get_metric_value_near(up_series, mid_ts, max_diff=5.0)

        if up_val is None:
            features["feature_available"] = 0
            features["telemetry_missing_reason"] = "SCRAPE_METRIC_UNAVAILABLE"
            features["availability"] = ""
            is_service_up = False
        else:
            features["feature_available"] = 1
            features["telemetry_missing_reason"] = "NONE"
            avail_score = 1.0 if up_val >= 1.0 else 0.0
            features["availability"] = avail_score
            is_service_up = (avail_score == 1.0)

        # ------------------------------------------------------------------
        # 3. HTTP Request Rate & 5xx Error Rate (Counter Changes Over Time)
        # ------------------------------------------------------------------
        if not is_service_up and service_name != "api-gateway":
            # Crashed target microservice serves 0 requests and emits 0 responses
            features["request_rate"] = 0.0
            features["http_5xx_rate"] = 0.0
        else:
            if service_name == "web-service":
                req_series = cls._find_metric_series(raw_prom, "http_server_requests_seconds_count", service_name)
                d_req = cls._get_counter_delta(req_series, window.start_ts, window.end_ts)
                
                err_series = [
                    s for s in req_series
                    if str(s.get("metric", {}).get("status", "")).startswith("5")
                    or s.get("metric", {}).get("outcome") == "SERVER_ERROR"
                ]
                d_err = cls._get_counter_delta(err_series, window.start_ts, window.end_ts)

            elif service_name == "api-gateway":
                req_series = cls._find_metric_series(raw_prom, "http_requests_total", service_name)
                gw_503_series = [
                    s for s in cls._find_metric_series(raw_prom, "gateway_downstream_duration_seconds_count", service_name)
                    if s.get("metric", {}).get("status_code") == "503"
                ]
                d_req = cls._get_counter_delta(req_series, window.start_ts, window.end_ts) + cls._get_counter_delta(gw_503_series, window.start_ts, window.end_ts)
                
                err_series = [
                    s for s in req_series
                    if str(s.get("metric", {}).get("status_code", "")).startswith("5")
                ] + gw_503_series
                d_err = cls._get_counter_delta(err_series, window.start_ts, window.end_ts)

            else:
                # ai-service
                req_series = cls._find_metric_series(raw_prom, "http_requests_total", service_name)
                d_req = cls._get_counter_delta(req_series, window.start_ts, window.end_ts)

                err_series = [
                    s for s in req_series
                    if str(s.get("metric", {}).get("status_code", "")).startswith("5")
                    or str(s.get("metric", {}).get("status", "")).startswith("5")
                ]
                d_err = cls._get_counter_delta(err_series, window.start_ts, window.end_ts)

            features["request_rate"] = round(d_req / window_duration, 3)
            features["http_5xx_rate"] = round(d_err / window_duration, 3)

        # ------------------------------------------------------------------
        # 4. Latency (Seconds)
        # ------------------------------------------------------------------
        avg_latency = 0.0
        if is_service_up:
            if service_name == "web-service":
                sum_s = cls._find_metric_series(raw_prom, "http_server_requests_seconds_sum", service_name)
                cnt_s = cls._find_metric_series(raw_prom, "http_server_requests_seconds_count", service_name)
                d_sum = cls._get_counter_delta(sum_s, window.start_ts, window.end_ts)
                d_cnt = cls._get_counter_delta(cnt_s, window.start_ts, window.end_ts)
                if d_cnt > 0:
                    avg_latency = d_sum / d_cnt
            else:
                sum_s = cls._find_metric_series(raw_prom, "http_request_duration_seconds_sum", service_name)
                cnt_s = cls._find_metric_series(raw_prom, "http_request_duration_seconds_count", service_name)
                d_sum = cls._get_counter_delta(sum_s, window.start_ts, window.end_ts)
                d_cnt = cls._get_counter_delta(cnt_s, window.start_ts, window.end_ts)
                if d_cnt > 0:
                    avg_latency = d_sum / d_cnt

        features["latency_seconds"] = round(avg_latency, 4)

        # ------------------------------------------------------------------
        # 5. CPU Utilization (Equivalent Cores: seconds/sec for Node.js/Python, JVM process CPU load for Java)
        # Note: Values are unclipped to accommodate multi-core/multi-threaded usage (>1.0 cores).
        # Missing samples or missing metric series evaluate to "" (not silently replaced with 0.0).
        # ------------------------------------------------------------------
        if not is_service_up:
            features["cpu_utilization"] = 0.0
        else:
            if service_name == "web-service":
                # Java OperatingSystemMXBean process load fraction [0.0, 1.0] across all available processors.
                # Converted to equivalent CPU cores by scaling by the effective container CPU capacity.
                cpu_series = cls._find_metric_series(raw_prom, "process_cpu_usage", service_name)
                if not cpu_series:
                    features["cpu_utilization"] = ""
                else:
                    cpu_val = cls._get_metric_value_near(cpu_series, mid_ts, max_diff=5.0)
                    if cpu_val is None or cpu_val < 0.0:
                        features["cpu_utilization"] = ""
                    else:
                        cores_equiv = cpu_val * cls.JAVA_EFFECTIVE_CPUS
                        features["cpu_utilization"] = round(cores_equiv, 4)
            else:
                # Rate of CPU seconds consumed per elapsed second (equivalent CPU cores)
                cpu_series = cls._find_metric_series(raw_prom, "process_cpu_seconds_total", service_name)
                if not cpu_series:
                    features["cpu_utilization"] = ""
                else:
                    d_cpu = cls._get_counter_delta(cpu_series, window.start_ts, window.end_ts, default=None)
                    if d_cpu is None:
                        features["cpu_utilization"] = ""
                    else:
                        cpu_rate = d_cpu / window_duration
                        features["cpu_utilization"] = round(cpu_rate, 4)

        # ------------------------------------------------------------------
        # 6. Process Memory (Bytes)
        # ------------------------------------------------------------------
        if not is_service_up:
            features["process_memory_rss_bytes"] = 0.0
        else:
            if service_name == "web-service":
                jvm_used = cls._get_jvm_memory_used(raw_prom, mid_ts)
                features["process_memory_rss_bytes"] = round(jvm_used, 1) if jvm_used is not None else 0.0
            else:
                mem_series = cls._find_metric_series(raw_prom, "process_resident_memory_bytes", service_name)
                mem_val = cls._get_metric_value_near(mem_series, mid_ts, max_diff=5.0)
                features["process_memory_rss_bytes"] = round(mem_val, 1) if mem_val is not None else 0.0

        # ------------------------------------------------------------------
        # 7. Tempo Trace Spans (Discrete Traces Initiated in Window)
        # ------------------------------------------------------------------
        trace_count = sum(
            1 for t in raw_tempo.get("traces", [])
            if t.get("rootServiceName") == service_name
            and (window.start_ts <= float(t.get("startTimeUnixNano", 0)) / 1e9 < window.end_ts)
        )
        features["trace_span_count"] = trace_count

        # ------------------------------------------------------------------
        # 8. Docker Error Logs (Discrete Error Lines Emitted in Window)
        # ------------------------------------------------------------------
        container_key = f"autoheal-{service_name}"
        container_logs = raw_logs.get("containers", {}).get(container_key, {})
        error_lines_count = 0
        lines = container_logs.get("lines", [])
        for line in lines:
            if cls.LOG_ERROR_RE.search(line):
                parts = line.split(maxsplit=1)
                if parts:
                    try:
                        line_ts = datetime.datetime.fromisoformat(parts[0].replace("Z", "+00:00")).timestamp()
                        if window.start_ts <= line_ts < window.end_ts:
                            error_lines_count += 1
                    except (ValueError, TypeError):
                        error_lines_count += 1
        features["error_log_count"] = error_lines_count

        return features
