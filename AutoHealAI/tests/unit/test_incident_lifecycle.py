"""Unit tests for AutoHeal AI incident lifecycle invariants.

Verifies:
- Invariant 3: Confirmed consecutive failure opens incident & invokes diagnosis
- Invariant 4: Low-confidence or contradictory diagnosis results in escalation/blocking
- Invariant 5: Unapproved service target cannot be acted upon
- Invariant 6: Dry-run recovery produces proposals, audit events, reports without mutating
- Invariant 7: Emergency interlock / safety stop immediately blocks automated recovery
- Invariant 8: Execution without healthy verification is not reported as recovered
- Invariant 10: Repeated failure within cooldown triggers backoff or lockout
- Invariant 11: Audit logs capture required sequence of lifecycle states
- Invariant 13: Audit logs survive restart and can be retrieved by incident ID
"""

import datetime
import os
from pathlib import Path
import shutil
import tempfile
import pytest
from unittest.mock import MagicMock, patch

from recovery_controller.service_monitor import (
    ServiceMonitor,
    MonitoredServiceConfig,
    ServiceHealthState,
    IncidentTerminalOutcome,
)
from recovery_controller.audit_logger import StructuredAuditLogger
from recovery_controller.report_service import IncidentReportService
from recovery_controller.knowledge_base import IncidentKnowledgeBase
from recovery_controller.policy import RecoveryPolicyEngine, PolicyEvaluationResult
from recovery_controller.registry import ActionRegistry, RegistrySecurityViolation
from recovery_controller.contracts import (
    RecoveryActionType,
    RecoveryActionStatus,
    RecoveryProposal,
    ActionResult,
)
from recovery_controller.verification import RecoveryVerifier, VerificationEvaluationResult
from recovery_controller.emergency import EmergencyInterlock, EmergencyStopError
from recovery_controller.orchestrator import IncidentInferenceSummary
from recovery_controller.intake import IncidentContext


@pytest.fixture
def temp_dirs():
    base_dir = tempfile.mkdtemp()
    audit_path = os.path.join(base_dir, "test_audit.jsonl")
    kb_path = os.path.join(base_dir, "test_kb.jsonl")
    report_dir = os.path.join(base_dir, "reports")
    yield {"base": base_dir, "audit": audit_path, "kb": kb_path, "reports": report_dir}
    shutil.rmtree(base_dir, ignore_errors=True)


def _make_dummy_inference(
    predicted_fault: str = "SERVICE_CRASH",
    fault_confidence: float = 0.92,
    top1_root_cause: str = "web-service",
    is_anomaly: bool = True,
    is_contradictory: bool = False,
    contradiction_reasons: list = None,
) -> IncidentInferenceSummary:
    now_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
    return IncidentInferenceSummary(
        timestamp_utc=now_utc,
        is_anomaly=is_anomaly,
        anomaly_score=-0.25 if is_anomaly else 0.1,
        anomaly_threshold=0.0,
        detector_version="autoheal-detector-v1.0.0",
        predicted_fault=predicted_fault,
        fault_confidence=fault_confidence,
        fault_probabilities={predicted_fault: fault_confidence},
        classifier_version="autoheal-classifier-v1.0.0",
        top1_root_cause=top1_root_cause,
        ranked_candidates=[top1_root_cause],
        candidate_scores={top1_root_cause: fault_confidence},
        ranker_confidence_margin=0.5,
        ranker_version="autoheal-ranker-v1.0.0",
        is_contradictory=is_contradictory,
        contradiction_reasons=contradiction_reasons or [],
        evidence_signals=["gw_http_5xx_rate"],
        telemetry_gaps=[],
    )


