"""Unit and Integration Tests for Phase 6.1 Safe Recovery Controller.

Validates:
1. Incident lifecycle state machine transitions & rejection of invalid transitions.
2. Action registry allowlists, target validation, and protected infrastructure rejection.
3. Dry-run guarantees: strictly no infrastructure-changing actuators are called.
4. Policy cooldowns, idempotency, debouncing, and bounded retry budget escalation.
5. Contradictory, malformed, and low-confidence model output handling.
6. Observability boundaries: PostgreSQL missingness and uninstrumented worker handling.
7. Audit log append-only format and automatic secret/credential scrubbing.
8. Verification evaluation, grace periods, symptom clearing, and timeout escalation.
9. Preservation of existing Phase 5 ML model artifacts.
"""

from __future__ import annotations

import datetime
from pathlib import Path
import subprocess
import tempfile
from typing import Any, Dict
from unittest.mock import MagicMock, patch
import pytest

from recovery_controller.contracts import (
    IncidentLifecycleState,
    IncidentStateMachine,
    IllegalLifecycleTransitionError,
    RecoveryActionType,
    RecoveryActionStatus,
    RecoveryProposal,
)
from recovery_controller.registry import ActionRegistry, RegistrySecurityViolation
from recovery_controller.orchestrator import ModelOrchestrator, IncidentInferenceSummary
from recovery_controller.intake import IncidentCorrelator, IncidentContext
from recovery_controller.policy import RecoveryPolicyEngine, PolicyEvaluationResult
from recovery_controller.executor import DryRunActionExecutor, DryRunExecutionResult, DryRunPhaseViolationError
from recovery_controller.verification import RecoveryVerifier, VerificationEvaluationResult
from recovery_controller.audit import RecoveryAuditLogger
from recovery_controller.controller import RecoveryController, IncidentReport


# -----------------------------------------------------------------------------
# Fixtures
# -----------------------------------------------------------------------------

@pytest.fixture
def nominal_window() -> Dict[str, Any]:
    """Nominal system telemetry window."""
    return {
        "gw_availability": 1.0,
        "gw_request_rate": 5.0,
        "gw_http_5xx_rate": 0.0,
        "gw_cpu_utilization": 0.05,
        "gw_process_memory_rss_bytes": 90000000.0,
        "gw_trace_span_count": 10.0,
        "gw_error_log_count": 0.0,
        "web_availability": 1.0,
        "web_request_rate": 4.0,
        "web_http_5xx_rate": 0.0,
        "web_cpu_utilization": 0.03,
        "web_process_memory_rss_bytes": 140000000.0,
        "web_trace_span_count": 0.0,
        "web_error_log_count": 0.0,
        "ai_availability": 1.0,
        "ai_request_rate": 2.0,
        "ai_http_5xx_rate": 0.0,
        "ai_cpu_utilization": 0.015,
        "ai_process_memory_rss_bytes": 65000000.0,
        "ai_trace_span_count": 0.0,
        "ai_error_log_count": 0.0,
        "pg_trace_span_count": 0.0,
        "pg_error_log_count": 0.0,
    }


@pytest.fixture
def web_crash_window() -> Dict[str, Any]:
    """Telemetry window for an active web-service crash (derived from genuine dataset episode)."""
    return {
        "gw_availability": 1.0,
        "gw_request_rate": 0.4,
        "gw_http_5xx_rate": 0.4,
        "gw_cpu_utilization": 0.017,
        "gw_process_memory_rss_bytes": 91865088.0,
        "gw_trace_span_count": 0.0,
        "gw_error_log_count": 0.0,
        "web_availability": 0.0,
        "web_request_rate": 0.0,
        "web_http_5xx_rate": 0.0,
        "web_cpu_utilization": 0.0,
        "web_process_memory_rss_bytes": 0.0,
        "web_trace_span_count": 0.0,
        "web_error_log_count": 0.0,
        "ai_availability": 1.0,
        "ai_request_rate": 0.8,
        "ai_http_5xx_rate": 0.0,
        "ai_cpu_utilization": 0.006,
        "ai_process_memory_rss_bytes": 67514368.0,
        "ai_trace_span_count": 0.0,
        "ai_error_log_count": 0.0,
        "pg_trace_span_count": 0.0,
        "pg_error_log_count": 0.0,
    }


@pytest.fixture
def db_outage_window() -> Dict[str, Any]:
    """Telemetry window for a PostgreSQL outage."""
    return {
        "gw_availability": 1.0,
        "gw_request_rate": 5.2,
        "gw_http_5xx_rate": 0.60,
        "gw_cpu_utilization": 0.07,
        "gw_process_memory_rss_bytes": 92000000.0,
        "gw_trace_span_count": 15.0,
        "gw_error_log_count": 6.0,
        "web_availability": 1.0,  # Java service is UP, but DB connection pool fails
        "web_request_rate": 3.8,
        "web_http_5xx_rate": 0.55,
        "web_cpu_utilization": 0.04,
        "web_process_memory_rss_bytes": 145000000.0,
        "web_trace_span_count": 0.0,
        "web_error_log_count": 12.0,  # HikariCP connection pool timeout errors
        "ai_availability": 1.0,
        "ai_request_rate": 1.8,
        "ai_http_5xx_rate": 0.0,
        "ai_cpu_utilization": 0.012,
        "ai_process_memory_rss_bytes": 65000000.0,
        "ai_trace_span_count": 0.0,
        "ai_error_log_count": 0.0,
        "pg_trace_span_count": 0.0,
        "pg_error_log_count": 5.0,
    }


