"""Query, Investigation, and Integrity Helpers for AutoHeal AI Operations Platform.

Computes strictly source-backed operational summaries, 17-point incident
investigations, AI orchestration traces, fault-lab catalogs, model registry
evaluations, and live telemetry queries without fabricating metrics.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional
import urllib.parse
import urllib.request

from recovery_controller.audit_logger import StructuredAuditLogger, redact_secrets
from recovery_controller.contracts import IncidentStateMachine, RecoveryActionType
from recovery_controller.knowledge_base import IncidentKnowledgeBase
from recovery_controller.model_integrity import (
    ModelIntegrityError,
    _sha256_of_file,
    load_manifest,
    verify_artifact,
)
from recovery_controller.registry import ActionRegistry

logger = logging.getLogger(__name__)
PROCESS_STARTED_AT_UTC = datetime.datetime.now(datetime.timezone.utc).isoformat()
_REPO_ROOT_DEFAULT = Path(__file__).resolve().parent.parent


def _correlate_audit_events(
    incident_id: str,
    audit_logger: StructuredAuditLogger,
    repo_root: Optional[Path] = None,
) -> tuple[List[Dict[str, Any]], str]:
    """Fetch incident audit events from active store, or read-only archived historical live runs."""
    events = audit_logger.get_events_for_incident(incident_id)
    if events:
        return events, "ACTIVE_AUDIT_STORE"

    root = repo_root or _REPO_ROOT_DEFAULT
    data_dir = root / "data"
    if data_dir.exists():
        for run_dir in sorted(data_dir.glob("live_run_*")):
            perm = run_dir / "incident_audit_permanent.jsonl"
            if not perm.exists():
                continue
            matched: List[Dict[str, Any]] = []
            try:
                for line in perm.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        ev = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if ev.get("incident_id") == incident_id:
                        rec = redact_secrets(ev)
                        rec["_storage_source"] = f"ARCHIVED_RUN_LOG ({run_dir.name})"
                        matched.append(rec)
            except OSError:
                continue
            if matched:
                matched.sort(key=lambda x: x.get("timestamp_utc", ""))
                return matched, f"ARCHIVED_RUN_LOG ({run_dir.name})"

    return [], "NONE"


def _evaluate_execution_evidence(
    act_payload: Dict[str, Any],
    audit_events: List[Dict[str, Any]],
    created_at_utc: Optional[str],
) -> Dict[str, Any]:
    """Correlate action payload & audit events to substantiate live vs simulated execution."""
    act_completed_ev = next(
        (ev for ev in audit_events if ev.get("event_type") == "ACTION_COMPLETED"),
        None,
    )
    is_live_claim = bool(
        act_payload.get("infrastructure_mutated")
        or act_payload.get("parameters", {}).get("mode") == "opt_in_lab"
        or (act_completed_ev and act_completed_ev.get("details", {}).get("infrastructure_mutated"))
    )

    pre = act_payload.get("pre_action_state") or {}
    post = act_payload.get("post_action_state") or {}
    pre_cid = pre.get("container_id")
    post_cid = post.get("container_id")
    pre_start = pre.get("started_at")
    post_start = post.get("started_at")
    exit_code = act_payload.get("command_exit_code")
    act_status = act_payload.get("status")

    container_restarted = bool(pre_start and post_start and pre_start != post_start)
    container_id_consistent = bool(pre_cid and post_cid and pre_cid == post_cid)
    has_live_audit_proof = bool(
        act_completed_ev
        and act_completed_ev.get("action_id") == act_payload.get("action_id")
        and act_completed_ev.get("details", {}).get("infrastructure_mutated") is True
    )
    evidence_verified = bool(
        is_live_claim
        and act_status == "SUCCESS"
        and exit_code == 0
        and container_id_consistent
        and container_restarted
    )

    is_historical_run = bool(
        created_at_utc and str(created_at_utc) < PROCESS_STARTED_AT_UTC
    )
    if is_live_claim and not is_historical_run and not has_live_audit_proof:
        # Extra guard: non-historical live claims must also correlate in active audit trail
        evidence_verified = evidence_verified and has_live_audit_proof

    return {
        "is_live_claim": is_live_claim,
        "evidence_verified": evidence_verified,
        "is_historical_run": is_historical_run,
        "container_id": post_cid or pre_cid,
        "pre_started_at": pre_start,
        "post_started_at": post_start,
        "command_exit_code": exit_code,
        "has_audit_correlation": has_live_audit_proof,
    }


def _extract_proposal_fields(prop_payload: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize both RecoveryProposal.to_dict() nested payloads and flat dicts."""
    if not prop_payload:
        return {}
    policy_blk = prop_payload.get("policy") or {}
    action_blk = prop_payload.get("action") or {}
    prov_blk = prop_payload.get("provenance") or {}
    clf_blk = prov_blk.get("fault_classifier") or {}
    anom_blk = prov_blk.get("anomaly_detector") or {}
    rc_blk = prov_blk.get("root_cause_ranker") or {}
    verif_blk = prop_payload.get("verification") or {}

    policy_outcome = policy_blk.get("outcome") or prop_payload.get("policy_outcome") or "UNKNOWN"
    action_status = action_blk.get("status") or prop_payload.get("action_status")
    raw_action_type = action_blk.get("type") or prop_payload.get("proposed_action")
    # Blocked/escalated proposals must never display an approved or actionable operation type
    effective_action_type = None if policy_outcome in ("BLOCKED", "ESCALATED") else raw_action_type

    return {
        "proposal_id": prop_payload.get("proposal_id"),
        "policy_outcome": policy_outcome,
        "risk_reason": policy_blk.get("risk_reason") or prop_payload.get("policy_risk_reason") or prop_payload.get("risk_reason"),
        "approval_state": policy_blk.get("approval_state") or prop_payload.get("approval_state"),
        "action_type": effective_action_type,
        "target_service": action_blk.get("target") or prop_payload.get("target_service") or prop_payload.get("affected_service"),
        "action_status": action_status,
        "infrastructure_mutated": bool(action_blk.get("infrastructure_mutated", prop_payload.get("infrastructure_mutated", False))),
        "predicted_fault": clf_blk.get("predicted_fault") or prop_payload.get("predicted_fault"),
        "fault_confidence": clf_blk.get("confidence", prop_payload.get("fault_confidence")),
        "anomaly_score": anom_blk.get("score", prop_payload.get("anomaly_score")),
        "top_root_cause": rc_blk.get("top1_candidate") or prop_payload.get("root_cause_service"),
        "verification_conditions": verif_blk.get("conditions") or prop_payload.get("verification_conditions") or [],
        "escalation_reason": prop_payload.get("escalation_reason"),
    }


