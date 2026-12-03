"""Phase C Tests: HITL Authorization Gate, Snapshot/Rollback, and Active Health Probing.

Covers:
    C1 — Human-in-the-Loop (HITL) approval gate (HMAC tokens, single-use nonces, 120s TTL)
    C2 — Pre-action snapshots and action-specific rollback feasibility matrix
    C3 — Active health probing and multi-stage verification
    C4 — Persistent SQLite budget store and OS-native audit file locking
    C5 — Adversarial token verification, replay prevention, and failure handling
"""

from __future__ import annotations

import copy
import datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
from typing import Any, Dict, List, Optional
import uuid

import pytest

from recovery_controller.contracts import (
    ApprovalStatus,
    IncidentLifecycleState,
    IncidentStateMachine,
    IllegalLifecycleTransitionError,
    RecoveryActionType,
    RecoveryActionStatus,
    RecoveryProposal,
)
from recovery_controller.approval import (
    ApprovalGate,
    ApprovalRequest,
    ApprovalToken,
    OperatorIdentity,
    ApprovalDecision,
    ApprovalTokenStore,
    FakeApprovalProvider,
    ApprovalError,
    TokenExpiredError,
    TokenForgedError,
    TokenReplayError,
    TokenRevokedError,
    TokenParameterMismatchError,
    OperatorAuthenticationError,
    ApprovalTimeoutError,
    compute_proposal_digest,
    compute_token_canonical_bytes,
    generate_token_signature,
)
from recovery_controller.snapshot import (
    PreActionSnapshot,
    SnapshotManager,
    validate_snapshot,
    SnapshotError,
    SnapshotValidationError,
    compute_snapshot_checksum,
)
from recovery_controller.rollback import (
    RollbackCoordinator,
    RollbackExecutionResult,
    ActionRollbackSpec,
    ROLLBACK_FEASIBILITY_MATRIX,
    evaluate_blast_radius,
    BlastRadiusEvaluation,
)
from recovery_controller.health_probe import (
    LivenessProber,
    FakeLivenessProber,
    HealthProbeStatus,
    HealthProbeType,
    HealthProbeEvaluationResult,
    ServiceEndpointConfig,
    DEFAULT_ENDPOINT_CONFIGS,
)
from recovery_controller.budget import (
    SqliteBudgetStore,
    StorageError,
    DEFAULT_HOURLY_MUTATION_LIMIT,
    DEFAULT_ROLLING_WINDOW_SECONDS,
)
from recovery_controller.audit import RecoveryAuditLogger, _FileLockContext


# ---------------------------------------------------------------------------
# Test Helpers & Fixtures
# ---------------------------------------------------------------------------

def _utc(seconds_offset: float = 0.0) -> datetime.datetime:
    base = datetime.datetime(2026, 10, 22, 12, 0, 0, tzinfo=datetime.timezone.utc)
    return base + datetime.timedelta(seconds=seconds_offset)


def _build_test_proposal(
    incident_id: str = "inc-test-001",
    proposal_id: str = "prop-test-001",
    action: RecoveryActionType = RecoveryActionType.RESTART_CONTAINER,
    target: str = "web-service",
) -> RecoveryProposal:
    return RecoveryProposal(
        proposal_id=proposal_id,
        incident_id=incident_id,
        timestamp_utc=_utc().isoformat(),
        affected_service=target,
        candidate_services=[target],
        anomaly_score=-0.25,
        detector_version="v1.0.0",
        predicted_fault="SERVICE_CRASH",
        fault_confidence=0.88,
        classifier_version="v1.0.0",
        root_cause_service=target,
        root_cause_scores={target: 0.95},
        ranker_version="v1.0.0",
        evidence_used=["http_5xx_rate", "process_resident_memory_bytes"],
        telemetry_gaps=[],
        proposed_action=action,
        target_service=target,
        policy_outcome="APPROVED",
        policy_risk_reason="Deterministic policy passed Gate 0-6",
        approval_state="PENDING",
        action_status=RecoveryActionStatus.PROPOSED,
    )


def _build_operator(
    operator_id: str = "sre-lead-01",
    role: str = "INCIDENT_COMMANDER",
    auth_method: str = "OIDC_TOKEN",
) -> OperatorIdentity:
    return OperatorIdentity(
        operator_id=operator_id,
        role=role,
        auth_method=auth_method,
        session_id="sess-authenticated-9999",
        authenticated_at_utc=_utc().isoformat(),
    )