# -----------------------------------------------------------------------------
# 1. Lifecycle State Machine Tests
# -----------------------------------------------------------------------------

def test_incident_lifecycle_valid_transitions():
    """Verify legal lifecycle progression from DETECTED through RESOLVED."""
    sm = IncidentStateMachine("inc_test_001")
    assert sm.current_state == IncidentLifecycleState.DETECTED

    sm.transition_to(IncidentLifecycleState.DIAGNOSED, "Fault classified")
    assert sm.current_state == IncidentLifecycleState.DIAGNOSED

    sm.transition_to(IncidentLifecycleState.ROOT_CAUSE_RANKED, "Root cause ranked")
    assert sm.current_state == IncidentLifecycleState.ROOT_CAUSE_RANKED

    sm.transition_to(IncidentLifecycleState.POLICY_EVALUATION, "Submitting to policy")
    assert sm.current_state == IncidentLifecycleState.POLICY_EVALUATION

    sm.transition_to(IncidentLifecycleState.ACTION_PROPOSED, "Action proposed")
    assert sm.current_state == IncidentLifecycleState.ACTION_PROPOSED

    sm.transition_to(IncidentLifecycleState.DRY_RUN, "Dry run execution")
    assert sm.current_state == IncidentLifecycleState.DRY_RUN

    sm.transition_to(IncidentLifecycleState.VERIFICATION, "Observation window")
    assert sm.current_state == IncidentLifecycleState.VERIFICATION

    sm.transition_to(IncidentLifecycleState.RESOLVED, "Symptom cleared")
    assert sm.current_state == IncidentLifecycleState.RESOLVED


def test_incident_lifecycle_invalid_transitions():
    """Verify that illegal state transitions raise IllegalLifecycleTransitionError."""
    sm = IncidentStateMachine("inc_test_002")

    # Cannot jump from DETECTED straight to DRY_RUN
    with pytest.raises(IllegalLifecycleTransitionError):
        sm.transition_to(IncidentLifecycleState.DRY_RUN)

    # Cannot jump from DETECTED straight to ACTION_PROPOSED
    with pytest.raises(IllegalLifecycleTransitionError):
        sm.transition_to(IncidentLifecycleState.ACTION_PROPOSED)

    # Move to terminal RESOLVED
    sm.transition_to(IncidentLifecycleState.RESOLVED, "Nominal baseline")
    assert sm.current_state == IncidentLifecycleState.RESOLVED

    # Cannot transition out of terminal state
    with pytest.raises(IllegalLifecycleTransitionError):
        sm.transition_to(IncidentLifecycleState.DETECTED)


# -----------------------------------------------------------------------------
# 2. Action Registry & Target Allowlists
# -----------------------------------------------------------------------------

def test_action_registry_allowlist_validation():
    """Verify that permitted actions and targets pass, and invalid combinations fail."""
    # Permitted actions
    ActionRegistry.validate_action_target(RecoveryActionType.RESTART_CONTAINER, "web-service")
    ActionRegistry.validate_action_target(RecoveryActionType.RESTART_CONTAINER, "ai-service")
    ActionRegistry.validate_action_target(RecoveryActionType.FLUSH_CONNECTION_POOL, "web-service")
    ActionRegistry.validate_action_target(RecoveryActionType.CIRCUIT_BREAKER_ISOLATION, "api-gateway")

    # Incompatible action on target
    with pytest.raises(RegistrySecurityViolation):
        ActionRegistry.validate_action_target(RecoveryActionType.FLUSH_CONNECTION_POOL, "ai-service")

    # Protected infrastructure (including PostgreSQL) must be rejected
    with pytest.raises(RegistrySecurityViolation):
        ActionRegistry.validate_action_target(RecoveryActionType.RESTART_CONTAINER, "postgres")

    with pytest.raises(RegistrySecurityViolation):
        ActionRegistry.validate_action_target(RecoveryActionType.RESTART_CONTAINER, "prometheus")

    with pytest.raises(RegistrySecurityViolation):
        ActionRegistry.validate_action_target(RecoveryActionType.RESTART_CONTAINER, "grafana")

    with pytest.raises(RegistrySecurityViolation):
        ActionRegistry.validate_action_target(RecoveryActionType.RESTART_CONTAINER, "tempo")

    # Command injection or invalid identifiers must be rejected
    with pytest.raises(RegistrySecurityViolation):
        ActionRegistry.validate_action_target(RecoveryActionType.RESTART_CONTAINER, "web-service; rm -rf /")


# -----------------------------------------------------------------------------
# 3. Dry-Run Guarantees & Actuator Isolation Test
# -----------------------------------------------------------------------------