def _compute_duration_seconds(start_utc: Optional[str], end_utc: Optional[str]) -> Optional[float]:
    if not start_utc or not end_utc:
        return None
    try:
        t0 = datetime.datetime.fromisoformat(str(start_utc))
        t1 = datetime.datetime.fromisoformat(str(end_utc))
        return max(0.0, round((t1 - t0).total_seconds(), 2))
    except Exception:
        return None


def enrich_incident_summary(
    item: Dict[str, Any],
    kb: IncidentKnowledgeBase,
    rpt_svc: Any,
    audit_logger: StructuredAuditLogger,
) -> Dict[str, Any]:
    """Produce a truthful, enriched incident summary row from persisted records."""
    inc_id = item["incident_id"]
    full_inc = kb.get_incident(inc_id) or {}
    records = full_inc.get("records", [])
    actions = full_inc.get("actions", [])
    verifications = full_inc.get("verifications", [])
    audit_events = audit_logger.get_events_for_incident(inc_id)

    inc_payload = next((r["payload"] for r in records if r.get("record_type") == "INCIDENT"), {})
    diag_payload = next((r["payload"] for r in records if r.get("record_type") == "DIAGNOSIS"), {})
    raw_prop = next((r["payload"] for r in records if r.get("record_type") == "PROPOSAL"), {})
    prop = _extract_proposal_fields(raw_prop)
    act_payload = actions[0] if actions else {}
    verif_payload = verifications[0] if verifications else {}
    audit_events, audit_provenance = _correlate_audit_events(inc_id, audit_logger)

    act_completed_ev = next(
        (ev for ev in audit_events if ev.get("event_type") == "ACTION_COMPLETED"),
        None,
    )
    resolved_ev = next(
        (ev for ev in reversed(audit_events) if ev.get("event_type") == "INCIDENT_RESOLVED"),
        None,
    )
    policy_ev = next(
        (ev for ev in audit_events if ev.get("event_type") == "POLICY_EVALUATION"),
        None,
    )

    ev_eval = _evaluate_execution_evidence(act_payload, audit_events, item.get("created_at_utc"))
    infra_mutated = bool(ev_eval["is_live_claim"] and ev_eval["evidence_verified"])

    # Determine status & terminal outcome strictly from evidence
    # Distinguish: (1) action requested, (2) restart command executed, (3) sustained recovery verified
    verif_flag = bool(verif_payload.get("is_verified"))
    sample_history_raw = verif_payload.get("sample_history")
    has_explicit_empty_samples = isinstance(sample_history_raw, list) and len(sample_history_raw) == 0
    action_requested = bool(prop or act_payload)
    restart_command_succeeded = bool(ev_eval["is_live_claim"] and ev_eval["evidence_verified"])
    sustained_recovery_verified = bool(verif_flag and not (ev_eval["is_live_claim"] and has_explicit_empty_samples))

    act_status = act_payload.get("status")
    prop_action_status = prop.get("action_status")
    policy_outcome = prop.get("policy_outcome") or (policy_ev.get("policy_decision") if policy_ev else None)

    if ev_eval["is_live_claim"] and not ev_eval["evidence_verified"]:
        status_val = "UNVERIFIED"
        terminal_outcome = "EXECUTION_EVIDENCE_UNVERIFIED"
    elif ev_eval["is_live_claim"] and ev_eval["evidence_verified"] and has_explicit_empty_samples:
        status_val = "RESTART_EXECUTED_UNVERIFIED"
        terminal_outcome = "RESTART_SUCCEEDED_RECOVERY_UNVERIFIED"
    elif sustained_recovery_verified:
        status_val = "RESOLVED"
        if resolved_ev and resolved_ev.get("details", {}).get("outcome"):
            terminal_outcome = resolved_ev["details"]["outcome"]
        elif act_payload:
            terminal_outcome = "RESOLVED_AFTER_RECOVERY"
        else:
            terminal_outcome = "RECOVERED_EXTERNALLY"
    elif prop_action_status == "ESCALATED" or policy_outcome == "ESCALATED":
        status_val = "ESCALATED"
        terminal_outcome = "ESCALATED"
    elif prop_action_status == "BLOCKED" or policy_outcome == "BLOCKED":
        status_val = "BLOCKED"
        terminal_outcome = "BLOCKED"
    elif act_status == "FAILED" or (verif_payload and not verif_flag):
        status_val = "FAILED"
        terminal_outcome = "FAILED"
    elif prop_action_status == "DRY_RUN_COMPLETED" or (act_payload and not ev_eval["is_live_claim"]):
        status_val = "SIMULATED_RECOVERY"
        terminal_outcome = "SIMULATED_DRY_RUN"
    elif item.get("status"):
        status_val = item["status"]
        terminal_outcome = item["status"]
    else:
        status_val = "DETECTED"
        terminal_outcome = "OPEN"

    if ev_eval["is_live_claim"]:
        if ev_eval["evidence_verified"]:
            execution_mode = "ISOLATED_LIVE_LAB"
            execution_origin = (
                "HISTORICAL_AUTHORIZED_LAB_RUN"
                if ev_eval["is_historical_run"]
                else "AUTHORIZED_ISOLATED_LIVE_LAB"
            )
        else:
            execution_mode = "UNVERIFIED_LIVE_CLAIM"
            execution_origin = "UNSUBSTANTIATED_CLAIM"
    elif act_payload:
        execution_mode = "DRY_RUN_SIMULATION"
        execution_origin = "BROWSER_OR_API_DRY_RUN"
    elif policy_outcome in ("BLOCKED", "ESCALATED"):
        execution_mode = "POLICY_GATED"
        execution_origin = "POLICY_GATE_ABSTAINED"
    else:
        execution_mode = "OBSERVE_ONLY"
        execution_origin = "OBSERVE_ONLY"

    closed_at_utc = (
        verif_payload.get("verified_at_utc")
        or (resolved_ev.get("timestamp_utc") if resolved_ev else None)
    )
    duration_sec = _compute_duration_seconds(item.get("created_at_utc"), closed_at_utc)
    if duration_sec is None and verif_payload.get("recovery_duration_seconds") is not None:
        duration_sec = verif_payload.get("recovery_duration_seconds")

    try:
        rpt_meta = rpt_svc.get_report_status(inc_id)
    except Exception:
        rpt_meta = {"incident_id": inc_id, "status": "NOT_GENERATED"}

    correlation_id = (
        inc_payload.get("details", {}).get("correlation_id")
        or next((ev.get("correlation_id") for ev in audit_events if ev.get("correlation_id")), None)
    )

    return {
        "incident_id": inc_id,
        "correlation_id": correlation_id,
        "created_at_utc": item.get("created_at_utc"),
        "closed_at_utc": closed_at_utc,
        "duration_seconds": duration_sec,
        "service_name": inc_payload.get("service_name", "UNKNOWN"),
        "severity": inc_payload.get("severity", "UNKNOWN"),
        "trigger_type": inc_payload.get("trigger_type", "UNKNOWN"),
        "status": status_val,
        "terminal_outcome": terminal_outcome,
        "execution_mode": execution_mode,
        "execution_origin": execution_origin,
        "execution_evidence_verified": ev_eval["evidence_verified"] if ev_eval["is_live_claim"] else None,
        "action_requested": action_requested,
        "restart_command_succeeded": restart_command_succeeded if ev_eval["is_live_claim"] else None,
        "sustained_recovery_verified": sustained_recovery_verified,
        "is_historical_run": ev_eval["is_historical_run"],
        "audit_provenance": audit_provenance,
        "infrastructure_mutated": infra_mutated,
        "predicted_fault": diag_payload.get("fault_type", "NOT AVAILABLE"),
        "fault_confidence": diag_payload.get("confidence"),
        "top_root_cause": diag_payload.get("top_root_cause", "NOT AVAILABLE"),
        "proposed_action": prop.get("action_type") or act_payload.get("action_type"),
        "action_status": act_status or prop_action_status or "NONE",
        "policy_decision": policy_outcome or "NOT AVAILABLE",
        "verification_status": (
            "UNVERIFIED_EMPTY_SAMPLE_HISTORY"
            if (ev_eval["is_live_claim"] and has_explicit_empty_samples)
            else (verif_payload.get("status") or ("NOT_VERIFIED" if not verif_flag else "SUCCESS"))
        ),
        "report_status": rpt_meta.get("status", "NOT_GENERATED"),
        "report_id": rpt_meta.get("report_id"),
        "total_records": item.get("total_records", 0),
        "total_actions": item.get("total_actions", 0),
        "total_verifications": item.get("total_verifications", 0),
    }


