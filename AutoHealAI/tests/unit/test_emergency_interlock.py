"""Unit and Safety Isolation Tests for Emergency Interlocks (Phase A: A2).

Validates:
1. Sentinel file absent -> passes interlock check.
2. Sentinel file present -> raises EmergencyStopError (SENTINEL).
3. Environment variable unset -> raises EmergencyStopError (ENV_VAR, disabled by default).
4. Environment variable set to 'false' / '0' / 'no' -> raises EmergencyStopError (ENV_VAR).
5. Environment variable set to arbitrary non-empty string (e.g. 'enabled') -> raises EmergencyStopError.
6. Environment variable set to 'true' / '1' / 'yes' -> passes interlock check.
7. Emergency stop triggered before proposal progression -> policy_outcome="EMERGENCY_STOPPED", state=ESCALATED, audit event recorded, no proposal created.
8. Emergency stop triggered during pending verification observation -> incident escalated, audit event recorded, proposal suppressed.
9. When recovery is disabled, observation and diagnosis continue strictly read-only.
10. Actuator isolation invariants remain enforced independently (zero subprocess, docker, or live commands).
"""

from __future__ import annotations

import datetime
from pathlib import Path
import tempfile
from typing import Any, Dict
from unittest.mock import patch
import pytest

from recovery_controller.contracts import (
    IncidentLifecycleState,
    RecoveryActionStatus,
    RecoveryProposal,
)
from recovery_controller.controller import RecoveryController, IncidentReport
from recovery_controller.emergency import (
    EmergencyInterlock,
    EmergencyStopError,
    build_default_interlock,
)


