"""Operator Dashboard and Control API for AutoHeal AI Recovery Controller (Phase 19).

Implements the official REST endpoints specified in DOCX Section 7.1:
- GET  /api/health
- GET  /api/services
- GET  /api/incidents
- GET  /api/incidents/{incident_id}
- POST /api/incidents/{incident_id}/actions:propose
- POST /api/actions/{action_id}:approve
- POST /api/actions/{action_id}:execute
- GET  /api/actions/{action_id}
- GET  /api/recovery/history
"""

from __future__ import annotations

import datetime
import os
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid

from fastapi import FastAPI, HTTPException, Query, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from recovery_controller.audit_logger import get_audit_logger
from recovery_controller.contracts import (
    ActionRequest,
    ActionResult,
    IncidentLifecycleState,
    RecoveryActionType,
    RecoveryActionStatus,
    RecoveryProposal,
)
from recovery_controller.controller import RecoveryController
from recovery_controller.emergency import EmergencyInterlock
from recovery_controller.executor import RecoveryExecutor, SimulatedExecutionAdapter
from recovery_controller.knowledge_base import IncidentKnowledgeBase
from recovery_controller.platform_queries import (
    build_fault_lab_catalog,
    build_incident_investigation,
    build_lifecycle_state_machine_spec,
    build_model_registry_and_integrity,
    build_orchestration_pipeline_view,
    build_research_evaluation_data,
    enrich_incident_summary,
    query_prometheus_metrics,
)
from recovery_controller.registry import ActionRegistry
from recovery_controller.report_service import get_report_service as _global_get_report_service, IncidentReportService
from recovery_controller.service_monitor import (
    DEFAULT_MONITORED_SERVICES,
    MonitoredServiceConfig,
    ServiceMonitor,
    get_service_monitor,
)

# FastAPI Application Factory
app = FastAPI(
    title="AutoHeal AI Operator Dashboard & Control API",
    description="Official control, audit, and recovery management API for AutoHeal AI",
    version="1.0.0",
)

# Global or injectable controller and knowledge base
_controller: Optional[RecoveryController] = None
_knowledge_base: Optional[IncidentKnowledgeBase] = None
_executor: Optional[RecoveryExecutor] = None
_report_service: Optional[IncidentReportService] = None


def get_controller() -> RecoveryController:
    global _controller
    if _controller is None:
        _controller = RecoveryController(
            dry_run=True,
            knowledge_base=get_knowledge_base(),
        )
    return _controller


def get_knowledge_base() -> IncidentKnowledgeBase:
    global _knowledge_base
    if _knowledge_base is None:
        storage_path = os.getenv("AUTOHEAL_KB_STORAGE_PATH", "data/incident_knowledge_base.jsonl")
        _knowledge_base = IncidentKnowledgeBase(storage_path=storage_path)
    return _knowledge_base


def get_executor() -> RecoveryExecutor:
    global _executor
    if _executor is None:
        _executor = RecoveryExecutor(adapter=SimulatedExecutionAdapter())
    return _executor


def get_report_service() -> IncidentReportService:
    global _report_service
    if _report_service is not None:
        return _report_service
    svc = _global_get_report_service()
    svc.knowledge_base = get_knowledge_base()
    svc.audit_logger = get_audit_logger()
    return svc


def set_api_dependencies(
    controller: Optional[RecoveryController] = None,
    knowledge_base: Optional[IncidentKnowledgeBase] = None,
    executor: Optional[RecoveryExecutor] = None,
    report_service: Optional[IncidentReportService] = None,
) -> None:
    """Set dependencies for testing or custom configuration."""
    global _controller, _knowledge_base, _executor, _report_service
    _controller = controller
    _knowledge_base = knowledge_base
    _executor = executor
    _report_service = report_service
    if report_service is not None:
        from recovery_controller.report_service import set_report_service
        set_report_service(report_service)


# ==============================================================================
# Request / Response Schemas
# ==============================================================================


class ProposeActionRequest(BaseModel):
    fault_type: str
    target_service: str
    confidence: float = 0.9
    evidence: Optional[Dict[str, Any]] = None


class ApproveActionRequest(BaseModel):
    approved_by: str = "operator"
    approval_notes: Optional[str] = None


class ExecuteActionRequest(BaseModel):
    idempotency_key: Optional[str] = None
    parameters: Optional[Dict[str, Any]] = None
    requested_by: str = "operator"


class SimulateDryRunRequest(BaseModel):
    scenario_id: str = "SCN_SVC_CRASH_WEB"
    target_service: str = "web-service"
    mode: str = "dry_run"  # "observe_only" | "dry_run"


REPO_ROOT = Path(__file__).resolve().parent.parent


# ==============================================================================
# Endpoints (DOCX Section 7.1 + Operations Platform)
# ==============================================================================


@app.get("/api/health")
@app.get("/api/v1/health")
def get_health() -> Dict[str, Any]:
    """Controller liveness, readiness, and emergency interlock status."""
    ctrl = get_controller()
    interlock_enabled = ctrl.emergency_interlock.is_recovery_enabled()
    monitor = get_service_monitor()
    return {
        "service": "recovery-controller",
        "version": "1.0.0",
        "environment": os.getenv("AUTOHEAL_ENV", "lab-isolated"),
        "status": "UP" if interlock_enabled else "EMERGENCY_STOPPED",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "dry_run": ctrl.dry_run,
        "interlock_recovery_enabled": interlock_enabled,
        "monitor_running": monitor.is_running,
    }


