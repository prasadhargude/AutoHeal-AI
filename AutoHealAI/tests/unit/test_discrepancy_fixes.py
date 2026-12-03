"""Unit and regression tests for technical discrepancy fixes.

Validates:
1. Database Probing: MonitoredServiceConfig with probe_type="DATABASE" validates authenticated
   query readiness (SELECT 1) rather than raw TCP socket connect.
2. Permanent Incident Audit Retention: StructuredAuditLogger rotates operational log files at 5MB
   with 5 backups, but incident events are permanently retained in an unrotated archive.
3. PDF Report AI Diagnosis Model Terminology: Task C is explicitly documented as Random Forest
   with dependency graph context (non-GNN architecture), not Graph Neural Network.
4. PDF Report Terminal State Distinction: Executive summary explicitly distinguishes live mutation,
   dry-run simulation, external recovery, failure, and escalation.
5. Docker Execution Adapter Guardrails: DockerExecutionAdapter in live mode rejects any target
   other than autoheal-demo-target, and enforces the autoheal.demo.ownership label.
"""

import os
import json
import shutil
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from recovery_controller.contracts import (
    ActionRequest,
    RecoveryActionType,
    RecoveryActionStatus,
    ActionResult,
)
from recovery_controller.audit_logger import (
    StructuredAuditLogger,
    IncidentAuditEvent,
)
from recovery_controller.service_monitor import (
    ServiceMonitor,
    MonitoredServiceConfig,
    ServiceHealthState,
)
from recovery_controller.health_probe import (
    HealthProbeStatus,
    HealthProbeEvaluationResult,
    DatabaseReadinessState,
    HealthProbeType,
)
from recovery_controller.report_service import (
    IncidentReportService,
    PRIMARY_COLOR,
    SUCCESS_COLOR,
    WARNING_COLOR,
    DANGER_COLOR,
    ACCENT_COLOR,
)
from recovery_controller.executor import DockerExecutionAdapter
from recovery_controller.emergency import EmergencyInterlock


@pytest.fixture
def temp_test_env():
    """Create a temporary directory for audit logs, reports, and knowledge base."""
    temp_dir = tempfile.mkdtemp(prefix="autoheal_test_fixes_")
    yield Path(temp_dir)
    shutil.rmtree(temp_dir, ignore_errors=True)


# ==============================================================================
# 1. Database Probing Semantics vs Raw TCP
# ==============================================================================

def test_database_probing_distinguishes_raw_tcp_from_query_ready(temp_test_env):
    """MonitoredServiceConfig probe_type='DATABASE' must delegate to LivenessProber

    and require authenticated query readiness (SELECT 1), not just raw TCP socket connect.
    """
    monitor = ServiceMonitor(
        service_configs={
            "postgres": MonitoredServiceConfig(
                service_name="postgres",
                probe_type="DATABASE",
                endpoint_url="localhost:5432",
                timeout_seconds=2.0,
                polling_interval_seconds=5.0,
                consecutive_failure_threshold=3,
                consecutive_recovery_threshold=3,
            )
        }
    )

    # Case A: TCP port is open, but database is not authenticated or not query-ready
    mock_tcp_open_not_ready = HealthProbeEvaluationResult(
        probe_id="prb-test-01",
        target_service="postgres",
        probe_type=HealthProbeType.DATABASE,
        is_healthy=False,
        status=HealthProbeStatus.UNHEALTHY,
        consecutive_successes=0,
        total_attempts=1,
        attempts=[],
        evaluated_at_utc="2026-11-02T10:00:00Z",
        details={
            "readiness_state": DatabaseReadinessState.SERVER_ACCEPTING_CONNECTIONS.value,
            "tcp_connected": True,
            "query_ready": False,
        },
    )

    with patch("recovery_controller.health_probe.LivenessProber.execute_probe", return_value=mock_tcp_open_not_ready):
        is_healthy, latency, err_msg, details = monitor._execute_raw_probe(monitor.configs["postgres"])
        assert is_healthy is False
        assert "Database not query-ready" in err_msg
        assert details["status"] == "UNHEALTHY"
        assert details["details"]["query_ready"] is False

    # Case B: Fully authenticated and query ready (SELECT 1 succeeded)
    mock_query_ready = HealthProbeEvaluationResult(
        probe_id="prb-test-02",
        target_service="postgres",
        probe_type=HealthProbeType.DATABASE,
        is_healthy=True,
        status=HealthProbeStatus.HEALTHY,
        consecutive_successes=2,
        total_attempts=2,
        attempts=[],
        evaluated_at_utc="2026-11-02T10:00:01Z",
        details={
            "readiness_state": DatabaseReadinessState.QUERY_READY.value,
            "tcp_connected": True,
            "query_ready": True,
            "query_latency_ms": 3.1,
        },
    )

    with patch("recovery_controller.health_probe.LivenessProber.execute_probe", return_value=mock_query_ready):
        is_healthy, latency, err_msg, details = monitor._execute_raw_probe(monitor.configs["postgres"])
        assert is_healthy is True
        assert err_msg is None
        assert details["status"] == "HEALTHY"
        assert details["details"]["query_ready"] is True