def test_dry_run_guarantee_fails_if_actuator_called(nominal_window):
    """FAIL-TEST: Asserts that DryRunActionExecutor and Controller NEVER invoke any subprocess or actuator."""
    with tempfile.TemporaryDirectory() as tmpdir:
        controller = RecoveryController(dry_run=True, audit_log_dir=Path(tmpdir))

        # Mock subprocess.run, subprocess.Popen, os.system to ensure they are NEVER invoked
        with patch("subprocess.run") as mock_subproc_run, \
             patch("subprocess.Popen") as mock_subproc_popen, \
             patch("os.system") as mock_os_system:

            # Execute dry-run action
            proposal = RecoveryProposal(
                proposal_id="prop_test_001",
                incident_id="inc_test_001",
                timestamp_utc="2026-10-20T12:00:00Z",
                affected_service="web-service",
                candidate_services=["web-service", "ai-service", "postgres", "api-gateway"],
                anomaly_score=-0.25,
                detector_version="v1.0.0",
                predicted_fault="SERVICE_CRASH",
                fault_confidence=0.95,
                classifier_version="v1.0.0",
                root_cause_service="web-service",
                root_cause_scores={"web-service": 0.98, "ai-service": 0.01, "postgres": 0.01, "api-gateway": 0.0},
                ranker_version="v1.0.0",
                evidence_used=["web_availability"],
                telemetry_gaps=[],
                proposed_action=RecoveryActionType.RESTART_CONTAINER,
                target_service="web-service",
                policy_outcome="APPROVED",
                policy_risk_reason="Policy passed",
                approval_state="AUTO_APPROVED_DRY_RUN",
                action_status=RecoveryActionStatus.PROPOSED,
            )

            res = controller.executor.execute_dry_run(proposal)
            assert res.execution_mode == "DRY_RUN"
            assert res.status == RecoveryActionStatus.DRY_RUN_COMPLETED

            # Crucial assertion: no real infrastructure actuator or shell execution was called
            mock_subproc_run.assert_not_called()
            mock_subproc_popen.assert_not_called()
            mock_os_system.assert_not_called()


def test_dry_run_flag_strictly_mandated():
    """Verify that passing dry_run=False raises DryRunPhaseViolationError in Phase 6.1."""
    with pytest.raises(DryRunPhaseViolationError):
        DryRunActionExecutor(dry_run=False)


# -----------------------------------------------------------------------------
# 4. Policy Cooldowns, Idempotency, and Retry Budget Escalation
# -----------------------------------------------------------------------------

def test_recovery_policy_cooldown_enforcement():
    """Verify that consecutive recovery proposals on the same target are blocked by cooldown."""
    policy = RecoveryPolicyEngine(cooldown_seconds=60.0, max_retry_budget=2)
    inc = IncidentContext(
        incident_id="inc_cd_001",
        created_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        last_seen_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    )

    inference = IncidentInferenceSummary(
        timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        is_anomaly=True,
        anomaly_score=-0.25,
        anomaly_threshold=-0.12,
        detector_version="v1.0.0",
        predicted_fault="SERVICE_CRASH",
        fault_confidence=0.92,
        fault_probabilities={"SERVICE_CRASH": 0.92, "NORMAL": 0.05, "DATABASE_UNAVAILABLE": 0.03},
        classifier_version="v1.0.0",
        top1_root_cause="web-service",
        ranked_candidates=["web-service", "ai-service", "postgres", "api-gateway"],
        candidate_scores={"web-service": 0.95, "ai-service": 0.03, "postgres": 0.01, "api-gateway": 0.01},
        ranker_confidence_margin=0.92,
        ranker_version="v1.0.0",
        is_contradictory=False,
        contradiction_reasons=[],
        evidence_signals=["web_availability"],
        telemetry_gaps=[],
    )

    # First attempt: Approved
    res1 = policy.evaluate_incident(inc, inference, {})
    assert res1.is_approved is True
    assert res1.outcome == "APPROVED"

    # Mark action executed to start cooldown
    policy.record_action_executed("web-service")

    # Second immediate attempt: Blocked by cooldown
    res2 = policy.evaluate_incident(inc, inference, {})
    assert res2.is_approved is False
    assert res2.outcome == "BLOCKED"
    assert "cooldown" in res2.risk_reason.lower()


