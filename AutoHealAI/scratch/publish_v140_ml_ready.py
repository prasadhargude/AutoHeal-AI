"""Script to reprocess all 140 campaign episodes with verified CPU cores and export v1.4.0-ml-ready."""

import json
import time
from pathlib import Path
from fault_injector.dataset.builder import DatasetBuilder
from fault_injector.campaign.consolidator import DatasetConsolidator

def main():
    start_time = time.time()
    
    # 1. Load exact 140 campaign experiment IDs from v1.3.0-corrected
    splits_130 = Path("datasets/processed/episode_splits_v1.3.0-corrected.json")
    with splits_130.open("r", encoding="utf-8") as f:
        splits_data = json.load(f)
    
    eids = splits_data["train_experiments"] + splits_data["val_experiments"] + splits_data["test_experiments"]
    print(f"Loaded {len(eids)} campaign experiment IDs from {splits_130.name}")
    
    # 2. Reprocess each experiment with DatasetBuilder (offline, from raw JSONs)
    builder = DatasetBuilder(
        raw_dir="datasets/raw",
        manifest_dir="datasets/manifests",
        processed_dir="datasets/processed",
        reports_dir="datasets/reports",
    )
    
    print("Reprocessing 140 episodes with verified CPU core semantics (Java N=12 capacity scaling)...")
    reprocessed = 0
    for idx, eid in enumerate(eids, 1):
        builder.build_for_experiment(eid)
        reprocessed += 1
        if idx % 20 == 0 or idx == len(eids):
            print(f"  [{idx}/{len(eids)}] episodes processed...")
            
    print(f"Successfully reprocessed {reprocessed} episodes in {time.time() - start_time:.2f}s.")
    
    # 3. Consolidate into immutable version v1.4.0-ml-ready
    print("\nConsolidating into immutable version v1.4.0-ml-ready...")
    consolidator = DatasetConsolidator(
        processed_dir="datasets/processed",
        reports_dir="datasets/reports",
    )
    
    summary = consolidator.consolidate(
        version_tag="v1.4.0-ml-ready",
        random_seed=42,
        experiment_ids_filter=set(eids),
    )
    
    print("\nConsolidation Summary for v1.4.0-ml-ready:")
    print(f"  Total Master Episodes: {summary['total_experiments_consolidated']}")
    print(f"  Feature Rows: {summary['total_feature_rows']}")
    print(f"  Label Rows: {summary['total_label_rows']}")
    print(f"  System Window Rows: {summary['total_system_window_rows']}")
    
    # Read generated splits to show task-specific episode breakdowns
    splits_path = Path(summary['artifacts']['episode_splits_json'])
    with splits_path.open("r", encoding="utf-8") as f:
        splits_obj = json.load(f)
        
    print("\nTask-Specific Training Eligibility & Partitioning:")
    for task_name in ["master_campaign_splits", "task_a_anomaly_detection_splits", "task_b_fault_classification_splits", "task_c_candidate_ranking_splits"]:
        task_data = splits_obj.get(task_name, {})
        counts = task_data.get("partition_counts", {})
        total = task_data.get("total_eligible_experiments") or task_data.get("total_experiments")
        print(f"  {task_name}: Total={total} (Train={counts.get('train')}, Val={counts.get('val')}, Test={counts.get('test')})")
        
    print("\nClass Balance Breakdown:")
    print(f"  Incident Anomaly (Binary): {summary['class_balance']['anomaly_detection_binary']}")
    print(f"  Fault Classification: {summary['class_balance']['fault_classification_multiclass']}")
    print(f"  Incident Root Cause: {summary['class_balance']['root_cause_localization']}")
    print(f"  Candidate Ranking (Binary): {summary['class_balance']['candidate_ranking_binary']}")
    
    print("\nCandidate Service Breakdown:")
    for svc, counts in summary['class_balance']['candidate_service_breakdown'].items():
        print(f"  {svc}: {counts}")
        
    print("\nArtifacts and Checksums:")
    for name, path in summary['artifacts'].items():
        print(f"  {name}: {path}")

if __name__ == "__main__":
    main()