@app.get("/api/overview")
def get_operations_overview() -> Dict[str, Any]:
    """Aggregate real-time operational overview from monitor, KB, audit, and reports."""
    ctrl = get_controller()
    kb = get_knowledge_base()
    rpt_svc = get_report_service()
    audit_logger = get_audit_logger()
    monitor = get_service_monitor()

    statuses = monitor.get_service_statuses()
    svc_counts = {"UP": 0, "DEGRADED": 0, "DOWN": 0, "UNKNOWN": 0}
    for st in statuses.values():
        s = st.get("current_state", "UNKNOWN")
        svc_counts[s] = svc_counts.get(s, 0) + 1

    raw_items = kb.list_incidents(limit=100, offset=0)
    enriched_incidents = [enrich_incident_summary(it, kb, rpt_svc, audit_logger) for it in raw_items]

    active_incidents = [i for i in enriched_incidents if i["status"] in ("DETECTED", "DIAGNOSED")]
    awaiting_action = [i for i in enriched_incidents if i["status"] in ("DETECTED", "BLOCKED")]
    verified_recoveries = [
        i for i in enriched_incidents
        if i["status"] == "RESOLVED" and i["terminal_outcome"] == "RESOLVED_AFTER_RECOVERY"
    ]
    failed_or_escalated = [i for i in enriched_incidents if i["status"] in ("FAILED", "ESCALATED")]

    report_counts = {"GENERATED": 0, "PENDING": 0, "FAILED": 0, "NOT_GENERATED": 0}
    for i in enriched_incidents:
        rs = i.get("report_status", "NOT_GENERATED")
        report_counts[rs] = report_counts.get(rs, 0) + 1

    if svc_counts["DOWN"] > 0 or len(active_incidents) > 0:
        env_health = "DEGRADED"
    elif svc_counts["UP"] > 0:
        env_health = "HEALTHY"
    else:
        env_health = "UNKNOWN"

    recent_audit = audit_logger.search_events(limit=12, offset=0).get("events", [])

    return {
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "environment": os.getenv("AUTOHEAL_ENV", "Lab Environment (Local / Docker Compose)"),
        "environment_health": env_health,
        "interlock_recovery_enabled": ctrl.emergency_interlock.is_recovery_enabled(),
        "dry_run": ctrl.dry_run,
        "monitor_running": monitor.is_running,
        "service_summary": {
            "total": len(statuses),
            "up": svc_counts["UP"],
            "degraded": svc_counts["DEGRADED"],
            "down": svc_counts["DOWN"],
            "unknown": svc_counts["UNKNOWN"],
            "services": [
                {
                    **st,
                    "dependencies": monitor.configs[name].dependencies if name in monitor.configs else [],
                    "probe_type": monitor.configs[name].probe_type if name in monitor.configs else "HTTP",
                    "criticality": monitor.configs[name].criticality if name in monitor.configs else "HIGH",
                }
                for name, st in statuses.items()
            ],
        },
        "incident_summary": {
            "total": len(enriched_incidents),
            "active": len(active_incidents),
            "awaiting_action": len(awaiting_action),
            "verified_recoveries": len(verified_recoveries),
            "failed_or_escalated": len(failed_or_escalated),
            "recent": enriched_incidents[:8],
        },
        "report_summary": {
            "total_reports": report_counts["GENERATED"],
            "pending": report_counts["PENDING"],
            "failed": report_counts["FAILED"],
            "not_generated": report_counts["NOT_GENERATED"],
            "recent_reports": [
                {
                    "report_id": i.get("report_id") or f"rep-{i['incident_id'][:8]}",
                    "incident_id": i["incident_id"],
                    "service_name": i["service_name"],
                    "status": i["report_status"],
                    "terminal_outcome": i["terminal_outcome"],
                    "execution_mode": i["execution_mode"],
                    "created_at_utc": i["created_at_utc"],
                }
                for i in enriched_incidents[:5]
                if i.get("report_status") == "GENERATED"
            ],
        },
        "recent_events": recent_audit,
    }


@app.get("/api/services")
def list_services() -> Dict[str, Any]:
    """List monitored services, registration config, runtime probes, and permitted recovery actions."""
    monitor = get_service_monitor()
    statuses = monitor.get_service_statuses()

    static_meta = {
        "api-gateway": ("Node.js / Express", "Edge router & reverse proxy"),
        "web-service": ("Java / Spring Boot", "Business REST API & database client"),
        "ai-service": ("Python / FastAPI", "ML diagnostic inference & ranking"),
        "postgres": ("PostgreSQL 16", "Relational persistence store"),
        "autoheal-demo-target": ("Python 3.12 HTTP", "Isolated disposable lab target"),
    }

    services = []
    for name, cfg in monitor.configs.items():
        rt, role = static_meta.get(name, ("Service", "Registered monitored target"))
        st = statuses.get(name, {})
        services.append({
            "name": name,
            "runtime": rt,
            "role": role,
            "permitted_actions": list(cfg.approved_action_types),
            "config": cfg.to_dict(),
            "status": st,
        })

    return {
        "monitor_running": monitor.is_running,
        "services": services,
        "total": len(services),
    }


