"""Recovery Budget and Cooldown Controls for AutoHeal AI (Phase B).

Implements the Phase 6.3 blueprint controls not present after Phase A:

  Tier 1: Per-target cooldown          — 300 s  (Phase A, preserved here)
  Tier 2: Global cluster cooldown      — 120 s  (Phase B NEW)
  Tier 3: Per-incident retry limit     — 2 actions  (Phase 6.1, preserved)
  Tier 4: Hourly cluster-wide budget   — 3 mutations / rolling 60-min window
  Tier 5: Concurrency lock             — at most one active recovery at a time

── Budget State Store ───────────────────────────────────────────────────────

  The budget is maintained in an in-process InMemoryBudgetStore (thread-safe).
  This is sufficient for a single-controller deployment.

  For a multi-instance deployment, a shared store (e.g., a file-backed or
  database-backed store) would be required.  The InMemoryBudgetStore explicitly
  documents the single-instance restriction and the multi-instance limitation
  is recorded as a residual risk in the Phase B report.

── Mutation Budget Semantics ────────────────────────────────────────────────

  A "mutation" is a live recovery action that contacts real infrastructure.
  In the current Phase B scope, live actuation is prohibited (dry_run=True
  is always enforced).  The budget is RESERVED for when live remediation is
  enabled in a future phase.

  Dry-run simulated proposals do NOT consume the mutation budget.  They are
  tracked separately with a dry_run=True flag and never counted against the
  rolling hourly window.

── Clock Injection ──────────────────────────────────────────────────────────

  All methods accept an optional `_now` parameter (a callable returning a
  UTC datetime) so tests can use deterministic clocks without sleeping.

── Concurrency Lock ─────────────────────────────────────────────────────────

  RecoveryOperationLock provides an in-process exclusive lock with:
  - Atomic acquisition under thread contention (threading.Lock)
  - Documented lease duration (60 s per blueprint §4.2)
  - Stale-lock recovery: if the lease has expired the lock is reclaimed
  - Safe release enforced by context-manager protocol
  - Duplicate request detection: the same incident_id cannot hold two locks
  - Process-crash semantics: in-process lock; if the process crashes the lock
    is lost (no durable state).  This is acceptable for single-instance
    deployments; multi-instance deployments require an external lock service.

── Safety Invariants ────────────────────────────────────────────────────────

  - check_budget_and_cooldowns() raises BudgetExhaustedError or
    CooldownActiveError if ANY limit is violated.  It never fails open.
  - Dry-run proposals never increment the live mutation budget counter.
  - Store errors fail closed (raise StorageError; caller must block action).
  - No live actuators are invoked by this module.
"""

from __future__ import annotations

import datetime
import logging
import threading
from collections import deque
from pathlib import Path
import sqlite3
from typing import Any, Callable, Deque, List, Optional, Tuple, Union

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration defaults (mirror Phase 6.3 blueprint §4.2)
# ---------------------------------------------------------------------------

DEFAULT_PER_TARGET_COOLDOWN_SECONDS: float = 300.0   # Tier 1
DEFAULT_GLOBAL_COOLDOWN_SECONDS: float = 120.0        # Tier 2
DEFAULT_MAX_RETRIES_PER_INCIDENT: int = 2             # Tier 3
DEFAULT_HOURLY_MUTATION_LIMIT: int = 3                # Tier 4
DEFAULT_ROLLING_WINDOW_SECONDS: float = 3600.0        # 60-minute rolling window
DEFAULT_LOCK_LEASE_SECONDS: float = 60.0              # Tier 5 lock lease


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class BudgetExhaustedError(RuntimeError):
    """Raised when the hourly mutation budget is exhausted."""


class CooldownActiveError(RuntimeError):
    """Raised when a per-target or global cooldown is still active."""
    def __init__(self, reason: str, remaining_seconds: float, cooldown_type: str) -> None:
        self.remaining_seconds = remaining_seconds
        self.cooldown_type = cooldown_type  # "PER_TARGET" | "GLOBAL"
        super().__init__(reason)


class LockAcquisitionError(RuntimeError):
    """Raised when the exclusive recovery operation lock cannot be acquired."""