def build_incident_investigation(
    incident_id: str,
    kb: IncidentKnowledgeBase,
    rpt_svc: Any,
    audit_logger: StructuredAuditLogger,
) -> Optional[Dict[str, Any]]:
    """Build complete 17-point traceable investigation record for an incident."""
    full_inc = kb.get_incident(incident_id)
    if not full_inc:
        return None

    records = full_inc.get("records", [])
    actions = full_inc.get("actions", [])
    verifications = full_inc.get("verifications", [])
    audit_events, audit_provenance = _correlate_audit_events(incident_id, audit_logger)

    summary = enrich_incident_summary(
        {
            "incident_id": incident_id,
            "created_at_utc": full_inc.get("created_at_utc"),
            "total_records": len(records),
            "total_actions": len(actions),
            "total_verifications": len(verifications),
        },
        kb,
        rpt_svc,
        audit_logger,
    )

    inc_payload = next((r["payload"] for r in records if r.get("record_type") == "INCIDENT"), {})
    obs_records = [r["payload"] for r in records if r.get("record_type") == "OBSERVATION"]
    diag_payload = next((r["payload"] for r in records if r.get("record_type") == "DIAGNOSIS"), {})
    raw_prop = next((r["payload"] for r in records if r.get("record_type") == "PROPOSAL"), {})
    prop = _extract_proposal_fields(raw_prop)
    act_payload = actions[0] if actions else {}
    verif_payload = verifications[0] if verifications else {}

    inc_details = inc_payload.get("details") or {}
    service_name = summary["service_name"]
    environment = (
        "Isolated Disposable Lab (autoheal-demo)"
        if service_name == "autoheal-demo-target"
        else "Local / Docker Compose Stack"
    )

    # B. What happened?
    probe_failed_evs = [ev for ev in audit_events if ev.get("event_type") == "PROBE_FAILED"]
    opened_ev = next((ev for ev in audit_events if ev.get("event_type") == "INCIDENT_OPENED"), None)
    failure_probes = inc_details.get("failure_probes") or [
        {
            "timestamp_utc": ev.get("timestamp_utc"),
            "is_healthy": False,
            "latency_ms": ev.get("details", {}).get("latency_ms"),
            "error": ev.get("details", {}).get("error") or ev.get("message"),
            "state": ev.get("lifecycle_state"),
        }
        for ev in probe_failed_evs
    ]
    latest_features = obs_records[-1].get("features", {}) if obs_records else {}
    error_log_refs = {
        k: latest_features.get(k)
        for k in ("gw_error_log_count", "web_error_log_count", "ai_error_log_count", "pg_error_log_count")
        if latest_features.get(k) is not None
    }
    dep_failures = []
    if latest_features.get("pg_availability") == 0.0 or (latest_features.get("pg_error_log_count") or 0) > 0:
        dep_failures.append("postgres relational connectivity/errors")
    if (latest_features.get("gw_http_5xx_rate") or 0) > 0:
        dep_failures.append(f"api-gateway downstream 5xx rate ({latest_features['gw_http_5xx_rate']:.2f})")

    what_happened = {
        "first_abnormal_signal_utc": (
            failure_probes[0]["timestamp_utc"]
            if failure_probes
            else (opened_ev.get("timestamp_utc") if opened_ev else summary["created_at_utc"])
        ),
        "threshold_reached_utc": opened_ev.get("timestamp_utc") if opened_ev else summary["created_at_utc"],
        "trigger_type": inc_payload.get("trigger_type", "NOT AVAILABLE"),
        "consecutive_failures": inc_details.get("consecutive_failures"),
        "failure_threshold": inc_details.get("threshold"),
        "error_message": inc_details.get("error_message") or inc_details.get("description") or "NOT AVAILABLE",
        "failure_probes": failure_probes,
        "telemetry_window": latest_features,
        "telemetry_observation_count": len(obs_records),
        "error_log_references": error_log_refs,
        "dependency_failures": dep_failures,
    }

    # C. AI Diagnosis
    diag_details = diag_payload.get("details") or {}
    anom_det = diag_details.get("anomaly_detection") or {}
    fault_clf = diag_details.get("fault_classification") or {}
    rc_rank = diag_details.get("root_cause_ranking") or {}
    integrity = diag_details.get("diagnostic_integrity") or {}

    diagnosis_section = {
        "available": bool(diag_payload),
        "timestamp_utc": diag_details.get("timestamp_utc"),
        "anomaly_detection": {
            "model_id": "autoheal-detector-task_a-v1.0.0",
            "algorithm": "IsolationForest",
            "version": anom_det.get("version", "v1.0.0"),
            "is_anomaly": anom_det.get("is_anomaly"),
            "score": anom_det.get("score"),
            "threshold": anom_det.get("threshold"),
        },
        "fault_classification": {
            "model_id": "autoheal-classifier-task_b-v1.0.0",
            "algorithm": "RandomForestClassifier",
            "version": fault_clf.get("version") or diag_payload.get("model_version", "v1.0.0"),
            "predicted_fault": fault_clf.get("predicted_fault") or diag_payload.get("fault_type"),
            "confidence": fault_clf.get("confidence", diag_payload.get("confidence")),
            "probabilities": fault_clf.get("probabilities", {}),
            "confidence_floor": 0.65,
        },
        "root_cause_ranking": {
            "model_id": "autoheal-ranker-task_c-v1.0.0",
            "algorithm": "RandomForestClassifier with dependency graph context (non-GNN)",
            "is_gnn": False,
            "version": rc_rank.get("version", "v1.0.0"),
            "top1_candidate": rc_rank.get("top1_candidate") or diag_payload.get("top_root_cause"),
            "ranked_candidates": rc_rank.get("ranked_candidates", []),
            "candidate_scores": rc_rank.get("candidate_scores", {}),
            "confidence_margin": rc_rank.get("confidence_margin"),
            "note": "Scores represent uncalibrated ranker outputs, not calibrated probabilities.",
        },
        "diagnostic_integrity": {
            "is_contradictory": integrity.get("is_contradictory"),
            "contradiction_reasons": integrity.get("contradiction_reasons", []),
            "diagnostic_warnings": integrity.get("diagnostic_warnings", []),
            "diagnosis_epistemic_status": integrity.get("diagnosis_epistemic_status", "HYPOTHESIS"),
            "is_confirmed_root_cause": False,
            "scenario_ground_truth": integrity.get("scenario_ground_truth"),
            "ground_truth_mismatch": bool(integrity.get("ground_truth_mismatch", False)),
            "mismatch_warning": integrity.get("mismatch_warning"),
            "evidence_signals": integrity.get("evidence_signals", []),
            "telemetry_gaps": integrity.get("telemetry_gaps", []),
        },
        "hypothesis_status": integrity.get("diagnosis_epistemic_status", "HYPOTHESIS"),
        "is_confirmed_root_cause": False,
    }

    # D. Recovery Decision (Policy Engine)
    policy_ev = next((ev for ev in audit_events if ev.get("event_type") == "POLICY_EVALUATION"), None)
    em_stop_ev = next((ev for ev in audit_events if ev.get("event_type") == "EMERGENCY_STOP_TRIGGERED"), None)
    policy_ev_details = policy_ev.get("details", {}) if policy_ev else {}

    policy_outcome = prop.get("policy_outcome") if prop else policy_ev_details.get("is_approved")
    if prop:
        decision_outcome = prop.get("policy_outcome")
    elif policy_ev:
        decision_outcome = policy_ev.get("policy_decision")
    else:
        decision_outcome = "NOT AVAILABLE"

    conf_val = diagnosis_section["fault_classification"]["confidence"]
    target_svc = prop.get("target_service") or policy_ev_details.get("target_service") or service_name

    policy_section = {
        "outcome": decision_outcome,
        "proposed_action": prop.get("action_type") or policy_ev_details.get("proposed_action"),
        "target_service": target_svc,
        "risk_reason": prop.get("risk_reason") or policy_ev_details.get("risk_reason") or "NOT AVAILABLE",
        "policy_version": act_payload.get("policy_version", "v1.0.0"),
        "confidence_gate": {
            "confidence": conf_val,
            "threshold": 0.65,
            "passed": (conf_val >= 0.65) if conf_val is not None else None,
        },
        "target_allowlist": {
            "target": target_svc,
            "in_allowlist": (target_svc in ActionRegistry.PERMITTED_TARGETS and not ActionRegistry.is_protected(target_svc)) if target_svc else False,
            "is_protected": ActionRegistry.is_protected(target_svc) if target_svc else False,
        },
        "cooldown_and_retry": {
            "per_target_cooldown_seconds": 300.0,
            "global_cooldown_seconds": 120.0,
            "max_retries_per_incident": 2,
            "hourly_mutation_budget": 3,
        },
        "emergency_interlock": {
            "triggered_during_incident": bool(em_stop_ev),
            "message": em_stop_ev.get("message") if em_stop_ev else "Passed / Not triggered",
        },
        "verification_conditions": prop.get("verification_conditions", []),
    }

    # E. Execution
    act_completed_ev = next((ev for ev in audit_events if ev.get("event_type") == "ACTION_COMPLETED"), None)
    ev_eval = _evaluate_execution_evidence(act_payload, audit_events, full_inc.get("created_at_utc"))
    execution_section = {
        "executed": bool(act_payload),
        "action_id": act_payload.get("action_id"),
        "action_type": act_payload.get("action_type"),
        "target_resource": act_payload.get("target_resource"),
        "adapter": (
            "DockerExecutionAdapter"
            if summary["infrastructure_mutated"]
            else ("SimulatedExecutionAdapter" if act_payload else "NONE")
        ),
        "execution_mode": summary["execution_mode"],
        "execution_origin": summary["execution_origin"],
        "is_historical_run": summary["is_historical_run"],
        "execution_evidence_verified": ev_eval["evidence_verified"] if ev_eval["is_live_claim"] else None,
        "container_id": ev_eval["container_id"],
        "pre_started_at": ev_eval["pre_started_at"],
        "post_started_at": ev_eval["post_started_at"],
        "audit_provenance": audit_provenance,
        "infrastructure_mutated": summary["infrastructure_mutated"],
        "started_at_utc": act_payload.get("action_started_at_utc"),
        "finished_at_utc": act_payload.get("action_finished_at_utc"),
        "duration_ms": act_payload.get("duration_ms"),
        "status": act_payload.get("status", "NOT_EXECUTED"),
        "command_exit_code": act_payload.get("command_exit_code"),
        "pre_action_state": redact_secrets(act_payload.get("pre_action_state") or {}),
        "post_action_state": redact_secrets(act_payload.get("post_action_state") or {}),
        "output_message": redact_secrets(act_payload.get("output_message")),
        "error_message": redact_secrets(act_payload.get("error_message")),
        "audit_event": act_completed_ev,
    }

    # F. Verification
    verif_flag = bool(verif_payload.get("is_verified"))
    sample_history_list = verif_payload.get("sample_history") or []
    has_explicit_empty_samples = (
        isinstance(verif_payload.get("sample_history"), list)
        and len(sample_history_list) == 0
    )
    sustained_verified = bool(verif_flag and not (ev_eval["is_live_claim"] and has_explicit_empty_samples))
    verification_limitation = (
        f"Verification record '{verif_payload.get('verification_id', 'unknown')}' contains is_verified={verif_flag} "
        f"and consecutive_healthy_samples={verif_payload.get('consecutive_healthy_samples', 0)}, but sample_history "
        "is empty ([]). Because individual post-restart probe samples were not persisted, sustained application "
        "recovery is NOT labeled as independently verified."
        if (ev_eval["is_live_claim"] and has_explicit_empty_samples)
        else None
    )

    verification_section = {
        "available": bool(verif_payload),
        "verification_id": verif_payload.get("verification_id"),
        "status": "UNVERIFIED_EMPTY_SAMPLE_HISTORY" if (ev_eval["is_live_claim"] and has_explicit_empty_samples) else verif_payload.get("status", "NOT_VERIFIED"),
        "recorded_status": verif_payload.get("status"),
        "recorded_is_verified_flag": verif_flag,
        "is_verified": sustained_verified,
        "verification_limitation": verification_limitation,
        "verified_at_utc": verif_payload.get("verified_at_utc"),
        "recovery_duration_seconds": verif_payload.get("recovery_duration_seconds"),
        "consecutive_healthy_samples": verif_payload.get("consecutive_healthy_samples", 0),
        "required_consecutive_samples": verif_payload.get("required_consecutive_samples", 3),
        "total_samples_evaluated": verif_payload.get("total_samples_evaluated", 0),
        "measured_evidence": verif_payload.get("measured_evidence") or {},
        "sample_history": sample_history_list,
        "failure_reasons": verif_payload.get("failure_reasons") or [],
    }

    # G. What was fixed? (strictly honest attribution)
    fault_label = summary["predicted_fault"]
    top_rc = summary["top_root_cause"]
    is_verified = verification_section["is_verified"]
    infra_mutated = summary["infrastructure_mutated"]
    action_requested = bool(prop or act_payload)
    restart_command_succeeded = bool(infra_mutated and ev_eval["evidence_verified"])

    if ev_eval["is_live_claim"] and not ev_eval["evidence_verified"]:
        what_changed = (
            "Execution evidence unverified: live restart was claimed, but pre/post container "
            "state transition and exit-code proof are missing or incomplete."
        )
    elif infra_mutated and not is_verified:
        prefix = "Historical authorized isolated-lab run: " if summary["is_historical_run"] else ""
        cid = ev_eval.get("container_id") or execution_section["target_resource"]
        what_changed = (
            f"{prefix}Container restart command succeeded ({execution_section['action_type']}) on isolated target "
            f"'{execution_section['target_resource']}' (container {cid}; started_at {ev_eval.get('pre_started_at')} -> "
            f"{ev_eval.get('post_started_at')}). Sustained post-restart application recovery is NOT independently "
            "verified because sample_history is empty ([])."
        )
    elif infra_mutated and is_verified:
        prefix = "Historical authorized isolated-lab run: " if summary["is_historical_run"] else ""
        cid = ev_eval.get("container_id") or execution_section["target_resource"]
        what_changed = (
            f"{prefix}Executed container restart ({execution_section['action_type']}) on verified isolated target "
            f"'{execution_section['target_resource']}' (container {cid}; started_at {ev_eval.get('pre_started_at')} -> {ev_eval.get('post_started_at')})."
        )
    elif execution_section["executed"] and not infra_mutated:
        what_changed = f"Simulated {execution_section['action_type']} in dry-run mode; zero real infrastructure was modified."
    elif summary["terminal_outcome"] == "RECOVERED_EXTERNALLY":
        what_changed = "Service probes returned healthy externally without any automated infrastructure repair or container mutation (no action executed)."
    else:
        what_changed = "No remediation change was applied to infrastructure."

    unresolved_items: List[str] = []
    if verification_limitation:
        unresolved_items.append(verification_limitation)
    if not infra_mutated and summary["terminal_outcome"] != "RECOVERED_EXTERNALLY":
        unresolved_items.append("Dry-run / non-mutating mode: real target container was not restarted by the controller.")
    if summary["terminal_outcome"] == "RECOVERED_EXTERNALLY":
        unresolved_items.append("External recovery observed: healthy probes do NOT represent an automated infrastructure repair.")
    if not is_verified and not verification_limitation:
        unresolved_items.append("Sustained multi-sample recovery verification has not passed.")
    if diagnosis_section["diagnostic_integrity"].get("ground_truth_mismatch"):
        unresolved_items.append(
            diagnosis_section["diagnostic_integrity"].get("mismatch_warning")
            or "Model classification/ranking diverged from fault-scenario ground truth (hypothesis only)."
        )
    for dw in diagnosis_section["diagnostic_integrity"].get("diagnostic_warnings", []):
        if dw not in unresolved_items:
            unresolved_items.append(dw)
    if diagnosis_section["diagnostic_integrity"]["telemetry_gaps"]:
        gaps = diagnosis_section["diagnostic_integrity"]["telemetry_gaps"]
        gap_note = f"{len(gaps)} optional model telemetry features were unavailable and imputed."
        if not any("features were missing and imputed" in u or "telemetry features were unavailable" in u for u in unresolved_items):
            unresolved_items.append(gap_note)

    mismatch_tag = " [GROUND-TRUTH MISMATCH WARNING]" if diagnosis_section["diagnostic_integrity"].get("ground_truth_mismatch") else ""
    what_was_fixed = {
        "original_problem": f"Service '{service_name}' failed consecutive liveness probes ({what_happened['error_message']}).",
        "affected_component": service_name,
        "confirmed_or_suspected_cause": (
            f"Hypothesis (unconfirmed): {fault_label} localized candidate '{top_rc}'{mismatch_tag}"
            if fault_label != "NOT AVAILABLE"
            else "Diagnosis unavailable"
        ),
        "operation_applied": execution_section["action_type"] or "None",
        "what_changed": what_changed,
        "action_requested": action_requested,
        "restart_command_succeeded": restart_command_succeeded,
        "sustained_recovery_verified": is_verified,
        "availability_returned": is_verified,
        "recovery_verified": is_verified,
        "genuine_live_fix": bool(infra_mutated and is_verified and execution_section["status"] == "SUCCESS"),
        "unresolved_items": unresolved_items,
    }

    return {
        "incident_id": incident_id,
        "created_at_utc": full_inc.get("created_at_utc"),
        "environment": environment,
        "summary": summary,
        "what_happened": what_happened,
        "diagnosis": diagnosis_section,
        "policy_decision": policy_section,
        "execution": execution_section,
        "verification": verification_section,
        "what_was_fixed": what_was_fixed,
        "audit_events": audit_events,
        "report_status": rpt_svc.get_report_status(incident_id),
        # Preserve raw lists for backward compatibility
        "records": records,
        "actions": actions,
        "verifications": verifications,
    }


