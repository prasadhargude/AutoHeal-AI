"""Kubernetes Execution Adapter for AutoHeal AI (Phase 18).

Integrates the AutoHeal AI recovery framework with Kubernetes/Minikube resources
in the dedicated 'autoheal-lab' test namespace behind the standard ExecutionAdapter interface.

Key Architectural Guarantees:
1. Strict namespace confinement: operations are restricted exclusively to 'autoheal-lab'.
   Targeting 'default', 'kube-system', or external namespaces is strictly rejected.
2. Least-privilege RBAC alignment: requires only namespace-scoped Role permissions.
3. Explicit typed operations: restart rollout, rollback to known-good revision, bounded scale.
4. Pre-action and post-action state capture (revisions, replicas, conditions, pod events).
5. Default safe boundary: live remediation is disabled by default (live_remediation_enabled=False).
   Operates in safe preview/dry-run mode unless explicitly enabled.
6. Fail-closed error handling: returns structured FAILED or TIMED_OUT on RBAC denial,
   missing resources, invalid revisions, or rollout timeouts.
"""

from __future__ import annotations

import datetime
import json
import re
import subprocess
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from recovery_controller.contracts import (
    ActionRequest,
    ActionResult,
    RecoveryActionType,
)
from recovery_controller.emergency import EmergencyInterlock
from recovery_controller.executor import ExecutionAdapter
from recovery_controller.registry import ActionRegistry, RegistrySecurityViolation