# ==============================================================================
# 2. Permanent Incident Audit Retention Across Rotations
# ==============================================================================

def test_permanent_audit_archive_retains_incident_events_across_rotations(temp_test_env):
    """Operational log file rotates at configured byte threshold, but incident-specific

    events are mirrored to an unrotated permanent archive and never lost.
    """
    op_log = temp_test_env / "operational_audit.jsonl"
    perm_log = temp_test_env / "permanent_incident_audit.jsonl"

    # Set very small file size limit (500 bytes) to force rapid rotation
    logger = StructuredAuditLogger(
        log_file_path=str(op_log),
        permanent_archive_path=str(perm_log),
        max_file_size_bytes=500,
        max_backup_files=3,
    )

    target_incident_id = "inc-discrepancy-test-001"

    # Emit multiple incident events (should persist to permanent archive)
    for i in range(10):
        logger.log(
            event_type="INCIDENT_PROGRESSION",
            service_name="autoheal-demo-target",
            component="controller",
            incident_id=target_incident_id,
            lifecycle_state="RECOVERING",
            message=f"Incident step #{i} in progress with detailed payload data {i * 10}",
            details={"step_index": i, "padding": "x" * 60},
        )

    # Emit routine operational events without incident ID (rotates operational log without filling permanent archive)
    for i in range(15):
        logger.log(
            event_type="HEALTH_CHECK_OK",
            service_name="api-gateway",
            component="monitor",
            incident_id=None,
            lifecycle_state="HEALTHY",
            message=f"Routine health check tick {i}",
            details={"tick": i, "padding": "y" * 60},
        )

    # Verify operational log rotated (backup files exist)
    backups = list(temp_test_env.glob("operational_audit.*.jsonl"))
    assert len(backups) > 0, "Operational log files should have rotated"

    # Verify permanent archive exists and contains all 10 incident events
    assert perm_log.exists(), "Permanent archive file must exist"
    with open(perm_log, "r", encoding="utf-8") as f:
        perm_lines = [json.loads(line) for line in f if line.strip()]

    assert len(perm_lines) == 10, f"Permanent archive should contain all 10 incident events, got {len(perm_lines)}"
    for entry in perm_lines:
        assert entry["incident_id"] == target_incident_id
        assert "HEALTH_CHECK_OK" not in entry["event_type"]

    # Verify get_events_for_incident retrieves all 10 events
    retrieved = logger.get_events_for_incident(target_incident_id)
    assert len(retrieved) == 10
    step_indices = [e["details"]["step_index"] for e in retrieved]
    assert sorted(step_indices) == list(range(10))


# ==============================================================================
# 3. PDF Report AI Diagnosis Model Terminology (Task C Non-GNN)
# ==============================================================================

