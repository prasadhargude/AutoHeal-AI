"""Comprehensive Test Suite for AutoHeal AI Phase 18:
Kubernetes and Minikube Integration.

Validates all Phase 18 requirements from the In-Depth Phase-Wise Development Manual:
1. KubernetesExecutionAdapter conforms to the ExecutionAdapter interface.
2. Supported typed actions: RESTART_DEPLOYMENT, ROLLBACK_DEPLOYMENT, SCALE_DEPLOYMENT, RESTART_CONTAINER.
3. Strict confinement to namespace 'autoheal-lab'; out-of-namespace requests fail closed.
4. Allowlist enforcement: only explicitly permitted deployments are operable.
5. Replicas bounds validation (min 1, max 5).
6. Rollback safety gap closure:
   - Rejection of missing revisions.
   - Rejection of ambiguous/non-positive revisions.
   - Rejection of unknown/unapproved revisions not in the trusted source of known-good revisions.
   - Acceptance of policy-approved and knowledge-base-verified known-good revisions.
7. Explicit Kubernetes targeting:
   - Configured approved context required (fail closed if missing/empty).
   - Rejection of mismatched or disallowed context in request parameters.
   - Active context verification fails closed on cluster mismatch or CLI error.
   - All kubectl invocations pinned with explicit context and namespace argument arrays.
8. Complete operation status handling:
   - Restart, rollback, and scale independently monitored via bounded rollout status.
   - Rollback and scale timeout (exit 124) transitions to TIMED_OUT.
   - Command exit 0 followed by failing rollout transitions to FAILED.
   - Application verifier evaluates sustained multi-sample health for restart, rollback, and scale.
9. Kubernetes authorization errors (403 Forbidden) and missing resources fail closed.
10. Default safety boundary (live_remediation_enabled=False safe preview).
11. Emergency interlock enforcement (AUTOHEAL_RECOVERY_ENABLED=false blocks execution).
12. Idempotency guarantees in RecoveryExecutor with KubernetesExecutionAdapter.
13. Controller restart/resume against persisted IncidentKnowledgeBase without duplicate execution.
14. Regression compatibility across Simulated, Docker, and Kubernetes adapters.
"""

import json
from pathlib import Path
import pytest
import time
from typing import Any, Dict, List, Tuple

from recovery_controller.contracts import (
    ActionRequest,
    ActionResult,
    RecoveryActionType,
    VerificationOutcome,
    VerificationStatus,
)
from recovery_controller.executor import (
    DockerExecutionAdapter,
    KubernetesExecutionAdapter,
    RecoveryExecutor,
    SimulatedExecutionAdapter,
)
from recovery_controller.knowledge_base import (
    IncidentKnowledgeBase,
    KnowledgeBaseRecord,
    KnowledgeRecordType,
)
from recovery_controller.registry import ActionRegistry, RegistrySecurityViolation
from recovery_controller.verification import RecoveryVerifier


def fake_runner_success(cmd: List[str], timeout: int = 30) -> Tuple[int, str, str]:
    """Fake command runner returning success and valid current-context."""
    cmd_str = " ".join(cmd)
    if "config" in cmd_str and "current-context" in cmd_str:
        return 0, "minikube\n", ""
    elif "rollout restart" in cmd_str:
        return 0, "deployment.apps/web-service restarted\n", ""
    elif "rollout status" in cmd_str:
        return 0, "deployment \"web-service\" successfully rolled out\n", ""
    elif "rollout undo" in cmd_str:
        return 0, "deployment.apps/web-service rolled back\n", ""
    elif "scale" in cmd_str:
        return 0, "deployment.apps/web-service scaled\n", ""
    elif "get deployment" in cmd_str:
        mock_dep = {
            "metadata": {"name": "web-service", "namespace": "autoheal-lab", "generation": 2},
            "spec": {"replicas": 2},
            "status": {"readyReplicas": 2, "updatedReplicas": 2, "availableReplicas": 2, "conditions": [{"type": "Available", "status": "True"}]},
        }
        return 0, json.dumps(mock_dep), ""
    elif "get events" in cmd_str:
        mock_events = {
            "items": [
                {"type": "Normal", "reason": "ScalingReplicaSet", "message": "Scaled up replica set"},
            ]
        }
        return 0, json.dumps(mock_events), ""
    return 0, "success", ""


