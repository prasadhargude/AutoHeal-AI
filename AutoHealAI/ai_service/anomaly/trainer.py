"""Reproducible Training, Validation, and Evaluation Script for Task A Anomaly Detection.

Usage:
    python -m ai_service.anomaly.trainer
"""

import csv
import datetime
import hashlib
import json
from pathlib import Path
import platform
import time
from typing import Any, Dict, List, Optional, Tuple
import joblib
import numpy as np
import scipy
import sklearn
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    precision_recall_fscore_support,
    roc_auc_score,
)

from ai_service.anomaly.pipeline import (
    FEATURE_COLUMNS,
    IsolationForestAnomalyDetector,
)
from ai_service.anomaly.rules import RuleBasedAnomalyDetector


def verify_dataset_integrity(repo_root: Path) -> Dict[str, str]:
    """Verify SHA-256 hashes of all v1.4.0-ml-ready dataset artifacts against lineage manifest."""
    lineage_path = repo_root / "datasets" / "manifests" / "dataset_lineage_v1.4.0-ml-ready.json"
    if not lineage_path.exists():
        raise FileNotFoundError(f"Dataset lineage manifest not found: {lineage_path}")

    with open(lineage_path, "r", encoding="utf-8") as f:
        lineage = json.load(f)

    expected = lineage["artifact_checksums"]
    file_map = {
        "features_csv_sha256": repo_root / "datasets" / "processed" / "consolidated_features_v1.4.0-ml-ready.csv",
        "labels_csv_sha256": repo_root / "datasets" / "processed" / "consolidated_labels_v1.4.0-ml-ready.csv",
        "system_windows_csv_sha256": repo_root / "datasets" / "processed" / "consolidated_system_windows_v1.4.0-ml-ready.csv",
        "episode_splits_sha256": repo_root / "datasets" / "processed" / "episode_splits_v1.4.0-ml-ready.json",
        "model_allowlists_sha256": repo_root / "datasets" / "processed" / "model_feature_allowlists_v1.4.0-ml-ready.json",
    }

    verified_hashes = {}
    for key, p in file_map.items():
        if not p.exists():
            raise FileNotFoundError(f"Dataset artifact missing: {p}")
        actual_hash = hashlib.sha256(p.read_bytes()).hexdigest()
        exp_hash = expected[key]
        if actual_hash != exp_hash:
            raise ValueError(
                f"Dataset integrity mismatch for {p.name}! Actual: {actual_hash}, Expected: {exp_hash}"
            )
        verified_hashes[key] = actual_hash

    return verified_hashes


