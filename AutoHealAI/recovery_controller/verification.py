"""Recovery Verification and Escalation Module for AutoHeal AI.

Evaluates post-recovery telemetry against service-specific health criteria,
enforces bounded observation windows, and escalates inconclusive or failed recoveries.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime
import time
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

from recovery_controller.contracts import (
    ActionResult,
    RecoveryActionStatus,
    RecoveryProposal,
    VerificationOutcome,
    VerificationStatus,
)


@dataclass
class VerificationEvaluationResult:
    """Outcome of recovery verification assessment."""

    is_verified: bool
    status: RecoveryActionStatus  # SIMULATED_VERIFICATION, AWAITING_LIVE_VERIFICATION, VERIFIED, FAILED, ESCALATED
    symptom_cleared: bool
    health_criteria_met: bool
    evidence_source: str  # "SIMULATED_FIXTURE" or "GENUINE_LIVE_OBSERVATION"
    recovery_attribution: str  # "SIMULATED_UNATTRIBUTED", "INDEPENDENT_EXTERNAL_RECOVERY", "AUTHENTIC_REMEDIATION", "NONE"
    infrastructure_mutated: bool = False
    evaluation_details: Dict[str, Any] = field(default_factory=dict)
    escalation_reason: Optional[str] = None
    observation_window_seconds: float = 30.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "is_verified": self.is_verified,
            "status": self.status.value,
            "symptom_cleared": self.symptom_cleared,
            "health_criteria_met": self.health_criteria_met,
            "evidence_source": self.evidence_source,
            "recovery_attribution": self.recovery_attribution,
            "infrastructure_mutated": self.infrastructure_mutated,
            "evaluation_details": self.evaluation_details,
            "escalation_reason": self.escalation_reason,
            "observation_window_seconds": self.observation_window_seconds,
        }


class RecoveryVerifier:
    """Evaluates whether an incident has verified recovery based on actual telemetry observations."""

    def __init__(
        self,
        observation_window_seconds: float = 30.0,
        startup_grace_period_seconds: float = 10.0,
    ) -> None:
        self.observation_window = observation_window_seconds
        self.grace_period = startup_grace_period_seconds

    def evaluate_verification(
        self,
        proposal: RecoveryProposal,
        post_recovery_window: Dict[str, Any],
        elapsed_seconds_since_action: float,
        is_simulated_telemetry: bool = False,
    ) -> VerificationEvaluationResult:
        """Evaluate post-recovery observations against service-specific criteria.

        Args:
            proposal: The active recovery proposal being verified.
            post_recovery_window: Telemetry observations following the recovery attempt.
            elapsed_seconds_since_action: Elapsed time in seconds since the action was simulated.
            is_simulated_telemetry: True if evaluating against a mocked/fixture telemetry payload.
        """
        target = proposal.target_service
        evidence_src = "SIMULATED_FIXTURE" if is_simulated_telemetry else "GENUINE_LIVE_OBSERVATION"
        checks: Dict[str, bool] = {}
        failure_reasons: List[str] = []

        # 1. Grace Period: If still within initial startup delay
        if elapsed_seconds_since_action < self.grace_period:
            pending_status = (
                RecoveryActionStatus.SIMULATED_VERIFICATION
                if is_simulated_telemetry
                else RecoveryActionStatus.AWAITING_LIVE_VERIFICATION
            )
            return VerificationEvaluationResult(
                is_verified=False,
                status=pending_status,
                symptom_cleared=False,
                health_criteria_met=False,
                evidence_source=evidence_src,
                recovery_attribution="NONE",
                infrastructure_mutated=proposal.infrastructure_mutated,
                evaluation_details={
                    "stage": "STARTUP_GRACE_PERIOD",
                    "elapsed_seconds": elapsed_seconds_since_action,
                    "grace_period_seconds": self.grace_period,
                    "note": f"Service '{target}' within startup grace period. Pending observation.",
                },
            )

        # 2. Service-Specific Health Checks
        if target == "web-service":
            web_avail = float(post_recovery_window.get("web_availability") or 0.0)
            web_5xx = float(post_recovery_window.get("web_http_5xx_rate") or 0.0)
            gw_5xx = float(post_recovery_window.get("gw_http_5xx_rate") or 0.0)

            checks["web_availability_up"] = (web_avail >= 1.0)
            checks["web_5xx_cleared"] = (web_5xx == 0.0)
            checks["gateway_5xx_cleared"] = (gw_5xx == 0.0)

            if not checks["web_availability_up"]:
                failure_reasons.append(f"Web service availability is still low ({web_avail}).")
            if not checks["web_5xx_cleared"]:
                failure_reasons.append(f"Web service continues emitting 5xx errors ({web_5xx}).")

        elif target == "ai-service":
            ai_avail = float(post_recovery_window.get("ai_availability") or 0.0)
            ai_5xx = float(post_recovery_window.get("ai_http_5xx_rate") or 0.0)

            checks["ai_availability_up"] = (ai_avail >= 1.0)
            checks["ai_5xx_cleared"] = (ai_5xx == 0.0)

            if not checks["ai_availability_up"]:
                failure_reasons.append(f"AI service availability is still low ({ai_avail}).")
            if not checks["ai_5xx_cleared"]:
                failure_reasons.append(f"AI service continues emitting 5xx errors ({ai_5xx}).")

        elif target == "postgres":
            web_err = float(post_recovery_window.get("web_error_log_count") or 0.0)
            pg_err = float(post_recovery_window.get("pg_error_log_count") or 0.0)
            gw_5xx = float(post_recovery_window.get("gw_http_5xx_rate") or 0.0)

            checks["web_db_errors_cleared"] = (web_err == 0.0)
            checks["pg_error_logs_cleared"] = (pg_err == 0.0)
            checks["gateway_5xx_cleared"] = (gw_5xx == 0.0)

            if not checks["web_db_errors_cleared"]:
                failure_reasons.append(f"Web service continues logging database pool errors ({web_err}).")
            if not checks["gateway_5xx_cleared"]:
                failure_reasons.append(f"Gateway continues emitting 5xx errors during DB check ({gw_5xx}).")

        elif target == "api-gateway":
            gw_avail = float(post_recovery_window.get("gw_availability") or 0.0)
            gw_5xx = float(post_recovery_window.get("gw_http_5xx_rate") or 0.0)

            checks["gateway_availability_up"] = (gw_avail >= 1.0)
            checks["gateway_5xx_cleared"] = (gw_5xx == 0.0)

            if not checks["gateway_availability_up"]:
                failure_reasons.append(f"API Gateway availability is still low ({gw_avail}).")
            if not checks["gateway_5xx_cleared"]:
                failure_reasons.append(f"API Gateway continues emitting 5xx errors ({gw_5xx}).")

        else:
            checks["generic_check"] = True

        all_checks_passed = all(checks.values()) and len(checks) > 0

        # 3. Decision Logic: Simulated Fixture vs Genuine Live Observation
        if all_checks_passed:
            if is_simulated_telemetry:
                # Rigorous Semantic Enforcement: A simulated action evaluated against a test fixture
                # is strictly labeled SIMULATED_VERIFICATION and must not produce symptom_cleared=True
                # or health_criteria_met=True as though an actual infrastructure change occurred.
                return VerificationEvaluationResult(
                    is_verified=False,
                    status=RecoveryActionStatus.SIMULATED_VERIFICATION,
                    symptom_cleared=False,
                    health_criteria_met=False,
                    evidence_source="SIMULATED_FIXTURE",
                    recovery_attribution="SIMULATED_UNATTRIBUTED",
                    infrastructure_mutated=False,
                    evaluation_details={
                        "stage": "SIMULATED_VERIFICATION",
                        "hypothetical_checks_passed": True,
                        "hypothetical_symptom_cleared": True,
                        "hypothetical_health_criteria_met": True,
                        "checks": checks,
                        "elapsed_seconds": elapsed_seconds_since_action,
                        "audit_note": (
                            "Hypothetical telemetry satisfied verification criteria in simulation. "
                            "Zero infrastructure mutation occurred; strictly NOT proof of actual application recovery."
                        ),
                    },
                )
            else:
                # Genuine live telemetry observations confirm healthy baseline.
                # Because the controller operated in dry-run mode without mutating infrastructure,
                # recovery must be explicitly recorded as independent and NOT attributed to the simulated action.
                return VerificationEvaluationResult(
                    is_verified=True,
                    status=RecoveryActionStatus.VERIFIED,
                    symptom_cleared=True,
                    health_criteria_met=True,
                    evidence_source="GENUINE_LIVE_OBSERVATION",
                    recovery_attribution="INDEPENDENT_EXTERNAL_RECOVERY",
                    infrastructure_mutated=False,
                    evaluation_details={
                        "stage": "VERIFIED_RESOLVED_INDEPENDENT",
                        "checks": checks,
                        "elapsed_seconds": elapsed_seconds_since_action,
                        "audit_note": (
                            "Genuine telemetry observations confirm service is healthy. "
                            "Recovery occurred independently and is NOT attributed to simulated dry-run action."
                        ),
                    },
                )

        # 4. If observation window expired and symptoms persist -> ESCALATED
        if elapsed_seconds_since_action >= self.observation_window:
            escalation_msg = (
                f"Verification timed out after {elapsed_seconds_since_action:.1f}s (budget: {self.observation_window:.1f}s). "
                f"Unresolved symptoms: {'; '.join(failure_reasons)}"
            )
            return VerificationEvaluationResult(
                is_verified=False,
                status=RecoveryActionStatus.ESCALATED,
                symptom_cleared=False,
                health_criteria_met=False,
                evidence_source=evidence_src,
                recovery_attribution="NONE",
                infrastructure_mutated=proposal.infrastructure_mutated,
                evaluation_details={
                    "stage": "TIMEOUT_ESCALATED",
                    "checks": checks,
                    "elapsed_seconds": elapsed_seconds_since_action,
                },
                escalation_reason=escalation_msg,
                observation_window_seconds=self.observation_window,
            )

        # 5. Still observing within window
        pending_status = (
            RecoveryActionStatus.SIMULATED_VERIFICATION
            if is_simulated_telemetry
            else RecoveryActionStatus.AWAITING_LIVE_VERIFICATION
        )
        return VerificationEvaluationResult(
            is_verified=False,
            status=pending_status,
            symptom_cleared=False,
            health_criteria_met=False,
            evidence_source=evidence_src,
            recovery_attribution="NONE",
            infrastructure_mutated=proposal.infrastructure_mutated,
            evaluation_details={
                "stage": "OBSERVING_PROGRESS",
                "checks": checks,
                "elapsed_seconds": elapsed_seconds_since_action,
                "pending_reasons": failure_reasons,
            },
        )

    def verify_polling(
        self,
        action_result: ActionResult,
        sample_stream_or_callable: Any,
        consecutive_threshold: int = 3,
        observation_timeout_seconds: float = 30.0,
        max_5xx_ratio: float = 0.0,
        max_latency_p95_ms: float = 500.0,
        required_metrics: Optional[List[str]] = None,
    ) -> VerificationOutcome:
        """Execute multi-sample sustained verification over an observation window (Phase 17).

        Requires `consecutive_threshold` consecutive healthy samples.
        If the action exited with 0 but the service remains unhealthy, returns FAILURE.
        If required telemetry metrics are missing, returns TIMED_OUT/UNKNOWN with measured evidence.
        """
        import uuid
        verification_id = f"verif-{uuid.uuid4().hex[:12]}"
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        target = action_result.target_resource

        # If action failed or timed out during execution, verification fails immediately
        if action_result.status in ("FAILED", "TIMED_OUT", "BLOCKED") or (
            action_result.command_exit_code is not None and action_result.command_exit_code != 0
        ):
            return VerificationOutcome(
                verification_id=verification_id,
                action_id=action_result.action_id,
                incident_id=action_result.incident_id,
                status=VerificationStatus.FAILURE,
                verified_at_utc=now_iso,
                recovery_duration_seconds=0.0,
                consecutive_healthy_samples=0,
                required_consecutive_samples=consecutive_threshold,
                total_samples_evaluated=0,
                is_verified=False,
                measured_evidence={"action_status": action_result.status, "command_exit_code": action_result.command_exit_code},
                failure_reasons=[f"Action execution did not succeed: status={action_result.status}, code={action_result.command_exit_code}"],
            )

        # Obtain samples
        if callable(sample_stream_or_callable):
            samples = sample_stream_or_callable()
        else:
            samples = list(sample_stream_or_callable)

        consecutive_healthy = 0
        sample_history: List[Dict[str, Any]] = []
        failure_reasons: List[str] = []
        telemetry_gap_encountered = False

        # Default required metrics if none specified
        metrics_to_check = required_metrics or [f"{'web' if target=='web-service' else 'ai' if target=='ai-service' else 'gw'}_availability"]

        t_start = time.perf_counter()
        for idx, sample in enumerate(samples):
            sample_time = datetime.datetime.now(datetime.timezone.utc).isoformat()
            sample_checks: Dict[str, bool] = {}
            sample_failures: List[str] = []

            # 1. Missing telemetry check
            for m in metrics_to_check:
                if m not in sample:
                    telemetry_gap_encountered = True
                    sample_failures.append(f"Missing required metric '{m}' in sample {idx}")

            # 2. Service-specific checks
            if target == "web-service":
                web_avail = float(sample.get("web_availability", 0.0))
                web_5xx = float(sample.get("web_http_5xx_rate", 0.0))
                gw_5xx = float(sample.get("gw_http_5xx_rate", 0.0))
                latency = float(sample.get("web_latency_p95_ms", 0.0))

                sample_checks["web_availability"] = (web_avail >= 1.0)
                sample_checks["web_5xx_rate"] = (web_5xx <= max_5xx_ratio)
                sample_checks["gw_5xx_rate"] = (gw_5xx <= max_5xx_ratio)
                if latency > 0.0:
                    sample_checks["latency_p95"] = (latency <= max_latency_p95_ms)

                if not sample_checks["web_availability"]:
                    sample_failures.append(f"web_availability is {web_avail} (< 1.0)")
                if not sample_checks["web_5xx_rate"]:
                    sample_failures.append(f"web_http_5xx_rate is {web_5xx} (> {max_5xx_ratio})")

            elif target == "ai-service":
                ai_avail = float(sample.get("ai_availability", 0.0))
                ai_5xx = float(sample.get("ai_http_5xx_rate", 0.0))

                sample_checks["ai_availability"] = (ai_avail >= 1.0)
                sample_checks["ai_5xx_rate"] = (ai_5xx <= max_5xx_ratio)

                if not sample_checks["ai_availability"]:
                    sample_failures.append(f"ai_availability is {ai_avail} (< 1.0)")
                if not sample_checks["ai_5xx_rate"]:
                    sample_failures.append(f"ai_http_5xx_rate is {ai_5xx} (> {max_5xx_ratio})")

            elif target == "postgres":
                web_err = float(sample.get("web_error_log_count", 0.0))
                pg_err = float(sample.get("pg_error_log_count", 0.0))

                sample_checks["web_db_errors"] = (web_err == 0.0)
                sample_checks["pg_errors"] = (pg_err == 0.0)

                if not sample_checks["web_db_errors"]:
                    sample_failures.append(f"web_error_log_count is {web_err} (db pool errors persist)")
                if not sample_checks["pg_errors"]:
                    sample_failures.append(f"pg_error_log_count is {pg_err} (postgres errors persist)")

            elif target == "api-gateway":
                gw_avail = float(sample.get("gw_availability", 0.0))
                gw_5xx = float(sample.get("gw_http_5xx_rate", 0.0))

                sample_checks["gw_availability"] = (gw_avail >= 1.0)
                sample_checks["gw_5xx_rate"] = (gw_5xx <= max_5xx_ratio)

                if not sample_checks["gw_availability"]:
                    sample_failures.append(f"gw_availability is {gw_avail} (< 1.0)")
                if not sample_checks["gw_5xx_rate"]:
                    sample_failures.append(f"gw_http_5xx_rate is {gw_5xx} (> {max_5xx_ratio})")

            else:
                sample_checks["generic"] = True

            sample_passed = len(sample_failures) == 0 and all(sample_checks.values())

            sample_history.append({
                "sample_index": idx,
                "timestamp_utc": sample_time,
                "passed": sample_passed,
                "checks": sample_checks,
                "failures": sample_failures,
            })

            if sample_passed:
                consecutive_healthy += 1
                if consecutive_healthy >= consecutive_threshold:
                    t_end = time.perf_counter()
                    recovery_dur = round(t_end - t_start, 2)
                    return VerificationOutcome(
                        verification_id=verification_id,
                        action_id=action_result.action_id,
                        incident_id=action_result.incident_id,
                        status=VerificationStatus.SUCCESS,
                        verified_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                        recovery_duration_seconds=recovery_dur,
                        consecutive_healthy_samples=consecutive_healthy,
                        required_consecutive_samples=consecutive_threshold,
                        total_samples_evaluated=idx + 1,
                        is_verified=True,
                        measured_evidence={"consecutive_checks_passed": consecutive_healthy, "final_sample": sample},
                        sample_history=sample_history,
                        failure_reasons=[],
                    )
            else:
                consecutive_healthy = 0
                failure_reasons.extend(sample_failures)

        # Loop finished without achieving consecutive_threshold
        t_end = time.perf_counter()
        recovery_dur = round(t_end - t_start, 2)

        # If telemetry gaps were encountered and no success was reached:
        final_status = VerificationStatus.TIMED_OUT if telemetry_gap_encountered else VerificationStatus.FAILURE

        # If command exited 0 but health checks never satisfied consecutive healthy condition:
        if action_result.command_exit_code == 0 and not telemetry_gap_encountered:
            failure_reasons.append(
                "Command executed with exit code 0, but sustained service health criteria were NOT met."
            )

        return VerificationOutcome(
            verification_id=verification_id,
            action_id=action_result.action_id,
            incident_id=action_result.incident_id,
            status=final_status,
            verified_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            recovery_duration_seconds=recovery_dur,
            consecutive_healthy_samples=consecutive_healthy,
            required_consecutive_samples=consecutive_threshold,
            total_samples_evaluated=len(samples),
            is_verified=False,
            measured_evidence={"exit_code": action_result.command_exit_code, "consecutive_healthy": consecutive_healthy},
            sample_history=sample_history,
            failure_reasons=list(set(failure_reasons)),
        )