def build_model_registry_and_integrity(repo_root: Path) -> Dict[str, Any]:
    """Load model_integrity_manifest.json, model metadata.json files, and verify live SHA-256."""
    models_dir = repo_root / "models"
    manifest_status = "UNVERIFIED"
    manifest_error = None
    manifest_data: Dict[str, Any] = {}

    try:
        manifest_data = load_manifest(models_dir)
        manifest_status = "VERIFIED"
    except ModelIntegrityError as exc:
        manifest_status = "INTEGRITY_ERROR"
        manifest_error = str(exc)
        manifest_path = models_dir / "model_integrity_manifest.json"
        if manifest_path.exists():
            try:
                manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception:
                manifest_data = {}

    task_dirs = [
        ("autoheal-detector-task_a-v1.0.0", "anomaly_detection/v1.0.0/model.joblib", models_dir / "anomaly_detection" / "v1.0.0"),
        ("autoheal-classifier-task_b-v1.0.0", "fault_classification/v1.0.0/model.joblib", models_dir / "fault_classification" / "v1.0.0"),
        ("autoheal-ranker-task_c-v1.0.0", "root_cause_ranking/v1.0.0/model.joblib", models_dir / "root_cause_ranking" / "v1.0.0"),
    ]

    artifacts = manifest_data.get("artifacts", {})
    models_list: List[Dict[str, Any]] = []

    for model_id, artifact_key, task_dir in task_dirs:
        model_path = task_dir / "model.joblib"
        meta_path = task_dir / "metadata.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        art_entry = artifacts.get(artifact_key, {})

        verified = False
        actual_sha = None
        verify_msg = "OK"
        if not model_path.exists():
            verify_msg = "Artifact file missing"
        else:
            actual_sha = _sha256_of_file(model_path)
            if manifest_data:
                try:
                    verify_artifact(model_path, manifest_data, artifact_key)
                    verified = True
                except ModelIntegrityError as exc:
                    verify_msg = str(exc)
            else:
                verify_msg = manifest_error or "Manifest unavailable"

        feature_schema = meta.get("feature_schema") or {}
        ds_lineage = meta.get("dataset_lineage") or {}
        models_list.append({
            "model_id": model_id,
            "artifact_key": artifact_key,
            "task": art_entry.get("task") or meta.get("task_name"),
            "algorithm": meta.get("algorithm") or art_entry.get("algorithm"),
            "is_gnn": False,
            "architecture_note": (
                "Random Forest with dependency graph context (non-GNN)"
                if "ranker" in model_id
                else meta.get("algorithm")
            ),
            "version": meta.get("model_version") or art_entry.get("model_version", "v1.0.0"),
            "saved_at_utc": meta.get("saved_at_utc"),
            "estimator_parameters": meta.get("estimator_parameters", {}),
            "input_feature_count": feature_schema.get("feature_count"),
            "input_features": feature_schema.get("feature_columns", []),
            "zero_variance_excluded": feature_schema.get("zero_variance_excluded", []),
            "unmonitored_excluded": feature_schema.get("unmonitored_excluded", []),
            "supported_classes": meta.get("classes") or art_entry.get("fault_classes") or meta.get("candidate_services") or [],
            "threshold_selection": meta.get("threshold_selection"),
            "dataset_version": ds_lineage.get("dataset_version"),
            "task_scope": ds_lineage.get("task_scope"),
            "expected_sha256": art_entry.get("sha256"),
            "actual_sha256": actual_sha,
            "integrity_verified": verified,
            "integrity_message": verify_msg,
            "available": model_path.exists(),
            "checked_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "validation_metrics": meta.get("validation_selection_metrics") or meta.get("cross_validation_results"),
        })

    return {
        "manifest_status": manifest_status,
        "manifest_error": manifest_error,
        "established_at_utc": manifest_data.get("_established_at_utc"),
        "checked_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "models": models_list,
    }


