"""Regression and Safety Tests for Action Taxonomy & Fault Label Gating (Phase A: A1).

Verifies:
1. Fault label 'TRAFFIC_OVERLOAD' (untrained class) is rejected at Gate 0 and blocked.
2. Completely unknown / arbitrary fault labels are rejected at Gate 0 and blocked.
3. Supported fault classes ('DATABASE_UNAVAILABLE', 'SERVICE_CRASH', 'NORMAL') pass Gate 0.
4. Unsupported action/target combinations are blocked by ActionRegistry via PolicyEngine.
5. Permitted actions (e.g. RESTART_CONTAINER on web-service) succeed and remain intact.
"""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any, Dict
import pytest

from recovery_controller.contracts import (
    IncidentLifecycleState,
    RecoveryActionType,
)
from recovery_controller.intake import IncidentContext
from recovery_controller.orchestrator import IncidentInferenceSummary
from recovery_controller.policy import (
    RecoveryPolicyEngine,
    SUPPORTED_FAULT_CLASSES,
)
from recovery_controller.registry import ActionRegistry, RegistrySecurityViolation


def _build_dummy_inference(
    predicted_fault: str,
    top1_root_cause: str = "web-service",
    is_anomaly: bool = True,
    confidence: float = 0.95,
) -> IncidentInferenceSummary:
    """Helper to construct an IncidentInferenceSummary with specified fault and root cause."""
    return IncidentInferenceSummary(
        timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        is_anomaly=is_anomaly,
        anomaly_score=-0.25,
        anomaly_threshold=0.4784,
        detector_version="v1.0.0",
        predicted_fault=predicted_fault,
        fault_confidence=confidence,
        fault_probabilities={predicted_fault: confidence},
        classifier_version="v1.0.0",
        top1_root_cause=top1_root_cause,
        ranked_candidates=[top1_root_cause, "ai-service", "postgres", "api-gateway"],
        candidate_scores={top1_root_cause: 0.9, "ai-service": 0.05, "postgres": 0.03, "api-gateway": 0.02},
        ranker_confidence_margin=0.85,
        ranker_version="v1.0.0",
        is_contradictory=False,
        contradiction_reasons=[],
        evidence_signals=["web_availability", "web_cpu_utilization"],
        telemetry_gaps=[],
    )


def _build_dummy_incident(incident_id: str = "inc_test_tax_01") -> IncidentContext:
    """Helper to construct an IncidentContext."""
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    return IncidentContext(
        incident_id=incident_id,
        created_at_utc=now_iso,
        last_seen_utc=now_iso,
        seen_window_signatures=set(),
    )


def test_supported_fault_classes_definition():
    """Verify SUPPORTED_FAULT_CLASSES contains only trained Phase 5.2 classes."""
    assert "DATABASE_UNAVAILABLE" in SUPPORTED_FAULT_CLASSES
    assert "SERVICE_CRASH" in SUPPORTED_FAULT_CLASSES
    assert "NORMAL" in SUPPORTED_FAULT_CLASSES
    # TRAFFIC_OVERLOAD must strictly NOT be supported
    assert "TRAFFIC_OVERLOAD" not in SUPPORTED_FAULT_CLASSES
    assert "NETWORK_PARTITION" not in SUPPORTED_FAULT_CLASSES


def test_traffic_overload_blocked_at_gate_0():
    """Verify that TRAFFIC_OVERLOAD fault label is blocked at Gate 0 with no action proposed."""
    engine = RecoveryPolicyEngine()
    incident = _build_dummy_incident()
    inference = _build_dummy_inference(predicted_fault="TRAFFIC_OVERLOAD", top1_root_cause="web-service")
    window: Dict[str, Any] = {"web_availability": 0.0, "gw_http_5xx_rate": 0.5}

    result = engine.evaluate_incident(incident, inference, window)

    assert result.is_approved is False
    assert result.outcome == "BLOCKED"
    assert "TRAFFIC_OVERLOAD" in result.risk_reason
    assert "not in the set of labels supported by the trained Phase 5.2 classifier" in result.risk_reason
    assert result.proposed_action is None
    assert result.target_service is None