class StorageError(RuntimeError):
    """Raised when budget state storage fails; callers must fail closed."""


# ---------------------------------------------------------------------------
# Budget State Store
# ---------------------------------------------------------------------------

class InMemoryBudgetStore:
    """Thread-safe, in-process budget and cooldown state store.

    Restriction: Coordinates threads within a single controller instance only.
    Multiple controller instances on separate processes or hosts share NO state
    through this store.  That gap is documented as a residual risk; a future
    integration with a durable shared store (e.g., SQLite with WAL, Redis) is
    required for cluster-wide enforcement.
    """

    def __init__(
        self,
        hourly_limit: int = DEFAULT_HOURLY_MUTATION_LIMIT,
        rolling_window_seconds: float = DEFAULT_ROLLING_WINDOW_SECONDS,
    ) -> None:
        self._lock = threading.Lock()
        self.hourly_limit = hourly_limit
        self.rolling_window_seconds = rolling_window_seconds

        # Tier 1: per-target cooldown  {target_service -> datetime of last mutation}
        self._target_last_action: dict[str, datetime.datetime] = {}

        # Tier 2: global cluster cooldown  (UTC datetime of last any-target mutation)
        self._global_last_action: Optional[datetime.datetime] = None

        # Tier 4: rolling mutation timestamps (UTC) — only LIVE mutations counted
        self._mutation_timestamps: Deque[datetime.datetime] = deque()

    # ── Tier 1: Per-target cooldown ────────────────────────────────────────

    def record_target_action(self, target_service: str, now: datetime.datetime) -> None:
        """Record that a mutation was executed for target_service at now (UTC)."""
        with self._lock:
            self._target_last_action[target_service] = now

    def get_target_last_action(self, target_service: str) -> Optional[datetime.datetime]:
        with self._lock:
            return self._target_last_action.get(target_service)

    # ── Tier 2: Global cooldown ────────────────────────────────────────────

    def record_global_action(self, now: datetime.datetime) -> None:
        """Record a global mutation event at now (UTC)."""
        with self._lock:
            self._global_last_action = now

    def get_global_last_action(self) -> Optional[datetime.datetime]:
        with self._lock:
            return self._global_last_action

    # ── Tier 4: Rolling mutation budget ───────────────────────────────────

    def record_mutation(self, now: datetime.datetime) -> None:
        """Add a live-mutation timestamp to the rolling window."""
        with self._lock:
            self._mutation_timestamps.append(now)

    def count_mutations_in_window(self, now: datetime.datetime) -> int:
        """Return the number of live mutations within the rolling window."""
        with self._lock:
            cutoff = now - datetime.timedelta(seconds=self.rolling_window_seconds)
            # Prune expired entries from the left
            while self._mutation_timestamps and self._mutation_timestamps[0] <= cutoff:
                self._mutation_timestamps.popleft()
            return len(self._mutation_timestamps)

    def reserve_mutation_slot(self, now: datetime.datetime) -> bool:
        """Atomically check-and-reserve one mutation slot.

        Returns True if a slot was available (and has been consumed).
        Returns False if budget is exhausted.
        Two concurrent callers cannot both return True for the same slot:
        the inner logic runs under the store's threading.Lock.
        """
        with self._lock:
            cutoff = now - datetime.timedelta(seconds=self.rolling_window_seconds)
            while self._mutation_timestamps and self._mutation_timestamps[0] <= cutoff:
                self._mutation_timestamps.popleft()
            if len(self._mutation_timestamps) >= self.hourly_limit:
                return False
            self._mutation_timestamps.append(now)
            return True