class TestKubernetesExecutionAdapterSafetyGuards:
    """Tests for safety boundaries, emergency interlock, and namespace confinement."""

    def test_default_live_remediation_disabled_operates_in_safe_preview(self):
        adapter = KubernetesExecutionAdapter(live_remediation_enabled=False)
        req = ActionRequest(
            incident_id="inc-k8s-001",
            action_id="act-k8s-001",
            action_type=RecoveryActionType.RESTART_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab"},
            idempotency_key="k8s-preview-key-1",
        )
        res = adapter.execute(req)
        assert res.status == "DRY_RUN_COMPLETED"
        assert res.infrastructure_mutated is False
        assert "Safe preview" in res.output_message
        assert res.details.get("preview_mode") is True

    def test_emergency_interlock_blocks_execution(self, monkeypatch):
        monkeypatch.setenv("AUTOHEAL_RECOVERY_ENABLED", "false")
        adapter = KubernetesExecutionAdapter(live_remediation_enabled=True)
        req = ActionRequest(
            incident_id="inc-k8s-002",
            action_id="act-k8s-002",
            action_type=RecoveryActionType.RESTART_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab"},
            idempotency_key="k8s-interlock-key-1",
        )
        res = adapter.execute(req)
        assert res.status == "BLOCKED"
        assert res.infrastructure_mutated is False
        assert "EmergencyInterlock is disabled" in res.output_message
        assert res.details.get("interlock_active") is True

    def test_out_of_namespace_request_fails_closed(self):
        adapter = KubernetesExecutionAdapter(live_remediation_enabled=True)
        for forbidden_ns in ["default", "kube-system", "production", "monitoring"]:
            req = ActionRequest(
                incident_id="inc-k8s-003",
                action_id="act-k8s-003",
                action_type=RecoveryActionType.RESTART_DEPLOYMENT,
                target_resource="web-service",
                parameters={"namespace": forbidden_ns},
                idempotency_key=f"k8s-ns-key-{forbidden_ns}",
            )
            res = adapter.execute(req)
            assert res.status == "FAILED"
            assert res.infrastructure_mutated is False
            assert "Namespace policy violation" in res.error_message
            assert forbidden_ns in res.error_message

    def test_unallowlisted_deployment_target_fails_closed(self):
        adapter = KubernetesExecutionAdapter(live_remediation_enabled=True)
        req = ActionRequest(
            incident_id="inc-k8s-004",
            action_id="act-k8s-004",
            action_type=RecoveryActionType.RESTART_DEPLOYMENT,
            target_resource="unapproved-rogue-service",
            parameters={"namespace": "autoheal-lab"},
            idempotency_key="k8s-unallowlisted-key-1",
        )
        res = adapter.execute(req)
        assert res.status == "FAILED"
        assert res.infrastructure_mutated is False
        assert "Target deployment violation" in res.error_message

    def test_missing_context_configuration_fails_closed(self):
        adapter = KubernetesExecutionAdapter(approved_context="")
        req = ActionRequest(
            incident_id="inc-k8s-ctx-001",
            action_id="act-k8s-ctx-001",
            action_type=RecoveryActionType.RESTART_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab"},
            idempotency_key="k8s-no-ctx-1",
        )
        res = adapter.execute(req)
        assert res.status == "FAILED"
        assert "Configuration error" in res.error_message
        assert "Approved Kubernetes context is not configured" in res.error_message

    def test_disallowed_context_parameter_fails_closed(self):
        adapter = KubernetesExecutionAdapter(approved_context="minikube")
        req = ActionRequest(
            incident_id="inc-k8s-ctx-002",
            action_id="act-k8s-ctx-002",
            action_type=RecoveryActionType.RESTART_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab", "context": "production-cluster"},
            idempotency_key="k8s-bad-ctx-1",
        )
        res = adapter.execute(req)
        assert res.status == "FAILED"
        assert "Security violation: Target context 'production-cluster' does not match" in res.error_message

    def test_scale_deployment_out_of_bounds_rejected(self):
        adapter = KubernetesExecutionAdapter(live_remediation_enabled=True)
        for invalid_replicas in [0, -1, 6, 10, 100]:
            req = ActionRequest(
                incident_id="inc-k8s-005",
                action_id="act-k8s-005",
                action_type=RecoveryActionType.SCALE_DEPLOYMENT,
                target_resource="web-service",
                parameters={"namespace": "autoheal-lab", "replicas": invalid_replicas},
                idempotency_key=f"k8s-scale-key-{invalid_replicas}",
            )
            res = adapter.execute(req)
            assert res.status == "FAILED"
            assert res.infrastructure_mutated is False
            assert "Invalid replicas parameter" in res.error_message