def test_recovery_policy_retry_budget_exhaustion():
    """Verify that exceeding the retry budget escalates the incident."""
    policy = RecoveryPolicyEngine(cooldown_seconds=0.0, max_retry_budget=2)
    inc = IncidentContext(
        incident_id="inc_retry_001",
        created_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        last_seen_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        recovery_attempts=2,  # Budget already reached
    )

    inference = IncidentInferenceSummary(
        timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        is_anomaly=True,
        anomaly_score=-0.25,
        anomaly_threshold=-0.12,
        detector_version="v1.0.0",
        predicted_fault="SERVICE_CRASH",
        fault_confidence=0.90,
        fault_probabilities={"SERVICE_CRASH": 0.90, "NORMAL": 0.05, "DATABASE_UNAVAILABLE": 0.05},
        classifier_version="v1.0.0",
        top1_root_cause="web-service",
        ranked_candidates=["web-service", "ai-service", "postgres", "api-gateway"],
        candidate_scores={"web-service": 0.95, "ai-service": 0.03, "postgres": 0.01, "api-gateway": 0.01},
        ranker_confidence_margin=0.92,
        ranker_version="v1.0.0",
        is_contradictory=False,
        contradiction_reasons=[],
        evidence_signals=["web_availability"],
        telemetry_gaps=[],
    )

    res = policy.evaluate_incident(inc, inference, {})
    assert res.is_approved is False
    assert res.outcome == "ESCALATED"
    assert "budget exhausted" in res.risk_reason.lower()


# -----------------------------------------------------------------------------
# 5. Contradictory & Low-Confidence Model Outputs
# -----------------------------------------------------------------------------

def test_contradictory_model_outputs_escalation():
    """Verify that contradictory model outputs (e.g. DB outage attributed to AI service) escalate."""
    policy = RecoveryPolicyEngine()
    inc = IncidentContext(
        incident_id="inc_contra_001",
        created_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        last_seen_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    )

    contra_inference = IncidentInferenceSummary(
        timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        is_anomaly=True,
        anomaly_score=-0.30,
        anomaly_threshold=-0.12,
        detector_version="v1.0.0",
        predicted_fault="DATABASE_UNAVAILABLE",
        fault_confidence=0.91,
        fault_probabilities={"DATABASE_UNAVAILABLE": 0.91, "NORMAL": 0.05, "SERVICE_CRASH": 0.04},
        classifier_version="v1.0.0",
        top1_root_cause="ai-service",  # Contradiction! DB outage cannot be ai-service
        ranked_candidates=["ai-service", "postgres", "web-service", "api-gateway"],
        candidate_scores={"ai-service": 0.85, "postgres": 0.10, "web-service": 0.03, "api-gateway": 0.02},
        ranker_confidence_margin=0.75,
        ranker_version="v1.0.0",
        is_contradictory=True,
        contradiction_reasons=["Fault diagnosed as DATABASE_UNAVAILABLE, but root-cause ranker assigned top-1 to ai-service."],
        evidence_signals=["gw_http_5xx_rate"],
        telemetry_gaps=[],
    )

    res = policy.evaluate_incident(inc, contra_inference, {})
    assert res.is_approved is False
    assert res.outcome == "ESCALATED"
    assert "contradictory" in res.risk_reason.lower()


def test_low_confidence_model_output_blocked():
    """Verify that low-confidence classification (< 0.65) is blocked."""
    policy = RecoveryPolicyEngine(min_classifier_confidence=0.65)
    inc = IncidentContext(
        incident_id="inc_low_conf_001",
        created_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        last_seen_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    )

    low_conf = IncidentInferenceSummary(
        timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        is_anomaly=True,
        anomaly_score=-0.15,
        anomaly_threshold=-0.12,
        detector_version="v1.0.0",
        predicted_fault="SERVICE_CRASH",
        fault_confidence=0.52,  # Low confidence
        fault_probabilities={"SERVICE_CRASH": 0.52, "NORMAL": 0.40, "DATABASE_UNAVAILABLE": 0.08},
        classifier_version="v1.0.0",
        top1_root_cause="web-service",
        ranked_candidates=["web-service", "ai-service", "postgres", "api-gateway"],
        candidate_scores={"web-service": 0.70, "ai-service": 0.15, "postgres": 0.10, "api-gateway": 0.05},
        ranker_confidence_margin=0.55,
        ranker_version="v1.0.0",
        is_contradictory=False,
        contradiction_reasons=[],
        evidence_signals=["gw_http_5xx_rate"],
        telemetry_gaps=[],
    )

    res = policy.evaluate_incident(inc, low_conf, {})
    assert res.is_approved is False
    assert res.outcome == "BLOCKED"
    assert "confidence" in res.risk_reason.lower()


# -----------------------------------------------------------------------------
# 6. Observability Boundaries Handling
# -----------------------------------------------------------------------------

