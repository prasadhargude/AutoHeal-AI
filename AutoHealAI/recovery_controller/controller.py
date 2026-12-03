"""Safe Recovery Controller for AutoHeal AI (Phase 6.1).

Coordinates incident intake, multi-model diagnosis, deterministic policy evaluation,
action allowlists, dry-run execution, verification, and append-only audit logging.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid

from recovery_controller.audit import RecoveryAuditLogger
from recovery_controller.contracts import (
    ActionRequest,
    ActionResult,
    IncidentLifecycleState,
    IncidentStateMachine,
    RecoveryActionType,
    RecoveryActionStatus,
    RecoveryProposal,
    VerificationOutcome,
    VerificationStatus,
)
from recovery_controller.emergency import EmergencyInterlock, EmergencyStopError, build_default_interlock
from recovery_controller.executor import DryRunActionExecutor, DryRunExecutionResult
from recovery_controller.intake import IncidentCorrelator, IncidentContext
from recovery_controller.knowledge_base import IncidentKnowledgeBase
from recovery_controller.orchestrator import ModelOrchestrator, IncidentInferenceSummary
from recovery_controller.policy import RecoveryPolicyEngine, PolicyEvaluationResult
from recovery_controller.verification import RecoveryVerifier, VerificationEvaluationResult


@dataclass
class IncidentReport:
    """Comprehensive diagnostic and action report returned after processing a window."""

    incident_id: Optional[str]
    lifecycle_state: IncidentLifecycleState
    is_anomaly: bool
    predicted_fault: str
    root_cause_service: Optional[str]
    policy_outcome: str
    proposed_action: Optional[str]
    target_service: Optional[str]
    dry_run_executed: bool
    infrastructure_mutated: bool = False
    verification_evidence_source: Optional[str] = None
    recovery_attribution: Optional[str] = None
    verification_status: Optional[str] = None
    initial_fault: Optional[str] = None
    initial_root_cause: Optional[str] = None
    observation_source: str = "LIVE"
    details: Dict[str, Any] = field(default_factory=dict)
    timestamp_utc: str = field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "incident_id": self.incident_id,
            "lifecycle_state": self.lifecycle_state.value,
            "is_anomaly": self.is_anomaly,
            "predicted_fault": self.predicted_fault,
            "root_cause_service": self.root_cause_service,
            "initial_fault": self.initial_fault,
            "initial_root_cause": self.initial_root_cause,
            "observation_source": self.observation_source,
            "policy_outcome": self.policy_outcome,
            "proposed_action": self.proposed_action,
            "target_service": self.target_service,
            "dry_run_executed": self.dry_run_executed,
            "infrastructure_mutated": self.infrastructure_mutated,
            "verification_evidence_source": self.verification_evidence_source,
            "recovery_attribution": self.recovery_attribution,
            "verification_status": self.verification_status,
            "timestamp_utc": self.timestamp_utc,
            "details": self.details,
        }


class RecoveryController:
    """Safe, auditable, deterministic Recovery Controller running in Dry-Run mode."""

    def __init__(
        self,
        repo_root: Optional[Path] = None,
        dry_run: bool = True,
        cooldown_seconds: float = 300.0,
        max_retry_budget: int = 2,
        audit_log_dir: Optional[Path] = None,
        emergency_interlock: Optional[EmergencyInterlock] = None,
        knowledge_base: Optional[IncidentKnowledgeBase] = None,
        recovery_executor: Optional[Any] = None,
        diagnosis_client: Optional[Any] = None,
    ) -> None:
        self.repo_root = Path(repo_root or ".")
        self.dry_run = dry_run

        # Emergency interlock (A2): injectable for test isolation; defaults to
        # the standard production interlock bound to the canonical paths.
        self.emergency_interlock: EmergencyInterlock = (
            emergency_interlock
            if emergency_interlock is not None
            else build_default_interlock(self.repo_root)
        )

        # Initialize submodules
        self.orchestrator = ModelOrchestrator(repo_root=self.repo_root)
        self.intake = IncidentCorrelator()
        self.policy_engine = RecoveryPolicyEngine(
            cooldown_seconds=cooldown_seconds,
            max_retry_budget=max_retry_budget,
        )
        self.executor = DryRunActionExecutor(dry_run=dry_run)
        self.verifier = RecoveryVerifier()
        self.audit_logger = RecoveryAuditLogger(
            log_dir=audit_log_dir or (self.repo_root / "experiments" / "audit")
        )
        self.knowledge_base: IncidentKnowledgeBase = (
            knowledge_base
            if knowledge_base is not None
            else IncidentKnowledgeBase(
                storage_path=str((audit_log_dir or (self.repo_root / "experiments" / "audit")) / "knowledge_base.jsonl")
            )
        )
        self.recovery_executor = recovery_executor
        self.diagnosis_client = diagnosis_client

        # Track active proposals: incident_id -> RecoveryProposal
        self._active_proposals: Dict[str, RecoveryProposal] = {}
        # Track active state machines: incident_id -> IncidentStateMachine
        self._state_machines: Dict[str, IncidentStateMachine] = {}

    def process_telemetry_window(
        self,
        system_window: Dict[str, Any],
        candidate_telemetry: Optional[Dict[str, Dict[str, Any]]] = None,
        elapsed_seconds_since_action: Optional[float] = None,
        is_simulated_telemetry: bool = False,
        observation_source: str = "LIVE",
    ) -> IncidentReport:
        """Process a single telemetry window through the recovery controller lifecycle."""
        # 0. Check for duplicate window in ongoing incident
        active_inc = self.intake.active_incident
        if active_inc is not None and active_inc.is_active:
            window_sig = self.intake._compute_window_signature(system_window)
            if window_sig in active_inc.seen_window_signatures:
                sm = self._state_machines.get(active_inc.incident_id)
                current_state = sm.current_state if sm else IncidentLifecycleState.DETECTED
                active_prop = self._active_proposals.get(active_inc.incident_id)
                return IncidentReport(
                    incident_id=active_inc.incident_id,
                    lifecycle_state=current_state,
                    is_anomaly=True,
                    predicted_fault=active_prop.predicted_fault if active_prop else (active_inc.initial_fault or "SERVICE_CRASH"),
                    root_cause_service=active_prop.target_service if active_prop else active_inc.initial_root_cause,
                    initial_fault=active_inc.initial_fault,
                    initial_root_cause=active_inc.initial_root_cause,
                    observation_source=active_inc.observation_source or observation_source,
                    policy_outcome="DEBOUNCED",
                    proposed_action=None,
                    target_service=None,
                    dry_run_executed=False,
                    infrastructure_mutated=False,
                    verification_evidence_source="NONE",
                    recovery_attribution="NONE",
                    verification_status=None,
                    details={"message": "Duplicate telemetry window signature ignored without repeated action."},
                )

            # 0b. Check if active incident is currently undergoing post-action verification observation
            sm = self._state_machines.get(active_inc.incident_id)
            if sm is not None and sm.current_state == IncidentLifecycleState.VERIFICATION:
                proposal = self._active_proposals.get(active_inc.incident_id)
                if proposal is not None:
                    # Emergency Interlock Check: fail closed if stop condition activated during verification
                    try:
                        self.emergency_interlock.check()
                    except EmergencyStopError as exc:
                        proposal.action_status = RecoveryActionStatus.ESCALATED
                        proposal.escalation_reason = f"Emergency interlock active during verification: {exc}"
                        sm.transition_to(
                            IncidentLifecycleState.ESCALATED,
                            reason=f"Emergency interlock active during verification: {exc}",
                        )
                        self.audit_logger.log_event(
                            event_type="EMERGENCY_STOP_TRIGGERED",
                            incident_id=active_inc.incident_id,
                            lifecycle_state=sm.current_state.value,
                            details={
                                "interlock_source": exc.source,
                                "reason": str(exc),
                                "sentinel_path": str(self.emergency_interlock.sentinel_path),
                                "env_var_name": self.emergency_interlock.env_var_name,
                            },
                        )
                        self.intake.close_active_incident("EMERGENCY_STOP_ESCALATED")
                        return IncidentReport(
                            incident_id=active_inc.incident_id,
                            lifecycle_state=sm.current_state,
                            is_anomaly=True,
                            predicted_fault=proposal.predicted_fault,
                            root_cause_service=proposal.target_service,
                            initial_fault=active_inc.initial_fault,
                            initial_root_cause=active_inc.initial_root_cause,
                            observation_source=active_inc.observation_source or observation_source,
                            policy_outcome="EMERGENCY_STOPPED",
                            proposed_action=proposal.proposed_action.value if proposal.proposed_action else None,
                            target_service=proposal.target_service,
                            dry_run_executed=False,
                            infrastructure_mutated=False,
                            verification_evidence_source="NONE",
                            recovery_attribution="NONE",
                            verification_status=RecoveryActionStatus.ESCALATED.value,
                            details={"emergency_stop": str(exc), "interlock_source": exc.source},
                        )

                    v_elapsed = (
                        elapsed_seconds_since_action
                        if elapsed_seconds_since_action is not None
                        else 15.0
                    )
                    v_eval = self.verifier.evaluate_verification(
                        proposal,
                        system_window,
                        v_elapsed,
                        is_simulated_telemetry=is_simulated_telemetry,
                    )

                    self.audit_logger.log_event(
                        event_type="VERIFICATION_EVALUATED",
                        incident_id=active_inc.incident_id,
                        lifecycle_state=sm.current_state.value,
                        details=v_eval.to_dict(),
                    )
                    # Knowledge base verification record
                    self.knowledge_base.record_verification(
                        VerificationOutcome(
                            verification_id=f"ver-{uuid.uuid4().hex[:8]}",
                            action_id=f"act-{proposal.proposal_id[:8]}",
                            incident_id=active_inc.incident_id,
                            status=VerificationStatus.SUCCESS if v_eval.is_verified else (VerificationStatus.TIMED_OUT if v_eval.status == RecoveryActionStatus.ESCALATED else VerificationStatus.IN_PROGRESS),
                            verified_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                            recovery_duration_seconds=v_elapsed,
                            consecutive_healthy_samples=1 if v_eval.is_verified else 0,
                            required_consecutive_samples=3,
                            total_samples_evaluated=1,
                            is_verified=v_eval.is_verified,
                            measured_evidence=v_eval.evaluation_details,
                            failure_reasons=[v_eval.escalation_reason] if v_eval.escalation_reason else [],
                        )
                    )

                    # Case A: Genuine live telemetry verifies nominal health
                    if v_eval.is_verified:
                        sm.transition_to(
                            IncidentLifecycleState.RESOLVED,
                            reason="Verification criteria satisfied: genuine live observations confirm nominal baseline.",
                        )
                        proposal.action_status = RecoveryActionStatus.VERIFIED
                        proposal.verification_evidence_source = "GENUINE_LIVE_OBSERVATION"
                        proposal.recovery_attribution = "INDEPENDENT_EXTERNAL_RECOVERY"

                        self.audit_logger.log_event(
                            event_type="INCIDENT_RESOLVED",
                            incident_id=active_inc.incident_id,
                            lifecycle_state=sm.current_state.value,
                            details={
                                "verified": True,
                                "evidence_source": "GENUINE_LIVE_OBSERVATION",
                                "recovery_attribution": "INDEPENDENT_EXTERNAL_RECOVERY",
                                "infrastructure_mutated": False,
                                "verification": v_eval.to_dict(),
                            },
                        )
                        self.intake.close_active_incident("VERIFIED_RESOLVED_INDEPENDENT")

                        return IncidentReport(
                            incident_id=active_inc.incident_id,
                            lifecycle_state=sm.current_state,
                            is_anomaly=False,
                            predicted_fault="NORMAL",
                            root_cause_service=proposal.target_service,
                            initial_fault=active_inc.initial_fault,
                            initial_root_cause=active_inc.initial_root_cause,
                            observation_source=active_inc.observation_source or observation_source,
                            policy_outcome="APPROVED",
                            proposed_action=proposal.proposed_action.value,
                            target_service=proposal.target_service,
                            dry_run_executed=True,
                            infrastructure_mutated=False,
                            verification_evidence_source="GENUINE_LIVE_OBSERVATION",
                            recovery_attribution="INDEPENDENT_EXTERNAL_RECOVERY",
                            verification_status=RecoveryActionStatus.VERIFIED.value,
                            details={
                                "proposal": proposal.to_dict(),
                                "verification": v_eval.to_dict(),
                                "audit_note": (
                                    "Genuine telemetry observations confirm service is healthy. "
                                    "Recovery occurred independently and is NOT attributed to simulated dry-run action."
                                ),
                            },
                        )

                    # Case B: Simulated verification against test fixture
                    if v_eval.status == RecoveryActionStatus.SIMULATED_VERIFICATION:
                        proposal.action_status = RecoveryActionStatus.SIMULATED_VERIFICATION
                        proposal.verification_evidence_source = "SIMULATED_FIXTURE"
                        proposal.recovery_attribution = "SIMULATED_UNATTRIBUTED"

                        # Must strictly NOT mark state machine as RESOLVED
                        return IncidentReport(
                            incident_id=active_inc.incident_id,
                            lifecycle_state=sm.current_state,  # Still VERIFICATION
                            is_anomaly=False,
                            predicted_fault=proposal.predicted_fault,
                            root_cause_service=proposal.target_service,
                            initial_fault=active_inc.initial_fault,
                            initial_root_cause=active_inc.initial_root_cause,
                            observation_source=active_inc.observation_source or observation_source,
                            policy_outcome="APPROVED",
                            proposed_action=proposal.proposed_action.value,
                            target_service=proposal.target_service,
                            dry_run_executed=True,
                            infrastructure_mutated=False,
                            verification_evidence_source="SIMULATED_FIXTURE",
                            recovery_attribution="SIMULATED_UNATTRIBUTED",
                            verification_status=RecoveryActionStatus.SIMULATED_VERIFICATION.value,
                            details={
                                "proposal": proposal.to_dict(),
                                "verification": v_eval.to_dict(),
                                "message": (
                                    "Simulated verification completed against fixture telemetry. "
                                    "Zero infrastructure mutation occurred; strictly NOT proof of actual resolution."
                                ),
                            },
                        )

                    # Case C: Verification timeout or persistent fault escalated
                    if v_eval.status == RecoveryActionStatus.ESCALATED:
                        sm.transition_to(
                            IncidentLifecycleState.ESCALATED,
                            reason=v_eval.escalation_reason or "Verification observation window expired without recovery.",
                        )
                        proposal.action_status = RecoveryActionStatus.ESCALATED
                        proposal.escalation_reason = v_eval.escalation_reason

                        self.audit_logger.log_event(
                            event_type="INCIDENT_ESCALATED",
                            incident_id=active_inc.incident_id,
                            lifecycle_state=sm.current_state.value,
                            details={"escalation_reason": v_eval.escalation_reason},
                        )
                        self.intake.close_active_incident("VERIFICATION_TIMEOUT_ESCALATED")

                        return IncidentReport(
                            incident_id=active_inc.incident_id,
                            lifecycle_state=sm.current_state,
                            is_anomaly=True,
                            predicted_fault=proposal.predicted_fault,
                            root_cause_service=proposal.target_service,
                            initial_fault=active_inc.initial_fault,
                            initial_root_cause=active_inc.initial_root_cause,
                            observation_source=active_inc.observation_source or observation_source,
                            policy_outcome="ESCALATED",
                            proposed_action=proposal.proposed_action.value,
                            target_service=proposal.target_service,
                            dry_run_executed=True,
                            infrastructure_mutated=False,
                            verification_evidence_source=v_eval.evidence_source,
                            recovery_attribution="NONE",
                            verification_status=RecoveryActionStatus.ESCALATED.value,
                            details={"proposal": proposal.to_dict(), "verification": v_eval.to_dict()},
                        )

                    # Case D: Still observing / awaiting live verification
                    proposal.action_status = RecoveryActionStatus.AWAITING_LIVE_VERIFICATION
                    proposal.verification_evidence_source = "GENUINE_LIVE_OBSERVATION"
                    proposal.recovery_attribution = "NONE"
                    return IncidentReport(
                        incident_id=active_inc.incident_id,
                        lifecycle_state=sm.current_state,
                        is_anomaly=False,
                        predicted_fault=proposal.predicted_fault,
                        root_cause_service=proposal.target_service,
                        initial_fault=active_inc.initial_fault,
                        initial_root_cause=active_inc.initial_root_cause,
                        observation_source=active_inc.observation_source or observation_source,
                        policy_outcome="APPROVED",
                        proposed_action=proposal.proposed_action.value,
                        target_service=proposal.target_service,
                        dry_run_executed=True,
                        infrastructure_mutated=False,
                        verification_evidence_source="GENUINE_LIVE_OBSERVATION",
                        recovery_attribution="NONE",
                        verification_status=RecoveryActionStatus.AWAITING_LIVE_VERIFICATION.value,
                        details={"proposal": proposal.to_dict(), "verification": v_eval.to_dict()},
                    )

        # 1. Multi-Model Inference (Read-Only)
        inference = self.orchestrator.diagnose_window(system_window, candidate_telemetry)

        # 2. Intake & Temporal Correlation
        incident, is_dup = self.intake.correlate_window(
            system_window,
            inference.is_anomaly,
            observation_source=observation_source,
        )

        # Case A: Nominal cluster baseline
        if incident is None:
            return IncidentReport(
                incident_id=None,
                lifecycle_state=IncidentLifecycleState.RESOLVED,
                is_anomaly=False,
                predicted_fault=inference.predicted_fault,
                root_cause_service=None,
                initial_fault=None,
                initial_root_cause=None,
                observation_source=observation_source,
                policy_outcome="NOMINAL",
                proposed_action=None,
                target_service=None,
                dry_run_executed=False,
                infrastructure_mutated=False,
                verification_evidence_source="NONE",
                recovery_attribution="NONE",
                verification_status=None,
                details={"message": "System operating within nominal telemetry baseline."},
            )

        # Case B: Duplicate window in ongoing incident
        if is_dup:
            sm = self._state_machines.get(incident.incident_id)
            current_state = sm.current_state if sm else IncidentLifecycleState.DETECTED
            return IncidentReport(
                incident_id=incident.incident_id,
                lifecycle_state=current_state,
                is_anomaly=inference.is_anomaly,
                predicted_fault=inference.predicted_fault,
                root_cause_service=inference.top1_root_cause,
                initial_fault=incident.initial_fault,
                initial_root_cause=incident.initial_root_cause,
                observation_source=incident.observation_source or observation_source,
                policy_outcome="DEBOUNCED",
                proposed_action=None,
                target_service=None,
                dry_run_executed=False,
                infrastructure_mutated=False,
                verification_evidence_source="NONE",
                recovery_attribution="NONE",
                verification_status=None,
                details={"message": "Duplicate telemetry window signature ignored without repeated action."},
            )

        # Case C: Active or Ongoing Incident
        sm = self._state_machines.get(incident.incident_id)
        if sm is None:
            sm = IncidentStateMachine(incident.incident_id, IncidentLifecycleState.DETECTED)
            self._state_machines[incident.incident_id] = sm
            self.audit_logger.log_event(
                event_type="INCIDENT_DETECTED",
                incident_id=incident.incident_id,
                lifecycle_state=sm.current_state.value,
                details=inference.to_dict(),
            )
            self.knowledge_base.record_incident(
                incident_id=incident.incident_id,
                severity="HIGH",
                trigger_type="TELEMETRY_ANOMALY",
                service_name=inference.top1_root_cause or "UNKNOWN",
            )
            self.knowledge_base.record_observation(
                incident_id=incident.incident_id,
                feature_window=system_window,
            )

        # Lifecycle Step 1: DETECTED -> DIAGNOSED
        if sm.current_state == IncidentLifecycleState.DETECTED:
            incident.record_initial_diagnosis(
                inference.predicted_fault,
                inference.top1_root_cause,
                inference.to_dict(),
            )
            sm.transition_to(
                IncidentLifecycleState.DIAGNOSED,
                reason=f"Fault classified as {inference.predicted_fault} (conf: {inference.fault_confidence:.2f})",
            )
            self.audit_logger.log_event(
                event_type="FAULT_DIAGNOSED",
                incident_id=incident.incident_id,
                lifecycle_state=sm.current_state.value,
                details={
                    "fault": inference.predicted_fault,
                    "confidence": inference.fault_confidence,
                    "initial_fault": incident.initial_fault,
                    "initial_root_cause": incident.initial_root_cause,
                },
            )
            self.knowledge_base.record_diagnosis(
                incident_id=incident.incident_id,
                fault_type=inference.predicted_fault,
                confidence=inference.fault_confidence,
                top_root_cause=inference.top1_root_cause,
                model_version=inference.classifier_version,
                details=inference.to_dict(),
            )

        # Lifecycle Step 2: DIAGNOSED -> ROOT_CAUSE_RANKED
        if sm.current_state == IncidentLifecycleState.DIAGNOSED:
            sm.transition_to(
                IncidentLifecycleState.ROOT_CAUSE_RANKED,
                reason=f"Root cause localized to '{inference.top1_root_cause}' (margin: {inference.ranker_confidence_margin:.2f})",
            )
            self.audit_logger.log_event(
                event_type="ROOT_CAUSE_RANKED",
                incident_id=incident.incident_id,
                lifecycle_state=sm.current_state.value,
                details={
                    "top1_candidate": inference.top1_root_cause,
                    "ranked_candidates": inference.ranked_candidates,
                    "scores": inference.candidate_scores,
                },
            )

        # Lifecycle Step 3: ROOT_CAUSE_RANKED -> POLICY_EVALUATION
        if sm.current_state == IncidentLifecycleState.ROOT_CAUSE_RANKED:
            sm.transition_to(
                IncidentLifecycleState.POLICY_EVALUATION,
                reason="Submitting diagnostic evidence to deterministic safety policy engine.",
            )

        # Lifecycle Step 4: POLICY_EVALUATION
        policy_res = self.policy_engine.evaluate_incident(incident, inference, system_window)
        self.audit_logger.log_event(
            event_type="POLICY_EVALUATION",
            incident_id=incident.incident_id,
            lifecycle_state=sm.current_state.value,
            details={
                "outcome": policy_res.outcome,
                "risk_reason": policy_res.risk_reason,
                "proposed_action": policy_res.proposed_action.value if policy_res.proposed_action else None,
                "target_service": policy_res.target_service,
            },
        )

        # Branch 4a: Escalated by policy (contradiction, budget exhausted, etc.)
        if policy_res.outcome == "ESCALATED":
            sm.transition_to(
                IncidentLifecycleState.ESCALATED,
                reason=policy_res.escalation_reason or policy_res.risk_reason,
            )
            self.audit_logger.log_event(
                event_type="INCIDENT_ESCALATED",
                incident_id=incident.incident_id,
                lifecycle_state=sm.current_state.value,
                details={"escalation_reason": policy_res.escalation_reason},
            )
            return IncidentReport(
                incident_id=incident.incident_id,
                lifecycle_state=sm.current_state,
                is_anomaly=inference.is_anomaly,
                predicted_fault=inference.predicted_fault,
                root_cause_service=inference.top1_root_cause,
                initial_fault=incident.initial_fault,
                initial_root_cause=incident.initial_root_cause,
                observation_source=incident.observation_source or observation_source,
                policy_outcome="ESCALATED",
                proposed_action=None,
                target_service=policy_res.target_service,
                dry_run_executed=False,
                infrastructure_mutated=False,
                verification_evidence_source="NONE",
                recovery_attribution="NONE",
                verification_status=RecoveryActionStatus.ESCALATED.value,
                details={"escalation_reason": policy_res.escalation_reason, "risk_reason": policy_res.risk_reason},
            )

        # Branch 4b: Blocked by policy (cooldown, low confidence, nominal, observability gap)
        if not policy_res.is_approved:
            return IncidentReport(
                incident_id=incident.incident_id,
                lifecycle_state=sm.current_state,
                is_anomaly=inference.is_anomaly,
                predicted_fault=inference.predicted_fault,
                root_cause_service=inference.top1_root_cause,
                initial_fault=incident.initial_fault,
                initial_root_cause=incident.initial_root_cause,
                observation_source=incident.observation_source or observation_source,
                policy_outcome="BLOCKED",
                proposed_action=None,
                target_service=policy_res.target_service,
                dry_run_executed=False,
                infrastructure_mutated=False,
                verification_evidence_source="NONE",
                recovery_attribution="NONE",
                verification_status=RecoveryActionStatus.BLOCKED.value,
                details={"risk_reason": policy_res.risk_reason},
            )

        # Gate 7 (Emergency Interlock): Check emergency stop before proposal progression
        try:
            self.emergency_interlock.check()
        except EmergencyStopError as exc:
            sm.transition_to(
                IncidentLifecycleState.ESCALATED,
                reason=f"Emergency interlock active before proposal progression: {exc}",
            )
            self.audit_logger.log_event(
                event_type="EMERGENCY_STOP_TRIGGERED",
                incident_id=incident.incident_id,
                lifecycle_state=sm.current_state.value,
                details={
                    "interlock_source": exc.source,
                    "reason": str(exc),
                    "sentinel_path": str(self.emergency_interlock.sentinel_path),
                    "env_var_name": self.emergency_interlock.env_var_name,
                    "policy_outcome": "EMERGENCY_STOPPED",
                },
            )
            self._active_proposals.pop(incident.incident_id, None)
            return IncidentReport(
                incident_id=incident.incident_id,
                lifecycle_state=sm.current_state,
                is_anomaly=inference.is_anomaly,
                predicted_fault=inference.predicted_fault,
                root_cause_service=inference.top1_root_cause,
                initial_fault=incident.initial_fault,
                initial_root_cause=incident.initial_root_cause,
                observation_source=incident.observation_source or observation_source,
                policy_outcome="EMERGENCY_STOPPED",
                proposed_action=None,
                target_service=policy_res.target_service,
                dry_run_executed=False,
                infrastructure_mutated=False,
                verification_evidence_source="NONE",
                recovery_attribution="NONE",
                verification_status=RecoveryActionStatus.BLOCKED.value,
                details={
                    "emergency_stop": str(exc),
                    "interlock_source": exc.source,
                    "risk_reason": policy_res.risk_reason,
                },
            )

        # Branch 4c: Approved by policy -> ACTION_PROPOSED
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        proposal = RecoveryProposal(
            proposal_id=f"prop_{uuid.uuid4().hex[:8]}",
            incident_id=incident.incident_id,
            timestamp_utc=now_iso,
            affected_service=inference.top1_root_cause,
            candidate_services=inference.ranked_candidates,
            anomaly_score=inference.anomaly_score,
            detector_version=inference.detector_version,
            predicted_fault=inference.predicted_fault,
            fault_confidence=inference.fault_confidence,
            classifier_version=inference.classifier_version,
            root_cause_service=inference.top1_root_cause,
            root_cause_scores=inference.candidate_scores,
            ranker_version=inference.ranker_version,
            evidence_used=inference.evidence_signals,
            telemetry_gaps=inference.telemetry_gaps,
            proposed_action=policy_res.proposed_action,  # type: ignore
            target_service=policy_res.target_service,  # type: ignore
            infrastructure_mutated=False,
            policy_outcome="APPROVED",
            policy_risk_reason=policy_res.risk_reason,
            approval_state="AUTO_APPROVED_DRY_RUN",
            action_status=RecoveryActionStatus.PROPOSED,
            verification_conditions=policy_res.verification_conditions,
        )
        self._active_proposals[incident.incident_id] = proposal
        self.knowledge_base.record_proposal(proposal)

        sm.transition_to(
            IncidentLifecycleState.ACTION_PROPOSED,
            reason=f"Proposed {proposal.proposed_action.value} on {proposal.target_service}",
        )
        self.audit_logger.log_event(
            event_type="ACTION_PROPOSED",
            incident_id=incident.incident_id,
            lifecycle_state=sm.current_state.value,
            details=proposal.to_dict(),
        )

        # Lifecycle Step 5: ACTION_PROPOSED -> DRY_RUN
        # Check emergency stop before dispatch boundary
        try:
            self.emergency_interlock.check()
        except EmergencyStopError as exc:
            sm.transition_to(
                IncidentLifecycleState.ESCALATED,
                reason=f"Emergency interlock active before execution dispatch: {exc}",
            )
            proposal.action_status = RecoveryActionStatus.ESCALATED
            self.audit_logger.log_event(
                event_type="EMERGENCY_STOP_TRIGGERED",
                incident_id=incident.incident_id,
                lifecycle_state=sm.current_state.value,
                details={
                    "interlock_source": exc.source,
                    "reason": str(exc),
                    "sentinel_path": str(self.emergency_interlock.sentinel_path),
                    "env_var_name": self.emergency_interlock.env_var_name,
                },
            )
            return IncidentReport(
                incident_id=incident.incident_id,
                lifecycle_state=sm.current_state,
                is_anomaly=inference.is_anomaly,
                predicted_fault=inference.predicted_fault,
                root_cause_service=inference.top1_root_cause,
                initial_fault=incident.initial_fault,
                initial_root_cause=incident.initial_root_cause,
                observation_source=incident.observation_source or observation_source,
                policy_outcome="EMERGENCY_STOPPED",
                proposed_action=proposal.proposed_action.value if proposal.proposed_action else None,
                target_service=proposal.target_service,
                dry_run_executed=False,
                infrastructure_mutated=False,
                verification_evidence_source="NONE",
                recovery_attribution="NONE",
                verification_status=RecoveryActionStatus.ESCALATED.value,
                details={"emergency_stop": str(exc), "interlock_source": exc.source},
            )

        sm.transition_to(
            IncidentLifecycleState.DRY_RUN,
            reason="Executing simulated dry-run action (zero infrastructure mutation).",
        )
        dry_run_res = self.executor.execute_dry_run(proposal)
        proposal.dry_run_result = dry_run_res.to_dict()
        proposal.action_status = RecoveryActionStatus.DRY_RUN_COMPLETED

        # Update cooldown and incident attempt count
        self.policy_engine.record_action_executed(proposal.target_service)
        incident.recovery_attempts += 1
        incident.last_recovery_time_utc = now_iso

        self.audit_logger.log_event(
            event_type="DRY_RUN_EXECUTED",
            incident_id=incident.incident_id,
            lifecycle_state=sm.current_state.value,
            details=dry_run_res.to_dict(),
        )

        # Lifecycle Step 6: DRY_RUN -> VERIFICATION
        sm.transition_to(
            IncidentLifecycleState.VERIFICATION,
            reason="Initiating post-recovery telemetry verification observation.",
        )

        # Initial verification evaluation for the newly executed proposal
        v_elapsed = elapsed_seconds_since_action if elapsed_seconds_since_action is not None else 0.0
        v_eval = self.verifier.evaluate_verification(
            proposal,
            system_window,
            v_elapsed,
            is_simulated_telemetry=is_simulated_telemetry,
        )

        self.audit_logger.log_event(
            event_type="VERIFICATION_EVALUATED",
            incident_id=incident.incident_id,
            lifecycle_state=sm.current_state.value,
            details=v_eval.to_dict(),
        )
        self.knowledge_base.record_verification(
            VerificationOutcome(
                verification_id=f"ver-{uuid.uuid4().hex[:8]}",
                action_id=f"act-{proposal.proposal_id[:8]}",
                incident_id=incident.incident_id,
                status=VerificationStatus.SUCCESS if v_eval.is_verified else (VerificationStatus.TIMED_OUT if v_eval.status == RecoveryActionStatus.ESCALATED else VerificationStatus.IN_PROGRESS),
                verified_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                recovery_duration_seconds=v_elapsed,
                consecutive_healthy_samples=1 if v_eval.is_verified else 0,
                required_consecutive_samples=3,
                total_samples_evaluated=1,
                is_verified=v_eval.is_verified,
                measured_evidence=v_eval.evaluation_details,
                failure_reasons=[v_eval.escalation_reason] if v_eval.escalation_reason else [],
            )
        )

        proposal.action_status = v_eval.status
        proposal.verification_evidence_source = v_eval.evidence_source
        proposal.recovery_attribution = v_eval.recovery_attribution

        return IncidentReport(
            incident_id=incident.incident_id,
            lifecycle_state=sm.current_state,
            is_anomaly=inference.is_anomaly,
            predicted_fault=inference.predicted_fault,
            root_cause_service=inference.top1_root_cause,
            initial_fault=incident.initial_fault,
            initial_root_cause=incident.initial_root_cause,
            observation_source=incident.observation_source or observation_source,
            policy_outcome="APPROVED",
            proposed_action=proposal.proposed_action.value,
            target_service=proposal.target_service,
            dry_run_executed=True,
            infrastructure_mutated=False,
            verification_evidence_source=v_eval.evidence_source,
            recovery_attribution=v_eval.recovery_attribution,
            verification_status=proposal.action_status.value,
            details={
                "proposal": proposal.to_dict(),
                "dry_run": dry_run_res.to_dict(),
                "verification": v_eval.to_dict(),
            },
        )