def test_consecutive_failure_invokes_diagnosis(temp_dirs):
    """Invariant 3: Confirmed consecutive failure opens an incident and invokes multi-model diagnosis."""
    audit_logger = StructuredAuditLogger(log_file_path=temp_dirs["audit"])
    kb = IncidentKnowledgeBase(storage_path=temp_dirs["kb"])
    report_svc = IncidentReportService(reports_dir=temp_dirs["reports"])

    mock_orch = MagicMock()
    mock_orch.diagnose_window.return_value = _make_dummy_inference()

    cfg = {
        "web-service": MonitoredServiceConfig(
            service_name="web-service",
            probe_type="HTTP",
            endpoint_url="http://mock-web/health",
            consecutive_failure_threshold=3,
            consecutive_recovery_threshold=3,
            recovery_enabled=True,
            approved_action_types=["RESTART_DEPLOYMENT"],
        )
    }

    # Handler returning failure (False)
    def failing_handler(c):
        return False, 55.0, "HTTP 503 Outage", {"status_code": 503}

    monitor = ServiceMonitor(
        service_configs=cfg,
        custom_probe_handler=failing_handler,
        knowledge_base=kb,
        audit_logger=audit_logger,
        orchestrator=mock_orch,
        report_service=report_svc,
        dry_run=True,
    )

    # 1st probe -> DEGRADED
    monitor.probe_service("web-service")
    assert mock_orch.diagnose_window.call_count == 0
    assert monitor.get_service_status("web-service")["current_state"] == ServiceHealthState.DEGRADED.value

    # 2nd probe -> DEGRADED
    monitor.probe_service("web-service")
    assert mock_orch.diagnose_window.call_count == 0

    # 3rd consecutive probe -> DOWN, opens incident and runs multi-model diagnosis
    monitor.probe_service("web-service")
    assert mock_orch.diagnose_window.call_count == 1
    status = monitor.get_service_status("web-service")
    assert status["current_state"] == ServiceHealthState.DOWN.value
    assert status["active_incident_id"] is not None


def test_low_confidence_or_contradictory_diagnosis_escalates(temp_dirs):
    """Invariant 4: Low-confidence or contradictory diagnosis results in escalation/blocking, not unvalidated mutation."""
    engine = RecoveryPolicyEngine(min_classifier_confidence=0.65)
    ctx = IncidentContext(incident_id="inc-low-conf", created_at_utc="2026-11-01T12:00:00Z", last_seen_utc="2026-11-01T12:00:00Z")

    # Contradictory diagnosis
    contradictory_inference = _make_dummy_inference(
        is_contradictory=True,
        contradiction_reasons=["Classifier says web-service, GNN says db-service"],
    )
    res_contra = engine.evaluate_incident(ctx, contradictory_inference, {})
    assert not res_contra.is_approved
    assert res_contra.outcome == "ESCALATED"
    assert res_contra.proposed_action is None

    # Low-confidence diagnosis (< 0.65)
    low_conf_inference = _make_dummy_inference(
        fault_confidence=0.50,  # Below 0.65
    )
    res_low = engine.evaluate_incident(ctx, low_conf_inference, {})
    assert not res_low.is_approved
    assert res_low.outcome in ("BLOCKED", "ESCALATED")
    assert res_low.proposed_action is None


def test_unapproved_service_target_cannot_be_acted_upon():
    """Invariant 5: An unapproved service target cannot be acted upon."""
    # Attempting to validate an action on an unapproved target raises RegistrySecurityViolation
    with pytest.raises(RegistrySecurityViolation):
        ActionRegistry.validate_action_target(RecoveryActionType.RESTART_CONTAINER, "unauthorized-host-daemon")

    with pytest.raises(RegistrySecurityViolation):
        ActionRegistry.validate_action_target(RecoveryActionType.RESTART_CONTAINER, "rm -rf /")

    # Observability infrastructure is protected
    with pytest.raises(RegistrySecurityViolation):
        ActionRegistry.validate_action_target(RecoveryActionType.RESTART_CONTAINER, "prometheus")

    # Incompatible actions rejected (e.g. restart deployment on postgres)
    with pytest.raises(RegistrySecurityViolation):
        ActionRegistry.validate_action_target(RecoveryActionType.RESTART_DEPLOYMENT, "postgres")