def query_prometheus_metrics(prom_url: str) -> Dict[str, Any]:
    """Query real live Prometheus server over bounded timeout; never fabricates series."""
    prom_url = prom_url.rstrip("/")
    now_ts = datetime.datetime.now(datetime.timezone.utc).timestamp()
    start_ts = now_ts - 900  # Last 15 minutes
    step = "15s"

    queries = {
        "up_services": "up{job=~\"api-gateway|web-service|ai-service\"}",
        "latency_p50_ms": "histogram_quantile(0.50, sum(rate(http_request_duration_seconds_bucket[1m])) by (le)) * 1000",
        "latency_p95_ms": "histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket[1m])) by (le)) * 1000",
        "http_5xx_ratio": "sum(rate(http_requests_total{status_code=~\"5..\"}[1m])) / clamp_min(sum(rate(http_requests_total[1m])), 1)",
        "process_cpu_seconds": "rate(process_cpu_seconds_total[1m])",
        "process_memory_mb": "process_resident_memory_bytes / (1024 * 1024)",
    }

    series: Dict[str, Any] = {}
    reachable = False
    error_reason = None

    for key, expr in queries.items():
        params = urllib.parse.urlencode({
            "query": expr,
            "start": f"{start_ts:.0f}",
            "end": f"{now_ts:.0f}",
            "step": step,
        })
        url = f"{prom_url}/api/v1/query_range?{params}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AutoHeal-SRE-Portal/1.0"})
            with urllib.request.urlopen(req, timeout=1.0) as resp:
                if resp.status == 200:
                    reachable = True
                    payload = json.loads(resp.read().decode("utf-8"))
                    if payload.get("status") == "success":
                        raw_res = payload.get("data", {}).get("result", [])
                        cleaned_res = []
                        for s_item in raw_res:
                            clean_vals = []
                            for pair in s_item.get("values", []):
                                if len(pair) == 2:
                                    try:
                                        num = float(pair[1])
                                        if num == num and abs(num) != float("inf"):
                                            clean_vals.append([pair[0], str(num)])
                                    except (ValueError, TypeError):
                                        continue
                            if clean_vals:
                                item_copy = dict(s_item)
                                item_copy["values"] = clean_vals
                                cleaned_res.append(item_copy)
                        series[key] = cleaned_res
                    else:
                        series[key] = []
        except Exception as exc:
            error_reason = str(exc)
            break

    return {
        "prometheus_available": reachable,
        "prometheus_url": prom_url,
        "source": "PROMETHEUS" if reachable else "NOT_AVAILABLE",
        "error": None if reachable else (error_reason or "Prometheus server unreachable"),
        "queried_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "series": series if reachable else {},
    }