class KubernetesExecutionAdapter(ExecutionAdapter):
    """Kubernetes cluster and Minikube execution adapter (Phase 18)."""

    DEFAULT_NAMESPACE = "autoheal-lab"
    DEFAULT_CONTEXT = "minikube"
    ALLOWED_DEPLOYMENTS: Set[str] = {"web-service", "ai-service", "api-gateway"}
    DEFAULT_TRUSTED_REVISIONS: Dict[str, Set[int]] = {
        "web-service": {1, 2},
        "ai-service": {1},
        "api-gateway": {1},
    }

    def __init__(
        self,
        namespace: str = DEFAULT_NAMESPACE,
        approved_context: str = DEFAULT_CONTEXT,
        kubectl_cli: str = "kubectl",
        timeout_seconds: float = 15.0,
        live_remediation_enabled: bool = False,
        min_replicas: int = 1,
        max_replicas: int = 5,
        allowed_deployments: Optional[Set[str]] = None,
        allowlist: Optional[Set[str]] = None,
        trusted_revisions: Optional[Dict[str, Set[int]]] = None,
        knowledge_base: Optional[Any] = None,
        custom_command_runner: Optional[Callable[..., Tuple[int, str, str]]] = None,
    ) -> None:
        self.namespace = namespace
        self.approved_context = approved_context
        self.kubectl_cli = kubectl_cli
        self.timeout_seconds = timeout_seconds
        self.live_remediation_enabled = live_remediation_enabled
        self.min_replicas = min_replicas
        self.max_replicas = max_replicas
        self.allowed_deployments = allowlist or allowed_deployments or set(self.ALLOWED_DEPLOYMENTS)
        self.trusted_revisions = {k: set(v) for k, v in (trusted_revisions or self.DEFAULT_TRUSTED_REVISIONS).items()}
        self.knowledge_base = knowledge_base
        self._custom_command_runner = custom_command_runner

        # State tracking for simulation/mocking when custom_command_runner is provided
        self._simulated_deployment_states: Dict[str, Dict[str, Any]] = {
            "web-service": {"replicas": 2, "revision": 3, "generation": 3, "status": "Available"},
            "ai-service": {"replicas": 1, "revision": 2, "generation": 2, "status": "Available"},
            "api-gateway": {"replicas": 1, "revision": 2, "generation": 2, "status": "Available"},
        }

    def _run_kubectl(self, args: List[str]) -> Tuple[int, str, str]:
        """Execute a bounded kubectl command or invoke custom runner for testing."""
        if self._custom_command_runner:
            try:
                return self._custom_command_runner(args, self.timeout_seconds)
            except TypeError:
                return self._custom_command_runner(args)

        final_args = list(args)
        if self.approved_context and "--context" not in final_args and not (final_args and final_args[0] == "config"):
            final_args = ["--context", self.approved_context] + final_args

        cmd = [self.kubectl_cli] + final_args
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
            )
            return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
        except subprocess.TimeoutExpired:
            return 124, "", f"Kubectl command timed out after {self.timeout_seconds}s"
        except FileNotFoundError:
            return 127, "", f"Kubectl CLI '{self.kubectl_cli}' not found in system PATH"
        except Exception as exc:
            return 1, "", str(exc)

    def validate_known_good_revision(
        self, target: str, revision: Any, request_params: Dict[str, Any]
    ) -> Tuple[bool, str, str]:
        """Validate requested rollback revision against explicit trusted known-good sources."""
        if revision is None:
            return (
                False,
                "Missing revision parameter: ROLLBACK_DEPLOYMENT requires an explicit 'to_revision'.",
                "MISSING_REVISION",
            )
        if not isinstance(revision, int) or revision <= 0:
            return (
                False,
                f"Ambiguous or invalid revision: Revision must be a positive integer, got: {revision}.",
                "INVALID_REVISION_FORMAT",
            )

        # 1. Check adapter trusted revisions registry
        trusted = set(self.trusted_revisions.get(target, set()))

        # 2. Check explicit policy-approved revisions passed in parameters
        if "approved_revisions" in request_params and isinstance(request_params["approved_revisions"], (list, set, tuple)):
            trusted.update(request_params["approved_revisions"])
        if "policy_approved_revision" in request_params and isinstance(request_params["policy_approved_revision"], int):
            trusted.add(request_params["policy_approved_revision"])

        # 3. Check Knowledge Base for verified deployment states if available
        if self.knowledge_base and hasattr(self.knowledge_base, "_records"):
            for rec in self.knowledge_base._records:
                payload = getattr(rec, "payload", {})
                if payload.get("target_resource") == target:
                    verif = payload.get("verification", {})
                    if verif.get("status") == "SUCCESS" and "revision" in payload.get("post_action_state", {}):
                        rev_val = payload["post_action_state"]["revision"]
                        if isinstance(rev_val, int):
                            trusted.add(rev_val)

        if revision not in trusted:
            return (
                False,
                (
                    f"Unapproved revision: Revision {revision} for deployment '{target}' is not in the "
                    f"trusted source of known-good revisions {sorted(trusted)}. Rejecting unverified rollback "
                    f"to prevent cascading failures."
                ),
                "UNAPPROVED_REVISION",
            )

        return True, f"Revision {revision} is a verified known-good revision.", "APPROVED"

    def capture_pre_action_state(self, target: str) -> Dict[str, Any]:
        """Inspect target Deployment prior to remediation."""
        return self._inspect_deployment(target, stage="pre_action")

    def capture_post_action_state(self, target: str) -> Dict[str, Any]:
        """Inspect target Deployment after remediation."""
        return self._inspect_deployment(target, stage="post_action")

    def _inspect_deployment(self, target: str, stage: str) -> Dict[str, Any]:
        """Query deployment status, replicas, conditions, and Pod events."""
        # Check simulation state if running with custom runner or when live remediation is disabled
        if (not self.live_remediation_enabled) or (self._custom_command_runner and target in self._simulated_deployment_states):
            st = self._simulated_deployment_states.get(target, {"replicas": 1, "revision": 1, "generation": 1, "status": "Available"})
            events_list = [f"Pod event: deployment {target} scaled/ready in {self.namespace}"]
            return {
                "deployment": target,
                "target": target,
                "namespace": self.namespace,
                "stage": stage,
                "replicas": st.get("replicas", 1),
                "ready_replicas": st.get("replicas", 1),
                "revision": st.get("revision", 1),
                "generation": st.get("generation", 1),
                "status": st.get("status", "Available"),
                "conditions": [{"type": "Available", "status": "True"}, {"type": "Progressing", "status": "True"}],
                "pod_events": events_list,
                "events": events_list,
                "captured_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            }

        code, stdout, stderr = self._run_kubectl([
            "get",
            f"deployment/{target}",
            "-n",
            self.namespace,
            "-o",
            "json",
        ])
        if code == 0 and stdout:
            try:
                data = json.loads(stdout)
                spec = data.get("spec", {})
                status = data.get("status", {})
                metadata = data.get("metadata", {})
                annotations = metadata.get("annotations", {})
                revision = annotations.get("deployment.kubernetes.io/revision", "1")

                # Collect recent pod events
                _, event_out, _ = self._run_kubectl([
                    "get",
                    "events",
                    "-n",
                    self.namespace,
                    "--field-selector",
                    f"involvedObject.name={target}",
                    "--sort-by=.metadata.creationTimestamp",
                ])

                events_list = event_out.splitlines()[-5:] if event_out else []
                return {
                    "deployment": target,
                    "target": target,
                    "namespace": self.namespace,
                    "stage": stage,
                    "replicas": spec.get("replicas", 1),
                    "ready_replicas": status.get("readyReplicas", 0),
                    "updated_replicas": status.get("updatedReplicas", 0),
                    "available_replicas": status.get("availableReplicas", 0),
                    "generation": metadata.get("generation", 1),
                    "revision": int(revision) if revision.isdigit() else 1,
                    "conditions": status.get("conditions", []),
                    "pod_events": events_list,
                    "events": events_list,
                    "captured_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                }
            except Exception:
                pass

        return {
            "deployment": target,
            "namespace": self.namespace,
            "stage": stage,
            "status": "NOT_FOUND_OR_CLUSTER_UNAVAILABLE",
            "error": stderr or "Cluster inspection failed",
            "captured_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }

    def execute(self, request: ActionRequest) -> ActionResult:
        """Validate and execute action against the target Kubernetes deployment."""
        start_time = datetime.datetime.now(datetime.timezone.utc)
        target = request.target_resource

        # 1. Independent Protected-Target Guard (database & observability infrastructure always denied)
        if ActionRegistry.is_protected(target):
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=target,
                status="REJECTED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=0.0,
                command_exit_code=None,
                output_message=(
                    f"Protected-target denial: Target '{target}' is permanently protected "
                    "database/observability infrastructure. Restart, rollback, and scale are prohibited."
                ),
                error_message="Protected infrastructure target denied",
                infrastructure_mutated=False,
                details={"security_violation": "PROTECTED_TARGET", "target": target},
            )

        # 1A. Context Configuration Check
        if not self.approved_context or not isinstance(self.approved_context, str) or not self.approved_context.strip():
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=target,
                status="FAILED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=0.0,
                command_exit_code=1,
                output_message="",
                error_message="Configuration error: Approved Kubernetes context is not configured or empty. Execution aborted.",
                infrastructure_mutated=False,
                details={"security_violation": "MISSING_KUBERNETES_CONTEXT"},
            )

        # 1B. Request Context Parameter Validation
        req_context = request.parameters.get("context")
        if req_context is not None and req_context != self.approved_context:
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=target,
                status="FAILED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=0.0,
                command_exit_code=1,
                output_message="",
                error_message=(
                    f"Security violation: Target context '{req_context}' does not match "
                    f"approved context '{self.approved_context}'. Execution is restricted exclusively to '{self.approved_context}'."
                ),
                infrastructure_mutated=False,
                details={"security_violation": "CONTEXT_BOUNDARY_BREACH", "requested_context": req_context, "approved_context": self.approved_context},
            )

        # 1C. Strict Namespace Confinement Check
        target_ns = request.parameters.get("namespace", self.namespace)
        if target_ns != self.namespace:
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=target,
                status="FAILED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=0.0,
                command_exit_code=1,
                output_message="",
                error_message=(
                    f"Namespace policy violation: Target namespace '{target_ns}' violates isolation boundary. "
                    f"Execution is restricted exclusively to '{self.namespace}'."
                ),
                infrastructure_mutated=False,
                details={"security_violation": "NAMESPACE_BOUNDARY_BREACH", "requested_namespace": target_ns},
            )

        # 1D. Deployment Target Allowlist Validation
        if target not in self.allowed_deployments:
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=target,
                status="FAILED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=0.0,
                command_exit_code=1,
                output_message="",
                error_message=(
                    f"Target deployment violation: Deployment target '{target}' is not in authorized Kubernetes allowlist: "
                    f"{sorted(self.allowed_deployments)}."
                ),
                infrastructure_mutated=False,
                details={"security_violation": "UNAUTHORIZED_DEPLOYMENT_TARGET", "target": target},
            )

        # 1E. Emergency Interlock Check
        if not EmergencyInterlock().is_recovery_enabled():
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=target,
                status="BLOCKED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=0.0,
                command_exit_code=None,
                output_message="Action blocked: EmergencyInterlock is disabled (AUTOHEAL_RECOVERY_ENABLED=false).",
                error_message="Emergency interlock active",
                infrastructure_mutated=False,
                details={"interlock_active": True},
            )

        pre_state = self.capture_pre_action_state(target)

        # 4. Action-Specific Parameter Validation
        action_type = request.action_type

        # Scaling: validate replica bounds
        if action_type == RecoveryActionType.SCALE_DEPLOYMENT:
            replicas = request.parameters.get("replicas")
            if replicas is None or not isinstance(replicas, int):
                finish_time = datetime.datetime.now(datetime.timezone.utc)
                return ActionResult(
                    action_id=request.action_id,
                    incident_id=request.incident_id,
                    action_type=action_type,
                    target_resource=target,
                    status="FAILED",
                    action_started_at_utc=start_time.isoformat(),
                    action_finished_at_utc=finish_time.isoformat(),
                    duration_ms=0.0,
                    pre_action_state=pre_state,
                    post_action_state=pre_state,
                    command_exit_code=1,
                    output_message="",
                    error_message=f"Invalid replicas parameter: SCALE_DEPLOYMENT requires an integer 'replicas' parameter, got: {replicas}",
                    infrastructure_mutated=False,
                    details={"invalid_parameter": "replicas"},
                )

            if replicas < self.min_replicas or replicas > self.max_replicas:
                finish_time = datetime.datetime.now(datetime.timezone.utc)
                return ActionResult(
                    action_id=request.action_id,
                    incident_id=request.incident_id,
                    action_type=action_type,
                    target_resource=target,
                    status="FAILED",
                    action_started_at_utc=start_time.isoformat(),
                    action_finished_at_utc=finish_time.isoformat(),
                    duration_ms=0.0,
                    pre_action_state=pre_state,
                    post_action_state=pre_state,
                    command_exit_code=1,
                    output_message="",
                    error_message=(
                        f"Invalid replicas parameter: Requested replicas ({replicas}) exceeds permitted range "
                        f"[{self.min_replicas}, {self.max_replicas}]."
                    ),
                    infrastructure_mutated=False,
                    details={"replicas_requested": replicas, "min": self.min_replicas, "max": self.max_replicas},
                )

        # Rollback: validate known-good revision against trusted source
        elif action_type == RecoveryActionType.ROLLBACK_DEPLOYMENT:
            to_revision = request.parameters.get("to_revision")
            is_valid, reason, violation_type = self.validate_known_good_revision(
                target, to_revision, request.parameters
            )
            if not is_valid:
                finish_time = datetime.datetime.now(datetime.timezone.utc)
                return ActionResult(
                    action_id=request.action_id,
                    incident_id=request.incident_id,
                    action_type=action_type,
                    target_resource=target,
                    status="FAILED",
                    action_started_at_utc=start_time.isoformat(),
                    action_finished_at_utc=finish_time.isoformat(),
                    duration_ms=0.0,
                    pre_action_state=pre_state,
                    post_action_state=pre_state,
                    command_exit_code=1,
                    output_message="",
                    error_message=reason,
                    infrastructure_mutated=False,
                    details={"invalid_parameter": "to_revision", "violation_type": violation_type, "target": target, "to_revision": to_revision},
                )

        # 5. Default Safe Boundary: Dry-Run / Preview Mode
        if not self.live_remediation_enabled:
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            sim_cmd = (
                f"kubectl rollout restart deployment/{target} -n {self.namespace}"
                if action_type in (RecoveryActionType.RESTART_DEPLOYMENT, RecoveryActionType.RESTART_CONTAINER)
                else f"kubectl rollout undo deployment/{target} -n {self.namespace} --to-revision={request.parameters.get('to_revision')}"
                if action_type == RecoveryActionType.ROLLBACK_DEPLOYMENT
                else f"kubectl scale deployment/{target} -n {self.namespace} --replicas={request.parameters.get('replicas')}"
                if action_type == RecoveryActionType.SCALE_DEPLOYMENT
                else f"kubectl get deployment/{target} -n {self.namespace}"
            )
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=action_type,
                target_resource=target,
                status="DRY_RUN_COMPLETED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=25.0,
                pre_action_state=pre_state,
                post_action_state=pre_state,
                command_exit_code=0,
                output_message=(
                    f"Safe preview: Kubernetes action '{action_type.value}' on deployment/{target} "
                    f"in namespace '{self.namespace}' simulated successfully. Live cluster remediation disabled."
                ),
                error_message=None,
                infrastructure_mutated=False,
                details={
                    "live_remediation_enabled": False,
                    "preview_mode": True,
                    "preview_command": sim_cmd,
                    "namespace": self.namespace,
                },
            )

        # 6. Active Context Verification before live cluster mutation (Fail closed if context cannot be verified)
        ctx_code, ctx_out, ctx_err = self._run_kubectl(["config", "current-context"])
        if ctx_code != 0:
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=target,
                status="FAILED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=0.0,
                command_exit_code=ctx_code,
                output_message="",
                error_message=f"Context verification failed: Unable to verify current Kubernetes context: {ctx_err or 'CLI error'}",
                infrastructure_mutated=False,
                details={"security_violation": "CONTEXT_VERIFICATION_FAILED"},
            )
        if ctx_out.strip() != self.approved_context:
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=target,
                status="FAILED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=0.0,
                command_exit_code=1,
                output_message="",
                error_message=f"Context verification failed: Current context is '{ctx_out.strip()}', expected approved context '{self.approved_context}'.",
                infrastructure_mutated=False,
                details={"security_violation": "CONTEXT_MISMATCH", "current_context": ctx_out.strip(), "approved_context": self.approved_context},
            )

        # 7. Live Cluster Execution (Authorized in dedicated test lab namespace)
        code = 0
        stdout = ""
        stderr = ""

        if action_type in (RecoveryActionType.RESTART_DEPLOYMENT, RecoveryActionType.RESTART_CONTAINER):
            code, stdout, stderr = self._run_kubectl([
                "rollout", "restart", f"deployment/{target}", "-n", self.namespace
            ])
            if code == 0:
                # Watch rollout status
                code, watch_out, watch_err = self._run_kubectl([
                    "rollout", "status", f"deployment/{target}", "-n", self.namespace,
                    f"--timeout={int(self.timeout_seconds)}s"
                ])
                stdout += f"\n{watch_out}"
                if code != 0:
                    stderr += f"\n{watch_err}"

        elif action_type == RecoveryActionType.ROLLBACK_DEPLOYMENT:
            rev = request.parameters["to_revision"]
            code, stdout, stderr = self._run_kubectl([
                "rollout", "undo", f"deployment/{target}", "-n", self.namespace,
                f"--to-revision={rev}"
            ])
            if code == 0:
                code, watch_out, watch_err = self._run_kubectl([
                    "rollout", "status", f"deployment/{target}", "-n", self.namespace,
                    f"--timeout={int(self.timeout_seconds)}s"
                ])
                stdout += f"\n{watch_out}"
                if code != 0:
                    stderr += f"\n{watch_err}"

        elif action_type == RecoveryActionType.SCALE_DEPLOYMENT:
            reps = request.parameters["replicas"]
            code, stdout, stderr = self._run_kubectl([
                "scale", f"deployment/{target}", "-n", self.namespace,
                f"--replicas={reps}"
            ])
            if code == 0:
                code, watch_out, watch_err = self._run_kubectl([
                    "rollout", "status", f"deployment/{target}", "-n", self.namespace,
                    f"--timeout={int(self.timeout_seconds)}s"
                ])
                stdout += f"\n{watch_out}"
                if code != 0:
                    stderr += f"\n{watch_err}"

        elif action_type == RecoveryActionType.NOOP_MONITOR:
            code, stdout, stderr = 0, "NOOP_MONITOR: cluster state observed", ""

        else:
            code, stdout, stderr = 1, "", f"Unsupported action type: {action_type.value}"

        finish_time = datetime.datetime.now(datetime.timezone.utc)
        duration_ms = (finish_time - start_time).total_seconds() * 1000.0
        post_state = self.capture_post_action_state(target)

        # Handle status classification
        if code == 0:
            status = "SUCCESS"
        elif code == 124:
            status = "TIMED_OUT"
        else:
            status = "FAILED"

        # Check for RBAC permission error messages
        if "forbidden" in stderr.lower() or "unauthorized" in stderr.lower():
            status = "FAILED"
            stderr = f"Insufficient RBAC permissions in namespace '{self.namespace}': {stderr}"

        return ActionResult(
            action_id=request.action_id,
            incident_id=request.incident_id,
            action_type=action_type,
            target_resource=target,
            status=status,
            action_started_at_utc=start_time.isoformat(),
            action_finished_at_utc=finish_time.isoformat(),
            duration_ms=duration_ms,
            pre_action_state=pre_state,
            post_action_state=post_state,
            command_exit_code=code,
            output_message=stdout.strip() or f"Kubernetes operation completed with exit code {code}",
            error_message=stderr.strip() if code != 0 else None,
            infrastructure_mutated=(code == 0 and action_type != RecoveryActionType.NOOP_MONITOR),
            details={
                "namespace": self.namespace,
                "deployment": target,
                "command_exit_code": code,
                "parameters": request.parameters,
                **request.parameters,
            },
        )