def load_dataset_and_splits(repo_root: Path) -> Tuple[List[Dict[str, Any]], Dict[str, List[str]]]:
    """Load consolidated system windows CSV and Task A episode partitions."""
    splits_path = repo_root / "datasets" / "processed" / "episode_splits_v1.4.0-ml-ready.json"
    with open(splits_path, "r", encoding="utf-8") as f:
        splits = json.load(f)

    task_a_splits = splits["task_a_anomaly_detection_splits"]
    partitions = {
        "train": task_a_splits["train_experiments"],
        "val": task_a_splits["val_experiments"],
        "test": task_a_splits["test_experiments"],
    }

    data_path = repo_root / "datasets" / "processed" / "consolidated_system_windows_v1.4.0-ml-ready.csv"
    with open(data_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        windows = list(reader)

    return windows, partitions


def evaluate_window_metrics(y_true: List[int], preds: List[int], scores: Optional[np.ndarray] = None) -> Dict[str, Any]:
    """Calculate comprehensive window-level classification and ranking metrics."""
    y_t = np.asarray(y_true, dtype=int)
    y_p = np.asarray(preds, dtype=int)

    p, r, f1, _ = precision_recall_fscore_support(y_t, y_p, average="binary", zero_division=0)
    cm = confusion_matrix(y_t, y_p, labels=[0, 1])
    tn, fp, fn, tp = [int(v) for v in cm.ravel()]

    fpr = (fp / (fp + tn)) if (fp + tn) > 0 else 0.0

    metrics: Dict[str, Any] = {
        "precision": float(round(p, 4)),
        "recall": float(round(r, 4)),
        "f1": float(round(f1, 4)),
        "false_positive_rate": float(round(fpr, 4)),
        "confusion_matrix": {
            "true_negatives": tn,
            "false_positives": fp,
            "false_negatives": fn,
            "true_positives": tp,
        },
        "total_windows": len(y_true),
        "healthy_windows": tn + fp,
        "anomaly_windows": tp + fn,
    }

    if scores is not None and len(set(y_true)) > 1:
        metrics["roc_auc"] = float(round(roc_auc_score(y_t, scores), 4))
        metrics["pr_auc"] = float(round(average_precision_score(y_t, scores), 4))
    else:
        metrics["roc_auc"] = None
        metrics["pr_auc"] = None

    return metrics


def evaluate_episode_metrics(windows: List[Dict[str, Any]], preds: List[int]) -> Dict[str, Any]:
    """Calculate episode-level metrics (an episode is anomalous if >=1 window is positive)."""
    ep_true: Dict[str, int] = {}
    ep_pred: Dict[str, int] = {}
    ep_scenarios: Dict[str, str] = {}

    for w, p in zip(windows, preds):
        eid = w["experiment_id"]
        if eid not in ep_true:
            ep_true[eid] = 0
            ep_pred[eid] = 0
            parts = eid.split("_")
            ep_scenarios[eid] = "_".join(parts[1:-1])

        if int(w["system_is_anomaly"]) == 1:
            ep_true[eid] = 1
        if p == 1:
            ep_pred[eid] = 1

    eids = sorted(ep_true.keys())
    y_t = [ep_true[e] for e in eids]
    y_p = [ep_pred[e] for e in eids]

    p, r, f1, _ = precision_recall_fscore_support(y_t, y_p, average="binary", zero_division=0)
    cm = confusion_matrix(y_t, y_p, labels=[0, 1])
    tn, fp, fn, tp = [int(v) for v in cm.ravel()]
    fpr = (fp / (fp + tn)) if (fp + tn) > 0 else 0.0

    return {
        "precision": float(round(p, 4)),
        "recall": float(round(r, 4)),
        "f1": float(round(f1, 4)),
        "false_positive_rate": float(round(fpr, 4)),
        "confusion_matrix": {
            "true_negatives": tn,
            "false_positives": fp,
            "false_negatives": fn,
            "true_positives": tp,
        },
        "total_episodes": len(eids),
        "nominal_episodes": tn + fp,
        "incident_episodes": tp + fn,
    }


def evaluate_per_scenario(windows: List[Dict[str, Any]], preds: List[int]) -> Dict[str, Any]:
    """Calculate window and episode metrics broken down per scenario."""
    scenarios = sorted(set("_".join(w["experiment_id"].split("_")[1:-1]) for w in windows))
    results: Dict[str, Any] = {}

    for scn in scenarios:
        scn_indices = [
            i for i, w in enumerate(windows)
            if "_".join(w["experiment_id"].split("_")[1:-1]) == scn
        ]
        sub_windows = [windows[i] for i in scn_indices]
        sub_preds = [preds[i] for i in scn_indices]
        sub_y_true = [int(w["system_is_anomaly"]) for w in sub_windows]

        w_metrics = evaluate_window_metrics(sub_y_true, sub_preds)
        ep_metrics = evaluate_episode_metrics(sub_windows, sub_preds)

        results[scn] = {
            "window_level": w_metrics,
            "episode_level": ep_metrics,
        }

    return results


def run_training_pipeline(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    """Execute complete Phase 5.1 anomaly detection pipeline."""
    if repo_root is None:
        repo_root = Path(__file__).resolve().parent.parent.parent

    print("================================================================================")
    print("AutoHeal AI — Phase 5.1: Anomaly Detection Pipeline")
    print("================================================================================")

    # 1. Dataset Lineage & Hash Verification Gate
    print("\n[Step 1/5] Verifying Dataset v1.4.0-ml-ready Checksums...")
    verified_hashes = verify_dataset_integrity(repo_root)
    print(f"  [PASS] Verified {len(verified_hashes)} dataset artifacts against SHA-256 lineage manifest.")

    # 2. Partitioning & Scopes
    print("\n[Step 2/5] Partitioning Task A Episodes...")
    windows, partitions = load_dataset_and_splits(repo_root)

    train_eids = set(partitions["train"])
    val_eids = set(partitions["val"])
    test_eids = set(partitions["test"])

    train_windows = [w for w in windows if w["experiment_id"] in train_eids]
    val_windows = [w for w in windows if w["experiment_id"] in val_eids]
    test_windows = [w for w in windows if w["experiment_id"] in test_eids]

    # Filter training data strictly to healthy windows
    train_healthy_windows = [w for w in train_windows if int(w["system_is_anomaly"]) == 0]

    print(f"  Task A Scope: {len(train_eids) + len(val_eids) + len(test_eids)} total episodes (40 dedicated-worker stress excluded)")
    print(f"  Train: {len(train_eids)} episodes | Total windows: {len(train_windows)} | Healthy windows: {len(train_healthy_windows)} | Anomalous: {len(train_windows) - len(train_healthy_windows)}")
    print(f"  Val:   {len(val_eids)} episodes | Total windows: {len(val_windows)} | Healthy: {sum(1 for w in val_windows if int(w['system_is_anomaly']) == 0)} | Anomalous: {sum(1 for w in val_windows if int(w['system_is_anomaly']) == 1)}")
    print(f"  Test:  {len(test_eids)} episodes | Total windows: {len(test_windows)} | Healthy: {sum(1 for w in test_windows if int(w['system_is_anomaly']) == 0)} | Anomalous: {sum(1 for w in test_windows if int(w['system_is_anomaly']) == 1)}")

    # 3. Fit Pipeline (Healthy Windows Only)
    print("\n[Step 3/5] Fitting Isolation Forest Pipeline on Healthy Training Windows Only...")
    detector = IsolationForestAnomalyDetector(
        n_estimators=100,
        max_samples="auto",
        contamination="auto",
        random_state=42,
        feature_columns=FEATURE_COLUMNS,
    )

    t_train_start = time.perf_counter()
    detector.fit(
        X_healthy=train_healthy_windows,
        training_episodes=sorted(train_eids),
        dataset_version="v1.4.0-ml-ready",
        dataset_hash=verified_hashes["system_windows_csv_sha256"],
    )
    training_duration_sec = time.perf_counter() - t_train_start
    print(f"  [DONE] Fitted Median Imputer, Standard Scaler, and Isolation Forest in {training_duration_sec * 1000:.2f} ms ({training_duration_sec:.4f} s)")

    # 4. Tune Threshold on Validation Partition
    print("\n[Step 4/5] Tuning Threshold on Validation Partition (Zero Test Access)...")
    val_y_true = [int(w["system_is_anomaly"]) for w in val_windows]
    tuned_threshold = detector.tune_threshold(
        X_val=val_windows,
        y_val=val_y_true,
        method="max_f1",
        num_candidates=500,
    )
    val_tuning_info = detector.metadata["threshold_selection"]
    print(f"  [DONE] Selected Threshold: {tuned_threshold:.4f} (Criterion: {val_tuning_info['method']})")
    print(f"  Validation Performance: P={val_tuning_info['validation_performance']['precision']:.4f}, R={val_tuning_info['validation_performance']['recall']:.4f}, F1={val_tuning_info['validation_performance']['f1']:.4f}, FPR={val_tuning_info['validation_performance']['fpr']:.4f}")

    # 5. Comprehensive Evaluation on Holdout Test Partition
    print("\n[Step 5/5] Evaluating on Holdout Test Partition & Comparing Against SRE Baseline...")
    rule_detector = RuleBasedAnomalyDetector()

    # Predictions
    test_y_true = [int(w["system_is_anomaly"]) for w in test_windows]

    # Rule baseline
    rule_preds = rule_detector.predict(test_windows)
    rule_window_metrics = evaluate_window_metrics(test_y_true, rule_preds)
    rule_episode_metrics = evaluate_episode_metrics(test_windows, rule_preds)
    rule_scenario_metrics = evaluate_per_scenario(test_windows, rule_preds)

    # Isolation Forest
    if_scores = detector.score(test_windows)
    if_preds = detector.predict(test_windows).tolist()
    if_window_metrics = evaluate_window_metrics(test_y_true, if_preds, if_scores)
    if_episode_metrics = evaluate_episode_metrics(test_windows, if_preds)
    if_scenario_metrics = evaluate_per_scenario(test_windows, if_preds)

    # Latency benchmark
    sample_window = test_windows[0]
    latencies = []
    # Warmup
    for _ in range(20):
        _ = detector.predict_window(sample_window)
    for _ in range(200):
        t0 = time.perf_counter()
        _ = detector.predict_window(sample_window)
        latencies.append((time.perf_counter() - t0) * 1000)

    latency_metrics = {
        "mean_ms": float(round(np.mean(latencies), 3)),
        "median_ms": float(round(np.median(latencies), 3)),
        "p95_ms": float(round(np.percentile(latencies, 95), 3)),
        "p99_ms": float(round(np.percentile(latencies, 99), 3)),
        "n_samples": len(latencies),
    }

    # Summary Display
    print("\n--------------------------------------------------------------------------------")
    print(f"{'Metric':<30} {'Rule Baseline':<20} {'Isolation Forest':<20}")
    print("--------------------------------------------------------------------------------")
    print(f"{'Window Precision':<30} {rule_window_metrics['precision']:<20.4f} {if_window_metrics['precision']:<20.4f}")
    print(f"{'Window Recall':<30} {rule_window_metrics['recall']:<20.4f} {if_window_metrics['recall']:<20.4f}")
    print(f"{'Window F1-Score':<30} {rule_window_metrics['f1']:<20.4f} {if_window_metrics['f1']:<20.4f}")
    print(f"{'Window False Positive Rate':<30} {rule_window_metrics['false_positive_rate']:<20.4f} {if_window_metrics['false_positive_rate']:<20.4f}")
    print(f"{'Window ROC-AUC':<30} {'N/A (discrete)':<20} {if_window_metrics['roc_auc']:<20.4f}")
    print(f"{'Window PR-AUC':<30} {'N/A (discrete)':<20} {if_window_metrics['pr_auc']:<20.4f}")
    print(f"{'Episode Precision':<30} {rule_episode_metrics['precision']:<20.4f} {if_episode_metrics['precision']:<20.4f}")
    print(f"{'Episode Recall':<30} {rule_episode_metrics['recall']:<20.4f} {if_episode_metrics['recall']:<20.4f}")
    print(f"{'Episode F1-Score':<30} {rule_episode_metrics['f1']:<20.4f} {if_episode_metrics['f1']:<20.4f}")
    print(f"{'Episode FPR (Healthy Outages)':<30} {rule_episode_metrics['false_positive_rate']:<20.4f} {if_episode_metrics['false_positive_rate']:<20.4f}")
    print(f"{'Training Duration':<30} {'N/A (heuristic)':<20} {training_duration_sec * 1000:.2f} ms")
    print(f"{'Single Window Latency (p95)':<30} {'< 0.1 ms':<20} {latency_metrics['p95_ms']:.2f} ms")
    print("--------------------------------------------------------------------------------")

    # 6. Save Model Artifacts
    artifact_dir = repo_root / "models" / "anomaly_detection" / "v1.0.0"
    artifact_dir.mkdir(parents=True, exist_ok=True)

    model_path = artifact_dir / "model.joblib"
    detector.save(model_path)
    print(f"\n[Saved Model Bundle] -> {model_path}")

    # Full audit metadata
    metadata = {
        "model_version": "v1.0.0",
        "task_name": "Task A: Anomaly Detection",
        "saved_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "random_seed": 42,
        "algorithm": "IsolationForest",
        "estimator_parameters": {
            "n_estimators": detector.n_estimators,
            "max_samples": detector.max_samples,
            "contamination": detector.contamination,
            "random_state": detector.random_state,
        },
        "feature_schema": {
            "feature_count": len(FEATURE_COLUMNS),
            "feature_columns": FEATURE_COLUMNS,
            "zero_variance_excluded": ["latency_seconds"],
            "unmonitored_excluded": ["worker_*"],
        },
        "dataset_lineage": {
            "dataset_version": "v1.4.0-ml-ready",
            "source_file": "datasets/processed/consolidated_system_windows_v1.4.0-ml-ready.csv",
            "verified_sha256": verified_hashes["system_windows_csv_sha256"],
            "task_scope": "task_a_anomaly_detection (100 episodes; 40 dedicated-worker stress excluded)",
        },
        "training_partition": {
            "episode_count": len(train_eids),
            "healthy_windows_count": len(train_healthy_windows),
            "pure_nominal_baseline_episodes": 14,
            "episode_ids": sorted(train_eids),
        },
        "threshold_selection": {
            "method": "max_f1",
            "tuned_on": "validation_partition (15 episodes, 119 windows)",
            "selected_threshold": tuned_threshold,
            "validation_performance": val_tuning_info["validation_performance"],
        },
        "environment_dependencies": {
            "python_version": platform.python_version(),
            "scikit_learn_version": sklearn.__version__,
            "numpy_version": np.__version__,
            "scipy_version": scipy.__version__,
            "joblib_version": joblib.__version__,
            "os": platform.platform(),
        },
    }

    metadata_path = artifact_dir / "metadata.json"
    with open(metadata_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)
    print(f"[Saved Metadata]     -> {metadata_path}")

    evaluation_report = {
        "test_partition": {
            "episode_count": len(test_eids),
            "window_count": len(test_windows),
            "episode_ids": sorted(test_eids),
        },
        "isolation_forest_metrics": {
            "window_level": if_window_metrics,
            "episode_level": if_episode_metrics,
            "per_scenario": if_scenario_metrics,
            "latency": latency_metrics,
            "training_duration_seconds": round(training_duration_sec, 4),
        },
        "rule_baseline_metrics": {
            "window_level": rule_window_metrics,
            "episode_level": rule_episode_metrics,
            "per_scenario": rule_scenario_metrics,
        },
    }

    metrics_path = artifact_dir / "evaluation_metrics.json"
    with open(metrics_path, "w", encoding="utf-8") as f:
        json.dump(evaluation_report, f, indent=2)
    print(f"[Saved Metrics]      -> {metrics_path}")

    return {
        "model_path": str(model_path),
        "metadata_path": str(metadata_path),
        "metrics_path": str(metrics_path),
        "if_window_metrics": if_window_metrics,
        "if_episode_metrics": if_episode_metrics,
        "rule_window_metrics": rule_window_metrics,
        "rule_episode_metrics": rule_episode_metrics,
    }


if __name__ == "__main__":
    run_training_pipeline()