def build_fault_lab_catalog(repo_root: Path) -> List[Dict[str, Any]]:
    """Load real registered fault scenarios and YAML experiment configs."""
    from fault_injector.core.registry import registry

    configs_dir = repo_root / "experiments" / "configs"
    yaml_configs: Dict[str, str] = {}
    if configs_dir.exists():
        for p in list(configs_dir.glob("*.yaml")) + list(configs_dir.glob("*.yml")):
            try:
                text = p.read_text(encoding="utf-8")
                for line in text.splitlines():
                    if line.strip().startswith("scenario_id:"):
                        sid = line.split(":", 1)[1].strip().strip('"').strip("'")
                        yaml_configs[sid] = p.name
                        break
            except Exception:
                continue

    expected_signatures = {
        "SERVICE_CRASH": "Target availability drops to 0.0, HTTP 5xx spikes at gateway, process memory/CPU zeroed.",
        "DATABASE_UNAVAILABLE": "PostgreSQL readiness fails, web-service throws pool/DB errors and HTTP 5xx, gateway 5xx rises.",
        "CPU_OVERLOAD": "Bounded worker container CPU utilization saturates; HTTP services remain isolated.",
        "MEMORY_PRESSURE": "Bounded worker container RSS memory approaches ceiling without swap exhaustion.",
        "TRAFFIC_OVERLOAD": "Gateway request rate surges, p95 latency climbs under concurrent load.",
        "NONE": "Nominal baseline Golden Signals with zero injected faults.",
        "NETWORK_LATENCY": "Network delay/loss proxy injection (blocked by safety policy without Toxiproxy).",
        "BAD_DEPLOYMENT": "Invalid downstream URL/port config override in isolated fixture.",
    }

    catalog: List[Dict[str, Any]] = []
    for s in registry.list_all():
        ft_val = s.fault_type.value
        rec_action = ActionRegistry.RECOMMENDED_ACTION_MAPPING.get(ft_val)
        catalog.append({
            "scenario_id": s.scenario_id,
            "title": s.title,
            "description": s.description,
            "fault_type": ft_val,
            "allowed_targets": s.allowed_targets,
            "expected_root_cause_service": s.expected_root_cause_service,
            "expected_affected_services": s.expected_affected_services,
            "default_duration_seconds": s.default_duration_seconds,
            "max_duration_seconds": s.max_duration_seconds,
            "status": s.status,
            "status_reason": s.status_reason,
            "adapter_class_name": s.adapter_class_name,
            "config_file": yaml_configs.get(s.scenario_id),
            "expected_telemetry_signature": expected_signatures.get(ft_val, "Measured Golden Signals deviation."),
            "expected_diagnosis_class": ft_val if ft_val in ("NORMAL", "SERVICE_CRASH", "DATABASE_UNAVAILABLE") else f"UNSUPPORTED ({ft_val} — policy abstains/blocks)",
            "permitted_recovery_option": rec_action.value if rec_action else "NONE (No automated action; observe/escalate)",
            "dry_run_simulation_supported": ft_val in ("SERVICE_CRASH", "DATABASE_UNAVAILABLE", "TRAFFIC_OVERLOAD", "NONE"),
            "isolated_live_eligible": False,
        })

    # Also register the verified isolated disposable lab target scenario (documentation/CLI metadata)
    catalog.append({
        "scenario_id": "SCN_ISOLATED_DEMO_TARGET_OUTAGE",
        "title": "Disposable Demo Target Outage (autoheal-demo-target)",
        "description": "Controlled HTTP 503 outage in isolated Compose project 'autoheal-demo'. Browser runs observe-only or dry-run simulation; live restart is strictly CLI/operator authorized.",
        "fault_type": "SERVICE_CRASH",
        "allowed_targets": ["autoheal-demo-target"],
        "expected_root_cause_service": "autoheal-demo-target",
        "expected_affected_services": ["autoheal-demo-target"],
        "default_duration_seconds": 15.0,
        "max_duration_seconds": 30.0,
        "status": "SUPPORTED",
        "status_reason": None,
        "adapter_class_name": "DockerExecutionAdapter (CLI/operator opt-in only)",
        "config_file": "docker-compose.demo.yml",
        "expected_telemetry_signature": expected_signatures["SERVICE_CRASH"],
        "expected_diagnosis_class": "SERVICE_CRASH",
        "permitted_recovery_option": RecoveryActionType.RESTART_CONTAINER.value,
        "dry_run_simulation_supported": True,
        "isolated_live_eligible": True,
    })

    return catalog


