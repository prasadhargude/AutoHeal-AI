"""Experiment Lifecycle Controller.

Supervises preflight verification, baseline observation, safe fault injection,
target restoration, ground-truth logging, and manifest generation.
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Dict, Optional
from fault_injector.core.config import ExperimentConfig
from fault_injector.core.state_machine import ExperimentState, StateMachine
from fault_injector.core.safety import SafetyGuard, SafetyViolationError
from fault_injector.core.ground_truth import GroundTruthRecorder, ExperimentManifest
from fault_injector.adapters.base import FaultAdapter


class ExperimentController:
    """Coordinates the end-to-end execution of a controlled fault injection experiment."""

    def __init__(self, config: ExperimentConfig, adapter: FaultAdapter, experiment_id: Optional[str] = None) -> None:
        self.config = config
        self.adapter = adapter
        self.experiment_id = experiment_id or f"exp_{config.scenario_id.lower()}_{uuid.uuid4().hex[:8]}"
        self.state_machine = StateMachine()
        self.safety = SafetyGuard(config)
        self.recorder = GroundTruthRecorder(self.experiment_id)
        self.manifest: Optional[ExperimentManifest] = None

    def dry_run(self) -> Dict[str, Any]:
        """Performs a non-destructive dry-run preview of the experiment."""
        self.safety.validate_policy(execute=False, confirm_local_dev=False)
        env_status = self.safety.verify_local_environment()
        preconditions_met = self.adapter.verify_preconditions()

        plan = {
            "experiment_id": self.experiment_id,
            "dry_run": True,
            "scenario_id": self.config.scenario_id,
            "fault_type": self.config.fault_type.value,
            "target_service": self.config.target_service,
            "expected_root_cause_service": self.config.expected_root_cause_service,
            "expected_affected_services": self.config.expected_affected_services,
            "configured_duration_seconds": self.config.duration_seconds,
            "baseline_duration_seconds": self.config.baseline_duration_seconds,
            "post_fault_observation_seconds": self.config.post_fault_observation_seconds,
            "fault_parameters": self.config.fault_parameters,
            "config_hash": self.config.config_hash(),
            "environment_status": env_status,
            "preconditions_met": preconditions_met,
            "safety_profile": self.config.safety_profile.value,
            "telemetry_sources": self.config.telemetry_sources,
        }
        return plan

    def execute(self, confirm_local_dev: bool = False, sleep_fn=time.sleep) -> ExperimentManifest:
        """Executes the approved experiment through all lifecycle phases."""
        self.safety.validate_policy(execute=True, confirm_local_dev=confirm_local_dev)
        created_at_utc = GroundTruthRecorder.now_utc_iso()
        git_rev = GroundTruthRecorder.get_git_revision()

        self.manifest = ExperimentManifest(
            experiment_id=self.experiment_id,
            scenario_id=self.config.scenario_id,
            fault_type=self.config.fault_type.value,
            target_service=self.config.target_service,
            expected_root_cause_service=self.config.expected_root_cause_service or self.config.target_service,
            expected_affected_services=self.config.expected_affected_services,
            created_at_utc=created_at_utc,
            configured_duration_seconds=self.config.duration_seconds,
            config_hash=self.config.config_hash(),
            code_revision=git_rev,
            parameters=self.config.fault_parameters,
            status=self.state_machine.current_state.value,
        )

        # 1. Authoritative Journal Start
        self.recorder.log_event("experiment_created", {
            "scenario_id": self.config.scenario_id,
            "config_hash": self.config.config_hash(),
        })

        try:
            # 2. Preflight
            self.state_machine.transition_to(ExperimentState.PREFLIGHT)
            self.safety.verify_local_environment()
            preconditions = self.adapter.verify_preconditions()
            if not preconditions:
                raise RuntimeError(f"Preconditions failed for scenario {self.config.scenario_id}")
            self.recorder.log_event("preflight_passed")

            # 3. Baseline observation
            self.state_machine.transition_to(ExperimentState.BASELINE)
            self.manifest.baseline_started_at_utc = GroundTruthRecorder.now_utc_iso()
            self.recorder.log_event("baseline_started", {"duration_seconds": self.config.baseline_duration_seconds})
            sleep_fn(self.config.baseline_duration_seconds)
            self.recorder.log_event("baseline_completed")

            # 4. Injecting
            self.state_machine.transition_to(ExperimentState.INJECTING)
            self.manifest.injection_requested_at_utc = GroundTruthRecorder.now_utc_iso()
            self.recorder.log_event("injection_requested", {"target": self.config.target_service})

            # Arm watchdog
            watchdog_deadline = self.config.duration_seconds + 15.0
            self.safety.start_watchdog(watchdog_deadline, self.adapter.emergency_cleanup)

            # Activate fault
            activated = self.adapter.activate()
            if not activated:
                raise RuntimeError(f"Adapter failed to activate fault on {self.config.target_service}")
            self.manifest.injection_succeeded = True

            # 5. Fault Active
            self.state_machine.transition_to(ExperimentState.FAULT_ACTIVE)
            self.manifest.fault_started_at_utc = GroundTruthRecorder.now_utc_iso()
            self.recorder.record_fault_start()

            # Active fault interval
            sleep_fn(self.config.duration_seconds)

            # 6. Fault Termination
            terminated = self.adapter.terminate()
            observed_dur = self.recorder.record_fault_end()
            self.manifest.fault_ended_at_utc = GroundTruthRecorder.now_utc_iso()
            self.manifest.observed_duration_seconds = round(observed_dur, 3)
            self.safety.cancel_watchdog()

            if not terminated:
                raise RuntimeError(f"Adapter failed to cleanly terminate fault on {self.config.target_service}")

            # 7. Post-Fault Observation & Restoration
            self.state_machine.transition_to(ExperimentState.POST_FAULT_OBSERVATION)
            self.manifest.post_fault_started_at_utc = GroundTruthRecorder.now_utc_iso()
            self.recorder.log_event("post_fault_started", {"observation_seconds": self.config.post_fault_observation_seconds})

            cleanup_ok = self.adapter.verify_cleanup()
            self.manifest.cleanup_succeeded = cleanup_ok
            if not cleanup_ok:
                raise RuntimeError(f"Target {self.config.target_service} failed post-fault cleanup verification")
            self.recorder.log_event("cleanup_verified")

            sleep_fn(self.config.post_fault_observation_seconds)
            self.recorder.log_event("post_fault_completed")

            # 8. Telemetry Collection
            try:
                from fault_injector.telemetry.collector import TelemetryOrchestrator
                orchestrator = TelemetryOrchestrator()
                tel_res = orchestrator.collect(
                    experiment_id=self.experiment_id,
                    start_utc_iso=self.manifest.baseline_started_at_utc or self.manifest.created_at_utc,
                    end_utc_iso=GroundTruthRecorder.now_utc_iso(),
                )
                self.manifest.telemetry_complete = tel_res.get("telemetry_complete", False)
                self.recorder.log_event("telemetry_collected", tel_res)
            except Exception as tel_err:
                self.manifest.telemetry_complete = False
                self.recorder.log_event("telemetry_failed", {"error": str(tel_err)})

            # 9. Validating & Dataset Building
            self.state_machine.transition_to(ExperimentState.VALIDATING)
            self.manifest.completed_at_utc = GroundTruthRecorder.now_utc_iso()
            self.manifest.status = ExperimentState.COMPLETED.value
            self.state_machine.transition_to(ExperimentState.COMPLETED)
            self.recorder.log_event("experiment_completed")
            self.recorder.save_manifest(self.manifest)

            # Build dataset if telemetry was collected
            try:
                from fault_injector.dataset.builder import DatasetBuilder
                builder = DatasetBuilder()
                builder.build_for_experiment(self.experiment_id)
            except Exception as b_err:
                self.recorder.log_event("dataset_build_warning", {"error": str(b_err)})

        except Exception as e:
            # Emergency cleanup in finally-style
            self.safety.cancel_watchdog()
            try:
                self.adapter.emergency_cleanup()
                self.manifest.cleanup_succeeded = self.adapter.verify_cleanup()
            except Exception:
                self.manifest.cleanup_succeeded = False

            self.recorder.log_event("experiment_failed", {"error": str(e)})
            if self.manifest.cleanup_succeeded:
                self.manifest.status = ExperimentState.FAILED.value
                try:
                    self.state_machine.transition_to(ExperimentState.FAILED)
                except Exception:
                    pass
            else:
                self.manifest.status = ExperimentState.CLEANUP_REQUIRED.value
                try:
                    self.state_machine.transition_to(ExperimentState.CLEANUP_REQUIRED)
                except Exception:
                    pass
            self.manifest.quality_status = "REJECTED"
            self.manifest.quality_reasons.append(f"Execution error: {str(e)}")
            self.recorder.save_manifest(self.manifest)
            raise

        self.recorder.save_manifest(self.manifest)
        return self.manifest