def test_postgres_missingness_requires_relational_evidence():
    """Verify that PostgreSQL is permanently protected and blocked regardless of relational signals."""
    policy = RecoveryPolicyEngine()
    inc = IncidentContext(
        incident_id="inc_pg_001",
        created_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        last_seen_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    )

    pg_inference = IncidentInferenceSummary(
        timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        is_anomaly=True,
        anomaly_score=-0.28,
        anomaly_threshold=-0.12,
        detector_version="v1.0.0",
        predicted_fault="DATABASE_UNAVAILABLE",
        fault_confidence=0.94,
        fault_probabilities={"DATABASE_UNAVAILABLE": 0.94, "NORMAL": 0.03, "SERVICE_CRASH": 0.03},
        classifier_version="v1.0.0",
        top1_root_cause="postgres",
        ranked_candidates=["postgres", "web-service", "ai-service", "api-gateway"],
        candidate_scores={"postgres": 0.96, "web-service": 0.02, "ai-service": 0.01, "api-gateway": 0.01},
        ranker_confidence_margin=0.94,
        ranker_version="v1.0.0",
        is_contradictory=False,
        contradiction_reasons=[],
        evidence_signals=["gw_http_5xx_rate"],
        telemetry_gaps=[],
    )

    # Empty relational evidence -> strictly blocked by protected-target guard before approval
    empty_relational = {"web_error_log_count": 0.0, "pg_error_log_count": 0.0, "gw_http_5xx_rate": 0.0}
    res_blocked = policy.evaluate_incident(inc, pg_inference, empty_relational)
    assert res_blocked.is_approved is False
    assert res_blocked.outcome == "BLOCKED"
    assert res_blocked.proposed_action is None
    assert "protected" in res_blocked.risk_reason.lower()

    # Even with strong relational evidence, PostgreSQL remains permanently protected
    valid_relational = {"web_error_log_count": 8.0, "pg_error_log_count": 2.0, "gw_http_5xx_rate": 0.40}
    res_pg_denied = policy.evaluate_incident(inc, pg_inference, valid_relational)
    assert res_pg_denied.is_approved is False
    assert res_pg_denied.outcome == "BLOCKED"
    assert res_pg_denied.proposed_action is None
    assert res_pg_denied.target_service == "postgres"
    assert "protected" in res_pg_denied.risk_reason.lower()


def test_uninstrumented_dedicated_worker_blocked():
    """Verify that uninstrumented dedicated worker is strictly blocked from recovery proposals."""
    policy = RecoveryPolicyEngine()
    inc = IncidentContext(
        incident_id="inc_worker_001",
        created_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        last_seen_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    )

    worker_inference = IncidentInferenceSummary(
        timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        is_anomaly=True,
        anomaly_score=-0.20,
        anomaly_threshold=-0.12,
        detector_version="v1.0.0",
        predicted_fault="SERVICE_CRASH",
        fault_confidence=0.85,
        fault_probabilities={"SERVICE_CRASH": 0.85, "NORMAL": 0.10, "DATABASE_UNAVAILABLE": 0.05},
        classifier_version="v1.0.0",
        top1_root_cause="dedicated-worker",
        ranked_candidates=["dedicated-worker", "web-service", "ai-service", "postgres"],
        candidate_scores={"dedicated-worker": 0.88, "web-service": 0.06, "ai-service": 0.03, "postgres": 0.03},
        ranker_confidence_margin=0.82,
        ranker_version="v1.0.0",
        is_contradictory=False,
        contradiction_reasons=[],
        evidence_signals=[],
        telemetry_gaps=[],
    )

    res = policy.evaluate_incident(inc, worker_inference, {})
    assert res.is_approved is False
    assert res.outcome == "BLOCKED"
    assert "dedicated worker is an uninstrumented" in res.risk_reason.lower()


# -----------------------------------------------------------------------------
# 7. Audit Logging & Secret Sanitization
# -----------------------------------------------------------------------------

def test_audit_logger_append_only_and_secret_redaction():
    """Verify that audit logs are append-only JSONL records and sanitize sensitive credentials."""
    with tempfile.TemporaryDirectory() as tmpdir:
        logger = RecoveryAuditLogger(log_dir=Path(tmpdir), log_filename="test_audit.jsonl")

        sensitive_details = {
            "target": "web-service",
            "db_password": "super_secret_db_password_123",
            "auth_token": "bearer_jwt_token_xyz",
            "api_key": "secret_api_key_456",
            "nested": {
                "credential": "private_key_data",
                "safe_field": "public_metric_value",
            },
        }

        entry = logger.log_event(
            event_type="TEST_ACTION_EVENT",
            incident_id="inc_audit_001",
            lifecycle_state="ACTION_PROPOSED",
            details=sensitive_details,
        )

        # Verify entry returned is sanitized
        assert entry["details"]["db_password"] == "[REDACTED]"
        assert entry["details"]["auth_token"] == "[REDACTED]"
        assert entry["details"]["api_key"] == "[REDACTED]"
        assert entry["details"]["nested"]["credential"] == "[REDACTED]"
        assert entry["details"]["nested"]["safe_field"] == "public_metric_value"

        # Verify on-disk file was written
        events = logger.read_events("inc_audit_001")
        assert len(events) == 1
        assert events[0]["details"]["db_password"] == "[REDACTED]"


# -----------------------------------------------------------------------------
# 8. Recovery Verification & Timeout Escalation
# -----------------------------------------------------------------------------