# ---------------------------------------------------------------------------
# C1: HITL Authorization Gate & Token Verification Tests
# ---------------------------------------------------------------------------

class TestOperatorIdentityValidation:
    """Tests that operator identity requires strong authentication proof."""

    def test_valid_operator_identity_accepted(self):
        op = _build_operator()
        assert op.operator_id == "sre-lead-01"
        assert op.role == "INCIDENT_COMMANDER"
        assert op.auth_method == "OIDC_TOKEN"

    def test_empty_operator_id_rejected(self):
        with pytest.raises(OperatorAuthenticationError, match="must be a non-empty string"):
            OperatorIdentity(
                operator_id="",
                role="SRE",
                auth_method="OIDC_TOKEN",
                session_id="sess-1",
                authenticated_at_utc=_utc().isoformat(),
            )

    def test_unsupported_auth_method_rejected(self):
        with pytest.raises(OperatorAuthenticationError, match="Unsupported authentication method"):
            OperatorIdentity(
                operator_id="sre-01",
                role="SRE",
                auth_method="BASIC_PASSWORD_INSECURE",
                session_id="sess-1",
                authenticated_at_utc=_utc().isoformat(),
            )

    def test_raw_unauthenticated_email_rejected(self):
        with pytest.raises(OperatorAuthenticationError, match="Raw unauthenticated email"):
            OperatorIdentity(
                operator_id="user@example.com",
                role="SRE",
                auth_method="UNAUTHENTICATED_INPUT",  # not in VALID_AUTH_METHODS
                session_id="sess-1",
                authenticated_at_utc=_utc().isoformat(),
            )


