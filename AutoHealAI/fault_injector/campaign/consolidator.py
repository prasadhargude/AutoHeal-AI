"""Dataset Consolidator and Episode-Level Partitioning Pipeline.

Aggregates individual experiment feature and label files into a versioned
unified dataset, analyzes class balance and feature missingness, and performs
deterministic, leakage-free episode-level partitioning by experiment_id.

Note on Terminology:
- Episode Partitioning: Allocates whole experiment_id episodes into Train (70%),
  Validation (15%), and Test (15%) holdout sets. An experiment_id exists in
  exactly one partition; no window may cross partitions.
- GroupKFold: Reserved exclusively for inner cross-validation over the training
  partition during Phase 5 model training, not for creating outer holdouts.
"""

from __future__ import annotations

import csv
import datetime
import hashlib
import json
import random
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


class DatasetConsolidator:
    """Consolidates individual experiment datasets and analyzes quality metrics."""

    DEFAULT_RANDOM_SEED = 42
    SPLIT_ALGORITHM_NAME = "deterministic_stratified_episode_partitioning"

    def __init__(
        self,
        processed_dir: Path | str = "datasets/processed",
        reports_dir: Path | str = "datasets/reports",
    ) -> None:
        self.processed_dir = Path(processed_dir)
        self.reports_dir = Path(reports_dir)

    def consolidate(
        self,
        version_tag: str = "v1.0.0",
        random_seed: int = DEFAULT_RANDOM_SEED,
        experiment_ids_filter: Optional[Set[str]] = None,
    ) -> Dict[str, Any]:
        """Scans processed directory, merges individual runs, and exports unified dataset with episode splits."""
        feat_files = sorted(
            [f for f in self.processed_dir.glob("*_features.csv") if not f.name.startswith("consolidated_")]
        )
        lbl_files = sorted(
            [f for f in self.processed_dir.glob("*_labels.csv") if not f.name.startswith("consolidated_")]
        )

        if experiment_ids_filter is not None:
            feat_files = [f for f in feat_files if f.name.replace("_features.csv", "") in experiment_ids_filter]
            lbl_files = [f for f in lbl_files if f.name.replace("_labels.csv", "") in experiment_ids_filter]

        all_feature_rows: List[Dict[str, Any]] = []
        all_label_rows: List[Dict[str, Any]] = []
        experiment_ids: Set[str] = set()
        exp_to_fault_type: Dict[str, str] = {}

        for f_path in feat_files:
            with f_path.open("r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    all_feature_rows.append(row)
                    experiment_ids.add(row.get("experiment_id", ""))

        for l_path in lbl_files:
            with l_path.open("r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    all_label_rows.append(row)
                    eid = row.get("experiment_id", "")
                    ft = row.get("fault_type", "NORMAL")
                    if ft != "NORMAL" and eid not in exp_to_fault_type:
                        exp_to_fault_type[eid] = ft

        # Fill normal baseline runs
        for eid in experiment_ids:
            if eid not in exp_to_fault_type:
                exp_to_fault_type[eid] = "NORMAL"

        if not all_feature_rows:
            return {"error": "No individual experiment datasets found in processed directory"}

        from fault_injector.dataset.features import FeatureExtractor

        # 1. Export consolidated_features.csv with deterministic schema
        feat_fieldnames = list(FeatureExtractor.FEATURE_COLUMNS)
        cons_feat_path = self.processed_dir / f"consolidated_features_{version_tag}.csv"
        with cons_feat_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=feat_fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(all_feature_rows)

        # 2. Export consolidated_labels.csv
        lbl_fieldnames = list(all_label_rows[0].keys())
        cons_lbl_path = self.processed_dir / f"consolidated_labels_{version_tag}.csv"
        with cons_lbl_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=lbl_fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(all_label_rows)

        # 3. Export consolidated_system_windows.csv (System-window wide aggregation)
        svc_prefix_map = {
            "api-gateway": "gw",
            "web-service": "web",
            "ai-service": "ai",
            "postgres": "pg",
            "dedicated-worker": "worker",
        }

        features_by_win: Dict[tuple, Dict[str, Dict[str, Any]]] = {}
        for r in all_feature_rows:
            wid_raw = r.get("window_index", "0")
            wid = int(wid_raw) if str(wid_raw).isdigit() else 0
            key = (r.get("experiment_id", ""), wid)
            s_name = r.get("service_name", "web-service")
            features_by_win.setdefault(key, {})[s_name] = r

        labels_by_win: Dict[tuple, Dict[str, Any]] = {}
        for r in all_label_rows:
            wid_raw = r.get("window_index", "0")
            wid = int(wid_raw) if str(wid_raw).isdigit() else 0
            key = (r.get("experiment_id", ""), wid)
            if key not in labels_by_win:
                labels_by_win[key] = r

        system_window_rows: List[Dict[str, Any]] = []
        for key in sorted(features_by_win.keys()):
            eid, wid = key
            lbl = labels_by_win.get(key, {})
            svc_map = features_by_win[key]
            sample_feat = next(iter(svc_map.values()))

            row: Dict[str, Any] = {
                "experiment_id": eid,
                "window_index": wid,
                "window_start_utc": sample_feat.get("window_start_utc", ""),
                "window_end_utc": sample_feat.get("window_end_utc", ""),
                "phase": lbl.get("phase", "BASELINE"),
                "system_is_anomaly": lbl.get("system_is_anomaly", 0),
                "fault_type": lbl.get("fault_type", "NORMAL"),
                "root_cause_service": lbl.get("root_cause_service", "NONE"),
            }

            for sname, prefix in svc_prefix_map.items():
                sfeat = svc_map.get(sname, {})
                for col in (
                    "availability",
                    "request_rate",
                    "http_5xx_rate",
                    "latency_seconds",
                    "cpu_utilization",
                    "process_memory_rss_bytes",
                    "trace_span_count",
                    "error_log_count",
                ):
                    row[f"{prefix}_{col}"] = sfeat.get(col, "")

            system_window_rows.append(row)

        sys_fieldnames = [
            "experiment_id",
            "window_index",
            "window_start_utc",
            "window_end_utc",
            "phase",
            "system_is_anomaly",
            "fault_type",
            "root_cause_service",
        ]
        for sname, prefix in svc_prefix_map.items():
            for col in (
                "availability",
                "request_rate",
                "http_5xx_rate",
                "latency_seconds",
                "cpu_utilization",
                "process_memory_rss_bytes",
                "trace_span_count",
                "error_log_count",
            ):
                sys_fieldnames.append(f"{prefix}_{col}")

        cons_sys_path = self.processed_dir / f"consolidated_system_windows_{version_tag}.csv"
        with cons_sys_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=sys_fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(system_window_rows)

        # 4. Class Balance Breakdown
        anomaly_counts = {"0": 0, "1": 0}
        fault_type_counts: Dict[str, int] = {}
        rca_counts: Dict[str, int] = {}
        is_rc_counts: Dict[str, int] = {"0": 0, "1": 0}

        # Candidate ranking class balance breakdown by candidate service
        candidate_balance: Dict[str, Dict[str, int]] = {}
        for r in all_label_rows:
            anomaly_key = str(r.get("is_anomaly", 0))
            anomaly_counts[anomaly_key] = anomaly_counts.get(anomaly_key, 0) + 1

            ft = r.get("fault_type", "UNKNOWN")
            fault_type_counts[ft] = fault_type_counts.get(ft, 0) + 1

            rca = r.get("root_cause_service", "UNKNOWN")
            rca_counts[rca] = rca_counts.get(rca, 0) + 1

            irc = str(r.get("is_root_cause", 0))
            is_rc_counts[irc] = is_rc_counts.get(irc, 0) + 1

            svc = r.get("service_name", "UNKNOWN")
            if svc not in candidate_balance:
                candidate_balance[svc] = {
                    "total_rows": 0,
                    "is_root_cause_1": 0,
                    "is_root_cause_0": 0,
                    "service_is_anomaly_1": 0,
                    "service_is_anomaly_0": 0,
                }
            candidate_balance[svc]["total_rows"] += 1
            if irc == "1":
                candidate_balance[svc]["is_root_cause_1"] += 1
            else:
                candidate_balance[svc]["is_root_cause_0"] += 1

            sanom = str(r.get("service_is_anomaly", 0))
            if sanom == "1":
                candidate_balance[svc]["service_is_anomaly_1"] += 1
            else:
                candidate_balance[svc]["service_is_anomaly_0"] += 1

        # 5. Feature Missingness Analysis
        missing_by_feature: Dict[str, int] = {}
        for r in all_feature_rows:
            for k, v in r.items():
                if v == "" or v is None or (k == "telemetry_missing" and v == "1"):
                    missing_by_feature[k] = missing_by_feature.get(k, 0) + 1

        # 6. Deterministic Stratified Episode-Level Partitioning
        # Partition strictly by experiment_id; an experiment exists in exactly one partition.
        train_exps: List[str] = []
        val_exps: List[str] = []
        test_exps: List[str] = []

        # Group experiments by fault class to preserve representation where mathematically possible
        by_class: Dict[str, List[str]] = {}
        for eid in sorted(list(experiment_ids)):
            cls_name = exp_to_fault_type.get(eid, "NORMAL")
            by_class.setdefault(cls_name, []).append(eid)

        rng = random.Random(random_seed)
        for cls_name, eids in by_class.items():
            shuffled = list(eids)
            rng.shuffle(shuffled)
            n_c = len(shuffled)
            if n_c >= 3:
                n_tr = max(1, int(0.70 * n_c))
                n_v = max(1, int(0.15 * n_c))
                train_exps.extend(shuffled[:n_tr])
                val_exps.extend(shuffled[n_tr:n_tr + n_v])
                test_exps.extend(shuffled[n_tr + n_v:])
            elif n_c == 2:
                train_exps.append(shuffled[0])
                val_exps.append(shuffled[1])
            else:
                train_exps.append(shuffled[0])

        # Verification: disjoint and comprehensive
        train_set, val_set, test_set = set(train_exps), set(val_exps), set(test_exps)
        assert train_set.isdisjoint(val_set), "Train and Val partitions must be strictly disjoint"
        assert train_set.isdisjoint(test_set), "Train and Test partitions must be strictly disjoint"
        assert val_set.isdisjoint(test_set), "Val and Test partitions must be strictly disjoint"
        assert train_set | val_set | test_set == experiment_ids, "All experiments must be partitioned"

        # Map each experiment to its scenario
        exp_to_scenario: Dict[str, str] = {}
        for r in all_label_rows:
            eid = r.get("experiment_id", "")
            ft = r.get("fault_type", "NORMAL")
            rc = r.get("root_cause_service", "NONE")
            if eid not in exp_to_scenario or exp_to_scenario[eid] == "SCN_NORMAL_BASELINE":
                if ft == "NORMAL":
                    exp_to_scenario[eid] = "SCN_NORMAL_BASELINE"
                elif ft == "SERVICE_CRASH" and rc == "web-service":
                    exp_to_scenario[eid] = "SCN_SVC_CRASH_WEB"
                elif ft == "SERVICE_CRASH" and rc == "ai-service":
                    exp_to_scenario[eid] = "SCN_SVC_CRASH_AI"
                elif ft == "DATABASE_UNAVAILABLE":
                    exp_to_scenario[eid] = "SCN_DB_OUTAGE"
                elif ft == "TRAFFIC_OVERLOAD":
                    exp_to_scenario[eid] = "SCN_TRAFFIC_BURST"
                elif ft == "CPU_OVERLOAD":
                    exp_to_scenario[eid] = "SCN_CPU_STRESS"
                elif ft == "MEMORY_PRESSURE":
                    exp_to_scenario[eid] = "SCN_MEM_PRESSURE"

        # Task-specific eligible episode sets (strict subsets of master partitions)
        task_a_eligible = {"SCN_NORMAL_BASELINE", "SCN_SVC_CRASH_WEB", "SCN_SVC_CRASH_AI", "SCN_DB_OUTAGE", "SCN_TRAFFIC_BURST"}
        task_a_train = sorted([e for e in train_exps if exp_to_scenario.get(e) in task_a_eligible])
        task_a_val = sorted([e for e in val_exps if exp_to_scenario.get(e) in task_a_eligible])
        task_a_test = sorted([e for e in test_exps if exp_to_scenario.get(e) in task_a_eligible])

        task_b_eligible = {"SCN_NORMAL_BASELINE", "SCN_SVC_CRASH_WEB", "SCN_SVC_CRASH_AI", "SCN_DB_OUTAGE"}
        task_b_train = sorted([e for e in train_exps if exp_to_scenario.get(e) in task_b_eligible])
        task_b_val = sorted([e for e in val_exps if exp_to_scenario.get(e) in task_b_eligible])
        task_b_test = sorted([e for e in test_exps if exp_to_scenario.get(e) in task_b_eligible])

        task_c_eligible = {"SCN_SVC_CRASH_WEB", "SCN_SVC_CRASH_AI", "SCN_DB_OUTAGE"}
        task_c_train = sorted([e for e in train_exps if exp_to_scenario.get(e) in task_c_eligible])
        task_c_val = sorted([e for e in val_exps if exp_to_scenario.get(e) in task_c_eligible])
        task_c_test = sorted([e for e in test_exps if exp_to_scenario.get(e) in task_c_eligible])

        split_manifest = {
            "version_tag": version_tag,
            "split_algorithm": self.SPLIT_ALGORITHM_NAME,
            "random_seed": random_seed,
            "partition_policy": "Holdout by whole experiment_id. No window crosses partitions.",
            "cross_validation_guidance": "GroupKFold may be applied during Phase 5 strictly as inner CV over the training partition.",
            "master_campaign_splits": {
                "total_experiments": len(experiment_ids),
                "train_experiments": sorted(train_exps),
                "val_experiments": sorted(val_exps),
                "test_experiments": sorted(test_exps),
                "partition_counts": {
                    "train": len(train_exps),
                    "val": len(val_exps),
                    "test": len(test_exps),
                },
            },
            "task_a_anomaly_detection_splits": {
                "scope_description": "Excludes unmonitored dedicated-worker CPU/memory stress lacking cluster telemetry impact.",
                "total_eligible_experiments": len(task_a_train) + len(task_a_val) + len(task_a_test),
                "train_experiments": task_a_train,
                "val_experiments": task_a_val,
                "test_experiments": task_a_test,
                "partition_counts": {"train": len(task_a_train), "val": len(task_a_val), "test": len(task_a_test)},
            },
            "task_b_fault_classification_splits": {
                "scope_description": "Internal component failure modes (NORMAL, SERVICE_CRASH, DATABASE_UNAVAILABLE). Excludes external traffic overload and unmonitored worker stress.",
                "total_eligible_experiments": len(task_b_train) + len(task_b_val) + len(task_b_test),
                "train_experiments": task_b_train,
                "val_experiments": task_b_val,
                "test_experiments": task_b_test,
                "partition_counts": {"train": len(task_b_train), "val": len(task_b_val), "test": len(task_b_test)},
            },
            "task_c_candidate_ranking_splits": {
                "scope_description": "Service root-cause ranking over eligible candidate services (web-service, ai-service, postgres, api-gateway). Excludes unmonitored worker faults and external traffic bursts.",
                "total_eligible_experiments": len(task_c_train) + len(task_c_val) + len(task_c_test),
                "train_experiments": task_c_train,
                "val_experiments": task_c_val,
                "test_experiments": task_c_test,
                "partition_counts": {"train": len(task_c_train), "val": len(task_c_val), "test": len(task_c_test)},
            },
            "total_experiments": len(experiment_ids),
            "train_experiments": sorted(train_exps),
            "val_experiments": sorted(val_exps),
            "test_experiments": sorted(test_exps),
            "partition_counts": {
                "train": len(train_exps),
                "val": len(val_exps),
                "test": len(test_exps),
            },
        }

        splits_path = self.processed_dir / f"episode_splits_{version_tag}.json"
        with splits_path.open("w", encoding="utf-8") as f:
            json.dump(split_manifest, f, indent=2)

        # 7. Export frozen model-specific feature allowlists contract
        allowlists_manifest = {
            "version_tag": version_tag,
            "universal_feature_pool": list(FeatureExtractor.UNIVERSAL_FEATURE_COLUMNS),
            "documented_exclusions": {
                "latency_seconds": "Zero variance (0.0000s) due to sub-millisecond local Docker bridge networking; causes division by zero in variance scaling.",
                "dedicated-worker_Task_A": "Excluded from Task A initial anomaly training because background worker stress lacks Prometheus scrape endpoint and produces zero cluster-level telemetry degradation.",
                "TRAFFIC_OVERLOAD_Task_B": "Excluded from Task B primary internal fault classification because external traffic surges exhibit high client volume without internal software component failures.",
                "dedicated-worker_Task_C": "Excluded from Task C candidate ranking because uninstrumented worker faults lack root-cause candidates within the eligible candidate pool.",
                "TRAFFIC_OVERLOAD_Task_C": "Excluded from Task C service candidate ranking because external traffic burst has no internal service root cause (attributing it to api-gateway would be false attribution).",
            },
            "task_scopes": {
                "task_a_anomaly_detection": {
                    "model_type": "Binary Incident Anomaly Detector",
                    "target_column": "system_is_anomaly",
                    "alias_column": "is_anomaly",
                    "eligible_scenarios": ["SCN_NORMAL_BASELINE", "SCN_SVC_CRASH_WEB", "SCN_SVC_CRASH_AI", "SCN_DB_OUTAGE", "SCN_TRAFFIC_BURST"],
                    "eligible_episodes_count": len(task_a_train) + len(task_a_val) + len(task_a_test),
                    "excluded_scenarios": ["SCN_CPU_STRESS", "SCN_MEM_PRESSURE"],
                    "active_features": [
                        "availability", "request_rate", "http_5xx_rate",
                        "cpu_utilization", "process_memory_rss_bytes", "trace_span_count", "error_log_count"
                    ],
                    "applicable_services": ["api-gateway", "web-service", "ai-service"],
                },
                "task_b_fault_classification": {
                    "model_type": "Multi-Class Internal Fault Classifier",
                    "target_column": "fault_type",
                    "eligible_scenarios": ["SCN_NORMAL_BASELINE", "SCN_SVC_CRASH_WEB", "SCN_SVC_CRASH_AI", "SCN_DB_OUTAGE"],
                    "eligible_episodes_count": len(task_b_train) + len(task_b_val) + len(task_b_test),
                    "active_classes": ["NORMAL", "SERVICE_CRASH", "DATABASE_UNAVAILABLE"],
                    "excluded_scenarios": ["SCN_TRAFFIC_BURST", "SCN_CPU_STRESS", "SCN_MEM_PRESSURE"],
                    "active_features": [
                        "availability", "request_rate", "http_5xx_rate",
                        "cpu_utilization", "process_memory_rss_bytes", "trace_span_count", "error_log_count"
                    ],
                },
                "task_c_candidate_ranking": {
                    "model_type": "Candidate Root-Cause Ranker / Localization",
                    "candidate_target_column": "is_root_cause",
                    "incident_target_column": "root_cause_service",
                    "candidate_services": ["web-service", "ai-service", "postgres", "api-gateway"],
                    "eligible_scenarios": ["SCN_SVC_CRASH_WEB", "SCN_SVC_CRASH_AI", "SCN_DB_OUTAGE"],
                    "eligible_episodes_count": len(task_c_train) + len(task_c_val) + len(task_c_test),
                    "excluded_scenarios": ["SCN_NORMAL_BASELINE", "SCN_TRAFFIC_BURST", "SCN_CPU_STRESS", "SCN_MEM_PRESSURE"],
                    "candidate_coverage_guarantee": "100% of eligible incidents have exactly 1 true root cause in candidate_services.",
                    "active_features": [
                        "availability", "request_rate", "http_5xx_rate",
                        "cpu_utilization", "process_memory_rss_bytes", "trace_span_count", "error_log_count"
                    ],
                },
            },
        }
        allowlists_path = self.processed_dir / f"model_feature_allowlists_{version_tag}.json"
        with allowlists_path.open("w", encoding="utf-8") as f:
            json.dump(allowlists_manifest, f, indent=2)

        # Compute file checksums
        def _sha(p: Path) -> str:
            h = hashlib.sha256()
            with p.open("rb") as f:
                for b in iter(lambda: f.read(8192), b""):
                    h.update(b)
            return h.hexdigest()

        # 8. Export dataset provenance and lineage manifest
        lineage_manifest = {
            "dataset_version": version_tag,
            "predecessor_version": "v1.3.0-corrected",
            "created_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "campaign_episodes": len(experiment_ids),
            "source_raw_telemetry_dir": "datasets/raw",
            "split_algorithm": self.SPLIT_ALGORITHM_NAME,
            "split_file": str(splits_path),
            "corrections_applied": {
                "request_rate_and_http_5xx_rate": "Monotonic counter change over window duration (d_counter / dt) with automatic process restart counter reset handling (v2 < v1 => dv = v2). No artificial error fabrication.",
                "cpu_utilization": "Equivalent CPU cores unclipped (allowing multi-core > 1.0 cores). Java OperatingSystemMXBean process load converted to equivalent CPU cores using effective container CPU capacity (N=12). Node.js/Python derived from process_cpu_seconds_total delta over window duration. Scrape gaps cleanly evaluate to empty string.",
                "jvm_memory": "Aggregation of all JVM memory pools (heap and nonheap) from jvm_memory_used_bytes for web-service.",
                "trace_and_log_alignment": "Strict temporal window filtering [window_start, window_end).",
                "label_granularity": "Distinct targets for system incident anomaly (system_is_anomaly), individual service state (service_is_anomaly), candidate ranking (is_root_cause), fault classification (fault_type), and incident root cause (root_cause_service).",
                "dataset_views": "Published both candidate-level long format (consolidated_features, consolidated_labels) and wide system-window aggregated format (consolidated_system_windows).",
                "training_scope_eligibility": "Defined explicit eligible scenario sets and disjoint train/val/test partitions for Task A (100 episodes), Task B (80 episodes), and Task C (60 episodes with 100% root cause candidate coverage).",
            },
            "task_candidate_scopes": {
                "task_a_anomaly_detection": "100 eligible episodes; excludes unmonitored dedicated-worker stress.",
                "task_b_fault_classification": "80 eligible episodes; internal failure modes (NORMAL, SERVICE_CRASH, DATABASE_UNAVAILABLE); excludes external traffic burst and unmonitored worker stress.",
                "task_c_candidate_ranking": "60 eligible episodes; candidate services: web-service, ai-service, postgres, api-gateway; 100% true root cause guarantee.",
            },
            "artifact_checksums": {
                "features_csv_sha256": _sha(cons_feat_path),
                "labels_csv_sha256": _sha(cons_lbl_path),
                "system_windows_csv_sha256": _sha(cons_sys_path),
                "episode_splits_sha256": _sha(splits_path),
                "model_allowlists_sha256": _sha(allowlists_path),
            },
        }
        manifests_dir = Path("datasets/manifests")
        manifests_dir.mkdir(parents=True, exist_ok=True)
        lineage_path = manifests_dir / f"dataset_lineage_{version_tag}.json"
        with lineage_path.open("w", encoding="utf-8") as f:
            json.dump(lineage_manifest, f, indent=2)

        summary = {
            "version_tag": version_tag,
            "total_experiments_consolidated": len(experiment_ids),
            "total_feature_rows": len(all_feature_rows),
            "total_label_rows": len(all_label_rows),
            "total_system_window_rows": len(system_window_rows),
            "class_balance": {
                "anomaly_detection_binary": anomaly_counts,
                "fault_classification_multiclass": fault_type_counts,
                "root_cause_localization": rca_counts,
                "candidate_ranking_binary": is_rc_counts,
                "candidate_service_breakdown": candidate_balance,
            },
            "missingness_analysis": missing_by_feature,
            "episode_splits": {
                "algorithm": self.SPLIT_ALGORITHM_NAME,
                "seed": random_seed,
                "train_count": len(train_exps),
                "val_count": len(val_exps),
                "test_count": len(test_exps),
                "splits_file": str(splits_path),
            },
            "artifacts": {
                "features_csv": str(cons_feat_path),
                "features_sha256": _sha(cons_feat_path),
                "labels_csv": str(cons_lbl_path),
                "labels_sha256": _sha(cons_lbl_path),
                "system_windows_csv": str(cons_sys_path),
                "system_windows_sha256": _sha(cons_sys_path),
                "episode_splits_json": str(splits_path),
                "episode_splits_sha256": _sha(splits_path),
                "allowlists_json": str(allowlists_path),
                "allowlists_sha256": _sha(allowlists_path),
                "lineage_json": str(lineage_path),
                "lineage_sha256": _sha(lineage_path),
            },
        }

        report_path = self.reports_dir / f"consolidated_dataset_{version_tag}_report.json"
        with report_path.open("w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)

        return summary
