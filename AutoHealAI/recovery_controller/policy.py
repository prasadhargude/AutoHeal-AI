"""Deterministic Recovery Policy and Risk Evaluation Engine.

Evaluates multi-model diagnostic evidence against safety policies,
enforces cooldowns, retry budgets, observability boundaries, and selects
allowlisted recovery actions.

Taxonomy note (Phase A remediation):
    SUPPORTED_FAULT_CLASSES contains the exact labels produced by the Phase 5.2
    RandomForestClassifier (autoheal-classifier-task_b-v1.0.0).  Any label
    outside this set is rejected at Gate 0 — the policy fails closed.  The
    class ``TRAFFIC_OVERLOAD`` is NOT in this set because no trained model
    supports it; it must not appear in the action-eligibility matrix.

Confidence threshold note (Phase A):
    The Phase 6.3 blueprint specifies per-fault thresholds (0.70 for
    SERVICE_CRASH, 0.75 for DATABASE_UNAVAILABLE).  The current implementation
    uses a single global floor of 0.65 (unchanged from Phase 6.1, preserved for
    behavioral backwards-compatibility).  Raising to per-fault thresholds is
    tracked as a Phase B remediation item.

Cooldown and budget note (Phase B):
    Gate 6  — Per-target cooldown (Tier 1): 300 s.
    Gate 6b — Global cluster cooldown (Tier 2): 120 s after any qualifying action.
    Gate 6c — Hourly rolling mutation budget (Tier 4): max 3 live mutations / 60 min
              (dry-run proposals never count against this budget).
    Gate 6d — Exclusive concurrency lock (Tier 5): at most one active recovery.
    All implemented via recovery_controller.budget.RecoveryBudgetGuard.
"""

from __future__ import annotations

from dataclasses import dataclass
import datetime
from typing import Any, Dict, List, Optional, Tuple
import uuid

from recovery_controller.budget import (
    RecoveryBudgetGuard,
    CooldownActiveError,
    BudgetExhaustedError,
    LockAcquisitionError,
)
from recovery_controller.contracts import (
    RecoveryActionType,
    RecoveryActionStatus,
    RecoveryProposal,
)
from recovery_controller.intake import IncidentContext
from recovery_controller.orchestrator import IncidentInferenceSummary
from recovery_controller.registry import ActionRegistry, RegistrySecurityViolation


@dataclass
class PolicyEvaluationResult:
    """Outcome of recovery policy and risk evaluation."""

    is_approved: bool
    outcome: str  # "APPROVED", "BLOCKED", "ESCALATED"
    risk_reason: str
    proposed_action: Optional[RecoveryActionType]
    target_service: Optional[str]
    verification_conditions: List[str]
    escalation_reason: Optional[str] = None


# ---------------------------------------------------------------------------
# A1: Canonical set of fault classes supported by the Phase 5.2 production
# RandomForestClassifier (autoheal-classifier-task_b-v1.0.0).
# Any predicted_fault value outside this set is rejected at Gate 0.
# Do NOT add TRAFFIC_OVERLOAD — no trained model supports that label.
# ---------------------------------------------------------------------------
SUPPORTED_FAULT_CLASSES: frozenset[str] = frozenset({
    "DATABASE_UNAVAILABLE",
    "SERVICE_CRASH",
    "NORMAL",
})


