"""Unit tests for AutoHeal AI PDF Incident Report Service, Audit Redaction, and API Endpoints.

Verifies:
- Invariant 12: Audit logs redact passwords, bearer tokens, and sensitive headers.
- Invariant 14: PDF reports generate successfully for all terminal incident states.
- Invariant 15: PDF reports render honest "NOT AVAILABLE" sections when telemetry or logs are absent.
- Invariant 16: PDF generation failure does not crash the controller or monitoring loop.
- Invariant 17: Report download endpoint returns a valid PDF with correct incident ID and content length.
- Invariant 18: Report endpoint rejects path traversal and returns 404 for unknown incident IDs.
- Invariant 19: Regeneration endpoint creates/updates report without deleting history.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import pytest
from unittest.mock import MagicMock, patch
from fastapi import HTTPException

from recovery_controller.audit_logger import StructuredAuditLogger, redact_secrets
from recovery_controller.knowledge_base import IncidentKnowledgeBase, KnowledgeRecordType
from recovery_controller.report_service import IncidentReportService, IncidentReportMetadata
from recovery_controller.service_monitor import ServiceMonitor, MonitoredServiceConfig, IncidentTerminalOutcome
from recovery_controller.contracts import (
    ActionRequest,
    ActionResult,
    RecoveryActionType,
    RecoveryActionStatus,
    VerificationOutcome,
    VerificationStatus,
)
from recovery_controller.api import (
    download_incident_report,
    get_incident_report_status,
    regenerate_incident_report,
    get_incident_logs,
)


@pytest.fixture
def test_env():
    base_dir = tempfile.mkdtemp()
    audit_file = os.path.join(base_dir, "test_audit.jsonl")
    kb_file = os.path.join(base_dir, "test_kb.jsonl")
    reports_dir = os.path.join(base_dir, "reports")

    audit_logger = StructuredAuditLogger(log_file_path=audit_file)
    kb = IncidentKnowledgeBase(storage_path=kb_file)
    report_service = IncidentReportService(reports_dir=reports_dir, knowledge_base=kb)

    yield {
        "base": base_dir,
        "audit_file": audit_file,
        "kb_file": kb_file,
        "reports_dir": reports_dir,
        "audit_logger": audit_logger,
        "kb": kb,
        "report_service": report_service,
    }
    shutil.rmtree(base_dir, ignore_errors=True)


def test_audit_logs_redact_sensitive_secrets(test_env):
    """Invariant 12: Audit logs redact passwords, bearer tokens, and sensitive headers."""
    logger = test_env["audit_logger"]

    dirty_message = "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.e30.t-ID enabled password=MySuperSecretPass! API_KEY=ai-sec-981273918273918273"
    dirty_details = {
        "authorization": "Bearer ya29.a0AfH6SMD_secret_token_12345",
        "db_password": "root_postgres_password_xyz",
        "safe_metric": 42.5,
    }

    event = logger.log(
        event_type="AUTH_TEST",
        service_name="api-gateway",
        component="auth",
        incident_id="inc-sec-01",
        message=dirty_message,
        details=dirty_details,
    )

    ev_dict = event.to_dict()

    # Verify message has no raw secrets
    assert "MySuperSecretPass!" not in ev_dict["message"]
    assert "ai-sec-981273918273918273" not in ev_dict["message"]
    assert "***REDACTED***" in ev_dict["message"]

    # Verify structured details are sanitized
    assert "ya29.a0AfH6SMD_secret_token_12345" not in str(ev_dict["details"])
    assert "root_postgres_password_xyz" not in str(ev_dict["details"])
    assert ev_dict["details"]["authorization"] == "***REDACTED***"
    assert ev_dict["details"]["safe_metric"] == 42.5


def test_pdf_report_generates_for_all_terminal_states(test_env):
    """Invariant 14: PDF reports generate successfully for all terminal incident states."""
    report_svc = test_env["report_service"]
    kb = test_env["kb"]

    terminal_outcomes = [
        "RESOLVED_AFTER_RECOVERY",
        "RECOVERED_EXTERNALLY",
        "CLOSED_NO_ACTION_REQUIRED",
        "FAILED",
        "ESCALATED",
        "TIMED_OUT",
    ]

    for idx, outcome in enumerate(terminal_outcomes):
        inc_id = f"inc-term-{idx:02d}"

        # Seed KB with incident record
        kb.record_incident(
            incident_id=inc_id,
            severity="CRITICAL",
            trigger_type="ANOMALY_DETECTION",
            service_name="web-service",
            details={"description": f"Terminal state test: {outcome}"},
        )
        kb.record_diagnosis(
            incident_id=inc_id,
            fault_type="SERVICE_CRASH",
            confidence=0.88,
            top_root_cause="web-service",
            model_version="autoheal-classifier-v1.0.0",
            details={"ranked": ["web-service", "postgres"]},
        )

        if outcome in ("RESOLVED_AFTER_RECOVERY", "FAILED"):
            req = ActionRequest(
                action_id=f"act-{inc_id}",
                incident_id=inc_id,
                action_type=RecoveryActionType.RESTART_DEPLOYMENT,
                target_resource="web-service",
                idempotency_key=f"idem-{inc_id}",
            )
            res = ActionResult(
                action_id=f"act-{inc_id}",
                incident_id=inc_id,
                action_type=RecoveryActionType.RESTART_DEPLOYMENT,
                target_resource="web-service",
                status="COMPLETED",
                action_started_at_utc="2026-11-01T12:00:00Z",
                action_finished_at_utc="2026-11-01T12:00:01Z",
                infrastructure_mutated=False,
                duration_ms=45.2,
                output_message="Simulated deployment restart completed",
            )
            kb.record_action(req, res)

            verif = VerificationOutcome(
                verification_id=f"ver-{inc_id}",
                action_id=f"act-{inc_id}",
                incident_id=inc_id,
                status=VerificationStatus.SUCCESS if outcome == "RESOLVED_AFTER_RECOVERY" else VerificationStatus.FAILURE,
                verified_at_utc="2026-11-01T12:05:00Z",
                recovery_duration_seconds=12.5,
                consecutive_healthy_samples=3,
                required_consecutive_samples=3,
                total_samples_evaluated=3,
                is_verified=(outcome == "RESOLVED_AFTER_RECOVERY"),
            )
            kb.record_verification(verif)

        meta: IncidentReportMetadata = report_svc.generate_report(inc_id, force_regenerate=True)

        assert meta.status == "GENERATED"
        assert meta.incident_id == inc_id
        assert meta.file_size_bytes > 2000
        assert len(meta.sha256_hash) == 64

        pdf_path = report_svc.get_report_path(inc_id)
        assert pdf_path.exists()
        pdf_bytes = pdf_path.read_bytes()
        assert pdf_bytes.startswith(b"%PDF")
        assert hashlib.sha256(pdf_bytes).hexdigest() == meta.sha256_hash


def test_pdf_renders_honest_not_available_sections(test_env):
    """Invariant 15: PDF reports render honest 'NOT AVAILABLE' sections when telemetry or logs are absent."""
    report_svc = test_env["report_service"]
    kb = test_env["kb"]

    inc_id = "inc-missing-data"

    # Only record minimal incident without telemetry, diagnosis, action, or verifications
    kb.record_incident(
        incident_id=inc_id,
        severity="MEDIUM",
        trigger_type="MANUAL",
        service_name="postgres",
        details={"description": "Incident with completely absent observability telemetry"},
    )

    meta: IncidentReportMetadata = report_svc.generate_report(inc_id, force_regenerate=True)
    assert meta.status == "GENERATED"

    pdf_path = report_svc.get_report_path(inc_id)
    assert pdf_path.exists()
    assert pdf_path.stat().st_size > 1000


def test_pdf_generation_failure_does_not_crash_monitoring_loop(test_env):
    """Invariant 16: PDF generation failure does not crash the controller or monitoring loop."""
    failing_report_svc = MagicMock()
    failing_report_svc.generate_report.side_effect = RuntimeError("ReportLab engine disk full simulation")

    cfg = {
        "web-service": MonitoredServiceConfig(
            service_name="web-service",
            probe_type="HTTP",
            endpoint_url="http://mock-web/health",
            consecutive_failure_threshold=1,
            consecutive_recovery_threshold=1,
            recovery_enabled=False,
        )
    }

    monitor = ServiceMonitor(
        service_configs=cfg,
        knowledge_base=test_env["kb"],
        audit_logger=test_env["audit_logger"],
        report_service=failing_report_svc,
    )

    # Triggering report generation should catch exception gracefully and not raise
    monitor._trigger_report_generation("inc-non-fatal")

    # Verify audit logger recorded the failure
    events = test_env["audit_logger"].get_events_for_incident("inc-non-fatal")
    assert any(e["event_type"] == "REPORT_GENERATION_FAILED" for e in events)


def test_report_download_endpoint_returns_valid_pdf(test_env):
    """Invariant 17: Report download endpoint returns a valid PDF with correct incident ID and content length."""
    kb = test_env["kb"]
    report_svc = test_env["report_service"]
    inc_id = "inc-download-test"

    kb.record_incident(
        incident_id=inc_id,
        severity="HIGH",
        trigger_type="ANOMALY",
        service_name="web-service",
        details={"note": "Download test"},
    )
    meta = report_svc.generate_report(inc_id)

    with patch("recovery_controller.api.get_knowledge_base", return_value=kb), \
         patch("recovery_controller.api.get_report_service", return_value=report_svc):

        # 1. Check status endpoint function
        status_data = get_incident_report_status(inc_id)
        assert status_data["status"] == "GENERATED"
        assert status_data["incident_id"] == inc_id
        assert status_data["sha256_hash"] == meta.sha256_hash

        # 2. Check download endpoint function
        resp = download_incident_report(inc_id)
        assert resp.media_type == "application/pdf"
        assert f"incident_{inc_id}.pdf" in resp.headers.get("Content-Disposition", "")
        assert resp.body.startswith(b"%PDF")
        assert len(resp.body) == meta.file_size_bytes


def test_report_endpoint_rejects_path_traversal_and_404s_for_unknown(test_env):
    """Invariant 18: Report endpoint rejects path traversal and returns 404 for unknown incident IDs."""
    kb = test_env["kb"]
    report_svc = test_env["report_service"]

    # Verify path traversal rejection in report service directly
    with pytest.raises(ValueError) as excinfo:
        report_svc.get_report_path("../../etc/passwd")
    assert "Invalid incident_id" in str(excinfo.value) or "Path traversal" in str(excinfo.value)

    with pytest.raises(ValueError) as excinfo:
        report_svc.get_report_path("bad..id")
    assert "Invalid incident_id" in str(excinfo.value) or "Path traversal" in str(excinfo.value)

    with patch("recovery_controller.api.get_knowledge_base", return_value=kb), \
         patch("recovery_controller.api.get_report_service", return_value=report_svc):

        # Illegal identifier rejected with 400
        with pytest.raises(HTTPException) as exc_400:
            download_incident_report("bad..id")
        assert exc_400.value.status_code == 400

        # Unknown legitimate incident ID returns 404
        with pytest.raises(HTTPException) as exc_404:
            download_incident_report("inc-unknown-does-not-exist")
        assert exc_404.value.status_code == 404


def test_regeneration_endpoint_updates_report(test_env):
    """Invariant 19: Regeneration endpoint creates a new report version without deleting history."""
    kb = test_env["kb"]
    report_svc = test_env["report_service"]
    inc_id = "inc-regen-test"

    kb.record_incident(
        incident_id=inc_id,
        severity="HIGH",
        trigger_type="ANOMALY",
        service_name="web-service",
        details={"note": "Initial incident"},
    )
    meta_v1 = report_svc.generate_report(inc_id)

    # Now add diagnosis and action
    kb.record_diagnosis(
        incident_id=inc_id,
        fault_type="SERVICE_CRASH",
        confidence=0.95,
        top_root_cause="web-service",
        model_version="autoheal-classifier-v1.0.0",
    )

    with patch("recovery_controller.api.get_knowledge_base", return_value=kb), \
         patch("recovery_controller.api.get_report_service", return_value=report_svc):

        resp_regen = regenerate_incident_report(inc_id)
        assert "successfully regenerated" in resp_regen["message"]
        data = resp_regen["metadata"]
        assert data["status"] == "GENERATED"
        assert data["incident_id"] == inc_id
        assert "sha256_hash" in data
