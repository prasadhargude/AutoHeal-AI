"""Recovery Controller Typed Contracts, States, and Data Structures.

Maintains explicit incident lifecycles, recovery action proposals, allowlisted targets,
and typed result contracts for AutoHeal AI (Phase 6.1).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Set


class IncidentLifecycleState(str, Enum):
    """Explicit lifecycle states of an AutoHeal incident."""
    DETECTED = "DETECTED"
    DIAGNOSED = "DIAGNOSED"
    ROOT_CAUSE_RANKED = "ROOT_CAUSE_RANKED"
    POLICY_EVALUATION = "POLICY_EVALUATION"
    ACTION_PROPOSED = "ACTION_PROPOSED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"  # Phase C: HITL authorization gate
    DRY_RUN = "DRY_RUN"
    VERIFICATION = "VERIFICATION"
    RESOLVED = "RESOLVED"
    ESCALATED = "ESCALATED"


class ApprovalStatus(str, Enum):
    """Explicit states of human-in-the-loop authorization."""
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    REVOKED = "REVOKED"
    EXPIRED = "EXPIRED"
    TIMEOUT = "TIMEOUT"
    AUTO_APPROVED_DRY_RUN = "AUTO_APPROVED_DRY_RUN"
    BLOCKED = "BLOCKED"


class RecoveryActionType(str, Enum):
    """Allowlisted recovery action types."""
    RESTART_CONTAINER = "RESTART_CONTAINER"
    RELOAD_CONFIGURATION = "RELOAD_CONFIGURATION"
    FLUSH_CONNECTION_POOL = "FLUSH_CONNECTION_POOL"
    CIRCUIT_BREAKER_ISOLATION = "CIRCUIT_BREAKER_ISOLATION"
    NOOP_MONITOR = "NOOP_MONITOR"
    RESTART_DEPLOYMENT = "RESTART_DEPLOYMENT"
    ROLLBACK_DEPLOYMENT = "ROLLBACK_DEPLOYMENT"
    SCALE_DEPLOYMENT = "SCALE_DEPLOYMENT"


class RecoveryActionStatus(str, Enum):
    """Explicit states of a recovery proposal/action."""
    PROPOSED = "PROPOSED"
    BLOCKED = "BLOCKED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPROVAL_GRANTED = "APPROVAL_GRANTED"
    APPROVAL_REJECTED = "APPROVAL_REJECTED"
    DRY_RUN_COMPLETED = "DRY_RUN_COMPLETED"
    AWAITING_LIVE_VERIFICATION = "AWAITING_LIVE_VERIFICATION"
    SIMULATED_VERIFICATION = "SIMULATED_VERIFICATION"
    VERIFIED = "VERIFIED"
    FAILED = "FAILED"
    ESCALATED = "ESCALATED"


class IllegalLifecycleTransitionError(Exception):
    """Raised when an illegal incident lifecycle transition is attempted."""
    pass


class IncidentStateMachine:
    """Deterministic finite state machine enforcing valid incident lifecycle progression."""

    ALLOWED_TRANSITIONS: Dict[IncidentLifecycleState, Set[IncidentLifecycleState]] = {
        IncidentLifecycleState.DETECTED: {
            IncidentLifecycleState.DIAGNOSED,
            IncidentLifecycleState.RESOLVED,
            IncidentLifecycleState.ESCALATED,
        },
        IncidentLifecycleState.DIAGNOSED: {
            IncidentLifecycleState.ROOT_CAUSE_RANKED,
            IncidentLifecycleState.RESOLVED,
            IncidentLifecycleState.ESCALATED,
        },
        IncidentLifecycleState.ROOT_CAUSE_RANKED: {
            IncidentLifecycleState.POLICY_EVALUATION,
            IncidentLifecycleState.ESCALATED,
        },
        IncidentLifecycleState.POLICY_EVALUATION: {
            IncidentLifecycleState.ACTION_PROPOSED,
            IncidentLifecycleState.RESOLVED,
            IncidentLifecycleState.ESCALATED,
        },
        IncidentLifecycleState.ACTION_PROPOSED: {
            IncidentLifecycleState.AWAITING_APPROVAL,
            IncidentLifecycleState.DRY_RUN,
            IncidentLifecycleState.ESCALATED,
        },
        IncidentLifecycleState.AWAITING_APPROVAL: {
            IncidentLifecycleState.DRY_RUN,
            IncidentLifecycleState.ESCALATED,
        },
        IncidentLifecycleState.DRY_RUN: {
            IncidentLifecycleState.VERIFICATION,
            IncidentLifecycleState.ESCALATED,
        },
        IncidentLifecycleState.VERIFICATION: {
            IncidentLifecycleState.RESOLVED,
            IncidentLifecycleState.ESCALATED,
        },
        # Terminal states
        IncidentLifecycleState.RESOLVED: set(),
        IncidentLifecycleState.ESCALATED: set(),
    }

    def __init__(self, incident_id: str, initial_state: IncidentLifecycleState = IncidentLifecycleState.DETECTED) -> None:
        self.incident_id = incident_id
        self._current_state = initial_state
        self._state_history: List[Tuple[IncidentLifecycleState, str, str]] = [
            (initial_state, datetime.datetime.now(datetime.timezone.utc).isoformat(), "Initial state")
        ]

    @property
    def current_state(self) -> IncidentLifecycleState:
        return self._current_state

    @property
    def history(self) -> List[Tuple[IncidentLifecycleState, str, str]]:
        return list(self._state_history)

    def transition_to(self, new_state: IncidentLifecycleState, reason: str = "") -> None:
        """Transition to a new lifecycle state or raise IllegalLifecycleTransitionError."""
        if new_state not in self.ALLOWED_TRANSITIONS.get(self._current_state, set()):
            raise IllegalLifecycleTransitionError(
                f"Illegal incident transition for '{self.incident_id}': "
                f"cannot transition from {self._current_state.value} to {new_state.value}. Reason: '{reason}'"
            )
        self._current_state = new_state
        now_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        self._state_history.append((new_state, now_utc, reason))


@dataclass
class RecoveryProposal:
    """Typed, validated recovery proposal recording full diagnostic provenance."""

    proposal_id: str
    incident_id: str
    timestamp_utc: str
    affected_service: str
    candidate_services: List[str]

    # Model inference provenance
    anomaly_score: float
    detector_version: str
    predicted_fault: str
    fault_confidence: float
    classifier_version: str
    root_cause_service: str
    root_cause_scores: Dict[str, float]
    ranker_version: str

    # Observability & Evidence
    evidence_used: List[str]
    telemetry_gaps: List[str]

    # Action specification
    proposed_action: RecoveryActionType
    target_service: str

    # Policy outcome & risk
    policy_outcome: str  # "APPROVED", "BLOCKED", "ESCALATED"
    policy_risk_reason: str
    approval_state: str  # "AUTO_APPROVED_DRY_RUN", "BLOCKED", "MANUAL_APPROVAL_REQUIRED"
    action_status: RecoveryActionStatus

    # Dry-run, verification & attribution semantics
    infrastructure_mutated: bool = False
    dry_run_result: Optional[Dict[str, Any]] = None
    verification_evidence_source: str = "NONE"  # "SIMULATED_FIXTURE", "GENUINE_LIVE_OBSERVATION", "NONE"
    recovery_attribution: str = "NONE"  # "SIMULATED_UNATTRIBUTED", "INDEPENDENT_EXTERNAL_RECOVERY", "AUTHENTIC_REMEDIATION", "NONE"
    verification_conditions: List[str] = field(default_factory=list)
    escalation_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert proposal to serializable dictionary."""
        return {
            "proposal_id": self.proposal_id,
            "incident_id": self.incident_id,
            "timestamp_utc": self.timestamp_utc,
            "affected_service": self.affected_service,
            "candidate_services": self.candidate_services,
            "provenance": {
                "anomaly_detector": {
                    "version": self.detector_version,
                    "score": round(self.anomaly_score, 4),
                },
                "fault_classifier": {
                    "version": self.classifier_version,
                    "predicted_fault": self.predicted_fault,
                    "confidence": round(self.fault_confidence, 4),
                },
                "root_cause_ranker": {
                    "version": self.ranker_version,
                    "top1_candidate": self.root_cause_service,
                    "scores": {k: round(v, 4) for k, v in self.root_cause_scores.items()},
                },
            },
            "evidence": {
                "signals_used": self.evidence_used,
                "telemetry_gaps": self.telemetry_gaps,
            },
            "action": {
                "type": self.proposed_action.value,
                "target": self.target_service,
                "status": self.action_status.value,
                "infrastructure_mutated": self.infrastructure_mutated,
            },
            "policy": {
                "outcome": self.policy_outcome,
                "risk_reason": self.policy_risk_reason,
                "approval_state": self.approval_state,
            },
            "dry_run": self.dry_run_result,
            "verification": {
                "evidence_source": self.verification_evidence_source,
                "recovery_attribution": self.recovery_attribution,
                "conditions": self.verification_conditions,
            },
            "escalation_reason": self.escalation_reason,
        }


