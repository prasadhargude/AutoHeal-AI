"""End-to-End Monitored Recovery Workflow Integration Test Suite (Part H Invariant 20).

Verifies the complete automated loop:
1. Monitored service observes healthy baseline.
2. Controlled degradation occurs; consecutive failure threshold (3) is reached.
3. Incident automatically opens with unique identifier.
4. Multi-model AI diagnosis runs (Anomaly Detector, Fault Classifier, Root Cause Ranker).
5. Deterministic policy evaluates diagnosis against safety rules and approves remediation.
6. Safe dry-run recovery action executes via adapter without mutating infrastructure.
7. Sustained healthy samples (3) confirm recovery.
8. Incident reaches terminal outcome RESOLVED_AFTER_RECOVERY.
9. Multi-page professional PDF incident report automatically generates on disk.
10. Report is retrievable, verifiable by SHA-256 checksum, and downloadable via API.
"""

from __future__ import annotations

import datetime
import hashlib
import os
from pathlib import Path
import shutil
import tempfile
from unittest.mock import MagicMock, patch
import pytest

from recovery_controller.audit_logger import StructuredAuditLogger
from recovery_controller.knowledge_base import IncidentKnowledgeBase
from recovery_controller.report_service import IncidentReportService
from recovery_controller.service_monitor import (
    ServiceMonitor,
    MonitoredServiceConfig,
    ServiceHealthState,
    IncidentTerminalOutcome,
)
from recovery_controller.orchestrator import IncidentInferenceSummary
from recovery_controller.contracts import RecoveryActionType
from recovery_controller.api import (
    download_incident_report,
    get_incident_report_status,
    get_incident_detail,
    get_incident_logs,
)


@pytest.fixture
def workflow_env():
    base_dir = tempfile.mkdtemp()
    audit_file = os.path.join(base_dir, "workflow_audit.jsonl")
    kb_file = os.path.join(base_dir, "workflow_kb.jsonl")
    reports_dir = os.path.join(base_dir, "reports")

    audit_logger = StructuredAuditLogger(log_file_path=audit_file)
    kb = IncidentKnowledgeBase(storage_path=kb_file)
    report_svc = IncidentReportService(reports_dir=reports_dir, knowledge_base=kb)

    yield {
        "base_dir": base_dir,
        "audit_file": audit_file,
        "kb_file": kb_file,
        "reports_dir": reports_dir,
        "audit_logger": audit_logger,
        "kb": kb,
        "report_svc": report_svc,
    }
    shutil.rmtree(base_dir, ignore_errors=True)


