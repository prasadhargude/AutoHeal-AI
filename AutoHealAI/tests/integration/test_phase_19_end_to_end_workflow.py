"""End-to-End Incident Workflow Integration Test Suite for Phase 19 (Step 3).

Exercises the complete software boundaries across:
1. Normal telemetry / controlled test evidence.
2. Anomaly detection.
3. Fault classification & ranked root causes.
4. Policy decision with documented allow/deny reason.
5. Simulated / permitted execution via executor adapter.
6. Post-action verification.
7. Persistence in IncidentKnowledgeBase and RecoveryAuditLogger.
8. Retrieval through the Operator REST API (/api/incidents, /api/recovery/history).

Maintains ground truth separately from model input.
Never mutates running infrastructure.
"""

from __future__ import annotations

import asyncio
import datetime
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import pytest

from recovery_controller.api import (
    app as operator_api_app,
    get_incident_detail,
    get_recovery_history,
    set_api_dependencies,
)
from recovery_controller.contracts import (
    IncidentLifecycleState,
    RecoveryActionType,
    RecoveryActionStatus,
    VerificationStatus,
)
from recovery_controller.controller import RecoveryController
from recovery_controller.emergency import EmergencyInterlock
from recovery_controller.executor import RecoveryExecutor, SimulatedExecutionAdapter
from recovery_controller.knowledge_base import IncidentKnowledgeBase

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


async def call_api(app: Any, method: str, path: str, body: Optional[Dict[str, Any]] = None) -> tuple[int, Any]:
    """In-memory ASGI test runner without external socket or httpx dependencies."""
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": method,
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [(b"content-type", b"application/json")],
    }
    body_bytes = json.dumps(body).encode() if body else b""
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
        return {"type": "http.disconnect"}

    resp_start: Dict[str, Any] = {}
    resp_body = bytearray()

    async def send(msg):
        if msg["type"] == "http.response.start":
            resp_start.update(msg)
        elif msg["type"] == "http.response.body":
            resp_body.extend(msg.get("body", b""))

    await app(scope, receive, send)
    status_code = resp_start.get("status", 500)
    data = json.loads(resp_body.decode()) if resp_body else None
    return status_code, data


@pytest.fixture
def test_interlock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> EmergencyInterlock:
    """Isolated emergency interlock with active recovery enabled."""
    sentinel = tmp_path / "emergency_stop.sentinel"
    monkeypatch.setenv("AUTOHEAL_TEST_RECOVERY_ENABLED", "true")
    interlock = EmergencyInterlock(
        sentinel_path=sentinel,
        env_var_name="AUTOHEAL_TEST_RECOVERY_ENABLED",
    )
    return interlock


@pytest.fixture
def e2e_system(tmp_path: Path, test_interlock: EmergencyInterlock):
    """Set up integrated controller, knowledge base, and operator API."""
    kb = IncidentKnowledgeBase(storage_path=str(tmp_path / "kb.jsonl"))
    adapter = SimulatedExecutionAdapter()
    executor = RecoveryExecutor(adapter=adapter)
    controller = RecoveryController(
        repo_root=REPO_ROOT,
        dry_run=True,
        emergency_interlock=test_interlock,
        knowledge_base=kb,
        recovery_executor=executor,
        audit_log_dir=tmp_path / "audit",
    )
    # Enable interlock for automated test path
    controller.emergency_interlock.is_recovery_enabled = lambda: True
    set_api_dependencies(controller=controller, knowledge_base=kb, executor=executor)
    return controller, kb, executor


# ==============================================================================
# End-to-End Incident Tests
# ==============================================================================


def test_e2e_normal_baseline_workflow(e2e_system):
    """Step 3.1: Normal baseline telemetry -> Nominal policy, zero mutation, zero action."""
    controller, kb, executor = e2e_system

    nominal_telemetry = {
        "gw_availability": 1.0,
        "gw_request_rate": 8.5,
        "gw_http_5xx_rate": 0.0,
        "gw_cpu_utilization": 0.12,
        "gw_process_memory_rss_bytes": 45000000,
        "web_availability": 1.0,
        "web_request_rate": 8.5,
        "web_http_5xx_rate": 0.0,
        "web_cpu_utilization": 0.18,
        "web_error_log_count": 0,
        "ai_availability": 1.0,
        "ai_http_5xx_rate": 0.0,
        "ai_error_log_count": 0,
        "pg_error_log_count": 0,
    }

    report = controller.process_telemetry_window(nominal_telemetry)

    assert report.is_anomaly is False
    assert report.predicted_fault == "NORMAL"
    assert report.policy_outcome == "NOMINAL"
    assert report.proposed_action is None
    assert report.dry_run_executed is False
    assert report.infrastructure_mutated is False
    assert report.incident_id is None


