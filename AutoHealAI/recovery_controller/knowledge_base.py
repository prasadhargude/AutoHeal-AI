"""Incident Knowledge Base and Historical Outcome Learning Module (Phase 17).

Provides auditable persistence, traceable historical learning, and verification-gated
statistics for AutoHeal AI.
- Tracks incidents, observations, diagnoses, actions, and verifications.
- Updates historical success statistics exclusively from verified outcomes.
- Retains failure outcomes without erasure to avoid survivorship bias.
- Exports dashboard history and downloadable experiment reports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import datetime
from enum import Enum
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from recovery_controller.contracts import (
    ActionRequest,
    ActionResult,
    RecoveryActionType,
    VerificationOutcome,
    VerificationStatus,
)


class KnowledgeRecordType(str, Enum):
    """Types of knowledge base records."""
    INCIDENT = "INCIDENT"
    OBSERVATION = "OBSERVATION"
    DIAGNOSIS = "DIAGNOSIS"
    PROPOSAL = "PROPOSAL"
    ACTION = "ACTION"
    VERIFICATION = "VERIFICATION"


@dataclass
class KnowledgeBaseRecord:
    """Immutable record stored in the Incident Knowledge Base."""
    record_id: str
    incident_id: str
    record_type: KnowledgeRecordType
    timestamp_utc: str
    payload: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "record_id": self.record_id,
            "incident_id": self.incident_id,
            "record_type": self.record_type.value,
            "timestamp_utc": self.timestamp_utc,
            "payload": self.payload,
        }


class IncidentKnowledgeBase:
    """Auditable knowledge base tracking incident remediations, verifications, and success stats."""

    def __init__(self, storage_path: Optional[str] = None) -> None:
        self.storage_path = Path(storage_path) if storage_path else None
        self._records: List[KnowledgeBaseRecord] = []
        self._record_ids: set[str] = set()
        self._loaded_size: int = 0
        self._incidents: Dict[str, Dict[str, Any]] = {}
        self._proposals: Dict[str, Dict[str, Any]] = {}
        self._actions: Dict[str, Dict[str, Any]] = {}
        self._verifications: Dict[str, Dict[str, Any]] = {}

        if self.storage_path and self.storage_path.exists():
            self._load_from_storage()

    def _persist_record(self, record: KnowledgeBaseRecord) -> None:
        """Append record to persistent JSONL log if configured."""
        self._record_ids.add(record.record_id)
        if self.storage_path:
            self.storage_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.storage_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record.to_dict()) + "\n")
            try:
                self._loaded_size = self.storage_path.stat().st_size
            except OSError:
                pass

    def _sync_from_storage(self) -> None:
        """Reload newly appended JSONL records from disk if another instance wrote to storage_path."""
        if not self.storage_path or not self.storage_path.exists():
            return
        try:
            current_size = self.storage_path.stat().st_size
        except OSError:
            return
        if current_size == self._loaded_size:
            return
        if current_size < self._loaded_size:
            # File truncated or replaced; reset cleanly before re-reading
            self._records.clear()
            self._record_ids.clear()
            self._incidents.clear()
            self._proposals.clear()
            self._actions.clear()
            self._verifications.clear()
            self._loaded_size = 0
        self._load_from_storage()

    def _load_from_storage(self) -> None:
        """Load records from existing storage file (incrementally from _loaded_size)."""
        if not self.storage_path or not self.storage_path.exists():
            return
        with open(self.storage_path, "r", encoding="utf-8") as f:
            if self._loaded_size > 0:
                f.seek(self._loaded_size)
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    rec_id = data["record_id"]
                    if rec_id in self._record_ids:
                        continue
                    rec = KnowledgeBaseRecord(
                        record_id=rec_id,
                        incident_id=data["incident_id"],
                        record_type=KnowledgeRecordType(data["record_type"]),
                        timestamp_utc=data["timestamp_utc"],
                        payload=data["payload"],
                    )
                    self._record_ids.add(rec_id)
                    self._records.append(rec)
                    self._index_record(rec)
                except Exception:
                    continue
            self._loaded_size = f.tell()

    def _index_record(self, record: KnowledgeBaseRecord) -> None:
        """Index record into lookup maps."""
        inc_id = record.incident_id
        if inc_id not in self._incidents:
            self._incidents[inc_id] = {
                "incident_id": inc_id,
                "created_at_utc": record.timestamp_utc,
                "records": [],
                "actions": [],
                "verifications": [],
            }
        self._incidents[inc_id]["records"].append(record)

        if record.record_type == KnowledgeRecordType.ACTION:
            action_id = record.payload.get("action_id", "")
            if action_id:
                self._actions[action_id] = record.payload
                self._incidents[inc_id]["actions"].append(record.payload)

        elif record.record_type == KnowledgeRecordType.PROPOSAL:
            prop_id = record.payload.get("proposal_id", "")
            if prop_id:
                self._proposals[prop_id] = record.payload

        elif record.record_type == KnowledgeRecordType.VERIFICATION:
            verif_id = record.payload.get("verification_id", "")
            action_id = record.payload.get("action_id", "")
            if verif_id:
                self._verifications[verif_id] = record.payload
                self._incidents[inc_id]["verifications"].append(record.payload)
                if action_id and action_id in self._actions:
                    self._actions[action_id]["verification"] = record.payload

    def record_incident(
        self,
        incident_id: str,
        severity: str,
        trigger_type: str,
        service_name: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> KnowledgeBaseRecord:
        """Record the declaration of an incident."""
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        rec_id = f"inc-{incident_id[:8]}-{len(self._records):04d}"
        payload = {
            "incident_id": incident_id,
            "severity": severity,
            "trigger_type": trigger_type,
            "service_name": service_name,
            "details": details or {},
        }
        rec = KnowledgeBaseRecord(
            record_id=rec_id,
            incident_id=incident_id,
            record_type=KnowledgeRecordType.INCIDENT,
            timestamp_utc=now_iso,
            payload=payload,
        )
        self._records.append(rec)
        self._index_record(rec)
        self._persist_record(rec)
        return rec

    def record_observation(
        self,
        incident_id: str,
        feature_window: Dict[str, Any],
        window_end_utc: Optional[str] = None,
    ) -> KnowledgeBaseRecord:
        """Record a compact telemetry observation window associated with an incident."""
        now_iso = window_end_utc or datetime.datetime.now(datetime.timezone.utc).isoformat()
        rec_id = f"obs-{incident_id[:8]}-{len(self._records):04d}"
        payload = {
            "incident_id": incident_id,
            "window_end_utc": now_iso,
            "features": feature_window,
        }
        rec = KnowledgeBaseRecord(
            record_id=rec_id,
            incident_id=incident_id,
            record_type=KnowledgeRecordType.OBSERVATION,
            timestamp_utc=now_iso,
            payload=payload,
        )
        self._records.append(rec)
        self._index_record(rec)
        self._persist_record(rec)
        return rec

    def record_diagnosis(
        self,
        incident_id: str,
        fault_type: str,
        confidence: float,
        top_root_cause: str,
        model_version: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> KnowledgeBaseRecord:
        """Record an ML diagnosis for an incident."""
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        rec_id = f"diag-{incident_id[:8]}-{len(self._records):04d}"
        payload = {
            "incident_id": incident_id,
            "fault_type": fault_type,
            "confidence": round(confidence, 4),
            "top_root_cause": top_root_cause,
            "model_version": model_version,
            "details": details or {},
        }
        rec = KnowledgeBaseRecord(
            record_id=rec_id,
            incident_id=incident_id,
            record_type=KnowledgeRecordType.DIAGNOSIS,
            timestamp_utc=now_iso,
            payload=payload,
        )
        self._records.append(rec)
        self._index_record(rec)
        self._persist_record(rec)
        return rec

    def record_action(
        self,
        action_request: ActionRequest,
        action_result: ActionResult,
    ) -> KnowledgeBaseRecord:
        """Record an executed recovery action and its immediate output."""
        now_iso = action_result.action_finished_at_utc or datetime.datetime.now(datetime.timezone.utc).isoformat()
        rec_id = f"act-{action_result.action_id[:8]}-{len(self._records):04d}"
        payload = {
            "action_id": action_result.action_id,
            "incident_id": action_result.incident_id,
            "action_type": action_result.action_type.value,
            "target_resource": action_result.target_resource,
            "policy_version": action_request.policy_version,
            "idempotency_key": action_request.idempotency_key,
            "status": action_result.status,
            "action_started_at_utc": action_result.action_started_at_utc,
            "action_finished_at_utc": action_result.action_finished_at_utc,
            "duration_ms": action_result.duration_ms,
            "command_exit_code": action_result.command_exit_code,
            "infrastructure_mutated": action_result.infrastructure_mutated,
            "pre_action_state": action_result.pre_action_state,
            "post_action_state": action_result.post_action_state,
            "output_message": action_result.output_message,
            "error_message": action_result.error_message,
            "parameters": action_request.parameters,
            "details": action_result.details,
        }
        rec = KnowledgeBaseRecord(
            record_id=rec_id,
            incident_id=action_result.incident_id,
            record_type=KnowledgeRecordType.ACTION,
            timestamp_utc=now_iso,
            payload=payload,
        )
        self._records.append(rec)
        self._index_record(rec)
        self._persist_record(rec)
        return rec

    def record_verification(
        self,
        verification_outcome: VerificationOutcome,
    ) -> KnowledgeBaseRecord:
        """Record post-action sustained verification evidence."""
        now_iso = verification_outcome.verified_at_utc or datetime.datetime.now(datetime.timezone.utc).isoformat()
        rec_id = f"ver-{verification_outcome.verification_id[:8]}-{len(self._records):04d}"
        payload = verification_outcome.to_dict()
        rec = KnowledgeBaseRecord(
            record_id=rec_id,
            incident_id=verification_outcome.incident_id,
            record_type=KnowledgeRecordType.VERIFICATION,
            timestamp_utc=now_iso,
            payload=payload,
        )
        self._records.append(rec)
        self._index_record(rec)
        self._persist_record(rec)
        return rec

    def record_proposal(
        self,
        proposal: Any,
    ) -> KnowledgeBaseRecord:
        """Record an approved or evaluated recovery proposal."""
        now_iso = getattr(proposal, "timestamp_utc", None) or datetime.datetime.now(datetime.timezone.utc).isoformat()
        prop_id = getattr(proposal, "proposal_id", f"prop-{len(self._records):04d}")
        inc_id = getattr(proposal, "incident_id", "unassigned")
        payload = proposal.to_dict() if hasattr(proposal, "to_dict") else dict(proposal)
        rec = KnowledgeBaseRecord(
            record_id=f"prop-{prop_id[:8]}-{len(self._records):04d}",
            incident_id=inc_id,
            record_type=KnowledgeRecordType.PROPOSAL,
            timestamp_utc=now_iso,
            payload=payload,
        )
        self._records.append(rec)
        self._index_record(rec)
        self._persist_record(rec)
        return rec

    def get_action_statistics(
        self,
        action_type: Optional[RecoveryActionType] = None,
        target_service: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Compute recovery success statistics strictly from verified outcomes.

        Key Phase 17 Invariant:
        Success statistics are computed exclusively from verified outcomes (`status == SUCCESS`).
        Failures and timeouts are retained without erasure, ensuring total_attempts reflects
        all executed actions without survivorship bias.
        """
        total_actions = 0
        verified_successes = 0
        failures = 0
        timeouts = 0
        durations: List[float] = []

        target_act_type = action_type.value if action_type else None

        for action_data in self._actions.values():
            if target_act_type and action_data.get("action_type") != target_act_type:
                continue
            if target_service and action_data.get("target_resource") != target_service:
                continue

            total_actions += 1
            verif = action_data.get("verification")
            if verif:
                v_status = verif.get("status")
                dur = verif.get("recovery_duration_seconds", 0.0)
                if dur > 0.0:
                    durations.append(dur)

                if v_status == VerificationStatus.SUCCESS.value:
                    verified_successes += 1
                elif v_status == VerificationStatus.TIMED_OUT.value:
                    timeouts += 1
                else:
                    failures += 1
            else:
                # Action executed but no verification or verification failed early
                act_status = action_data.get("status")
                if act_status == "TIMED_OUT":
                    timeouts += 1
                else:
                    failures += 1

        success_rate = (verified_successes / total_actions) if total_actions > 0 else 0.0
        avg_recovery_sec = (sum(durations) / len(durations)) if durations else 0.0

        return {
            "action_type": target_act_type or "ALL",
            "target_service": target_service or "ALL",
            "total_attempts": total_actions,
            "verified_successes": verified_successes,
            "failures": failures,
            "timeouts": timeouts,
            "success_rate": round(success_rate, 4),
            "average_recovery_duration_seconds": round(avg_recovery_sec, 2),
            "learning_invariants": {
                "verified_only_attribution": True,
                "failures_retained_without_erasure": True,
            },
        }

    def get_dashboard_history(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Return structured incident history for operator dashboards."""
        self._sync_from_storage()
        effective_limit = int(getattr(limit, "default", limit)) if limit is not None else 50
        history: List[Dict[str, Any]] = []
        for inc_id, inc_info in sorted(
            self._incidents.items(),
            key=lambda x: x[1].get("created_at_utc", ""),
            reverse=True,
        )[:effective_limit]:
            actions_summary = []
            for act in inc_info.get("actions", []):
                verif = act.get("verification", {})
                actions_summary.append({
                    "action_id": act.get("action_id"),
                    "action_type": act.get("action_type"),
                    "target": act.get("target_resource"),
                    "status": act.get("status"),
                    "verification_status": verif.get("status", "UNVERIFIED"),
                    "recovery_duration_seconds": verif.get("recovery_duration_seconds"),
                })

            history.append({
                "incident_id": inc_id,
                "created_at_utc": inc_info.get("created_at_utc"),
                "total_records": len(inc_info.get("records", [])),
                "actions": actions_summary,
            })
        return history

    def get_incident(self, incident_id: str) -> Optional[Dict[str, Any]]:
        """Return full incident record including observations, diagnosis, actions, and verifications."""
        self._sync_from_storage()
        inc = self._incidents.get(incident_id)
        if not inc:
            return None
        return {
            "incident_id": inc["incident_id"],
            "created_at_utc": inc.get("created_at_utc"),
            "records": [r.to_dict() for r in inc.get("records", [])],
            "actions": list(inc.get("actions", [])),
            "verifications": list(inc.get("verifications", [])),
        }

    def list_incidents(
        self,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Return paginated list of incidents."""
        self._sync_from_storage()
        effective_limit = int(getattr(limit, "default", limit)) if limit is not None else 50
        effective_offset = int(getattr(offset, "default", offset)) if offset is not None else 0
        all_incidents = list(self._incidents.values())
        all_incidents.sort(key=lambda x: x.get("created_at_utc", ""), reverse=True)
        results = []
        for inc in all_incidents[effective_offset : effective_offset + effective_limit]:
            results.append({
                "incident_id": inc["incident_id"],
                "created_at_utc": inc.get("created_at_utc"),
                "total_records": len(inc.get("records", [])),
                "total_actions": len(inc.get("actions", [])),
                "total_verifications": len(inc.get("verifications", [])),
            })
        return results

    def get_action(self, action_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve action details by action_id."""
        self._sync_from_storage()
        return self._actions.get(action_id)

    def get_proposal(self, proposal_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve proposal details by proposal_id."""
        self._sync_from_storage()
        return self._proposals.get(proposal_id)

    def export_experiment_report(self, format: str = "json") -> str:
        """Export a comprehensive research/operator experiment report."""
        stats = self.get_action_statistics()
        history = self.get_dashboard_history(limit=100)

        report_data = {
            "title": "AutoHeal AI — Incident Knowledge Base & Recovery Experiment Report",
            "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "summary_statistics": stats,
            "incident_count": len(self._incidents),
            "total_records": len(self._records),
            "incidents": history,
        }

        if format.lower() == "json":
            return json.dumps(report_data, indent=2)

        # Markdown format
        lines = [
            f"# {report_data['title']}",
            f"**Generated:** {report_data['generated_at_utc']}  ",
            f"**Total Incidents:** {report_data['incident_count']} | **Total Records:** {report_data['total_records']}  ",
            "",
            "## 1. Global Recovery Statistics",
            f"- **Total Action Attempts:** {stats['total_attempts']}",
            f"- **Verified Successes:** {stats['verified_successes']}",
            f"- **Failures (Retained):** {stats['failures']}",
            f"- **Timeouts (Retained):** {stats['timeouts']}",
            f"- **Verified Success Rate:** {stats['success_rate'] * 100:.1f}%",
            f"- **Avg Recovery Duration:** {stats['average_recovery_duration_seconds']}s",
            "",
            "## 2. Incident Remediation History",
            "| Incident ID | Created At | Actions | Target | Action Status | Verification Status | Duration |",
            "|:---|:---|:---|:---|:---|:---|:---:|",
        ]
        for inc in history:
            for act in inc.get("actions", []):
                dur = f"{act['recovery_duration_seconds']}s" if act.get("recovery_duration_seconds") else "N/A"
                lines.append(
                    f"| `{inc['incident_id'][:12]}` | {inc['created_at_utc'][:19]} | `{act['action_type']}` | "
                    f"`{act['target']}` | {act['status']} | **{act['verification_status']}** | {dur} |"
                )
        return "\n".join(lines)