def build_research_evaluation_data(repo_root: Path) -> Dict[str, Any]:
    """Load actual Phase 19 research evaluation and overhead measurement JSON artifacts."""
    res_path = repo_root / "experiments" / "results" / "phase_19_research_evaluation_results.json"
    ovh_path = repo_root / "experiments" / "results" / "system_overhead_measurements.json"

    research = json.loads(res_path.read_text(encoding="utf-8")) if res_path.exists() else None
    overhead = json.loads(ovh_path.read_text(encoding="utf-8")) if ovh_path.exists() else None

    return {
        "research_evaluation": research,
        "research_source_file": "experiments/results/phase_19_research_evaluation_results.json" if research else None,
        "system_overhead": overhead,
        "overhead_source_file": "experiments/results/system_overhead_measurements.json" if overhead else None,
        "model_registry": build_model_registry_and_integrity(repo_root),
    }


def build_lifecycle_state_machine_spec() -> Dict[str, Any]:
    """Export actual IncidentStateMachine transitions from recovery_controller.contracts."""
    return {
        "states": [s.value for s in IncidentStateMachine.ALLOWED_TRANSITIONS.keys()],
        "transitions": {
            state.value: sorted(t.value for t in targets)
            for state, targets in IncidentStateMachine.ALLOWED_TRANSITIONS.items()
        },
        "terminal_states": ["RESOLVED", "ESCALATED"],
    }