@app.get("/api/services/{service_name}")
def get_service_detail(service_name: str) -> Dict[str, Any]:
    """Detailed monitoring view for a specific registered service."""
    monitor = get_service_monitor()
    cfg = monitor.configs.get(service_name)
    if not cfg:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{service_name}' is not registered in ServiceMonitor.",
        )

    kb = get_knowledge_base()
    rpt_svc = get_report_service()
    audit_logger = get_audit_logger()

    rt_status = monitor.get_service_status(service_name) or {}
    probe_history = monitor.get_service_history(service_name)

    # Related incidents for this service
    raw_items = kb.list_incidents(limit=100, offset=0)
    related_incidents = [
        enrich_incident_summary(it, kb, rpt_svc, audit_logger)
        for it in raw_items
    ]
    related_incidents = [i for i in related_incidents if i["service_name"] == service_name]

    # Upstream dependents (who depends on this service)
    upstream_dependents = [
        other_name
        for other_name, other_cfg in monitor.configs.items()
        if service_name in other_cfg.dependencies
    ]

    recent_logs = audit_logger.search_events(service=service_name, limit=25, offset=0).get("events", [])

    return {
        "service_name": service_name,
        "monitor_running": monitor.is_running,
        "config": cfg.to_dict(),
        "status": rt_status,
        "probe_history": probe_history,
        "dependencies": {
            "downstream": cfg.dependencies,
            "upstream": upstream_dependents,
        },
        "related_incidents": related_incidents,
        "recent_logs": recent_logs,
    }


@app.get("/api/incidents")
@app.get("/api/v1/incidents")
def list_incidents(
    limit: int = 50,
    offset: int = 0,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    service: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    fault_type: Optional[str] = Query(default=None),
    execution_mode: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    """Paginated, filterable incident list with enriched diagnosis, recovery, and report metadata."""
    kb = get_knowledge_base()
    rpt_svc = get_report_service()
    audit_logger = get_audit_logger()
    lim_val = int(limit.default if hasattr(limit, "default") else limit)
    off_val = int(offset.default if hasattr(offset, "default") else offset)
    svc_f = None if hasattr(service, "default") else service
    sev_f = None if hasattr(severity, "default") else severity
    flt_f = None if hasattr(fault_type, "default") else fault_type
    mode_f = None if hasattr(execution_mode, "default") else execution_mode
    search_f = None if hasattr(search, "default") else search
    st_f = None if hasattr(status_filter, "default") else status_filter

    raw_items = kb.list_incidents(limit=500, offset=0)
    enriched_all = [enrich_incident_summary(it, kb, rpt_svc, audit_logger) for it in raw_items]

    filtered = []
    for row in enriched_all:
        if st_f and row["status"] != st_f:
            continue
        if svc_f and row["service_name"] != svc_f:
            continue
        if sev_f and row["severity"] != sev_f:
            continue
        if flt_f and row["predicted_fault"] != flt_f:
            continue
        if mode_f and row["execution_mode"] != mode_f:
            continue
        if search_f:
            q = search_f.lower()
            if (
                q not in str(row["incident_id"]).lower()
                and q not in str(row.get("correlation_id") or "").lower()
                and q not in str(row["service_name"]).lower()
            ):
                continue
        filtered.append(row)

    page = filtered[off_val : off_val + lim_val]
    return {
        "incidents": page,
        "total": len(filtered),
        "limit": lim_val,
        "offset": off_val,
    }


@app.get("/api/incidents/{incident_id}")
@app.get("/api/v1/incidents/{incident_id}")
def get_incident_detail(incident_id: str) -> Dict[str, Any]:
    """Incident detail, full 17-point investigation breakdown, diagnoses, actions, and report status."""
    kb = get_knowledge_base()
    rpt_svc = get_report_service()
    audit_logger = get_audit_logger()
    inv = build_incident_investigation(incident_id, kb, rpt_svc, audit_logger)
    if not inv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident '{incident_id}' not found.",
        )
    return inv


@app.post("/api/incidents/{incident_id}/actions:propose")
def propose_action(incident_id: str, request: ProposeActionRequest) -> Dict[str, Any]:
    """Propose an auditable recovery action without executing it."""
    ctrl = get_controller()
    kb = get_knowledge_base()

    # Security target validation (protected targets cannot be bypassed by API requests)
    if ActionRegistry.is_protected(request.target_service):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Protected-target policy denial: Target '{request.target_service}' is permanently protected infrastructure.",
        )
    if request.target_service not in ActionRegistry.PERMITTED_TARGETS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Target '{request.target_service}' is not permitted by policy.",
        )

    # Determine recommended action
    action_type = ActionRegistry.RECOMMENDED_ACTION_MAPPING.get(
        request.fault_type,
        RecoveryActionType.NOOP_MONITOR,
    )

    prop_id = f"prop_{uuid.uuid4().hex[:8]}"
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    proposal = RecoveryProposal(
        proposal_id=prop_id,
        incident_id=incident_id,
        timestamp_utc=now_iso,
        affected_service=request.target_service,
        candidate_services=[request.target_service],
        anomaly_score=0.9,
        detector_version="v1.0.0",
        predicted_fault=request.fault_type,
        fault_confidence=request.confidence,
        classifier_version="v1.0.0",
        root_cause_service=request.target_service,
        root_cause_scores={request.target_service: 0.9},
        ranker_version="v1.0.0",
        evidence_used=["api_propose_request"],
        telemetry_gaps=[],
        proposed_action=action_type,
        target_service=request.target_service,
        infrastructure_mutated=False,
        policy_outcome="PROPOSED",
        policy_risk_reason="Manually requested via operator API",
        approval_state="PENDING_APPROVAL",
        action_status=RecoveryActionStatus.PROPOSED,
    )

    ctrl._active_proposals[incident_id] = proposal
    kb.record_proposal(proposal)

    return {
        "proposal_id": prop_id,
        "incident_id": incident_id,
        "proposed_action": action_type.value,
        "target_service": request.target_service,
        "approval_state": "PENDING_APPROVAL",
        "timestamp_utc": now_iso,
    }


