"""Integration tests for the AutoHeal AI SRE Operations Platform backend API.

Verifies all new and updated REST endpoints across:
- Health & Overview (/api/health, /api/v1/health, /api/overview)
- Service Monitoring (/api/services, /api/services/{service_name})
- Incidents & 17-point investigation (/api/incidents, /api/incidents/{id})
- AI Orchestration pipeline (/api/orchestration/pipeline, /api/orchestration/incidents/{id})
- Fault & Recovery Lab scenarios and dry-run simulation (/api/fault-lab/*, /api/incidents/simulate-dry-run)
- Recovery Operations (/api/recovery/operations)
- Reports Center, inline PDF preview, download, and SHA-256 verification (/api/reports*)
- Audit & Logs search + secret redaction (/api/audit/events)
- Models & Evaluation (/api/models/evaluation)
- Telemetry & Settings (/api/telemetry/metrics, /api/settings)
- Frontend SPA catch-all & unknown /api/* 404 protection

Never mutates live infrastructure; uses isolated temporary storage.
"""

from __future__ import annotations

import asyncio
import datetime
import json
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlsplit
import pytest

from recovery_controller.api import app as api_app, set_api_dependencies
from recovery_controller.audit_logger import StructuredAuditLogger
from recovery_controller.controller import RecoveryController
from recovery_controller.emergency import EmergencyInterlock
from recovery_controller.executor import RecoveryExecutor, SimulatedExecutionAdapter
from recovery_controller.knowledge_base import IncidentKnowledgeBase
from recovery_controller.report_service import IncidentReportService, set_report_service
from recovery_controller.service_monitor import MonitoredServiceConfig, ServiceMonitor


async def call_asgi(
    method: str,
    url: str,
    body: Optional[Dict[str, Any]] = None,
) -> tuple[int, Dict[str, str], bytes]:
    """Invoke FastAPI ASGI app in-memory with query string support."""
    parsed = urlsplit(url)
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": method,
        "path": parsed.path,
        "raw_path": parsed.path.encode("utf-8"),
        "query_string": parsed.query.encode("utf-8"),
        "headers": [(b"content-type", b"application/json")],
    }
    body_bytes = json.dumps(body).encode("utf-8") if body is not None else b""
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

    await api_app(scope, receive, send)
    headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in resp_start.get("headers", [])}
    return resp_start.get("status", 500), headers, bytes(resp_body)


