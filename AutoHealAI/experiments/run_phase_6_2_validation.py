"""Execution script for Phase 6.2 Validation: Mode A (Live Pilot) and Mode B (Replay).

Runs:
1. Live healthy shadow pilot on running cluster (10 windows x 5s).
2. Historical replay on consolidated_system_windows_v1.4.0-ml-ready.csv (1068 windows).
Outputs structured results to JSON files for the completion report.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

# Ensure repository root is on path
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from recovery_controller.shadow_runner import ShadowRunner
from recovery_controller.telemetry_adapter import PrometheusTelemetryAdapter
from recovery_controller.controller import RecoveryController


def main() -> None:
    print("=" * 70)
    print("Starting AutoHeal AI Phase 6.2 Shadow-Mode Validation Suite")
    print("=" * 70)

    # Initialize Controller with designated audit log location
    audit_dir = REPO_ROOT / "experiments" / "audit"
    controller = RecoveryController(
        repo_root=REPO_ROOT,
        dry_run=True,
        audit_log_dir=audit_dir,
    )
    adapter = PrometheusTelemetryAdapter(
        prom_url="http://localhost:9090",
        tempo_url="http://localhost:3200",
    )
    runner = ShadowRunner(
        controller=controller,
        telemetry_adapter=adapter,
        repo_root=REPO_ROOT,
        shadow_mode=True,
    )

    # -------------------------------------------------------------------------
    # Mode A: Live Healthy Shadow Pilot
    # -------------------------------------------------------------------------
    print("\n[Mode A] Executing Live Healthy Shadow Pilot on running cluster...")
    print("Target Prometheus: http://localhost:9090, Target Tempo: http://localhost:3200")
    num_live_windows = 10
    live_result = runner.run_live_pilot(
        num_windows=num_live_windows,
        window_seconds=5.0,
        inter_window_delay_seconds=1.0,
    )
    print(f"-> Completed {live_result['total_windows_observed']} live windows in {live_result['duration_seconds']}s")
    print(f"-> Anomalies detected: {live_result['anomalies_detected']}")
    print(f"-> Fault distribution: {live_result['faults_classified']}")
    print(f"-> Policy outcomes: {live_result['policy_outcomes']}")
    print(f"-> Average latency: {live_result['latency_ms']['average']} ms (max: {live_result['latency_ms']['max']} ms)")
    print(f"-> Infrastructure mutated: {live_result['infrastructure_mutated']}")

    live_output_path = audit_dir / "phase_6_2_live_pilot_results.json"
    with open(live_output_path, "w", encoding="utf-8") as f:
        json.dump(live_result, f, indent=2)
    print(f"-> Saved live pilot results to {live_output_path}")

    # -------------------------------------------------------------------------
    # Mode B: Historical Telemetry Replay
    # -------------------------------------------------------------------------
    print("\n[Mode B] Executing Historical Telemetry Replay...")
    dataset_csv = REPO_ROOT / "datasets" / "processed" / "consolidated_system_windows_v1.4.0-ml-ready.csv"
    print(f"Target dataset: {dataset_csv}")

    # Fresh controller instance for replay to ensure isolated state tracking
    replay_controller = RecoveryController(
        repo_root=REPO_ROOT,
        dry_run=True,
        audit_log_dir=audit_dir,
    )
    replay_runner = ShadowRunner(
        controller=replay_controller,
        repo_root=REPO_ROOT,
        shadow_mode=True,
    )

    replay_result = replay_runner.run_historical_replay(
        dataset_path=dataset_csv,
    )
    print(f"-> Completed {replay_result['total_windows_replayed']} windows across {replay_result['total_episodes_replayed']} episodes in {replay_result['duration_seconds']}s")
    print(f"-> Anomaly Detection: Accuracy={replay_result['anomaly_detection']['accuracy']:.4f}, Precision={replay_result['anomaly_detection']['precision']:.4f}, Recall={replay_result['anomaly_detection']['recall']:.4f}, F1={replay_result['anomaly_detection']['f1_score']:.4f}")
    print(f"-> Fault Classification: Accuracy={replay_result['fault_classification']['overall_accuracy']:.4f}")
    print(f"-> Root Cause Ranking: Top-1 Accuracy={replay_result['root_cause_ranking']['top1_accuracy']:.4f} ({replay_result['root_cause_ranking']['top1_correct']}/{replay_result['root_cause_ranking']['eligible_incident_windows']} windows)")
    print(f"-> Policy Outcomes: {replay_result['policy_outcomes']}")
    print(f"-> Average latency: {replay_result['latency_ms']['average']} ms (max: {replay_result['latency_ms']['max']} ms)")
    print(f"-> Infrastructure mutated: {replay_result['infrastructure_mutated']}")

    replay_output_path = audit_dir / "phase_6_2_historical_replay_results.json"
    with open(replay_output_path, "w", encoding="utf-8") as f:
        json.dump(replay_result, f, indent=2)
    print(f"-> Saved historical replay results to {replay_output_path}")

    print("\n" + "=" * 70)
    print("Phase 6.2 Validation Suite Finished Successfully.")
    print("=" * 70)


if __name__ == "__main__":
    main()