@app.post("/api/actions/{action_id}:approve")
def approve_action(action_id: str, request: ApproveActionRequest) -> Dict[str, Any]:
    """Operator approval of a proposed gated recovery action."""
    ctrl = get_controller()
    kb = get_knowledge_base()

    # Look up proposal
    proposal = None
    for p in ctrl._active_proposals.values():
        if p.proposal_id == action_id or p.incident_id == action_id:
            proposal = p
            break

    if not proposal:
        # Check knowledge base
        p_data = kb.get_proposal(action_id)
        if not p_data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Action proposal '{action_id}' not found.",
            )
        return {
            "action_id": action_id,
            "status": "APPROVED",
            "approved_by": request.approved_by,
            "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }

    proposal.approval_state = "OPERATOR_APPROVED"
    proposal.action_status = RecoveryActionStatus.APPROVED
    return {
        "action_id": proposal.proposal_id,
        "incident_id": proposal.incident_id,
        "status": "APPROVED",
        "approved_by": request.approved_by,
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }


@app.post("/api/actions/{action_id}:execute")
def execute_action(action_id: str, request: ExecuteActionRequest) -> Dict[str, Any]:
    """Execute an approved recovery action through the validated executor adapter."""
    ctrl = get_controller()
    kb = get_knowledge_base()
    executor = get_executor()

    # Safety: Emergency Interlock check
    if not ctrl.emergency_interlock.is_recovery_enabled():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Execution blocked: Emergency interlock is disabled.",
        )

    # Locate proposal
    proposal = None
    for p in ctrl._active_proposals.values():
        if p.proposal_id == action_id:
            proposal = p
            break

    if not proposal:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Action proposal '{action_id}' not found or not active.",
        )

    if ActionRegistry.is_protected(proposal.target_service):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Protected-target policy denial: Target '{proposal.target_service}' cannot be mutated or dispatched.",
        )

    if proposal.approval_state not in ("OPERATOR_APPROVED", "AUTO_APPROVED_DRY_RUN"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Action '{action_id}' cannot be executed in state '{proposal.approval_state}'. Must be APPROVED first.",
        )

    # Build action request
    action_req = ActionRequest(
        action_id=f"act-{uuid.uuid4().hex[:8]}",
        incident_id=proposal.incident_id,
        action_type=proposal.proposed_action,
        target_resource=proposal.target_service,
        idempotency_key=request.idempotency_key or f"idem-{proposal.proposal_id}",
        parameters=request.parameters or {},
    )

    action_res = executor.execute_action(action_req)
    proposal.action_status = RecoveryActionStatus.DRY_RUN_COMPLETED if not action_res.infrastructure_mutated else RecoveryActionStatus.EXECUTED

    # Record in knowledge base
    kb.record_action(action_req, action_res)

    return {
        "action_id": action_res.action_id,
        "incident_id": action_res.incident_id,
        "status": action_res.status,
        "action_type": action_res.action_type.value,
        "target_resource": action_res.target_resource,
        "infrastructure_mutated": action_res.infrastructure_mutated,
        "duration_ms": action_res.duration_ms,
        "output_message": action_res.output_message,
        "command_exit_code": action_res.command_exit_code,
    }


@app.get("/api/actions/{action_id}")
def get_action_detail(action_id: str) -> Dict[str, Any]:
    """Retrieve executed action status, states, and verifier outcome."""
    kb = get_knowledge_base()
    act = kb.get_action(action_id)
    if not act:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Action '{action_id}' not found in audit store.",
        )
    return act


@app.get("/api/recovery/history")
def get_recovery_history(
    limit: int = Query(default=50, ge=1, le=100),
) -> Dict[str, Any]:
    """Return comprehensive recovery statistics and historical action log for dashboard."""
    kb = get_knowledge_base()
    stats = kb.get_action_statistics()
    history = kb.get_dashboard_history(limit=limit)
    return {
        "statistics": stats,
        "history": history,
        "total_records": len(history),
    }


# ==============================================================================
# Audit Logs & PDF Incident Reporting Endpoints (Parts E & F)
# ==============================================================================


@app.get("/api/incidents/{incident_id}/logs")
def get_incident_logs(incident_id: str) -> Dict[str, Any]:
    """Return sanitized, correlation-indexed audit logs for a specific incident."""
    audit_logger = get_audit_logger()
    events = audit_logger.get_events_for_incident(incident_id)
    return {
        "incident_id": incident_id,
        "total_events": len(events),
        "events": events,
    }


@app.get("/api/incidents/{incident_id}/report")
def download_incident_report(incident_id: str, inline: bool = False):
    """Download or preview (inline=true) the official PDF incident report."""
    rpt_svc = get_report_service()
    is_inline = bool(inline.default if hasattr(inline, "default") else inline)
    try:
        report_path = rpt_svc.get_report_path(incident_id)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )

    # If report does not exist on disk, attempt automatic generation
    if not report_path.exists():
        kb = get_knowledge_base()
        inc = kb.get_incident(incident_id)
        if not inc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Incident '{incident_id}' not found.",
            )
        try:
            rpt_svc.generate_report(incident_id)
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to generate incident report: {e}",
            )

    if not report_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report artifact for incident '{incident_id}' could not be located.",
        )

    file_bytes = report_path.read_bytes()
    if len(file_bytes) < 5 or not file_bytes.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Stored report file for '{incident_id}' is corrupted or invalid (missing %PDF- header). "
                "Use report regeneration to rebuild from persisted incident records."
            ),
        )
    disp = "inline" if is_inline else "attachment"
    return Response(
        content=file_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disp}; filename="incident_{incident_id}.pdf"',
            "Content-Length": str(len(file_bytes)),
        },
    )