@pytest.fixture
def isolated_platform(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate KB, AuditLogger, ReportService, Controller, and ServiceMonitor to tmp_path."""
    monkeypatch.setenv("AUTOHEAL_RECOVERY_ENABLED", "true")
    monkeypatch.setenv("PROMETHEUS_URL", "http://127.0.0.1:59999")  # Unreachable fast fail

    kb = IncidentKnowledgeBase(storage_path=str(tmp_path / "kb.jsonl"))
    audit_logger = StructuredAuditLogger(log_file_path=str(tmp_path / "logs" / "incident_audit.jsonl"))
    report_svc = IncidentReportService(reports_dir=str(tmp_path / "reports"), knowledge_base=kb)
    executor = RecoveryExecutor(adapter=SimulatedExecutionAdapter())
    interlock = EmergencyInterlock(repo_root=tmp_path)
    controller = RecoveryController(
        dry_run=True,
        knowledge_base=kb,
        emergency_interlock=interlock,
    )

    configs = {
        "web-service": MonitoredServiceConfig(
            service_name="web-service",
            probe_type="HTTP",
            endpoint_url="http://localhost:8001/health",
            consecutive_failure_threshold=3,
            consecutive_recovery_threshold=3,
            dependencies=["postgres"],
            approved_action_types=["RESTART_CONTAINER", "FLUSH_CONNECTION_POOL"],
        ),
        "api-gateway": MonitoredServiceConfig(
            service_name="api-gateway",
            probe_type="HTTP",
            endpoint_url="http://localhost:3000/api/web/health",
            consecutive_failure_threshold=3,
            consecutive_recovery_threshold=3,
            dependencies=["web-service"],
            approved_action_types=["RELOAD_CONFIGURATION"],
        ),
    }

    monitor = ServiceMonitor(
        service_configs=configs,
        custom_probe_handler=lambda cfg: (True, 8.5, None, {"status_code": 200}),
        knowledge_base=kb,
        audit_logger=audit_logger,
        report_service=report_svc,
        orchestrator=controller.orchestrator,
        emergency_interlock=interlock,
        executor=SimulatedExecutionAdapter(),
        dry_run=True,
        opt_in_live_recovery=False,
    )
    # Seed 3 healthy baseline probes per service
    for svc_name in configs:
        for _ in range(3):
            monitor.probe_service(svc_name)

    set_api_dependencies(
        controller=controller,
        knowledge_base=kb,
        executor=executor,
        report_service=report_svc,
    )
    monkeypatch.setattr("recovery_controller.api.get_audit_logger", lambda: audit_logger)
    monkeypatch.setattr("recovery_controller.api.get_service_monitor", lambda: monitor)

    yield {
        "tmp_path": tmp_path,
        "kb": kb,
        "audit_logger": audit_logger,
        "report_svc": report_svc,
        "controller": controller,
        "monitor": monitor,
    }

    set_api_dependencies(None, None, None, None)
    set_report_service(None)


def test_overview_services_models_settings_and_telemetry(isolated_platform):
    """Verify core operational, monitoring, model integrity, telemetry, and settings endpoints."""
    # Health
    code, _, raw = asyncio.run(call_asgi("GET", "/api/v1/health"))
    assert code == 200
    health = json.loads(raw.decode())
    assert health["status"] == "UP"
    assert health["dry_run"] is True
    assert health["interlock_recovery_enabled"] is True

    # Overview
    code, _, raw = asyncio.run(call_asgi("GET", "/api/overview"))
    assert code == 200
    overview = json.loads(raw.decode())
    assert overview["service_summary"]["total"] == 2
    assert overview["service_summary"]["up"] == 2
    assert overview["environment_health"] == "HEALTHY"
    assert "report_summary" in overview

    # Services list & single service detail
    code, _, raw = asyncio.run(call_asgi("GET", "/api/services"))
    assert code == 200
    services_data = json.loads(raw.decode())
    assert len(services_data["services"]) == 2
    web_svc = next(s for s in services_data["services"] if s["name"] == "web-service")
    assert web_svc["status"]["current_state"] == "UP"
    assert web_svc["status"]["last_success_time_utc"] is not None

    code, _, raw = asyncio.run(call_asgi("GET", "/api/services/web-service"))
    assert code == 200
    svc_detail = json.loads(raw.decode())
    assert svc_detail["service_name"] == "web-service"
    assert len(svc_detail["probe_history"]) == 3

    # Unknown service -> 404
    code, _, _ = asyncio.run(call_asgi("GET", "/api/services/nonexistent-svc"))
    assert code == 404

    # Models & evaluation (from repository manifest + phase 19 JSON)
    code, _, raw = asyncio.run(call_asgi("GET", "/api/models/evaluation"))
    assert code == 200
    models_eval = json.loads(raw.decode())
    assert models_eval["model_registry"]["manifest_status"] == "VERIFIED"
    assert len(models_eval["model_registry"]["models"]) == 3
    task_c = next(m for m in models_eval["model_registry"]["models"] if "ranker" in m["model_id"])
    assert task_c["is_gnn"] is False
    assert "non-gnn" in task_c["architecture_note"].lower()
    assert "comparison_1_anomaly_detection" in models_eval["research_evaluation"]

    # Telemetry (handles unreachable Prometheus gracefully, serves probe history)
    code, _, raw = asyncio.run(call_asgi("GET", "/api/telemetry/metrics"))
    assert code == 200
    tel = json.loads(raw.decode())
    assert tel["prometheus"]["prometheus_available"] is False
    assert len(tel["service_monitor_series"]["services"]["web-service"]) == 3

    # Settings
    code, _, raw = asyncio.run(call_asgi("GET", "/api/settings"))
    assert code == 200
    settings = json.loads(raw.decode())
    assert settings["safety_and_recovery"]["dry_run_default"] is True
    assert settings["storage_and_retention"]["secrets_redaction_active"] is True


def test_fault_lab_dry_run_workflow_incident_detail_orchestration_and_pdf_center(isolated_platform):
    """End-to-end simulation in Fault Lab -> 17-point incident investigation -> Orchestration -> Reports Center."""
    # Scenarios catalog
    code, _, raw = asyncio.run(call_asgi("GET", "/api/fault-lab/scenarios"))
    assert code == 200
    sc_data = json.loads(raw.decode())
    assert sc_data["total"] >= 7
    web_crash = next(s for s in sc_data["scenarios"] if s["scenario_id"] == "SCN_SVC_CRASH_WEB")
    assert web_crash["status"] == "SUPPORTED"

    # Reject protected target and non-browser isolated_live mode
    code, _, _ = asyncio.run(
        call_asgi(
            "POST",
            "/api/incidents/simulate-dry-run",
            {"scenario_id": "SCN_SVC_CRASH_WEB", "target_service": "prometheus", "mode": "dry_run"},
        )
    )
    assert code == 403

    code, _, _ = asyncio.run(
        call_asgi(
            "POST",
            "/api/incidents/simulate-dry-run",
            {"scenario_id": "SCN_SVC_CRASH_WEB", "target_service": "web-service", "mode": "isolated_live"},
        )
    )
    assert code == 400

    # Run dry-run simulation
    code, _, raw = asyncio.run(
        call_asgi(
            "POST",
            "/api/incidents/simulate-dry-run",
            {"scenario_id": "SCN_SVC_CRASH_WEB", "target_service": "web-service", "mode": "dry_run"},
        )
    )
    assert code == 200
    sim_res = json.loads(raw.decode())
    assert sim_res["success"] is True
    assert sim_res["infrastructure_mutated"] is False
    inc_id = sim_res["incident_id"]
    assert inc_id.startswith("inc-web-service-")

    # 17-point Incident Investigation endpoint:
    # SCN_SVC_CRASH_WEB telemetry causes model to misclassify postgres/DATABASE_UNAVAILABLE;
    # model output is preserved, mismatch is flagged as hypothesis/warning, postgres is blocked,
    # zero executor dispatch occurs, and follow-up healthy probes close as RECOVERED_EXTERNALLY.
    code, _, raw = asyncio.run(call_asgi("GET", f"/api/incidents/{inc_id}"))
    assert code == 200
    inv = json.loads(raw.decode())
    assert inv["summary"]["incident_id"] == inc_id
    assert inv["summary"]["infrastructure_mutated"] is False
    assert inv["summary"]["terminal_outcome"] == "RECOVERED_EXTERNALLY"
    assert len(inv["what_happened"]["failure_probes"]) == 3
    assert inv["diagnosis"]["root_cause_ranking"]["is_gnn"] is False
    assert inv["diagnosis"]["is_confirmed_root_cause"] is False
    assert len(inv["diagnosis"]["root_cause_ranking"]["ranked_candidates"]) >= 1
    assert inv["diagnosis"]["diagnostic_integrity"]["ground_truth_mismatch"] is True
    assert len(inv["diagnosis"]["diagnostic_integrity"]["diagnostic_warnings"]) >= 1
    assert inv["policy_decision"]["outcome"] == "BLOCKED"
    assert inv["policy_decision"]["proposed_action"] is None
    assert inv["policy_decision"]["target_allowlist"]["is_protected"] is True
    assert inv["policy_decision"]["target_allowlist"]["in_allowlist"] is False
    assert inv["execution"]["executed"] is False
    assert inv["execution"]["infrastructure_mutated"] is False
    assert inv["what_was_fixed"]["what_changed"]
    assert inv["what_was_fixed"]["genuine_live_fix"] is False
    assert inv["verification"]["status"] == "SUCCESS"
    assert inv["verification"]["is_verified"] is True
    assert inv["verification"]["consecutive_healthy_samples"] == 3
    assert inv["report_status"]["status"] == "GENERATED"

    # Also verify safe DRY_RUN_SIMULATION on non-protected allowlisted target
    code_sim, _, raw_sim2 = asyncio.run(
        call_asgi(
            "POST",
            "/api/incidents/simulate-dry-run",
            {"scenario_id": "SCN_ISOLATED_DEMO_TARGET_OUTAGE", "target_service": "autoheal-demo-target", "mode": "dry_run"},
        )
    )
    assert code_sim == 200
    sim2 = json.loads(raw_sim2.decode())
    assert sim2["investigation"]["policy_decision"]["outcome"] == "APPROVED"
    assert sim2["investigation"]["summary"]["execution_mode"] == "DRY_RUN_SIMULATION"
    assert sim2["investigation"]["execution"]["executed"] is True
    assert sim2["investigation"]["execution"]["infrastructure_mutated"] is False

    # Incidents list filtering
    code, _, raw = asyncio.run(call_asgi("GET", f"/api/incidents?service=web-service&search={inc_id}"))
    assert code == 200
    inc_list = json.loads(raw.decode())
    assert inc_list["total"] >= 1
    assert inc_list["incidents"][0]["incident_id"] == inc_id

    # Orchestration pipeline trace bound to this incident
    code, _, raw = asyncio.run(call_asgi("GET", f"/api/orchestration/incidents/{inc_id}"))
    assert code == 200
    orch = json.loads(raw.decode())
    assert len(orch["pipeline_stages"]) == 8
    assert orch["incident_trace"]["incident_id"] == inc_id
    task_c_trace = orch["incident_trace"]["stages"]["task_c"]
    assert task_c_trace["output"]["is_gnn"] is False
    assert "non-gnn" in task_c_trace["output"]["algorithm"].lower()
    assert "not calibrated probabilities" in task_c_trace["output"]["note"].lower()

    # Recovery Operations summary
    code, _, raw = asyncio.run(call_asgi("GET", "/api/recovery/operations"))
    assert code == 200
    rec_ops = json.loads(raw.decode())
    assert rec_ops["counts"]["total_incidents"] >= 1
    assert "prometheus" in rec_ops["safety_policy"]["protected_infrastructure"]
    assert "postgres" in rec_ops["safety_policy"]["protected_infrastructure"]
    assert "postgres" not in rec_ops["safety_policy"]["permitted_targets"]

    # Reports Center listing + SHA-256 verification + inline PDF preview + attachment download
    code, _, raw = asyncio.run(call_asgi("GET", "/api/reports"))
    assert code == 200
    reports = json.loads(raw.decode())
    assert reports["total"] >= 1
    assert any(r["incident_id"] == inc_id for r in reports["reports"])

    code, _, raw = asyncio.run(call_asgi("GET", f"/api/reports/{inc_id}/verify"))
    assert code == 200
    verify = json.loads(raw.decode())
    assert verify["verified"] is True
    assert len(verify["sha256_hash"]) == 64

    code, headers_inline, pdf_bytes_inline = asyncio.run(
        call_asgi("GET", f"/api/incidents/{inc_id}/report?inline=true")
    )
    assert code == 200
    assert headers_inline["content-type"] == "application/pdf"
    assert headers_inline["content-disposition"].startswith("inline;")
    assert pdf_bytes_inline[:4] == b"%PDF"

    code, headers_dl, pdf_bytes_dl = asyncio.run(call_asgi("GET", f"/api/incidents/{inc_id}/report"))
    assert code == 200
    assert headers_dl["content-disposition"].startswith("attachment;")
    assert len(pdf_bytes_dl) == len(pdf_bytes_inline)


def test_fault_lab_observe_only_never_executes_recovery(isolated_platform):
    """Ensure observe_only mode detects & diagnoses without dispatching recovery."""
    code, _, raw = asyncio.run(
        call_asgi(
            "POST",
            "/api/incidents/simulate-dry-run",
            {"scenario_id": "SCN_SVC_CRASH_WEB", "target_service": "web-service", "mode": "observe_only"},
        )
    )
    assert code == 200
    res = json.loads(raw.decode())
    assert res["mode"] == "observe_only"
    assert res["infrastructure_mutated"] is False
    inv = res["investigation"]
    assert inv["execution"]["executed"] is False


def test_audit_search_secret_redaction_and_spa_routing(isolated_platform):
    """Verify Audit & Logs secret redaction, store metadata, and SPA routing safety."""
    audit_logger: StructuredAuditLogger = isolated_platform["audit_logger"]
    audit_logger.log(
        event_type="CUSTOM_CHECK",
        service_name="web-service",
        component="monitor",
        level="INFO",
        incident_id="inc-audit-test-01",
        correlation_id="corr-audit-01",
        message="Diagnostic payload recorded.",
        details={"api_key": "super-secret-value", "safe_metric": 42},
    )

    code, _, raw = asyncio.run(call_asgi("GET", "/api/audit/events?incident_id=inc-audit-test-01"))
    assert code == 200
    audit_res = json.loads(raw.decode())
    assert audit_res["total"] >= 1
    ev = audit_res["events"][0]
    assert ev["details"]["api_key"] == "***REDACTED***"
    assert ev["details"]["safe_metric"] == 42
    assert "operational_log" in audit_res["storage_info"]
    assert "permanent_archive" in audit_res["storage_info"]

    # Non-existent /api/* path must return 404 JSON rather than SPA index.html
    code, _, _ = asyncio.run(call_asgi("GET", "/api/nonexistent/route"))
    assert code == 404

    # Frontend SPA route serves built HTML when frontend/dist exists
    frontend_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist" / "index.html"
    if frontend_dist.exists():
        from fastapi.testclient import TestClient

        with TestClient(api_app) as client:
            resp = client.get("/reports")
            assert resp.status_code == 200
            assert "text/html" in resp.headers.get("content-type", "")
            assert "AutoHeal AI" in resp.text


def test_live_execution_evidence_substantiation_and_corrupted_report_handling(isolated_platform):
    """Verify historical verified live runs vs unsubstantiated live claims and corrupted PDF recovery."""
    kb: IncidentKnowledgeBase = isolated_platform["kb"]
    audit_logger: StructuredAuditLogger = isolated_platform["audit_logger"]
    rpt_svc: IncidentReportService = isolated_platform["report_svc"]

    # 1. Verified opt_in_lab incident with container restart proof + audit correlation
    verified_inc = "inc-live-verified-01"
    kb.record_incident(
        incident_id=verified_inc,
        severity="HIGH",
        trigger_type="HEALTH_PROBE_THRESHOLD",
        service_name="autoheal-demo-target",
        details={"error_message": "HTTP 503", "correlation_id": "corr-verified-01"},
    )
    audit_logger.log(
        event_type="ACTION_COMPLETED",
        service_name="autoheal-demo-target",
        component="executor",
        incident_id=verified_inc,
        action_id="act-verified-01",
        correlation_id="corr-verified-01",
        execution_status="SUCCESS",
        message="Verified live restart",
        details={"infrastructure_mutated": True},
    )
    from recovery_controller.contracts import (
        ActionRequest,
        ActionResult,
        RecoveryActionType,
        VerificationOutcome,
        VerificationStatus,
    )

    kb.record_action(
        ActionRequest(
            action_id="act-verified-01",
            incident_id=verified_inc,
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="autoheal-demo-target",
            idempotency_key="idem-v-01",
            parameters={"mode": "opt_in_lab"},
        ),
        ActionResult(
            action_id="act-verified-01",
            incident_id=verified_inc,
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="autoheal-demo-target",
            status="SUCCESS",
            action_started_at_utc="2026-11-17T11:41:27+00:00",
            action_finished_at_utc="2026-11-17T11:41:33+00:00",
            duration_ms=6000.0,
            command_exit_code=0,
            pre_action_state={"container_id": "23efde970338", "started_at": "2026-11-17T11:41:25Z"},
            post_action_state={"container_id": "23efde970338", "started_at": "2026-11-17T11:41:33Z"},
            output_message="23efde970338",
            infrastructure_mutated=True,
        ),
    )
    kb.record_verification(
        VerificationOutcome(
            verification_id="ver-v-01",
            action_id="act-verified-01",
            incident_id=verified_inc,
            status=VerificationStatus.SUCCESS,
            verified_at_utc="2026-11-17T11:41:38+00:00",
            recovery_duration_seconds=11.0,
            consecutive_healthy_samples=3,
            required_consecutive_samples=3,
            total_samples_evaluated=3,
            is_verified=True,
            measured_evidence={"status": "UP"},
        )
    )

    code, _, raw = asyncio.run(call_asgi("GET", f"/api/incidents/{verified_inc}"))
    assert code == 200
    inv_v = json.loads(raw.decode())
    assert inv_v["summary"]["execution_mode"] == "ISOLATED_LIVE_LAB"
    assert inv_v["summary"]["execution_evidence_verified"] is True
    assert inv_v["summary"]["action_requested"] is True
    assert inv_v["summary"]["restart_command_succeeded"] is True
    # Because sample_history is empty ([]), sustained recovery MUST NOT be labeled verified
    assert inv_v["summary"]["sustained_recovery_verified"] is False
    assert inv_v["summary"]["status"] == "RESTART_EXECUTED_UNVERIFIED"
    assert inv_v["verification"]["is_verified"] is False
    assert inv_v["verification"]["verification_limitation"] is not None
    assert inv_v["execution"]["container_id"] == "23efde970338"

    # 2. Unsubstantiated live execution claim (missing pre/post container state transition)
    fake_inc = "inc-live-unsubstantiated-02"
    kb.record_incident(
        incident_id=fake_inc,
        severity="HIGH",
        trigger_type="HEALTH_PROBE_THRESHOLD",
        service_name="autoheal-demo-target",
        details={"error_message": "HTTP 503"},
    )
    kb.record_action(
        ActionRequest(
            action_id="act-fake-02",
            incident_id=fake_inc,
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="autoheal-demo-target",
            idempotency_key="idem-f-02",
            parameters={"mode": "opt_in_lab"},
        ),
        ActionResult(
            action_id="act-fake-02",
            incident_id=fake_inc,
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="autoheal-demo-target",
            status="SUCCESS",
            action_started_at_utc="2026-11-17T11:41:27+00:00",
            action_finished_at_utc="2026-11-17T11:41:28+00:00",
            duration_ms=10.0,
            command_exit_code=None,
            pre_action_state={},
            post_action_state={},
            infrastructure_mutated=True,
        ),
    )
    code, _, raw = asyncio.run(call_asgi("GET", f"/api/incidents/{fake_inc}"))
    assert code == 200
    inv_f = json.loads(raw.decode())
    assert inv_f["summary"]["execution_mode"] == "UNVERIFIED_LIVE_CLAIM"
    assert inv_f["summary"]["execution_evidence_verified"] is False
    assert inv_f["summary"]["infrastructure_mutated"] is False
    assert "unverified" in inv_f["what_was_fixed"]["what_changed"].lower()

    # 3. Corrupted report detection + regeneration recovery
    rpt_svc.generate_report(verified_inc)
    pdf_path = rpt_svc.get_report_path(verified_inc)
    assert pdf_path.exists()

    # Corrupt stored PDF bytes intentionally
    pdf_path.write_text("CORRUPTED_NON_PDF_CONTENT", encoding="utf-8")

    code, _, raw = asyncio.run(call_asgi("GET", f"/api/reports/{verified_inc}/verify"))
    assert code == 200
    corrupt_check = json.loads(raw.decode())
    assert corrupt_check["verified"] is False
    assert corrupt_check["valid_pdf_header"] is False

    code, _, _ = asyncio.run(call_asgi("GET", f"/api/incidents/{verified_inc}/report"))
    assert code == 422

    # Regenerate report fixes artifact cleanly
    code, _, _ = asyncio.run(call_asgi("POST", f"/api/incidents/{verified_inc}/report/regenerate"))
    assert code == 200

    code, _, raw = asyncio.run(call_asgi("GET", f"/api/reports/{verified_inc}/verify"))
    assert code == 200
    repaired_check = json.loads(raw.decode())
    assert repaired_check["verified"] is True
    assert repaired_check["valid_pdf_header"] is True


def test_kb_sync_prevents_split_brain_empty_pdf_report(isolated_platform):
    """Separate IncidentKnowledgeBase readers stay in sync with JSONL writes during PDF generation."""
    tmp_path = isolated_platform["tmp_path"]
    kb_path = str(tmp_path / "kb.jsonl")
    # Independent reader initialized before any new incident is written
    sibling_kb = IncidentKnowledgeBase(storage_path=kb_path)
    sibling_rpt = IncidentReportService(
        reports_dir=str(tmp_path / "sibling_reports"),
        knowledge_base=sibling_kb,
        audit_logger=isolated_platform["audit_logger"],
    )

    code, _, raw = asyncio.run(
        call_asgi(
            "POST",
            "/api/incidents/simulate-dry-run",
            {"scenario_id": "SCN_SVC_CRASH_WEB", "target_service": "web-service", "mode": "dry_run"},
        )
    )
    assert code == 200
    inc_id = json.loads(raw.decode())["incident_id"]

    # Sibling KB must see the newly written INCIDENT / OBSERVATION / DIAGNOSIS / PROPOSAL records
    synced = sibling_kb.get_incident(inc_id)
    assert synced is not None
    rec_types = {r["record_type"] for r in synced["records"]}
    assert {"INCIDENT", "OBSERVATION", "DIAGNOSIS", "PROPOSAL"}.issubset(rec_types)

    meta = sibling_rpt.generate_report(inc_id, force_regenerate=True)
    assert meta.status == "GENERATED"
    assert meta.file_size_bytes > 4000


def test_multiple_fault_lab_scenarios_supported_and_differentiated(isolated_platform):
    """Fault Lab exposes TRAFFIC_OVERLOAD and NONE scenarios with scenario-specific telemetry."""
    code, _, raw = asyncio.run(call_asgi("GET", "/api/fault-lab/scenarios"))
    assert code == 200
    sc_map = {s["scenario_id"]: s for s in json.loads(raw.decode())["scenarios"]}
    assert sc_map["SCN_TRAFFIC_BURST"]["dry_run_simulation_supported"] is True
    assert sc_map["SCN_NORMAL_BASELINE"]["dry_run_simulation_supported"] is True

    code_t, _, raw_t = asyncio.run(
        call_asgi(
            "POST",
            "/api/incidents/simulate-dry-run",
            {"scenario_id": "SCN_TRAFFIC_BURST", "target_service": "api-gateway", "mode": "dry_run"},
        )
    )
    assert code_t == 200
    inv_t = json.loads(raw_t.decode())["investigation"]
    assert inv_t["what_happened"]["telemetry_window"]["gw_request_rate"] == 185.0
    assert inv_t["report_status"]["status"] == "GENERATED"

    code_n, _, raw_n = asyncio.run(
        call_asgi(
            "POST",
            "/api/incidents/simulate-dry-run",
            {"scenario_id": "SCN_NORMAL_BASELINE", "target_service": "api-gateway", "mode": "dry_run"},
        )
    )
    assert code_n == 200
    inv_n = json.loads(raw_n.decode())["investigation"]
    assert inv_n["what_happened"]["telemetry_window"]["gw_availability"] == 1.0
    assert inv_n["report_status"]["status"] == "GENERATED"