def test_unknown_arbitrary_fault_label_blocked_at_gate_0():
    """Verify that any unrecognized/arbitrary fault label is blocked at Gate 0."""
    engine = RecoveryPolicyEngine()
    incident = _build_dummy_incident()
    inference = _build_dummy_inference(predicted_fault="RANDOM_CHAOS_EVENT", top1_root_cause="postgres")
    window: Dict[str, Any] = {"web_availability": 1.0}

    result = engine.evaluate_incident(incident, inference, window)

    assert result.is_approved is False
    assert result.outcome == "BLOCKED"
    assert "RANDOM_CHAOS_EVENT" in result.risk_reason
    assert result.proposed_action is None


def test_supported_service_crash_approved():
    """Verify that valid SERVICE_CRASH on web-service passes policy and is approved."""
    engine = RecoveryPolicyEngine()
    incident = _build_dummy_incident()
    inference = _build_dummy_inference(predicted_fault="SERVICE_CRASH", top1_root_cause="web-service")
    window: Dict[str, Any] = {"web_availability": 0.0, "gw_http_5xx_rate": 0.5}

    result = engine.evaluate_incident(incident, inference, window)

    assert result.is_approved is True
    assert result.outcome == "APPROVED"
    assert result.proposed_action == RecoveryActionType.RESTART_CONTAINER
    assert result.target_service == "web-service"


def test_supported_database_unavailable_blocks_protected_postgres_and_allows_web_service():
    """Verify DATABASE_UNAVAILABLE blocks protected 'postgres' target and permits allowlisted 'web-service'."""
    engine = RecoveryPolicyEngine()
    incident = _build_dummy_incident()
    window: Dict[str, Any] = {"web_error_log_count": 5.0, "gw_http_5xx_rate": 0.2}

    pg_inference = _build_dummy_inference(predicted_fault="DATABASE_UNAVAILABLE", top1_root_cause="postgres")
    pg_result = engine.evaluate_incident(incident, pg_inference, window)
    assert pg_result.is_approved is False
    assert pg_result.outcome == "BLOCKED"
    assert pg_result.proposed_action is None
    assert "protected" in pg_result.risk_reason.lower()

    web_inference = _build_dummy_inference(predicted_fault="DATABASE_UNAVAILABLE", top1_root_cause="web-service")
    web_result = engine.evaluate_incident(incident, web_inference, window)
    assert web_result.is_approved is True
    assert web_result.outcome == "APPROVED"
    assert web_result.proposed_action == RecoveryActionType.RESTART_CONTAINER
    assert web_result.target_service == "web-service"


def test_action_registry_rejects_incompatible_combinations():
    """Verify that ActionRegistry rejects unallowlisted or incompatible action-target pairs."""
    # FLUSH_CONNECTION_POOL on ai-service is not permitted (only web-service)
    with pytest.raises(RegistrySecurityViolation) as exc_info:
        ActionRegistry.validate_action_target(RecoveryActionType.FLUSH_CONNECTION_POOL, "ai-service")
    assert "Incompatible action" in str(exc_info.value)

    # CIRCUIT_BREAKER_ISOLATION on postgres is not permitted (only api-gateway)
    with pytest.raises(RegistrySecurityViolation):
        ActionRegistry.validate_action_target(RecoveryActionType.CIRCUIT_BREAKER_ISOLATION, "postgres")

    # Any action on protected infrastructure is rejected
    with pytest.raises(RegistrySecurityViolation) as exc_info:
        ActionRegistry.validate_action_target(RecoveryActionType.RESTART_CONTAINER, "prometheus")
    assert "protected observability/control/database infrastructure" in str(exc_info.value)
