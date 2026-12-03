"""Full Campaign Analysis and Statistical Evaluation Script for Phase 4.5.

Processes all episodes from the 140-episode controlled campaign (7 scenarios x 20 reps),
evaluates repeatability, observable impact, telemetry completeness, missingness,
class balance, baseline variability, episode-level partitioning, and leakage,
with specialized monitors for:
  1. Weak TRAFFIC_BURST signal
  2. Zero latency measurements
  3. Lack of direct observability for dedicated-worker
"""

import csv
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Dict, List, Any, Optional

# Add project root to path for fault_injector imports
sys.path.insert(0, str(Path(".").resolve()))


def load_campaign_data(processed_dir: str = "datasets/processed", manifests_dir: str = "datasets/manifests", report_file: str = "datasets/reports/campaign_latest_report.json") -> List[Dict[str, Any]]:
    """Loads all completed experiments from processed CSV files and manifests."""
    p_dir = Path(processed_dir)
    m_dir = Path(manifests_dir)
    r_path = Path(report_file)

    target_eids = None
    if r_path.exists():
        try:
            with r_path.open("r", encoding="utf-8") as f:
                rep_data = json.load(f)
                target_eids = set(r["experiment_id"] for r in rep_data.get("runs", []))
        except Exception:
            pass

    feat_files = sorted([f for f in p_dir.glob("*_features.csv") if not f.name.startswith("consolidated_")])
    episodes = []

    for f_path in feat_files:
        eid = f_path.name.replace("_features.csv", "")
        if target_eids is not None and eid not in target_eids:
            continue
        lbl_path = p_dir / f"{eid}_labels.csv"
        m_path = m_dir / f"{eid}_manifest.json"

        if not lbl_path.exists():
            continue

        with f_path.open("r", encoding="utf-8") as f:
            feat_rows = list(csv.DictReader(f))

        with lbl_path.open("r", encoding="utf-8") as f:
            lbl_rows = list(csv.DictReader(f))

        manifest = {}
        if m_path.exists():
            with m_path.open("r", encoding="utf-8") as f:
                manifest = json.load(f)

        scenario_id = manifest.get("scenario_id", "UNKNOWN")
        fault_type = manifest.get("fault_type", "UNKNOWN")
        target_service = manifest.get("target_service", "UNKNOWN")
        status = manifest.get("status", "UNKNOWN")
        quality_status = manifest.get("quality_status", "UNKNOWN")
        injection_succeeded = manifest.get("injection_succeeded", False)
        cleanup_succeeded = manifest.get("cleanup_succeeded", False)
        impact_observed = manifest.get("impact_observed", False)

        episodes.append({
            "experiment_id": eid,
            "scenario_id": scenario_id,
            "fault_type": fault_type,
            "target_service": target_service,
            "status": status,
            "quality_status": quality_status,
            "injection_succeeded": injection_succeeded,
            "cleanup_succeeded": cleanup_succeeded,
            "impact_observed": impact_observed,
            "features": feat_rows,
            "labels": lbl_rows,
            "manifest": manifest,
        })

    return episodes


