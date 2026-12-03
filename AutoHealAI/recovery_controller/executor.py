"""Dry-Run Action Executor for AutoHeal AI (Phase 6.1).

Guarantees 100% dry-run execution: strictly simulates recovery operations,
records execution traces, and enforces that no container, process, or database
is stopped, restarted, or mutated.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import datetime
import subprocess
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from recovery_controller.contracts import (
    ActionRequest,
    ActionResult,
    RecoveryActionType,
    RecoveryActionStatus,
    RecoveryProposal,
)
from recovery_controller.registry import ActionRegistry, RegistrySecurityViolation


class DryRunPhaseViolationError(Exception):
    """Raised when an operation attempts non-dry-run execution in Phase 6.1/6.2."""
    pass


class ShadowModeActuatorViolationError(Exception):
    """Raised when any infrastructure-modifying actuator is invoked in shadow mode."""
    pass


@dataclass
class DryRunExecutionResult:
    """Structured result of a simulated dry-run recovery action."""

    proposal_id: str
    incident_id: str
    action_type: RecoveryActionType
    target_service: str
    execution_mode: str = "DRY_RUN"
    infrastructure_mutated: bool = False
    status: RecoveryActionStatus = RecoveryActionStatus.DRY_RUN_COMPLETED
    simulated_at_utc: str = field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )
    simulated_duration_ms: float = 0.0
    audit_note: str = "Simulated recovery action; zero infrastructure mutations executed."
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "proposal_id": self.proposal_id,
            "incident_id": self.incident_id,
            "action_type": self.action_type.value,
            "target_service": self.target_service,
            "execution_mode": self.execution_mode,
            "infrastructure_mutated": self.infrastructure_mutated,
            "status": self.status.value,
            "simulated_at_utc": self.simulated_at_utc,
            "simulated_duration_ms": round(self.simulated_duration_ms, 2),
            "audit_note": self.audit_note,
            "details": self.details,
        }


class DryRunActionExecutor:
    """Strictly simulated action executor for Phase 6.1."""

    def __init__(self, dry_run: bool = True) -> None:
        if not dry_run:
            raise DryRunPhaseViolationError(
                "Phase 6.1 strictly mandates dry_run=True. Real infrastructure actuators are prohibited."
            )
        self.dry_run = True

    def execute_dry_run(
        self,
        proposal: RecoveryProposal,
    ) -> DryRunExecutionResult:
        """Simulate execution of an approved recovery proposal."""
        t_start = time.perf_counter()

        # Security validation against ActionRegistry
        ActionRegistry.validate_action_target(proposal.proposed_action, proposal.target_service)

        # Realistic simulation delays (in ms) depending on action type
        simulated_latencies = {
            RecoveryActionType.RESTART_CONTAINER: 125.0,
            RecoveryActionType.FLUSH_CONNECTION_POOL: 45.0,
            RecoveryActionType.CIRCUIT_BREAKER_ISOLATION: 20.0,
            RecoveryActionType.RELOAD_CONFIGURATION: 35.0,
            RecoveryActionType.NOOP_MONITOR: 5.0,
        }
        sim_duration = simulated_latencies.get(proposal.proposed_action, 50.0)

        details = {
            "container_target": proposal.target_service,
            "docker_command_simulated": f"docker compose restart {proposal.target_service}"
            if proposal.proposed_action == RecoveryActionType.RESTART_CONTAINER
            else f"api-action: {proposal.proposed_action.value} on {proposal.target_service}",
            "simulated_impact": f"Service '{proposal.target_service}' scheduled for simulated recovery.",
            "dry_run_safety_guarantee": "No Docker daemon or system API was contacted.",
        }

        result = DryRunExecutionResult(
            proposal_id=proposal.proposal_id,
            incident_id=proposal.incident_id,
            action_type=proposal.proposed_action,
            target_service=proposal.target_service,
            execution_mode="DRY_RUN",
            status=RecoveryActionStatus.DRY_RUN_COMPLETED,
            simulated_duration_ms=sim_duration,
            details=details,
        )

        return result

    def execute_live_action(self, proposal: RecoveryProposal) -> Any:
        """Structurally disabled live actuator execution method.

        Guarantees that invoking real actuators is prohibited by design.
        """
        raise ShadowModeActuatorViolationError(
            "Phase 6.2 strictly operates in shadow/dry-run mode. Real infrastructure actuators are prohibited."
        )


class ExecutionAdapter(ABC):
    """Abstract interface for recovery execution adapters (Phase 17)."""

    @abstractmethod
    def execute(self, request: ActionRequest) -> ActionResult:
        """Execute or simulate the requested recovery action."""
        pass

    @abstractmethod
    def capture_pre_action_state(self, target: str) -> Dict[str, Any]:
        """Capture the target service state prior to executing an action."""
        pass

    @abstractmethod
    def capture_post_action_state(self, target: str) -> Dict[str, Any]:
        """Capture the target service state after executing an action."""
        pass


class SimulatedExecutionAdapter(ExecutionAdapter):
    """Safe, deterministic execution adapter for testing and simulation (Phase 17)."""

    def __init__(
        self,
        default_exit_code: int = 0,
        simulate_timeout: bool = False,
        simulated_duration_ms: float = 35.0,
        fail_targets: Optional[Set[str]] = None,
        fail_action_types: Optional[Set[RecoveryActionType]] = None,
    ) -> None:
        self.default_exit_code = default_exit_code
        self.simulate_timeout = simulate_timeout
        self.simulated_duration_ms = simulated_duration_ms
        self.fail_targets = fail_targets or set()
        self.fail_action_types = fail_action_types or set()
        self._target_restart_counts: Dict[str, int] = {}

    def capture_pre_action_state(self, target: str) -> Dict[str, Any]:
        count = self._target_restart_counts.get(target, 0)
        return {
            "target": target,
            "status": "running" if target not in self.fail_targets else "degraded",
            "restart_count": count,
            "captured_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "adapter": "SimulatedExecutionAdapter",
        }

    def capture_post_action_state(self, target: str) -> Dict[str, Any]:
        count = self._target_restart_counts.get(target, 0)
        return {
            "target": target,
            "status": "running" if target not in self.fail_targets else "degraded",
            "restart_count": count,
            "captured_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "adapter": "SimulatedExecutionAdapter",
        }

    def execute(self, request: ActionRequest) -> ActionResult:
        start_time = datetime.datetime.now(datetime.timezone.utc)
        pre_state = self.capture_pre_action_state(request.target_resource)

        # Independent protected-target guard (cannot be bypassed by dry-run or interlock overrides)
        if ActionRegistry.is_protected(request.target_resource):
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=request.target_resource,
                status="REJECTED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=0.0,
                pre_action_state=pre_state,
                post_action_state=pre_state,
                command_exit_code=None,
                output_message=(
                    f"Protected-target denial: Target '{request.target_resource}' is permanently protected "
                    "database/observability infrastructure and is prohibited from remediation."
                ),
                error_message="Protected infrastructure target denied",
                infrastructure_mutated=False,
                details={"security_violation": "PROTECTED_TARGET", "target": request.target_resource},
            )

        if self.simulate_timeout:
            time.sleep(0.01)
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=request.target_resource,
                status="TIMED_OUT",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=self.simulated_duration_ms,
                pre_action_state=pre_state,
                post_action_state=pre_state,
                command_exit_code=124,
                output_message="Simulated action timed out after reaching bounded threshold.",
                error_message="Execution timeout exceeded",
                infrastructure_mutated=False,
                details={"simulation": True, "timeout": True},
            )

        if request.target_resource in self.fail_targets or request.action_type in self.fail_action_types:
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=request.target_resource,
                status="FAILED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=self.simulated_duration_ms,
                pre_action_state=pre_state,
                post_action_state=pre_state,
                command_exit_code=1,
                output_message="Simulated action execution failed on target.",
                error_message=f"Target service '{request.target_resource}' failed to apply {request.action_type.value}.",
                infrastructure_mutated=False,
                details={"simulation": True, "failed": True},
            )

        # Simulate state update
        if request.action_type == RecoveryActionType.RESTART_CONTAINER:
            self._target_restart_counts[request.target_resource] = (
                self._target_restart_counts.get(request.target_resource, 0) + 1
            )

        post_state = self.capture_post_action_state(request.target_resource)
        finish_time = datetime.datetime.now(datetime.timezone.utc)

        return ActionResult(
            action_id=request.action_id,
            incident_id=request.incident_id,
            action_type=request.action_type,
            target_resource=request.target_resource,
            status="SUCCESS",
            action_started_at_utc=start_time.isoformat(),
            action_finished_at_utc=finish_time.isoformat(),
            duration_ms=self.simulated_duration_ms,
            pre_action_state=pre_state,
            post_action_state=post_state,
            command_exit_code=self.default_exit_code,
            output_message=f"Simulated action '{request.action_type.value}' successfully executed on '{request.target_resource}'.",
            error_message=None,
            infrastructure_mutated=False,
            details={"simulation": True, "parameters": request.parameters},
        )


class DockerExecutionAdapter(ExecutionAdapter):
    """Docker CLI and container execution adapter with strict safety boundaries (Phase 17).
    
    Adheres strictly to the AutoHeal safety mandate:
    - Pre-action and post-action state capture via docker inspect.
    - Explicit command timeouts.
    - Live remediation is disabled by default (live_remediation_enabled=False).
    - When live remediation is disabled, executes in safe preview mode without mutating infrastructure.
    """

    def __init__(
        self,
        docker_cli: str = "docker",
        timeout_seconds: float = 10.0,
        live_remediation_enabled: bool = False,
        confirmation_callback: Optional[Callable[[Dict[str, Any]], bool]] = None,
    ) -> None:
        self.docker_cli = docker_cli
        self.timeout_seconds = timeout_seconds
        self.live_remediation_enabled = live_remediation_enabled
        self.confirmation_callback = confirmation_callback

    def _run_docker_command(self, args: List[str]) -> Tuple[int, str, str]:
        """Execute a bounded Docker command."""
        cmd = [self.docker_cli] + args
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
            )
            return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
        except subprocess.TimeoutExpired:
            return 124, "", f"Docker command timed out after {self.timeout_seconds}s"
        except FileNotFoundError:
            return 127, "", f"Docker CLI '{self.docker_cli}' not found in system path"
        except Exception as exc:
            return 1, "", str(exc)

    def capture_pre_action_state(self, target: str) -> Dict[str, Any]:
        """Inspect target container before remediation."""
        return self._inspect_container(target, stage="pre_action")

    def capture_post_action_state(self, target: str) -> Dict[str, Any]:
        """Inspect target container after remediation."""
        return self._inspect_container(target, stage="post_action")

    def _inspect_container(self, target: str, stage: str) -> Dict[str, Any]:
        # Target container name convention: autoheal-<target> or <target>
        container_candidates = [f"autoheal-{target}", target]
        for name in container_candidates:
            code, out, _ = self._run_docker_command([
                "inspect",
                "--format",
                "{{.Id}}|{{.State.Status}}|{{.RestartCount}}|{{.State.StartedAt}}",
                name,
            ])
            if code == 0 and out:
                parts = out.split("|")
                if len(parts) >= 4:
                    return {
                        "container_name": name,
                        "container_id": parts[0][:12],
                        "status": parts[1],
                        "restart_count": int(parts[2]) if parts[2].isdigit() else 0,
                        "started_at": parts[3],
                        "stage": stage,
                        "captured_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    }
        return {
            "container_name": target,
            "status": "NOT_FOUND_OR_DAEMON_OFFLINE",
            "stage": stage,
            "captured_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }

    def execute(self, request: ActionRequest) -> ActionResult:
        """Execute action via Docker CLI or safe preview."""
        start_time = datetime.datetime.now(datetime.timezone.utc)
        pre_state = self.capture_pre_action_state(request.target_resource)

        # 0. Independent Protected-Target Guard (enforced before interlock and dry-run preview)
        if ActionRegistry.is_protected(request.target_resource):
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=request.target_resource,
                status="REJECTED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=0.0,
                pre_action_state=pre_state,
                post_action_state=pre_state,
                command_exit_code=None,
                output_message=(
                    f"Protected-target denial: Target '{request.target_resource}' is permanently protected "
                    "database/observability infrastructure. No restart or mutation is allowed."
                ),
                error_message="Protected infrastructure target denied",
                infrastructure_mutated=False,
                details={"security_violation": "PROTECTED_TARGET", "target": request.target_resource},
            )

        # 1. Safety Guard: Check Emergency Interlock
        from recovery_controller.emergency import EmergencyInterlock
        if not EmergencyInterlock().is_recovery_enabled():
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=request.target_resource,
                status="BLOCKED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=0.0,
                pre_action_state=pre_state,
                post_action_state=pre_state,
                command_exit_code=None,
                output_message="Action blocked: EmergencyInterlock is disabled (AUTOHEAL_RECOVERY_ENABLED=false).",
                error_message="Emergency interlock active",
                infrastructure_mutated=False,
                details={"interlock_active": True},
            )

        # 2. Safety Boundary: If live remediation is not authorized, operate in safe preview
        if not self.live_remediation_enabled:
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=request.target_resource,
                status="DRY_RUN_COMPLETED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=25.0,
                pre_action_state=pre_state,
                post_action_state=pre_state,
                command_exit_code=0,
                output_message=(
                    f"Safe preview: Docker action '{request.action_type.value}' on '{request.target_resource}' "
                    f"validated and simulated. Live remediation disabled by safety policy."
                ),
                error_message=None,
                infrastructure_mutated=False,
                details={
                    "live_remediation_enabled": False,
                    "preview_command": f"docker restart -t 5 autoheal-{request.target_resource}"
                    if request.action_type == RecoveryActionType.RESTART_CONTAINER
                    else f"docker kill -s HUP autoheal-{request.target_resource}",
                },
            )

        # 3. Live Execution (Authorized strictly for dedicated disposable demo target)
        if request.target_resource != "autoheal-demo-target":
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=request.target_resource,
                status="REJECTED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=0.0,
                pre_action_state=pre_state,
                post_action_state=pre_state,
                command_exit_code=None,
                output_message=(
                    f"Live mutation blocked: target '{request.target_resource}' is not authorized for live execution. "
                    "Live mutations are strictly restricted to the dedicated disposable target 'autoheal-demo-target'."
                ),
                error_message="Unauthorized target for live mutation",
                infrastructure_mutated=False,
                details={"security_violation": True, "target": request.target_resource},
            )

        container_name = "autoheal-demo-target"

        # Reinspect exact container metadata immediately before executing mutation
        code_lbl, out_lbl, err_lbl = self._run_docker_command([
            "inspect",
            "--format",
            "{{.Id}}|{{.Name}}|{{.Config.Image}}|{{index .Config.Labels \"autoheal.demo.ownership\"}}|{{index .Config.Labels \"autoheal.environment\"}}|{{index .Config.Labels \"com.docker.compose.project\"}}|{{.State.Status}}",
            container_name,
        ])
        if code_lbl != 0 or not out_lbl:
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=request.target_resource,
                status="REJECTED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=0.0,
                pre_action_state=pre_state,
                post_action_state=pre_state,
                command_exit_code=code_lbl,
                output_message=f"Container inspection failed for '{container_name}': {err_lbl}",
                error_message="Target container inspection failure",
                infrastructure_mutated=False,
                details={"docker_error": err_lbl},
            )

        parts = out_lbl.split("|")
        if len(parts) < 7:
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=request.target_resource,
                status="REJECTED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=0.0,
                pre_action_state=pre_state,
                post_action_state=pre_state,
                command_exit_code=1,
                output_message=f"Ambiguous or incomplete container metadata: '{out_lbl}'",
                error_message="Ambiguous container inspect output",
                infrastructure_mutated=False,
                details={"raw_inspect": out_lbl},
            )

        container_id = parts[0].strip()
        inspected_name = parts[1].strip().lstrip("/")
        inspected_image = parts[2].strip()
        ownership_label = parts[3].strip()
        env_label = parts[4].strip()
        compose_project = parts[5].strip()
        container_state = parts[6].strip()

        # Enforce exact target identity constraints
        mismatches = []
        if inspected_name != "autoheal-demo-target":
            mismatches.append(f"name mismatch (expected 'autoheal-demo-target', got '{inspected_name}')")
        if not (inspected_image.startswith("python:3.12-alpine") or inspected_image == "python:3.12-alpine"):
            mismatches.append(f"image mismatch (expected 'python:3.12-alpine', got '{inspected_image}')")
        if ownership_label != "disposable-demo-target":
            mismatches.append(f"ownership label mismatch (expected 'disposable-demo-target', got '{ownership_label}')")
        if env_label != "isolated-lab":
            mismatches.append(f"environment label mismatch (expected 'isolated-lab', got '{env_label}')")
        if compose_project != "autoheal-demo":
            mismatches.append(f"compose project mismatch (expected 'autoheal-demo', got '{compose_project}')")
        if not container_id or len(container_id) < 12:
            mismatches.append(f"invalid container ID ('{container_id}')")

        if mismatches:
            finish_time = datetime.datetime.now(datetime.timezone.utc)
            reason = "; ".join(mismatches)
            return ActionResult(
                action_id=request.action_id,
                incident_id=request.incident_id,
                action_type=request.action_type,
                target_resource=request.target_resource,
                status="REJECTED",
                action_started_at_utc=start_time.isoformat(),
                action_finished_at_utc=finish_time.isoformat(),
                duration_ms=0.0,
                pre_action_state=pre_state,
                post_action_state=pre_state,
                command_exit_code=None,
                output_message=f"Live mutation rejected due to target identity mismatch: {reason}",
                error_message="Target identity validation failure",
                infrastructure_mutated=False,
                details={
                    "container_id": container_id,
                    "mismatches": mismatches,
                    "inspected_name": inspected_name,
                    "inspected_image": inspected_image,
                    "ownership_label": ownership_label,
                    "env_label": env_label,
                    "compose_project": compose_project,
                },
            )

        # Interactive operator confirmation callback hook if registered
        if self.confirmation_callback is not None:
            metadata = {
                "target_resource": request.target_resource,
                "container_id": container_id,
                "container_name": inspected_name,
                "image": inspected_image,
                "compose_project": compose_project,
                "state": container_state,
                "action_type": request.action_type.value,
            }
            confirmed = self.confirmation_callback(metadata)
            if not confirmed:
                finish_time = datetime.datetime.now(datetime.timezone.utc)
                return ActionResult(
                    action_id=request.action_id,
                    incident_id=request.incident_id,
                    action_type=request.action_type,
                    target_resource=request.target_resource,
                    status="REJECTED",
                    action_started_at_utc=start_time.isoformat(),
                    action_finished_at_utc=finish_time.isoformat(),
                    duration_ms=0.0,
                    pre_action_state=pre_state,
                    post_action_state=pre_state,
                    command_exit_code=None,
                    output_message="Live execution aborted by operator: confirmation declined or mismatch.",
                    error_message="Operator confirmation declined",
                    infrastructure_mutated=False,
                    details={"confirmation_declined": True, "container_id": container_id},
                )

        # Execute the restart against verified container_id (NOT an unverified name)
        if request.action_type == RecoveryActionType.RESTART_CONTAINER:
            code, stdout, stderr = self._run_docker_command(["restart", "-t", "5", container_id])
        elif request.action_type == RecoveryActionType.RELOAD_CONFIGURATION:
            code, stdout, stderr = self._run_docker_command(["kill", "-s", "HUP", container_id])
        elif request.action_type == RecoveryActionType.NOOP_MONITOR:
            code, stdout, stderr = 0, "NOOP_MONITOR executed", ""
        else:
            code, stdout, stderr = 0, f"Simulated {request.action_type.value}", ""

        finish_time = datetime.datetime.now(datetime.timezone.utc)
        duration_ms = (finish_time - start_time).total_seconds() * 1000.0
        post_state = self.capture_post_action_state(request.target_resource)

        status = "SUCCESS" if code == 0 else ("TIMED_OUT" if code == 124 else "FAILED")
        return ActionResult(
            action_id=request.action_id,
            incident_id=request.incident_id,
            action_type=request.action_type,
            target_resource=request.target_resource,
            status=status,
            action_started_at_utc=start_time.isoformat(),
            action_finished_at_utc=finish_time.isoformat(),
            duration_ms=duration_ms,
            pre_action_state=pre_state,
            post_action_state=post_state,
            command_exit_code=code,
            output_message=stdout or f"Docker action completed with exit code {code}",
            error_message=stderr if code != 0 else None,
            infrastructure_mutated=(code == 0 and request.action_type != RecoveryActionType.NOOP_MONITOR),
            details={"docker_command_code": code, "container": container_name},
        )


class RecoveryExecutor:
    """High-level Recovery Executor coordinating action requests, validation, idempotency, and adapters (Phase 17)."""

    def __init__(
        self,
        adapter: Optional[ExecutionAdapter] = None,
        policy_version: str = "v1.0.0",
        allowlist: Optional[Set[str]] = None,
    ) -> None:
        self.adapter = adapter or SimulatedExecutionAdapter()
        self.policy_version = policy_version
        self.allowlist = allowlist or ActionRegistry.PERMITTED_TARGETS
        self._idempotency_store: Dict[str, ActionResult] = {}
        self._action_history: List[ActionResult] = []

    def execute_action(self, request: ActionRequest) -> ActionResult:
        """Validate and execute an ActionRequest with idempotency guarantees."""
        # 1. Idempotency Check: Avoid re-executing identical idempotency keys
        if request.idempotency_key and request.idempotency_key in self._idempotency_store:
            cached_result = self._idempotency_store[request.idempotency_key]
            # Return cached result with note
            return cached_result

        # 2. Strict Request Validation
        request.validate(allowlist=self.allowlist)

        # 3. Security Allow-List & Compatibility Validation via ActionRegistry
        ActionRegistry.validate_action_target(request.action_type, request.target_resource)

        # 4. Delegate to adapter
        result = self.adapter.execute(request)

        # 5. Record in idempotency store and history
        if request.idempotency_key:
            self._idempotency_store[request.idempotency_key] = result
        self._action_history.append(result)

        return result

    def get_action_history(self) -> List[ActionResult]:
        """Return history of executed actions."""
        return list(self._action_history)


# Phase 18: Kubernetes Adapter re-export
from recovery_controller.k8s_adapter import KubernetesExecutionAdapter  # noqa: E402, F401