def test_recovery_verification_grace_period_and_resolution():
    """Verify that verifier respects grace period, verifies nominal recovery, and escalates timeouts."""
    verifier = RecoveryVerifier(observation_window_seconds=30.0, startup_grace_period_seconds=10.0)

    proposal = RecoveryProposal(
        proposal_id="prop_v_001",
        incident_id="inc_v_001",
        timestamp_utc="2026-10-20T12:00:00Z",
        affected_service="web-service",
        candidate_services=["web-service", "ai-service", "postgres", "api-gateway"],
        anomaly_score=-0.25,
        detector_version="v1.0.0",
        predicted_fault="SERVICE_CRASH",
        fault_confidence=0.95,
        classifier_version="v1.0.0",
        root_cause_service="web-service",
        root_cause_scores={"web-service": 0.98},
        ranker_version="v1.0.0",
        evidence_used=[],
        telemetry_gaps=[],
        proposed_action=RecoveryActionType.RESTART_CONTAINER,
        target_service="web-service",
        policy_outcome="APPROVED",
        policy_risk_reason="Approved",
        approval_state="AUTO_APPROVED_DRY_RUN",
        action_status=RecoveryActionStatus.DRY_RUN_COMPLETED,
    )

    unhealthy_window = {"web_availability": 0.0, "web_http_5xx_rate": 0.4, "gw_http_5xx_rate": 0.3}
    healthy_window = {"web_availability": 1.0, "web_http_5xx_rate": 0.0, "gw_http_5xx_rate": 0.0}

    # Stage 1: Elapsed 5s (within 10s grace period)
    res_grace = verifier.evaluate_verification(proposal, unhealthy_window, elapsed_seconds_since_action=5.0)
    assert res_grace.is_verified is False
    assert res_grace.evaluation_details["stage"] == "STARTUP_GRACE_PERIOD"

    # Stage 2a: Elapsed 15s with simulated fixture telemetry -> SIMULATED_VERIFICATION (NOT VERIFIED)
    res_sim = verifier.evaluate_verification(
        proposal, healthy_window, elapsed_seconds_since_action=15.0, is_simulated_telemetry=True
    )
    assert res_sim.is_verified is False
    assert res_sim.status == RecoveryActionStatus.SIMULATED_VERIFICATION
    assert res_sim.symptom_cleared is False
    assert res_sim.health_criteria_met is False
    assert res_sim.evidence_source == "SIMULATED_FIXTURE"
    assert res_sim.recovery_attribution == "SIMULATED_UNATTRIBUTED"
    assert res_sim.infrastructure_mutated is False
    assert res_sim.evaluation_details["hypothetical_checks_passed"] is True
    assert res_sim.evaluation_details["hypothetical_symptom_cleared"] is True
    assert res_sim.evaluation_details["hypothetical_health_criteria_met"] is True

    # Stage 2b: Elapsed 15s with genuine live telemetry -> VERIFIED
    res_verified = verifier.evaluate_verification(
        proposal, healthy_window, elapsed_seconds_since_action=15.0, is_simulated_telemetry=False
    )
    assert res_verified.is_verified is True
    assert res_verified.status == RecoveryActionStatus.VERIFIED
    assert res_verified.symptom_cleared is True
    assert res_verified.health_criteria_met is True
    assert res_verified.evidence_source == "GENUINE_LIVE_OBSERVATION"
    assert res_verified.recovery_attribution == "INDEPENDENT_EXTERNAL_RECOVERY"
    assert res_verified.infrastructure_mutated is False

    # Stage 3: Elapsed 35s with persistent unhealthy telemetry -> ESCALATED
    res_timeout = verifier.evaluate_verification(proposal, unhealthy_window, elapsed_seconds_since_action=35.0)
    assert res_timeout.is_verified is False
    assert res_timeout.status == RecoveryActionStatus.ESCALATED
    assert "timed out" in res_timeout.escalation_reason.lower()


# -----------------------------------------------------------------------------
# 9. Preservation of Phase 5 Model Artifacts
# -----------------------------------------------------------------------------

def test_preservation_of_phase_5_model_artifacts():
    """Verify that all Phase 5 serialized models exist and are readable in read-only mode."""
    anom_path = Path("models/anomaly_detection/v1.0.0/model.joblib")
    fault_path = Path("models/fault_classification/v1.0.0/model.joblib")
    rc_path = Path("models/root_cause_ranking/v1.0.0/model.joblib")

    assert anom_path.exists(), "Phase 5.1 model artifact missing!"
    assert fault_path.exists(), "Phase 5.2 model artifact missing!"
    assert rc_path.exists(), "Phase 5.3 model artifact missing!"

    orchestrator = ModelOrchestrator()
    assert orchestrator.anomaly_detector.is_fitted
    assert orchestrator.fault_classifier.is_fitted
    assert orchestrator.root_cause_ranker.is_fitted


# -----------------------------------------------------------------------------
# 10. End-to-End Dry-Run Controller Workflow
# -----------------------------------------------------------------------------