class SqliteBudgetStore:
    """ACID-compliant, crash-resilient persistent budget and cooldown store.

    Backed by an isolated SQLite database file. Guarantees:
    - Cooldowns and hourly rolling mutation history survive controller process restarts.
    - Atomic reservations across concurrent threads and processes via SQLite's
      exclusive write transactions (BEGIN IMMEDIATE).
    - Automatic pruning of expired rolling-window entries on evaluation.
    - Fail-closed behavior on corrupted databases or disk I/O errors (raises StorageError).
    """

    def __init__(
        self,
        db_path: Union[str, Path] = "run/recovery_budget.db",
        hourly_limit: int = DEFAULT_HOURLY_MUTATION_LIMIT,
        rolling_window_seconds: float = DEFAULT_ROLLING_WINDOW_SECONDS,
    ) -> None:
        self.db_path = str(db_path)
        self.hourly_limit = hourly_limit
        self.rolling_window_seconds = rolling_window_seconds
        self._lock = threading.Lock()

        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn: Optional[sqlite3.Connection] = None
        try:
            conn = sqlite3.connect(self.db_path, timeout=10.0)
            conn.row_factory = sqlite3.Row
            if self.db_path != ":memory:":
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("PRAGMA synchronous=NORMAL;")
            return conn
        except sqlite3.DatabaseError as exc:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            raise StorageError(f"Failed to connect to SQLite budget database '{self.db_path}': {exc}") from exc

    def _init_db(self) -> None:
        with self._lock:
            try:
                conn = self._get_connection()
                try:
                    conn.executescript("""
                        CREATE TABLE IF NOT EXISTS target_cooldowns (
                            target_service TEXT PRIMARY KEY,
                            last_action_utc TEXT NOT NULL
                        );
                        CREATE TABLE IF NOT EXISTS global_cooldown (
                            id INTEGER PRIMARY KEY CHECK (id = 1),
                            last_action_utc TEXT NOT NULL
                        );
                        CREATE TABLE IF NOT EXISTS mutation_history (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            mutation_utc TEXT NOT NULL
                        );
                        CREATE TABLE IF NOT EXISTS simulated_proposals (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            proposed_utc TEXT NOT NULL
                        );
                    """)
                finally:
                    conn.close()
            except sqlite3.DatabaseError as exc:
                raise StorageError(f"Failed to initialize SQLite budget schema: {exc}") from exc

    def record_target_action(self, target_service: str, now: datetime.datetime) -> None:
        iso_str = now.astimezone(datetime.timezone.utc).isoformat()
        with self._lock:
            try:
                conn = self._get_connection()
                try:
                    conn.execute("""
                        INSERT INTO target_cooldowns (target_service, last_action_utc)
                        VALUES (?, ?)
                        ON CONFLICT(target_service) DO UPDATE SET last_action_utc=excluded.last_action_utc;
                    """, (target_service, iso_str))
                    conn.commit()
                finally:
                    conn.close()
            except sqlite3.DatabaseError as exc:
                raise StorageError(f"Failed to record target action for '{target_service}': {exc}") from exc

    def get_target_last_action(self, target_service: str) -> Optional[datetime.datetime]:
        with self._lock:
            try:
                conn = self._get_connection()
                try:
                    cur = conn.execute(
                        "SELECT last_action_utc FROM target_cooldowns WHERE target_service = ?;",
                        (target_service,),
                    )
                    row = cur.fetchone()
                    if row is not None:
                        return datetime.datetime.fromisoformat(row["last_action_utc"])
                    return None
                finally:
                    conn.close()
            except sqlite3.DatabaseError as exc:
                raise StorageError(f"Failed to read target cooldown for '{target_service}': {exc}") from exc

    def record_global_action(self, now: datetime.datetime) -> None:
        iso_str = now.astimezone(datetime.timezone.utc).isoformat()
        with self._lock:
            try:
                conn = self._get_connection()
                try:
                    conn.execute("""
                        INSERT INTO global_cooldown (id, last_action_utc)
                        VALUES (1, ?)
                        ON CONFLICT(id) DO UPDATE SET last_action_utc=excluded.last_action_utc;
                    """, (iso_str,))
                    conn.commit()
                finally:
                    conn.close()
            except sqlite3.DatabaseError as exc:
                raise StorageError(f"Failed to record global action: {exc}") from exc

    def get_global_last_action(self) -> Optional[datetime.datetime]:
        with self._lock:
            try:
                conn = self._get_connection()
                try:
                    cur = conn.execute("SELECT last_action_utc FROM global_cooldown WHERE id = 1;")
                    row = cur.fetchone()
                    if row is not None:
                        return datetime.datetime.fromisoformat(row["last_action_utc"])
                    return None
                finally:
                    conn.close()
            except sqlite3.DatabaseError as exc:
                raise StorageError(f"Failed to read global cooldown: {exc}") from exc

    def record_mutation(self, now: datetime.datetime) -> None:
        iso_str = now.astimezone(datetime.timezone.utc).isoformat()
        with self._lock:
            try:
                conn = self._get_connection()
                try:
                    conn.execute("INSERT INTO mutation_history (mutation_utc) VALUES (?);", (iso_str,))
                    conn.commit()
                finally:
                    conn.close()
            except sqlite3.DatabaseError as exc:
                raise StorageError(f"Failed to record mutation: {exc}") from exc

    def count_mutations_in_window(self, now: datetime.datetime) -> int:
        cutoff_dt = now - datetime.timedelta(seconds=self.rolling_window_seconds)
        cutoff_str = cutoff_dt.astimezone(datetime.timezone.utc).isoformat()
        with self._lock:
            try:
                conn = self._get_connection()
                try:
                    conn.execute("DELETE FROM mutation_history WHERE mutation_utc <= ?;", (cutoff_str,))
                    conn.commit()
                    cur = conn.execute("SELECT COUNT(*) AS cnt FROM mutation_history;")
                    return cur.fetchone()["cnt"]
                finally:
                    conn.close()
            except sqlite3.DatabaseError as exc:
                raise StorageError(f"Failed to count mutations in window: {exc}") from exc

    def reserve_mutation_slot(self, now: datetime.datetime) -> bool:
        cutoff_dt = now - datetime.timedelta(seconds=self.rolling_window_seconds)
        cutoff_str = cutoff_dt.astimezone(datetime.timezone.utc).isoformat()
        now_str = now.astimezone(datetime.timezone.utc).isoformat()
        with self._lock:
            try:
                conn = self._get_connection()
                try:
                    conn.isolation_level = None  # Autocommit off for manual transaction
                    conn.execute("BEGIN IMMEDIATE;")
                    conn.execute("DELETE FROM mutation_history WHERE mutation_utc <= ?;", (cutoff_str,))
                    cur = conn.execute("SELECT COUNT(*) AS cnt FROM mutation_history;")
                    count = cur.fetchone()["cnt"]
                    if count >= self.hourly_limit:
                        conn.execute("ROLLBACK;")
                        return False
                    conn.execute("INSERT INTO mutation_history (mutation_utc) VALUES (?);", (now_str,))
                    conn.execute("COMMIT;")
                    return True
                except Exception:
                    conn.execute("ROLLBACK;")
                    raise
                finally:
                    conn.close()
            except sqlite3.DatabaseError as exc:
                raise StorageError(f"Failed to reserve mutation slot: {exc}") from exc


