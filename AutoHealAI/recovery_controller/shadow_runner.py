"""Shadow-Mode Runner and Recovery Validation Engine (Phase 6.2).

Coordinates bounded live telemetry pilot and historical offline replay against
the Safe Recovery Controller in strict read-only shadow mode.
Guarantees absolute actuator isolation with zero infrastructure mutation.
"""

from __future__ import annotations

import csv
import datetime
import json
import logging
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from recovery_controller.contracts import (
    IncidentLifecycleState,
    RecoveryActionStatus,
)
from recovery_controller.controller import IncidentReport, RecoveryController
from recovery_controller.executor import ShadowModeActuatorViolationError
from recovery_controller.telemetry_adapter import PrometheusTelemetryAdapter, TelemetrySnapshot

logger = logging.getLogger("autoheal.shadow_runner")


class ShadowRunner:
    """Manages Phase 6.2 Shadow-Mode Pilot and Historical Replay Validation."""

    def __init__(
        self,
        controller: Optional[RecoveryController] = None,
        telemetry_adapter: Optional[PrometheusTelemetryAdapter] = None,
        repo_root: Optional[Path] = None,
        shadow_mode: bool = True,
    ) -> None:
        if not shadow_mode:
            raise ShadowModeActuatorViolationError(
                "CRITICAL SAFETY VIOLATION: Shadow mode is strictly mandatory in Phase 6.2. "
                "Disabling shadow mode is prohibited."
            )
        self.shadow_mode = shadow_mode
        self.repo_root = Path(repo_root or ".")
        self.controller = controller or RecoveryController(
            repo_root=self.repo_root,
            dry_run=True,
        )
        self.telemetry_adapter = telemetry_adapter or PrometheusTelemetryAdapter()

    # -------------------------------------------------------------------------
    # Mode A: Live Healthy Shadow Pilot
    # -------------------------------------------------------------------------

    def run_live_pilot(
        self,
        num_windows: int = 6,
        window_seconds: float = 5.0,
        inter_window_delay_seconds: float = 1.0,
    ) -> Dict[str, Any]:
        """Execute a read-only live pilot against running cluster telemetry.

        Args:
            num_windows: Number of consecutive 5-second windows to collect and process.
            window_seconds: Telemetry window duration (default 5.0 seconds).
            inter_window_delay_seconds: Pause between windows to ensure fresh observations.

        Returns:
            Dict containing pilot summary metrics, latency statistics, and observation logs.
        """
        logger.info(
            "Starting Phase 6.2 Live Shadow Pilot: num_windows=%d, window_duration=%.1fs",
            num_windows,
            window_seconds,
        )
        pilot_start_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        t0 = time.perf_counter()

        window_reports: List[Dict[str, Any]] = []
        latencies_ms: List[float] = []
        missingness_counts: Dict[str, int] = {}
        fault_counts: Dict[str, int] = {}
        root_cause_counts: Dict[str, int] = {}
        policy_outcomes: Dict[str, int] = {}
        anomalies_detected = 0
        dedup_count = 0
        proposed_actions: List[Dict[str, Any]] = []

        for w_idx in range(num_windows):
            snap_start = time.perf_counter()
            # 1. Ingest actual live telemetry snapshot
            snapshot = self.telemetry_adapter.collect_window_snapshot(
                window_seconds=window_seconds,
            )

            # Record missing metrics
            for gap in snapshot.telemetry_gaps:
                missingness_counts[gap] = missingness_counts.get(gap, 0) + 1

            # 2. Process through Recovery Controller in shadow mode
            proc_start = time.perf_counter()
            report = self.controller.process_telemetry_window(
                system_window=snapshot.system_window,
                candidate_telemetry=snapshot.candidate_telemetry,
                observation_source="PROMETHEUS_LIVE",
            )
            proc_latency_ms = (time.perf_counter() - proc_start) * 1000.0
            latencies_ms.append(proc_latency_ms)

            # Strict actuator isolation verification
            if report.infrastructure_mutated:
                raise ShadowModeActuatorViolationError(
                    f"CRITICAL SAFETY VIOLATION: Report indicates infrastructure mutation occurred on window {w_idx}!"
                )

            # Collect metrics
            if report.is_anomaly:
                anomalies_detected += 1
            if report.policy_outcome == "DEBOUNCED":
                dedup_count += 1
            if report.proposed_action is not None:
                proposed_actions.append({
                    "window_index": w_idx,
                    "action": report.proposed_action,
                    "target_service": report.target_service,
                    "incident_id": report.incident_id,
                })

            f_key = report.predicted_fault
            fault_counts[f_key] = fault_counts.get(f_key, 0) + 1

            rc_key = report.root_cause_service or "NONE"
            root_cause_counts[rc_key] = root_cause_counts.get(rc_key, 0) + 1

            p_key = report.policy_outcome
            policy_outcomes[p_key] = policy_outcomes.get(p_key, 0) + 1

            window_reports.append({
                "window_index": w_idx,
                "timestamp_utc": report.timestamp_utc,
                "is_anomaly": report.is_anomaly,
                "predicted_fault": report.predicted_fault,
                "root_cause_service": report.root_cause_service,
                "policy_outcome": report.policy_outcome,
                "lifecycle_state": report.lifecycle_state.value,
                "proposed_action": report.proposed_action,
                "target_service": report.target_service,
                "dry_run_executed": report.dry_run_executed,
                "infrastructure_mutated": report.infrastructure_mutated,
                "observation_source": report.observation_source,
                "telemetry_gaps": snapshot.telemetry_gaps,
                "latency_ms": round(proc_latency_ms, 2),
            })

            # Optional pause between consecutive live windows
            if w_idx < num_windows - 1 and inter_window_delay_seconds > 0:
                time.sleep(inter_window_delay_seconds)

        total_elapsed = time.perf_counter() - t0
        pilot_end_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()

        avg_lat = sum(latencies_ms) / len(latencies_ms) if latencies_ms else 0.0
        max_lat = max(latencies_ms) if latencies_ms else 0.0

        return {
            "mode": "LIVE_HEALTHY_PILOT",
            "pilot_start_utc": pilot_start_utc,
            "pilot_end_utc": pilot_end_utc,
            "total_windows_observed": num_windows,
            "duration_seconds": round(total_elapsed, 2),
            "anomalies_detected": anomalies_detected,
            "faults_classified": fault_counts,
            "root_causes_ranked": root_cause_counts,
            "policy_outcomes": policy_outcomes,
            "deduplication_count": dedup_count,
            "proposed_actions_count": len(proposed_actions),
            "proposed_actions": proposed_actions,
            "telemetry_gaps_summary": missingness_counts,
            "latency_ms": {
                "average": round(avg_lat, 2),
                "max": round(max_lat, 2),
                "min": round(min(latencies_ms) if latencies_ms else 0.0, 2),
            },
            "infrastructure_mutated": False,
            "window_reports": window_reports,
        }

    # -------------------------------------------------------------------------
    # Mode B: Historical Telemetry Replay
    # -------------------------------------------------------------------------

    def run_historical_replay(
        self,
        dataset_path: Optional[Path] = None,
        max_windows: Optional[int] = None,
        scenario_filter: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Replay retained raw campaign telemetry and evaluate against ground truth.

        Args:
            dataset_path: Path to consolidated_system_windows CSV.
            max_windows: Optional limit on replayed windows.
            scenario_filter: Optional list of fault types / scenarios to evaluate.

        Returns:
            Dict containing replay performance metrics, confusion matrices, and policy actions.
        """
        csv_file = Path(
            dataset_path
            or (self.repo_root / "datasets" / "processed" / "consolidated_system_windows_v1.4.0-ml-ready.csv")
        )
        if not csv_file.exists():
            raise FileNotFoundError(f"Historical replay dataset not found: {csv_file}")

        logger.info("Starting Phase 6.2 Historical Teleplay Replay from %s", csv_file)
        replay_start_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        t0 = time.perf_counter()

        # Metrics trackers
        total_windows = 0
        episodes_seen: Set[str] = set()
        tp_anom, fp_anom, tn_anom, fn_anom = 0, 0, 0, 0

        # Fault classification tracking: (gt_fault, pred_fault) -> count
        fault_confusion: Dict[Tuple[str, str], int] = {}
        fault_classes: Set[str] = set()

        # Root-cause ranking tracking: eligible incidents where top1 matches gt
        eligible_ranking_count = 0
        correct_ranking_count = 0
        ranking_candidate_distribution: Dict[str, int] = {}

        policy_outcomes: Dict[str, int] = {}
        latencies_ms: List[float] = []
        replayed_reports: List[Dict[str, Any]] = []

        with open(csv_file, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if max_windows is not None and total_windows >= max_windows:
                    break

                fault_type = row.get("fault_type", "NORMAL")
                if scenario_filter and fault_type not in scenario_filter:
                    continue

                total_windows += 1
                exp_id = row.get("experiment_id", "unknown")
                episodes_seen.add(exp_id)

                # Ground truth
                gt_is_anomaly = int(row.get("system_is_anomaly", 0)) == 1
                gt_fault = fault_type if gt_is_anomaly else "NORMAL"
                gt_root_cause = row.get("root_cause_service", "NONE")

                fault_classes.add(gt_fault)

                # Construct system_window dict (floats or None)
                system_window: Dict[str, Any] = {
                    "experiment_id": exp_id,
                    "window_index": int(row.get("window_index", 0)),
                }
                for k, v in row.items():
                    if k in [
                        "gw_availability", "gw_request_rate", "gw_http_5xx_rate", "gw_latency_seconds",
                        "gw_cpu_utilization", "gw_process_memory_rss_bytes", "gw_trace_span_count", "gw_error_log_count",
                        "web_availability", "web_request_rate", "web_http_5xx_rate", "web_latency_seconds",
                        "web_cpu_utilization", "web_process_memory_rss_bytes", "web_trace_span_count", "web_error_log_count",
                        "ai_availability", "ai_request_rate", "ai_http_5xx_rate", "ai_latency_seconds",
                        "ai_cpu_utilization", "ai_process_memory_rss_bytes", "ai_trace_span_count",
                        "pg_availability", "pg_request_rate", "pg_http_5xx_rate", "pg_latency_seconds",
                        "pg_cpu_utilization", "pg_process_memory_rss_bytes", "pg_trace_span_count", "pg_error_log_count",
                        "worker_availability", "worker_request_rate", "worker_http_5xx_rate", "worker_latency_seconds",
                        "worker_cpu_utilization", "worker_process_memory_rss_bytes", "worker_trace_span_count", "worker_error_log_count",
                    ]:
                        if v is not None and v.strip() != "":
                            try:
                                system_window[k] = float(v)
                            except ValueError:
                                system_window[k] = None
                        else:
                            system_window[k] = None

                # Construct candidate telemetry from row
                candidate_telemetry: Dict[str, Dict[str, Any]] = {
                    "api-gateway": {
                        "availability": system_window.get("gw_availability"),
                        "cpu_utilization": system_window.get("gw_cpu_utilization"),
                        "process_memory_rss_bytes": system_window.get("gw_process_memory_rss_bytes"),
                        "http_5xx_rate": system_window.get("gw_http_5xx_rate"),
                        "latency_seconds": system_window.get("gw_latency_seconds"),
                        "request_rate": system_window.get("gw_request_rate"),
                        "trace_span_count": system_window.get("gw_trace_span_count"),
                        "error_log_count": system_window.get("gw_error_log_count"),
                    },
                    "web-service": {
                        "availability": system_window.get("web_availability"),
                        "cpu_utilization": system_window.get("web_cpu_utilization"),
                        "process_memory_rss_bytes": system_window.get("web_process_memory_rss_bytes"),
                        "http_5xx_rate": system_window.get("web_http_5xx_rate"),
                        "latency_seconds": system_window.get("web_latency_seconds"),
                        "request_rate": system_window.get("web_request_rate"),
                        "trace_span_count": system_window.get("web_trace_span_count"),
                        "error_log_count": system_window.get("web_error_log_count"),
                    },
                    "ai-service": {
                        "availability": system_window.get("ai_availability"),
                        "cpu_utilization": system_window.get("ai_cpu_utilization"),
                        "process_memory_rss_bytes": system_window.get("ai_process_memory_rss_bytes"),
                        "http_5xx_rate": system_window.get("ai_http_5xx_rate"),
                        "latency_seconds": system_window.get("ai_latency_seconds"),
                        "request_rate": system_window.get("ai_request_rate"),
                        "trace_span_count": system_window.get("ai_trace_span_count"),
                        "error_log_count": system_window.get("ai_error_log_count"),
                    },
                    "postgres": {
                        "availability": system_window.get("pg_availability"),
                        "cpu_utilization": system_window.get("pg_cpu_utilization"),
                        "process_memory_rss_bytes": system_window.get("pg_process_memory_rss_bytes"),
                        "http_5xx_rate": system_window.get("pg_http_5xx_rate"),
                        "latency_seconds": system_window.get("pg_latency_seconds"),
                        "request_rate": system_window.get("pg_request_rate"),
                        "trace_span_count": system_window.get("pg_trace_span_count"),
                        "error_log_count": system_window.get("pg_error_log_count"),
                    },
                }

                proc_t0 = time.perf_counter()
                report = self.controller.process_telemetry_window(
                    system_window=system_window,
                    candidate_telemetry=candidate_telemetry,
                    observation_source="HISTORICAL_REPLAY",
                )
                proc_lat_ms = (time.perf_counter() - proc_t0) * 1000.0
                latencies_ms.append(proc_lat_ms)

                # Actuator isolation assert
                if report.infrastructure_mutated:
                    raise ShadowModeActuatorViolationError(
                        f"CRITICAL SAFETY VIOLATION: Actuator mutated infrastructure on historical replay window {total_windows}!"
                    )

                # Anomaly confusion
                pred_anom = report.is_anomaly
                if pred_anom and gt_is_anomaly:
                    tp_anom += 1
                elif pred_anom and not gt_is_anomaly:
                    fp_anom += 1
                elif not pred_anom and not gt_is_anomaly:
                    tn_anom += 1
                else:
                    fn_anom += 1

                # Fault classification confusion
                pred_fault = report.predicted_fault
                fault_classes.add(pred_fault)
                pair = (gt_fault, pred_fault)
                fault_confusion[pair] = fault_confusion.get(pair, 0) + 1

                # Root-cause ranking accuracy (only on eligible ground truth root cause)
                if gt_is_anomaly and gt_root_cause in ["web-service", "ai-service", "postgres", "api-gateway"]:
                    eligible_ranking_count += 1
                    pred_rc = report.root_cause_service
                    ranking_candidate_distribution[pred_rc or "NONE"] = (
                        ranking_candidate_distribution.get(pred_rc or "NONE", 0) + 1
                    )
                    if pred_rc == gt_root_cause:
                        correct_ranking_count += 1

                # Policy outcomes
                p_out = report.policy_outcome
                policy_outcomes[p_out] = policy_outcomes.get(p_out, 0) + 1

        total_elapsed = time.perf_counter() - t0
        replay_end_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()

        # Compute anomaly detection metrics
        anom_total = tp_anom + fp_anom + tn_anom + fn_anom
        anom_acc = (tp_anom + tn_anom) / anom_total if anom_total > 0 else 0.0
        anom_prec = tp_anom / (tp_anom + fp_anom) if (tp_anom + fp_anom) > 0 else 0.0
        anom_rec = tp_anom / (tp_anom + fn_anom) if (tp_anom + fn_anom) > 0 else 0.0
        anom_f1 = (
            2.0 * anom_prec * anom_rec / (anom_prec + anom_rec)
            if (anom_prec + anom_rec) > 0
            else 0.0
        )

        # Compute fault classification overall accuracy
        correct_fault = sum(
            count for (gt, pred), count in fault_confusion.items() if gt == pred
        )
        fault_acc = correct_fault / total_windows if total_windows > 0 else 0.0

        # Compute ranking Top-1 accuracy
        top1_rank_acc = (
            correct_ranking_count / eligible_ranking_count
            if eligible_ranking_count > 0
            else 0.0
        )

        # Format confusion matrix for reporting
        formatted_confusion = {
            f"{gt} -> {pred}": count for (gt, pred), count in fault_confusion.items()
        }

        return {
            "mode": "HISTORICAL_REPLAY",
            "dataset_path": str(csv_file),
            "replay_start_utc": replay_start_utc,
            "replay_end_utc": replay_end_utc,
            "total_windows_replayed": total_windows,
            "total_episodes_replayed": len(episodes_seen),
            "duration_seconds": round(total_elapsed, 2),
            "anomaly_detection": {
                "accuracy": round(anom_acc, 4),
                "precision": round(anom_prec, 4),
                "recall": round(anom_rec, 4),
                "f1_score": round(anom_f1, 4),
                "true_positives": tp_anom,
                "false_positives": fp_anom,
                "true_negatives": tn_anom,
                "false_negatives": fn_anom,
            },
            "fault_classification": {
                "overall_accuracy": round(fault_acc, 4),
                "confusion_matrix": formatted_confusion,
            },
            "root_cause_ranking": {
                "eligible_incident_windows": eligible_ranking_count,
                "top1_correct": correct_ranking_count,
                "top1_accuracy": round(top1_rank_acc, 4),
                "candidate_distribution": ranking_candidate_distribution,
            },
            "policy_outcomes": policy_outcomes,
            "latency_ms": {
                "average": round(sum(latencies_ms) / len(latencies_ms) if latencies_ms else 0.0, 2),
                "max": round(max(latencies_ms) if latencies_ms else 0.0, 2),
                "min": round(min(latencies_ms) if latencies_ms else 0.0, 2),
            },
            "infrastructure_mutated": False,
        }