def analyze_campaign(episodes: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Computes comprehensive Phase 4.5 dataset completion statistics."""
    total_episodes = len(episodes)
    if total_episodes == 0:
        return {"error": "No episodes found"}

    completed = [e for e in episodes if e["status"] == "COMPLETED"]
    accepted = [e for e in episodes if e["quality_status"] in ("ACCEPTED", "ACCEPTED_WITH_WARNINGS")]
    rejected = [e for e in episodes if e["quality_status"] == "REJECTED"]
    cleanup_fails = [e for e in episodes if not e["cleanup_succeeded"]]

    # 1. Repeatability and Window Statistics by Scenario
    by_scenario: Dict[str, List[Dict[str, Any]]] = {}
    for e in episodes:
        by_scenario.setdefault(e["scenario_id"], []).append(e)

    repeatability = {}
    for scn, scn_eps in by_scenario.items():
        total_runs = len(scn_eps)
        accepted_runs = sum(1 for e in scn_eps if e["quality_status"] in ("ACCEPTED", "ACCEPTED_WITH_WARNINGS"))
        window_counts = [len(set(r["window_index"] for r in e["features"])) for e in scn_eps]
        fault_window_counts = [sum(1 for r in e["labels"] if r.get("phase") == "FAULT_ACTIVE" and r.get("service_name") == "api-gateway") for e in scn_eps]
        baseline_window_counts = [sum(1 for r in e["labels"] if r.get("phase") in ("BASELINE", "PRE_FAULT") and r.get("service_name") == "api-gateway") for e in scn_eps]

        repeatability[scn] = {
            "total_runs": total_runs,
            "accepted_runs": accepted_runs,
            "acceptance_rate": round(accepted_runs / total_runs, 4) if total_runs > 0 else 0.0,
            "mean_total_windows": round(statistics.mean(window_counts), 2) if window_counts else 0.0,
            "min_total_windows": min(window_counts) if window_counts else 0,
            "max_total_windows": max(window_counts) if window_counts else 0,
            "mean_fault_windows": round(statistics.mean(fault_window_counts), 2) if fault_window_counts else 0.0,
            "mean_baseline_windows": round(statistics.mean(baseline_window_counts), 2) if baseline_window_counts else 0.0,
            "impact_observed_rate": round(sum(1 for e in scn_eps if e["impact_observed"]) / total_runs, 4) if total_runs > 0 else 0.0,
        }

    # 2. Total Feature and Label Rows
    total_feature_rows = sum(len(e["features"]) for e in episodes)
    total_label_rows = sum(len(e["labels"]) for e in episodes)

    # 3. Class Balance Analysis
    anomaly_counts = {"0": 0, "1": 0}
    fault_type_counts: Dict[str, int] = {}
    rca_counts: Dict[str, int] = {}

    for e in episodes:
        for lbl in e["labels"]:
            anom = str(lbl.get("is_anomaly", 0))
            anomaly_counts[anom] = anomaly_counts.get(anom, 0) + 1

            ft = lbl.get("fault_type", "UNKNOWN")
            fault_type_counts[ft] = fault_type_counts.get(ft, 0) + 1

            rca = lbl.get("root_cause_service", "UNKNOWN")
            rca_counts[rca] = rca_counts.get(rca, 0) + 1

    # 4. Telemetry Completeness & Missingness
    total_applicable = 0
    total_available = 0
    missing_by_feature: Dict[str, int] = {}

    for e in episodes:
        for r in e["features"]:
            app = int(r.get("feature_applicable", 1) or 1)
            avail = int(r.get("feature_available", 1) or 1)
            total_applicable += app
            if app == 1 and avail == 1:
                total_available += 1

            for col in ("availability", "request_rate", "http_5xx_rate", "latency_seconds", "cpu_utilization", "process_memory_rss_bytes", "trace_span_count", "error_log_count"):
                val = r.get(col, "")
                if val == "" or val is None:
                    missing_by_feature[col] = missing_by_feature.get(col, 0) + 1

    # 5. Baseline vs Fault Feature Distributions
    distribution_stats = {}
    for col in ("availability", "request_rate", "http_5xx_rate", "latency_seconds", "cpu_utilization", "process_memory_rss_bytes", "error_log_count"):
        base_vals = []
        fault_vals = []
        for e in episodes:
            lbl_map = {(r["window_index"], r["service_name"]): r for r in e["labels"]}
            for f in e["features"]:
                val_str = f.get(col, "")
                if val_str == "" or val_str is None:
                    continue
                try:
                    val = float(val_str)
                except ValueError:
                    continue
                w_idx = f["window_index"]
                s_name = f["service_name"]
                lbl = lbl_map.get((w_idx, s_name), {})
                phase = lbl.get("phase", "")
                if phase in ("BASELINE", "PRE_FAULT") or lbl.get("is_anomaly") == "0":
                    base_vals.append(val)
                elif phase == "FAULT_ACTIVE" or lbl.get("is_anomaly") == "1":
                    fault_vals.append(val)

        distribution_stats[col] = {
            "baseline_mean": round(statistics.mean(base_vals), 4) if base_vals else 0.0,
            "baseline_std": round(statistics.pstdev(base_vals), 4) if len(base_vals) > 1 else 0.0,
            "fault_mean": round(statistics.mean(fault_vals), 4) if fault_vals else 0.0,
            "fault_std": round(statistics.pstdev(fault_vals), 4) if len(fault_vals) > 1 else 0.0,
            "count_baseline": len(base_vals),
            "count_fault": len(fault_vals),
        }

    # 6. Monitor 1: Weak TRAFFIC_BURST Signal
    tb_episodes = by_scenario.get("SCN_TRAFFIC_BURST", [])
    tb_stats = {"total_episodes": len(tb_episodes)}
    if tb_episodes:
        tb_req_base = []
        tb_req_fault = []
        tb_cpu_base = []
        tb_cpu_fault = []
        tb_5xx_base = []
        tb_5xx_fault = []
        for e in tb_episodes:
            lbl_map = {(r["window_index"], r["service_name"]): r for r in e["labels"]}
            for f in e["features"]:
                if f["service_name"] == "api-gateway":
                    lbl = lbl_map.get((f["window_index"], f["service_name"]), {})
                    phase = lbl.get("phase", "")
                    try:
                        req = float(f.get("request_rate", 0.0) or 0.0)
                        cpu = float(f.get("cpu_utilization", 0.0) or 0.0)
                        e5xx = float(f.get("http_5xx_rate", 0.0) or 0.0)
                    except ValueError:
                        continue
                    if phase in ("BASELINE", "PRE_FAULT"):
                        tb_req_base.append(req)
                        tb_cpu_base.append(cpu)
                        tb_5xx_base.append(e5xx)
                    elif phase == "FAULT_ACTIVE":
                        tb_req_fault.append(req)
                        tb_cpu_fault.append(cpu)
                        tb_5xx_fault.append(e5xx)

        req_b_m = statistics.mean(tb_req_base) if tb_req_base else 0.0
        req_f_m = statistics.mean(tb_req_fault) if tb_req_fault else 0.0
        cpu_b_m = statistics.mean(tb_cpu_base) if tb_cpu_base else 0.0
        cpu_f_m = statistics.mean(tb_cpu_fault) if tb_cpu_fault else 0.0
        tb_stats.update({
            "request_rate_baseline_mean": round(req_b_m, 2),
            "request_rate_fault_mean": round(req_f_m, 2),
            "request_rate_pct_change": round(((req_f_m - req_b_m) / req_b_m * 100), 2) if req_b_m > 0 else 0.0,
            "cpu_baseline_mean": round(cpu_b_m, 2),
            "cpu_fault_mean": round(cpu_f_m, 2),
            "cpu_pct_change": round(((cpu_f_m - cpu_b_m) / cpu_b_m * 100), 2) if cpu_b_m > 0 else 0.0,
            "http_5xx_baseline_mean": round(statistics.mean(tb_5xx_base), 2) if tb_5xx_base else 0.0,
            "http_5xx_fault_mean": round(statistics.mean(tb_5xx_fault), 2) if tb_5xx_fault else 0.0,
        })

    # 7. Monitor 2: Zero Latency Measurements
    all_latencies = []
    zero_latencies = 0
    for e in episodes:
        for f in e["features"]:
            val_str = f.get("latency_seconds", "")
            if val_str != "" and val_str is not None:
                try:
                    val = float(val_str)
                    all_latencies.append(val)
                    if val == 0.0:
                        zero_latencies += 1
                except ValueError:
                    pass

    lat_stats = {
        "total_latency_measurements": len(all_latencies),
        "zero_count": zero_latencies,
        "zero_percentage": round((zero_latencies / len(all_latencies) * 100), 2) if all_latencies else 0.0,
        "max_latency": max(all_latencies) if all_latencies else 0.0,
        "mean_latency": round(statistics.mean(all_latencies), 6) if all_latencies else 0.0,
    }

    # 8. Monitor 3: Dedicated-Worker Direct Observability Gap
    worker_episodes = by_scenario.get("SCN_CPU_STRESS", []) + by_scenario.get("SCN_MEM_PRESSURE", [])
    worker_rows = []
    worker_applicable_ones = 0
    worker_error_logs = 0
    for e in worker_episodes:
        for f in e["features"]:
            if f["service_name"] == "dedicated-worker":
                worker_rows.append(f)
                if f.get("feature_applicable") == "1":
                    worker_applicable_ones += 1
                try:
                    worker_error_logs += int(f.get("error_log_count", 0) or 0)
                except ValueError:
                    pass

    worker_stats = {
        "total_worker_feature_rows": len(worker_rows),
        "feature_applicable_count": worker_applicable_ones,
        "feature_applicable_zero_count": len(worker_rows) - worker_applicable_ones,
        "total_worker_error_logs": worker_error_logs,
        "direct_metric_availability": 0.0,
    }

    # 9. Leakage Check
    leakage_violations = 0
    forbidden_cols = {"is_anomaly", "fault_type", "root_cause_service", "fault_injection_phase"}
    for e in episodes:
        if e["features"]:
            feat_keys = set(e["features"][0].keys())
            overlap = feat_keys & forbidden_cols
            if overlap:
                leakage_violations += 1

    return {
        "total_episodes": total_episodes,
        "completed": len(completed),
        "accepted": len(accepted),
        "rejected": len(rejected),
        "cleanup_failures": len(cleanup_fails),
        "total_feature_rows": total_feature_rows,
        "total_label_rows": total_label_rows,
        "telemetry_completeness": {
            "total_applicable_cells": total_applicable,
            "total_available_cells": total_available,
            "completeness_pct": round(total_available / total_applicable * 100, 2) if total_applicable > 0 else 100.0,
        },
        "repeatability_by_scenario": repeatability,
        "class_balance": {
            "anomaly_binary": anomaly_counts,
            "fault_type_multiclass": fault_type_counts,
            "root_cause_localization": rca_counts,
        },
        "missingness_by_feature": missing_by_feature,
        "distribution_stats": distribution_stats,
        "monitor_traffic_burst": tb_stats,
        "monitor_latency": lat_stats,
        "monitor_dedicated_worker": worker_stats,
        "leakage_violations": leakage_violations,
    }


def main():
    print("Loading full campaign dataset...")
    episodes = load_campaign_data()
    print(f"Loaded {len(episodes)} episodes.")
    if not episodes:
        print("No episodes found. Campaign may still be running.")
        return

    summary = analyze_campaign(episodes)
    out_path = Path("datasets/reports/full_campaign_analysis.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(f"Analysis saved to {out_path}")

    # Consolidate accepted episodes into unified v1.2.0-full dataset
    from fault_injector.campaign.consolidator import DatasetConsolidator
    accepted_eids = set(e["experiment_id"] for e in episodes if e["quality_status"] in ("ACCEPTED", "ACCEPTED_WITH_WARNINGS"))
    print(f"Consolidating {len(accepted_eids)} accepted episodes into v1.2.0-full...")
    consolidator = DatasetConsolidator()
    cons_res = consolidator.consolidate(version_tag="v1.2.0-full", experiment_ids_filter=accepted_eids)
    print(f"Consolidation complete: {cons_res.get('total_experiments_consolidated')} experiments, {cons_res.get('total_feature_rows')} features, {cons_res.get('total_label_rows')} labels.")
    print(f"Episode splits: Train={cons_res['episode_splits']['train_count']}, Val={cons_res['episode_splits']['val_count']}, Test={cons_res['episode_splits']['test_count']}")


if __name__ == "__main__":
    main()