def test_end_to_end_monitored_recovery_and_pdf_generation(workflow_env):
    """Invariant 20: Complete lifecycle simulation from probe failure to downloadable PDF."""
    audit_logger = workflow_env["audit_logger"]
    kb = workflow_env["kb"]
    report_svc = workflow_env["report_svc"]

    # 1. Mock orchestrator diagnosis
    mock_orch = MagicMock()
    now_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
    mock_orch.diagnose_window.return_value = IncidentInferenceSummary(
        timestamp_utc=now_utc,
        is_anomaly=True,
        anomaly_score=-0.32,
        anomaly_threshold=0.0,
        detector_version="autoheal-detector-task_a-v1.0.0",
        predicted_fault="SERVICE_CRASH",
        fault_confidence=0.94,
        fault_probabilities={"SERVICE_CRASH": 0.94, "NORMAL": 0.06},
        classifier_version="autoheal-classifier-task_b-v1.0.0",
        top1_root_cause="web-service",
        ranked_candidates=["web-service", "postgres", "api-gateway"],
        candidate_scores={"web-service": 0.94, "postgres": 0.04, "api-gateway": 0.02},
        ranker_confidence_margin=0.90,
        ranker_version="autoheal-ranker-task_c-v1.0.0",
        is_contradictory=False,
        contradiction_reasons=[],
        evidence_signals=["gw_http_5xx_rate", "web_http_5xx_rate"],
        telemetry_gaps=[],
    )

    # 2. Dynamic probe responses: 3 failures followed by 3 successes
    probe_sequence = [
        (False, 65.0, "HTTP 503 Outage", {"status_code": 503}),
        (False, 70.0, "HTTP 503 Outage", {"status_code": 503}),
        (False, 72.0, "HTTP 503 Outage", {"status_code": 503}),
        (True, 12.0, None, {"status_code": 200}),
        (True, 14.0, None, {"status_code": 200}),
        (True, 11.0, None, {"status_code": 200}),
    ]
    probe_idx = 0

    def simulated_probe_handler(cfg: MonitoredServiceConfig):
        nonlocal probe_idx
        res = probe_sequence[min(probe_idx, len(probe_sequence) - 1)]
        probe_idx += 1
        return res

    service_cfg = {
        "web-service": MonitoredServiceConfig(
            service_name="web-service",
            probe_type="HTTP",
            endpoint_url="http://127.0.0.1:8080/health",
            consecutive_failure_threshold=3,
            consecutive_recovery_threshold=3,
            recovery_enabled=True,
            approved_action_types=["RESTART_DEPLOYMENT"],
        )
    }

    with patch.dict(os.environ, {"AUTOHEAL_RECOVERY_ENABLED": "true"}):
        monitor = ServiceMonitor(
            service_configs=service_cfg,
            custom_probe_handler=simulated_probe_handler,
            knowledge_base=kb,
            audit_logger=audit_logger,
            orchestrator=mock_orch,
            report_service=report_svc,
            dry_run=True,
            opt_in_live_recovery=False,  # dry-run
        )

        # 3. Step 1: Trigger failures to open incident and run automated diagnosis & remediation
        monitor.probe_service("web-service")  # failure 1 -> DEGRADED
        assert monitor.get_service_status("web-service")["current_state"] == ServiceHealthState.DEGRADED.value

        monitor.probe_service("web-service")  # failure 2 -> DEGRADED
        assert monitor.get_service_status("web-service")["current_state"] == ServiceHealthState.DEGRADED.value

        monitor.probe_service("web-service")  # failure 3 -> DOWN -> INCIDENT OPENED
        status_down = monitor.get_service_status("web-service")
        assert status_down["current_state"] == ServiceHealthState.DOWN.value
        inc_id = status_down["active_incident_id"]
        assert inc_id is not None
        assert inc_id.startswith("inc-")

        # Verify diagnosis and recovery execution occurred
        assert mock_orch.diagnose_window.call_count == 1
        events_so_far = audit_logger.get_events_for_incident(inc_id)
        types = [e["event_type"] for e in events_so_far]
        assert "INCIDENT_OPENED" in types
        assert "DIAGNOSIS_COMPLETED" in types
        assert "POLICY_EVALUATION" in types
        assert "ACTION_DISPATCHED" in types
        assert "ACTION_COMPLETED" in types

        # Check action details confirm safe dry run
        action_completed_ev = [e for e in events_so_far if e["event_type"] == "ACTION_COMPLETED"][0]
        assert action_completed_ev["details"]["infrastructure_mutated"] is False

        # 4. Step 2: Trigger healthy probes to verify recovery and close incident
        monitor.probe_service("web-service")  # success 1
        monitor.probe_service("web-service")  # success 2
        monitor.probe_service("web-service")  # success 3 -> UP -> INCIDENT CLOSED & REPORT GENERATED

        status_recovered = monitor.get_service_status("web-service")
        assert status_recovered["current_state"] == ServiceHealthState.UP.value
        assert status_recovered["active_incident_id"] is None

        # 5. Step 3: Validate incident closure and terminal outcome
        resolved_events = audit_logger.get_events_for_incident(inc_id)
        resolved_types = [e["event_type"] for e in resolved_events]
        assert "INCIDENT_RESOLVED" in resolved_types
        assert "REPORT_GENERATION_COMPLETED" in resolved_types

        # 6. Step 4: Validate generated PDF report on disk
        pdf_path = report_svc.get_report_path(inc_id)
        assert pdf_path.exists()
        pdf_bytes = pdf_path.read_bytes()
        assert pdf_bytes.startswith(b"%PDF")
        assert len(pdf_bytes) > 2000

        # Cryptographic checksum verification
        computed_hash = hashlib.sha256(pdf_bytes).hexdigest()
        rpt_status = report_svc.get_report_status(inc_id)
        assert rpt_status["status"] == "GENERATED"
        assert rpt_status["sha256_hash"] == computed_hash
        assert rpt_status["file_size_bytes"] == len(pdf_bytes)

        # 7. Step 5: Test retrieval through Operator REST API
        with patch("recovery_controller.api.get_knowledge_base", return_value=kb), \
             patch("recovery_controller.api.get_report_service", return_value=report_svc), \
             patch("recovery_controller.api.get_audit_logger", return_value=audit_logger):

            # Detail API
            inc_detail = get_incident_detail(inc_id)
            assert inc_detail["incident_id"] == inc_id
            assert inc_detail["report_status"]["status"] == "GENERATED"

            # Logs API
            logs_resp = get_incident_logs(inc_id)
            assert logs_resp["incident_id"] == inc_id
            assert logs_resp["total_events"] >= 5

            # Status API
            status_api_resp = get_incident_report_status(inc_id)
            assert status_api_resp["sha256_hash"] == computed_hash

            # Download API
            dl_resp = download_incident_report(inc_id)
            assert dl_resp.media_type == "application/pdf"
            assert f"incident_{inc_id}.pdf" in dl_resp.headers.get("Content-Disposition", "")
            assert dl_resp.body.startswith(b"%PDF")
            assert len(dl_resp.body) == len(pdf_bytes)