def test_end_to_end_controller_dry_run_workflow(web_crash_window, nominal_window):
    """Verify full end-to-end incident lifecycle execution in dry-run mode."""
    with tempfile.TemporaryDirectory() as tmpdir:
        controller = RecoveryController(
            dry_run=True,
            cooldown_seconds=30.0,
            audit_log_dir=Path(tmpdir),
        )

        # 1. Nominal baseline window
        rep_nom = controller.process_telemetry_window(nominal_window)
        assert rep_nom.is_anomaly is False
        assert rep_nom.lifecycle_state == IncidentLifecycleState.RESOLVED

        # 2. Web crash window -> triggers incident, diagnosis, ranking, policy approval, dry-run
        rep_fault = controller.process_telemetry_window(web_crash_window)
        assert rep_fault.is_anomaly is True
        assert rep_fault.predicted_fault == "SERVICE_CRASH"
        assert rep_fault.root_cause_service == "web-service"
        assert rep_fault.policy_outcome == "APPROVED"
        assert rep_fault.proposed_action == "RESTART_CONTAINER"
        assert rep_fault.target_service == "web-service"
        assert rep_fault.dry_run_executed is True
        assert rep_fault.infrastructure_mutated is False
        assert rep_fault.incident_id is not None

        # 3. Duplicate window -> debounced without duplicate dry-run
        rep_dup = controller.process_telemetry_window(web_crash_window)
        assert rep_dup.policy_outcome == "DEBOUNCED"
        assert rep_dup.dry_run_executed is False

        # 4. Post-recovery healthy window (genuine telemetry) -> verification resolves incident
        rep_resolved = controller.process_telemetry_window(
            nominal_window,
            elapsed_seconds_since_action=15.0,  # Past grace period
            is_simulated_telemetry=False,
        )
        assert rep_resolved.is_anomaly is False
        assert rep_resolved.lifecycle_state == IncidentLifecycleState.RESOLVED
        assert rep_resolved.verification_status == RecoveryActionStatus.VERIFIED.value
        assert rep_resolved.verification_evidence_source == "GENUINE_LIVE_OBSERVATION"
        assert rep_resolved.recovery_attribution == "INDEPENDENT_EXTERNAL_RECOVERY"
        assert rep_resolved.infrastructure_mutated is False

        # 5. Verify audit log was recorded
        audit_events = controller.audit_logger.read_events(rep_fault.incident_id)
        assert len(audit_events) >= 7
        event_types = [e["event_type"] for e in audit_events]
        assert "INCIDENT_DETECTED" in event_types
        assert "FAULT_DIAGNOSED" in event_types
        assert "ROOT_CAUSE_RANKED" in event_types
        assert "POLICY_EVALUATION" in event_types
        assert "ACTION_PROPOSED" in event_types
        assert "DRY_RUN_EXECUTED" in event_types
        assert "VERIFICATION_EVALUATED" in event_types
        assert "INCIDENT_RESOLVED" in event_types

        # Check resolution event details
        res_event = next(e for e in audit_events if e["event_type"] == "INCIDENT_RESOLVED")
        assert res_event["details"]["evidence_source"] == "GENUINE_LIVE_OBSERVATION"
        assert res_event["details"]["recovery_attribution"] == "INDEPENDENT_EXTERNAL_RECOVERY"
        assert res_event["details"]["infrastructure_mutated"] is False


# -----------------------------------------------------------------------------
# 11. Dry-Run Verification Semantics: Fixture vs Genuine Observations
# -----------------------------------------------------------------------------

