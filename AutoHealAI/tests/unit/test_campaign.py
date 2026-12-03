"""Unit tests for Phase 4.5 campaign runner preview and dataset consolidator."""

import json
from pathlib import Path
from fault_injector.campaign.runner import CampaignRunner
from fault_injector.campaign.consolidator import DatasetConsolidator


def test_campaign_runner_preview():
    runner = CampaignRunner(
        config_paths=["experiments/configs/web_service_crash.yaml"],
        repetitions_per_scenario=2,
        quench_seconds=10.0,
    )
    plan = runner.preview()
    assert plan["total_scenarios"] == 1
    assert plan["repetitions_per_scenario"] == 2
    assert plan["total_planned_experiments"] == 2
    assert plan["quench_seconds_between_runs"] == 10.0


def test_dataset_consolidator(tmp_path: Path):
    proc_dir = tmp_path / "proc"
    rep_dir = tmp_path / "rep"
    proc_dir.mkdir()
    rep_dir.mkdir()

    # Create dummy experiment features and labels
    f_content = "experiment_id,window_index,service_name,service_up\nexp_01,0,web-service,1.0\n"
    l_content = "experiment_id,window_index,service_name,phase,is_anomaly,fault_type,root_cause_service\nexp_01,0,web-service,BASELINE,0,NORMAL,NONE\n"
    (proc_dir / "exp_01_features.csv").write_text(f_content, encoding="utf-8")
    (proc_dir / "exp_01_labels.csv").write_text(l_content, encoding="utf-8")

    consolidator = DatasetConsolidator(processed_dir=proc_dir, reports_dir=rep_dir)
    res = consolidator.consolidate("v_test")

    assert res["total_experiments_consolidated"] == 1
    assert res["total_feature_rows"] == 1
    assert (proc_dir / "episode_splits_v_test.json").exists()
    assert res["episode_splits"]["algorithm"] == "deterministic_stratified_episode_partitioning"
    assert res["episode_splits"]["seed"] == 42
    assert res["episode_splits"]["train_count"] == 1


def test_stratified_episode_partitioning(tmp_path: Path):
    proc_dir = tmp_path / "proc"
    rep_dir = tmp_path / "rep"
    proc_dir.mkdir()
    rep_dir.mkdir()

    # Create 6 experiments across 2 fault classes
    for i in range(1, 4):
        (proc_dir / f"exp_crash_0{i}_features.csv").write_text(f"experiment_id,window_index\nexp_crash_0{i},0\n", encoding="utf-8")
        (proc_dir / f"exp_crash_0{i}_labels.csv").write_text(f"experiment_id,window_index,fault_type\nexp_crash_0{i},0,SERVICE_CRASH\n", encoding="utf-8")
    for i in range(1, 4):
        (proc_dir / f"exp_db_0{i}_features.csv").write_text(f"experiment_id,window_index\nexp_db_0{i},0\n", encoding="utf-8")
        (proc_dir / f"exp_db_0{i}_labels.csv").write_text(f"experiment_id,window_index,fault_type\nexp_db_0{i},0,DATABASE_UNAVAILABLE\n", encoding="utf-8")

    consolidator = DatasetConsolidator(processed_dir=proc_dir, reports_dir=rep_dir)
    res = consolidator.consolidate("v_multi")

    assert res["total_experiments_consolidated"] == 6
    splits = json.loads((proc_dir / "episode_splits_v_multi.json").read_text(encoding="utf-8"))
    train_set = set(splits["train_experiments"])
    val_set = set(splits["val_experiments"])
    test_set = set(splits["test_experiments"])

    # Disjointness check
    assert train_set.isdisjoint(val_set)
    assert train_set.isdisjoint(test_set)
    assert val_set.isdisjoint(test_set)
    assert len(train_set) + len(val_set) + len(test_set) == 6


def test_task_specific_training_scopes(tmp_path: Path):
    proc_dir = tmp_path / "proc"
    rep_dir = tmp_path / "rep"
    proc_dir.mkdir()
    rep_dir.mkdir()

    # Create 7 scenarios with 1 experiment each
    scenarios = [
        ("exp_base_01", "NORMAL", "NONE"),
        ("exp_web_01", "SERVICE_CRASH", "web-service"),
        ("exp_ai_01", "SERVICE_CRASH", "ai-service"),
        ("exp_db_01", "DATABASE_UNAVAILABLE", "postgres"),
        ("exp_burst_01", "TRAFFIC_OVERLOAD", "api-gateway"),
        ("exp_cpu_01", "CPU_OVERLOAD", "dedicated-worker"),
        ("exp_mem_01", "MEMORY_PRESSURE", "dedicated-worker"),
    ]

    for eid, ft, rc in scenarios:
        f_csv = proc_dir / f"{eid}_features.csv"
        l_csv = proc_dir / f"{eid}_labels.csv"
        f_csv.write_text(f"experiment_id,window_index,service_name\n{eid},0,api-gateway\n", encoding="utf-8")
        l_csv.write_text(f"experiment_id,window_index,service_name,fault_type,root_cause_service\n{eid},0,api-gateway,{ft},{rc}\n", encoding="utf-8")

    consolidator = DatasetConsolidator(processed_dir=proc_dir, reports_dir=rep_dir)
    res = consolidator.consolidate("v_tasks")

    splits = json.loads((proc_dir / "episode_splits_v_tasks.json").read_text(encoding="utf-8"))
    
    # 1. Master: 7 episodes
    assert splits["master_campaign_splits"]["total_experiments"] == 7

    # 2. Task A (Anomaly Detection): excludes worker stress (cpu, mem) -> 5 episodes
    task_a_all = set(splits["task_a_anomaly_detection_splits"]["train_experiments"] + 
                     splits["task_a_anomaly_detection_splits"]["val_experiments"] + 
                     splits["task_a_anomaly_detection_splits"]["test_experiments"])
    assert task_a_all == {"exp_base_01", "exp_web_01", "exp_ai_01", "exp_db_01", "exp_burst_01"}

    # 3. Task B (Fault Classification): excludes burst and worker stress -> 4 episodes
    task_b_all = set(splits["task_b_fault_classification_splits"]["train_experiments"] + 
                     splits["task_b_fault_classification_splits"]["val_experiments"] + 
                     splits["task_b_fault_classification_splits"]["test_experiments"])
    assert task_b_all == {"exp_base_01", "exp_web_01", "exp_ai_01", "exp_db_01"}

    # 4. Task C (Candidate Ranking): only microservice/store component faults -> 3 episodes
    task_c_all = set(splits["task_c_candidate_ranking_splits"]["train_experiments"] + 
                     splits["task_c_candidate_ranking_splits"]["val_experiments"] + 
                     splits["task_c_candidate_ranking_splits"]["test_experiments"])
    assert task_c_all == {"exp_web_01", "exp_ai_01", "exp_db_01"}