def test_dry_run_recovery_produces_proposals_without_mutating(temp_dirs):
    """Invariant 6: A dry-run recovery produces proposals, audit events, and reports without mutating the environment."""
    audit_logger = StructuredAuditLogger(log_file_path=temp_dirs["audit"])
    kb = IncidentKnowledgeBase(storage_path=temp_dirs["kb"])
    report_svc = IncidentReportService(reports_dir=temp_dirs["reports"])

    mock_orch = MagicMock()
    mock_orch.diagnose_window.return_value = _make_dummy_inference()

    cfg = {
        "web-service": MonitoredServiceConfig(
            service_name="web-service",
            probe_type="HTTP",
            endpoint_url="http://mock-web/health",
            consecutive_failure_threshold=3,
            consecutive_recovery_threshold=3,
            recovery_enabled=True,
            approved_action_types=["RESTART_DEPLOYMENT"],
        )
    }

    def failing_handler(c):
        return False, 45.0, "503 Outage", {"status_code": 503}

    with patch.dict(os.environ, {"AUTOHEAL_RECOVERY_ENABLED": "true"}):
        monitor = ServiceMonitor(
            service_configs=cfg,
            custom_probe_handler=failing_handler,
            knowledge_base=kb,
            audit_logger=audit_logger,
            orchestrator=mock_orch,
            report_service=report_svc,
            dry_run=True,
            opt_in_live_recovery=False,  # strictly dry-run
        )

        for _ in range(3):
            monitor.probe_service("web-service")

    inc_id = monitor.get_service_status("web-service")["active_incident_id"]
    assert inc_id is not None

    events = audit_logger.get_events_for_incident(inc_id)
    event_types = [e["event_type"] for e in events]
    assert "INCIDENT_OPENED" in event_types
    assert "DIAGNOSIS_COMPLETED" in event_types
    assert "POLICY_EVALUATION" in event_types
    assert "ACTION_DISPATCHED" in event_types
    assert "ACTION_COMPLETED" in event_types

    # Ensure no infrastructure was mutated
    completed_event = [e for e in events if e["event_type"] == "ACTION_COMPLETED"][0]
    assert completed_event["details"]["infrastructure_mutated"] is False


def test_emergency_interlock_blocks_automated_recovery(temp_dirs):
    """Invariant 7: An emergency interlock / safety stop immediately blocks automated recovery."""
    audit_logger = StructuredAuditLogger(log_file_path=temp_dirs["audit"])
    kb = IncidentKnowledgeBase(storage_path=temp_dirs["kb"])

    sentinel_file = Path(temp_dirs["base"]) / "RECOVERY_EMERGENCY_DISABLE"
    sentinel_file.touch()
    interlock = EmergencyInterlock(sentinel_path=sentinel_file)

    with pytest.raises(EmergencyStopError):
        interlock.check()

    cfg = {
        "autoheal-demo-target": MonitoredServiceConfig(
            service_name="autoheal-demo-target",
            probe_type="HTTP",
            endpoint_url="http://mock-demo/health",
            consecutive_failure_threshold=1,
            consecutive_recovery_threshold=3,
            recovery_enabled=True,
            approved_action_types=["RESTART_CONTAINER"],
        )
    }

    def failing_handler(c):
        return False, 30.0, "Crash", {"status_code": 503}

    monitor = ServiceMonitor(
        service_configs=cfg,
        custom_probe_handler=failing_handler,
        knowledge_base=kb,
        audit_logger=audit_logger,
        emergency_interlock=interlock,
    )

    monitor.probe_service("autoheal-demo-target")

    inc_id = monitor.get_service_status("autoheal-demo-target")["active_incident_id"]
    assert inc_id is not None

    events = audit_logger.get_events_for_incident(inc_id)
    assert any(e["event_type"] == "EMERGENCY_STOP_TRIGGERED" for e in events)