class TestApprovalGateAndTokenLifecycle:
    """Tests approval request creation, HMAC signing, and validation."""

    def test_create_approval_request_has_120s_ttl(self):
        gate = ApprovalGate(secret_key=b"test-secret-32-bytes-long-key!!")
        proposal = _build_test_proposal()
        t0 = _utc(0.0)

        req = gate.create_request(proposal, now=t0)
        assert req.incident_id == proposal.incident_id
        assert req.proposal_id == proposal.proposal_id
        assert req.action_type == proposal.proposed_action.value
        assert req.target_service == proposal.target_service
        assert req.status == ApprovalStatus.PENDING

        created_dt = datetime.datetime.fromisoformat(req.created_at_utc)
        expires_dt = datetime.datetime.fromisoformat(req.expires_at_utc)
        assert (expires_dt - created_dt).total_seconds() == 120.0

    def test_sign_and_verify_valid_token(self):
        gate = ApprovalGate(secret_key=b"test-secret-32-bytes-long-key!!")
        proposal = _build_test_proposal()
        operator = _build_operator()
        t0 = _utc(0.0)

        req = gate.create_request(proposal, now=t0)
        token = gate.sign_approval(req, operator=operator, now=t0 + datetime.timedelta(seconds=10))

        assert req.status == ApprovalStatus.APPROVED
        assert len(token.nonce) >= 32
        assert len(token.signature) == 64  # HMAC-SHA256 hex digest length

        # Verify and consume at t = 30s (well before 120s expiry)
        verified = gate.verify_and_consume(token, current_proposal=proposal, now=t0 + datetime.timedelta(seconds=30))
        assert verified is True

    def test_token_expired_after_120s_rejected(self):
        gate = ApprovalGate(secret_key=b"test-secret-32-bytes-long-key!!")
        proposal = _build_test_proposal()
        operator = _build_operator()
        t0 = _utc(0.0)

        req = gate.create_request(proposal, now=t0)
        token = gate.sign_approval(req, operator=operator, now=t0 + datetime.timedelta(seconds=10))

        # Attempt verification at t = 121s (expired)
        t_expired = t0 + datetime.timedelta(seconds=121.0)
        with pytest.raises(TokenExpiredError, match="expired"):
            gate.verify_and_consume(token, current_proposal=proposal, now=t_expired)

    def test_forged_token_signature_rejected(self):
        gate = ApprovalGate(secret_key=b"test-secret-32-bytes-long-key!!")
        proposal = _build_test_proposal()
        operator = _build_operator()
        t0 = _utc(0.0)

        req = gate.create_request(proposal, now=t0)
        token = gate.sign_approval(req, operator=operator, now=t0 + datetime.timedelta(seconds=10))

        # Corrupt the signature by flipping the first character
        tampered_sig = ("0" if token.signature[0] != "0" else "1") + token.signature[1:]
        tampered_token = ApprovalToken(
            token_id=token.token_id,
            request_id=token.request_id,
            incident_id=token.incident_id,
            proposal_id=token.proposal_id,
            action_type=token.action_type,
            action_parameters=token.action_parameters,
            target_service=token.target_service,
            environment=token.environment,
            policy_version=token.policy_version,
            proposal_digest=token.proposal_digest,
            operator=token.operator,
            issued_at_utc=token.issued_at_utc,
            expires_at_utc=token.expires_at_utc,
            nonce=token.nonce,
            signature=tampered_sig,
        )

        with pytest.raises(TokenForgedError, match="verification failed"):
            gate.verify_and_consume(tampered_token, current_proposal=proposal, now=t0 + datetime.timedelta(seconds=20))

    def test_replayed_nonce_rejected_atomically(self):
        gate = ApprovalGate(secret_key=b"test-secret-32-bytes-long-key!!")
        proposal = _build_test_proposal()
        operator = _build_operator()
        t0 = _utc(0.0)

        req = gate.create_request(proposal, now=t0)
        token = gate.sign_approval(req, operator=operator, now=t0 + datetime.timedelta(seconds=10))

        # First verification succeeds and consumes nonce
        first_consume = gate.verify_and_consume(token, current_proposal=proposal, now=t0 + datetime.timedelta(seconds=20))
        assert first_consume is True

        # Second verification with same token/nonce is rejected as replay
        with pytest.raises(TokenReplayError, match="already been consumed"):
            gate.verify_and_consume(token, current_proposal=proposal, now=t0 + datetime.timedelta(seconds=25))

    def test_concurrent_nonce_consumption_only_one_succeeds(self):
        """Proof that two concurrent callers cannot consume the same authorization token."""
        gate = ApprovalGate(secret_key=b"test-secret-32-bytes-long-key!!")
        proposal = _build_test_proposal()
        operator = _build_operator()
        t0 = _utc(0.0)

        req = gate.create_request(proposal, now=t0)
        token = gate.sign_approval(req, operator=operator, now=t0 + datetime.timedelta(seconds=5))

        success_count = 0
        replay_count = 0
        barrier = threading.Barrier(5)

        def worker():
            nonlocal success_count, replay_count
            barrier.wait()
            try:
                gate.verify_and_consume(token, current_proposal=proposal, now=t0 + datetime.timedelta(seconds=10))
                success_count += 1
            except TokenReplayError:
                replay_count += 1

        threads = [threading.Thread(target=worker) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert success_count == 1, "Exactly one thread must consume the single-use nonce"
        assert replay_count == 4, "All 4 competing threads must be rejected with TokenReplayError"

    def test_parameter_mutation_after_signing_rejected(self):
        gate = ApprovalGate(secret_key=b"test-secret-32-bytes-long-key!!")
        proposal = _build_test_proposal(action=RecoveryActionType.RESTART_CONTAINER, target="web-service")
        operator = _build_operator()
        t0 = _utc(0.0)

        req = gate.create_request(proposal, now=t0)
        token = gate.sign_approval(req, operator=operator, now=t0 + datetime.timedelta(seconds=5))

        # Now suppose an adversary or bug mutates the proposal target to "postgres"
        mutated_proposal = copy.copy(proposal)
        mutated_proposal.target_service = "postgres"

        with pytest.raises(TokenParameterMismatchError, match="target_service"):
            gate.verify_and_consume(token, current_proposal=mutated_proposal, now=t0 + datetime.timedelta(seconds=10))

    def test_action_mutation_after_signing_rejected(self):
        gate = ApprovalGate(secret_key=b"test-secret-32-bytes-long-key!!")
        proposal = _build_test_proposal(action=RecoveryActionType.RESTART_CONTAINER, target="web-service")
        operator = _build_operator()
        t0 = _utc(0.0)

        req = gate.create_request(proposal, now=t0)
        token = gate.sign_approval(req, operator=operator, now=t0 + datetime.timedelta(seconds=5))

        # Mutate proposed action to FLUSH_CONNECTION_POOL
        mutated_proposal = copy.copy(proposal)
        mutated_proposal.proposed_action = RecoveryActionType.FLUSH_CONNECTION_POOL

        with pytest.raises(TokenParameterMismatchError, match="action_type"):
            gate.verify_and_consume(token, current_proposal=mutated_proposal, now=t0 + datetime.timedelta(seconds=10))

    def test_revoked_token_rejected(self):
        gate = ApprovalGate(secret_key=b"test-secret-32-bytes-long-key!!")
        proposal = _build_test_proposal()
        operator = _build_operator()
        t0 = _utc(0.0)

        req = gate.create_request(proposal, now=t0)
        token = gate.sign_approval(req, operator=operator, now=t0 + datetime.timedelta(seconds=5))

        # Revoke the token
        gate.token_store.revoke_token(token.token_id, reason="Emergency operator abort")

        with pytest.raises(TokenRevokedError, match="was revoked"):
            gate.verify_and_consume(token, current_proposal=proposal, now=t0 + datetime.timedelta(seconds=10))

    def test_timeout_escalates_and_never_defaults_to_approval(self):
        gate = ApprovalGate(secret_key=b"test-secret-32-bytes-long-key!!")
        proposal = _build_test_proposal()
        t0 = _utc(0.0)

        req = gate.create_request(proposal, now=t0)
        assert req.status == ApprovalStatus.PENDING

        # Check timeout at t = 125s
        is_timed_out = gate.check_timeout(req, now=t0 + datetime.timedelta(seconds=125.0))
        assert is_timed_out is True
        assert req.status == ApprovalStatus.TIMEOUT

        # Attempting to sign timed-out request raises TokenExpiredError
        operator = _build_operator()
        with pytest.raises(TokenExpiredError, match="expired"):
            gate.sign_approval(req, operator=operator, now=t0 + datetime.timedelta(seconds=126.0))

    def test_explicit_operator_rejection(self):
        gate = ApprovalGate(secret_key=b"test-secret-32-bytes-long-key!!")
        proposal = _build_test_proposal()
        operator = _build_operator()
        t0 = _utc(0.0)

        req = gate.create_request(proposal, now=t0)
        decision = gate.reject_request(req, operator=operator, reason="High user traffic window", now=t0 + datetime.timedelta(seconds=10))

        assert decision.decision == ApprovalStatus.REJECTED
        assert req.status == ApprovalStatus.REJECTED
        assert decision.token is None
        assert decision.reason == "High user traffic window"


# ---------------------------------------------------------------------------
# C2: Pre-Action Snapshots & Rollback Feasibility Tests
# ---------------------------------------------------------------------------

class TestPreActionSnapshotValidation:
    """Tests pre-action snapshot integrity, freshness, and completeness."""

    def test_capture_and_validate_fresh_snapshot(self):
        mgr = SnapshotManager(default_freshness_ttl=60.0)
        t0 = _utc(0.0)
        snap = mgr.capture_snapshot("inc-1", RecoveryActionType.FLUSH_CONNECTION_POOL, "web-service", now=t0)

        assert snap.is_complete is True
        assert snap.action_type == RecoveryActionType.FLUSH_CONNECTION_POOL
        assert snap.target_service == "web-service"
        assert len(snap.checksum) == 64

        # Validate at t = 10s (fresh)
        validate_snapshot(snap, RecoveryActionType.FLUSH_CONNECTION_POOL, "web-service", now=t0 + datetime.timedelta(seconds=10))

    def test_missing_snapshot_fails_closed(self):
        with pytest.raises(SnapshotValidationError, match="missing"):
            validate_snapshot(None, RecoveryActionType.RESTART_CONTAINER, "web-service")

    def test_stale_snapshot_fails_closed(self):
        mgr = SnapshotManager(default_freshness_ttl=60.0)
        t0 = _utc(0.0)
        snap = mgr.capture_snapshot("inc-1", RecoveryActionType.RELOAD_CONFIGURATION, "ai-service", now=t0)

        # Validate at t = 61s (expired TTL)
        with pytest.raises(SnapshotValidationError, match="stale"):
            validate_snapshot(snap, RecoveryActionType.RELOAD_CONFIGURATION, "ai-service", now=t0 + datetime.timedelta(seconds=61.0))

    def test_incomplete_snapshot_fails_closed(self):
        mgr = SnapshotManager()
        t0 = _utc(0.0)
        snap = mgr.capture_snapshot("inc-1", RecoveryActionType.RESTART_CONTAINER, "web-service", is_complete=False, now=t0)

        with pytest.raises(SnapshotValidationError, match="incomplete"):
            validate_snapshot(snap, RecoveryActionType.RESTART_CONTAINER, "web-service", now=t0)

    def test_corrupted_snapshot_checksum_fails_closed(self):
        mgr = SnapshotManager()
        t0 = _utc(0.0)
        snap = mgr.capture_snapshot("inc-1", RecoveryActionType.FLUSH_CONNECTION_POOL, "web-service", now=t0)

        # Alter checksum
        bad_snap = PreActionSnapshot(
            snapshot_id=snap.snapshot_id,
            incident_id=snap.incident_id,
            action_type=snap.action_type,
            target_service=snap.target_service,
            captured_at_utc=snap.captured_at_utc,
            freshness_ttl_seconds=snap.freshness_ttl_seconds,
            state_data=snap.state_data,
            is_complete=snap.is_complete,
            checksum="0" * 64,
        )

        with pytest.raises(SnapshotValidationError, match="checksum mismatch"):
            validate_snapshot(bad_snap, RecoveryActionType.FLUSH_CONNECTION_POOL, "web-service", now=t0)

    def test_target_mismatch_fails_closed(self):
        mgr = SnapshotManager()
        t0 = _utc(0.0)
        snap = mgr.capture_snapshot("inc-1", RecoveryActionType.RESTART_CONTAINER, "web-service", now=t0)

        with pytest.raises(SnapshotValidationError, match="target"):
            validate_snapshot(snap, RecoveryActionType.RESTART_CONTAINER, "postgres", now=t0)


class TestActionSpecificRollbackFeasibility:
    """Tests that irreversible actions (container restart) are flagged infeasible and escalate."""

    def test_restart_container_strictly_infeasible_and_escalates(self):
        """CRITICAL: Verifies container restart is NEVER claimed as reversible."""
        coordinator = RollbackCoordinator()
        mgr = SnapshotManager()
        t0 = _utc(0.0)

        snap = mgr.capture_snapshot("inc-100", RecoveryActionType.RESTART_CONTAINER, "web-service", now=t0)
        result = coordinator.execute_rollback(snap, reason="Post-restart health check failed", now=t0)

        assert result.status == "ROLLBACK_INFEASIBLE_ESCALATED"
        assert result.is_reversible is False
        assert result.quarantine_applied_seconds == 600.0
        assert "Irreversible" in result.audit_note or "infeasible" in result.audit_note.lower()

        # Service must now be in quarantine
        assert coordinator.is_service_quarantined("web-service", now=t0 + datetime.timedelta(seconds=100)) is True
        assert coordinator.is_service_quarantined("web-service", now=t0 + datetime.timedelta(seconds=601)) is False

    def test_circuit_breaker_isolation_rollback_feasible(self):
        coordinator = RollbackCoordinator()
        mgr = SnapshotManager()
        t0 = _utc(0.0)

        snap = mgr.capture_snapshot("inc-101", RecoveryActionType.CIRCUIT_BREAKER_ISOLATION, "api-gateway", now=t0)
        result = coordinator.execute_rollback(snap, reason="Blast radius exceeded", now=t0)

        assert result.status == "ROLLED_BACK"
        assert result.is_reversible is True
        assert result.quarantine_applied_seconds == 600.0

    def test_reload_configuration_rollback_feasible(self):
        coordinator = RollbackCoordinator()
        mgr = SnapshotManager()
        t0 = _utc(0.0)

        snap = mgr.capture_snapshot("inc-102", RecoveryActionType.RELOAD_CONFIGURATION, "ai-service", now=t0)
        result = coordinator.execute_rollback(snap, reason="Service crash on bad config", now=t0)

        assert result.status == "ROLLED_BACK"
        assert result.is_reversible is True


class TestBlastRadiusMonitoring:
    """Tests post-action blast radius calculation and divide-by-zero protection."""

    def test_blast_radius_within_limits(self):
        eval_res = evaluate_blast_radius("web-service", baseline_error_rate=0.02, current_error_rate=0.03)
        assert eval_res.exceeded is False

    def test_blast_radius_exceeded_both_abs_and_rel(self):
        # Baseline = 0.02, current = 0.10. Abs increase = 0.08 (> 0.05), rel increase = 4.0 (> 0.50)
        eval_res = evaluate_blast_radius("web-service", baseline_error_rate=0.02, current_error_rate=0.10)
        assert eval_res.exceeded is True
        assert eval_res.absolute_increase == 0.08

    def test_blast_radius_zero_baseline_divide_by_zero_protection(self):
        """Proof that baseline_error_rate == 0.0 does NOT cause ZeroDivisionError."""
        # Baseline = 0.0, current = 0.02 (< abs_threshold 0.05) -> not exceeded
        res1 = evaluate_blast_radius("web-service", baseline_error_rate=0.0, current_error_rate=0.02)
        assert res1.exceeded is False

        # Baseline = 0.0, current = 0.08 (> abs_threshold 0.05) -> exceeded
        res2 = evaluate_blast_radius("web-service", baseline_error_rate=0.0, current_error_rate=0.08)
        assert res2.exceeded is True


# ---------------------------------------------------------------------------
# C3: Active Health Probing & Multi-Stage Verification Tests
# ---------------------------------------------------------------------------

class TestActiveHealthProbing:
    """Tests active liveness probing, timeouts, and consecutive healthy check requirements."""

    def test_fake_prober_consecutive_successes_verifies_healthy(self):
        prober = FakeLivenessProber(canned_status=HealthProbeStatus.HEALTHY)
        res = prober.execute_probe("web-service", now=_utc())

        assert res.is_healthy is True
        assert res.status == HealthProbeStatus.HEALTHY
        assert res.consecutive_successes == 2

    def test_fake_prober_unhealthy_outcome(self):
        prober = FakeLivenessProber(canned_status=HealthProbeStatus.UNHEALTHY)
        res = prober.execute_probe("web-service", now=_utc())

        assert res.is_healthy is False
        assert res.status == HealthProbeStatus.UNHEALTHY
        assert res.consecutive_successes == 0

    def test_consecutive_successes_reset_on_intermittent_failure(self):
        # 1 failure followed by successes: requires consecutive checks
        prober = FakeLivenessProber(canned_status=HealthProbeStatus.HEALTHY, fails_remaining=1)
        res = prober.execute_probe("web-service", now=_utc())

        # Attempt 1: UNHEALTHY. Attempt 2: HEALTHY. Attempt 3: HEALTHY. Total consecutive = 2.
        assert res.is_healthy is True
        assert res.total_attempts == 3
        assert res.consecutive_successes == 2

    def test_unknown_service_endpoint_fails_cleanly(self):
        prober = FakeLivenessProber()
        res = prober.execute_probe("non-existent-service", now=_utc())

        assert res.is_healthy is False
        assert res.status == HealthProbeStatus.UNKNOWN
        assert "No endpoint configuration" in res.details.get("error", "")

    def test_default_endpoints_never_use_localhost(self):
        """CRITICAL: Proof that default endpoints use container service names, never localhost."""
        for service_name, config in DEFAULT_ENDPOINT_CONFIGS.items():
            assert config.host != "localhost", f"Endpoint for {service_name} must not be 'localhost'"
            assert config.host != "127.0.0.1", f"Endpoint for {service_name} must not be '127.0.0.1'"


# ---------------------------------------------------------------------------
# C4: Persistence & Cross-Process File Locking Tests
# ---------------------------------------------------------------------------

class TestSqliteBudgetStorePersistenceAndRestart:
    """Tests that cooldown timestamps, mutation history, and lock state survive process restarts."""

    def test_sqlite_store_preserves_state_across_reconnect(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test_budget.db"
            t0 = _utc(0.0)

            # Instance 1: write cooldown and mutation
            store1 = SqliteBudgetStore(db_path=db_path)
            store1.record_target_action("web-service", now=t0)
            store1.record_global_action(now=t0)
            store1.record_mutation(now=t0)

            assert store1.get_target_last_action("web-service") == t0
            assert store1.get_global_last_action() == t0
            assert store1.count_mutations_in_window(now=t0) == 1

            # Simulate process crash / shutdown: delete store1 reference
            del store1

            # Instance 2 (simulating fresh controller process after restart):
            store2 = SqliteBudgetStore(db_path=db_path)

            # State must be fully preserved from SQLite database!
            assert store2.get_target_last_action("web-service") == t0
            assert store2.get_global_last_action() == t0
            assert store2.count_mutations_in_window(now=t0) == 1

    def test_sqlite_store_atomic_slot_reservation(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test_budget_atomic.db"
            store = SqliteBudgetStore(db_path=db_path, hourly_limit=3)
            t0 = _utc(0.0)

            # Reserve slot 1, 2, 3
            assert store.reserve_mutation_slot(now=t0) is True
            assert store.reserve_mutation_slot(now=t0 + datetime.timedelta(seconds=10)) is True
            assert store.reserve_mutation_slot(now=t0 + datetime.timedelta(seconds=20)) is True

            # Slot 4 must be rejected (budget full)
            assert store.reserve_mutation_slot(now=t0 + datetime.timedelta(seconds=30)) is False
            assert store.count_mutations_in_window(now=t0 + datetime.timedelta(seconds=30)) == 3

    def test_sqlite_store_old_mutations_expire_from_window(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test_budget_expiry.db"
            store = SqliteBudgetStore(db_path=db_path, hourly_limit=3, rolling_window_seconds=3600.0)
            t0 = _utc(0.0)

            store.record_mutation(now=t0)
            store.record_mutation(now=t0 + datetime.timedelta(seconds=100))

            # At t = 100s: 2 mutations in window
            assert store.count_mutations_in_window(now=t0 + datetime.timedelta(seconds=100)) == 2

            # At t = 3650s: first mutation at t=0 has expired (> 3600s), only 1 remains
            assert store.count_mutations_in_window(now=t0 + datetime.timedelta(seconds=3650)) == 1

            # At t = 3750s: both have expired
            assert store.count_mutations_in_window(now=t0 + datetime.timedelta(seconds=3750)) == 0

    def test_sqlite_corrupt_database_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "corrupt_budget.db"
            # Write junk binary bytes into SQLite file to simulate disk corruption
            with open(db_path, "wb") as f:
                f.write(b"NOT A SQLITE DATABASE CORRUPTED DATA")

            with pytest.raises(StorageError):
                SqliteBudgetStore(db_path=db_path)


class TestCrossProcessFileLocking:
    """Tests native OS cross-process file locking for the audit ledger."""

    def test_file_lock_context_acquires_and_releases(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            test_file = Path(tmpdir) / "lock_test.log"
            with open(test_file, "w") as f:
                f.write("initial\n")

            with open(test_file, "a") as f:
                with _FileLockContext(f):
                    f.write("locked line\n")
                    f.flush()

            # Read back
            with open(test_file, "r") as f:
                content = f.read()
            assert "locked line" in content


# ---------------------------------------------------------------------------
# C5: Combined Safety and Lifecycle Progression Invariants
# ---------------------------------------------------------------------------

class TestLifecycleProgressionWithHITL:
    """Tests incident state machine progression with HITL approval gate."""

    def test_action_proposed_to_awaiting_approval(self):
        sm = IncidentStateMachine(incident_id="inc-test-hitl")
        sm.transition_to(IncidentLifecycleState.DIAGNOSED)
        sm.transition_to(IncidentLifecycleState.ROOT_CAUSE_RANKED)
        sm.transition_to(IncidentLifecycleState.POLICY_EVALUATION)
        sm.transition_to(IncidentLifecycleState.ACTION_PROPOSED)

        # Transition to AWAITING_APPROVAL
        sm.transition_to(IncidentLifecycleState.AWAITING_APPROVAL, reason="HITL gate engaged")
        assert sm.current_state == IncidentLifecycleState.AWAITING_APPROVAL

        # Transition to DRY_RUN upon approval
        sm.transition_to(IncidentLifecycleState.DRY_RUN, reason="ApprovalToken verified")
        assert sm.current_state == IncidentLifecycleState.DRY_RUN

        sm.transition_to(IncidentLifecycleState.VERIFICATION)
        sm.transition_to(IncidentLifecycleState.RESOLVED)
        assert sm.current_state == IncidentLifecycleState.RESOLVED

    def test_awaiting_approval_to_escalated_on_rejection_or_timeout(self):
        sm = IncidentStateMachine(incident_id="inc-test-timeout")
        sm.transition_to(IncidentLifecycleState.DIAGNOSED)
        sm.transition_to(IncidentLifecycleState.ROOT_CAUSE_RANKED)
        sm.transition_to(IncidentLifecycleState.POLICY_EVALUATION)
        sm.transition_to(IncidentLifecycleState.ACTION_PROPOSED)
        sm.transition_to(IncidentLifecycleState.AWAITING_APPROVAL)

        # Rejection or timeout leads directly to ESCALATED
        sm.transition_to(IncidentLifecycleState.ESCALATED, reason="Operator timeout after 120s")
        assert sm.current_state == IncidentLifecycleState.ESCALATED
