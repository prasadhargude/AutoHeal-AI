"""Campaign Runner for Systematic Experiment Execution.

Coordinates repeated, isolated, randomized fault injection experiments
with automatic traffic dispatch, pre-run health verification, and quench cooldowns.
"""

from __future__ import annotations

import datetime
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests

from fault_injector.core.config import ExperimentConfig
from fault_injector.core.controller import ExperimentController
from fault_injector.cli import get_adapter_for_config


class CampaignTrafficDaemon:
    """Dispatches background requests through the Gateway during experiments."""

    def __init__(self, target_urls: Optional[List[str]] = None, interval_seconds: float = 1.0) -> None:
        self.target_urls = target_urls or [
            "http://localhost:3000/api/web/health",
            "http://localhost:3000/api/ai/health",
            "http://localhost:3000/api/health/dependencies",
        ]
        self.interval = interval_seconds
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)

    def _run(self) -> None:
        while not self._stop_event.is_set():
            for url in self.target_urls:
                try:
                    requests.get(url, timeout=1.5)
                except Exception:
                    pass
            time.sleep(self.interval)


class CampaignRunner:
    """Executes a multi-experiment research campaign with cooldowns and traffic generation."""

    def __init__(
        self,
        config_paths: List[Path | str],
        repetitions_per_scenario: int = 1,
        quench_seconds: float = 15.0,
    ) -> None:
        self.config_paths = [Path(p) for p in config_paths]
        self.repetitions = repetitions_per_scenario
        self.quench_seconds = quench_seconds
        self.traffic_daemon = CampaignTrafficDaemon()

    def preview(self) -> Dict[str, Any]:
        """Provides an execution preview of the planned campaign."""
        scenarios = []
        for p in self.config_paths:
            cfg = ExperimentConfig.from_yaml_file(p)
            scenarios.append({
                "config_path": str(p),
                "scenario_id": cfg.scenario_id,
                "fault_type": cfg.fault_type.value,
                "target_service": cfg.target_service,
                "duration_per_run_seconds": cfg.duration_seconds + cfg.baseline_duration_seconds + cfg.post_fault_observation_seconds,
            })
        total_runs = len(scenarios) * self.repetitions
        est_time_sec = sum(s["duration_per_run_seconds"] + self.quench_seconds for s in scenarios) * self.repetitions

        return {
            "total_scenarios": len(scenarios),
            "repetitions_per_scenario": self.repetitions,
            "total_planned_experiments": total_runs,
            "quench_seconds_between_runs": self.quench_seconds,
            "estimated_total_time_seconds": round(est_time_sec, 1),
            "scenarios": scenarios,
        }

    def _verify_cluster_healthy(self, timeout_seconds: float = 30.0) -> bool:
        """Polls until all primary application containers report healthy."""
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            res = subprocess.run(
                ["docker", "compose", "ps", "--format", "json"],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode == 0:
                lines = res.stdout.strip().splitlines()
                all_up = True
                for line in lines:
                    try:
                        import json
                        c = json.loads(line)
                        name = c.get("Name", "")
                        state = c.get("State", "")
                        health = c.get("Health", "")
                        if "web-service" in name or "ai-service" in name or "api-gateway" in name or "postgres" in name:
                            if state != "running" or (health and health != "healthy"):
                                all_up = False
                    except Exception:
                        pass
                if all_up:
                    return True
            time.sleep(2.0)
        return False

    def run(self, confirm_local_dev: bool = False) -> Dict[str, Any]:
        """Executes the campaign sequentially with strict isolation and traffic generation."""
        if not confirm_local_dev:
            raise RuntimeError("Campaign execution refused: missing '--confirm-local-dev' confirmation.")

        results: List[Dict[str, Any]] = []
        campaign_start = datetime.datetime.now(datetime.timezone.utc).isoformat()

        print(f"\n=======================================================", flush=True)
        print(f"STARTING EXPERIMENT CAMPAIGN ({len(self.config_paths)} scenarios x {self.repetitions} reps)", flush=True)
        print(f"=======================================================", flush=True)

        for cfg_path in self.config_paths:
            for rep in range(1, self.repetitions + 1):
                cfg = ExperimentConfig.from_yaml_file(cfg_path)
                # Seed randomization variation per repetition
                cfg.random_seed = (cfg.random_seed or 42) + rep

                adapter = get_adapter_for_config(cfg)
                controller = ExperimentController(cfg, adapter)
                exp_id = controller.experiment_id

                print(f"\n[RUN {len(results)+1}/{len(self.config_paths)*self.repetitions}] Scenario: {cfg.scenario_id} (Rep {rep}/{self.repetitions}) | Exp ID: {exp_id}", flush=True)

                # 1. Verify cluster stability
                if not self._verify_cluster_healthy():
                    print("  [WARN] Cluster unhealthy before run, attempting recovery...", flush=True)
                    subprocess.run(["docker", "compose", "up", "-d"], check=False)
                    time.sleep(5.0)

                # 2. Start background traffic
                self.traffic_daemon.start()

                try:
                    manifest = controller.execute(confirm_local_dev=True)

                    # Build dataset immediately for this experiment
                    from fault_injector.dataset.builder import DatasetBuilder
                    db = DatasetBuilder()
                    ds_report = db.build_for_experiment(exp_id)

                    run_res = {
                        "experiment_id": exp_id,
                        "scenario_id": cfg.scenario_id,
                        "repetition": rep,
                        "fault_type": cfg.fault_type.value,
                        "target_service": cfg.target_service,
                        "status": manifest.status,
                        "quality_status": ds_report.get("quality_status", manifest.quality_status),
                        "injection_succeeded": manifest.injection_succeeded,
                        "impact_observed": ds_report.get("impact_observed", manifest.impact_observed),
                        "cleanup_succeeded": manifest.cleanup_succeeded,
                    }
                    results.append(run_res)
                    print(f"  Result: {manifest.status} | Quality: {ds_report.get('quality_status')} | Impact: {ds_report.get('impact_observed')} | Cleanup: {manifest.cleanup_succeeded}", flush=True)
                except Exception as e:
                    print(f"  Run FAILED: {e}", flush=True)
                    results.append({
                        "experiment_id": exp_id,
                        "scenario_id": cfg.scenario_id,
                        "repetition": rep,
                        "status": "FAILED",
                        "error": str(e),
                    })
                finally:
                    # 3. Stop background traffic
                    self.traffic_daemon.stop()

                # Save incremental progress
                try:
                    import json
                    prog_file = Path("datasets/reports/campaign_progress.json")
                    prog_file.parent.mkdir(parents=True, exist_ok=True)
                    prog_data = {
                        "campaign_start_utc": campaign_start,
                        "last_updated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                        "total_planned": len(self.config_paths) * self.repetitions,
                        "completed_count": len(results),
                        "successful_count": sum(1 for r in results if r.get("status") == "COMPLETED"),
                        "runs": results,
                    }
                    with prog_file.open("w", encoding="utf-8") as pf:
                        json.dump(prog_data, pf, indent=2)
                except Exception as err:
                    print(f"  [WARN] Failed to write progress file: {err}", flush=True)

                # 4. Inter-experiment quench cooldown
                if rep < self.repetitions or cfg_path != self.config_paths[-1]:
                    print(f"  Cooling down for {self.quench_seconds}s to stabilize telemetry...", flush=True)
                    time.sleep(self.quench_seconds)

        campaign_end = datetime.datetime.now(datetime.timezone.utc).isoformat()
        return {
            "campaign_start_utc": campaign_start,
            "campaign_end_utc": campaign_end,
            "total_executed": len(results),
            "successful_completed": sum(1 for r in results if r.get("status") == "COMPLETED"),
            "cleanup_failures": sum(1 for r in results if not r.get("cleanup_succeeded", True)),
            "runs": results,
        }

