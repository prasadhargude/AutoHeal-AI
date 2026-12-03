"""Action-Specific Rollback and Blast-Radius Evaluation Engine (Phase C).

Implements deterministic compensation and rollback procedures for allowlisted
recovery actions, evaluates post-action blast-radius degradation, and enforces
that irreversible operations (e.g. RESTART_CONTAINER) are explicitly flagged as
INFEASIBLE and escalated to human operators rather than claiming false reversibility.

Safety Invariants:
- Live actuation remains prohibited in this phase (dry_run=True strictly enforced).
- Rollbacks are simulated; no Docker, Kubernetes, or database commands are executed.
- Blast-radius divide-by-zero edge cases (when baseline 5xx rate = 0.0) are safely guarded.
- All rollback attempts and outcomes are recorded in the hash-chained audit ledger.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime
import logging
from typing import Any, Dict, List, Optional
import uuid

from recovery_controller.contracts import RecoveryActionType
from recovery_controller.snapshot import PreActionSnapshot, validate_snapshot

logger = logging.getLogger(__name__)

DEFAULT_QUARANTINE_SECONDS: float = 600.0  # Blueprint §5.2: 600s service quarantine


# ---------------------------------------------------------------------------
# Per-Action Rollback Feasibility Matrix
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ActionRollbackSpec:
    """Specification of rollback feasibility and procedure for a recovery action."""

    action_type: RecoveryActionType
    is_reversible: bool
    inverse_operation_exists: bool
    required_snapshot_fields: List[str]
    procedure_name: str
    procedure_description: str
    compensation_strategy: str
    verification_criteria: str
    failure_escalation_path: str


ROLLBACK_FEASIBILITY_MATRIX: Dict[RecoveryActionType, ActionRollbackSpec] = {
    RecoveryActionType.RESTART_CONTAINER: ActionRollbackSpec(
        action_type=RecoveryActionType.RESTART_CONTAINER,
        is_reversible=False,
        inverse_operation_exists=False,
        required_snapshot_fields=["container_id", "image_digest", "status"],
        procedure_name="CONTAINER_RESTART_ROLLBACK_INFEASIBLE",
        procedure_description=(
            "Restart is a destructive, forward-only lifecycle mutation. "
            "Re-restarting a failed container does NOT restore previous in-flight memory "
            "or socket state; doing so risks crash-loop thrashing."
        ),
        compensation_strategy="MARK_INFEASIBLE_AND_ESCALATE_TO_OPERATOR",
        verification_criteria="N/A (Irreversible action)",
        failure_escalation_path="IMMEDIATE_P1_OPERATOR_PAGING",
    ),
    RecoveryActionType.FLUSH_CONNECTION_POOL: ActionRollbackSpec(
        action_type=RecoveryActionType.FLUSH_CONNECTION_POOL,
        is_reversible=True,
        inverse_operation_exists=True,
        required_snapshot_fields=["pool_name", "maximum_pool_size", "minimum_idle"],
        procedure_name="RESTORE_CONNECTION_POOL_CONFIG",
        procedure_description=(
            "Connection pools reconnect dynamically upon traffic demand. "
            "Rollback restores pre-action pool sizing and timeouts if altered."
        ),
        compensation_strategy="REAPPLY_PRE_ACTION_POOL_SETTINGS",
        verification_criteria="Active and idle connections match pre-action configuration boundaries.",
        failure_escalation_path="ESCALATE_TO_DATABASE_ADMIN",
    ),
    RecoveryActionType.CIRCUIT_BREAKER_ISOLATION: ActionRollbackSpec(
        action_type=RecoveryActionType.CIRCUIT_BREAKER_ISOLATION,
        is_reversible=True,
        inverse_operation_exists=True,
        required_snapshot_fields=["circuit_name", "state"],
        procedure_name="RESET_CIRCUIT_BREAKER_TO_CLOSED",
        procedure_description=(
            "Reverts the circuit breaker state from OPEN / ISOLATED back to "
            "its pre-action state (typically CLOSED or HALF_OPEN)."
        ),
        compensation_strategy="SEND_CIRCUIT_RESET_COMMAND",
        verification_criteria="Gateway admin API reports circuit state equals snapshot state.",
        failure_escalation_path="ESCALATE_TO_GATEWAY_TEAM",
    ),
    RecoveryActionType.RELOAD_CONFIGURATION: ActionRollbackSpec(
        action_type=RecoveryActionType.RELOAD_CONFIGURATION,
        is_reversible=True,
        inverse_operation_exists=True,
        required_snapshot_fields=["config_file", "content_hash", "raw_content"],
        procedure_name="RESTORE_CONFIG_FILE_AND_RELOAD",
        procedure_description=(
            "Restores the exact previous configuration content from the snapshot "
            "and triggers a configuration re-read signal (SIGHUP or endpoint)."
        ),
        compensation_strategy="OVERWRITE_CONFIG_FILE_AND_SIGHUP",
        verification_criteria="Configuration content hash matches snapshot checksum.",
        failure_escalation_path="ESCALATE_TO_SERVICE_OWNER",
    ),
    RecoveryActionType.NOOP_MONITOR: ActionRollbackSpec(
        action_type=RecoveryActionType.NOOP_MONITOR,
        is_reversible=True,
        inverse_operation_exists=True,
        required_snapshot_fields=["baseline_http_5xx_rate"],
        procedure_name="NOOP_COMPENSATION",
        procedure_description="No infrastructure mutation occurred; rollback is a no-op.",
        compensation_strategy="NONE_REQUIRED",
        verification_criteria="Telemetry remains steady.",
        failure_escalation_path="NONE",
    ),
}


# ---------------------------------------------------------------------------
# Blast Radius Calculation
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BlastRadiusEvaluation:
    """Outcome of post-action blast-radius health evaluation."""

    target_service: str
    baseline_error_rate: float
    current_error_rate: float
    absolute_increase: float
    relative_increase: float
    exceeded: bool
    reason: str


def evaluate_blast_radius(
    target_service: str,
    baseline_error_rate: float,
    current_error_rate: float,
    abs_threshold: float = 0.05,
    rel_threshold: float = 0.50,
) -> BlastRadiusEvaluation:
    """Evaluate whether post-action metrics exceed acceptable blast-radius degradation.

    Divide-by-zero protection:
    If baseline_error_rate is 0.0, any error represents an infinite relative increase.
    In that case, the evaluation triggers if current_error_rate > abs_threshold (5%).
    Otherwise, both absolute_increase > abs_threshold AND relative_increase > rel_threshold
    must hold simultaneously before triggering rollback.
    """
    abs_increase = max(0.0, current_error_rate - baseline_error_rate)

    if baseline_error_rate <= 0.0:
        rel_increase = float("inf") if current_error_rate > 0.0 else 0.0
        exceeded = current_error_rate > abs_threshold
        reason = (
            f"Zero-baseline blast-radius check: current error rate {current_error_rate:.4f} > "
            f"threshold {abs_threshold:.4f}."
            if exceeded
            else "Zero-baseline error rate within acceptable floor."
        )
    else:
        rel_increase = abs_increase / baseline_error_rate
        exceeded = (abs_increase > abs_threshold) and (rel_increase > rel_threshold)
        reason = (
            f"Blast radius exceeded: absolute increase {abs_increase:.4f} > {abs_threshold:.4f} "
            f"AND relative increase {rel_increase:.2%} > {rel_threshold:.2%}."
            if exceeded
            else "Blast radius within acceptable limits."
        )

    return BlastRadiusEvaluation(
        target_service=target_service,
        baseline_error_rate=baseline_error_rate,
        current_error_rate=current_error_rate,
        absolute_increase=round(abs_increase, 4),
        relative_increase=round(rel_increase, 4) if rel_increase != float("inf") else 999999.0,
        exceeded=exceeded,
        reason=reason,
    )


# ---------------------------------------------------------------------------
# Rollback Execution Result
# ---------------------------------------------------------------------------

@dataclass
class RollbackExecutionResult:
    """Structured outcome of a rollback attempt."""

    rollback_id: str
    incident_id: str
    action_type: RecoveryActionType
    target_service: str
    status: str  # "ROLLED_BACK", "ROLLBACK_INFEASIBLE_ESCALATED", "ROLLBACK_FAILED"
    is_reversible: bool
    quarantine_applied_seconds: float
    executed_at_utc: str
    details: Dict[str, Any]
    audit_note: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rollback_id": self.rollback_id,
            "incident_id": self.incident_id,
            "action_type": self.action_type.value,
            "target_service": self.target_service,
            "status": self.status,
            "is_reversible": self.is_reversible,
            "quarantine_applied_seconds": self.quarantine_applied_seconds,
            "executed_at_utc": self.executed_at_utc,
            "details": self.details,
            "audit_note": self.audit_note,
        }


# ---------------------------------------------------------------------------
# Rollback Coordinator
# ---------------------------------------------------------------------------

class RollbackCoordinator:
    """Coordinates rollback evaluation and simulated rollback execution."""

    def __init__(self, quarantine_duration_seconds: float = DEFAULT_QUARANTINE_SECONDS) -> None:
        self.quarantine_duration = quarantine_duration_seconds
        self._quarantined_services: Dict[str, datetime.datetime] = {}

    def _now(self) -> datetime.datetime:
        return datetime.datetime.now(datetime.timezone.utc)

    def is_service_quarantined(self, target_service: str, now: Optional[datetime.datetime] = None) -> bool:
        """Check whether a service is currently under rollback quarantine."""
        if now is None:
            now = self._now()
        quarantine_until = self._quarantined_services.get(target_service)
        if quarantine_until is None:
            return False
        if now >= quarantine_until:
            del self._quarantined_services[target_service]
            return False
        return True

    def execute_rollback(
        self,
        snapshot: PreActionSnapshot,
        reason: str,
        audit_logger: Optional[Any] = None,
        now: Optional[datetime.datetime] = None,
    ) -> RollbackExecutionResult:
        """Evaluate rollback feasibility and execute simulated compensation.

        If action is irreversible (e.g. RESTART_CONTAINER), marks as
        ROLLBACK_INFEASIBLE_ESCALATED and applies service quarantine.
        Never executes real infrastructure mutations.
        """
        if now is None:
            now = self._now()

        # Validate snapshot integrity first (fail closed)
        validate_snapshot(snapshot, snapshot.action_type, snapshot.target_service, now=now)

        spec = ROLLBACK_FEASIBILITY_MATRIX.get(snapshot.action_type)
        if spec is None:
            raise RuntimeError(f"No rollback specification registered for action {snapshot.action_type.value}.")

        rollback_id = f"rb-{uuid.uuid4()}"
        executed_at_utc = now.isoformat()

        # Apply service quarantine
        self._quarantined_services[snapshot.target_service] = now + datetime.timedelta(
            seconds=self.quarantine_duration
        )

        if not spec.is_reversible:
            # Action cannot be rolled back
            result = RollbackExecutionResult(
                rollback_id=rollback_id,
                incident_id=snapshot.incident_id,
                action_type=snapshot.action_type,
                target_service=snapshot.target_service,
                status="ROLLBACK_INFEASIBLE_ESCALATED",
                is_reversible=False,
                quarantine_applied_seconds=self.quarantine_duration,
                executed_at_utc=executed_at_utc,
                details={
                    "reason": reason,
                    "spec": {
                        "procedure": spec.procedure_name,
                        "description": spec.procedure_description,
                        "compensation_strategy": spec.compensation_strategy,
                        "escalation_path": spec.failure_escalation_path,
                    },
                    "snapshot_id": snapshot.snapshot_id,
                },
                audit_note=(
                    f"Rollback infeasible for irreversible action '{snapshot.action_type.value}'. "
                    f"Applied {self.quarantine_duration}s quarantine; escalated to human operator."
                ),
            )
            event_type = "ROLLBACK_INFEASIBLE_ESCALATED"
        else:
            # Simulated reversible rollback
            result = RollbackExecutionResult(
                rollback_id=rollback_id,
                incident_id=snapshot.incident_id,
                action_type=snapshot.action_type,
                target_service=snapshot.target_service,
                status="ROLLED_BACK",
                is_reversible=True,
                quarantine_applied_seconds=self.quarantine_duration,
                executed_at_utc=executed_at_utc,
                details={
                    "reason": reason,
                    "procedure": spec.procedure_name,
                    "restored_state": snapshot.state_data,
                    "snapshot_id": snapshot.snapshot_id,
                    "simulated_guarantee": "No real infrastructure commands executed (dry-run mode).",
                },
                audit_note=f"Simulated compensation executed for action '{snapshot.action_type.value}'.",
            )
            event_type = "ROLLBACK_EXECUTED"

        # Record in audit ledger if provided
        if audit_logger is not None:
            try:
                audit_logger.log_event(
                    event_type=event_type,
                    incident_id=snapshot.incident_id,
                    lifecycle_state="ESCALATED" if not spec.is_reversible else "VERIFYING",
                    details=result.to_dict(),
                    performed_by="RECOVERY_CONTROLLER_ROLLBACK_ENGINE",
                )
            except Exception as exc:
                logger.error("Failed to record rollback in audit ledger: %s", exc)

        return result
