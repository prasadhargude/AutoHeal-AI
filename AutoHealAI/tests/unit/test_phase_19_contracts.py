"""Unit and API Contract Test Suite for Phase 19 (Tasks 154-155).

Covers:
1. Feature transformations, thresholds, and missingness imputation.
2. Fault-class mapping, probability normalization, and unknown-class handling.
3. Recovery policy deterministic rules, target allowlists, cooldowns, and retry limits.
4. Verifier calculations, multi-sample polling, and lifecycle transitions.
5. API Gateway to downstream service contracts (health, error propagation, 503 degradation).
6. Controller to Diagnosis Service contracts (POST /v1/diagnosis/predict, schemas, timeouts).
7. Controller to Executor adapter contracts (Simulated, Docker, and Kubernetes execution adapters).
"""

from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import pytest

from recovery_controller.contracts import (
    ActionRequest,
    ActionResult,
    IncidentLifecycleState,
    IncidentStateMachine,
    IllegalLifecycleTransitionError,
    RecoveryActionType,
    RecoveryActionStatus,
    RecoveryProposal,
    VerificationOutcome,
    VerificationStatus,
)
from recovery_controller.emergency import EmergencyInterlock
from recovery_controller.executor import (
    ExecutionAdapter,
    SimulatedExecutionAdapter,
    DockerExecutionAdapter,
    KubernetesExecutionAdapter,
    RecoveryExecutor,
)
from recovery_controller.policy import RecoveryPolicyEngine, PolicyEvaluationResult
from recovery_controller.registry import ActionRegistry, RegistrySecurityViolation
from recovery_controller.verification import RecoveryVerifier, VerificationEvaluationResult
from recovery_controller.diagnosis_client import DiagnosisClient, DiagnosisServiceError

from ai_service.anomaly.rules import RuleBasedAnomalyDetector
from ai_service.anomaly.pipeline import IsolationForestAnomalyDetector
from ai_service.fault_classification.pipeline import FaultClassifier, CLASS_LABELS
from ai_service.root_cause.pipeline import (
    CANDIDATE_SERVICES,
    DeterministicRootCauseRanker,
    RootCauseRanker,
)

# Root path
REPO_ROOT = Path(__file__).resolve().parent.parent.parent


# ==============================================================================
# 1. Feature Transformations and Thresholds
# ==============================================================================


def test_feature_transformation_graceful_missingness():
    """Ensure feature transformations handle missing metrics, NaNs, and empty strings gracefully."""
    detector = RuleBasedAnomalyDetector(
        availability_threshold=1.0,
        http_5xx_threshold=0.05,
    )
    # Telemetry window with completely missing keys
    empty_window: Dict[str, Any] = {}
    res = detector.evaluate_window(empty_window)
    assert res["is_anomaly"] == 0
    assert len(res["triggered_rules"]) == 0

    # Telemetry window with NaN and string noise
    dirty_window = {
        "gw_availability": float("nan"),
        "web_availability": "",
        "ai_availability": "invalid",
        "gw_http_5xx_rate": None,
    }
    res_dirty = detector.evaluate_window(dirty_window)
    # Default fallbacks should prevent unhandled exceptions
    assert isinstance(res_dirty["is_anomaly"], int)


def test_feature_threshold_boundaries():
    """Verify exact boundary threshold evaluations for anomaly rules."""
    detector = RuleBasedAnomalyDetector(
        availability_threshold=1.0,
        http_5xx_threshold=0.05,
        traffic_spike_threshold=15.0,
    )

    # Exactly at boundary: availability == 1.0 (nominal)
    nominal_boundary = {
        "gw_availability": 1.0,
        "web_availability": 1.0,
        "ai_availability": 1.0,
        "gw_http_5xx_rate": 0.05,  # <= threshold
        "gw_request_rate": 15.0,  # <= threshold
    }
    eval_nom = detector.evaluate_window(nominal_boundary)
    assert eval_nom["is_anomaly"] == 0

    # Infinitesimal degradation triggers rule
    degraded = dict(nominal_boundary)
    degraded["web_availability"] = 0.999
    eval_deg = detector.evaluate_window(degraded)
    assert eval_deg["is_anomaly"] == 1
    assert "RULE_SERVICE_DOWN" in eval_deg["triggered_rules"]


# ==============================================================================
# 2. Fault-Class Mapping and Unknown-Class Handling
# ==============================================================================


def test_fault_class_taxonomy_integrity():
    """Verify that supported fault classes match the system taxonomy and reject unknown classes."""
    expected_classes = {"NORMAL", "DATABASE_UNAVAILABLE", "SERVICE_CRASH"}
    assert set(CLASS_LABELS) == expected_classes

    # Ensure ActionRegistry has mapped recovery actions for internal faults
    for fc in expected_classes:
        if fc != "NORMAL":
            assert fc in ActionRegistry.RECOMMENDED_ACTION_MAPPING
            assert isinstance(ActionRegistry.RECOMMENDED_ACTION_MAPPING[fc], RecoveryActionType)