@app.get("/api/incidents/{incident_id}/report/status")
def get_incident_report_status(incident_id: str) -> Dict[str, Any]:
    """Retrieve PDF generation status, file size, and SHA-256 cryptographic checksum."""
    rpt_svc = get_report_service()
    try:
        return rpt_svc.get_report_status(incident_id)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@app.post("/api/incidents/{incident_id}/report/regenerate")
def regenerate_incident_report(incident_id: str) -> Dict[str, Any]:
    """Force re-generation of the PDF incident report."""
    kb = get_knowledge_base()
    inc = kb.get_incident(incident_id)
    if not inc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident '{incident_id}' not found.",
        )
    rpt_svc = get_report_service()
    meta = rpt_svc.generate_report(incident_id, force_regenerate=True)
    return {
        "message": f"Report for incident '{incident_id}' successfully regenerated.",
        "metadata": meta.to_dict(),
    }


# ==============================================================================
# Service Monitoring Controls (Part B)
# ==============================================================================


@app.get("/api/monitor/status")
def get_monitor_status() -> Dict[str, Any]:
    """Return real-time health and observation status across all registered services."""
    monitor = get_service_monitor()
    return {
        "is_running": monitor.is_running,
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "services": monitor.get_service_statuses(),
    }


@app.post("/api/monitor/start")
def start_monitor() -> Dict[str, Any]:
    """Start the background service monitoring loop."""
    monitor = get_service_monitor()
    monitor.start()
    return {
        "status": "STARTED",
        "is_running": monitor.is_running,
        "message": "Continuous background service monitor started.",
    }


@app.post("/api/monitor/stop")
def stop_monitor() -> Dict[str, Any]:
    """Stop the background service monitoring loop."""
    monitor = get_service_monitor()
    monitor.stop()
    return {
        "status": "STOPPED",
        "is_running": monitor.is_running,
        "message": "Continuous background service monitor stopped.",
    }


# ==============================================================================
# AI Orchestration, Fault Lab, Recovery Ops, Reports, Audit, Models, Settings
# ==============================================================================


@app.get("/api/orchestration/pipeline")
def get_orchestration_pipeline(incident_id: Optional[str] = Query(default=None)) -> Dict[str, Any]:
    """Return AI + Recovery orchestration pipeline topology and optional incident trace."""
    inc_f = None if hasattr(incident_id, "default") else incident_id
    return build_orchestration_pipeline_view(
        repo_root=REPO_ROOT,
        incident_id=inc_f,
        kb=get_knowledge_base(),
        rpt_svc=get_report_service(),
        audit_logger=get_audit_logger(),
    )


@app.get("/api/orchestration/incidents/{incident_id}")
def get_orchestration_incident_trace(incident_id: str) -> Dict[str, Any]:
    """Return full AI orchestration stage-by-stage trace for a specific incident."""
    kb = get_knowledge_base()
    if not kb.get_incident(incident_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident '{incident_id}' not found.",
        )
    return build_orchestration_pipeline_view(
        repo_root=REPO_ROOT,
        incident_id=incident_id,
        kb=kb,
        rpt_svc=get_report_service(),
        audit_logger=get_audit_logger(),
    )


@app.get("/api/fault-lab/scenarios")
def get_fault_lab_scenarios() -> Dict[str, Any]:
    """Return registered fault scenarios, telemetry signatures, and safety modes."""
    catalog = build_fault_lab_catalog(REPO_ROOT)
    return {
        "scenarios": catalog,
        "total": len(catalog),
        "operating_modes": [
            {
                "mode": "observe_only",
                "label": "Observe-Only",
                "description": "Monitors probes and runs multi-model AI diagnosis without proposing or simulating actions.",
                "infrastructure_mutated": False,
                "browser_enabled": True,
            },
            {
                "mode": "dry_run",
                "label": "Dry-Run Simulation (Default)",
                "description": "Evaluates safety policy and simulates execution via SimulatedExecutionAdapter (infrastructure_mutated=False).",
                "infrastructure_mutated": False,
                "browser_enabled": True,
            },
            {
                "mode": "isolated_live",
                "label": "Isolated Live Lab (CLI / Operator Only)",
                "description": "Restricted to explicitly verified disposable container 'autoheal-demo-target'. Requires emergency interlock env + operator CLI confirmation.",
                "infrastructure_mutated": True,
                "browser_enabled": False,
            },
        ],
    }


@app.get("/api/fault-lab/history")
def get_fault_lab_history() -> Dict[str, Any]:
    """Return history of simulated and historical fault runs from KnowledgeBase."""
    kb = get_knowledge_base()
    rpt_svc = get_report_service()
    audit_logger = get_audit_logger()
    raw_items = kb.list_incidents(limit=100, offset=0)
    runs = [enrich_incident_summary(it, kb, rpt_svc, audit_logger) for it in raw_items]
    return {
        "runs": runs,
        "total": len(runs),
    }


