"""Comprehensive Test Suite for AutoHeal AI Phase 17:
Recovery Executor, Post-Action Verification, and Knowledge Base.

Validates all Phase 17 requirements from the In-Depth Phase-Wise Development Manual:
1. Typed ActionRequest contract validation and rejection of unapproved targets/parameters.
2. Idempotency guarantees in RecoveryExecutor.
3. Pre-action and post-action state capture.
4. DockerExecutionAdapter safety boundaries (live remediation disabled by default).
5. Multi-sample sustained verification polling (requiring consecutive healthy samples).
6. Non-zero exit code or exit code 0 with unhealthy service records failed recovery.
7. Telemetry gaps during verification yield TIMED_OUT rather than false SUCCESS.
8. IncidentKnowledgeBase updates success statistics strictly from verified outcomes.
9. Failure outcomes are retained and not erased from historical learning.
10. Downloadable experiment report generation (JSON and Markdown).
"""

import json
from pathlib import Path
import pytest
import time

from recovery_controller.contracts import (
    ActionRequest,
    ActionResult,
    RecoveryActionType,
    VerificationOutcome,
    VerificationStatus,
)
from recovery_controller.executor import (
    DockerExecutionAdapter,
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


class TestActionRequestContract:
    """Tests for typed ActionRequest contract and parameter validation."""

    def test_valid_action_request_passes_validation(self):
        req = ActionRequest(
            incident_id="inc-test-001",
            action_id="act-test-001",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            parameters={"timeout_seconds": 10},
            policy_version="v1.0.0",
            idempotency_key="idemp-key-12345",
        )
        req.validate(allowlist={"web-service", "ai-service"})
        assert req.incident_id == "inc-test-001"
        assert req.action_type == RecoveryActionType.RESTART_CONTAINER
        assert req.idempotency_key == "idemp-key-12345"

    def test_empty_fields_fail_validation(self):
        # Empty incident_id
        req1 = ActionRequest(
            incident_id="",
            action_id="act-001",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            idempotency_key="key-1",
        )
        with pytest.raises(ValueError, match="incident_id"):
            req1.validate()

        # Empty idempotency_key
        req2 = ActionRequest(
            incident_id="inc-001",
            action_id="act-001",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            idempotency_key="",
        )
        with pytest.raises(ValueError, match="idempotency_key"):
            req2.validate()

    def test_unallowlisted_target_is_rejected(self):
        req = ActionRequest(
            incident_id="inc-001",
            action_id="act-001",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="unapproved-host-service",
            idempotency_key="key-1",
        )
        with pytest.raises(ValueError, match="not in allowlist"):
            req.validate(allowlist={"web-service", "ai-service"})

    def test_parameter_command_injection_attempt_is_rejected(self):
        dangerous_params = [
            {"cmd": "web-service; rm -rf /"},
            {"arg": "service && cat /etc/passwd"},
            {"flag": "`whoami`"},
            {"eval": "$(id)"},
        ]
        for params in dangerous_params:
            req = ActionRequest(
                incident_id="inc-001",
                action_id="act-001",
                action_type=RecoveryActionType.RESTART_CONTAINER,
                target_resource="web-service",
                parameters=params,
                idempotency_key="key-1",
            )
            with pytest.raises(ValueError, match="Security violation: parameter"):
                req.validate()

    def test_serialization_dict_roundtrip(self):
        req = ActionRequest(
            incident_id="inc-100",
            action_id="act-100",
            action_type=RecoveryActionType.FLUSH_CONNECTION_POOL,
            target_resource="web-service",
            parameters={"pool_size": 20},
            policy_version="v2.1.0",
            idempotency_key="key-abc-123",
        )
        data = req.to_dict()
        assert data["action_type"] == "FLUSH_CONNECTION_POOL"
        assert data["idempotency_key"] == "key-abc-123"

        restored = ActionRequest.from_dict(data)
        assert restored.incident_id == req.incident_id
        assert restored.action_type == req.action_type
        assert restored.parameters == req.parameters

    def test_unknown_fields_in_from_dict_rejected(self):
        data = {
            "incident_id": "inc-100",
            "action_id": "act-100",
            "action_type": "RESTART_CONTAINER",
            "target_resource": "web-service",
            "idempotency_key": "key-1",
            "unauthorized_arbitrary_field": "exploit",
        }
        with pytest.raises(ValueError, match="unknown fields present"):
            ActionRequest.from_dict(data)


class TestActionRegistryGuardrails:
    """Tests for ActionRegistry allowlists and protected infrastructure."""

    def test_permitted_actions_pass(self):
        ActionRegistry.validate_action_target(RecoveryActionType.RESTART_CONTAINER, "web-service")
        ActionRegistry.validate_action_target(RecoveryActionType.RESTART_CONTAINER, "ai-service")
        ActionRegistry.validate_action_target(RecoveryActionType.FLUSH_CONNECTION_POOL, "web-service")
        ActionRegistry.validate_action_target(RecoveryActionType.CIRCUIT_BREAKER_ISOLATION, "api-gateway")

    def test_protected_infrastructure_strictly_prohibited(self):
        for protected in ["prometheus", "grafana", "autoheal-network", "tempo"]:
            with pytest.raises(RegistrySecurityViolation, match="protected observability/control"):
                ActionRegistry.validate_action_target(RecoveryActionType.RESTART_CONTAINER, protected)

    def test_incompatible_action_target_pair_rejected(self):
        # Flushing connection pool on api-gateway is incompatible
        with pytest.raises(RegistrySecurityViolation, match="Incompatible action"):
            ActionRegistry.validate_action_target(RecoveryActionType.FLUSH_CONNECTION_POOL, "api-gateway")


class TestRecoveryExecutorAndAdapters:
    """Tests for RecoveryExecutor, SimulatedExecutionAdapter, and DockerExecutionAdapter."""

    def test_simulated_executor_success(self):
        adapter = SimulatedExecutionAdapter()
        executor = RecoveryExecutor(adapter=adapter)

        req = ActionRequest(
            incident_id="inc-exec-001",
            action_id="act-exec-001",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            idempotency_key="key-exec-1",
        )
        res = executor.execute_action(req)
        assert res.status == "SUCCESS"
        assert res.command_exit_code == 0
        assert res.target_resource == "web-service"
        assert res.pre_action_state["restart_count"] == 0
        assert res.post_action_state["restart_count"] == 1
        assert res.infrastructure_mutated is False

    def test_idempotency_prevents_duplicate_execution(self):
        adapter = SimulatedExecutionAdapter()
        executor = RecoveryExecutor(adapter=adapter)

        req = ActionRequest(
            incident_id="inc-idemp-001",
            action_id="act-idemp-001",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="ai-service",
            idempotency_key="unique-idemp-token-999",
        )
        res1 = executor.execute_action(req)
        assert res1.post_action_state["restart_count"] == 1

        # Second call with the same idempotency key
        res2 = executor.execute_action(req)
        assert res2.action_id == res1.action_id
        # Adapter was not called again, restart count did not increment to 2
        assert res2.post_action_state["restart_count"] == 1

    def test_adapter_timeout_transitions_to_timed_out(self):
        adapter = SimulatedExecutionAdapter(simulate_timeout=True)
        executor = RecoveryExecutor(adapter=adapter)

        req = ActionRequest(
            incident_id="inc-timeout-001",
            action_id="act-timeout-001",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            idempotency_key="key-timeout-1",
        )
        res = executor.execute_action(req)
        assert res.status == "TIMED_OUT"
        assert res.command_exit_code == 124
        assert "timeout" in res.error_message.lower()

    def test_docker_adapter_safety_boundary_when_live_remediation_disabled(self):
        # Default: live_remediation_enabled is False
        adapter = DockerExecutionAdapter(live_remediation_enabled=False)
        executor = RecoveryExecutor(adapter=adapter)

        req = ActionRequest(
            incident_id="inc-docker-001",
            action_id="act-docker-001",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            idempotency_key="key-docker-preview",
        )
        res = executor.execute_action(req)
        # Operates in safe preview mode without mutating infrastructure
        assert res.status == "DRY_RUN_COMPLETED"
        assert res.infrastructure_mutated is False
        assert "Safe preview" in res.output_message

    def test_docker_adapter_blocked_by_emergency_interlock(self, monkeypatch):
        monkeypatch.setenv("AUTOHEAL_RECOVERY_ENABLED", "false")
        adapter = DockerExecutionAdapter(live_remediation_enabled=True)
        executor = RecoveryExecutor(adapter=adapter)

        req = ActionRequest(
            incident_id="inc-docker-002",
            action_id="act-docker-002",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            idempotency_key="key-docker-interlock",
        )
        res = executor.execute_action(req)
        assert res.status == "BLOCKED"
        assert "EmergencyInterlock is disabled" in res.output_message


class TestPostActionVerificationPolling:
    """Tests for RecoveryVerifier multi-sample sustained verification."""

    def test_consecutive_healthy_samples_produce_success(self):
        verifier = RecoveryVerifier()
        action_res = ActionResult(
            action_id="act-001",
            incident_id="inc-001",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            status="SUCCESS",
            action_started_at_utc="2026-10-28T12:00:00Z",
            action_finished_at_utc="2026-10-28T12:00:01Z",
            command_exit_code=0,
        )

        healthy_sample = {
            "web_availability": 1.0,
            "web_http_5xx_rate": 0.0,
            "gw_http_5xx_rate": 0.0,
            "web_latency_p95_ms": 45.0,
        }
        samples = [healthy_sample, healthy_sample, healthy_sample]

        outcome = verifier.verify_polling(
            action_result=action_res,
            sample_stream_or_callable=samples,
            consecutive_threshold=3,
        )
        assert outcome.status == VerificationStatus.SUCCESS
        assert outcome.is_verified is True
        assert outcome.consecutive_healthy_samples == 3
        assert outcome.total_samples_evaluated == 3

    def test_exit_code_zero_with_unhealthy_service_records_failed_recovery(self):
        """CRITICAL DoD REQUIREMENT:

        A command that exits successfully (exit 0) but leaves the service unhealthy
        must be recorded as a failed recovery, preventing false-positive recovery claims.
        """
        verifier = RecoveryVerifier()
        # Simulated command ran with exit code 0
        action_res = ActionResult(
            action_id="act-002",
            incident_id="inc-002",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            status="SUCCESS",
            action_started_at_utc="2026-10-28T12:00:00Z",
            action_finished_at_utc="2026-10-28T12:00:01Z",
            command_exit_code=0,
        )

        # But service telemetry indicates availability is still 0 and errors continue
        unhealthy_sample = {
            "web_availability": 0.0,
            "web_http_5xx_rate": 0.5,
            "gw_http_5xx_rate": 0.4,
        }
        samples = [unhealthy_sample, unhealthy_sample, unhealthy_sample]

        outcome = verifier.verify_polling(
            action_result=action_res,
            sample_stream_or_callable=samples,
            consecutive_threshold=3,
        )
        assert outcome.status == VerificationStatus.FAILURE
        assert outcome.is_verified is False
        assert any("Command executed with exit code 0" in f for f in outcome.failure_reasons)

    def test_intermittent_flakiness_resets_consecutive_counter(self):
        verifier = RecoveryVerifier()
        action_res = ActionResult(
            action_id="act-003",
            incident_id="inc-003",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            status="SUCCESS",
            action_started_at_utc="2026-10-28T12:00:00Z",
            action_finished_at_utc="2026-10-28T12:00:01Z",
            command_exit_code=0,
        )

        healthy = {"web_availability": 1.0, "web_http_5xx_rate": 0.0, "gw_http_5xx_rate": 0.0}
        flaky = {"web_availability": 1.0, "web_http_5xx_rate": 0.2, "gw_http_5xx_rate": 0.1}

        # Sequence: healthy, healthy, flaky (resets counter!), healthy -> does NOT achieve 3 consecutive healthy
        samples = [healthy, healthy, flaky, healthy]

        outcome = verifier.verify_polling(
            action_result=action_res,
            sample_stream_or_callable=samples,
            consecutive_threshold=3,
        )
        assert outcome.status == VerificationStatus.FAILURE
        assert outcome.is_verified is False
        assert outcome.consecutive_healthy_samples == 1

    def test_missing_telemetry_yields_timed_out_not_success(self):
        """CRITICAL 9.2 REQUIREMENT:

        If metrics are missing, the result is UNKNOWN/TIMED_OUT rather than SUCCESS.
        """
        verifier = RecoveryVerifier()
        action_res = ActionResult(
            action_id="act-004",
            incident_id="inc-004",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            status="SUCCESS",
            action_started_at_utc="2026-10-28T12:00:00Z",
            action_finished_at_utc="2026-10-28T12:00:01Z",
            command_exit_code=0,
        )

        # Telemetry gap: missing required web_availability metric entirely
        empty_sample = {"other_irrelevant_metric": 123.0}
        samples = [empty_sample, empty_sample]

        outcome = verifier.verify_polling(
            action_result=action_res,
            sample_stream_or_callable=samples,
            consecutive_threshold=2,
            required_metrics=["web_availability"],
        )
        assert outcome.status == VerificationStatus.TIMED_OUT
        assert outcome.is_verified is False
        assert any("Missing required metric" in r for r in outcome.failure_reasons)


class TestIncidentKnowledgeBase:
    """Tests for IncidentKnowledgeBase, outcome learning, and report generation."""

    def test_record_and_persist_lifecycle_events(self, tmp_path: Path):
        kb_file = tmp_path / "knowledge_base.jsonl"
        kb = IncidentKnowledgeBase(storage_path=str(kb_file))

        # 1. Record Incident
        inc_rec = kb.record_incident(
            incident_id="inc-kb-001",
            severity="HIGH",
            trigger_type="ANOMALY_DETECTOR",
            service_name="web-service",
        )
        assert inc_rec.record_type == KnowledgeRecordType.INCIDENT

        # 2. Record Diagnosis
        diag_rec = kb.record_diagnosis(
            incident_id="inc-kb-001",
            fault_type="SERVICE_CRASH",
            confidence=0.94,
            top_root_cause="web-service",
            model_version="v1.0.0",
        )
        assert diag_rec.record_type == KnowledgeRecordType.DIAGNOSIS

        # 3. Record Action
        req = ActionRequest(
            incident_id="inc-kb-001",
            action_id="act-kb-001",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            idempotency_key="key-kb-1",
        )
        res = ActionResult(
            action_id="act-kb-001",
            incident_id="inc-kb-001",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            status="SUCCESS",
            action_started_at_utc="2026-10-28T12:00:00Z",
            action_finished_at_utc="2026-10-28T12:00:01Z",
            command_exit_code=0,
        )
        act_rec = kb.record_action(req, res)
        assert act_rec.record_type == KnowledgeRecordType.ACTION

        # 4. Record Verification
        verif = VerificationOutcome(
            verification_id="ver-kb-001",
            action_id="act-kb-001",
            incident_id="inc-kb-001",
            status=VerificationStatus.SUCCESS,
            verified_at_utc="2026-10-28T12:00:15Z",
            recovery_duration_seconds=14.2,
            consecutive_healthy_samples=3,
            is_verified=True,
        )
        ver_rec = kb.record_verification(verif)
        assert ver_rec.record_type == KnowledgeRecordType.VERIFICATION

        # Check persistence file
        assert kb_file.exists()
        lines = kb_file.read_text(encoding="utf-8").strip().split("\n")
        assert len(lines) == 4

        # Reload into a fresh KB instance
        kb_reloaded = IncidentKnowledgeBase(storage_path=str(kb_file))
        assert len(kb_reloaded._records) == 4
        stats = kb_reloaded.get_action_statistics()
        assert stats["total_attempts"] == 1
        assert stats["verified_successes"] == 1
        assert stats["success_rate"] == 1.0

    def test_statistics_updated_strictly_from_verified_outcomes_and_retain_failures(self):
        """CRITICAL PHASE 17 LEARNING INVARIANT:

        Historical success statistics must be computed ONLY from verified outcomes.
        Failed and timed-out actions must be retained without erasure, ensuring
        accurate learning without survivorship bias.
        """
        kb = IncidentKnowledgeBase()

        def add_run(inc_id, act_id, verif_status):
            req = ActionRequest(
                incident_id=inc_id,
                action_id=act_id,
                action_type=RecoveryActionType.RESTART_CONTAINER,
                target_resource="web-service",
                idempotency_key=f"key-{act_id}",
            )
            res = ActionResult(
                action_id=act_id,
                incident_id=inc_id,
                action_type=RecoveryActionType.RESTART_CONTAINER,
                target_resource="web-service",
                status="SUCCESS",
                action_started_at_utc="2026-10-28T12:00:00Z",
                action_finished_at_utc="2026-10-28T12:00:01Z",
                command_exit_code=0,
            )
            kb.record_action(req, res)

            verif = VerificationOutcome(
                verification_id=f"ver-{act_id}",
                action_id=act_id,
                incident_id=inc_id,
                status=verif_status,
                verified_at_utc="2026-10-28T12:00:10Z",
                recovery_duration_seconds=10.0,
                is_verified=(verif_status == VerificationStatus.SUCCESS),
            )
            kb.record_verification(verif)

        # 2 verified successes, 1 failure, 1 timeout
        add_run("inc-1", "act-1", VerificationStatus.SUCCESS)
        add_run("inc-2", "act-2", VerificationStatus.SUCCESS)
        add_run("inc-3", "act-3", VerificationStatus.FAILURE)
        add_run("inc-4", "act-4", VerificationStatus.TIMED_OUT)

        stats = kb.get_action_statistics(action_type=RecoveryActionType.RESTART_CONTAINER)
        assert stats["total_attempts"] == 4
        assert stats["verified_successes"] == 2
        assert stats["failures"] == 1
        assert stats["timeouts"] == 1
        # Success rate = 2 / 4 = 0.50 (not 2 / 2!)
        assert stats["success_rate"] == 0.50
        assert stats["learning_invariants"]["verified_only_attribution"] is True
        assert stats["learning_invariants"]["failures_retained_without_erasure"] is True

    def test_export_experiment_report_json_and_markdown(self):
        kb = IncidentKnowledgeBase()
        kb.record_incident("inc-demo", "HIGH", "TEST", "web-service")
        req = ActionRequest(
            incident_id="inc-demo",
            action_id="act-demo",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            idempotency_key="key-demo",
        )
        res = ActionResult(
            action_id="act-demo",
            incident_id="inc-demo",
            action_type=RecoveryActionType.RESTART_CONTAINER,
            target_resource="web-service",
            status="SUCCESS",
            action_started_at_utc="2026-10-28T12:00:00Z",
            action_finished_at_utc="2026-10-28T12:00:01Z",
            command_exit_code=0,
        )
        kb.record_action(req, res)
        verif = VerificationOutcome(
            verification_id="ver-demo",
            action_id="act-demo",
            incident_id="inc-demo",
            status=VerificationStatus.SUCCESS,
            verified_at_utc="2026-10-28T12:00:10Z",
            recovery_duration_seconds=9.5,
            is_verified=True,
        )
        kb.record_verification(verif)

        # JSON Export
        json_report = kb.export_experiment_report(format="json")
        data = json.loads(json_report)
        assert data["incident_count"] == 1
        assert data["summary_statistics"]["verified_successes"] == 1

        # Markdown Export
        md_report = kb.export_experiment_report(format="markdown")
        assert "# AutoHeal AI — Incident Knowledge Base & Recovery Experiment Report" in md_report
        assert "Verified Success Rate" in md_report
        assert "RESTART_CONTAINER" in md_report