@pytest.fixture
def clean_interlock_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Fixture providing clean temporary paths and controlled env for interlock tests."""
    sentinel_path = tmp_path / "run" / "RECOVERY_EMERGENCY_DISABLE"
    sentinel_path.parent.mkdir(parents=True, exist_ok=True)
    return sentinel_path


def test_sentinel_absent_and_env_enabled(monkeypatch: pytest.MonkeyPatch, clean_interlock_env: Path):
    """Interlock passes when sentinel is absent and env var is explicitly true."""
    monkeypatch.setenv("AUTOHEAL_RECOVERY_ENABLED", "true")
    interlock = EmergencyInterlock(sentinel_path=clean_interlock_env)

    # Should not raise
    interlock.check()
    assert interlock.is_recovery_enabled() is True


def test_sentinel_present_blocks_recovery(monkeypatch: pytest.MonkeyPatch, clean_interlock_env: Path):
    """Interlock raises EmergencyStopError with source='SENTINEL' when sentinel file exists."""
    monkeypatch.setenv("AUTOHEAL_RECOVERY_ENABLED", "true")
    clean_interlock_env.write_text("EMERGENCY STOP OPERATOR ENGAGED", encoding="utf-8")

    interlock = EmergencyInterlock(sentinel_path=clean_interlock_env)
    assert clean_interlock_env.exists()

    with pytest.raises(EmergencyStopError) as exc_info:
        interlock.check()

    assert exc_info.value.source == "SENTINEL"
    assert "Emergency-stop sentinel file detected" in str(exc_info.value)
    assert interlock.is_recovery_enabled() is False


@pytest.mark.parametrize("val", [None, "", "false", "0", "no", "disabled", "random_string"])
def test_env_var_disabled_by_default_or_invalid(monkeypatch: pytest.MonkeyPatch, clean_interlock_env: Path, val: str | None):
    """Recovery is disabled by default when env var is unset, false, or non-true string."""
    if val is None:
        monkeypatch.delenv("AUTOHEAL_RECOVERY_ENABLED", raising=False)
    else:
        monkeypatch.setenv("AUTOHEAL_RECOVERY_ENABLED", val)

    interlock = EmergencyInterlock(sentinel_path=clean_interlock_env)

    with pytest.raises(EmergencyStopError) as exc_info:
        interlock.check()

    assert exc_info.value.source == "ENV_VAR"
    assert interlock.is_recovery_enabled() is False


@pytest.mark.parametrize("val", ["true", "True", "TRUE", "1", "yes", "YES"])
def test_env_var_accepted_true_values(monkeypatch: pytest.MonkeyPatch, clean_interlock_env: Path, val: str):
    """Accepted true values explicitly enable recovery when sentinel is absent."""
    monkeypatch.setenv("AUTOHEAL_RECOVERY_ENABLED", val)
    interlock = EmergencyInterlock(sentinel_path=clean_interlock_env)

    interlock.check()
    assert interlock.is_recovery_enabled() is True


def test_emergency_stop_before_proposal_progression(
    clean_interlock_env: Path,
    monkeypatch: pytest.MonkeyPatch,
    web_crash_window: Dict[str, Any],
):
    """Controller halts before ACTION_PROPOSED when emergency stop is active."""
    # Place sentinel to engage emergency stop
    clean_interlock_env.write_text("STOP", encoding="utf-8")
    monkeypatch.setenv("AUTOHEAL_RECOVERY_ENABLED", "true")

    with tempfile.TemporaryDirectory() as tmpdir:
        interlock = EmergencyInterlock(sentinel_path=clean_interlock_env)
        controller = RecoveryController(
            dry_run=True,
            audit_log_dir=Path(tmpdir),
            emergency_interlock=interlock,
        )

        with patch("subprocess.run") as mock_subproc, \
             patch("os.system") as mock_os:

            report = controller.process_telemetry_window(web_crash_window)

            # Diagnosis and anomaly detection still occurred in read-only mode
            assert report.is_anomaly is True
            assert report.predicted_fault == "SERVICE_CRASH"
            assert report.root_cause_service == "web-service"

            # But progression to ACTION_PROPOSED or execution was blocked
            assert report.policy_outcome == "EMERGENCY_STOPPED"
            assert report.lifecycle_state == IncidentLifecycleState.ESCALATED
            assert report.proposed_action is None
            assert report.dry_run_executed is False
            assert report.infrastructure_mutated is False

            # Invariants: no actuator called
            assert mock_subproc.call_count == 0
            assert mock_os.call_count == 0

            # Audit record written
            audit_events = controller.audit_logger.read_events(report.incident_id)
            event_types = [e["event_type"] for e in audit_events]
            assert "EMERGENCY_STOP_TRIGGERED" in event_types


def test_emergency_stop_during_pending_verification_lifecycle(
    clean_interlock_env: Path,
    monkeypatch: pytest.MonkeyPatch,
    web_crash_window: Dict[str, Any],
    nominal_window: Dict[str, Any],
):
    """Controller aborts pending verification and escalates incident if emergency stop triggers."""
    monkeypatch.setenv("AUTOHEAL_RECOVERY_ENABLED", "true")

    with tempfile.TemporaryDirectory() as tmpdir:
        interlock = EmergencyInterlock(sentinel_path=clean_interlock_env)
        controller = RecoveryController(
            dry_run=True,
            audit_log_dir=Path(tmpdir),
            emergency_interlock=interlock,
        )

        # Step 1: Initial crash triggers proposal & dry-run -> moves to VERIFICATION
        rep1 = controller.process_telemetry_window(web_crash_window)
        assert rep1.policy_outcome == "APPROVED"
        assert rep1.lifecycle_state == IncidentLifecycleState.VERIFICATION

        # Step 2: Now place emergency sentinel during verification observation
        clean_interlock_env.write_text("STOP VERIFICATION", encoding="utf-8")

        # Step 3: Next telemetry window arrives during verification observation
        rep2 = controller.process_telemetry_window(nominal_window, elapsed_seconds_since_action=10.0)

        # Verification must abort, transition to ESCALATED, and record emergency stop
        assert rep2.policy_outcome == "EMERGENCY_STOPPED"
        assert rep2.lifecycle_state == IncidentLifecycleState.ESCALATED
        assert rep2.dry_run_executed is False

        audit_events = controller.audit_logger.read_events(rep1.incident_id)
        event_types = [e["event_type"] for e in audit_events]
        assert "EMERGENCY_STOP_TRIGGERED" in event_types