def test_successful_execution_without_healthy_verification_not_recovered():
    """Invariant 8: A successful execution that fails verification is not reported as recovered."""
    verifier = RecoveryVerifier(observation_window_seconds=30.0, startup_grace_period_seconds=0.0)
    proposal = RecoveryProposal(
        proposal_id="prop-test",
        incident_id="inc-test",
        timestamp_utc="2026-11-01T12:00:00Z",
        affected_service="web-service",
        candidate_services=["web-service"],
        anomaly_score=-0.25,
        detector_version="v1.0.0",
        predicted_fault="SERVICE_CRASH",
        fault_confidence=0.92,
        classifier_version="v1.0.0",
        root_cause_service="web-service",
        root_cause_scores={"web-service": 0.92},
        ranker_version="v1.0.0",
        evidence_used=["gw_http_5xx_rate"],
        telemetry_gaps=[],
        proposed_action=RecoveryActionType.RESTART_DEPLOYMENT,
        target_service="web-service",
        policy_outcome="APPROVED",
        policy_risk_reason="Nominal risk",
        approval_state="AUTO_APPROVED_DRY_RUN",
        action_status=RecoveryActionStatus.PROPOSED,
        infrastructure_mutated=False,
    )

    # Post recovery window still shows unhealthy web service
    unhealthy_telemetry = {
        "web_availability": 0.0,
        "web_http_5xx_rate": 0.8,
        "gw_http_5xx_rate": 0.7,
    }

    # Evaluate after full observation window elapsed
    res: VerificationEvaluationResult = verifier.evaluate_verification(
        proposal=proposal,
        post_recovery_window=unhealthy_telemetry,
        elapsed_seconds_since_action=35.0,  # Expired window
    )

    assert not res.is_verified
    assert not res.health_criteria_met
    assert res.status == RecoveryActionStatus.ESCALATED
    assert res.recovery_attribution == "NONE"


def test_repeated_failure_within_cooldown_triggers_backoff_or_lockout():
    """Invariant 10: A service that fails repeatedly within cooldown triggers escalating backoff or lockout."""
    engine = RecoveryPolicyEngine(cooldown_seconds=300.0)
    ctx = IncidentContext(incident_id="inc-cooldown", created_at_utc="2026-11-01T12:00:00Z", last_seen_utc="2026-11-01T12:00:00Z")

    inference = _make_dummy_inference()

    # First evaluation succeeds and records execution
    res1 = engine.evaluate_incident(ctx, inference, {"web_availability": 0.0, "web_http_5xx_rate": 0.5})
    assert res1.is_approved
    engine.record_action_executed("web-service")

    # Immediate second evaluation must be blocked by Gate 6 (Tier 1 Cooldown)
    res2 = engine.evaluate_incident(ctx, inference, {"web_availability": 0.0, "web_http_5xx_rate": 0.5})
    assert not res2.is_approved
    assert res2.outcome == "BLOCKED"
    assert "cooldown" in res2.risk_reason.lower()


def test_audit_logs_capture_lifecycle_and_survive_restart(temp_dirs):
    """Invariants 11 & 13: Audit logs capture required sequence and survive monitor restart."""
    audit_logger = StructuredAuditLogger(log_file_path=temp_dirs["audit"])

    inc_id = "inc-survive-test"
    audit_logger.log(
        event_type="INCIDENT_OPENED",
        service_name="web-service",
        component="monitor",
        incident_id=inc_id,
        lifecycle_state="DETECTED",
        message="Incident opened",
    )
    audit_logger.log(
        event_type="DIAGNOSIS_COMPLETED",
        service_name="web-service",
        component="diagnosis",
        incident_id=inc_id,
        lifecycle_state="DIAGNOSED",
        message="Diagnosis done",
    )
    audit_logger.log(
        event_type="ACTION_COMPLETED",
        service_name="web-service",
        component="executor",
        incident_id=inc_id,
        lifecycle_state="VERIFICATION",
        message="Action done",
    )

    # Simulate restart by instantiating new logger on the same file
    new_logger = StructuredAuditLogger(log_file_path=temp_dirs["audit"])
    events = new_logger.get_events_for_incident(inc_id)

    assert len(events) == 3
    states = [e.get("lifecycle_state") for e in events]
    assert states == ["DETECTED", "DIAGNOSED", "VERIFICATION"]