def test_simulated_restart_never_marks_incident_resolved_from_fixture(web_crash_window, nominal_window):
    """FAIL-TEST / GUARANTEE: A simulated restart evaluated against test fixture telemetry

    must NEVER transition lifecycle state to RESOLVED, must NOT produce symptom_cleared=True
    or health_criteria_met=True, and must be strictly labeled SIMULATED_VERIFICATION.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        controller = RecoveryController(dry_run=True, audit_log_dir=Path(tmpdir))

        # 1. Trigger incident with web crash
        rep_fault = controller.process_telemetry_window(web_crash_window)
        assert rep_fault.dry_run_executed is True
        assert rep_fault.lifecycle_state == IncidentLifecycleState.VERIFICATION
        inc_id = rep_fault.incident_id

        # 2. Feed simulated fixture telemetry with elapsed 15s (nominal metrics)
        rep_sim = controller.process_telemetry_window(
            nominal_window,
            elapsed_seconds_since_action=15.0,
            is_simulated_telemetry=True,  # SIMULATION FIXTURE
        )

        # STRICT SEMANTIC ASSERTIONS:
        # 1. Lifecycle state MUST NOT be RESOLVED
        assert rep_sim.lifecycle_state != IncidentLifecycleState.RESOLVED
        assert rep_sim.lifecycle_state == IncidentLifecycleState.VERIFICATION

        # 2. Verification status must be explicitly SIMULATED_VERIFICATION
        assert rep_sim.verification_status == RecoveryActionStatus.SIMULATED_VERIFICATION.value

        # 3. Evidence source and attribution must reflect simulation
        assert rep_sim.verification_evidence_source == "SIMULATED_FIXTURE"
        assert rep_sim.recovery_attribution == "SIMULATED_UNATTRIBUTED"
        assert rep_sim.infrastructure_mutated is False

        # 4. Actual symptom_cleared and health_criteria_met must NOT be True
        v_details = rep_sim.details["verification"]
        assert v_details["symptom_cleared"] is False
        assert v_details["health_criteria_met"] is False
        assert v_details["is_verified"] is False
        assert v_details["evaluation_details"]["hypothetical_checks_passed"] is True
        assert v_details["evaluation_details"]["hypothetical_symptom_cleared"] is True
        assert v_details["evaluation_details"]["hypothetical_health_criteria_met"] is True

        # 5. Audit logger must NOT record INCIDENT_RESOLVED
        audit_events = controller.audit_logger.read_events(inc_id)
        event_types = [e["event_type"] for e in audit_events]
        assert "INCIDENT_RESOLVED" not in event_types
        assert "VERIFICATION_EVALUATED" in event_types

        # Verification event must record SIMULATED_FIXTURE
        v_event = [e for e in audit_events if e["event_type"] == "VERIFICATION_EVALUATED"][-1]
        assert v_event["details"]["evidence_source"] == "SIMULATED_FIXTURE"
        assert v_event["details"]["status"] == "SIMULATED_VERIFICATION"
        assert v_event["details"]["infrastructure_mutated"] is False


def test_incident_resolves_only_when_genuine_health_observations_present(web_crash_window, nominal_window):
    """Verify that an incident transitions to RESOLVED only when genuine incoming telemetry

    confirms healthy baseline, and attributes the recovery as INDEPENDENT_EXTERNAL_RECOVERY.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        controller = RecoveryController(dry_run=True, audit_log_dir=Path(tmpdir))

        # 1. Trigger incident
        rep_fault = controller.process_telemetry_window(web_crash_window)
        inc_id = rep_fault.incident_id

        # 2. First verify against simulated fixture: remains unverified and unresolved
        rep_sim = controller.process_telemetry_window(
            nominal_window,
            elapsed_seconds_since_action=15.0,
            is_simulated_telemetry=True,
        )
        assert rep_sim.lifecycle_state == IncidentLifecycleState.VERIFICATION
        assert rep_sim.verification_status == RecoveryActionStatus.SIMULATED_VERIFICATION.value

        # 3. Now verify against genuine live incoming telemetry
        rep_live = controller.process_telemetry_window(
            nominal_window,
            elapsed_seconds_since_action=20.0,
            is_simulated_telemetry=False,  # GENUINE LIVE OBSERVATION
        )

        # STRICT SEMANTIC ASSERTIONS:
        # 1. State machine now transitions to RESOLVED
        assert rep_live.lifecycle_state == IncidentLifecycleState.RESOLVED
        assert rep_live.verification_status == RecoveryActionStatus.VERIFIED.value

        # 2. Attribution is strictly independent external recovery (not credited to dry-run action)
        assert rep_live.verification_evidence_source == "GENUINE_LIVE_OBSERVATION"
        assert rep_live.recovery_attribution == "INDEPENDENT_EXTERNAL_RECOVERY"
        assert rep_live.infrastructure_mutated is False

        # 3. Genuine symptoms cleared and health criteria met are True
        v_details = rep_live.details["verification"]
        assert v_details["is_verified"] is True
        assert v_details["symptom_cleared"] is True
        assert v_details["health_criteria_met"] is True

        # 4. Audit logger records INCIDENT_RESOLVED with explicit provenance
        audit_events = controller.audit_logger.read_events(inc_id)
        event_types = [e["event_type"] for e in audit_events]
        assert "INCIDENT_RESOLVED" in event_types

        res_event = next(e for e in audit_events if e["event_type"] == "INCIDENT_RESOLVED")
        assert res_event["details"]["evidence_source"] == "GENUINE_LIVE_OBSERVATION"
        assert res_event["details"]["recovery_attribution"] == "INDEPENDENT_EXTERNAL_RECOVERY"
        assert res_event["details"]["infrastructure_mutated"] is False


def test_dry_run_infrastructure_actuator_strictly_never_called(web_crash_window, nominal_window):
    """FAIL-TEST: Asserts that throughout detection, ranking, policy, dry-run execution,

    simulated verification, and genuine live resolution, no subprocess, popen, or shell actuator is invoked.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        controller = RecoveryController(dry_run=True, audit_log_dir=Path(tmpdir))

        with patch("subprocess.run") as mock_subproc_run, \
             patch("subprocess.Popen") as mock_subproc_popen, \
             patch("os.system") as mock_os_system:

            # 1. Fault detection and dry run
            rep_fault = controller.process_telemetry_window(web_crash_window)
            assert rep_fault.dry_run_executed is True
            assert rep_fault.infrastructure_mutated is False

            # 2. Simulated verification
            rep_sim = controller.process_telemetry_window(
                nominal_window,
                elapsed_seconds_since_action=15.0,
                is_simulated_telemetry=True,
            )
            assert rep_sim.infrastructure_mutated is False

            # 3. Genuine live verification
            rep_live = controller.process_telemetry_window(
                nominal_window,
                elapsed_seconds_since_action=20.0,
                is_simulated_telemetry=False,
            )
            assert rep_live.infrastructure_mutated is False

            # ACTUATOR ISOLATION ASSERTIONS:
            mock_subproc_run.assert_not_called()
            mock_subproc_popen.assert_not_called()
            mock_os_system.assert_not_called()