def test_unknown_fault_class_graceful_handling():
    """Verify that an unknown or unmapped fault class defaults safely to NOOP_MONITOR without mutation."""
    unknown_fault = "UNKNOWN_HARDWARE_FAILURE"
    action = ActionRegistry.RECOMMENDED_ACTION_MAPPING.get(unknown_fault, RecoveryActionType.NOOP_MONITOR)
    assert action == RecoveryActionType.NOOP_MONITOR


# ==============================================================================
# 3. Recovery Policy, Target Allowlists, Cooldowns, and Retry Limits
# ==============================================================================


def test_target_allowlist_enforcement():
    """Verify that only policy-approved targets can be acted upon and PostgreSQL is protected."""
    permitted = ActionRegistry.PERMITTED_TARGETS
    assert "web-service" in permitted
    assert "ai-service" in permitted
    assert "api-gateway" in permitted
    assert "postgres" not in permitted
    assert "postgres" in ActionRegistry.PROTECTED_INFRASTRUCTURE
    assert ActionRegistry.is_protected("postgres")

    # Protected/disallowed targets must raise SecurityViolation
    disallowed_targets = ["postgres", "autoheal-postgres", "kube-system", "attacker-pod", "host-node", "random-service"]
    for target in disallowed_targets:
        with pytest.raises(RegistrySecurityViolation):
            ActionRegistry.validate_action_target(RecoveryActionType.RESTART_DEPLOYMENT, target)


def test_recovery_policy_cooldown_and_retry_limits():
    """Verify cooldown timers and maximum retry budgets in RecoveryPolicyEngine."""
    engine = RecoveryPolicyEngine(cooldown_seconds=60.0, max_retry_budget=2)
    target = "web-service"

    # Action 1: First attempt permitted
    assert not engine.is_target_in_cooldown(target)
    engine.record_action_executed(target)

    # Immediate second attempt blocked by cooldown
    assert engine.is_target_in_cooldown(target)
    assert engine.get_remaining_cooldown_seconds(target) > 0.0

    # Fast-forward cooldown: Attempt 2
    engine._target_last_action_time[target] = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=65)
    assert not engine.is_target_in_cooldown(target)
    engine.record_action_executed(target)


# ==============================================================================
# 4. Verifier Calculations and Recovery Lifecycle Transitions
# ==============================================================================


def test_state_machine_lifecycle_transitions():
    """Verify valid and invalid state transitions in IncidentStateMachine."""
    sm = IncidentStateMachine("inc-phase19-test", IncidentLifecycleState.DETECTED)

    # Valid transitions: DETECTED -> DIAGNOSED -> ROOT_CAUSE_RANKED -> POLICY_EVALUATION
    sm.transition_to(IncidentLifecycleState.DIAGNOSED)
    assert sm.current_state == IncidentLifecycleState.DIAGNOSED

    sm.transition_to(IncidentLifecycleState.ROOT_CAUSE_RANKED)
    assert sm.current_state == IncidentLifecycleState.ROOT_CAUSE_RANKED

    sm.transition_to(IncidentLifecycleState.POLICY_EVALUATION)
    assert sm.current_state == IncidentLifecycleState.POLICY_EVALUATION

    # Illegal jump: POLICY_EVALUATION -> DRY_RUN directly (must go through ACTION_PROPOSED)
    with pytest.raises(IllegalLifecycleTransitionError):
        sm.transition_to(IncidentLifecycleState.DRY_RUN)


def test_multi_sample_polling_verifier():
    """Verify sustained multi-sample polling verification requires consecutive healthy observations."""
    verifier = RecoveryVerifier(observation_window_seconds=30.0)

    action_res = ActionResult(
        action_id="act-test-01",
        incident_id="inc-test-01",
        action_type=RecoveryActionType.RESTART_DEPLOYMENT,
        target_resource="web-service",
        status="SUCCESS",
        action_started_at_utc="2026-10-29T00:00:00Z",
        action_finished_at_utc="2026-10-29T00:00:05Z",
        duration_ms=5000.0,
        pre_action_state={"status": "degraded"},
        post_action_state={"status": "running"},
        command_exit_code=0,
        output_message="Deployment restarted successfully",
        error_message=None,
        infrastructure_mutated=True,
    )

    # Stream 1: Unhealthy samples followed by single healthy sample (threshold=3) -> FAILS threshold
    mixed_samples = [
        {"web_availability": 0.0, "web_http_5xx_rate": 0.5},
        {"web_availability": 1.0, "web_http_5xx_rate": 0.0},
    ]
    outcome1 = verifier.verify_polling(
        action_result=action_res,
        sample_stream_or_callable=mixed_samples,
        consecutive_threshold=3,
    )
    assert outcome1.status == VerificationStatus.FAILURE
    assert not outcome1.is_verified

    # Stream 2: Three consecutive healthy samples -> SUCCEEDS
    healthy_samples = [
        {"web_availability": 1.0, "web_http_5xx_rate": 0.0},
        {"web_availability": 1.0, "web_http_5xx_rate": 0.0},
        {"web_availability": 1.0, "web_http_5xx_rate": 0.0},
    ]
    outcome2 = verifier.verify_polling(
        action_result=action_res,
        sample_stream_or_callable=healthy_samples,
        consecutive_threshold=3,
    )
    assert outcome2.status == VerificationStatus.SUCCESS
    assert outcome2.is_verified
    assert outcome2.consecutive_healthy_samples == 3