def test_pdf_report_generation_model_terminology(temp_test_env):
    """Task C in PDF report is accurately described as Random Forest with dependency graph

    context (non-GNN architecture), strictly avoiding incorrect GNN claims.
    """
    report_svc = IncidentReportService(
        reports_dir=str(temp_test_env / "reports"),
    )

    story = []
    styles = report_svc._configure_custom_styles(report_svc._get_sample_styles()) if hasattr(report_svc, "_get_sample_styles") else None
    from reportlab.lib.styles import getSampleStyleSheet
    sample_styles = getSampleStyleSheet()
    report_svc._configure_custom_styles(sample_styles)

    diag_payload = {
        "fault_type": "DATABASE_UNAVAILABLE",
        "confidence": 0.92,
        "top_root_cause": "postgres",
        "model_version": "autoheal-classifier-task_b-v1.0.0",
    }

    report_svc._build_ai_diagnosis_section(story, sample_styles, diag_payload)

    # Inspect the generated table contents
    table = story[1]  # SectionHeading is story[0], Table is story[1]
    cell_texts = []
    for row in table._cellvalues:
        for cell in row:
            if hasattr(cell, "text"):
                cell_texts.append(cell.text)

    combined_text = " ".join(cell_texts)
    assert "Random Forest with dependency graph context" in combined_text
    assert "non-GNN architecture" in combined_text
    # Ensure no naked GNN claim
    assert "Graph Neural Network" not in combined_text


# ==============================================================================
# 4. PDF Report Terminal State Distinction
# ==============================================================================

@pytest.mark.parametrize(
    "outcome,is_mutated,is_verified,expected_status,expected_badge_substring",
    [
        ("RESOLVED_AFTER_RECOVERY", True, True, "RESOLVED_AFTER_RECOVERY", "LIVE LAB EXECUTION"),
        ("RESOLVED_AFTER_RECOVERY", False, True, "RESOLVED_AFTER_RECOVERY", "SIMULATED LAB EXECUTION"),
        ("RECOVERED_EXTERNALLY", False, True, "RECOVERED_EXTERNALLY", "EXTERNAL RECOVERY"),
        ("FAILED", False, False, "FAILED", "RECOVERY ATTEMPT FAILED"),
        ("ESCALATED", False, False, "ESCALATED", "SAFETY INTERLOCK / POLICY ESCALATED"),
        ("CLOSED_NO_ACTION_REQUIRED", False, True, "CLOSED_NO_ACTION_REQUIRED", "CLOSED — NOMINAL BASELINE"),
    ],
)
def test_pdf_report_terminal_state_distinction(
    temp_test_env, outcome, is_mutated, is_verified, expected_status, expected_badge_substring
):
    """The PDF executive summary badge and status must explicitly distinguish between

    actual live remediation, dry-run simulation, external recovery, failure, and escalation.
    """
    report_svc = IncidentReportService(
        reports_dir=str(temp_test_env / "reports"),
    )
    from reportlab.lib.styles import getSampleStyleSheet
    styles = getSampleStyleSheet()
    report_svc._configure_custom_styles(styles)

    story = []
    incident_id = f"inc-{outcome.lower()}-test"
    inc_record = {"terminal_outcome": outcome, "service_name": "autoheal-demo-target"}
    diag_record = {"fault_type": "HIGH_LATENCY", "confidence": 0.88, "top_root_cause": "autoheal-demo-target"}
    prop_record = {"action_type": "RESTART_CONTAINER", "action_status": outcome}
    act_record = {"infrastructure_mutated": is_mutated, "status": "SUCCESS" if is_verified else "FAILED"}
    verif_record = {"is_verified": is_verified}
    audit_events = [
        {
            "event_type": "INCIDENT_RESOLVED" if is_verified else "RECOVERY_BLOCKED",
            "details": {"outcome": outcome},
        }
    ]

    report_svc._build_executive_summary(
        story=story,
        styles=styles,
        incident_id=incident_id,
        inc=inc_record,
        diag=diag_record,
        prop=prop_record,
        act=act_record,
        verif=verif_record,
        audit_events=audit_events,
    )

    # The badge is in a table flowable in the story
    found_badge = False
    for flowable in story:
        if hasattr(flowable, "_cellvalues"):
            for row in flowable._cellvalues:
                for cell in row:
                    text = getattr(cell, "text", "")
                    if expected_badge_substring in text:
                        found_badge = True
                        break

    assert found_badge, f"Expected badge containing '{expected_badge_substring}' for outcome '{outcome}'"


# ==============================================================================
# 5. Docker Execution Adapter Target Restrictions and Labels
# ==============================================================================

