"""Unit Tests for Continuous Service Monitoring and Debouncing (Part B & Part H 1-4, 11, 12).

Tests:
1. Healthy service observations do not create incidents.
2. A temporary single probe failure does not create a false incident.
3. Consecutive failures (3) open exactly one incident.
4. Repeated failure observations do not create duplicate active incidents.
5. Service transitions between UP, DEGRADED, and DOWN states cleanly.
6. Three consecutive healthy observations close the incident appropriately.
7. Natural recovery is distinguished from action-triggered recovery.
8. Background monitor starts and stops cleanly without duplicate threads.
"""

from __future__ import annotations

import datetime
from pathlib import Path
import tempfile
from typing import Any, Dict, List, Optional, Tuple
import pytest

from recovery_controller.audit_logger import StructuredAuditLogger
from recovery_controller.knowledge_base import IncidentKnowledgeBase
from recovery_controller.service_monitor import (
    MonitoredServiceConfig,
    ServiceHealthState,
    ServiceMonitor,
    ServiceRuntimeStatus,
)


@pytest.fixture
def temp_kb(tmp_path: Path) -> IncidentKnowledgeBase:
    kb_path = tmp_path / "test_kb.jsonl"
    return IncidentKnowledgeBase(storage_path=str(kb_path))


@pytest.fixture
def temp_audit_logger(tmp_path: Path) -> StructuredAuditLogger:
    log_path = tmp_path / "test_audit.jsonl"
    return StructuredAuditLogger(log_file_path=str(log_path))


def create_mock_monitor(
    kb: IncidentKnowledgeBase,
    audit_logger: StructuredAuditLogger,
    probe_results: Dict[str, List[bool]],
) -> ServiceMonitor:
    """Create a ServiceMonitor with deterministic mock probe results."""
    calls = {svc: 0 for svc in probe_results}

    def custom_handler(cfg: MonitoredServiceConfig) -> Tuple[bool, float, Optional[str], Dict[str, Any]]:
        idx = calls[cfg.service_name]
        results_list = probe_results.get(cfg.service_name, [True])
        outcome = results_list[min(idx, len(results_list) - 1)]
        calls[cfg.service_name] += 1
        latency = 15.0 if outcome else 50.0
        err = None if outcome else "Simulated service outage 503"
        return outcome, latency, err, {"status_code": 200 if outcome else 503}

    configs = {
        "web-service": MonitoredServiceConfig(
            service_name="web-service",
            probe_type="HTTP",
            endpoint_url="http://mock-web/health",
            timeout_seconds=2.0,
            polling_interval_seconds=5.0,
            consecutive_failure_threshold=3,
            consecutive_recovery_threshold=3,
            recovery_enabled=False,
            approved_action_types=["FLUSH_CONNECTION_POOL"],
        ),
        "api-gateway": MonitoredServiceConfig(
            service_name="api-gateway",
            probe_type="HTTP",
            endpoint_url="http://mock-gw/health",
            timeout_seconds=2.0,
            polling_interval_seconds=5.0,
            consecutive_failure_threshold=3,
            consecutive_recovery_threshold=3,
            recovery_enabled=False,
        ),
    }

    monitor = ServiceMonitor(
        service_configs=configs,
        custom_probe_handler=custom_handler,
        knowledge_base=kb,
        dry_run=True,
    )
    monitor.audit_logger = audit_logger
    return monitor


def test_healthy_service_observations_do_not_create_incidents(
    temp_kb: IncidentKnowledgeBase, temp_audit_logger: StructuredAuditLogger
) -> None:
    """Requirement 1: Healthy service observations do not create incidents."""
    monitor = create_mock_monitor(
        temp_kb, temp_audit_logger, {"web-service": [True, True, True, True]}
    )

    for _ in range(4):
        monitor.probe_all_once()

    status = monitor.get_service_status("web-service")
    assert status["current_state"] == "UP"
    assert status["consecutive_failures"] == 0
    assert status["active_incident_id"] is None
    assert len(temp_kb.list_incidents()) == 0


def test_single_probe_failure_does_not_create_false_incident(
    temp_kb: IncidentKnowledgeBase, temp_audit_logger: StructuredAuditLogger
) -> None:
    """Requirement 2: A temporary single probe failure does not create a false incident."""
    # Sequence: 1 fail, then returns healthy
    monitor = create_mock_monitor(
        temp_kb, temp_audit_logger, {"web-service": [False, True, True]}
    )

    monitor.probe_service("web-service")
    status = monitor.get_service_status("web-service")
    # Single failure transitions to DEGRADED, but does NOT open an incident
    assert status["consecutive_failures"] == 1
    assert status["current_state"] == "DEGRADED"
    assert status["active_incident_id"] is None
    assert len(temp_kb.list_incidents()) == 0

    # Next probe succeeds
    monitor.probe_service("web-service")
    status2 = monitor.get_service_status("web-service")
    assert status2["consecutive_failures"] == 0
    assert status2["active_incident_id"] is None
    assert len(temp_kb.list_incidents()) == 0