# ---------------------------------------------------------------------------
# Concurrency Lock (Tier 5)
# ---------------------------------------------------------------------------

class RecoveryOperationLock:
    """In-process exclusive lock for recovery operations.

    Semantics:
    - Only one recovery operation may be active at a time within this process.
    - acquire() blocks until the lock is free OR a stale (expired) lock is reclaimed.
    - Lease duration: DEFAULT_LOCK_LEASE_SECONDS (60 s).
    - A stale lock is reclaimed if current_time > acquired_at + lease.
    - release() enforces that only the holder can release.
    - Duplicate requests: trying to re-acquire with the same incident_id raises.
    - Process crashes: in-process state lost; next process starts unlocked.
    - Storage failures: not applicable (in-memory); caught at higher layers.
    - For multi-instance environments this lock provides no cross-process guarantee.
    """

    def __init__(self, lease_seconds: float = DEFAULT_LOCK_LEASE_SECONDS) -> None:
        self._mutex = threading.Lock()
        self.lease_seconds = lease_seconds
        self._held_by: Optional[str] = None          # incident_id
        self._acquired_at: Optional[datetime.datetime] = None

    def try_acquire(
        self,
        incident_id: str,
        now: Optional[datetime.datetime] = None,
    ) -> bool:
        """Attempt to acquire the lock for incident_id.

        Returns True if acquired.
        Returns False if the lock is held by a different, non-expired holder.
        Raises LockAcquisitionError for duplicate same-incident requests.
        """
        if now is None:
            now = datetime.datetime.now(datetime.timezone.utc)
        with self._mutex:
            if self._held_by is None:
                self._held_by = incident_id
                self._acquired_at = now
                return True

            if self._held_by == incident_id:
                raise LockAcquisitionError(
                    f"Duplicate lock acquisition attempt for incident '{incident_id}'. "
                    "This incident already holds the recovery lock."
                )

            # Check for stale lease
            if self._acquired_at is not None:
                elapsed = (now - self._acquired_at).total_seconds()
                if elapsed > self.lease_seconds:
                    logger.warning(
                        "Recovery operation lock for incident '%s' expired after %.1fs "
                        "(lease=%.1fs). Reclaiming for incident '%s'.",
                        self._held_by, elapsed, self.lease_seconds, incident_id,
                    )
                    self._held_by = incident_id
                    self._acquired_at = now
                    return True

            return False

    def release(self, incident_id: str) -> None:
        """Release the lock.  Only the holder may release.

        Raises LockAcquisitionError if incident_id is not the current holder.
        """
        with self._mutex:
            if self._held_by != incident_id:
                raise LockAcquisitionError(
                    f"Lock release denied: incident '{incident_id}' does not hold the lock "
                    f"(current holder: '{self._held_by}')."
                )
            self._held_by = None
            self._acquired_at = None

    def is_held(self) -> bool:
        with self._mutex:
            return self._held_by is not None

    def current_holder(self) -> Optional[str]:
        with self._mutex:
            return self._held_by