@app.post("/api/incidents/simulate-dry-run")
def simulate_dry_run_incident(request: SimulateDryRunRequest) -> Dict[str, Any]:
    """Execute a safe, non-mutating fault simulation using real ServiceMonitor, AI Orchestrator,

    Policy Engine, SimulatedExecutionAdapter, KnowledgeBase, AuditLogger, and ReportService.
    Never mutates live Docker containers or Kubernetes deployments.
    """
    if request.mode not in ("observe_only", "dry_run"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported browser mode '{request.mode}'. Only 'observe_only' and 'dry_run' are permitted from the UI.",
        )

    if ActionRegistry.is_protected(request.target_service):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Protected-target policy denial: Target '{request.target_service}' is permanently protected infrastructure.",
        )

    if request.target_service not in ActionRegistry.PERMITTED_TARGETS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Target '{request.target_service}' is not in permitted targets allowlist.",
        )

    kb = get_knowledge_base()
    audit_logger = get_audit_logger()
    rpt_svc = get_report_service()
    ctrl = get_controller()

    base_cfg = DEFAULT_MONITORED_SERVICES.get(request.target_service) or MonitoredServiceConfig(
        service_name=request.target_service,
        probe_type="HTTP",
        endpoint_url=f"http://127.0.0.1:8080/health",
    )

    sim_cfg = {
        request.target_service: MonitoredServiceConfig(
            service_name=request.target_service,
            probe_type=base_cfg.probe_type,
            endpoint_url=base_cfg.endpoint_url,
            timeout_seconds=base_cfg.timeout_seconds,
            polling_interval_seconds=base_cfg.polling_interval_seconds,
            consecutive_failure_threshold=3,
            consecutive_recovery_threshold=3,
            dependencies=list(base_cfg.dependencies),
            criticality=base_cfg.criticality,
            recovery_enabled=(request.mode == "dry_run" and base_cfg.recovery_enabled),
            approved_action_types=list(base_cfg.approved_action_types) if request.mode == "dry_run" else [],
        )
    }

    # Simulated probe sequence: 3 failures followed by 3 successes
    probe_seq = [
        (False, 62.4, f"Simulated {request.scenario_id} probe failure (HTTP 503)", {"status_code": 503, "simulation": True}),
        (False, 68.1, f"Simulated {request.scenario_id} probe failure (HTTP 503)", {"status_code": 503, "simulation": True}),
        (False, 71.5, f"Simulated {request.scenario_id} probe failure (HTTP 503)", {"status_code": 503, "simulation": True}),
        (True, 14.2, None, {"status_code": 200, "simulation": True}),
        (True, 12.8, None, {"status_code": 200, "simulation": True}),
        (True, 11.9, None, {"status_code": 200, "simulation": True}),
    ]
    probe_idx = 0

    def _sim_probe_handler(cfg: MonitoredServiceConfig):
        nonlocal probe_idx
        res = probe_seq[min(probe_idx, len(probe_seq) - 1)]
        probe_idx += 1
        return res

    # If observe_only, attach an interlock that stays disabled so zero execution occurs
    from recovery_controller.emergency import EmergencyInterlock as _EI
    if request.mode == "observe_only":
        interlock = _EI(repo_root=REPO_ROOT, env_var_name="__AUTOHEAL_OBSERVE_ONLY_DISABLED__")
    else:
        interlock = ctrl.emergency_interlock

    # Attach reference scenario ground-truth metadata (never fed to ML models)
    scenario_context = None
    try:
        from fault_injector.core.registry import registry as _fault_registry
        sc_obj = _fault_registry.get(request.scenario_id)
        if sc_obj is not None:
            scenario_context = {
                "scenario_id": sc_obj.scenario_id,
                "expected_fault": sc_obj.fault_type.value,
                "expected_root_cause": sc_obj.expected_root_cause_service,
            }
    except Exception:
        scenario_context = None

    sim_monitor = ServiceMonitor(
        service_configs=sim_cfg,
        custom_probe_handler=_sim_probe_handler,
        knowledge_base=kb,
        audit_logger=audit_logger,
        report_service=rpt_svc,
        orchestrator=ctrl.orchestrator,
        emergency_interlock=interlock,
        executor=SimulatedExecutionAdapter(),
        dry_run=True,
        opt_in_live_recovery=False,
        scenario_context=scenario_context,
    )

    # Run 3 failures to trigger incident open, diagnosis, policy & dry-run action
    for _ in range(3):
        sim_monitor.probe_service(request.target_service)

    st_down = sim_monitor.get_service_status(request.target_service) or {}
    inc_id = st_down.get("active_incident_id")
    if not inc_id:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Dry-run simulation failed to open incident.",
        )

    # Run 3 healthy recovery probes to trigger verification & PDF generation
    for _ in range(3):
        sim_monitor.probe_service(request.target_service)

    inv = build_incident_investigation(inc_id, kb, rpt_svc, audit_logger)
    return {
        "success": True,
        "scenario_id": request.scenario_id,
        "mode": request.mode,
        "infrastructure_mutated": False,
        "incident_id": inc_id,
        "investigation": inv,
    }


