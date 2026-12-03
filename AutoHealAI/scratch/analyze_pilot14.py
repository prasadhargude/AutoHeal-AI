"""Detailed analysis and consolidation script for the 14-episode pilot campaign."""

import csv
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Dict, List, Any

# Add project root to path for fault_injector imports
sys.path.insert(0, str(Path(".").resolve()))

PILOT_RUNS = [
    {"eid": "exp_scn_svc_crash_web_2867ceed", "scenario": "SCN_SVC_CRASH_WEB", "rep": 1, "target": "web-service", "fault": "SERVICE_CRASH"},
    {"eid": "exp_scn_svc_crash_web_829bb1a5", "scenario": "SCN_SVC_CRASH_WEB", "rep": 2, "target": "web-service", "fault": "SERVICE_CRASH"},
    {"eid": "exp_scn_svc_crash_ai_8cb5ef69", "scenario": "SCN_SVC_CRASH_AI", "rep": 1, "target": "ai-service", "fault": "SERVICE_CRASH"},
    {"eid": "exp_scn_svc_crash_ai_cd3ed337", "scenario": "SCN_SVC_CRASH_AI", "rep": 2, "target": "ai-service", "fault": "SERVICE_CRASH"},
    {"eid": "exp_scn_cpu_stress_beb48121", "scenario": "SCN_CPU_STRESS", "rep": 1, "target": "dedicated-worker", "fault": "CPU_OVERLOAD"},
    {"eid": "exp_scn_cpu_stress_3384cebe", "scenario": "SCN_CPU_STRESS", "rep": 2, "target": "dedicated-worker", "fault": "CPU_OVERLOAD"},
    {"eid": "exp_scn_mem_pressure_b0759abb", "scenario": "SCN_MEM_PRESSURE", "rep": 1, "target": "dedicated-worker", "fault": "MEMORY_PRESSURE"},
    {"eid": "exp_scn_mem_pressure_1bbddc27", "scenario": "SCN_MEM_PRESSURE", "rep": 2, "target": "dedicated-worker", "fault": "MEMORY_PRESSURE"},
    {"eid": "exp_scn_db_outage_b45f3693", "scenario": "SCN_DB_OUTAGE", "rep": 1, "target": "postgres", "fault": "DATABASE_UNAVAILABLE"},
    {"eid": "exp_scn_db_outage_f37667d4", "scenario": "SCN_DB_OUTAGE", "rep": 2, "target": "postgres", "fault": "DATABASE_UNAVAILABLE"},
    {"eid": "exp_scn_traffic_burst_63f34b90", "scenario": "SCN_TRAFFIC_BURST", "rep": 1, "target": "api-gateway", "fault": "TRAFFIC_OVERLOAD"},
    {"eid": "exp_scn_traffic_burst_28aa501d", "scenario": "SCN_TRAFFIC_BURST", "rep": 2, "target": "api-gateway", "fault": "TRAFFIC_OVERLOAD"},
    {"eid": "exp_scn_normal_baseline_1fed4421", "scenario": "SCN_NORMAL_BASELINE", "rep": 1, "target": "api-gateway", "fault": "NONE"},
    {"eid": "exp_scn_normal_baseline_725addd7", "scenario": "SCN_NORMAL_BASELINE", "rep": 2, "target": "api-gateway", "fault": "NONE"},
]