class VerificationStatus(str, Enum):
    """Explicit status of post-recovery verification assessment (Phase 17)."""
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    SUCCESS = "SUCCESS"
    PARTIAL_SUCCESS = "PARTIAL_SUCCESS"
    FAILURE = "FAILURE"
    TIMED_OUT = "TIMED_OUT"
    ESCALATED = "ESCALATED"


@dataclass
class ActionRequest:
    """Typed recovery action request contract (Phase 17).
    
    Adheres strictly to the Phase 17 specification:
    incidentId, actionId, actionType, targetResource, parameters,
    policyVersion, and idempotencyKey.
    Rejects unknown fields and unapproved targets.
    """
    incident_id: str
    action_id: str
    action_type: RecoveryActionType
    target_resource: str
    parameters: Dict[str, Any] = field(default_factory=dict)
    policy_version: str = "v1.0.0"
    idempotency_key: str = ""
    created_at_utc: str = field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )

    def validate(self, allowlist: Optional[Set[str]] = None) -> None:
        """Validate request structure, allowable targets, and parameter safety."""
        if not self.incident_id or not isinstance(self.incident_id, str):
            raise ValueError("ActionRequest requires a non-empty string incident_id")
        if not self.action_id or not isinstance(self.action_id, str):
            raise ValueError("ActionRequest requires a non-empty string action_id")
        if not isinstance(self.action_type, RecoveryActionType):
            raise ValueError(f"ActionRequest action_type must be a valid RecoveryActionType, got: {self.action_type}")
        if not self.target_resource or not isinstance(self.target_resource, str):
            raise ValueError("ActionRequest requires a non-empty string target_resource")
        if not self.idempotency_key or not isinstance(self.idempotency_key, str):
            raise ValueError("ActionRequest requires a non-empty string idempotency_key")
        
        # Target allowlist validation if supplied
        if allowlist is not None and self.target_resource not in allowlist:
            raise ValueError(
                f"ActionRequest target_resource '{self.target_resource}' is not in allowlist: {sorted(allowlist)}"
            )

        # Parameter sanitization: forbid dangerous shell metacharacters in parameter values
        forbidden_chars = [";", "&", "|", "`", "$", "(", ")", "\n", "\r", ">", "<"]
        for k, v in self.parameters.items():
            if isinstance(v, str) and any(c in v for c in forbidden_chars):
                raise ValueError(f"Security violation: parameter '{k}' contains prohibited character: {v}")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "incident_id": self.incident_id,
            "action_id": self.action_id,
            "action_type": self.action_type.value,
            "target_resource": self.target_resource,
            "parameters": self.parameters,
            "policy_version": self.policy_version,
            "idempotency_key": self.idempotency_key,
            "created_at_utc": self.created_at_utc,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> ActionRequest:
        expected_keys = {
            "incident_id", "action_id", "action_type", "target_resource",
            "parameters", "policy_version", "idempotency_key", "created_at_utc"
        }
        unknown_keys = set(data.keys()) - expected_keys
        if unknown_keys:
            raise ValueError(f"ActionRequest rejected: unknown fields present: {sorted(unknown_keys)}")
        
        action_type = data["action_type"]
        if isinstance(action_type, str):
            action_type = RecoveryActionType(action_type)

        req = cls(
            incident_id=data["incident_id"],
            action_id=data["action_id"],
            action_type=action_type,
            target_resource=data["target_resource"],
            parameters=data.get("parameters", {}),
            policy_version=data.get("policy_version", "v1.0.0"),
            idempotency_key=data.get("idempotency_key", ""),
            created_at_utc=data.get("created_at_utc") or datetime.datetime.now(datetime.timezone.utc).isoformat(),
        )
        return req


