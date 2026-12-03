"""Unit tests for Phase 6.2 Shadow-Mode Integration and Recovery Validation.

Verifies:
1. Actual metric schema and feature mapping (including Postgres observability gap).
2. Missing, stale, and delayed telemetry handling.
3. Model orchestration and output validation.
4. Healthy-window behaviour and prevention of forced root-cause attribution.
5. Incident correlation, deduplication, and immutable initial diagnosis preservation.
6. Contradiction, low-confidence, and insufficient-evidence handling.
7. Independent recovery attribution (never attributed to simulated action).
8. Audit redaction and structured trace integrity.
9. Absolute actuator isolation and structural prohibition of infrastructure mutation.
10. Exact preservation of Phase 5 model artifact hashes.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import pytest
from typing import Any, Dict

from recovery_controller.audit import RecoveryAuditLogger
from recovery_controller.contracts import (
    IncidentLifecycleState,
    RecoveryActionStatus,
    RecoveryActionType,
    RecoveryProposal,
)
from recovery_controller.controller import IncidentReport, RecoveryController
from recovery_controller.executor import (
    DryRunActionExecutor,
    ShadowModeActuatorViolationError,
)
from recovery_controller.orchestrator import ModelOrchestrator
from recovery_controller.policy import RecoveryPolicyEngine
from recovery_controller.shadow_runner import ShadowRunner
from recovery_controller.telemetry_adapter import (
    PrometheusTelemetryAdapter,
    TelemetrySnapshot,
    SYSTEM_FEATURE_COLUMNS,
)
from recovery_controller.verification import RecoveryVerifier


@pytest.fixture
def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


@pytest.fixture
def healthy_window() -> Dict[str, Any]:
    """Nominal system telemetry window (baseline distribution)."""
    return {
        "experiment_id": "exp_healthy_test",
        "window_index": 0,
        "gw_availability": 1.0,
        "gw_request_rate": 5.0,
        "gw_http_5xx_rate": 0.0,
        "gw_latency_seconds": 0.0,
        "gw_cpu_utilization": 0.05,
        "gw_process_memory_rss_bytes": 90000000.0,
        "gw_trace_span_count": 10.0,
        "gw_error_log_count": 0.0,
        "web_availability": 1.0,
        "web_request_rate": 4.0,
        "web_http_5xx_rate": 0.0,
        "web_latency_seconds": 0.0,
        "web_cpu_utilization": 0.03,
        "web_process_memory_rss_bytes": 140000000.0,
        "web_trace_span_count": 0.0,
        "web_error_log_count": 0.0,
        "ai_availability": 1.0,
        "ai_request_rate": 2.0,
        "ai_http_5xx_rate": 0.0,
        "ai_latency_seconds": 0.0,
        "ai_cpu_utilization": 0.015,
        "ai_process_memory_rss_bytes": 65000000.0,
        "ai_trace_span_count": 0.0,
        "ai_error_log_count": 0.0,
        "pg_availability": None,
        "pg_request_rate": None,
        "pg_http_5xx_rate": None,
        "pg_latency_seconds": None,
        "pg_cpu_utilization": None,
        "pg_process_memory_rss_bytes": None,
        "pg_trace_span_count": 0.0,
        "pg_error_log_count": 0.0,
    }


@pytest.fixture
def web_crash_window() -> Dict[str, Any]:
    """Telemetry window for an active web-service crash (from genuine dataset)."""
    return {
        "experiment_id": "exp_crash_test",
        "window_index": 1,
        "gw_availability": 1.0,
        "gw_request_rate": 0.4,
        "gw_http_5xx_rate": 0.4,
        "gw_latency_seconds": 0.0,
        "gw_cpu_utilization": 0.017,
        "gw_process_memory_rss_bytes": 91865088.0,
        "gw_trace_span_count": 0.0,
        "gw_error_log_count": 0.0,
        "web_availability": 0.0,
        "web_request_rate": 0.0,
        "web_http_5xx_rate": 0.0,
        "web_latency_seconds": 0.0,
        "web_cpu_utilization": 0.0,
        "web_process_memory_rss_bytes": 0.0,
        "web_trace_span_count": 0.0,
        "web_error_log_count": 0.0,
        "ai_availability": 1.0,
        "ai_request_rate": 0.8,
        "ai_http_5xx_rate": 0.0,
        "ai_latency_seconds": 0.0,
        "ai_cpu_utilization": 0.006,
        "ai_process_memory_rss_bytes": 67514368.0,
        "ai_trace_span_count": 0.0,
        "ai_error_log_count": 0.0,
        "pg_availability": None,
        "pg_request_rate": None,
        "pg_http_5xx_rate": None,
        "pg_latency_seconds": None,
        "pg_cpu_utilization": None,
        "pg_process_memory_rss_bytes": None,
        "pg_trace_span_count": 0.0,
        "pg_error_log_count": 0.0,
    }


@pytest.fixture
def candidate_telemetry() -> Dict[str, Dict[str, Any]]:
    return {
        "api-gateway": {
            "availability": 1.0, "cpu_utilization": 0.05, "process_memory_rss_bytes": 90000000.0,
            "http_5xx_rate": 0.0, "latency_seconds": 0.0, "request_rate": 5.0,
            "trace_span_count": 10.0, "error_log_count": 0.0,
        },
        "web-service": {
            "availability": 1.0, "cpu_utilization": 0.03, "process_memory_rss_bytes": 140000000.0,
            "http_5xx_rate": 0.0, "latency_seconds": 0.0, "request_rate": 4.0,
            "trace_span_count": 0.0, "error_log_count": 0.0,
        },
        "ai-service": {
            "availability": 1.0, "cpu_utilization": 0.015, "process_memory_rss_bytes": 65000000.0,
            "http_5xx_rate": 0.0, "latency_seconds": 0.0, "request_rate": 2.0,
            "trace_span_count": 0.0, "error_log_count": 0.0,
        },
        "postgres": {
            "availability": None, "cpu_utilization": None, "process_memory_rss_bytes": None,
            "http_5xx_rate": None, "latency_seconds": None, "request_rate": None,
            "trace_span_count": 0.0, "error_log_count": 0.0,
        },
    }


# =============================================================================
# 1. Metric Schema and Postgres Observability Gap
# =============================================================================

def test_system_window_feature_schema():
    """Verify that SYSTEM_FEATURE_COLUMNS contains exactly the 23 verified features."""
    assert len(SYSTEM_FEATURE_COLUMNS) == 23
    assert "gw_availability" in SYSTEM_FEATURE_COLUMNS
    assert "web_cpu_utilization" in SYSTEM_FEATURE_COLUMNS
    assert "ai_process_memory_rss_bytes" in SYSTEM_FEATURE_COLUMNS
    # Postgres process metrics are not in the 23 Wide features (observability limitation preserved)
    assert "pg_cpu_utilization" not in SYSTEM_FEATURE_COLUMNS


def test_postgres_observability_limitation_preserved(healthy_window):
    """Verify that Postgres uncollected process telemetry remains None, not synthetic zeros."""
    assert healthy_window["pg_availability"] is None
    assert healthy_window["pg_cpu_utilization"] is None
    assert healthy_window["pg_process_memory_rss_bytes"] is None


# =============================================================================
# 2. Missing, Stale, and Delayed Telemetry Handling
# =============================================================================

def test_missing_telemetry_imputation_and_gap_tracking(repo_root, healthy_window):
    """Verify that missing keys in system window are safely handled and tracked as gaps."""
    # Delete some keys to simulate scrape failure
    incomplete_window = dict(healthy_window)
    del incomplete_window["ai_cpu_utilization"]
    del incomplete_window["web_process_memory_rss_bytes"]

    orchestrator = ModelOrchestrator(repo_root=repo_root)
    summary = orchestrator.diagnose_window(incomplete_window)

    assert "ai_cpu_utilization" in summary.telemetry_gaps
    assert "web_process_memory_rss_bytes" in summary.telemetry_gaps
    # Inference completes deterministically without throwing exceptions
    assert summary.detector_version == "v1.0.0"


# =============================================================================
# 3. Model Orchestration and Healthy Window Prevention of Forced Ranking
# =============================================================================

def test_healthy_window_prevents_forced_root_cause_ranking(repo_root, healthy_window, candidate_telemetry):
    """CRITICAL: On healthy conditions, root-cause ranking must NOT be forced."""
    orchestrator = ModelOrchestrator(repo_root=repo_root)
    summary = orchestrator.diagnose_window(healthy_window, candidate_telemetry)

    assert summary.is_anomaly is False
    assert summary.predicted_fault == "NORMAL"
    # Root cause must remain unranked / NONE during healthy baseline
    assert summary.top1_root_cause == "NONE"
    assert summary.ranked_candidates == []
    assert summary.candidate_scores == {c: 0.0 for c in ["api-gateway", "web-service", "ai-service", "postgres"]}


def test_anomalous_window_triggers_proper_diagnosis_and_ranking(repo_root, web_crash_window):
    """Verify that genuine crash triggers anomaly detection, fault classification, and ranking."""
    orchestrator = ModelOrchestrator(repo_root=repo_root)
    summary = orchestrator.diagnose_window(web_crash_window)

    assert summary.is_anomaly is True
    assert summary.predicted_fault == "SERVICE_CRASH"
    assert summary.top1_root_cause == "web-service"
    assert len(summary.ranked_candidates) == 4
    assert summary.top1_root_cause == summary.ranked_candidates[0]


# =============================================================================
# 4. Incident Correlation, Deduplication, and Immutable Initial Diagnosis
# =============================================================================

def test_incident_correlation_and_deduplication(repo_root, web_crash_window, tmp_path):
    """Verify that repeated identical windows produce DEBOUNCED policy outcome."""
    controller = RecoveryController(
        repo_root=repo_root,
        dry_run=True,
        audit_log_dir=tmp_path / "audit",
    )

    # Window 1: New incident
    rep1 = controller.process_telemetry_window(
        web_crash_window,
        observation_source="PROMETHEUS_LIVE",
    )
    assert rep1.lifecycle_state == IncidentLifecycleState.VERIFICATION
    assert rep1.policy_outcome == "APPROVED"
    assert rep1.initial_fault == "SERVICE_CRASH"
    assert rep1.initial_root_cause == "web-service"
    inc_id = rep1.incident_id

    # Window 2: Identical window signature -> Debounced
    rep2 = controller.process_telemetry_window(
        web_crash_window,
        observation_source="PROMETHEUS_LIVE",
    )
    assert rep2.incident_id == inc_id
    assert rep2.policy_outcome == "DEBOUNCED"
    assert rep2.initial_fault == "SERVICE_CRASH"
    assert rep2.proposed_action is None


def test_immutable_initial_diagnosis_preserved_across_state_transitions(repo_root, web_crash_window, healthy_window, tmp_path):
    """Verify that a later normal telemetry window does not erase the original incident diagnosis."""
    controller = RecoveryController(
        repo_root=repo_root,
        dry_run=True,
        audit_log_dir=tmp_path / "audit",
    )

    # 1. Trigger incident with web crash
    rep1 = controller.process_telemetry_window(web_crash_window)
    assert rep1.initial_fault == "SERVICE_CRASH"
    assert rep1.initial_root_cause == "web-service"

    # 2. Subsequent healthy observation during verification
    # Must preserve initial_fault and initial_root_cause while updating current state
    rep2 = controller.process_telemetry_window(
        healthy_window,
        elapsed_seconds_since_action=15.0,
        is_simulated_telemetry=False,
    )
    assert rep2.lifecycle_state == IncidentLifecycleState.RESOLVED
    assert rep2.initial_fault == "SERVICE_CRASH"
    assert rep2.initial_root_cause == "web-service"
    assert rep2.predicted_fault == "NORMAL"
    assert rep2.recovery_attribution == "INDEPENDENT_EXTERNAL_RECOVERY"


# =============================================================================
# 5. Independent Recovery Attribution (Never Attributed to Simulated Action)
# =============================================================================

def test_independent_recovery_attribution_genuine_vs_simulated(repo_root, web_crash_window, healthy_window, tmp_path):
    """Verify explicit attribution semantics: Genuine live -> INDEPENDENT, Fixture -> SIMULATED."""
    controller = RecoveryController(
        repo_root=repo_root,
        dry_run=True,
        audit_log_dir=tmp_path / "audit",
    )

    # 1. Action executed (dry-run)
    rep1 = controller.process_telemetry_window(web_crash_window)
    assert rep1.lifecycle_state == IncidentLifecycleState.VERIFICATION

    # 2. Simulated fixture verification -> must strictly NOT resolve state machine
    rep_sim = controller.process_telemetry_window(
        healthy_window,
        elapsed_seconds_since_action=15.0,
        is_simulated_telemetry=True,
    )
    assert rep_sim.verification_status == RecoveryActionStatus.SIMULATED_VERIFICATION.value
    assert rep_sim.verification_evidence_source == "SIMULATED_FIXTURE"
    assert rep_sim.recovery_attribution == "SIMULATED_UNATTRIBUTED"
    assert rep_sim.lifecycle_state == IncidentLifecycleState.VERIFICATION  # Still in verification!

    # 3. Genuine live observation verification -> resolves as INDEPENDENT_EXTERNAL_RECOVERY
    rep_live = controller.process_telemetry_window(
        healthy_window,
        elapsed_seconds_since_action=15.0,
        is_simulated_telemetry=False,
    )
    assert rep_live.verification_status == RecoveryActionStatus.VERIFIED.value
    assert rep_live.verification_evidence_source == "GENUINE_LIVE_OBSERVATION"
    assert rep_live.recovery_attribution == "INDEPENDENT_EXTERNAL_RECOVERY"
    assert rep_live.lifecycle_state == IncidentLifecycleState.RESOLVED


# =============================================================================
# 6. Contradiction and Low-Confidence Handling
# =============================================================================

def test_contradictory_telemetry_triggers_escalation(repo_root, tmp_path):
    """Verify that contradictory signals (e.g. DATABASE_UNAVAILABLE with AI service root cause) escalate."""
    from unittest.mock import patch
    from recovery_controller.orchestrator import IncidentInferenceSummary

    controller = RecoveryController(
        repo_root=repo_root,
        dry_run=True,
        audit_log_dir=tmp_path / "audit",
    )

    contra_inference = IncidentInferenceSummary(
        timestamp_utc="2026-10-20T00:00:00Z",
        is_anomaly=True,
        anomaly_score=0.75,
        anomaly_threshold=0.47,
        detector_version="v1.0.0",
        predicted_fault="DATABASE_UNAVAILABLE",
        fault_confidence=0.92,
        fault_probabilities={"DATABASE_UNAVAILABLE": 0.92, "NORMAL": 0.05, "SERVICE_CRASH": 0.03},
        classifier_version="v1.0.0",
        top1_root_cause="ai-service",  # Contradiction: DB outage cannot be caused by ai-service
        ranked_candidates=["ai-service", "postgres", "web-service", "api-gateway"],
        candidate_scores={"ai-service": 0.85, "postgres": 0.10, "web-service": 0.03, "api-gateway": 0.02},
        ranker_confidence_margin=0.75,
        ranker_version="v1.0.0",
        is_contradictory=True,
        contradiction_reasons=["Fault diagnosed as DATABASE_UNAVAILABLE, but root-cause ranker assigned top-1 to ai-service."],
        evidence_signals=["gw_http_5xx_rate"],
        telemetry_gaps=[],
    )

    with patch.object(controller.orchestrator, "diagnose_window", return_value=contra_inference):
        rep = controller.process_telemetry_window(
            {"experiment_id": "exp_contra_test", "window_index": 1, "gw_http_5xx_rate": 0.6}
        )

    assert rep.policy_outcome == "ESCALATED"
    assert rep.lifecycle_state == IncidentLifecycleState.ESCALATED
    assert rep.proposed_action is None


# =============================================================================
# 7. Audit Redaction and Structured Trace Integrity
# =============================================================================

def test_audit_log_redaction_and_structured_jsonl(repo_root, web_crash_window, tmp_path):
    """Verify audit log writes append-only JSONL with secrets redacted."""
    audit_dir = tmp_path / "audit"
    controller = RecoveryController(
        repo_root=repo_root,
        dry_run=True,
        audit_log_dir=audit_dir,
    )

    # Inject secret in system window details
    win_with_secret = dict(web_crash_window)
    win_with_secret["db_password"] = "supersecret_db_password_123"

    rep = controller.process_telemetry_window(win_with_secret)
    log_file = controller.audit_logger.log_path
    assert log_file.exists()

    with open(log_file, "r", encoding="utf-8") as f:
        lines = f.readlines()

    assert len(lines) >= 4  # DETECTED, DIAGNOSED, ROOT_CAUSE_RANKED, ACTION_PROPOSED, DRY_RUN, etc.
    for line in lines:
        data = json.loads(line)
        raw_str = json.dumps(data)
        assert "supersecret_db_password_123" not in raw_str
        assert "incident_id" in data
        assert "timestamp_utc" in data
        assert "event_type" in data


# =============================================================================
# 8. Absolute Actuator Isolation (Structural Safety Test)
# =============================================================================

def test_actuator_isolation_structural_rejection():
    """CRITICAL SAFETY TEST: Calling execute_live_action must fail structurally."""
    executor = DryRunActionExecutor(dry_run=True)
    proposal = RecoveryProposal(
        proposal_id="test_prop",
        incident_id="test_inc",
        timestamp_utc="2026-10-20T00:00:00Z",
        affected_service="web-service",
        candidate_services=["web-service"],
        anomaly_score=0.9,
        detector_version="v1.0.0",
        predicted_fault="SERVICE_CRASH",
        fault_confidence=0.95,
        classifier_version="v1.0.0",
        root_cause_service="web-service",
        root_cause_scores={"web-service": 0.9},
        ranker_version="v1.0.0",
        evidence_used=[],
        telemetry_gaps=[],
        proposed_action=RecoveryActionType.RESTART_CONTAINER,
        target_service="web-service",
        infrastructure_mutated=False,
        policy_outcome="APPROVED",
        policy_risk_reason="",
        approval_state="AUTO_APPROVED_DRY_RUN",
        action_status=RecoveryActionStatus.PROPOSED,
    )

    with pytest.raises(ShadowModeActuatorViolationError) as exc_info:
        executor.execute_live_action(proposal)

    assert "prohibited" in str(exc_info.value).lower()


def test_shadow_runner_rejects_shadow_mode_false():
    """CRITICAL SAFETY TEST: ShadowRunner must raise if shadow_mode=False is requested."""
    with pytest.raises(ShadowModeActuatorViolationError) as exc_info:
        ShadowRunner(shadow_mode=False)

    assert "Disabling shadow mode is prohibited" in str(exc_info.value)


# =============================================================================
# 9. Preservation of Phase 5 Model Artifact Hashes
# =============================================================================

def test_model_artifact_hashes_strictly_preserved(repo_root):
    """Verify SHA-256 hashes of the three Phase 5 production models directly on disk."""
    expected_hashes = {
        repo_root / "models" / "anomaly_detection" / "v1.0.0" / "model.joblib": (
            "6e7c154f31ef96ddab934996cb0410abdbe0afb7d1938bd0a7270da14eaf078d"
        ),
        repo_root / "models" / "fault_classification" / "v1.0.0" / "model.joblib": (
            "721dc97864b89c0ced6b183f16ae919f3ec1249060b0eb83947f4e0125e9af43"
        ),
        repo_root / "models" / "root_cause_ranking" / "v1.0.0" / "model.joblib": (
            "c684f53b92db89fdca5530d77be890d8ef423a9e954e51e4a527a188ef6d139d"
        ),
    }

    for path, expected_hash in expected_hashes.items():
        assert path.exists(), f"Model artifact missing: {path}"
        with open(path, "rb") as f:
            actual_hash = hashlib.sha256(f.read()).hexdigest()
        assert actual_hash == expected_hash, f"Hash mismatch for {path.name}: expected {expected_hash}, got {actual_hash}"