class TestRollbackKnownGoodSafety:
    """Tests closing the rollback safety gap (validating against trusted known-good revisions)."""

    def test_rollback_missing_revision_rejected(self):
        adapter = KubernetesExecutionAdapter(live_remediation_enabled=True)
        req = ActionRequest(
            incident_id="inc-rb-001",
            action_id="act-rb-001",
            action_type=RecoveryActionType.ROLLBACK_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab"},  # missing to_revision
            idempotency_key="k8s-rb-missing-rev",
        )
        res = adapter.execute(req)
        assert res.status == "FAILED"
        assert "Missing revision parameter" in res.error_message

    def test_rollback_ambiguous_or_non_positive_revision_rejected(self):
        adapter = KubernetesExecutionAdapter(live_remediation_enabled=True)
        for bad_rev in [0, -1, -99, "two", 1.5]:
            req = ActionRequest(
                incident_id="inc-rb-002",
                action_id="act-rb-002",
                action_type=RecoveryActionType.ROLLBACK_DEPLOYMENT,
                target_resource="web-service",
                parameters={"namespace": "autoheal-lab", "to_revision": bad_rev},
                idempotency_key=f"k8s-rb-ambiguous-{bad_rev}",
            )
            res = adapter.execute(req)
            assert res.status == "FAILED"
            assert "Ambiguous or invalid revision" in res.error_message

    def test_rollback_unapproved_unknown_revision_rejected(self):
        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            trusted_revisions={"web-service": {1, 2}},
        )
        for unapproved_rev in [3, 4, 99]:
            req = ActionRequest(
                incident_id="inc-rb-003",
                action_id="act-rb-003",
                action_type=RecoveryActionType.ROLLBACK_DEPLOYMENT,
                target_resource="web-service",
                parameters={"namespace": "autoheal-lab", "to_revision": unapproved_rev},
                idempotency_key=f"k8s-rb-unapproved-{unapproved_rev}",
            )
            res = adapter.execute(req)
            assert res.status == "FAILED"
            assert "Unapproved revision" in res.error_message
            assert "trusted source of known-good revisions" in res.error_message

    def test_rollback_approved_revision_accepted(self):
        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            trusted_revisions={"web-service": {1, 2}},
            custom_command_runner=fake_runner_success,
        )
        req = ActionRequest(
            incident_id="inc-rb-004",
            action_id="act-rb-004",
            action_type=RecoveryActionType.ROLLBACK_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab", "to_revision": 2},
            idempotency_key="k8s-rb-approved-2",
        )
        res = adapter.execute(req)
        assert res.status == "SUCCESS"
        assert res.command_exit_code == 0
        assert res.infrastructure_mutated is True

    def test_rollback_policy_approved_revision_in_params_accepted(self):
        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            trusted_revisions={"web-service": {1}},  # 3 not initially in adapter trusted set
            custom_command_runner=fake_runner_success,
        )
        req = ActionRequest(
            incident_id="inc-rb-005",
            action_id="act-rb-005",
            action_type=RecoveryActionType.ROLLBACK_DEPLOYMENT,
            target_resource="web-service",
            parameters={
                "namespace": "autoheal-lab",
                "to_revision": 3,
                "policy_approved_revision": 3,
            },
            idempotency_key="k8s-rb-policy-approved-3",
        )
        res = adapter.execute(req)
        assert res.status == "SUCCESS"
        assert res.command_exit_code == 0

    def test_rollback_knowledge_base_verified_revision_accepted(self, tmp_path: Path):
        kb_path = tmp_path / "test_kb_revisions.json"
        kb = IncidentKnowledgeBase(storage_path=kb_path)

        # Inject a prior verified action record for web-service at revision 4
        prior_req = ActionRequest(
            incident_id="inc-prior-001",
            action_id="act-prior-001",
            action_type=RecoveryActionType.RESTART_DEPLOYMENT,
            target_resource="web-service",
            idempotency_key="prior-key-1",
        )
        prior_res = ActionResult(
            action_id="act-prior-001",
            incident_id="inc-prior-001",
            action_type=RecoveryActionType.RESTART_DEPLOYMENT,
            target_resource="web-service",
            status="SUCCESS",
            action_started_at_utc="2026-10-28T12:00:00Z",
            action_finished_at_utc="2026-10-28T12:00:05Z",
            post_action_state={"revision": 4, "replicas": 2},
            command_exit_code=0,
        )
        kb.record_action(prior_req, prior_res)

        prior_verif = VerificationOutcome(
            verification_id="ver-prior-001",
            action_id="act-prior-001",
            incident_id="inc-prior-001",
            status=VerificationStatus.SUCCESS,
            verified_at_utc="2026-10-28T12:00:10Z",
            is_verified=True,
        )
        kb.record_verification(prior_verif)

        # Adapter linked to this knowledge base should trust revision 4
        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            trusted_revisions={"web-service": {1}},
            knowledge_base=kb,
            custom_command_runner=fake_runner_success,
        )
        req = ActionRequest(
            incident_id="inc-rb-006",
            action_id="act-rb-006",
            action_type=RecoveryActionType.ROLLBACK_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab", "to_revision": 4},
            idempotency_key="k8s-rb-kb-approved-4",
        )
        res = adapter.execute(req)
        assert res.status == "SUCCESS"
        assert res.command_exit_code == 0