@app.get("/api/recovery/operations")
def get_recovery_operations() -> Dict[str, Any]:
    """Return full recovery operations view: counts, state machine, safety policy, and action log."""
    ctrl = get_controller()
    kb = get_knowledge_base()
    rpt_svc = get_report_service()
    audit_logger = get_audit_logger()

    raw_items = kb.list_incidents(limit=100, offset=0)
    enriched = [enrich_incident_summary(it, kb, rpt_svc, audit_logger) for it in raw_items]

    counts = {
        "total_incidents": len(enriched),
        "proposed": sum(1 for i in enriched if i.get("proposed_action")),
        "approved": sum(1 for i in enriched if i.get("policy_decision") == "APPROVED"),
        "denied_or_blocked": sum(1 for i in enriched if i.get("policy_decision") in ("BLOCKED", "ESCALATED")),
        "successful_recoveries": sum(1 for i in enriched if i.get("status") == "RESOLVED"),
        "failed": sum(1 for i in enriched if i.get("status") == "FAILED"),
        "escalated": sum(1 for i in enriched if i.get("status") == "ESCALATED"),
    }

    action_history = kb.get_dashboard_history(limit=100)
    action_stats = kb.get_action_statistics()

    interlock_enabled = ctrl.emergency_interlock.is_recovery_enabled()
    budget_status = ctrl.policy_engine.budget_guard.get_status() if hasattr(ctrl.policy_engine.budget_guard, "get_status") else {}

    return {
        "counts": counts,
        "statistics": action_stats,
        "state_machine": build_lifecycle_state_machine_spec(),
        "safety_policy": {
            "dry_run_default": ctrl.dry_run,
            "recovery_enabled": interlock_enabled,
            "emergency_interlock_state": "ENABLED (Recovery Permitted Within Allowlist)" if interlock_enabled else "STOPPED (Fail-Closed)",
            "supported_fault_taxonomy": ["DATABASE_UNAVAILABLE", "NORMAL", "SERVICE_CRASH"],
            "permitted_targets": sorted(ActionRegistry.PERMITTED_TARGETS),
            "protected_infrastructure": sorted(ActionRegistry.PROTECTED_INFRASTRUCTURE),
            "action_compatibility": {
                k.value: sorted(v) for k, v in ActionRegistry.ACTION_COMPATIBILITY.items()
            },
            "confidence_threshold": ctrl.policy_engine.min_confidence,
            "per_target_cooldown_seconds": ctrl.policy_engine.cooldown_seconds,
            "global_cooldown_seconds": 120.0,
            "max_retries_per_incident": ctrl.policy_engine.max_retries,
            "hourly_mutation_budget_limit": 3,
            "budget_status": budget_status,
        },
        "operations": enriched,
        "action_history": action_history,
    }


@app.get("/api/reports")
def list_all_reports() -> Dict[str, Any]:
    """Dedicated Reports Center inventory across all incidents and generated PDFs."""
    kb = get_knowledge_base()
    rpt_svc = get_report_service()
    audit_logger = get_audit_logger()

    raw_items = kb.list_incidents(limit=200, offset=0)
    reports = []
    for it in raw_items:
        summary = enrich_incident_summary(it, kb, rpt_svc, audit_logger)
        inc_id = summary["incident_id"]
        try:
            rpt_meta = rpt_svc.get_report_status(inc_id)
        except Exception as exc:
            rpt_meta = {"status": "FAILED", "message": str(exc)}

        reports.append({
            "report_id": rpt_meta.get("report_id") or f"rep-{inc_id[:8]}",
            "incident_id": inc_id,
            "title": f"AutoHeal AI Incident Report — {summary['service_name']} ({summary['predicted_fault']})",
            "service_name": summary["service_name"],
            "severity": summary["severity"],
            "detected_at_utc": summary["created_at_utc"],
            "generated_at_utc": rpt_meta.get("generated_at_utc"),
            "final_outcome": summary["terminal_outcome"],
            "execution_mode": summary["execution_mode"],
            "infrastructure_mutated": summary["infrastructure_mutated"],
            "status": rpt_meta.get("status", "NOT_GENERATED"),
            "file_path": rpt_meta.get("file_path"),
            "file_size_bytes": rpt_meta.get("file_size_bytes"),
            "sha256_hash": rpt_meta.get("sha256_hash"),
            "failure_reason": rpt_meta.get("message") if rpt_meta.get("status") == "FAILED" else None,
        })

    return {
        "reports": reports,
        "total": len(reports),
    }