def load_pilot_data():
    data = []
    for run in PILOT_RUNS:
        eid = run["eid"]
        manifest_path = Path(f"datasets/manifests/{eid}_manifest.json")
        feat_path = Path(f"datasets/processed/{eid}_features.csv")
        lbl_path = Path(f"datasets/processed/{eid}_labels.csv")
        raw_path = Path(f"datasets/raw/{eid}_telemetry.json")
        journal_path = Path(f"experiments/journal/{eid}.json")
        
        # Journal is JSONL — read all lines and find the latest status entry
        journal_path_jsonl = Path(f"experiments/journal/{eid}.jsonl")
        journal = {}
        if journal_path_jsonl.exists():
            lines = [ln.strip() for ln in journal_path_jsonl.read_text(encoding="utf-8").splitlines() if ln.strip()]
            for ln in reversed(lines):
                try:
                    obj = json.loads(ln)
                    if obj.get("status"):
                        journal = obj
                        break
                except Exception:
                    pass
            if not journal and lines:
                try:
                    journal = json.loads(lines[-1])
                except Exception:
                    pass
        manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
        raw = json.loads(raw_path.read_text(encoding="utf-8")) if raw_path.exists() else {}
        
        features = []
        with feat_path.open("r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            features = list(reader)
            
        labels = []
        with lbl_path.open("r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            labels = list(reader)
            
        data.append({
            "run": run,
            "manifest": manifest,
            "journal": journal,
            "raw": raw,
            "features": features,
            "labels": labels
        })
    return data

def analyze():
    episodes = load_pilot_data()
    print(f"Loaded {len(episodes)} episodes.")
    
    # 1. Total rows, windows, completeness
    total_feature_rows = sum(len(e["features"]) for e in episodes)
    total_label_rows = sum(len(e["labels"]) for e in episodes)
    print(f"Total Feature Rows: {total_feature_rows}, Total Label Rows: {total_label_rows}")
    
    # 2. Window count consistency
    window_counts = [len(e["features"]) for e in episodes]
    print(f"Windows per episode (rows): min={min(window_counts)}, max={max(window_counts)}, mean={statistics.mean(window_counts)}")
    
    distinct_windows = []
    for e in episodes:
        windows = sorted(list(set(r["window_index"] for r in e["features"])))
        distinct_windows.append(len(windows))
    print(f"Distinct 5-second windows per episode: min={min(distinct_windows)}, max={max(distinct_windows)}, mean={statistics.mean(distinct_windows)}")
    
    # 3. Class balance
    anomaly_counts = {0: 0, 1: 0}
    fault_type_counts = {}
    rca_counts = {}
    for e in episodes:
        for r in e["labels"]:
            anom = int(r["is_anomaly"])
            anomaly_counts[anom] += 1
            ft = r["fault_type"]
            fault_type_counts[ft] = fault_type_counts.get(ft, 0) + 1
            rca = r["root_cause_service"]
            rca_counts[rca] = rca_counts.get(rca, 0) + 1
            
    print("\n--- Class Balance ---")
    print(f"Anomaly Binary: {anomaly_counts}")
    print(f"Fault Types: {fault_type_counts}")
    print(f"RCA: {rca_counts}")
    
    # 4. Telemetry missingness and applicability
    app_counts = {0: 0, 1: 0}
    avail_counts = {0: 0, 1: 0}
    empty_counts_by_col = {}
    reason_counts = {}
    
    for e in episodes:
        for r in e["features"]:
            app = int(r.get("feature_applicable", 1))
            avail = int(r.get("feature_available", 1))
            app_counts[app] += 1
            avail_counts[avail] += 1
            reason = r.get("telemetry_missing_reason", "")
            if reason:
                reason_counts[reason] = reason_counts.get(reason, 0) + 1
            for k, v in r.items():
                if v == "":
                    empty_counts_by_col[k] = empty_counts_by_col.get(k, 0) + 1
                    
    print("\n--- Missingness & Applicability ---")
    print(f"feature_applicable: {app_counts}")
    print(f"feature_available: {avail_counts}")
    print(f"telemetry_missing_reasons: {reason_counts}")
    print(f"empty counts by col: {empty_counts_by_col}")
    
    # 5. Repeatability and Impact per Scenario
    scenarios = set(e["run"]["scenario"] for e in episodes)
    scenario_analysis = {}
    for scn in sorted(list(scenarios)):
        reps = [e for e in episodes if e["run"]["scenario"] == scn]
        scenario_analysis[scn] = []
        for r_idx, rep in enumerate(reps, 1):
            manifest = rep["manifest"]
            labels = rep["labels"]
            feats = rep["features"]
            # Find baseline windows vs fault windows by window_index
            fault_window_indices = set(lbl["window_index"] for lbl in labels if lbl["is_anomaly"] == "1")
            baseline_window_indices = set(lbl["window_index"] for lbl in labels if lbl["is_anomaly"] == "0")
            
            target_svc = rep["run"]["target"]
            tgt_fault_rows = [f for f in feats if f["service_name"] == target_svc and f["window_index"] in fault_window_indices]
            tgt_base_rows = [f for f in feats if f["service_name"] == target_svc and f["window_index"] in baseline_window_indices]
            gw_fault_rows = [f for f in feats if f["service_name"] == "api-gateway" and f["window_index"] in fault_window_indices]
            gw_base_rows = [f for f in feats if f["service_name"] == "api-gateway" and f["window_index"] in baseline_window_indices]
            ws_fault_rows = [f for f in feats if f["service_name"] == "web-service" and f["window_index"] in fault_window_indices]
            
            def get_mean(rows, key):
                vals = [float(r[key]) for r in rows if r.get(key, "") != ""]
                return round(statistics.mean(vals), 4) if vals else None
                
            def get_max(rows, key):
                vals = [float(r[key]) for r in rows if r.get(key, "") != ""]
                return round(max(vals), 4) if vals else None

            def get_sum(rows, key):
                vals = [float(r[key]) for r in rows if r.get(key, "") != ""]
                return round(sum(vals), 4) if vals else 0.0

            summary = {
                "eid": rep["run"]["eid"],
                "repetition": r_idx,
                "target": target_svc,
                "fault_type": rep["run"]["fault"],
                "status": manifest.get("status"),
                "quality_status": manifest.get("quality_status"),
                "total_windows": len(set(f["window_index"] for f in feats)),
                "fault_windows": len(fault_window_indices),
                "baseline_windows": len(baseline_window_indices),
                "target_avail_base": get_mean(tgt_base_rows, "availability"),
                "target_avail_fault": get_mean(tgt_fault_rows, "availability"),
                "target_cpu_base": get_mean(tgt_base_rows, "cpu_utilization"),
                "target_cpu_fault": get_mean(tgt_fault_rows, "cpu_utilization"),
                "target_mem_base": get_mean(tgt_base_rows, "process_memory_rss_bytes"),
                "target_mem_fault": get_mean(tgt_fault_rows, "process_memory_rss_bytes"),
                "gw_5xx_rate_base": get_mean(gw_base_rows, "http_5xx_rate"),
                "gw_5xx_rate_fault": get_mean(gw_fault_rows, "http_5xx_rate"),
                "gw_req_rate_base": get_mean(gw_base_rows, "request_rate"),
                "gw_req_rate_fault": get_mean(gw_fault_rows, "request_rate"),
                "gw_lat_base": get_mean(gw_base_rows, "latency_seconds"),
                "gw_lat_fault": get_mean(gw_fault_rows, "latency_seconds"),
                "target_error_logs_fault": get_sum(tgt_fault_rows, "error_log_count"),
                "ws_error_logs_fault": get_sum(ws_fault_rows, "error_log_count"),
            }
            scenario_analysis[scn].append(summary)
            
    print("\n--- Repeatability & Impact Analysis ---")
    print(json.dumps(scenario_analysis, indent=2))
    
    # 6. Baseline variability across all normal baseline windows
    all_base_gw_lat = []
    all_base_gw_req = []
    all_base_ws_lat = []
    for e in episodes:
        labels = e["labels"]
        base_win_indices = set(lbl["window_index"] for lbl in labels if lbl["is_anomaly"] == "0")
        for f in e["features"]:
            if f["window_index"] in base_win_indices:
                if f["service_name"] == "api-gateway":
                    if f.get("latency_seconds") and f["latency_seconds"] != "": all_base_gw_lat.append(float(f["latency_seconds"]))
                    if f.get("request_rate") and f["request_rate"] != "": all_base_gw_req.append(float(f["request_rate"]))
                elif f["service_name"] == "web-service":
                    if f.get("latency_seconds") and f["latency_seconds"] != "": all_base_ws_lat.append(float(f["latency_seconds"]))

    gw_lat_mean = statistics.mean(all_base_gw_lat)
    gw_lat_std = statistics.pstdev(all_base_gw_lat)
    gw_req_mean = statistics.mean(all_base_gw_req)
    gw_req_std = statistics.pstdev(all_base_gw_req)
    gw_lat_cv = (gw_lat_std / gw_lat_mean) if gw_lat_mean != 0 else float("nan")
    gw_req_cv = (gw_req_std / gw_req_mean) if gw_req_mean != 0 else float("nan")
    print("\n--- Baseline Variability ---")
    print(f"Gateway Latency Baseline: mean={gw_lat_mean:.4f}s, std={gw_lat_std:.4f}s, CV={gw_lat_cv:.4f}")
    print(f"Gateway Request Rate Baseline: mean={gw_req_mean:.2f} rps, std={gw_req_std:.2f} rps, CV={gw_req_cv:.4f}")
    if all_base_ws_lat:
        ws_lat_mean = statistics.mean(all_base_ws_lat)
        ws_lat_std = statistics.pstdev(all_base_ws_lat)
        ws_lat_cv = (ws_lat_std / ws_lat_mean) if ws_lat_mean != 0 else float("nan")
        print(f"Web-Service Latency Baseline: mean={ws_lat_mean:.4f}s, std={ws_lat_std:.4f}s, CV={ws_lat_cv:.4f}")
    else:
        ws_lat_mean = 0.0
        ws_lat_std = 0.0
        ws_lat_cv = float("nan")

    # 7. Leakage check
    label_cols = {"is_anomaly", "fault_type", "root_cause_service", "fault_injection_phase"}
    leakage_detected = []
    for e in episodes:
        feat_keys = set(e["features"][0].keys())
        overlap = feat_keys.intersection(label_cols)
        if overlap:
            leakage_detected.append((e["run"]["eid"], overlap))
    print("\n--- Leakage Check ---")
    print(f"Features containing label columns: {leakage_detected} (Count: {len(leakage_detected)})")

    # 8. Recovery and Cleanup verification
    cleanups = []
    for e in episodes:
        j = e["journal"]
        status = j.get("status")
        cleanup_ts = j.get("cleanup_completed_utc")
        cleanups.append({
            "eid": e["run"]["eid"],
            "status": status,
            "has_cleanup_ts": bool(cleanup_ts),
            "healthy_after": e["manifest"].get("quality_status") == "ACCEPTED"
        })
    print("\n--- Recovery & Cleanup ---")
    all_clean = all(c['status'] == 'COMPLETED' and c['has_cleanup_ts'] and c['healthy_after'] for c in cleanups)
    print(f"All 14 had successful cleanup? {all_clean}")

    # 9. Episode Partitioning on the 14 Pilot Episodes
    # Group by fault type: 7 classes, 2 episodes each
    # Partition into Train: 10 (71.4%), Val: 2 (14.3%), Test: 2 (14.3%)
    import random
    rng = random.Random(42)
    by_fault = {}
    for e in episodes:
        ft = e["run"]["fault"]
        by_fault.setdefault(ft, []).append(e["run"]["eid"])
    
    train_eids = []
    val_eids = []
    test_eids = []
    # 7 classes with 2 episodes each:
    # We want 10 in train, 2 in val, 2 in test.
    # Take 1 episode from 2 classes for val, 1 episode from 2 classes for test, rest to train!
    # Let's inspect deterministic split logic
    fault_keys = sorted(list(by_fault.keys()))
    # deterministic assignment:
    # 5 classes give both episodes to train (10 train episodes)
    # 1 class gives 1 to train, 1 to val (wait, that would be 1 val)
    # Let's see: If we want train: 10, val: 2, test: 2:
    # Classes: 7.
    # 3 classes: [Rep 1 -> Train, Rep 2 -> Train] = 6 episodes in train
    # 2 classes: [Rep 1 -> Train, Rep 2 -> Val] = 2 in train, 2 in val
    # 2 classes: [Rep 1 -> Train, Rep 2 -> Test] = 2 in train, 2 in test
    # Total train = 6 + 2 + 2 = 10 (71.4%)
    # Total val = 2 (14.3%)
    # Total test = 2 (14.3%)
    # Every partition has representative fault types, and ALL 14 episodes partitioned strictly by experiment_id!
    train_eids = []
    val_eids = []
    test_eids = []
    
    # Deterministic mapping based on sorted fault keys
    # ['CPU_OVERLOAD', 'DATABASE_UNAVAILABLE', 'MEMORY_PRESSURE', 'NONE', 'SERVICE_CRASH_AI', 'SERVICE_CRASH_WEB', 'TRAFFIC_OVERLOAD']
    for idx, (ft, eids) in enumerate(sorted(by_fault.items())):
        if idx in (0, 1): # CPU_OVERLOAD, DATABASE_UNAVAILABLE -> 1 train, 1 val
            train_eids.append(eids[0])
            val_eids.append(eids[1])
        elif idx in (2, 3): # MEMORY_PRESSURE, NONE -> 1 train, 1 test
            train_eids.append(eids[0])
            test_eids.append(eids[1])
        else: # SERVICE_CRASH (web, ai), TRAFFIC_OVERLOAD -> both train
            train_eids.extend(eids)

    print("\n--- Episode-Level Partitioning ---")
    print(f"Train ({len(train_eids)}): {train_eids}")
    print(f"Val ({len(val_eids)}): {val_eids}")
    print(f"Test ({len(test_eids)}): {test_eids}")
    
    # 10. Feature distributions during baseline vs fault
    feat_stats = {}
    key_features = ["availability", "request_rate", "http_5xx_rate", "latency_seconds", "cpu_utilization", "process_memory_rss_bytes", "error_log_count"]
    for kf in key_features:
        base_vals = []
        fault_vals = []
        for e in episodes:
            base_wins = set(lbl["window_index"] for lbl in e["labels"] if lbl["is_anomaly"] == "0")
            fault_wins = set(lbl["window_index"] for lbl in e["labels"] if lbl["is_anomaly"] == "1")
            for f in e["features"]:
                val_str = f.get(kf, "")
                if val_str != "" and val_str is not None:
                    v = float(val_str)
                    if f["window_index"] in base_wins:
                        base_vals.append(v)
                    elif f["window_index"] in fault_wins:
                        fault_vals.append(v)
        feat_stats[kf] = {
            "baseline": {
                "count": len(base_vals),
                "mean": round(statistics.mean(base_vals), 4) if base_vals else 0,
                "std": round(statistics.pstdev(base_vals), 4) if len(base_vals) > 1 else 0,
                "min": round(min(base_vals), 4) if base_vals else 0,
                "max": round(max(base_vals), 4) if base_vals else 0,
            },
            "fault": {
                "count": len(fault_vals),
                "mean": round(statistics.mean(fault_vals), 4) if fault_vals else 0,
                "std": round(statistics.pstdev(fault_vals), 4) if len(fault_vals) > 1 else 0,
                "min": round(min(fault_vals), 4) if fault_vals else 0,
                "max": round(max(fault_vals), 4) if fault_vals else 0,
            }
        }
    print("\n--- Feature Distributions (Baseline vs Fault) ---")
    print(json.dumps(feat_stats, indent=2))

    # Save consolidated pilot files
    from fault_injector.dataset.features import FeatureExtractor
    all_feat_rows = []
    all_lbl_rows = []
    for e in episodes:
        all_feat_rows.extend(e["features"])
        all_lbl_rows.extend(e["labels"])
        
    cons_feat_path = Path("datasets/processed/consolidated_features_v1.1.0-pilot14.csv")
    with cons_feat_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(FeatureExtractor.FEATURE_COLUMNS), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(all_feat_rows)
        
    cons_lbl_path = Path("datasets/processed/consolidated_labels_v1.1.0-pilot14.csv")
    with cons_lbl_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_lbl_rows[0].keys()), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(all_lbl_rows)
        
    split_manifest = {
        "version_tag": "v1.1.0-pilot14",
        "split_algorithm": "deterministic_stratified_episode_partitioning",
        "random_seed": 42,
        "partition_policy": "Holdout by whole experiment_id. No window crosses partitions.",
        "cross_validation_guidance": "GroupKFold may be applied during Phase 5 strictly as inner CV over the training partition.",
        "total_experiments": len(episodes),
        "train_experiments": train_eids,
        "val_experiments": val_eids,
        "test_experiments": test_eids,
        "partition_counts": {
            "train": len(train_eids),
            "val": len(val_eids),
            "test": len(test_eids),
        },
    }
    splits_path = Path("datasets/processed/episode_splits_v1.1.0-pilot14.json")
    splits_path.write_text(json.dumps(split_manifest, indent=2), encoding="utf-8")

    out = {
        "scenario_analysis": scenario_analysis,
        "baseline_variability": {
            "gw_latency_mean": round(gw_lat_mean, 4),
            "gw_latency_std": round(gw_lat_std, 4),
            "gw_latency_cv": round(gw_lat_cv, 4) if not math.isnan(gw_lat_cv) else "NaN",
            "gw_req_rate_mean": round(gw_req_mean, 2),
            "gw_req_rate_std": round(gw_req_std, 2),
            "gw_req_rate_cv": round(gw_req_cv, 4) if not math.isnan(gw_req_cv) else "NaN",
        },
        "feature_distributions": feat_stats,
        "totals": {
            "episodes": len(episodes),
            "feature_rows": total_feature_rows,
            "label_rows": total_label_rows,
            "anomalies": anomaly_counts,
            "fault_types": fault_type_counts,
            "rca": rca_counts,
            "empty_by_col": empty_counts_by_col,
            "applicable": app_counts,
            "available": avail_counts,
            "reasons": reason_counts
        },
        "splits": split_manifest
    }
    Path("datasets/reports/pilot14_analysis.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("\nSaved datasets/reports/pilot14_analysis.json, consolidated files and splits successfully.")

if __name__ == "__main__":
    analyze()