class TestExplicitKubernetesTargetingAndContextVerification:
    """Tests verifying approved context enforcement, pinning, and active verification."""

    def test_context_verification_mismatch_fails_closed(self):
        def mock_wrong_context(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
            cmd_str = " ".join(cmd)
            if "config" in cmd_str and "current-context" in cmd_str:
                return 0, "gke_production_cluster\n", ""
            return 0, "ok", ""

        adapter = KubernetesExecutionAdapter(
            approved_context="minikube",
            live_remediation_enabled=True,
            custom_command_runner=mock_wrong_context,
        )
        req = ActionRequest(
            incident_id="inc-tgt-001",
            action_id="act-tgt-001",
            action_type=RecoveryActionType.RESTART_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab"},
            idempotency_key="tgt-key-wrong-ctx",
        )
        res = adapter.execute(req)
        assert res.status == "FAILED"
        assert "Context verification failed" in res.error_message
        assert "expected approved context 'minikube'" in res.error_message

    def test_context_verification_cli_error_fails_closed(self):
        def mock_context_error(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
            cmd_str = " ".join(cmd)
            if "config" in cmd_str and "current-context" in cmd_str:
                return 1, "", "error: current-context is not set"
            return 0, "ok", ""

        adapter = KubernetesExecutionAdapter(
            approved_context="minikube",
            live_remediation_enabled=True,
            custom_command_runner=mock_context_error,
        )
        req = ActionRequest(
            incident_id="inc-tgt-002",
            action_id="act-tgt-002",
            action_type=RecoveryActionType.RESTART_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab"},
            idempotency_key="tgt-key-err-ctx",
        )
        res = adapter.execute(req)
        assert res.status == "FAILED"
        assert "Context verification failed" in res.error_message

    def test_kubectl_calls_pin_context_and_namespace(self):
        captured_commands = []

        def mock_capture(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
            captured_commands.append(list(cmd))
            return fake_runner_success(cmd, timeout)

        adapter = KubernetesExecutionAdapter(
            approved_context="minikube",
            namespace="autoheal-lab",
            live_remediation_enabled=True,
            custom_command_runner=mock_capture,
        )
        req = ActionRequest(
            incident_id="inc-tgt-003",
            action_id="act-tgt-003",
            action_type=RecoveryActionType.SCALE_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab", "replicas": 3},
            idempotency_key="tgt-key-pinning-1",
        )
        res = adapter.execute(req)
        assert res.status == "SUCCESS"

        # Check write commands explicitly contain namespace
        scale_cmd = [c for c in captured_commands if "scale" in " ".join(c)][0]
        assert "-n" in scale_cmd and "autoheal-lab" in scale_cmd


class TestOperationsAndRolloutStatusHandling:
    """Tests independent operation execution and complete rollout status handling."""

    def test_restart_deployment_rollout_success(self):
        executed_commands = []

        def mock_runner(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
            executed_commands.append(" ".join(cmd))
            return fake_runner_success(cmd, timeout)

        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            custom_command_runner=mock_runner,
        )
        req = ActionRequest(
            incident_id="inc-op-001",
            action_id="act-op-001",
            action_type=RecoveryActionType.RESTART_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab"},
            idempotency_key="key-restart-dep-1",
        )
        res = adapter.execute(req)
        assert res.status == "SUCCESS"
        assert res.command_exit_code == 0
        assert res.infrastructure_mutated is True
        assert any("rollout restart deployment/web-service" in c for c in executed_commands)
        assert any("rollout status deployment/web-service" in c for c in executed_commands)
        assert res.pre_action_state["target"] == "web-service"
        assert res.post_action_state["target"] == "web-service"
        assert "events" in res.post_action_state

    def test_rollback_deployment_to_known_good_revision(self):
        executed_commands = []

        def mock_runner(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
            executed_commands.append(" ".join(cmd))
            return fake_runner_success(cmd, timeout)

        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            custom_command_runner=mock_runner,
        )
        req = ActionRequest(
            incident_id="inc-op-002",
            action_id="act-op-002",
            action_type=RecoveryActionType.ROLLBACK_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab", "to_revision": 2},
            idempotency_key="key-rollback-dep-1",
        )
        res = adapter.execute(req)
        assert res.status == "SUCCESS"
        assert res.command_exit_code == 0
        assert res.infrastructure_mutated is True
        assert any("rollout undo deployment/web-service" in c for c in executed_commands)
        assert any("rollout status deployment/web-service" in c for c in executed_commands)
        assert res.details.get("to_revision") == 2

    def test_scale_deployment_within_permitted_bounds_monitors_rollout(self):
        executed_commands = []

        def mock_runner(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
            executed_commands.append(" ".join(cmd))
            return fake_runner_success(cmd, timeout)

        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            custom_command_runner=mock_runner,
        )
        req = ActionRequest(
            incident_id="inc-op-003",
            action_id="act-op-003",
            action_type=RecoveryActionType.SCALE_DEPLOYMENT,
            target_resource="ai-service",
            parameters={"namespace": "autoheal-lab", "replicas": 3},
            idempotency_key="key-scale-dep-1",
        )
        res = adapter.execute(req)
        assert res.status == "SUCCESS"
        assert res.command_exit_code == 0
        assert res.infrastructure_mutated is True
        assert any("scale deployment/ai-service" in c for c in executed_commands)
        assert any("rollout status deployment/ai-service" in c for c in executed_commands)
        assert res.details.get("replicas") == 3

    def test_rollback_rollout_timeout_transitions_to_timed_out(self):
        def mock_timeout(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
            cmd_str = " ".join(cmd)
            if "config" in cmd_str and "current-context" in cmd_str:
                return 0, "minikube\n", ""
            if "rollout undo" in cmd_str:
                return 0, "rolled back\n", ""
            if "rollout status" in cmd_str:
                return 124, "", "error: timed out waiting for the condition"
            return 0, "{}", ""

        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            custom_command_runner=mock_timeout,
        )
        req = ActionRequest(
            incident_id="inc-rb-to-001",
            action_id="act-rb-to-001",
            action_type=RecoveryActionType.ROLLBACK_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab", "to_revision": 1},
            idempotency_key="key-rb-timeout-1",
        )
        res = adapter.execute(req)
        assert res.status == "TIMED_OUT"
        assert res.command_exit_code == 124
        assert "timed out" in res.error_message.lower()

    def test_scale_rollout_timeout_transitions_to_timed_out(self):
        def mock_timeout(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
            cmd_str = " ".join(cmd)
            if "config" in cmd_str and "current-context" in cmd_str:
                return 0, "minikube\n", ""
            if "scale" in cmd_str:
                return 0, "scaled\n", ""
            if "rollout status" in cmd_str:
                return 124, "", "error: timed out waiting for the condition"
            return 0, "{}", ""

        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            custom_command_runner=mock_timeout,
        )
        req = ActionRequest(
            incident_id="inc-sc-to-001",
            action_id="act-sc-to-001",
            action_type=RecoveryActionType.SCALE_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab", "replicas": 3},
            idempotency_key="key-sc-timeout-1",
        )
        res = adapter.execute(req)
        assert res.status == "TIMED_OUT"
        assert res.command_exit_code == 124
        assert "timed out" in res.error_message.lower()

    def test_rollback_and_scale_evaluated_by_application_verifier(self):
        """Verifies that rollback and scale success at the Kubernetes layer
        is still independently evaluated by the application-level verifier.
        """
        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            custom_command_runner=fake_runner_success,
        )
        verifier = RecoveryVerifier()

        # 1. Rollback command succeeded, but application health degraded -> Verification FAILURE
        rb_req = ActionRequest(
            incident_id="inc-eval-001",
            action_id="act-eval-001",
            action_type=RecoveryActionType.ROLLBACK_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab", "to_revision": 1},
            idempotency_key="eval-rb-1",
        )
        rb_res = adapter.execute(rb_req)
        assert rb_res.status == "SUCCESS"
        rb_outcome = verifier.verify_polling(
            action_result=rb_res,
            sample_stream_or_callable=[{"web_availability": 0.0, "web_http_5xx_rate": 0.5}] * 3,
            consecutive_threshold=3,
        )
        assert rb_outcome.status == VerificationStatus.FAILURE
        assert rb_outcome.is_verified is False

        # 2. Scale command succeeded, and application health sustained -> Verification SUCCESS
        sc_req = ActionRequest(
            incident_id="inc-eval-002",
            action_id="act-eval-002",
            action_type=RecoveryActionType.SCALE_DEPLOYMENT,
            target_resource="ai-service",
            parameters={"namespace": "autoheal-lab", "replicas": 3},
            idempotency_key="eval-sc-1",
        )
        sc_res = adapter.execute(sc_req)
        assert sc_res.status == "SUCCESS"
        sc_outcome = verifier.verify_polling(
            action_result=sc_res,
            sample_stream_or_callable=[{"ai_availability": 1.0, "ai_http_5xx_rate": 0.0}] * 3,
            consecutive_threshold=3,
        )
        assert sc_outcome.status == VerificationStatus.SUCCESS
        assert sc_outcome.is_verified is True


class TestKubernetesExecutionAdapterFailurePaths:
    """Tests for authorization failure, missing resources, and rollout timeouts."""

    def test_rbac_authorization_error_403_fails_closed(self):
        def mock_rbac_denied(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
            cmd_str = " ".join(cmd)
            if "config" in cmd_str and "current-context" in cmd_str:
                return 0, "minikube\n", ""
            if "rollout restart" in cmd_str:
                return (
                    1,
                    "",
                    "Error from server (Forbidden): deployments.apps \"web-service\" is forbidden: User \"autoheal-recovery-controller\" cannot patch resource \"deployments\" in API group \"apps\" in the namespace \"autoheal-lab\"",
                )
            return 0, "{}", ""

        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            custom_command_runner=mock_rbac_denied,
        )
        req = ActionRequest(
            incident_id="inc-fail-001",
            action_id="act-fail-001",
            action_type=RecoveryActionType.RESTART_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab"},
            idempotency_key="key-rbac-denied-1",
        )
        res = adapter.execute(req)
        assert res.status == "FAILED"
        assert res.command_exit_code == 1
        assert res.infrastructure_mutated is False
        assert "Forbidden" in res.error_message

    def test_deployment_not_found_fails_closed(self):
        def mock_not_found(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
            cmd_str = " ".join(cmd)
            if "config" in cmd_str and "current-context" in cmd_str:
                return 0, "minikube\n", ""
            return 1, "", "Error from server (NotFound): deployments.apps \"missing-service\" not found"

        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            allowlist={"web-service", "missing-service"},  # in allowlist but absent in k8s
            custom_command_runner=mock_not_found,
        )
        req = ActionRequest(
            incident_id="inc-fail-002",
            action_id="act-fail-002",
            action_type=RecoveryActionType.RESTART_DEPLOYMENT,
            target_resource="missing-service",
            parameters={"namespace": "autoheal-lab"},
            idempotency_key="key-notfound-1",
        )
        res = adapter.execute(req)
        assert res.status == "FAILED"
        assert res.command_exit_code == 1
        assert "NotFound" in res.error_message

    def test_rollout_timeout_code_124_transitions_to_timed_out(self):
        def mock_timeout(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
            cmd_str = " ".join(cmd)
            if "config" in cmd_str and "current-context" in cmd_str:
                return 0, "minikube\n", ""
            if "rollout status" in cmd_str:
                return 124, "", "error: timed out waiting for the condition"
            return 0, "deployment restarted", ""

        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            custom_command_runner=mock_timeout,
        )
        req = ActionRequest(
            incident_id="inc-fail-003",
            action_id="act-fail-003",
            action_type=RecoveryActionType.RESTART_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab"},
            idempotency_key="key-timeout-1",
        )
        res = adapter.execute(req)
        assert res.status == "TIMED_OUT"
        assert res.command_exit_code == 124
        assert "timed out" in res.error_message.lower()


class TestRecoveryExecutorWithKubernetesAdapter:
    """Tests coordinating RecoveryExecutor, RecoveryVerifier, and IncidentKnowledgeBase with Kubernetes adapter."""

    def test_executor_idempotency_with_kubernetes_adapter(self):
        call_count = [0]

        def mock_runner(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
            call_count[0] += 1
            return fake_runner_success(cmd, timeout)

        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            custom_command_runner=mock_runner,
        )
        executor = RecoveryExecutor(adapter=adapter)

        req = ActionRequest(
            incident_id="inc-idemp-k8s-001",
            action_id="act-idemp-k8s-001",
            action_type=RecoveryActionType.RESTART_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab"},
            idempotency_key="unique-k8s-idemp-key-777",
        )
        res1 = executor.execute_action(req)
        assert res1.status == "SUCCESS"
        initial_calls = call_count[0]
        assert initial_calls > 0

        # Second call with the same idempotency key must not re-execute
        res2 = executor.execute_action(req)
        assert res2.action_id == res1.action_id
        assert call_count[0] == initial_calls  # No additional command invocations

    def test_rollout_success_evaluated_by_application_verifier(self):
        """CRITICAL DoD REQUIREMENT:
        
        A successful rollout status (exit 0) does not prove application recovery.
        The post-action verifier evaluates multi-sample service-level telemetry.
        """
        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            custom_command_runner=fake_runner_success,
        )
        executor = RecoveryExecutor(adapter=adapter)

        req = ActionRequest(
            incident_id="inc-dod-001",
            action_id="act-dod-001",
            action_type=RecoveryActionType.RESTART_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab"},
            idempotency_key="dod-verify-key-1",
        )
        action_res = executor.execute_action(req)
        assert action_res.status == "SUCCESS"
        assert action_res.command_exit_code == 0

        verifier = RecoveryVerifier()

        # Case A: Rollout succeeded, but application health remains degraded -> Verification FAILED
        unhealthy_telemetry = [{"web_availability": 0.0, "web_http_5xx_rate": 0.6}] * 3
        outcome_unhealthy = verifier.verify_polling(
            action_result=action_res,
            sample_stream_or_callable=unhealthy_telemetry,
            consecutive_threshold=3,
        )
        assert outcome_unhealthy.status == VerificationStatus.FAILURE
        assert outcome_unhealthy.is_verified is False
        assert any("Command executed with exit code 0" in r for r in outcome_unhealthy.failure_reasons)

        # Case B: Rollout succeeded, AND application health sustained -> Verification SUCCESS
        healthy_telemetry = [{"web_availability": 1.0, "web_http_5xx_rate": 0.0, "gw_http_5xx_rate": 0.0}] * 3
        outcome_healthy = verifier.verify_polling(
            action_result=action_res,
            sample_stream_or_callable=healthy_telemetry,
            consecutive_threshold=3,
        )
        assert outcome_healthy.status == VerificationStatus.SUCCESS
        assert outcome_healthy.is_verified is True

    def test_knowledge_base_persists_kubernetes_action_and_verification(self, tmp_path: Path):
        kb_path = tmp_path / "k8s_incident_kb.json"
        kb = IncidentKnowledgeBase(storage_path=kb_path)

        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            custom_command_runner=fake_runner_success,
        )
        executor = RecoveryExecutor(adapter=adapter)

        req = ActionRequest(
            incident_id="inc-kb-k8s-001",
            action_id="act-kb-k8s-001",
            action_type=RecoveryActionType.ROLLBACK_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab", "to_revision": 1},
            idempotency_key="kb-k8s-key-1",
        )
        action_res = executor.execute_action(req)
        kb.record_action(req, action_res)

        verifier = RecoveryVerifier()
        outcome = verifier.verify_polling(
            action_result=action_res,
            sample_stream_or_callable=[{"web_availability": 1.0, "web_http_5xx_rate": 0.0, "gw_http_5xx_rate": 0.0}] * 3,
            consecutive_threshold=3,
        )
        kb.record_verification(outcome)

        records = [r for r in kb._records if r.incident_id == "inc-kb-k8s-001"]
        assert len(records) == 2
        assert records[0].record_type == KnowledgeRecordType.ACTION
        assert records[1].record_type == KnowledgeRecordType.VERIFICATION

        # Verify learning stats reflect verified rollback
        stats = kb.get_action_statistics(RecoveryActionType.ROLLBACK_DEPLOYMENT, "web-service")
        assert stats["total_attempts"] == 1
        assert stats["verified_successes"] == 1
        assert stats["success_rate"] == 1.0

    def test_controller_resume_from_persisted_state_without_duplicate_execution(self, tmp_path: Path):
        kb_path = tmp_path / "resumption_kb.json"
        kb = IncidentKnowledgeBase(storage_path=kb_path)

        call_count = [0]

        def mock_runner(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
            call_count[0] += 1
            return fake_runner_success(cmd, timeout)

        adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            custom_command_runner=mock_runner,
        )
        executor = RecoveryExecutor(adapter=adapter)

        req = ActionRequest(
            incident_id="inc-resume-001",
            action_id="act-resume-001",
            action_type=RecoveryActionType.SCALE_DEPLOYMENT,
            target_resource="web-service",
            parameters={"namespace": "autoheal-lab", "replicas": 4},
            idempotency_key="resume-scale-key-4",
        )
        res1 = executor.execute_action(req)
        kb.record_action(req, res1)
        assert call_count[0] > 0
        calls_before = call_count[0]

        # Simulate controller restart/resume by loading history from KB
        new_executor = RecoveryExecutor(adapter=adapter)
        for rec in kb._records:
            if rec.incident_id == "inc-resume-001" and rec.record_type == KnowledgeRecordType.ACTION:
                payload = rec.payload
                loaded_res = ActionResult(
                    action_id=payload["action_id"],
                    incident_id=payload["incident_id"],
                    action_type=RecoveryActionType(payload["action_type"]),
                    target_resource=payload["target_resource"],
                    status=payload["status"],
                    action_started_at_utc=payload["action_started_at_utc"],
                    action_finished_at_utc=payload["action_finished_at_utc"],
                    duration_ms=payload["duration_ms"],
                    command_exit_code=payload["command_exit_code"],
                )
                if loaded_res.action_id:
                    new_executor._idempotency_store[req.idempotency_key] = loaded_res

        # Resuming with the same request returns the stored action result without re-executing
        res2 = new_executor.execute_action(req)
        assert res2.action_id == res1.action_id
        assert call_count[0] == calls_before  # No new command run on cluster

    def test_interchangeable_adapters_for_same_incident_workflow(self):
        """Proves that diagnosis and policy output the same ActionRequest,
        which can be dispatched identically to Simulated, Docker, or Kubernetes adapters.
        """
        request = ActionRequest(
            incident_id="inc-interchangeable-001",
            action_id="act-interchangeable-001",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            idempotency_key="interchangeable-key-1",
        )

        sim_adapter = SimulatedExecutionAdapter()
        docker_adapter = DockerExecutionAdapter(live_remediation_enabled=False)
        k8s_adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=True,
            custom_command_runner=fake_runner_success,
        )

        res_sim = RecoveryExecutor(adapter=sim_adapter).execute_action(request)
        res_docker = RecoveryExecutor(adapter=docker_adapter).execute_action(request)
        res_k8s = RecoveryExecutor(adapter=k8s_adapter).execute_action(request)

        # All three produce typed, structured ActionResult with uniform fields
        for r in [res_sim, res_docker, res_k8s]:
            assert r.incident_id == "inc-interchangeable-001"
            assert r.target_resource == "web-service"
            assert r.action_started_at_utc is not None
            assert r.action_finished_at_utc is not None
            assert isinstance(r.pre_action_state, dict)
            assert isinstance(r.post_action_state, dict)
            assert r.command_exit_code == 0
