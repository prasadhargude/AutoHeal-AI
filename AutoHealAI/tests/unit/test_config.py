"""Unit tests for ExperimentConfig validation and bounds enforcement."""

import pytest
from pydantic import ValidationError
from fault_injector.core.config import ExperimentConfig, FaultType, SafetyProfile


def test_valid_config_creation():
    cfg = ExperimentConfig(
        scenario_id="SCN_TEST_VALID",
        fault_type=FaultType.SERVICE_CRASH,
        target_service="web-service",
        duration_seconds=20.0,
        baseline_duration_seconds=15.0,
        post_fault_observation_seconds=15.0,
    )
    assert cfg.scenario_id == "SCN_TEST_VALID"
    assert cfg.target_service == "web-service"
    assert cfg.expected_root_cause_service == "web-service"  # auto-defaulted
    assert len(cfg.config_hash()) == 16


def test_invalid_target_rejected():
    with pytest.raises(ValidationError) as exc_info:
        ExperimentConfig(
            scenario_id="SCN_TEST_INVALID",
            fault_type=FaultType.SERVICE_CRASH,
            target_service="unknown-untrusted-service",
        )
    assert "not in allowlist" in str(exc_info.value)


def test_protected_service_rejected():
    with pytest.raises(ValidationError) as exc_info:
        ExperimentConfig(
            scenario_id="SCN_TEST_PROMETHEUS",
            fault_type=FaultType.SERVICE_CRASH,
            target_service="prometheus",
        )
    assert "not in allowlist" in str(exc_info.value)


def test_duration_bounds_rejection():
    # Below minimum (5s)
    with pytest.raises(ValidationError):
        ExperimentConfig(
            scenario_id="SCN_TEST_TOO_SHORT",
            fault_type=FaultType.SERVICE_CRASH,
            target_service="web-service",
            duration_seconds=2.0,
        )

    # Above maximum (120s)
    with pytest.raises(ValidationError):
        ExperimentConfig(
            scenario_id="SCN_TEST_TOO_LONG",
            fault_type=FaultType.SERVICE_CRASH,
            target_service="web-service",
            duration_seconds=300.0,
        )


def test_config_hash_determinism():
    cfg1 = ExperimentConfig(
        scenario_id="SCN_TEST_HASH",
        fault_type=FaultType.CPU_OVERLOAD,
        target_service="dedicated-worker",
        duration_seconds=25.0,
    )
    cfg2 = ExperimentConfig(
        scenario_id="SCN_TEST_HASH",
        fault_type=FaultType.CPU_OVERLOAD,
        target_service="dedicated-worker",
        duration_seconds=25.0,
    )
    assert cfg1.config_hash() == cfg2.config_hash()