def test_docker_adapter_target_restrictions_and_labels():
    """In live remediation mode, DockerExecutionAdapter strictly restricts execution

    to 'autoheal-demo-target' and verifies container ownership label 'disposable-demo-target'.
    """
    adapter = DockerExecutionAdapter(live_remediation_enabled=True)

    # Test 5A: Target is web-service (must be rejected)
    req_web = ActionRequest(
        action_id="act-test-web",
        incident_id="inc-test-01",
        action_type=RecoveryActionType.RESTART_CONTAINER,
        target_resource="web-service",
    )
    res_web = adapter.execute(req_web)
    assert res_web.status == "REJECTED"
    assert "not authorized for live execution" in res_web.output_message
    assert res_web.infrastructure_mutated is False

    # Test 5B: Target is postgres (must be rejected)
    req_pg = ActionRequest(
        action_id="act-test-pg",
        incident_id="inc-test-02",
        action_type=RecoveryActionType.RESTART_CONTAINER,
        target_resource="postgres",
    )
    res_pg = adapter.execute(req_pg)
    assert res_pg.status == "REJECTED"
    assert res_pg.infrastructure_mutated is False

    # Test 5C: Target is autoheal-demo-target, but container has wrong/missing ownership label
    req_demo = ActionRequest(
        action_id="act-test-demo",
        incident_id="inc-test-03",
        action_type=RecoveryActionType.RESTART_CONTAINER,
        target_resource="autoheal-demo-target",
    )
    with patch.object(
        adapter,
        "_run_docker_command",
        return_value=(0, "c1234567890ab|autoheal-demo-target|python:3.12-alpine|wrong-ownership|isolated-lab|autoheal-demo|running", ""),
    ):
        res_label_mismatch = adapter.execute(req_demo)
        assert res_label_mismatch.status == "REJECTED"
        assert "ownership label mismatch" in res_label_mismatch.output_message
        assert res_label_mismatch.infrastructure_mutated is False

    # Test 5D: Target is autoheal-demo-target with correct ownership label -> succeeds against verified container ID
    recorded_commands = []
    def mock_run_cmd(args):
        recorded_commands.append(list(args))
        if "restart" in args:
            return 0, "c1234567890ab restarted", ""
        if "inspect" in args:
            format_str = args[2] if len(args) > 2 else ""
            if "autoheal.demo.ownership" in format_str:
                return 0, "c1234567890ab|autoheal-demo-target|python:3.12-alpine|disposable-demo-target|isolated-lab|autoheal-demo|running", ""
            return 0, "c1234567890ab|running|1|2026-11-02T10:00:00Z", ""
        return 0, "", ""

    with patch.object(adapter, "_run_docker_command", side_effect=mock_run_cmd):
        res_success = adapter.execute(req_demo)
        assert res_success.status == "SUCCESS"
        assert res_success.infrastructure_mutated is True
        # Verify restart was executed against container ID, not raw name
        restart_cmd = next(c for c in recorded_commands if "restart" in c)
        assert "c1234567890ab" in restart_cmd
        assert "autoheal-demo-target" not in restart_cmd

    # Test 5E: Compose project mismatch (must be rejected)
    with patch.object(
        adapter,
        "_run_docker_command",
        return_value=(0, "c1234567890ab|autoheal-demo-target|python:3.12-alpine|disposable-demo-target|isolated-lab|wrong-project|running", ""),
    ):
        res_proj_mismatch = adapter.execute(req_demo)
        assert res_proj_mismatch.status == "REJECTED"
        assert "compose project mismatch" in res_proj_mismatch.output_message
        assert res_proj_mismatch.infrastructure_mutated is False

    # Test 5F: Operator confirmation callback declines mutation
    adapter_with_cb = DockerExecutionAdapter(
        live_remediation_enabled=True,
        confirmation_callback=lambda meta: False,  # operator declines
    )
    with patch.object(adapter_with_cb, "_run_docker_command", side_effect=mock_run_cmd):
        res_declined = adapter_with_cb.execute(req_demo)
        assert res_declined.status == "REJECTED"
        assert "confirmation declined" in res_declined.output_message
        assert res_declined.infrastructure_mutated is False