def build_orchestration_pipeline_view(
    repo_root: Path,
    incident_id: Optional[str] = None,
    kb: Optional[IncidentKnowledgeBase] = None,
    rpt_svc: Optional[Any] = None,
    audit_logger: Optional[StructuredAuditLogger] = None,
) -> Dict[str, Any]:
    """Build full AI & recovery orchestration pipeline architecture + optional incident trace."""
    model_reg = build_model_registry_and_integrity(repo_root)
    models_by_id = {m["model_id"]: m for m in model_reg["models"]}

    stages_spec = [
        {
            "stage_id": "telemetry_window",
            "order": 1,
            "name": "Telemetry Window",
            "role": "Ingest bounded 5s Golden Signal window from Prometheus / Tempo / Liveness Probes",
        },
        {
            "stage_id": "feature_engineering",
            "order": 2,
            "name": "Feature Engineering",
            "role": "Align 23 active metric/log features (from 40 audited columns; zero-variance & unmonitored excluded)",
        },
        {
            "stage_id": "task_a",
            "order": 3,
            "name": "Task A — Anomaly Detection",
            "role": "IsolationForest (100 estimators, threshold 0.4784) flags non-nominal telemetry deviation",
            "model": models_by_id.get("autoheal-detector-task_a-v1.0.0"),
        },
        {
            "stage_id": "task_b",
            "order": 4,
            "name": "Task B — Fault Classification",
            "role": "RandomForestClassifier (100 estimators, max_depth 10) classifies NORMAL / SERVICE_CRASH / DATABASE_UNAVAILABLE",
            "model": models_by_id.get("autoheal-classifier-task_b-v1.0.0"),
        },
        {
            "stage_id": "task_c",
            "order": 5,
            "name": "Task C — Root-Cause Ranking",
            "role": "RandomForestClassifier with dependency graph context (NON-GNN architecture) ranks candidate services",
            "model": models_by_id.get("autoheal-ranker-task_c-v1.0.0"),
        },
        {
            "stage_id": "recovery_policy",
            "order": 6,
            "name": "Recovery Policy",
            "role": "7-gate deterministic safety evaluator (taxonomy, anomaly, contradictions, >=0.65 confidence, allowlist, retries, cooldowns/budget)",
        },
        {
            "stage_id": "executor",
            "order": 7,
            "name": "Executor",
            "role": "SimulatedExecutionAdapter (default dry-run) or isolated Docker/K8s adapter guarded by emergency interlock",
        },
        {
            "stage_id": "verification",
            "order": 8,
            "name": "Verification",
            "role": "Sustained multi-sample liveness confirmation (3 consecutive healthy checks) prior to RESOLVED closure",
        },
    ]

    incident_trace: Optional[Dict[str, Any]] = None
    if incident_id and kb is not None and audit_logger is not None:
        inv = build_incident_investigation(incident_id, kb, rpt_svc, audit_logger)
        if inv:
            diag = inv["diagnosis"]
            pol = inv["policy_decision"]
            exe = inv["execution"]
            ver = inv["verification"]
            obs_feats = inv["what_happened"]["telemetry_window"]

            anom = diag["anomaly_detection"]
            clf = diag["fault_classification"]
            rc = diag["root_cause_ranking"]
            integ = diag["diagnostic_integrity"]

            # Determine per-stage status accurately
            task_a_status = "COMPLETED" if diag["available"] else "NOT_RUN"
            task_b_status = "COMPLETED" if diag["available"] else "NOT_RUN"
            if diag["available"] and (not anom.get("is_anomaly") or clf.get("predicted_fault") == "NORMAL" or (clf.get("confidence") or 0) < 0.65):
                task_c_status = "ABSTAINED"
            elif rc.get("top1_candidate") and rc.get("top1_candidate") != "NONE":
                task_c_status = "COMPLETED"
            else:
                task_c_status = "SKIPPED"

            pol_out = pol.get("outcome")
            policy_stage_status = (
                "COMPLETED"
                if pol_out == "APPROVED"
                else ("BLOCKED" if pol_out in ("BLOCKED", "ESCALATED") else "NOT_RUN")
            )
            exec_stage_status = (
                "COMPLETED"
                if exe.get("executed") and exe.get("status") == "SUCCESS"
                else ("FAILED" if exe.get("executed") else "SKIPPED")
            )
            ver_stage_status = (
                "COMPLETED"
                if ver.get("is_verified")
                else ("FAILED" if ver.get("available") else "NOT_RUN")
            )

            incident_trace = {
                "incident_id": incident_id,
                "service_name": inv["summary"]["service_name"],
                "execution_mode": inv["summary"]["execution_mode"],
                "stages": {
                    "telemetry_window": {
                        "status": "COMPLETED" if obs_feats else "NOT_RUN",
                        "input": {"service_name": inv["summary"]["service_name"], "trigger": inv["what_happened"]["trigger_type"]},
                        "output": redact_secrets(obs_feats),
                    },
                    "feature_engineering": {
                        "status": "COMPLETED" if diag["available"] else "NOT_RUN",
                        "input": {"raw_features_present": len(obs_feats)},
                        "output": {
                            "evidence_signals_used": integ.get("evidence_signals", []),
                            "telemetry_gaps_imputed": integ.get("telemetry_gaps", []),
                        },
                    },
                    "task_a": {
                        "status": task_a_status,
                        "input": {"feature_count": len(integ.get("evidence_signals", [])) + len(integ.get("telemetry_gaps", []))},
                        "output": anom,
                    },
                    "task_b": {
                        "status": task_b_status,
                        "input": {"is_anomaly": anom.get("is_anomaly")},
                        "output": clf,
                    },
                    "task_c": {
                        "status": task_c_status,
                        "input": {"eligible": task_c_status == "COMPLETED", "is_gnn": False},
                        "output": rc,
                    },
                    "recovery_policy": {
                        "status": policy_stage_status,
                        "input": {
                            "predicted_fault": clf.get("predicted_fault"),
                            "confidence": clf.get("confidence"),
                            "top1_root_cause": rc.get("top1_candidate"),
                            "is_contradictory": integ.get("is_contradictory"),
                        },
                        "output": pol,
                    },
                    "executor": {
                        "status": exec_stage_status,
                        "input": {"proposed_action": pol.get("proposed_action"), "target": pol.get("target_service")},
                        "output": {k: v for k, v in exe.items() if k != "audit_event"},
                    },
                    "verification": {
                        "status": ver_stage_status,
                        "input": {"required_samples": ver.get("required_consecutive_samples")},
                        "output": ver,
                    },
                },
            }

    return {
        "pipeline_stages": stages_spec,
        "model_registry": model_reg,
        "incident_trace": incident_trace,
    }

