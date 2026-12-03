"""Safety tests enforcing allowlists, execution gates, watchdogs, and secret scrubbing."""

import time
from pathlib import Path
import pytest
from fault_injector.core.config import ExperimentConfig, FaultType
from fault_injector.core.safety import SafetyGuard, SafetyViolationError
from fault_injector.core.ground_truth import GroundTruthRecorder
from fault_injector.core.controller import ExperimentController
from fault_injector.adapters.base import FaultAdapter


class MockFaultAdapter(FaultAdapter):
    """Safe mock adapter for testing safety logic without Docker dependencies."""

    def __init__(self, config: ExperimentConfig) -> None:
        super().__init__(config)
        self.activated = False
        self.terminated = False
        self.cleaned_up = False
        self.emergency_cleaned = False

    def verify_preconditions(self) -> bool:
        return True

    def activate(self) -> bool:
        self.activated = True
        return True

    def terminate(self) -> bool:
        self.terminated = True
        return True

    def verify_cleanup(self) -> bool:
        self.cleaned_up = True
        return True

    def emergency_cleanup(self) -> bool:
        self.emergency_cleaned = True
        return True

    def get_status(self):
        return {"mock": True}


def test_dry_run_never_activates_adapter(monkeypatch):
    cfg = ExperimentConfig(
        scenario_id="SCN_TEST_DRY_RUN",
        fault_type=FaultType.SERVICE_CRASH,
        target_service="web-service",
    )
    adapter = MockFaultAdapter(cfg)
    ctrl = ExperimentController(cfg, adapter)
    monkeypatch.setattr(ctrl.safety, "verify_local_environment", lambda: {"docker_alive": True})

    plan = ctrl.dry_run()
    assert plan["dry_run"] is True
    assert adapter.activated is False
    assert adapter.terminated is False


def test_execution_requires_confirmation():
    cfg = ExperimentConfig(
        scenario_id="SCN_TEST_GATE",
        fault_type=FaultType.SERVICE_CRASH,
        target_service="web-service",
    )
    adapter = MockFaultAdapter(cfg)
    ctrl = ExperimentController(cfg, adapter)

    with pytest.raises(SafetyViolationError) as exc_info:
        ctrl.execute(confirm_local_dev=False)
    assert "--confirm-local-dev" in str(exc_info.value)
    assert adapter.activated is False


def test_secret_scrubbing():
    metadata = {
        "service": "postgres",
        "POSTGRES_PASSWORD": "super_secret_password_123",
        "nested": {
            "api_token": "bearer_abc_secret",
            "normal_field": "12345",
        },
        "items": [
            {"auth_key": "secret_key_val", "name": "public_name"}
        ]
    }
    sanitized = SafetyGuard.sanitize_metadata(metadata)
    assert sanitized["POSTGRES_PASSWORD"] == "[REDACTED]"
    assert sanitized["nested"]["api_token"] == "[REDACTED]"
    assert sanitized["nested"]["normal_field"] == "12345"
    assert sanitized["items"][0]["auth_key"] == "[REDACTED]"
    assert sanitized["items"][0]["name"] == "public_name"


def test_watchdog_cleanup_trigger():
    cfg = ExperimentConfig(
        scenario_id="SCN_TEST_WATCHDOG",
        fault_type=FaultType.SERVICE_CRASH,
        target_service="web-service",
    )
    guard = SafetyGuard(cfg)
    emergency_called = []

    def emergency_handler():
        emergency_called.append(True)

    # Short 0.1s watchdog
    guard.start_watchdog(0.1, emergency_handler)
    time.sleep(0.2)
    assert len(emergency_called) == 1
    guard.cancel_watchdog()


def test_incomplete_experiment_detection(tmp_path: Path):
    # Create an unclosed journal file
    rec = GroundTruthRecorder("exp_unclosed_001", journal_dir=tmp_path)
    rec.log_event("experiment_created")
    rec.log_event("fault_confirmed_active")
    # Never log experiment_completed or cleanup_verified

    incomplete = GroundTruthRecorder.find_incomplete_experiments(journal_dir=tmp_path)
    assert len(incomplete) == 1
    assert incomplete[0]["experiment_id"] == "exp_unclosed_001"
    assert incomplete[0]["cleanup_verified"] is False
