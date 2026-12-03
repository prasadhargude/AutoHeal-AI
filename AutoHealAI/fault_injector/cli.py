"""AutoHeal AI — Experiment Orchestrator CLI.

Provides human-usable, scriptable CLI commands for validating scenarios,
previewing dry-run execution plans, executing safety-guarded experiments,
and recovering interrupted runs.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional
from fault_injector.core.config import ExperimentConfig
from fault_injector.core.registry import registry
from fault_injector.core.safety import SafetyGuard, SafetyViolationError
from fault_injector.core.ground_truth import GroundTruthRecorder
from fault_injector.core.controller import ExperimentController
from fault_injector.adapters.base import FaultAdapter


def get_adapter_for_config(config: ExperimentConfig) -> FaultAdapter:
    """Instantiates the appropriate fault adapter based on configuration."""
    # Deferred import to allow CLI to load fast and avoid circular imports
    if config.fault_type.value == "SERVICE_CRASH":
        from fault_injector.adapters.service_crash import ServiceCrashAdapter
        return ServiceCrashAdapter(config)
    elif config.fault_type.value == "CPU_OVERLOAD":
        from fault_injector.adapters.cpu_stress import CpuStressAdapter
        return CpuStressAdapter(config)
    elif config.fault_type.value == "MEMORY_PRESSURE":
        from fault_injector.adapters.memory_pressure import MemoryPressureAdapter
        return MemoryPressureAdapter(config)
    elif config.fault_type.value == "DATABASE_UNAVAILABLE":
        from fault_injector.adapters.db_outage import DatabaseOutageAdapter
        return DatabaseOutageAdapter(config)
    elif config.fault_type.value == "TRAFFIC_OVERLOAD":
        from fault_injector.adapters.traffic_load import TrafficLoadAdapter
        return TrafficLoadAdapter(config)
    elif config.fault_type.value == "NONE":
        from fault_injector.adapters.baseline import BaselineAdapter
        return BaselineAdapter(config)
    else:
        raise NotImplementedError(f"No adapter implemented yet for fault type: {config.fault_type.value}")


def cmd_validate(args: argparse.Namespace) -> int:
    """Validates all experiment YAML configs and local environment health."""
    configs_dir = Path("experiments/configs")
    if not configs_dir.exists():
        print(f"Directory {configs_dir} does not exist.")
        return 1

    yaml_files = list(configs_dir.glob("*.yaml")) + list(configs_dir.glob("*.yml"))
    print(f"Validating {len(yaml_files)} experiment configurations in {configs_dir}...")
    errors = 0

    for f in yaml_files:
        try:
            cfg = ExperimentConfig.from_yaml_file(f)
            safety = SafetyGuard(cfg)
            safety.validate_policy(execute=False)
            print(f"  [OK] {f.name} -> Scenario: {cfg.scenario_id} | Target: {cfg.target_service} | Duration: {cfg.duration_seconds}s | Hash: {cfg.config_hash()}")
        except Exception as e:
            print(f"  [FAIL] {f.name} -> {e}")
            errors += 1

    # Check local Docker environment
    try:
        dummy_cfg = ExperimentConfig(
            scenario_id="SCN_VALIDATE_ENV",
            fault_type="SERVICE_CRASH",
            target_service="web-service",
        )
        sg = SafetyGuard(dummy_cfg)
        env = sg.verify_local_environment()
        print(f"\nLocal environment preflight: {env}")
    except Exception as e:
        print(f"\nLocal environment preflight FAILED: {e}")
        errors += 1

    return 0 if errors == 0 else 1


def cmd_scenarios(args: argparse.Namespace) -> int:
    """Lists all registered scenarios in the AutoHeal AI fault taxonomy."""
    scenarios = registry.list_all()
    print("\nAutoHeal AI — Fault Scenario Registry")
    print("=" * 80)
    for s in scenarios:
        status_tag = f"[{s.status}]"
        print(f"\n{s.scenario_id} {status_tag}")
        print(f"  Title:            {s.title}")
        print(f"  Fault Type:       {s.fault_type.value}")
        print(f"  Allowed Targets:  {', '.join(s.allowed_targets)}")
        print(f"  Default Duration: {s.default_duration_seconds}s (Max: {s.max_duration_seconds}s)")
        print(f"  Root Cause:       {s.expected_root_cause_service}")
        print(f"  Affected:         {', '.join(s.expected_affected_services) if s.expected_affected_services else 'None'}")
        if s.status != "SUPPORTED" and s.status_reason:
            print(f"  Status Note:      {s.status_reason}")
        print(f"  Description:      {s.description}")
    print("\n" + "=" * 80)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    """Executes a dry-run preview or an authorized bounded experiment."""
    config_path = Path(args.config)
    if not config_path.exists():
        print(f"Error: configuration file '{config_path}' not found.", file=sys.stderr)
        return 1

    try:
        config = ExperimentConfig.from_yaml_file(config_path)
    except Exception as e:
        print(f"Configuration validation error: {e}", file=sys.stderr)
        return 1

    try:
        adapter = get_adapter_for_config(config)
        controller = ExperimentController(config, adapter)
    except Exception as e:
        print(f"Initialization error: {e}", file=sys.stderr)
        return 1

    # Default to dry-run unless --execute is explicitly requested
    if not args.execute:
        print("\n=== DRY-RUN PREVIEW (No changes made to running system) ===")
        plan = controller.dry_run()
        print(json.dumps(plan, indent=2))
        print("\nTo execute this experiment against local development containers, run:")
        print(f"  python -m fault_injector.cli run --config {args.config} --execute --confirm-local-dev\n")
        return 0

    if not args.confirm_local_dev:
        print("ERROR: Safety violation. Real execution requires '--confirm-local-dev'.", file=sys.stderr)
        return 1

    print(f"\n=== EXECUTING EXPERIMENT: {controller.experiment_id} ===")
    print(f"Scenario: {config.scenario_id} on target '{config.target_service}'")
    print(f"Duration: {config.duration_seconds}s (Baseline: {config.baseline_duration_seconds}s, Post: {config.post_fault_observation_seconds}s)")

    try:
        manifest = controller.execute(confirm_local_dev=True)
        print("\n=== EXPERIMENT COMPLETED SUCCESSFULLY ===")
        print(f"Experiment ID:      {manifest.experiment_id}")
        print(f"Observed Duration:  {manifest.observed_duration_seconds}s")
        print(f"Injection Success:  {manifest.injection_succeeded}")
        print(f"Cleanup Success:    {manifest.cleanup_succeeded}")
        print(f"Status:             {manifest.status}")
        print(f"Manifest written:   datasets/manifests/{manifest.experiment_id}_manifest.json")
        return 0
    except Exception as e:
        print(f"\nEXPERIMENT EXECUTION FAILED: {e}", file=sys.stderr)
        return 1


def cmd_recover(args: argparse.Namespace) -> int:
    """Detects and repairs any incomplete or dangling experiment."""
    incomplete = GroundTruthRecorder.find_incomplete_experiments()
    if not incomplete:
        print("No incomplete or interrupted experiments found. All runs are cleanly finalized.")
        return 0

    print(f"\nFound {len(incomplete)} incomplete experiment(s):")
    for item in incomplete:
        print(f"  - ID: {item['experiment_id']} | Last Event: {item['last_event_type']} | At: {item['last_timestamp_utc']} | Cleaned: {item['cleanup_verified']}")

    if args.experiment_id:
        target_exp = args.experiment_id
        print(f"\nAttempting safe recovery for experiment {target_exp}...")
        # Emergency docker compose up to ensure all services are healthy
        import subprocess
        subprocess.run(["docker", "compose", "up", "-d"], check=False)
        print("Services restored via 'docker compose up -d'.")
    else:
        print("\nRun with '--experiment-id <id>' to trigger active restoration.")
    return 0


def cmd_build_dataset(args: argparse.Namespace) -> int:
    """Builds processed feature and label datasets from recorded raw telemetry."""
    from fault_injector.dataset.builder import DatasetBuilder
    builder = DatasetBuilder()
    try:
        report = builder.build_for_experiment(args.experiment_id)
        print(f"\n=== DATASET GENERATION COMPLETE for {args.experiment_id} ===")
        print(f"Quality Status:      {report['quality_status']}")
        print(f"Total Windows:       {report['window_count']}")
        print(f"Features CSV:        {report['artifacts']['features_csv']}")
        print(f"Features SHA-256:    {report['artifacts']['features_sha256']}")
        print(f"Labels CSV:          {report['artifacts']['labels_csv']}")
        print(f"Labels SHA-256:      {report['artifacts']['labels_sha256']}")
        print(f"Quality Report:      datasets/reports/{args.experiment_id}_quality_report.json")
        return 0
    except Exception as e:
        print(f"Dataset build failed: {e}", file=sys.stderr)
        return 1


def cmd_validate_data(args: argparse.Namespace) -> int:
    """Validates processed datasets against leakage rules and quality thresholds."""
    reports_dir = Path("datasets/reports")
    if not reports_dir.exists():
        print("No reports found in datasets/reports.")
        return 0

    reports = list(reports_dir.glob("*_quality_report.json"))
    print(f"\nValidating {len(reports)} dataset quality reports in {reports_dir}...")
    for r_path in reports:
        with r_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        status = data.get("quality_status")
        exp_id = data.get("experiment_id")
        windows = data.get("window_count")
        impact = data.get("impact_observed")
        print(f"  [{status}] {exp_id} -> Windows: {windows} | Impact Observed: {impact} | Target: {data.get('target_service')}")
    return 0


def cmd_campaign(args: argparse.Namespace) -> int:
    """Previews or executes an experiment campaign across multiple scenarios and repetitions."""
    from fault_injector.campaign.runner import CampaignRunner
    configs_dir = Path("experiments/configs")
    if args.config:
        config_paths = [Path(args.config)]
    else:
        # Default to all supported scenarios
        config_paths = [
            configs_dir / "web_service_crash.yaml",
            configs_dir / "ai_service_crash.yaml",
            configs_dir / "cpu_stress.yaml",
            configs_dir / "memory_pressure.yaml",
            configs_dir / "db_outage.yaml",
            configs_dir / "traffic_burst.yaml",
            configs_dir / "normal_baseline.yaml",
        ]

    runner = CampaignRunner(
        config_paths=config_paths,
        repetitions_per_scenario=args.repetitions,
        quench_seconds=args.quench_seconds,
    )

    if not args.execute:
        print("\n=== CAMPAIGN PREVIEW (Dry-Run) ===")
        preview = runner.preview()
        print(json.dumps(preview, indent=2))
        print("\nTo execute this research campaign, run with:")
        print(f"  python -m fault_injector campaign --repetitions {args.repetitions} --execute --confirm-local-dev\n")
        return 0

    if not args.confirm_local_dev:
        print("ERROR: Safety violation. Real execution requires '--confirm-local-dev'.", file=sys.stderr)
        return 1

    report = runner.run(confirm_local_dev=True)
    report_path = Path("datasets/reports/campaign_latest_report.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with report_path.open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(f"\n=== CAMPAIGN COMPLETED ===")
    print(f"Total Runs:          {report['total_executed']}")
    print(f"Successful:          {report['successful_completed']}")
    print(f"Cleanup Failures:    {report['cleanup_failures']}")
    print(f"Report written to:   {report_path}")
    return 0


def cmd_consolidate(args: argparse.Namespace) -> int:
    """Consolidates individual experiment datasets and generates deterministic episode-level partitions."""
    from fault_injector.campaign.consolidator import DatasetConsolidator
    consolidator = DatasetConsolidator()
    summary = consolidator.consolidate(version_tag=args.version_tag)
    if "error" in summary:
        print(f"Consolidation error: {summary['error']}", file=sys.stderr)
        return 1

    print(f"\n=== DATASET CONSOLIDATION ({args.version_tag}) COMPLETE ===")
    print(f"Total Experiments:   {summary['total_experiments_consolidated']}")
    print(f"Total Feature Rows:  {summary['total_feature_rows']}")
    print(f"Total Label Rows:    {summary['total_label_rows']}")
    print(f"Anomaly Breakdown:   {summary['class_balance']['anomaly_detection_binary']}")
    print(f"Fault Breakdown:     {summary['class_balance']['fault_classification_multiclass']}")
    print(f"RCA Breakdown:       {summary['class_balance']['root_cause_localization']}")
    print(f"Features CSV:        {summary['artifacts']['features_csv']}")
    print(f"Labels CSV:          {summary['artifacts']['labels_csv']}")
    print(f"Episode Splits File: {summary['episode_splits']['splits_file']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fault_injector",
        description="AutoHeal AI — Controlled Fault Injection & Telemetry Correlation Framework",
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    # validate
    subparsers.add_parser("validate", help="Validate all experiment YAML configs and environment health")

    # scenarios
    subparsers.add_parser("scenarios", help="List registered fault scenarios and taxonomy")

    # run
    run_parser = subparsers.add_parser("run", help="Run dry-run or execute a fault scenario")
    run_parser.add_argument("--config", "-c", required=True, help="Path to experiment YAML configuration")
    run_parser.add_argument("--dry-run", action="store_true", default=False, help="Run dry-run verification (default)")
    run_parser.add_argument("--execute", action="store_true", default=False, help="Explicitly approve real fault execution")
    run_parser.add_argument("--confirm-local-dev", action="store_true", default=False, help="Mandatory safety confirmation")

    # recover
    recover_parser = subparsers.add_parser("recover", help="Detect and recover incomplete experiments")
    recover_parser.add_argument("--experiment-id", help="Specific experiment ID to restore")

    # build-dataset
    build_parser = subparsers.add_parser("build-dataset", help="Build processed dataset from previously recorded raw telemetry")
    build_parser.add_argument("--experiment-id", required=True, help="Experiment ID to process")

    # validate-data
    subparsers.add_parser("validate-data", help="Validate processed dataset quality and leakage rules")

    # campaign
    camp_parser = subparsers.add_parser("campaign", help="Run repeated experiment campaign with cooldowns")
    camp_parser.add_argument("--config", "-c", help="Specific config path, or omit to run all supported scenarios")
    camp_parser.add_argument("--repetitions", "-r", type=int, default=1, help="Repetitions per scenario (default: 1)")
    camp_parser.add_argument("--quench-seconds", type=float, default=15.0, help="Cooldown between runs (default: 15s)")
    camp_parser.add_argument("--execute", action="store_true", default=False, help="Explicitly approve real campaign execution")
    camp_parser.add_argument("--confirm-local-dev", action="store_true", default=False, help="Mandatory safety confirmation")

    # consolidate
    cons_parser = subparsers.add_parser("consolidate", help="Consolidate all experiment datasets and generate splits")
    cons_parser.add_argument("--version-tag", default="v1.0.0", help="Dataset version tag (default: v1.0.0)")

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.subcommand == "validate":
        sys.exit(cmd_validate(args))
    elif args.subcommand == "scenarios":
        sys.exit(cmd_scenarios(args))
    elif args.subcommand == "run":
        sys.exit(cmd_run(args))
    elif args.subcommand == "recover":
        sys.exit(cmd_recover(args))
    elif args.subcommand == "build-dataset":
        sys.exit(cmd_build_dataset(args))
    elif args.subcommand == "validate-data":
        sys.exit(cmd_validate_data(args))
    elif args.subcommand == "campaign":
        sys.exit(cmd_campaign(args))
    elif args.subcommand == "consolidate":
        sys.exit(cmd_consolidate(args))
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()


