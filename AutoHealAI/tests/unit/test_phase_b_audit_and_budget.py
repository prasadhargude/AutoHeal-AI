"""Phase B Tests: Hash-Chained Audit Ledger and Recovery Budget Controls.

Tests for:
    B1 — Tamper-evident hash-chained audit ledger (recovery_controller/audit.py)
    B2 — Recovery cooldown and budget controls (recovery_controller/budget.py +
         recovery_controller/policy.py)

Design principles:
    - All tests are isolated.  No production ledger files are read or written.
    - Deterministic clocks (datetime.datetime objects) are injected so no sleep()
      calls are needed.
    - No Docker daemon, Kubernetes API, or real infrastructure is contacted.
    - The audit module's portalocker dependency is tested via the threading lock
      path; cross-process testing is out-of-scope for unit tests.
    - Phase A emergency-interlock and taxonomy-guard invariants are preserved and
      verified via the combined policy engine tests.
"""

from __future__ import annotations

import copy
import datetime
import hashlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock, patch
import tempfile
import uuid

import pytest

from recovery_controller.audit import (
    GENESIS_HASH,
    SCHEMA_VERSION,
    LedgerIntegrityError,
    RecoveryAuditLogger,
    _canonical_bytes,
    _compute_record_hash,
)
from recovery_controller.budget import (
    BudgetExhaustedError,
    CooldownActiveError,
    DEFAULT_GLOBAL_COOLDOWN_SECONDS,
    DEFAULT_HOURLY_MUTATION_LIMIT,
    DEFAULT_LOCK_LEASE_SECONDS,
    DEFAULT_PER_TARGET_COOLDOWN_SECONDS,
    DEFAULT_ROLLING_WINDOW_SECONDS,
    InMemoryBudgetStore,
    LockAcquisitionError,
    RecoveryBudgetGuard,
    RecoveryOperationLock,
)
from recovery_controller.policy import (
    SUPPORTED_FAULT_CLASSES,
    RecoveryPolicyEngine,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _utc(offset_seconds: float = 0.0) -> datetime.datetime:
    """Return a fixed UTC datetime, optionally offset by seconds."""
    base = datetime.datetime(2026, 1, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)
    return base + datetime.timedelta(seconds=offset_seconds)


def _make_logger(tmp_path: Path, clock_offset: float = 0.0) -> RecoveryAuditLogger:
    """Create an isolated logger using tmp_path with an injectable clock."""
    def _clock():
        return _utc(clock_offset)
    return RecoveryAuditLogger(log_dir=tmp_path, _clock=_clock)


def _make_logger_realclock(tmp_path: Path) -> RecoveryAuditLogger:
    return RecoveryAuditLogger(log_dir=tmp_path)


def _first_record(logger: RecoveryAuditLogger) -> Dict[str, Any]:
    events = logger.read_events()
    assert events, "No events in ledger"
    return events[0]


def _append_one(logger: RecoveryAuditLogger, event_type: str = "TEST_EVENT") -> Dict[str, Any]:
    return logger.log_event(
        event_type=event_type,
        incident_id="inc_test_001",
        lifecycle_state="DETECTED",
        details={"msg": "test"},
    )


# ---------------------------------------------------------------------------
# B1.1 — Genesis and canonical hash construction
# ---------------------------------------------------------------------------

class TestGenesisAndHashing:
    def test_genesis_hash_is_64_zeros(self):
        assert GENESIS_HASH == "0" * 64

    def test_canonical_bytes_excludes_current_hash(self):
        record = {"a": 1, "b": 2, "previous_record_hash": GENESIS_HASH}
        b = _canonical_bytes(record)
        decoded = json.loads(b.decode("utf-8"))
        assert "current_record_hash" not in decoded

    def test_canonical_bytes_raises_if_current_hash_included(self):
        record = {"current_record_hash": "abc", "previous_record_hash": GENESIS_HASH}
        with pytest.raises(ValueError, match="current_record_hash"):
            _canonical_bytes(record)

    def test_canonical_bytes_sorted_keys(self):
        record = {"z": 1, "a": 2, "m": 3, "previous_record_hash": GENESIS_HASH}
        b = _canonical_bytes(record)
        # Keys in resulting JSON must be alphabetically sorted
        decoded = json.loads(b.decode("utf-8"))
        keys = list(decoded.keys())
        assert keys == sorted(keys)

    def test_canonical_bytes_no_extra_whitespace(self):
        record = {"key": "val", "previous_record_hash": GENESIS_HASH}
        b = _canonical_bytes(record)
        s = b.decode("utf-8")
        # No spaces around colons or after commas
        assert " " not in s

    def test_compute_record_hash_is_sha256_of_concat(self):
        record = {"previous_record_hash": GENESIS_HASH, "event_type": "X"}
        prev_bytes = GENESIS_HASH.encode("utf-8")
        canon = _canonical_bytes(record)
        expected = hashlib.sha256(prev_bytes + canon).hexdigest()
        got = _compute_record_hash(GENESIS_HASH, record)
        assert got == expected

    def test_different_prev_hash_produces_different_record_hash(self):
        record = {"previous_record_hash": GENESIS_HASH, "event": "X"}
        h1 = _compute_record_hash(GENESIS_HASH, record)
        record2 = dict(record)
        record2["previous_record_hash"] = "a" * 64
        h2 = _compute_record_hash("a" * 64, record2)
        assert h1 != h2


# ---------------------------------------------------------------------------
# B1.2 — Fresh ledger initialisation
# ---------------------------------------------------------------------------

class TestFreshLedgerInit:
    def test_fresh_logger_chain_head_is_genesis(self, tmp_path):
        lg = _make_logger(tmp_path)
        # No records written yet — internal state starts at genesis
        assert lg._chain_head == GENESIS_HASH
        assert lg._integrity_ok is True

    def test_fresh_logger_empty_read(self, tmp_path):
        lg = _make_logger(tmp_path)
        assert lg.read_events() == []

    def test_fresh_logger_verify_returns_true(self, tmp_path):
        lg = _make_logger(tmp_path)
        ok, reason = lg.verify_chain_integrity()
        assert ok is True
        assert reason is None


# ---------------------------------------------------------------------------
# B1.3 — Valid append and chain progression
# ---------------------------------------------------------------------------

class TestValidAppend:
    def test_single_append_creates_valid_chain(self, tmp_path):
        lg = _make_logger(tmp_path)
        record = _append_one(lg)
        assert record["schema_version"] == SCHEMA_VERSION
        assert record["previous_record_hash"] == GENESIS_HASH
        assert len(record["current_record_hash"]) == 64
        ok, _ = lg.verify_chain_integrity()
        assert ok is True

    def test_chain_advances_on_each_append(self, tmp_path):
        lg = _make_logger(tmp_path)
        r1 = _append_one(lg)
        r2 = _append_one(lg, event_type="SECOND_EVENT")
        assert r2["previous_record_hash"] == r1["current_record_hash"]
        assert r2["current_record_hash"] != r1["current_record_hash"]
        ok, _ = lg.verify_chain_integrity()
        assert ok is True

    def test_multiple_appends_maintain_chain(self, tmp_path):
        lg = _make_logger(tmp_path)
        for i in range(10):
            lg.log_event(
                event_type=f"EVT_{i}",
                incident_id="inc_multi",
                lifecycle_state="DETECTED",
                details={"seq": i},
            )
        ok, reason = lg.verify_chain_integrity()
        assert ok is True, f"Chain broken: {reason}"

    def test_restart_recovers_chain_head(self, tmp_path):
        lg1 = _make_logger(tmp_path)
        r1 = _append_one(lg1)
        # Open a second logger on the same path
        lg2 = RecoveryAuditLogger(log_dir=tmp_path)
        assert lg2._chain_head == r1["current_record_hash"]
        ok, _ = lg2.verify_chain_integrity()
        assert ok is True

    def test_schema_version_in_every_record(self, tmp_path):
        lg = _make_logger(tmp_path)
        r = _append_one(lg)
        assert r["schema_version"] == SCHEMA_VERSION


# ---------------------------------------------------------------------------
# B1.4 — Tamper detection
# ---------------------------------------------------------------------------

class TestTamperDetection:
    def _corrupt_record(self, log_path: Path, record_index: int, field: str, new_value: Any) -> None:
        """Rewrite a specific field in a specific record in the ledger file."""
        lines = log_path.read_text(encoding="utf-8").splitlines()
        record = json.loads(lines[record_index])
        record[field] = new_value
        lines[record_index] = json.dumps(record)
        log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def test_detect_modified_record_content(self, tmp_path):
        lg = _make_logger(tmp_path)
        _append_one(lg, "EVENT_A")
        _append_one(lg, "EVENT_B")
        # Modify event_type of record 0
        self._corrupt_record(lg.log_path, 0, "event_type", "TAMPERED")
        ok, reason = lg.verify_chain_integrity()
        assert ok is False
        assert "hash" in reason.lower() or "mismatch" in reason.lower() or "content" in reason.lower()

    def test_detect_modified_current_hash(self, tmp_path):
        lg = _make_logger(tmp_path)
        _append_one(lg)
        self._corrupt_record(lg.log_path, 0, "current_record_hash", "f" * 64)
        ok, reason = lg.verify_chain_integrity()
        assert ok is False

    def test_detect_modified_previous_hash(self, tmp_path):
        lg = _make_logger(tmp_path)
        _append_one(lg)
        _append_one(lg)
        # Corrupt previous_record_hash of record 1
        self._corrupt_record(lg.log_path, 1, "previous_record_hash", "e" * 64)
        ok, reason = lg.verify_chain_integrity()
        assert ok is False

    def test_detect_deleted_record(self, tmp_path):
        lg = _make_logger(tmp_path)
        _append_one(lg)
        _append_one(lg)
        _append_one(lg)
        # Delete record 1 (middle record)
        lines = lg.log_path.read_text(encoding="utf-8").splitlines()
        del lines[1]
        lg.log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        ok, reason = lg.verify_chain_integrity()
        assert ok is False

    def test_detect_reordered_records(self, tmp_path):
        lg = _make_logger(tmp_path)
        _append_one(lg, "FIRST")
        _append_one(lg, "SECOND")
        lines = lg.log_path.read_text(encoding="utf-8").splitlines()
        lines[0], lines[1] = lines[1], lines[0]  # swap
        lg.log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        ok, reason = lg.verify_chain_integrity()
        assert ok is False

    def test_detect_truncated_chain(self, tmp_path):
        """A ledger with a record whose next-expected predecessor is missing."""
        lg = _make_logger(tmp_path)
        _append_one(lg)
        _append_one(lg)
        _append_one(lg)
        # Keep only the last record (chain broken from genesis)
        lines = lg.log_path.read_text(encoding="utf-8").splitlines()
        lg.log_path.write_text(lines[-1] + "\n", encoding="utf-8")
        ok, reason = lg.verify_chain_integrity()
        assert ok is False

    def test_detect_incorrect_genesis(self, tmp_path):
        """A record claiming its previous_record_hash is not the genesis value."""
        lg = _make_logger(tmp_path)
        _append_one(lg)
        # Change previous_record_hash of record 0 to something not genesis
        self._corrupt_record(lg.log_path, 0, "previous_record_hash", "a" * 64)
        ok, reason = lg.verify_chain_integrity()
        assert ok is False

    def test_detect_malformed_json_record(self, tmp_path):
        lg = _make_logger(tmp_path)
        _append_one(lg)
        # Append a malformed line
        with open(lg.log_path, "a", encoding="utf-8") as f:
            f.write("{not valid json}\n")
        ok, reason = lg.verify_chain_integrity()
        assert ok is False
        assert "JSON" in reason or "json" in reason.lower() or "Malformed" in reason

    def test_detect_unsupported_schema_version(self, tmp_path):
        """Record with wrong schema_version is rejected."""
        lg = _make_logger(tmp_path)
        _append_one(lg)
        self._corrupt_record(lg.log_path, 0, "schema_version", 99)
        ok, reason = lg.verify_chain_integrity()
        assert ok is False
        assert "schema_version" in reason or "Unsupported" in reason

    def test_detect_missing_required_field(self, tmp_path):
        lg = _make_logger(tmp_path)
        _append_one(lg)
        lines = lg.log_path.read_text(encoding="utf-8").splitlines()
        record = json.loads(lines[0])
        del record["event_type"]
        lines[0] = json.dumps(record)
        lg.log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        ok, reason = lg.verify_chain_integrity()
        assert ok is False

    def test_detect_duplicate_audit_id(self, tmp_path):
        """Duplicate audit_ids within a chain should be detected."""
        lg = _make_logger(tmp_path)
        _append_one(lg)
        # Read the first line, give it the same audit_id, and manually craft
        # a second entry that can pass the hash check only if content were not tampered.
        # Since we're injecting a duplicate via content mutation, the hash check
        # fires first (at record 0, content is unchanged — it will pass, but
        # record 1 will have broken prev-hash link).  The key invariant is that
        # the verifier NEVER silently accepts a chain with inconsistencies.
        # Test the duplicate detection path via the store directly:
        lines = lg.log_path.read_text(encoding="utf-8").splitlines()
        first_record = json.loads(lines[0])
        # Write the same record again as a second line (duplicate audit_id, broken prev-hash)
        with open(lg.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(first_record) + "\n")
        ok, reason = lg.verify_chain_integrity()
        # Chain must be detected as invalid (either duplicate audit_id or broken prev-hash)
        assert ok is False
        assert reason is not None


# ---------------------------------------------------------------------------
# B1.5 — Append blocked after integrity failure
# ---------------------------------------------------------------------------

class TestIntegrityFailureBlocking:
    def test_refuses_to_append_after_integrity_failure(self, tmp_path):
        lg = _make_logger(tmp_path)
        _append_one(lg)
        # Corrupt the ledger
        lines = lg.log_path.read_text(encoding="utf-8").splitlines()
        record = json.loads(lines[0])
        record["event_type"] = "TAMPERED"
        lg.log_path.write_text(json.dumps(record) + "\n", encoding="utf-8")
        # Open a NEW logger that will fail on startup
        lg2 = RecoveryAuditLogger(log_dir=tmp_path)
        assert lg2._integrity_ok is False
        with pytest.raises(LedgerIntegrityError):
            _append_one(lg2)

    def test_verify_chain_integrity_reflects_state(self, tmp_path):
        lg = _make_logger(tmp_path)
        _append_one(lg)
        # Corrupt
        lines = lg.log_path.read_text(encoding="utf-8").splitlines()
        record = json.loads(lines[0])
        record["event_type"] = "TAMPERED"
        lg.log_path.write_text(json.dumps(record) + "\n", encoding="utf-8")
        ok, reason = lg.verify_chain_integrity()
        assert ok is False
        assert reason is not None

    def test_acknowledge_integrity_failure_allows_new_records(self, tmp_path):
        lg = _make_logger(tmp_path)
        _append_one(lg)
        # Corrupt
        lines = lg.log_path.read_text(encoding="utf-8").splitlines()
        record = json.loads(lines[0])
        record["event_type"] = "TAMPERED"
        lg.log_path.write_text(json.dumps(record) + "\n", encoding="utf-8")
        lg2 = RecoveryAuditLogger(log_dir=tmp_path)
        assert lg2._integrity_ok is False
        # After archiving (simulated by truncating the file here) + acknowledge:
        lg.log_path.write_text("", encoding="utf-8")  # simulate archiving
        lg2.acknowledge_integrity_failure()
        # Should now accept a new record (starts fresh chain)
        r = _append_one(lg2)
        assert r["previous_record_hash"] == GENESIS_HASH
        ok, _ = lg2.verify_chain_integrity()
        # Fresh start is valid (old corrupt records gone after truncation)
        assert ok is True


# ---------------------------------------------------------------------------
# B1.6 — Secret redaction
# ---------------------------------------------------------------------------

class TestSecretRedaction:
    @pytest.mark.parametrize("secret_key", [
        "password", "secret", "token", "credential", "key", "auth",
        "bearer", "apikey", "passwd", "jwt", "dsn", "connstr",
        "api_key", "DB_PASSWORD", "BEARER_TOKEN", "Auth-Header",
    ])
    def test_secret_field_redacted(self, tmp_path, secret_key):
        lg = _make_logger(tmp_path)
        details = {secret_key: "SUPER_SECRET_VALUE_12345"}
        r = lg.log_event("TEST", "inc_001", "DETECTED", details)
        assert r["details"][secret_key] == "[REDACTED]"
        assert "SUPER_SECRET_VALUE_12345" not in json.dumps(r)

    def test_nested_secrets_redacted(self, tmp_path):
        lg = _make_logger(tmp_path)
        details = {
            "db": {
                "password": "dbpassword123",
                "host": "localhost",
                "nested": {"api_token": "tok_abc"},
            },
            "metrics": {"cpu": 0.5},
        }
        r = lg.log_event("TEST", "inc_002", "DETECTED", details)
        assert r["details"]["db"]["password"] == "[REDACTED]"
        assert r["details"]["db"]["nested"]["api_token"] == "[REDACTED]"
        assert r["details"]["db"]["host"] == "localhost"
        assert r["details"]["metrics"]["cpu"] == 0.5

    def test_no_raw_secrets_in_hash_input(self, tmp_path):
        lg = _make_logger(tmp_path)
        r = lg.log_event(
            "TEST", "inc_003", "DETECTED",
            {"password": "my_secret_password"},
        )
        # The raw secret must NOT appear in the stored record
        raw_text = lg.log_path.read_text(encoding="utf-8")
        assert "my_secret_password" not in raw_text

    def test_dry_run_attribution_preserved(self, tmp_path):
        lg = _make_logger(tmp_path)
        r = lg.log_event(
            "DRY_RUN_EXECUTED", "inc_dryrun", "DRY_RUN",
            {"infrastructure_mutated": False, "execution_mode": "DRY_RUN"},
            performed_by="RECOVERY_CONTROLLER_DRY_RUN",
        )
        assert r["performed_by"] == "RECOVERY_CONTROLLER_DRY_RUN"
        assert r["details"]["infrastructure_mutated"] is False


# ---------------------------------------------------------------------------
# B1.7 — Concurrent writes
# ---------------------------------------------------------------------------

class TestConcurrentWrites:
    def test_concurrent_threads_produce_valid_chain(self, tmp_path):
        """Multiple threads writing simultaneously should produce a valid chain."""
        lg = RecoveryAuditLogger(log_dir=tmp_path)
        errors: List[Exception] = []
        results: List[Dict] = []
        lock = threading.Lock()

        def write_events(thread_id: int):
            try:
                for i in range(5):
                    r = lg.log_event(
                        event_type=f"THREAD_{thread_id}_EVENT_{i}",
                        incident_id=f"inc_{thread_id}",
                        lifecycle_state="DETECTED",
                        details={"tid": thread_id, "seq": i},
                    )
                    with lock:
                        results.append(r)
            except Exception as exc:
                with lock:
                    errors.append(exc)

        threads = [threading.Thread(target=write_events, args=(t,)) for t in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert not errors, f"Thread errors: {errors}"
        ok, reason = lg.verify_chain_integrity()
        assert ok is True, f"Chain invalid after concurrent writes: {reason}"
        assert len(results) == 20  # 4 threads × 5 events

    def test_concurrent_writes_no_duplicate_audit_ids(self, tmp_path):
        lg = RecoveryAuditLogger(log_dir=tmp_path)
        ids: List[str] = []
        id_lock = threading.Lock()

        def writer():
            for _ in range(10):
                r = lg.log_event("EVT", "inc_x", "DETECTED", {})
                with id_lock:
                    ids.append(r["audit_id"])

        threads = [threading.Thread(target=writer) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(ids) == len(set(ids)), "Duplicate audit_ids detected"


# ---------------------------------------------------------------------------
# B1.8 — Persistence / disk-write failure simulation
# ---------------------------------------------------------------------------

class TestDiskWriteFailure:
    def test_io_error_raises_runtime_error(self, tmp_path):
        lg = _make_logger(tmp_path)
        # Make the log file read-only to force a write error
        lg.log_path.touch()
        lg.log_path.chmod(0o444)
        try:
            with pytest.raises((RuntimeError, PermissionError, OSError)):
                _append_one(lg)
        finally:
            lg.log_path.chmod(0o644)  # restore for cleanup

    def test_chain_head_not_advanced_on_write_failure(self, tmp_path):
        lg = _make_logger(tmp_path)
        head_before = lg._chain_head
        lg.log_path.touch()
        lg.log_path.chmod(0o444)
        try:
            with pytest.raises((RuntimeError, PermissionError, OSError)):
                _append_one(lg)
        except Exception:
            pass
        finally:
            lg.log_path.chmod(0o644)
        # Chain head must not have advanced on failure
        assert lg._chain_head == head_before


# ---------------------------------------------------------------------------
# B2.1 — InMemoryBudgetStore
# ---------------------------------------------------------------------------

class TestInMemoryBudgetStore:
    def test_initial_state_no_actions_recorded(self):
        store = InMemoryBudgetStore()
        now = _utc()
        assert store.get_global_last_action() is None
        assert store.get_target_last_action("web-service") is None
        assert store.count_mutations_in_window(now) == 0

    def test_record_and_retrieve_target_action(self):
        store = InMemoryBudgetStore()
        now = _utc()
        store.record_target_action("web-service", now)
        assert store.get_target_last_action("web-service") == now

    def test_record_and_retrieve_global_action(self):
        store = InMemoryBudgetStore()
        now = _utc()
        store.record_global_action(now)
        assert store.get_global_last_action() == now

    def test_mutation_count_increases_in_window(self):
        store = InMemoryBudgetStore()
        now = _utc()
        store.record_mutation(now)
        store.record_mutation(now + datetime.timedelta(seconds=60))
        assert store.count_mutations_in_window(now + datetime.timedelta(seconds=120)) == 2

    def test_old_mutations_expire_from_window(self):
        store = InMemoryBudgetStore(rolling_window_seconds=3600.0)
        t0 = _utc()
        store.record_mutation(t0)                                      # t0 + 0s
        store.record_mutation(t0 + datetime.timedelta(seconds=100))    # t0 + 100s
        # At t0+3601: cutoff = t0+1s.  First mutation (t0) is <= cutoff, pruned.
        # Second mutation (t0+100) is > cutoff, still inside window.
        now = t0 + datetime.timedelta(seconds=3601)
        assert store.count_mutations_in_window(now) == 1

    def test_both_old_mutations_expire(self):
        store = InMemoryBudgetStore(rolling_window_seconds=3600.0)
        t0 = _utc()
        store.record_mutation(t0)
        store.record_mutation(t0 + datetime.timedelta(seconds=1))
        # 3700s later both are outside the 3600s rolling window
        now = t0 + datetime.timedelta(seconds=3700)
        assert store.count_mutations_in_window(now) == 0

    def test_reserve_mutation_slot_atomic(self):
        """Two concurrent callers cannot both get the last slot."""
        store = InMemoryBudgetStore(hourly_limit=1)
        now = _utc()
        results: List[bool] = []
        lock = threading.Lock()

        def try_reserve():
            result = store.reserve_mutation_slot(now)
            with lock:
                results.append(result)

        threads = [threading.Thread(target=try_reserve) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert results.count(True) == 1, "Only one thread should succeed"
        assert results.count(False) == 4


# ---------------------------------------------------------------------------
# B2.2 — Per-target cooldown (Tier 1)
# ---------------------------------------------------------------------------

class TestPerTargetCooldown:
    def test_no_cooldown_initially(self):
        guard = RecoveryBudgetGuard()
        # No exception should be raised
        guard.check_per_target_cooldown("web-service", now=_utc())

    def test_cooldown_blocks_within_window(self):
        store = InMemoryBudgetStore()
        guard = RecoveryBudgetGuard(store=store, per_target_cooldown_seconds=300.0)
        t0 = _utc()
        store.record_target_action("web-service", t0)
        # 100s later — still within 300s cooldown
        with pytest.raises(CooldownActiveError) as exc_info:
            guard.check_per_target_cooldown("web-service", now=t0 + datetime.timedelta(seconds=100))
        assert exc_info.value.cooldown_type == "PER_TARGET"
        assert exc_info.value.remaining_seconds > 0

    def test_cooldown_expires_correctly(self):
        store = InMemoryBudgetStore()
        guard = RecoveryBudgetGuard(store=store, per_target_cooldown_seconds=300.0)
        t0 = _utc()
        store.record_target_action("web-service", t0)
        # Exactly at expiry (300s elapsed)
        guard.check_per_target_cooldown("web-service", now=t0 + datetime.timedelta(seconds=300.1))

    def test_cooldown_applies_only_to_same_target(self):
        store = InMemoryBudgetStore()
        guard = RecoveryBudgetGuard(store=store, per_target_cooldown_seconds=300.0)
        t0 = _utc()
        store.record_target_action("web-service", t0)
        # Different target should NOT be blocked
        guard.check_per_target_cooldown("ai-service", now=t0 + datetime.timedelta(seconds=10))


# ---------------------------------------------------------------------------
# B2.3 — Global cluster cooldown (Tier 2)
# ---------------------------------------------------------------------------

class TestGlobalCooldown:
    def test_no_global_cooldown_initially(self):
        guard = RecoveryBudgetGuard()
        guard.check_global_cooldown(now=_utc())  # no raise

    def test_global_cooldown_blocks_different_target(self):
        store = InMemoryBudgetStore()
        guard = RecoveryBudgetGuard(store=store, global_cooldown_seconds=120.0)
        t0 = _utc()
        # Simulate recovery action on web-service
        store.record_global_action(t0)
        # 60s later — try a DIFFERENT target (ai-service) — must be blocked
        with pytest.raises(CooldownActiveError) as exc_info:
            guard.check_global_cooldown(now=t0 + datetime.timedelta(seconds=60))
        assert exc_info.value.cooldown_type == "GLOBAL"
        assert exc_info.value.remaining_seconds > 0

    def test_global_cooldown_expires_correctly(self):
        store = InMemoryBudgetStore()
        guard = RecoveryBudgetGuard(store=store, global_cooldown_seconds=120.0)
        t0 = _utc()
        store.record_global_action(t0)
        # 120.1s later — should clear
        guard.check_global_cooldown(now=t0 + datetime.timedelta(seconds=120.1))

    def test_global_cooldown_remaining_time_correct(self):
        store = InMemoryBudgetStore()
        guard = RecoveryBudgetGuard(store=store, global_cooldown_seconds=120.0)
        t0 = _utc()
        store.record_global_action(t0)
        try:
            guard.check_global_cooldown(now=t0 + datetime.timedelta(seconds=60))
        except CooldownActiveError as exc:
            assert abs(exc.remaining_seconds - 60.0) < 1.0


# ---------------------------------------------------------------------------
# B2.4 — Rolling hourly mutation budget (Tier 4)
# ---------------------------------------------------------------------------

class TestRollingMutationBudget:
    def test_budget_allows_up_to_limit(self):
        store = InMemoryBudgetStore(hourly_limit=3)
        guard = RecoveryBudgetGuard(store=store)
        t0 = _utc()
        store.record_mutation(t0)
        store.record_mutation(t0 + datetime.timedelta(seconds=1))
        # 2 used; budget check should pass (3 limit not reached)
        guard.check_mutation_budget(now=t0 + datetime.timedelta(seconds=2))

    def test_budget_exhausted_on_fourth_request(self):
        store = InMemoryBudgetStore(hourly_limit=3)
        guard = RecoveryBudgetGuard(store=store)
        t0 = _utc()
        for i in range(3):
            store.record_mutation(t0 + datetime.timedelta(seconds=i))
        with pytest.raises(BudgetExhaustedError):
            guard.check_mutation_budget(now=t0 + datetime.timedelta(seconds=5))

    def test_third_slot_handled_correctly(self):
        store = InMemoryBudgetStore(hourly_limit=3)
        t0 = _utc()
        store.record_mutation(t0)
        store.record_mutation(t0 + datetime.timedelta(seconds=1))
        # Reserve the third slot
        reserved = store.reserve_mutation_slot(now=t0 + datetime.timedelta(seconds=2))
        assert reserved is True
        # Fourth should fail
        reserved2 = store.reserve_mutation_slot(now=t0 + datetime.timedelta(seconds=3))
        assert reserved2 is False

    def test_old_entries_expire_from_rolling_window(self):
        store = InMemoryBudgetStore(hourly_limit=3, rolling_window_seconds=3600.0)
        t0 = _utc()
        for i in range(3):
            store.record_mutation(t0 + datetime.timedelta(seconds=i))
        # 1 hour later the window rolls — new mutations should be allowed
        t_new = t0 + datetime.timedelta(seconds=3700)
        guard = RecoveryBudgetGuard(store=store)
        guard.check_mutation_budget(now=t_new)  # no raise expected

    def test_dry_run_does_not_increment_mutation_budget(self):
        store = InMemoryBudgetStore(hourly_limit=3)
        guard = RecoveryBudgetGuard(store=store)
        t0 = _utc()
        # Record 3 dry-run "actions" — should NOT count against budget
        guard.record_action_completed("web-service", is_dry_run=True, now=t0)
        guard.record_action_completed("web-service", is_dry_run=True, now=t0 + datetime.timedelta(seconds=1))
        guard.record_action_completed("web-service", is_dry_run=True, now=t0 + datetime.timedelta(seconds=2))
        # Budget should still be 0 used
        count = store.count_mutations_in_window(t0 + datetime.timedelta(seconds=5))
        assert count == 0
        # Budget check should pass
        guard.check_mutation_budget(now=t0 + datetime.timedelta(seconds=5))

    def test_concurrent_reservation_prevents_over_budget(self):
        """Race: multiple threads try to reserve with budget=1; only one succeeds."""
        store = InMemoryBudgetStore(hourly_limit=1)
        t0 = _utc()
        successes: List[bool] = []
        s_lock = threading.Lock()

        def try_reserve():
            result = store.reserve_mutation_slot(now=t0)
            with s_lock:
                successes.append(result)

        threads = [threading.Thread(target=try_reserve) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert successes.count(True) == 1


# ---------------------------------------------------------------------------
# B2.5 — Concurrency lock (Tier 5)
# ---------------------------------------------------------------------------

class TestRecoveryOperationLock:
    def test_acquire_when_free(self):
        lock = RecoveryOperationLock()
        acquired = lock.try_acquire("inc_001", now=_utc())
        assert acquired is True

    def test_second_acquire_different_incident_blocked(self):
        lock = RecoveryOperationLock()
        lock.try_acquire("inc_001", now=_utc())
        acquired = lock.try_acquire("inc_002", now=_utc())
        assert acquired is False

    def test_release_allows_new_acquisition(self):
        lock = RecoveryOperationLock()
        lock.try_acquire("inc_001", now=_utc())
        lock.release("inc_001")
        acquired = lock.try_acquire("inc_002", now=_utc())
        assert acquired is True

    def test_duplicate_acquisition_raises(self):
        lock = RecoveryOperationLock()
        lock.try_acquire("inc_001", now=_utc())
        with pytest.raises(LockAcquisitionError, match="Duplicate"):
            lock.try_acquire("inc_001", now=_utc())

    def test_release_by_non_holder_raises(self):
        lock = RecoveryOperationLock()
        lock.try_acquire("inc_001", now=_utc())
        with pytest.raises(LockAcquisitionError, match="release denied"):
            lock.release("inc_999")

    def test_stale_lock_reclaimed_after_lease_expiry(self):
        lease = 60.0
        lock = RecoveryOperationLock(lease_seconds=lease)
        t0 = _utc()
        lock.try_acquire("inc_old", now=t0)
        # 61 seconds later the lease is expired
        acquired = lock.try_acquire("inc_new", now=t0 + datetime.timedelta(seconds=61))
        assert acquired is True
        assert lock.current_holder() == "inc_new"

    def test_non_expired_lock_not_reclaimed(self):
        lock = RecoveryOperationLock(lease_seconds=60.0)
        t0 = _utc()
        lock.try_acquire("inc_old", now=t0)
        # Only 30 seconds later
        acquired = lock.try_acquire("inc_new", now=t0 + datetime.timedelta(seconds=30))
        assert acquired is False

    def test_concurrent_acquisition_only_one_wins(self):
        lock = RecoveryOperationLock()
        now = _utc()
        successes: List[str] = []
        s_lock = threading.Lock()

        def try_get(incident_id: str):
            ok = lock.try_acquire(incident_id, now=now)
            if ok:
                with s_lock:
                    successes.append(incident_id)

        threads = [threading.Thread(target=try_get, args=(f"inc_{i}",)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(successes) == 1


# ---------------------------------------------------------------------------
# B2.6 — Policy engine integration (Gates 6, 6b, 6c)
# ---------------------------------------------------------------------------

class TestPolicyEngineIntegration:
    """Verify that cooldowns and budget are enforced at the policy level."""

    def _make_approved_inference(self):
        """Return a mock IncidentInferenceSummary that passes all gates."""
        from recovery_controller.orchestrator import IncidentInferenceSummary
        return IncidentInferenceSummary(
            timestamp_utc=_utc().isoformat(),
            is_anomaly=True,
            anomaly_score=0.95,
            anomaly_threshold=0.5,
            predicted_fault="SERVICE_CRASH",
            fault_confidence=0.90,
            fault_probabilities={"SERVICE_CRASH": 0.90, "NORMAL": 0.10},
            top1_root_cause="web-service",
            ranker_confidence_margin=0.30,
            ranked_candidates=["web-service"],
            candidate_scores={"web-service": 0.90},
            is_contradictory=False,
            contradiction_reasons=[],
            evidence_signals=["web_availability"],
            telemetry_gaps=[],
            detector_version="test-v1",
            classifier_version="test-v1",
            ranker_version="test-v1",
        )

    def _make_incident(self, recovery_attempts: int = 0):
        from recovery_controller.intake import IncidentContext
        ctx = IncidentContext.__new__(IncidentContext)
        ctx.incident_id = "inc_test_policy"
        ctx.recovery_attempts = recovery_attempts
        ctx.is_active = True
        ctx.seen_window_signatures = set()
        ctx.initial_fault = "SERVICE_CRASH"
        ctx.initial_root_cause = "web-service"
        ctx.observation_source = "LIVE"
        ctx.last_recovery_time_utc = None
        return ctx

    def _make_system_window(self):
        return {"gw_http_5xx_rate": 0.5, "web_error_log_count": 5.0}

    def test_per_target_cooldown_blocks_via_policy(self):
        store = InMemoryBudgetStore()
        guard = RecoveryBudgetGuard(store=store, per_target_cooldown_seconds=300.0)
        engine = RecoveryPolicyEngine(cooldown_seconds=300.0, budget_guard=guard)
        # Use real current UTC so evaluate_incident's real-clock check sees unexpired cooldown
        just_now = datetime.datetime.now(datetime.timezone.utc)
        engine._target_last_action_time["web-service"] = just_now
        result = engine.evaluate_incident(
            self._make_incident(),
            self._make_approved_inference(),
            self._make_system_window(),
        )
        assert result.outcome == "BLOCKED"
        assert "cooldown" in result.risk_reason.lower() or "Tier 1" in result.risk_reason

    def test_global_cooldown_blocks_different_target(self):
        store = InMemoryBudgetStore()
        guard = RecoveryBudgetGuard(store=store, global_cooldown_seconds=120.0)
        engine = RecoveryPolicyEngine(budget_guard=guard)
        # Record a global action 30 seconds ago in real time
        just_now = datetime.datetime.now(datetime.timezone.utc)
        store.record_global_action(just_now - datetime.timedelta(seconds=30))
        # Try ai-service (different target, no per-target cooldown)
        from recovery_controller.orchestrator import IncidentInferenceSummary
        ai_inference = IncidentInferenceSummary(
            timestamp_utc=_utc().isoformat(),
            is_anomaly=True,
            anomaly_score=0.95,
            anomaly_threshold=0.5,
            predicted_fault="SERVICE_CRASH",
            fault_confidence=0.90,
            fault_probabilities={"SERVICE_CRASH": 0.90, "NORMAL": 0.10},
            top1_root_cause="ai-service",
            ranker_confidence_margin=0.30,
            ranked_candidates=["ai-service"],
            candidate_scores={"ai-service": 0.90},
            is_contradictory=False,
            contradiction_reasons=[],
            evidence_signals=[],
            telemetry_gaps=[],
            detector_version="v1",
            classifier_version="v1",
            ranker_version="v1",
        )
        result = engine.evaluate_incident(
            self._make_incident(),
            ai_inference,
            self._make_system_window(),
        )
        assert result.outcome == "BLOCKED"
        assert "Tier 2" in result.risk_reason or "Global" in result.risk_reason or "global" in result.risk_reason.lower()

    def test_mutation_budget_blocks_fourth_request(self):
        store = InMemoryBudgetStore(hourly_limit=3)
        guard = RecoveryBudgetGuard(store=store)
        engine = RecoveryPolicyEngine(budget_guard=guard)
        # Use real current UTC so the rolling window isn't already expired
        just_now = datetime.datetime.now(datetime.timezone.utc)
        for i in range(3):
            store.record_mutation(just_now - datetime.timedelta(seconds=i * 10))
        result = engine.evaluate_incident(
            self._make_incident(),
            self._make_approved_inference(),
            self._make_system_window(),
        )
        assert result.outcome == "BLOCKED"
        assert "budget" in result.risk_reason.lower() or "Tier 4" in result.risk_reason

    def test_record_action_executed_updates_global_cooldown(self):
        store = InMemoryBudgetStore()
        guard = RecoveryBudgetGuard(store=store, global_cooldown_seconds=120.0)
        engine = RecoveryPolicyEngine(budget_guard=guard)
        engine.record_action_executed("web-service", is_dry_run=True)
        assert store.get_global_last_action() is not None

    def test_record_action_executed_dry_run_no_budget_consumed(self):
        store = InMemoryBudgetStore(hourly_limit=3)
        guard = RecoveryBudgetGuard(store=store)
        engine = RecoveryPolicyEngine(budget_guard=guard)
        now = _utc()
        engine.record_action_executed("web-service", is_dry_run=True)
        engine.record_action_executed("web-service", is_dry_run=True)
        engine.record_action_executed("web-service", is_dry_run=True)
        count = store.count_mutations_in_window(_utc() + datetime.timedelta(seconds=5))
        assert count == 0

    def test_emergency_interlock_not_weakened(self):
        """Verify the policy engine still returns BLOCKED when it should."""
        engine = RecoveryPolicyEngine()
        from recovery_controller.orchestrator import IncidentInferenceSummary
        normal_inference = IncidentInferenceSummary(
            timestamp_utc=_utc().isoformat(),
            is_anomaly=False,
            anomaly_score=0.1,
            anomaly_threshold=0.5,
            predicted_fault="NORMAL",
            fault_confidence=0.95,
            fault_probabilities={"NORMAL": 0.95},
            top1_root_cause="web-service",
            ranker_confidence_margin=0.5,
            ranked_candidates=["web-service"],
            candidate_scores={"web-service": 0.95},
            is_contradictory=False,
            contradiction_reasons=[],
            evidence_signals=[],
            telemetry_gaps=[],
            detector_version="v1",
            classifier_version="v1",
            ranker_version="v1",
        )
        result = engine.evaluate_incident(
            self._make_incident(),
            normal_inference,
            {},
        )
        assert result.is_approved is False
        assert result.outcome == "BLOCKED"

    def test_store_error_fails_closed(self):
        """If the budget guard raises StorageError, policy fails closed."""
        from recovery_controller.budget import StorageError
        guard = MagicMock(spec=RecoveryBudgetGuard)
        guard.check_global_cooldown.side_effect = StorageError("DB down")
        engine = RecoveryPolicyEngine(budget_guard=guard)
        # Manually set internal state to reach gate 6b
        engine._target_last_action_time = {}

        with pytest.raises(StorageError):
            engine.evaluate_incident(
                self._make_incident(),
                self._make_approved_inference(),
                self._make_system_window(),
            )


# ---------------------------------------------------------------------------
# B2.7 — Existing Phase A invariants preserved
# ---------------------------------------------------------------------------

class TestPhaseAInvariantsPreserved:
    def test_dry_run_phase_violation_error_still_raised(self):
        from recovery_controller.executor import DryRunActionExecutor, DryRunPhaseViolationError
        with pytest.raises(DryRunPhaseViolationError):
            DryRunActionExecutor(dry_run=False)

    def test_shadow_mode_violation_error_still_raised(self):
        from recovery_controller.executor import ShadowModeActuatorViolationError, DryRunActionExecutor
        executor = DryRunActionExecutor(dry_run=True)
        with pytest.raises(ShadowModeActuatorViolationError):
            executor.execute_live_action(MagicMock())

    def test_traffic_overload_blocked_at_gate_0(self):
        engine = RecoveryPolicyEngine()
        from recovery_controller.orchestrator import IncidentInferenceSummary
        inf = IncidentInferenceSummary(
            timestamp_utc=_utc().isoformat(),
            is_anomaly=True, anomaly_score=0.9, anomaly_threshold=0.5,
            predicted_fault="TRAFFIC_OVERLOAD", fault_confidence=0.95,
            fault_probabilities={"TRAFFIC_OVERLOAD": 0.95},
            top1_root_cause="web-service", ranker_confidence_margin=0.5,
            ranked_candidates=["web-service"], candidate_scores={"web-service": 0.95},
            is_contradictory=False, contradiction_reasons=[],
            evidence_signals=[], telemetry_gaps=[],
            detector_version="v1", classifier_version="v1", ranker_version="v1",
        )
        from recovery_controller.intake import IncidentContext
        ctx = IncidentContext.__new__(IncidentContext)
        ctx.incident_id = "inc_to"; ctx.recovery_attempts = 0
        result = engine.evaluate_incident(ctx, inf, {})
        assert result.outcome == "BLOCKED"
        assert result.is_approved is False

    def test_infrastructure_mutated_always_false_on_dry_run(self, tmp_path):
        from recovery_controller.executor import DryRunActionExecutor
        from recovery_controller.contracts import RecoveryActionType, RecoveryActionStatus, RecoveryProposal
        proposal = RecoveryProposal(
            proposal_id="p_test",
            incident_id="inc_test",
            timestamp_utc=_utc().isoformat(),
            affected_service="web-service",
            candidate_services=["web-service"],
            anomaly_score=0.9,
            detector_version="v1",
            predicted_fault="SERVICE_CRASH",
            fault_confidence=0.9,
            classifier_version="v1",
            root_cause_service="web-service",
            root_cause_scores={"web-service": 0.9},
            ranker_version="v1",
            evidence_used=[],
            telemetry_gaps=[],
            proposed_action=RecoveryActionType.RESTART_CONTAINER,
            target_service="web-service",
            policy_outcome="APPROVED",
            policy_risk_reason="All constraints satisfied.",
            approval_state="AUTO_APPROVED_DRY_RUN",
            action_status=RecoveryActionStatus.PROPOSED,
        )
        executor = DryRunActionExecutor(dry_run=True)
        result = executor.execute_dry_run(proposal)
        assert result.infrastructure_mutated is False
        assert result.execution_mode == "DRY_RUN"