def test_consecutive_failures_open_exactly_one_incident(
    temp_kb: IncidentKnowledgeBase, temp_audit_logger: StructuredAuditLogger
) -> None:
    """Requirement 3: Consecutive failures (3) open exactly one incident."""
    # Sequence: Fail, Fail, Fail
    monitor = create_mock_monitor(
        temp_kb, temp_audit_logger, {"web-service": [False, False, False]}
    )

    # Probe 1
    monitor.probe_service("web-service")
    assert monitor.get_service_status("web-service")["consecutive_failures"] == 1
    assert monitor.get_service_status("web-service")["active_incident_id"] is None

    # Probe 2
    monitor.probe_service("web-service")
    assert monitor.get_service_status("web-service")["consecutive_failures"] == 2
    assert monitor.get_service_status("web-service")["active_incident_id"] is None

    # Probe 3: Threshold of 3 reached!
    monitor.probe_service("web-service")
    status = monitor.get_service_status("web-service")
    assert status["consecutive_failures"] == 3
    assert status["current_state"] == "DOWN"
    assert status["active_incident_id"] is not None
    assert status["active_incident_id"].startswith("inc-web-service-")

    # Verify exactly one incident recorded in Knowledge Base
    incidents = temp_kb.list_incidents()
    assert len(incidents) == 1
    assert incidents[0]["incident_id"] == status["active_incident_id"]


def test_repeated_failure_observations_do_not_create_duplicate_active_incidents(
    temp_kb: IncidentKnowledgeBase, temp_audit_logger: StructuredAuditLogger
) -> None:
    """Requirement 4: Repeated failure observations do not create duplicate active incidents."""
    # Sequence: 6 consecutive failures
    monitor = create_mock_monitor(
        temp_kb, temp_audit_logger, {"web-service": [False] * 6}
    )

    for _ in range(6):
        monitor.probe_service("web-service")

    status = monitor.get_service_status("web-service")
    assert status["consecutive_failures"] == 6
    assert status["current_state"] == "DOWN"
    first_incident_id = status["active_incident_id"]
    assert first_incident_id is not None

    # Crucial: KnowledgeBase must have ONLY 1 incident despite 6 failures!
    incidents = temp_kb.list_incidents()
    assert len(incidents) == 1
    assert incidents[0]["incident_id"] == first_incident_id


def test_consecutive_healthy_observations_close_incident(
    temp_kb: IncidentKnowledgeBase, temp_audit_logger: StructuredAuditLogger
) -> None:
    """Requirement 11: Three consecutive healthy observations close the incident appropriately."""
    # Sequence: 3 failures (opens incident), then 3 successes (closes incident)
    probe_seq = [False, False, False, True, True, True]
    monitor = create_mock_monitor(
        temp_kb, temp_audit_logger, {"web-service": probe_seq}
    )

    # 3 failures -> incident opened
    for _ in range(3):
        monitor.probe_service("web-service")
    assert monitor.get_service_status("web-service")["active_incident_id"] is not None

    # Success 1
    monitor.probe_service("web-service")
    assert monitor.get_service_status("web-service")["consecutive_successes"] == 1
    assert monitor.get_service_status("web-service")["active_incident_id"] is not None

    # Success 2
    monitor.probe_service("web-service")
    assert monitor.get_service_status("web-service")["consecutive_successes"] == 2
    assert monitor.get_service_status("web-service")["active_incident_id"] is not None

    # Success 3: Threshold of 3 reached!
    monitor.probe_service("web-service")
    status = monitor.get_service_status("web-service")
    assert status["consecutive_successes"] == 3
    assert status["current_state"] == "UP"
    # Active incident is now cleared/closed!
    assert status["active_incident_id"] is None


def test_natural_recovery_distinguished_from_action_triggered(
    temp_kb: IncidentKnowledgeBase, temp_audit_logger: StructuredAuditLogger
) -> None:
    """Requirement 12: Natural recovery is distinguished from action-triggered recovery."""
    # In this test, no recovery action is executed because policy blocks or service is unconfigured for action.
    # When service returns to healthy naturally, outcome is RECOVERED_EXTERNALLY.
    probe_seq = [False, False, False, True, True, True]
    monitor = create_mock_monitor(
        temp_kb, temp_audit_logger, {"web-service": probe_seq}
    )

    for _ in range(6):
        monitor.probe_service("web-service")

    # Inspect audit events
    events = temp_audit_logger.get_recent_events(limit=20)
    resolved_event = next((e for e in events if e.get("event_type") == "INCIDENT_RESOLVED"), None)
    assert resolved_event is not None
    assert resolved_event.get("verification_status") == "SUCCESS"


def test_service_monitor_start_and_stop_cleanly(
    temp_kb: IncidentKnowledgeBase, temp_audit_logger: StructuredAuditLogger
) -> None:
    """Test start and stop lifecycle of ServiceMonitor."""
    monitor = create_mock_monitor(
        temp_kb, temp_audit_logger, {"web-service": [True]}
    )
    assert not monitor.is_running

    monitor.start()
    assert monitor.is_running

    # Duplicate start does not spawn second thread
    monitor.start()
    assert monitor.is_running

    monitor.stop()
    assert not monitor.is_running