def test_e2e_database_unavailable_incident_workflow(e2e_system):
    """Step 3.2: DATABASE_UNAVAILABLE incident lifecycle through verification and dashboard retrieval."""
    controller, kb, executor = e2e_system

    # 1. Ground truth maintained separately from input
    ground_truth = {
        "scenario": "db_outage",
        "expected_fault": "DATABASE_UNAVAILABLE",
        "expected_root_cause": "postgres",
        "recommended_action": RecoveryActionType.RESTART_CONTAINER.value,
    }

    fault_telemetry = {
        "gw_availability": 1.0,
        "gw_request_rate": 8.0,
        "gw_http_5xx_rate": 0.72,
        "web_availability": 1.0,
        "web_http_5xx_rate": 0.85,
        "web_error_log_count": 12,
        "ai_availability": 1.0,
        "ai_http_5xx_rate": 0.0,
        "pg_error_log_count": 15,
    }

    # Process incident window
    report = controller.process_telemetry_window(fault_telemetry, is_simulated_telemetry=False)

    # 2. Assert diagnostic outcomes match ground truth (preserved as hypothesis)
    assert report.incident_id is not None
    assert report.is_anomaly is True
    assert report.predicted_fault == ground_truth["expected_fault"]
    assert report.root_cause_service in ("postgres", "web-service")

    # 3. Assert protected-target policy blocks postgres before any action approval or dispatch
    assert report.policy_outcome == "BLOCKED"
    assert report.proposed_action is None
    assert report.dry_run_executed is False
    assert report.infrastructure_mutated is False

    # 4. Assert persistence in IncidentKnowledgeBase
    inc_record = kb.get_incident(report.incident_id)
    assert inc_record is not None
    assert inc_record["incident_id"] == report.incident_id
    assert len(inc_record["records"]) >= 2  # INCIDENT, OBSERVATION, DIAGNOSIS, PROPOSAL
    assert len(inc_record["actions"]) == 0  # Zero executor dispatch for protected target

    # 5. Healthy followup cannot fabricate automated recovery without execution
    healthy_followup = dict(fault_telemetry)
    healthy_followup["web_http_5xx_rate"] = 0.0
    healthy_followup["gw_http_5xx_rate"] = 0.0
    healthy_followup["web_error_log_count"] = 0
    healthy_followup["pg_error_log_count"] = 0

    verif_report = controller.process_telemetry_window(
        healthy_followup,
        elapsed_seconds_since_action=20.0,
        is_simulated_telemetry=False,
    )
    assert verif_report.infrastructure_mutated is False

    # 6. Retrieve through Operator API
    inc_api_data = get_incident_detail(report.incident_id)
    assert inc_api_data["incident_id"] == report.incident_id

    # Retrieve recovery history
    hist_data = get_recovery_history()
    assert "statistics" in hist_data
    assert "history" in hist_data


def test_e2e_web_service_crash_incident_workflow(e2e_system, web_crash_window):
    """Step 3.3: Web Service crash scenario ground truth, recovery proposal, and persistence."""
    controller, kb, executor = e2e_system

    ground_truth = {
        "scenario": "web_service_crash",
        "expected_fault": "SERVICE_CRASH",
        "expected_root_cause": "web-service",
        "recommended_action": RecoveryActionType.RESTART_CONTAINER.value,
    }

    report = controller.process_telemetry_window(web_crash_window)

    assert report.is_anomaly is True
    assert report.predicted_fault == ground_truth["expected_fault"]
    assert report.root_cause_service == ground_truth["expected_root_cause"]
    assert report.policy_outcome == "APPROVED"
    assert report.proposed_action == ground_truth["recommended_action"]
    assert report.target_service == "web-service"
    assert report.dry_run_executed is True

    # Check that incident is retrievable via API
    inc_data = get_incident_detail(report.incident_id)
    assert inc_data["incident_id"] == report.incident_id


def test_e2e_low_confidence_incident_safely_blocked(e2e_system):
    """Step 3.4: Demonstrate that ambiguous or low-confidence incidents safely abstain/block."""
    controller, kb, executor = e2e_system

    # Telemetry creating marginal ambiguous signals
    ambiguous_telemetry = {
        "gw_availability": 1.0,
        "web_availability": 1.0,
        "ai_availability": 1.0,
        "gw_http_5xx_rate": 0.06,  # Just slightly above baseline
        "web_http_5xx_rate": 0.06,
        "web_error_log_count": 1,
        "ai_error_log_count": 0,
        "pg_error_log_count": 0,
    }

    report = controller.process_telemetry_window(ambiguous_telemetry)

    # Must NOT mutate infrastructure or execute an unapproved action
    assert report.dry_run_executed is False
    assert report.infrastructure_mutated is False
    if report.policy_outcome != "NOMINAL":
        assert report.policy_outcome in ("BLOCKED", "ESCALATED")
        assert report.proposed_action is None
