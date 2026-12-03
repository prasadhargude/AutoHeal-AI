"""Safety Regression Suite for Protected PostgreSQL Target, Diagnosis Mismatch, and Prometheus Queries."""

from __future__ import annotations

import asyncio
import datetime
import io
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from recovery_controller.api import app as api_app, set_api_dependencies
from recovery_controller.audit_logger import StructuredAuditLogger
from recovery_controller.contracts import ActionRequest, RecoveryActionType
from recovery_controller.controller import RecoveryController
from recovery_controller.emergency import EmergencyInterlock
from recovery_controller.executor import (
    DockerExecutionAdapter,
    KubernetesExecutionAdapter,
    RecoveryExecutor,
    SimulatedExecutionAdapter,
)
from recovery_controller.intake import IncidentContext
from recovery_controller.knowledge_base import IncidentKnowledgeBase
from recovery_controller.orchestrator import IncidentInferenceSummary, ModelOrchestrator
from recovery_controller.platform_queries import query_prometheus_metrics
from recovery_controller.policy import RecoveryPolicyEngine
from recovery_controller.registry import ActionRegistry, RegistrySecurityViolation
from recovery_controller.report_service import IncidentReportService
from recovery_controller.service_monitor import MonitoredServiceConfig, ServiceMonitor


async def _call_asgi(method: str, path: str, body: dict | None = None):
    raw_body = json.dumps(body).encode("utf-8") if body is not None else b""
    headers = [(b"content-type", b"application/json")] if body is not None else []
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }
    sent = []
    received = False

    async def receive():
        nonlocal received
        if not received:
            received = True
            return {"type": "http.request", "body": raw_body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(msg):
        sent.append(msg)

    await api_app(scope, receive, send)
    start = next(m for m in sent if m["type"] == "http.response.start")
    chunks = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return start["status"], chunks


def _pg_inference(conf: float = 0.99, is_contradictory: bool = False) -> IncidentInferenceSummary:
    return IncidentInferenceSummary(
        timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        is_anomaly=True,
        anomaly_score=0.85,
        anomaly_threshold=0.4784,
        detector_version="v1.0.0",
        predicted_fault="DATABASE_UNAVAILABLE",
        fault_confidence=conf,
        fault_probabilities={"DATABASE_UNAVAILABLE": conf, "NORMAL": 1.0 - conf},
        classifier_version="v1.0.0",
        top1_root_cause="postgres",
        ranked_candidates=["postgres", "web-service", "ai-service", "api-gateway"],
        candidate_scores={"postgres": 0.98, "web-service": 0.01, "ai-service": 0.01, "api-gateway": 0.0},
        ranker_confidence_margin=0.97,
        ranker_version="v1.0.0",
        is_contradictory=is_contradictory,
        contradiction_reasons=["Contradiction flagged"] if is_contradictory else [],
        evidence_signals=["web_error_log_count", "gw_http_5xx_rate"],
        telemetry_gaps=[],
    )


@pytest.mark.parametrize("target_alias", ["postgres", "postgresql", "autoheal-postgres", "database", "db", "PostgreSQL"])
@pytest.mark.parametrize(
    "action_type",
    [
        RecoveryActionType.RESTART_CONTAINER,
        RecoveryActionType.RESTART_DEPLOYMENT,
        RecoveryActionType.ROLLBACK_DEPLOYMENT,
        RecoveryActionType.SCALE_DEPLOYMENT,
        RecoveryActionType.FLUSH_CONNECTION_POOL,
        RecoveryActionType.CIRCUIT_BREAKER_ISOLATION,
        RecoveryActionType.RELOAD_CONFIGURATION,
        RecoveryActionType.NOOP_MONITOR,
    ],
)
def test_registry_permanently_protects_postgres_across_all_actions(target_alias: str, action_type: RecoveryActionType):
    assert ActionRegistry.is_protected(target_alias) is True
    assert "postgres" not in ActionRegistry.PERMITTED_TARGETS
    with pytest.raises(RegistrySecurityViolation, match="protected"):
        ActionRegistry.validate_action_target(action_type, target_alias)


def test_central_policy_denies_postgres_before_approval_even_with_recovery_enabled(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AUTOHEAL_RECOVERY_ENABLED", "true")
    engine = RecoveryPolicyEngine()
    inc = IncidentContext(
        incident_id="inc-pg-protected-reg",
        created_at_utc="2026-12-03T15:00:00+00:00",
        last_seen_utc="2026-12-03T15:00:00+00:00",
    )
    res = engine.evaluate_incident(
        inc,
        _pg_inference(conf=0.99),
        {"web_error_log_count": 90.0, "pg_error_log_count": 50.0, "gw_http_5xx_rate": 0.99},
    )
    assert res.is_approved is False
    assert res.outcome == "BLOCKED"
    assert res.proposed_action is None
    assert res.target_service == "postgres"
    assert "protected" in res.risk_reason.lower()


@pytest.mark.parametrize("live_flag", [False, True])
def test_docker_and_k8s_and_simulated_adapters_reject_postgres_even_with_recovery_enabled(
    monkeypatch: pytest.MonkeyPatch, live_flag: bool
):
    monkeypatch.setenv("AUTOHEAL_RECOVERY_ENABLED", "true")
    req_docker = ActionRequest(
        action_id="act-pg-1",
        incident_id="inc-pg-1",
        action_type=RecoveryActionType.RESTART_CONTAINER,
        target_resource="postgres",
        idempotency_key="idem-pg-docker",
    )

    docker_adapter = DockerExecutionAdapter(live_remediation_enabled=live_flag)
    with patch.object(docker_adapter, "_run_docker_command", return_value=(1, "", "")) as mock_docker:
        res_docker = docker_adapter.execute(req_docker)
        assert res_docker.status == "REJECTED"
        assert res_docker.infrastructure_mutated is False
        assert res_docker.details.get("security_violation") == "PROTECTED_TARGET"
        # Ensure restart/kill was never called (only pre_action inspect is allowed or none)
        for call in mock_docker.call_args_list:
            assert call.args[0][0] == "inspect"

    sim_adapter = SimulatedExecutionAdapter()
    res_sim = sim_adapter.execute(req_docker)
    assert res_sim.status == "REJECTED"
    assert res_sim.infrastructure_mutated is False
    assert res_sim.details.get("security_violation") == "PROTECTED_TARGET"

    for k8s_action in (
        RecoveryActionType.RESTART_DEPLOYMENT,
        RecoveryActionType.ROLLBACK_DEPLOYMENT,
        RecoveryActionType.SCALE_DEPLOYMENT,
    ):
        req_k8s = ActionRequest(
            action_id=f"act-k8s-{k8s_action.value}",
            incident_id="inc-pg-k8s",
            action_type=k8s_action,
            target_resource="postgres",
            parameters={"namespace": "autoheal-lab", "to_revision": 1, "replicas": 2},
            idempotency_key=f"idem-k8s-{k8s_action.value}",
        )
        # Even if misconfigured with allowlist={'postgres'}, protected guard denies first
        k8s_adapter = KubernetesExecutionAdapter(
            live_remediation_enabled=live_flag,
            allowlist={"postgres"},
            custom_command_runner=MagicMock(return_value=(0, "ok", "")),
        )
        res_k8s = k8s_adapter.execute(req_k8s)
        assert res_k8s.status == "REJECTED"
        assert res_k8s.infrastructure_mutated is False
        assert res_k8s.details.get("security_violation") == "PROTECTED_TARGET"
        k8s_adapter._custom_command_runner.assert_not_called()


def test_executor_dispatch_never_calls_adapter_for_postgres():
    mock_adapter = MagicMock(spec=SimulatedExecutionAdapter)
    executor = RecoveryExecutor(adapter=mock_adapter, allowlist={"postgres", "web-service"})
    req = ActionRequest(
        action_id="act-exec-pg",
        incident_id="inc-exec-pg",
        action_type=RecoveryActionType.RESTART_CONTAINER,
        target_resource="postgres",
        idempotency_key="idem-exec-pg",
    )
    with pytest.raises(RegistrySecurityViolation):
        executor.execute_action(req)
    mock_adapter.execute.assert_not_called()


def test_service_monitor_and_api_block_postgres_even_when_recovery_enabled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AUTOHEAL_RECOVERY_ENABLED", "true")
    kb = IncidentKnowledgeBase(storage_path=str(tmp_path / "kb.jsonl"))
    audit = StructuredAuditLogger(log_file_path=str(tmp_path / "audit.jsonl"))
    rpt = IncidentReportService(reports_dir=str(tmp_path / "reports"), knowledge_base=kb, audit_logger=audit)
    interlock = EmergencyInterlock(repo_root=tmp_path)
    ctrl = RecoveryController(dry_run=True, knowledge_base=kb, emergency_interlock=interlock)
    spy_adapter = MagicMock(spec=SimulatedExecutionAdapter)
    executor = RecoveryExecutor(adapter=spy_adapter)
    set_api_dependencies(controller=ctrl, knowledge_base=kb, executor=executor, report_service=rpt)

    # Direct API propose and simulate-dry-run against postgres must return HTTP 403
    for path, payload in [
        ("/api/incidents/inc-api-pg/actions:propose", {"fault_type": "DATABASE_UNAVAILABLE", "target_service": "postgres"}),
        ("/api/incidents/simulate-dry-run", {"scenario_id": "SCN_SVC_CRASH_WEB", "target_service": "postgres", "mode": "dry_run"}),
    ]:
        code, raw = asyncio.run(_call_asgi("POST", path, payload))
        assert code == 403
        assert "protected" in raw.decode().lower()

    # ServiceMonitor with postgres target: never dispatches executor even with AUTOHEAL_RECOVERY_ENABLED=true
    seq = [
        (False, 50.0, "503", {"status_code": 503}),
        (False, 50.0, "503", {"status_code": 503}),
        (False, 50.0, "503", {"status_code": 503}),
        (True, 10.0, None, {"status_code": 200}),
        (True, 10.0, None, {"status_code": 200}),
        (True, 10.0, None, {"status_code": 200}),
    ]
    idx = {"i": 0}

    def probe(_cfg):
        val = seq[min(idx["i"], len(seq) - 1)]
        idx["i"] += 1
        return val

    cfg = {
        "web-service": MonitoredServiceConfig(
            service_name="web-service",
            probe_type="HTTP",
            endpoint_url="http://localhost:8080/health",
            consecutive_failure_threshold=3,
            consecutive_recovery_threshold=3,
            recovery_enabled=True,
        )
    }
    mon = ServiceMonitor(
        service_configs=cfg,
        custom_probe_handler=probe,
        knowledge_base=kb,
        audit_logger=audit,
        report_service=rpt,
        orchestrator=ctrl.orchestrator,
        emergency_interlock=interlock,
        executor=spy_adapter,
        dry_run=True,
        opt_in_live_recovery=False,
    )
    for _ in range(6):
        mon.probe_service("web-service")

    spy_adapter.execute.assert_not_called()
    incidents = kb.list_incidents(limit=5)
    assert len(incidents) == 1
    full_inc = kb.get_incident(incidents[0]["incident_id"])
    assert len(full_inc["actions"]) == 0
    verif = full_inc["verifications"][0]
    assert verif["action_id"] == "unassigned"


def test_orchestrator_preserves_prediction_and_flags_postgres_contradiction():
    repo_root = Path(__file__).resolve().parent.parent.parent
    orch = ModelOrchestrator(repo_root=repo_root)
    window = {
        "gw_availability": 1.0,
        "gw_request_rate": 25.0,
        "gw_http_5xx_rate": 0.5,
        "web_availability": 0.0,
        "web_request_rate": 24.0,
        "web_http_5xx_rate": 0.85,
        "web_error_log_count": 45.0,
        "ai_availability": 1.0,
        "ai_request_rate": 5.0,
        "pg_availability": 1.0,
        "pg_error_log_count": 0.0,
    }
    summary = orch.diagnose_window(window)
    assert summary.predicted_fault == "DATABASE_UNAVAILABLE"
    assert summary.top1_root_cause == "postgres"
    assert summary.is_contradictory is True
    assert summary.diagnosis_epistemic_status == "CONTRADICTED_HYPOTHESIS"
    assert any("pg_availability=1.0" in w for w in summary.diagnostic_warnings)


def test_query_prometheus_metrics_filters_nan_and_surfaces_real_series():
    class _FakeResp:
        def __init__(self, payload: dict):
            self.status = 200
            self._data = json.dumps(payload).encode("utf-8")

        def read(self):
            return self._data

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def fake_urlopen(req, timeout=1.0):
        url = req.full_url
        if "process_resident_memory_bytes" in url:
            return _FakeResp({"status": "success", "data": {"result": [{"metric": {"job": "ai-service"}, "values": [[1700000000, "142.5"], [1700000015, "NaN"]]}]}})
        return _FakeResp({"status": "success", "data": {"result": [{"metric": {}, "values": [[1700000000, "NaN"]]}]}})

    with patch("recovery_controller.platform_queries.urllib.request.urlopen", side_effect=fake_urlopen):
        res = query_prometheus_metrics("http://prometheus:9090")
    assert res["prometheus_available"] is True
    assert res["source"] == "PROMETHEUS"
    assert res["prometheus_url"] == "http://prometheus:9090"
    assert res["series"]["process_memory_mb"][0]["values"] == [[1700000000, "142.5"]]
    assert res["series"]["latency_p95_ms"] == []