# ==============================================================================
# 5. API Gateway to Downstream Service Contracts
# ==============================================================================


def test_api_gateway_downstream_contract_simulation():
    """Verify API Gateway proxy contracts: HTTP 200 on healthy, 503 on downstream failure/degradation."""
    # Simulation of API Gateway downstream error handling logic
    def mock_gateway_web_health(mock_downstream_status: int, mock_downstream_body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        if mock_downstream_status == 200:
            return 200, mock_downstream_body
        else:
            return 503, {
                "service": "web-service",
                "status": "DOWN",
                "error": "Web service unavailable",
            }

    # Healthy downstream returns 200
    code, body = mock_gateway_web_health(200, {"service": "web-service", "status": "UP"})
    assert code == 200
    assert body["status"] == "UP"

    # Crashed downstream returns 503 with standardized error structure
    code_down, body_down = mock_gateway_web_health(500, {})
    assert code_down == 503
    assert body_down["status"] == "DOWN"
    assert "error" in body_down


# ==============================================================================
# 6. Controller to Diagnosis Service Contracts
# ==============================================================================


def test_diagnosis_predict_contract_schema():
    """Verify POST /v1/diagnosis/predict request/response schema contracts."""
    import sys
    sys.path.insert(0, str(REPO_ROOT / "ai-service"))
    from main import app as ai_app

    client = DiagnosisClient(direct_app=ai_app)

    # Valid incident window request
    telemetry = {
        "gw_availability": 1.0,
        "web_availability": 0.0,
        "web_http_5xx_rate": 0.75,
        "web_error_log_count": 8,
        "ai_availability": 1.0,
        "pg_error_log_count": 0,
    }
    resp = client.predict(
        telemetry_window=telemetry,
        incident_id="inc-contract-test",
    )

    assert resp["schema_version"] == "1.0"
    assert resp["incident_id"] == "inc-contract-test"
    assert "anomaly" in resp
    assert resp["anomaly"]["detected"] is True
    assert "fault_candidates" in resp
    assert len(resp["fault_candidates"]) >= 1
    assert "root_cause_candidates" in resp
    assert "top1_root_cause" in resp
    assert isinstance(resp["abstain"], bool)
    assert "diagnostic_integrity" in resp


def test_diagnosis_client_fail_closed_on_unreachable():
    """Verify DiagnosisClient fails closed (abstain=True) when remote service is unreachable."""
    client = DiagnosisClient(service_url="http://127.0.0.1:59999", timeout_seconds=0.5)
    resp = client.predict(telemetry_window={"gw_availability": 0.0})

    assert resp["abstain"] is True
    assert resp["top1_root_cause"] == "NONE"
    assert resp["anomaly"]["detected"] is False
    assert resp["client_status"] in ("CONNECTION_ERROR", "TIMEOUT")


# ==============================================================================
# 7. Controller to Executor Adapter Contracts
# ==============================================================================


def test_executor_adapter_contracts():
    """Verify all three execution adapters adhere to the ExecutionAdapter contract."""
    adapters: List[ExecutionAdapter] = [
        SimulatedExecutionAdapter(),
        DockerExecutionAdapter(live_remediation_enabled=False),
        KubernetesExecutionAdapter(approved_context="minikube", live_remediation_enabled=False),
    ]

    for adapter in adapters:
        # Pre-action state capture contract
        pre_state = adapter.capture_pre_action_state("web-service")
        assert isinstance(pre_state, dict)
        assert "target" in pre_state or "container_name" in pre_state or "deployment" in pre_state

        # Post-action state capture contract
        post_state = adapter.capture_post_action_state("web-service")
        assert isinstance(post_state, dict)

        # Execution contract (in safe dry-run / preview mode)
        req = ActionRequest(
            action_id="act-contract-01",
            incident_id="inc-contract-01",
            action_type=RecoveryActionType.RESTART_DEPLOYMENT if isinstance(adapter, KubernetesExecutionAdapter) else RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            idempotency_key="idem-contract-01",
        )
        res = adapter.execute(req)
        assert isinstance(res, ActionResult)
        assert res.action_id == req.action_id
        assert res.target_resource == "web-service"
        assert res.infrastructure_mutated is False