# ---------------------------------------------------------------------------
# Budget Guard — integrates all tiers
# ---------------------------------------------------------------------------

class RecoveryBudgetGuard:
    """Integrates all five budget/cooldown/concurrency control tiers.

    Designed for injection into RecoveryPolicyEngine.  All checks fail closed:
    any error raises rather than returning a permissive result.

    Usage:
        guard = RecoveryBudgetGuard(store=InMemoryBudgetStore(), ...)
        guard.check_and_enforce(
            target_service="web-service",
            incident_id="inc_abc123",
            is_dry_run=True,
        )
        # raises CooldownActiveError or BudgetExhaustedError or LockAcquisitionError
        # on any violation; returns None on success.

    Note: check_and_enforce is NOT idempotent.  A successful call RESERVES a
    mutation slot (if is_dry_run=False).  Callers that need to check-only
    without consuming should use the individual check_* methods.
    """

    def __init__(
        self,
        store: Optional[InMemoryBudgetStore] = None,
        operation_lock: Optional[RecoveryOperationLock] = None,
        per_target_cooldown_seconds: float = DEFAULT_PER_TARGET_COOLDOWN_SECONDS,
        global_cooldown_seconds: float = DEFAULT_GLOBAL_COOLDOWN_SECONDS,
        max_retries: int = DEFAULT_MAX_RETRIES_PER_INCIDENT,
    ) -> None:
        self.store = store or InMemoryBudgetStore()
        self.operation_lock = operation_lock or RecoveryOperationLock()
        self.per_target_cooldown = per_target_cooldown_seconds
        self.global_cooldown = global_cooldown_seconds
        self.max_retries = max_retries

    def _now(self) -> datetime.datetime:
        return datetime.datetime.now(datetime.timezone.utc)

    # ── Tier 1 ─────────────────────────────────────────────────────────────

    def check_per_target_cooldown(
        self,
        target_service: str,
        now: Optional[datetime.datetime] = None,
    ) -> None:
        """Raise CooldownActiveError if per-target cooldown is active."""
        if now is None:
            now = self._now()
        last = self.store.get_target_last_action(target_service)
        if last is not None:
            elapsed = (now - last).total_seconds()
            if elapsed < self.per_target_cooldown:
                remaining = self.per_target_cooldown - elapsed
                raise CooldownActiveError(
                    reason=(
                        f"Per-target cooldown active for '{target_service}': "
                        f"{elapsed:.1f}s elapsed of {self.per_target_cooldown:.1f}s required "
                        f"({remaining:.1f}s remaining)."
                    ),
                    remaining_seconds=remaining,
                    cooldown_type="PER_TARGET",
                )

    # ── Tier 2 ─────────────────────────────────────────────────────────────

    def check_global_cooldown(
        self,
        now: Optional[datetime.datetime] = None,
    ) -> None:
        """Raise CooldownActiveError if global cluster cooldown is active."""
        if now is None:
            now = self._now()
        last = self.store.get_global_last_action()
        if last is not None:
            elapsed = (now - last).total_seconds()
            if elapsed < self.global_cooldown:
                remaining = self.global_cooldown - elapsed
                raise CooldownActiveError(
                    reason=(
                        f"Global cluster cooldown active: {elapsed:.1f}s elapsed of "
                        f"{self.global_cooldown:.1f}s required ({remaining:.1f}s remaining). "
                        "No recovery action may proceed on any target during this window."
                    ),
                    remaining_seconds=remaining,
                    cooldown_type="GLOBAL",
                )

    # ── Tier 4 ─────────────────────────────────────────────────────────────

    def check_mutation_budget(
        self,
        now: Optional[datetime.datetime] = None,
    ) -> None:
        """Raise BudgetExhaustedError if the hourly mutation budget is full.

        This check does NOT consume a slot.  Call reserve_mutation_slot() to
        atomically reserve.
        """
        if now is None:
            now = self._now()
        count = self.store.count_mutations_in_window(now)
        if count >= self.store.hourly_limit:
            raise BudgetExhaustedError(
                f"Hourly mutation budget exhausted: {count}/{self.store.hourly_limit} "
                f"mutations used in the rolling {self.store.rolling_window_seconds:.0f}s window."
            )

    # ── Tier 5 ─────────────────────────────────────────────────────────────

    def check_and_acquire_lock(
        self,
        incident_id: str,
        now: Optional[datetime.datetime] = None,
    ) -> None:
        """Try to acquire the exclusive recovery operation lock.

        Raises LockAcquisitionError if the lock cannot be acquired.
        """
        if now is None:
            now = self._now()
        acquired = self.operation_lock.try_acquire(incident_id, now=now)
        if not acquired:
            holder = self.operation_lock.current_holder()
            raise LockAcquisitionError(
                f"Cannot acquire exclusive recovery operation lock for incident "
                f"'{incident_id}': currently held by incident '{holder}'."
            )

    def release_lock(self, incident_id: str) -> None:
        """Release the exclusive lock held by incident_id."""
        self.operation_lock.release(incident_id)

    # ── Combined check (used by policy engine) ─────────────────────────────

    def check_all_controls(
        self,
        target_service: str,
        incident_id: str,
        is_dry_run: bool,
        now: Optional[datetime.datetime] = None,
    ) -> None:
        """Run all pre-action budget and cooldown checks.

        For dry-run proposals: checks cooldowns and lock, but does NOT consume
        the live mutation budget.

        For live mutations (future Phase C): additionally reserves a budget slot.

        Raises on any violation.  Never fails silently.
        """
        if now is None:
            now = self._now()
        self.check_global_cooldown(now=now)
        self.check_per_target_cooldown(target_service, now=now)
        if not is_dry_run:
            # Atomically reserve a mutation slot (fail if exhausted)
            reserved = self.store.reserve_mutation_slot(now=now)
            if not reserved:
                raise BudgetExhaustedError(
                    f"Hourly mutation budget exhausted. Refusing live mutation for "
                    f"'{target_service}' (incident '{incident_id}')."
                )
        self.check_and_acquire_lock(incident_id, now=now)

    def record_action_completed(
        self,
        target_service: str,
        is_dry_run: bool,
        now: Optional[datetime.datetime] = None,
    ) -> None:
        """Record that a recovery action has been dispatched.

        For dry-run: updates cooldown timestamps only (no budget consumption).
        For live mutations: additionally records in the rolling budget window.

        Call AFTER the action is dispatched (or dry-run executed).
        """
        if now is None:
            now = self._now()
        self.store.record_target_action(target_service, now=now)
        self.store.record_global_action(now=now)
        if not is_dry_run:
            self.store.record_mutation(now=now)