class RecoveryPolicyEngine:
    """Deterministic policy engine that governs recovery action eligibility."""

    def __init__(
        self,
        min_classifier_confidence: float = 0.65,
        min_ranker_margin: float = 0.05,
        cooldown_seconds: float = 300.0,
        max_retry_budget: int = 2,
        budget_guard: Optional[RecoveryBudgetGuard] = None,
    ) -> None:
        self.min_confidence = min_classifier_confidence
        self.min_margin = min_ranker_margin
        self.cooldown_seconds = cooldown_seconds
        self.max_retries = max_retry_budget

        # Phase B: budget guard for Tier 2/4/5 controls
        self.budget_guard: RecoveryBudgetGuard = budget_guard or RecoveryBudgetGuard(
            per_target_cooldown_seconds=cooldown_seconds,
        )

        # Target-level last recovery timestamp: target -> datetime
        # NOTE: Still maintained for Gate 6 backward-compatibility and to support
        # policy engines that do not use a shared budget store.
        self._target_last_action_time: Dict[str, datetime.datetime] = {}

    def evaluate_incident(
        self,
        incident: IncidentContext,
        inference: IncidentInferenceSummary,
        system_window: Dict[str, Any],
    ) -> PolicyEvaluationResult:
        """Evaluate whether a recovery action should be proposed for an incident."""
        now_dt = datetime.datetime.now(datetime.timezone.utc)

        # 0. Gate 0 (A1 Taxonomy Guard): Reject any fault label not produced by
        #    the trained Phase 5.2 classifier.  This includes unknown labels and
        #    any future label (e.g. TRAFFIC_OVERLOAD) not yet supported by a
        #    trained model.  The policy fails closed: no approved action can
        #    result from an unrecognised diagnostic output.
        if inference.predicted_fault not in SUPPORTED_FAULT_CLASSES:
            return PolicyEvaluationResult(
                is_approved=False,
                outcome="BLOCKED",
                risk_reason=(
                    f"Fault label '{inference.predicted_fault}' is not in the set of labels "
                    f"supported by the trained Phase 5.2 classifier {sorted(SUPPORTED_FAULT_CLASSES)}. "
                    "No recovery action can be proposed for an unsupported or unknown fault class."
                ),
                proposed_action=None,
                target_service=None,
                verification_conditions=[],
            )

        # 1. Gate 1: Nominal Baseline or Non-Anomaly
        if not inference.is_anomaly:
            return PolicyEvaluationResult(
                is_approved=False,
                outcome="BLOCKED",
                risk_reason="Telemetry indicates system is within nominal baseline (is_anomaly == False).",
                proposed_action=None,
                target_service=None,
                verification_conditions=[],
            )

        if inference.predicted_fault == "NORMAL":
            return PolicyEvaluationResult(
                is_approved=False,
                outcome="BLOCKED",
                risk_reason="Fault classifier diagnosed nominal state (predicted_fault == 'NORMAL').",
                proposed_action=None,
                target_service=None,
                verification_conditions=[],
            )

        # 1b. Protected-Target Policy Guard (PostgreSQL & observability/control plane)
        # Executed before action approval, contradictions, confidence checks, cooldowns, or budgets;
        # cannot be bypassed by high confidence, dry-run mode, or recovery enablement.
        target_service = inference.top1_root_cause
        if target_service and ActionRegistry.is_protected(target_service):
            return PolicyEvaluationResult(
                is_approved=False,
                outcome="BLOCKED",
                risk_reason=(
                    f"Protected-target policy denial: Target '{target_service}' is permanently protected "
                    "database/observability infrastructure. Restart, rollback, scale, and other infrastructure "
                    "mutations against PostgreSQL are prohibited regardless of model confidence, dry-run mode, "
                    "or recovery enablement."
                ),
                proposed_action=None,
                target_service=target_service,
                verification_conditions=[],
            )

        # 2. Gate 2: Contradictory Model Diagnoses
        if inference.is_contradictory:
            reasons_str = "; ".join(inference.contradiction_reasons)
            return PolicyEvaluationResult(
                is_approved=False,
                outcome="ESCALATED",
                risk_reason=f"Model outputs are contradictory: {reasons_str}",
                proposed_action=None,
                target_service=None,
                verification_conditions=[],
                escalation_reason="Contradictory diagnostic outputs across detection, classification, and ranking.",
            )

        # 3. Gate 3: Low Confidence Outputs
        if inference.fault_confidence < self.min_confidence:
            return PolicyEvaluationResult(
                is_approved=False,
                outcome="BLOCKED",
                risk_reason=(
                    f"Fault classifier confidence ({inference.fault_confidence:.2f}) is below "
                    f"minimum policy threshold ({self.min_confidence:.2f})."
                ),
                proposed_action=None,
                target_service=None,
                verification_conditions=[],
            )

        # 4. Gate 4: Observability Limitations & Uninstrumented Services
        target_service = inference.top1_root_cause
        if target_service in ["dedicated-worker", "worker"]:
            return PolicyEvaluationResult(
                is_approved=False,
                outcome="BLOCKED",
                risk_reason=(
                    "Dedicated worker is an uninstrumented external component without direct telemetry. "
                    "Autonomous recovery is restricted."
                ),
                proposed_action=None,
                target_service=None,
                verification_conditions=[],
            )

        # For PostgreSQL: never equate missing process telemetry with failure.
        # Verify legitimate relational evidence (Web service error logs, Gateway 5xx rate, or PG error logs).
        if target_service == "postgres":
            web_err = float(system_window.get("web_error_log_count") or 0.0)
            pg_err = float(system_window.get("pg_error_log_count") or 0.0)
            gw_5xx = float(system_window.get("gw_http_5xx_rate") or 0.0)
            has_db_evidence = (web_err > 0.0 or pg_err > 0.0 or gw_5xx > 0.0)
            if not has_db_evidence:
                return PolicyEvaluationResult(
                    is_approved=False,
                    outcome="BLOCKED",
                    risk_reason=(
                        "PostgreSQL localized as candidate, but no relational evidence (web error logs, "
                        "pg error logs, or gateway 5xx spikes) is present. Refusing action on missingness alone."
                    ),
                    proposed_action=None,
                    target_service=None,
                    verification_conditions=[],
                )

        # 5. Gate 5: Retry Budget Exhaustion
        if incident.recovery_attempts >= self.max_retries:
            return PolicyEvaluationResult(
                is_approved=False,
                outcome="ESCALATED",
                risk_reason=(
                    f"Retry budget exhausted: Incident '{incident.incident_id}' has reached "
                    f"maximum permitted recovery attempts ({self.max_retries})."
                ),
                proposed_action=None,
                target_service=target_service,
                verification_conditions=[],
                escalation_reason=f"Recovery retry budget ({self.max_retries}) exhausted without resolution.",
            )

        # 6. Gate 6: Per-Target Cooldown Enforcement (Tier 1, 300 s)
        last_action_time = self._target_last_action_time.get(target_service)
        if last_action_time is not None:
            elapsed = (now_dt - last_action_time).total_seconds()
            if elapsed < self.cooldown_seconds:
                remaining = self.cooldown_seconds - elapsed
                return PolicyEvaluationResult(
                    is_approved=False,
                    outcome="BLOCKED",
                    risk_reason=(
                        f"Target service '{target_service}' is in per-target cooldown (Tier 1). "
                        f"Elapsed: {elapsed:.1f}s, Required: {self.cooldown_seconds:.1f}s ({remaining:.1f}s remaining)."
                    ),
                    proposed_action=None,
                    target_service=target_service,
                    verification_conditions=[],
                )

        # 6b. Gate 6b: Global Cluster Cooldown (Tier 2, 120 s)
        try:
            self.budget_guard.check_global_cooldown(now=now_dt)
        except CooldownActiveError as exc:
            return PolicyEvaluationResult(
                is_approved=False,
                outcome="BLOCKED",
                risk_reason=f"Global cluster cooldown active (Tier 2, 120s): {exc}",
                proposed_action=None,
                target_service=target_service,
                verification_conditions=[],
            )

        # 6c. Gate 6c: Hourly Mutation Budget (Tier 4, 3 / rolling 60 min)
        # Dry-run proposals do NOT consume the live mutation budget.
        # We perform a read-only budget check here; slot reservation happens
        # in record_action_executed() if this is a live mutation (Phase C+).
        try:
            self.budget_guard.check_mutation_budget(now=now_dt)
        except BudgetExhaustedError as exc:
            return PolicyEvaluationResult(
                is_approved=False,
                outcome="BLOCKED",
                risk_reason=f"Hourly mutation budget exhausted (Tier 4, max 3/hr): {exc}",
                proposed_action=None,
                target_service=target_service,
                verification_conditions=[],
            )


        # 7. Action Selection & Validation via ActionRegistry
        proposed_action: RecoveryActionType
        v_conditions: List[str] = []

        if inference.predicted_fault == "DATABASE_UNAVAILABLE":
            proposed_action = RecoveryActionType.RESTART_CONTAINER
            v_conditions = [
                f"verify_{target_service}_health_up",
                "verify_web_dependency_health_database_up",
                "verify_gateway_http_5xx_cleared",
            ]
        elif inference.predicted_fault == "SERVICE_CRASH":
            proposed_action = RecoveryActionType.RESTART_CONTAINER
            v_conditions = [
                f"verify_{target_service}_health_up",
                f"verify_{target_service}_process_availability_nominal",
                "verify_gateway_downstream_errors_cleared",
            ]
        else:
            proposed_action = RecoveryActionType.NOOP_MONITOR
            v_conditions = ["verify_cluster_telemetry_nominal"]

        # Validate against registry
        try:
            ActionRegistry.validate_action_target(proposed_action, target_service)
        except RegistrySecurityViolation as e:
            return PolicyEvaluationResult(
                is_approved=False,
                outcome="BLOCKED",
                risk_reason=f"Action validation failed: {e}",
                proposed_action=None,
                target_service=target_service,
                verification_conditions=[],
            )

        return PolicyEvaluationResult(
            is_approved=True,
            outcome="APPROVED",
            risk_reason="All policy constraints, observability boundaries, and cooldown budgets satisfied.",
            proposed_action=proposed_action,
            target_service=target_service,
            verification_conditions=v_conditions,
        )

    def record_action_executed(self, target_service: str, is_dry_run: bool = True) -> None:
        """Update per-target and global cooldown timestamps.

        Parameters
        ----------
        target_service:
            The service on which the action was dispatched.
        is_dry_run:
            True if this was a simulated dry-run (default).  Dry-run actions
            update cooldown clocks but do NOT consume the live mutation budget.
            Live mutations (Phase C+) must pass is_dry_run=False.
        """
        now_dt = datetime.datetime.now(datetime.timezone.utc)
        # Tier 1: per-target cooldown
        self._target_last_action_time[target_service] = now_dt
        # Tier 2/4: global cooldown and (for live mutations) budget recording
        self.budget_guard.record_action_completed(
            target_service=target_service,
            is_dry_run=is_dry_run,
            now=now_dt,
        )

    def release_operation_lock(self, incident_id: str) -> None:
        """Release the exclusive recovery operation lock held by incident_id."""
        try:
            self.budget_guard.release_lock(incident_id)
        except Exception:  # noqa: BLE001
            pass  # Lock may not have been acquired (e.g. on blocked/escalated paths)

    def is_target_in_cooldown(self, target_service: str) -> bool:
        """Check whether a target service is currently within its cooldown window."""
        last_time = self._target_last_action_time.get(target_service)
        if last_time is None:
            return False
        elapsed = (datetime.datetime.now(datetime.timezone.utc) - last_time).total_seconds()
        return elapsed < self.cooldown_seconds

    def get_remaining_cooldown_seconds(self, target_service: str) -> float:
        """Return remaining seconds in the target's cooldown period, or 0.0."""
        last_time = self._target_last_action_time.get(target_service)
        if last_time is None:
            return 0.0
        elapsed = (datetime.datetime.now(datetime.timezone.utc) - last_time).total_seconds()
        remaining = self.cooldown_seconds - elapsed
        return max(0.0, remaining)