@dataclass
class ActionResult:
    """Outcome and execution telemetry of an executed recovery action (Phase 17)."""
    action_id: str
    incident_id: str
    action_type: RecoveryActionType
    target_resource: str
    status: str  # "SUCCESS", "FAILED", "TIMED_OUT", "DRY_RUN_COMPLETED", "REJECTED"
    action_started_at_utc: str
    action_finished_at_utc: str
    duration_ms: float = 0.0
    pre_action_state: Dict[str, Any] = field(default_factory=dict)
    post_action_state: Dict[str, Any] = field(default_factory=dict)
    command_exit_code: Optional[int] = None
    output_message: str = ""
    error_message: Optional[str] = None
    infrastructure_mutated: bool = False
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action_id": self.action_id,
            "incident_id": self.incident_id,
            "action_type": self.action_type.value,
            "target_resource": self.target_resource,
            "status": self.status,
            "action_started_at_utc": self.action_started_at_utc,
            "action_finished_at_utc": self.action_finished_at_utc,
            "duration_ms": round(self.duration_ms, 2),
            "pre_action_state": self.pre_action_state,
            "post_action_state": self.post_action_state,
            "command_exit_code": self.command_exit_code,
            "output_message": self.output_message,
            "error_message": self.error_message,
            "infrastructure_mutated": self.infrastructure_mutated,
            "details": self.details,
        }


@dataclass
class VerificationOutcome:
    """Multi-sample sustained verification evaluation result (Phase 17)."""
    verification_id: str
    action_id: str
    incident_id: str
    status: VerificationStatus
    verified_at_utc: str
    recovery_duration_seconds: float = 0.0
    consecutive_healthy_samples: int = 0
    required_consecutive_samples: int = 3
    total_samples_evaluated: int = 0
    is_verified: bool = False
    measured_evidence: Dict[str, Any] = field(default_factory=dict)
    sample_history: List[Dict[str, Any]] = field(default_factory=list)
    failure_reasons: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "verification_id": self.verification_id,
            "action_id": self.action_id,
            "incident_id": self.incident_id,
            "status": self.status.value,
            "verified_at_utc": self.verified_at_utc,
            "recovery_duration_seconds": round(self.recovery_duration_seconds, 2),
            "consecutive_healthy_samples": self.consecutive_healthy_samples,
            "required_consecutive_samples": self.required_consecutive_samples,
            "total_samples_evaluated": self.total_samples_evaluated,
            "is_verified": self.is_verified,
            "measured_evidence": self.measured_evidence,
            "sample_history": self.sample_history,
            "failure_reasons": self.failure_reasons,
        }

