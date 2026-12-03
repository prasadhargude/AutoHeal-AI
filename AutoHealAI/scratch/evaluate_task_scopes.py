import csv
import json
from collections import Counter
from pathlib import Path
import numpy as np

from recovery_controller.controller import RecoveryController
from recovery_controller.orchestrator import ModelOrchestrator
from recovery_controller.policy import RecoveryPolicyEngine
from recovery_controller.executor import DryRunActionExecutor
from recovery_controller.verification import RecoveryVerifier
from recovery_controller.audit import RecoveryAuditLogger

def main():
    repo_root = Path(__file__).resolve().parent.parent
    processed_dir = repo_root / "datasets" / "processed"
    sys_csv = processed_dir / "consolidated_system_windows_v1.4.0-ml-ready.csv"
    labels_csv = processed_dir / "consolidated_labels_v1.4.0-ml-ready.csv"
    splits_json = processed_dir / "episode_splits_v1.4.0-ml-ready.json"

    with open(splits_json, "r") as f:
        splits = json.load(f)

    task_a_eligible_eps = set()
    for part in ["train_experiments", "val_experiments", "test_experiments"]:
        task_a_eligible_eps.update(splits["task_a_anomaly_detection_splits"][part])

    task_b_eligible_eps = set()
    for part in ["train_experiments", "val_experiments", "test_experiments"]:
        task_b_eligible_eps.update(splits["task_b_fault_classification_splits"][part])

    task_c_eligible_eps = set()
    for part in ["train_experiments", "val_experiments", "test_experiments"]:
        task_c_eligible_eps.update(splits["task_c_candidate_ranking_splits"][part])

    print(f"Task A eligible episodes: {len(task_a_eligible_eps)}")
    print(f"Task B eligible episodes: {len(task_b_eligible_eps)}")
    print(f"Task C eligible episodes: {len(task_c_eligible_eps)}")

    # Load candidate labels to get exact ground truth root cause for Task C
    # Key: (experiment_id, window_index) -> service with is_root_cause == 1
    gt_candidate_rc = {}
    with open(labels_csv, "r") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("is_root_cause") == "1":
                exp = row["experiment_id"]
                win = int(row["window_index"])
                svc = row.get("service_name") or row.get("candidate")
                gt_candidate_rc[(exp, win)] = svc

    print(f"Total window labels with is_root_cause == 1: {len(gt_candidate_rc)}")
    task_c_labels_count = sum(1 for (exp, win), svc in gt_candidate_rc.items() if exp in task_c_eligible_eps)
    print(f"Task C incident windows (in 60 eps): {task_c_labels_count}")

    # Initialize controller
    controller = RecoveryController(
        repo_root=repo_root,
        dry_run=True,
    )

    # Replay all windows and record predictions
    records = []
    with open(sys_csv, "r") as f:
        reader = csv.DictReader(f)
        for row in reader:
            exp_id = row["experiment_id"]
            win_idx = int(row["window_index"])
            gt_is_anomaly = int(row.get("system_is_anomaly", 0)) == 1
            fault_type = row.get("fault_type", "NORMAL")
            gt_fault = fault_type if gt_is_anomaly else "NORMAL"
            gt_sys_rc = row.get("root_cause_service", "NONE")

            system_window = {
                "experiment_id": exp_id,
                "window_index": win_idx,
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

            candidate_telemetry = {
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

            report = controller.process_telemetry_window(
                system_window=system_window,
                candidate_telemetry=candidate_telemetry,
                observation_source="HISTORICAL_REPLAY",
            )

            records.append({
                "experiment_id": exp_id,
                "window_index": win_idx,
                "phase": row.get("phase"),
                "gt_is_anomaly": gt_is_anomaly,
                "gt_fault": gt_fault,
                "raw_fault_type": fault_type,
                "gt_sys_rc": gt_sys_rc,
                "gt_candidate_rc": gt_candidate_rc.get((exp_id, win_idx)),
                "pred_is_anomaly": report.is_anomaly,
                "pred_fault": report.predicted_fault,
                "pred_rc": report.root_cause_service,
                "policy_outcome": report.policy_outcome,
            })

    print(f"Total replayed records: {len(records)}")

    # Function to compute metrics for Task A
    def calc_task_a(subset):
        tp = sum(1 for r in subset if r["pred_is_anomaly"] and r["gt_is_anomaly"])
        fp = sum(1 for r in subset if r["pred_is_anomaly"] and not r["gt_is_anomaly"])
        tn = sum(1 for r in subset if not r["pred_is_anomaly"] and not r["gt_is_anomaly"])
        fn = sum(1 for r in subset if not r["pred_is_anomaly"] and r["gt_is_anomaly"])
        total = tp + fp + tn + fn
        acc = (tp + tn) / total if total > 0 else 0
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0
        f1 = (2 * prec * rec) / (prec + rec) if (prec + rec) > 0 else 0
        return {
            "total_windows": total,
            "tp": tp, "fp": fp, "tn": tn, "fn": fn,
            "accuracy": round(acc, 4),
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1_score": round(f1, 4),
        }

    # Task A evaluations
    task_a_eligible = [r for r in records if r["experiment_id"] in task_a_eligible_eps]
    task_a_worker_stress = [r for r in records if r["experiment_id"] not in task_a_eligible_eps]
    print("\n--- TASK A METRICS ---")
    print("Eligible Scope (100 episodes):", calc_task_a(task_a_eligible))
    print("Out-of-Scope Dedicated Worker Stress (40 episodes):", calc_task_a(task_a_worker_stress))
    print("All Scenarios (140 episodes):", calc_task_a(records))

    # Task B evaluations
    def calc_task_b(subset):
        cm = Counter()
        for r in subset:
            cm[(r["gt_fault"], r["pred_fault"])] += 1
        correct = sum(count for (gt, pred), count in cm.items() if gt == pred)
        total = len(subset)
        acc = correct / total if total > 0 else 0
        return {
            "total_windows": total,
            "accuracy": round(acc, 4),
            "confusion_matrix": {f"{gt} -> {pred}": count for (gt, pred), count in cm.items()},
        }

    task_b_eligible = [r for r in records if r["experiment_id"] in task_b_eligible_eps]
    task_b_unsupported = [r for r in records if r["experiment_id"] not in task_b_eligible_eps]
    print("\n--- TASK B METRICS ---")
    print("Eligible Scope (80 episodes):", calc_task_b(task_b_eligible))
    print("Unsupported Classes (60 episodes):", calc_task_b(task_b_unsupported))
    print("All Scenarios (140 episodes):", calc_task_b(records))

    # Task C evaluations
    # 1. On exact 273 incident windows defined in Task C dataset (gt_candidate_rc is not None and exp in task_c_eligible_eps)
    task_c_273 = [r for r in records if r["experiment_id"] in task_c_eligible_eps and r["gt_candidate_rc"] is not None]
    # 2. On 233 fault-active internal windows where system_is_anomaly == 1
    task_c_233 = [r for r in records if r["experiment_id"] in task_c_eligible_eps and r["gt_is_anomaly"] and r["gt_sys_rc"] in ["web-service", "ai-service", "postgres"]]
    # 3. On 293 windows as Phase 6.2 originally evaluated (including api-gateway)
    task_c_293 = [r for r in records if r["gt_is_anomaly"] and r["gt_sys_rc"] in ["web-service", "ai-service", "postgres", "api-gateway"]]

    def calc_task_c(subset, gt_field):
        correct = 0
        cand_dist = Counter()
        for r in subset:
            pred = r["pred_rc"] or "NONE"
            gt = r[gt_field]
            cand_dist[pred] += 1
            if pred == gt:
                correct += 1
        total = len(subset)
        acc = correct / total if total > 0 else 0
        return {
            "eligible_windows": total,
            "top1_correct": correct,
            "top1_accuracy": round(acc, 4),
            "candidate_distribution": dict(cand_dist),
        }

    print("\n--- TASK C METRICS ---")
    print("Approved Task C Scope (273 Incident Windows across 60 episodes):", calc_task_c(task_c_273, "gt_candidate_rc"))
    print("Internal Fault-Active Windows (233 windows across 60 episodes):", calc_task_c(task_c_233, "gt_sys_rc"))
    print("All-Scenario Ranking (293 windows as evaluated in Phase 6.2):", calc_task_c(task_c_293, "gt_sys_rc"))

if __name__ == "__main__":
    main()