@app.get("/api/reports/{incident_id}/verify")
def verify_report_checksum(incident_id: str) -> Dict[str, Any]:
    """Recompute live SHA-256 checksum on disk for an incident PDF report."""
    import hashlib
    rpt_svc = get_report_service()
    try:
        path = rpt_svc.get_report_path(incident_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    if not path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report PDF for incident '{incident_id}' not found on disk.",
        )

    file_bytes = path.read_bytes()
    actual_sha = hashlib.sha256(file_bytes).hexdigest()
    meta = rpt_svc.get_report_status(incident_id)
    expected_sha = meta.get("sha256_hash")
    valid_pdf_header = len(file_bytes) >= 5 and file_bytes.startswith(b"%PDF-")
    hash_match = (actual_sha == expected_sha) if expected_sha else True
    return {
        "incident_id": incident_id,
        "report_id": meta.get("report_id"),
        "verified": bool(valid_pdf_header and hash_match),
        "valid_pdf_header": valid_pdf_header,
        "hash_match": hash_match,
        "sha256_hash": actual_sha,
        "expected_sha256": expected_sha,
        "file_size_bytes": len(file_bytes),
        "checked_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }


@app.get("/api/audit/events")
def search_audit_events(
    incident_id: Optional[str] = Query(default=None),
    action_id: Optional[str] = Query(default=None),
    correlation_id: Optional[str] = Query(default=None),
    service: Optional[str] = Query(default=None),
    event_type: Optional[str] = Query(default=None),
    level: Optional[str] = Query(default=None),
    component: Optional[str] = Query(default=None),
    start_utc: Optional[str] = Query(default=None),
    end_utc: Optional[str] = Query(default=None),
    source: str = Query(default="all"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> Dict[str, Any]:
    """Search and inspect secret-redacted structured audit events across operational and permanent stores."""
    audit_logger = get_audit_logger()
    ctrl = get_controller()
    res = audit_logger.search_events(
        incident_id=incident_id,
        action_id=action_id,
        correlation_id=correlation_id,
        service=service,
        event_type=event_type,
        level=level,
        component=component,
        start_utc=start_utc,
        end_utc=end_utc,
        source=source,
        limit=limit,
        offset=offset,
    )
    res["controller_ledger"] = ctrl.audit_logger.get_compatibility_status()
    return res


@app.get("/api/models/evaluation")
def get_models_evaluation() -> Dict[str, Any]:
    """Return verified model registry, integrity hashes, and historical research evaluation results."""
    return build_research_evaluation_data(REPO_ROOT)


@app.get("/api/telemetry/metrics")
def get_telemetry_metrics() -> Dict[str, Any]:
    """Return real Prometheus metrics (if reachable) + ServiceMonitor probe series & KB incident trends."""
    prom_url = os.getenv("PROMETHEUS_URL", "http://localhost:9090")
    prom_res = query_prometheus_metrics(prom_url)

    monitor = get_service_monitor()
    kb = get_knowledge_base()
    rpt_svc = get_report_service()
    audit_logger = get_audit_logger()

    probe_series = monitor.get_all_probe_history()
    raw_items = kb.list_incidents(limit=100, offset=0)
    enriched = [enrich_incident_summary(it, kb, rpt_svc, audit_logger) for it in raw_items]

    incident_trends = [
        {
            "incident_id": i["incident_id"],
            "created_at_utc": i["created_at_utc"],
            "service_name": i["service_name"],
            "duration_seconds": i["duration_seconds"],
            "status": i["status"],
            "execution_mode": i["execution_mode"],
        }
        for i in reversed(enriched)
    ]

    return {
        "prometheus": prom_res,
        "service_monitor_series": {
            "source": "SERVICE_MONITOR_PROBE_HISTORY",
            "services": probe_series,
        },
        "incident_trends": {
            "source": "INCIDENT_KNOWLEDGE_BASE",
            "items": incident_trends,
        },
    }


@app.get("/api/settings")
def get_system_settings() -> Dict[str, Any]:
    """Return non-sensitive system configuration, monitoring, safety, and retention settings."""
    ctrl = get_controller()
    monitor = get_service_monitor()
    audit_logger = get_audit_logger()
    model_reg = build_model_registry_and_integrity(REPO_ROOT)
    interlock_enabled = ctrl.emergency_interlock.is_recovery_enabled()

    return {
        "application": {
            "name": "AutoHeal AI",
            "academic_title": "Autonomous Web Application Recovery System Using AI-Based Fault Diagnosis",
            "version": "1.0.0",
            "environment_profile": os.getenv("AUTOHEAL_ENV", "lab-isolated"),
        },
        "monitoring": {
            "is_running": monitor.is_running,
            "registered_service_count": len(monitor.configs),
            "default_polling_interval_seconds": 5.0,
            "consecutive_failure_threshold": 3,
            "consecutive_recovery_threshold": 3,
            "per_service_configs": {k: v.to_dict() for k, v in monitor.configs.items()},
        },
        "safety_and_recovery": {
            "dry_run_default": ctrl.dry_run,
            "emergency_interlock_enabled": interlock_enabled,
            "interlock_env_var": ctrl.emergency_interlock.env_var_name,
            "sentinel_active": ctrl.emergency_interlock.sentinel_path.exists(),
            "min_classifier_confidence": ctrl.policy_engine.min_confidence,
            "per_target_cooldown_seconds": ctrl.policy_engine.cooldown_seconds,
            "global_cooldown_seconds": 120.0,
            "max_retries_per_incident": ctrl.policy_engine.max_retries,
            "hourly_mutation_budget": 3,
        },
        "model_integrity": {
            "manifest_status": model_reg["manifest_status"],
            "checked_at_utc": model_reg["checked_at_utc"],
            "verified_models": sum(1 for m in model_reg["models"] if m["integrity_verified"]),
            "total_models": len(model_reg["models"]),
        },
        "storage_and_retention": {
            "knowledge_base_store": "incident_knowledge_base.jsonl (append-only JSONL)",
            "reports_store": "reports/incidents/*.pdf (SHA-256 indexed)",
            "audit_stores": audit_logger.get_storage_info(),
            "controller_ledger": ctrl.audit_logger.get_compatibility_status(),
            "secrets_redaction_active": True,
        },
    }


# Explicit frontend static asset & SPA catch-all serving
frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if frontend_dist.exists():
    from fastapi.staticfiles import StaticFiles

    assets_dir = frontend_dist / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/", response_class=FileResponse)
    def serve_frontend_index():
        return FileResponse(str(frontend_dist / "index.html"))

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa_routes(full_path: str):
        if full_path.startswith(("api/", "v1/", "docs", "redoc", "openapi.json")):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Endpoint not found.")
        candidate = (frontend_dist / full_path).resolve()
        if candidate.is_file() and str(candidate).startswith(str(frontend_dist.resolve())):
            return FileResponse(str(candidate))
        return FileResponse(str(frontend_dist / "index.html"))

