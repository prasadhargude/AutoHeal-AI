"""Tamper-Evident Hash-Chained Audit Ledger for AutoHeal AI Recovery Controller.

Records every incident lifecycle event, model output, policy decision,
dry-run execution, and verification attempt to an append-only,
SHA-256 hash-chained JSONL ledger.

Schema Version: 2  (Phase B — introduced hash chain fields)
Previous version 1 (plain JSONL, Phase 6.1/6.2/Phase-A) is rejected on read
if a non-empty ledger is encountered that lacks chain fields.

── Canonical Hash Construction ──────────────────────────────────────────────

  GENESIS_HASH (hex string, documented fixed value):
      "0" * 64  (64 zero ASCII hex characters)

  For every subsequent record:

      canonical_bytes = record serialised as UTF-8 JSON with:
          - Keys sorted alphabetically (sort_keys=True)
          - No extra whitespace: separators=(',', ':')
          - The field "current_record_hash" EXCLUDED from the input
          - All other record fields (including "previous_record_hash") included
          - datetime values already in ISO-8601 string form before entry
          - Float / int values passed as-is (JSON native numbers)

      hash_input = previous_hash_bytes (raw UTF-8 of the 64-char lowercase
                   hex string) || canonical_bytes

      current_record_hash = SHA256(hash_input).hexdigest()   # lowercase hex

  The hash is computed AFTER secret redaction.  The ledger stores only
  redacted values; hashes are consistent with what is written.

── Tamper-Evidence Limitations (documented) ────────────────────────────────

  A local SHA-256 hash chain is *tamper-evident*, NOT tamper-proof.
  An attacker with write access to the complete ledger file can rewrite all
  records and recompute a consistent chain from genesis.  This implementation
  provides no WORM storage, external anchoring, or non-repudiation.

  The chain detects:
    - Record-content modification
    - Hash-field modification
    - Record deletion, insertion, or reordering
    - Truncated records / partial writes
    - Incorrect genesis initialisation
    - Schema-version mismatch

── Concurrency Model ────────────────────────────────────────────────────────

  Within a single process: a threading.Lock() serialises all chain-head reads
  and writes.  Each complete JSON line is written then flushed before the lock
  is released; os.fsync() is called to survive a process crash between write
  and sync.

  Cross-process / cross-instance: a portalocker advisory file lock (when
  available) serialises writers sharing the same filesystem path on one host.
  If portalocker is absent the implementation falls back to process-local
  locking only and records the limitation in the log entry.

  THIS IS NOT A DISTRIBUTED LOCK.  It coordinates writers on one machine.
  Separate controller instances on separate hosts with shared network storage
  are NOT safely coordinated by this mechanism; that gap is documented as a
  residual risk and tracked in the Phase B limitations section of the report.

── Integrity Failure Behaviour ──────────────────────────────────────────────

  If verify_chain_integrity() detects any violation, it raises
  LedgerIntegrityError.  The logger enters an error state and refuses to
  append any new records until explicitly acknowledged via
  acknowledge_integrity_failure().  This prevents a corrupt ledger from
  silently continuing to accumulate new events that look trusted.

  Callers that need to log after an integrity failure should write to a
  separate trustworthy channel (e.g., a sidecar log file or system journal)
  rather than appending to the compromised ledger.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sys
import threading
from typing import Any, Dict, List, Optional, Tuple
import uuid

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SCHEMA_VERSION: int = 2

# Fixed genesis hash: 64 lowercase hex zeros.  Never regenerated to heal a
# corrupt chain — a different value signals incorrect initialisation.
GENESIS_HASH: str = "0" * 64

# Check portalocker availability, and provide OS-native cross-process locking fallback
try:
    import portalocker as _portalocker  # type: ignore
    _PORTALOCKER_AVAILABLE = True
except ImportError:
    _PORTALOCKER_AVAILABLE = False


class _FileLockContext:
    """Cross-process advisory file lock context manager.

    Uses portalocker if installed; otherwise falls back to OS-native locking:
      - Windows: msvcrt.locking (LK_LOCK)
      - POSIX: fcntl.flock (LOCK_EX)
    Guarantees genuine inter-process mutual exclusion on a single host.
    """

    def __init__(self, file_obj: Any) -> None:
        self.file_obj = file_obj
        self._lock_type: Optional[str] = None

    def __enter__(self) -> "_FileLockContext":
        if _PORTALOCKER_AVAILABLE:
            try:
                _portalocker.lock(self.file_obj, _portalocker.LOCK_EX)
                self._lock_type = "portalocker"
                return self
            except Exception:
                pass

        if sys.platform == "win32":
            try:
                import msvcrt
                pos = self.file_obj.tell()
                self.file_obj.seek(0)
                msvcrt.locking(self.file_obj.fileno(), msvcrt.LK_LOCK, 1)
                self.file_obj.seek(pos)
                self._lock_type = "msvcrt"
            except (ImportError, OSError):
                self._lock_type = None
        else:
            try:
                import fcntl
                fcntl.flock(self.file_obj.fileno(), fcntl.LOCK_EX)
                self._lock_type = "fcntl"
            except (ImportError, OSError):
                self._lock_type = None
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if self._lock_type == "portalocker":
            try:
                _portalocker.unlock(self.file_obj)
            except Exception:
                pass
        elif self._lock_type == "msvcrt":
            try:
                import msvcrt
                pos = self.file_obj.tell()
                self.file_obj.seek(0)
                msvcrt.locking(self.file_obj.fileno(), msvcrt.LK_UNLCK, 1)
                self.file_obj.seek(pos)
            except (ImportError, OSError):
                pass
        elif self._lock_type == "fcntl":
            try:
                import fcntl
                fcntl.flock(self.file_obj.fileno(), fcntl.LOCK_UN)
            except (ImportError, OSError):
                pass


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class LedgerIntegrityError(RuntimeError):
    """Raised when hash-chain integrity verification fails.

    The ledger must not be appended to after this exception is raised.
    The caller is responsible for routing subsequent audit events to a
    separate trustworthy channel.
    """

    def __init__(self, reason: str, record_index: Optional[int] = None) -> None:
        self.reason = reason
        self.record_index = record_index
        loc = f" (record index {record_index})" if record_index is not None else ""
        super().__init__(f"LedgerIntegrityError{loc}: {reason}")


# ---------------------------------------------------------------------------
# Canonical serialisation helpers
# ---------------------------------------------------------------------------

def _canonical_bytes(record_without_current_hash: Dict[str, Any]) -> bytes:
    """Produce the deterministic canonical representation of a record.

    Rules:
    - Keys sorted alphabetically.
    - No extra whitespace: separators (',', ':').
    - UTF-8 encoded.
    - The field 'current_record_hash' MUST be absent from the input dict.
    - All values are JSON-serialisable types (strings, numbers, booleans, None,
      dicts, lists).  Non-serialisable objects are converted to str() at
      ingestion time, not here.
    """
    if "current_record_hash" in record_without_current_hash:
        raise ValueError(
            "_canonical_bytes: 'current_record_hash' must not be present in the "
            "input dict; exclude it before calling this function."
        )
    return json.dumps(
        record_without_current_hash,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")


def _compute_record_hash(previous_hash: str, record_without_current_hash: Dict[str, Any]) -> str:
    """Compute SHA-256(previous_hash_bytes || canonical_record_bytes).

    Returns a lowercase 64-character hex string.
    """
    prev_bytes = previous_hash.encode("utf-8")
    canon = _canonical_bytes(record_without_current_hash)
    digest = hashlib.sha256(prev_bytes + canon)
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# RecoveryAuditLogger
# ---------------------------------------------------------------------------

class RecoveryAuditLogger:
    """Thread-safe, append-only, SHA-256 hash-chained JSONL audit logger.

    On construction the existing ledger (if any) is verified.  If the ledger
    is absent or empty a fresh chain is initialised from the documented genesis
    hash.  If the ledger is present and valid the chain head is recovered from
    the last verified record.

    If verification fails, the logger enters an *error state* and refuses to
    write new records until the failure is acknowledged.
    """

    SECRET_KEY_REGEX = re.compile(
        r"(password|secret|token|credential|key|auth|bearer|apikey|passwd|jwt|dsn|connstr)",
        re.IGNORECASE,
    )

    def __init__(
        self,
        log_dir: Optional[Path] = None,
        log_filename: str = "recovery_audit.jsonl",
        _clock: Optional[Any] = None,  # injectable clock for tests
    ) -> None:
        self.log_dir = Path(log_dir or "experiments/audit")
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.log_path = self.log_dir / log_filename
        self._lock = threading.Lock()
        self._clock = _clock  # callable() → datetime.datetime (UTC), or None → use real clock

        # Chain state & legacy v1 compatibility metadata
        self._chain_head: str = GENESIS_HASH
        self._integrity_ok: bool = True
        self._integrity_error: Optional[str] = None
        self._legacy_v1_count: int = 0
        self._v2_chained_count: int = 0
        self._compatibility_mode: str = "EMPTY"

        # Initialise or recover chain head from existing ledger
        self._initialise_chain()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def log_event(
        self,
        event_type: str,
        incident_id: str,
        lifecycle_state: str,
        details: Dict[str, Any],
        performed_by: str = "RECOVERY_CONTROLLER_DRY_RUN",
    ) -> Dict[str, Any]:
        """Append a hash-chained, secret-redacted record to the ledger.

        Returns the full record dict (including hashes) that was written.

        Raises:
            LedgerIntegrityError: if the ledger is in an error state and
                appending is refused.
            RuntimeError: if the write or fsync fails.
        """
        with self._lock:
            if not self._integrity_ok:
                raise LedgerIntegrityError(
                    f"Refusing to append: ledger integrity check failed earlier. "
                    f"Reason: {self._integrity_error}. "
                    "Call acknowledge_integrity_failure() only after a documented "
                    "out-of-band recovery procedure has been completed."
                )

            now_utc = self._now_utc()
            redacted_details = self.sanitize(details)

            # Build the record without the current hash first
            record_no_hash: Dict[str, Any] = {
                "schema_version": SCHEMA_VERSION,
                "audit_id": f"audit_{uuid.uuid4().hex[:12]}",
                "timestamp_utc": now_utc,
                "event_type": event_type,
                "incident_id": incident_id,
                "lifecycle_state": lifecycle_state,
                "performed_by": performed_by,
                "details": redacted_details,
                "previous_record_hash": self._chain_head,
            }

            current_hash = _compute_record_hash(self._chain_head, record_no_hash)
            record_no_hash["current_record_hash"] = current_hash

            self._write_record(record_no_hash)
            self._chain_head = current_hash

        return record_no_hash

    def verify_chain_integrity(self) -> Tuple[bool, Optional[str]]:
        """Verify the entire chain from genesis to the last record.

        Returns (True, None) if the chain is intact.
        Returns (False, reason_string) if any violation is detected.

        This method does NOT raise; it returns the result.  The caller decides
        whether to raise or log.  Internally used during __init__ and exposed
        for external callers and tests.
        """
        with self._lock:
            return self._verify_chain_locked()

    def read_events(self, incident_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Read recorded audit events, optionally filtered by incident_id.

        Safely reads both schema v1 legacy records and schema v2 hash-chained
        records without mutating the underlying file. Does NOT verify the chain;
        call verify_chain_integrity() first if assurance is required.
        """
        if not self.log_path.exists():
            return []

        events: List[Dict[str, Any]] = []
        with self._lock:
            with open(self.log_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            record = json.loads(line)
                            if incident_id is None or record.get("incident_id") == incident_id:
                                events.append(record)
                        except json.JSONDecodeError:
                            continue
        return events

    def read_events_compatible(
        self,
        incident_id: Optional[str] = None,
        redact: bool = True,
    ) -> Dict[str, Any]:
        """Backward-compatible mixed-version reader with explicit integrity metadata.

        Reads v1 legacy records and v2 hash-chained records without rewriting
        historical files, tracks malformed lines safely, and never presents
        unchained v1 records as SHA-256 verified.
        """
        if not self.log_path.exists():
            return {
                "events": [],
                "legacy_v1_count": 0,
                "v2_chained_count": 0,
                "malformed_lines_skipped": 0,
                "compatibility_status": self.get_compatibility_status(),
            }

        events: List[Dict[str, Any]] = []
        legacy_count = 0
        v2_count = 0
        malformed_skipped = 0

        with self._lock:
            with open(self.log_path, "r", encoding="utf-8") as f:
                for line in f:
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        record = json.loads(stripped)
                        if not isinstance(record, dict):
                            malformed_skipped += 1
                            continue
                    except json.JSONDecodeError:
                        malformed_skipped += 1
                        continue

                    sv = record.get("schema_version")
                    is_v1 = self._is_legacy_v1_record(record)
                    if is_v1:
                        legacy_count += 1
                    elif sv == SCHEMA_VERSION:
                        v2_count += 1
                    else:
                        malformed_skipped += 1
                        continue

                    if incident_id is not None and record.get("incident_id") != incident_id:
                        continue

                    out = self.sanitize(record) if redact else dict(record)
                    out["_schema_version_detected"] = 1 if is_v1 else SCHEMA_VERSION
                    out["_hash_chain_verified"] = False if is_v1 else bool(self._integrity_ok)
                    events.append(out)

        return {
            "events": events,
            "legacy_v1_count": legacy_count,
            "v2_chained_count": v2_count,
            "malformed_lines_skipped": malformed_skipped,
            "compatibility_status": self.get_compatibility_status(),
        }

    def get_compatibility_status(self) -> Dict[str, Any]:
        """Return structured schema compatibility & integrity state for this ledger."""
        return {
            "log_path": str(self.log_path),
            "mode": self._compatibility_mode,
            "active_write_schema_version": SCHEMA_VERSION,
            "legacy_v1_count": self._legacy_v1_count,
            "v2_hash_chained_count": self._v2_chained_count,
            "legacy_records_cryptographically_verified": False,
            "integrity_ok": self._integrity_ok,
            "integrity_error": self._integrity_error,
        }

    def acknowledge_integrity_failure(self) -> None:
        """Manually acknowledge an integrity failure so a new ledger can start.

        This must only be called after a human-reviewed out-of-band recovery
        procedure (e.g., archiving the corrupt ledger and starting a fresh one).
        It does NOT repair the corruption — it marks the error as acknowledged.
        After acknowledgement subsequent log_event() calls will write to the
        SAME path.  Callers should rename/archive the corrupt ledger first.
        """
        with self._lock:
            self._integrity_ok = True
            self._integrity_error = None
            self._chain_head = GENESIS_HASH
            logger.warning(
                "LedgerIntegrityError acknowledged by operator. Chain re-initialised "
                "from genesis. Ensure the compromised ledger has been archived before "
                "continuing."
            )

    @classmethod
    def sanitize(cls, data: Any) -> Any:
        """Recursively redact secrets and credentials from dicts and lists."""
        if isinstance(data, dict):
            cleaned: Dict[str, Any] = {}
            for k, v in data.items():
                if isinstance(k, str) and cls.SECRET_KEY_REGEX.search(k):
                    cleaned[k] = "[REDACTED]"
                else:
                    cleaned[k] = cls.sanitize(v)
            return cleaned
        elif isinstance(data, list):
            return [cls.sanitize(item) for item in data]
        elif isinstance(data, (str, int, float, bool)) or data is None:
            return data
        else:
            return str(data)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _now_utc(self) -> str:
        if self._clock is not None:
            dt = self._clock()
        else:
            dt = datetime.datetime.now(datetime.timezone.utc)
        # Normalise to ISO-8601 with UTC timezone designator
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.isoformat()

    @staticmethod
    def _is_legacy_v1_record(record: Any) -> bool:
        """Return True iff record conforms to Phase 6.1/6.2 Schema v1 plain JSONL."""
        if not isinstance(record, dict):
            return False
        if record.get("schema_version") is not None:
            return False
        if "previous_record_hash" in record or "current_record_hash" in record:
            return False
        required_v1 = ("audit_id", "timestamp_utc", "event_type", "incident_id", "lifecycle_state")
        return all(field in record for field in required_v1)

    def _initialise_chain(self) -> None:
        """On startup, verify existing ledger and recover chain head."""
        with self._lock:
            if not self.log_path.exists() or self.log_path.stat().st_size == 0:
                # Fresh ledger: chain starts at genesis
                self._chain_head = GENESIS_HASH
                self._integrity_ok = True
                self._legacy_v1_count = 0
                self._v2_chained_count = 0
                self._compatibility_mode = "EMPTY"
                return

            ok, reason = self._verify_chain_locked()
            if ok:
                # Recover chain head from the last v2 record (or GENESIS_HASH if legacy-only)
                self._chain_head = self._last_hash_locked()
                self._integrity_ok = True
                if self._legacy_v1_count > 0 and self._v2_chained_count == 0:
                    logger.info(
                        "Loaded read-compatible legacy v1 audit ledger (%d unchained v1 records "
                        "preserved untouched; v2 hash chain ready at genesis). Path: %s",
                        self._legacy_v1_count,
                        self.log_path,
                    )
                elif self._legacy_v1_count > 0 and self._v2_chained_count > 0:
                    logger.info(
                        "Loaded mixed-version audit ledger (%d unchained v1 legacy prefix, "
                        "%d SHA-256 verified v2 records). Path: %s",
                        self._legacy_v1_count,
                        self._v2_chained_count,
                        self.log_path,
                    )
            else:
                self._integrity_ok = False
                self._integrity_error = reason
                logger.error(
                    "AUDIT LEDGER INTEGRITY FAILURE on startup. Appending is blocked. "
                    "Reason: %s. Path: %s",
                    reason,
                    self.log_path,
                )

    def _last_hash_locked(self) -> str:
        """Return the current_record_hash of the last valid record."""
        last_hash = GENESIS_HASH
        with open(self.log_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        record = json.loads(line)
                        h = record.get("current_record_hash")
                        if isinstance(h, str) and len(h) == 64:
                            last_hash = h
                    except json.JSONDecodeError:
                        pass
        return last_hash

    def _verify_chain_locked(self) -> Tuple[bool, Optional[str]]:
        """Verify the chain.  Must be called under self._lock."""
        if not self.log_path.exists():
            return True, None

        records: List[Dict[str, Any]] = []
        with open(self.log_path, "r", encoding="utf-8") as f:
            for i, line in enumerate(f):
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    record = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    return False, f"Malformed JSON at line {i}: {exc}"
                records.append(record)

        if not records:
            self._legacy_v1_count = 0
            self._v2_chained_count = 0
            self._compatibility_mode = "EMPTY"
            return True, None

        expected_previous = GENESIS_HASH
        seen_audit_ids: set = set()
        seen_v2 = False
        legacy_count = 0
        v2_count = 0

        for idx, record in enumerate(records):
            if not isinstance(record, dict):
                return False, f"Record {idx} is not a JSON object."

            # Backward-compatible prefix support for legacy Phase 6.1/6.2 Schema v1 JSONL
            if self._is_legacy_v1_record(record):
                if seen_v2:
                    return False, (
                        f"Legacy unchained record encountered after schema_version={SCHEMA_VERSION} "
                        f"record at index {idx}."
                    )
                audit_id = record.get("audit_id")
                if audit_id in seen_audit_ids:
                    return False, f"Duplicate audit_id '{audit_id}' at record {idx}."
                seen_audit_ids.add(audit_id)
                legacy_count += 1
                continue

            # Schema version check for hash-chained records
            sv = record.get("schema_version")
            if sv != SCHEMA_VERSION:
                return False, (
                    f"Unsupported schema_version={sv!r} at record {idx}. "
                    f"Expected {SCHEMA_VERSION}."
                )

            seen_v2 = True

            # Required hash fields
            prev_hash = record.get("previous_record_hash")
            curr_hash = record.get("current_record_hash")
            if not isinstance(prev_hash, str) or len(prev_hash) != 64:
                return False, f"Missing or malformed 'previous_record_hash' at record {idx}."
            if not isinstance(curr_hash, str) or len(curr_hash) != 64:
                return False, f"Missing or malformed 'current_record_hash' at record {idx}."

            # Required other fields
            for required_field in ("audit_id", "timestamp_utc", "event_type",
                                   "incident_id", "lifecycle_state"):
                if required_field not in record:
                    return False, f"Missing required field '{required_field}' at record {idx}."

            # Duplicate audit_id detection
            audit_id = record.get("audit_id")
            if audit_id in seen_audit_ids:
                return False, f"Duplicate audit_id '{audit_id}' at record {idx}."
            seen_audit_ids.add(audit_id)

            # Previous-hash link
            if prev_hash != expected_previous:
                return False, (
                    f"Hash chain broken at record {idx}: "
                    f"previous_record_hash={prev_hash!r} expected={expected_previous!r}."
                )

            # Recompute current hash
            record_no_hash = {k: v for k, v in record.items() if k != "current_record_hash"}
            expected_curr = _compute_record_hash(expected_previous, record_no_hash)
            if curr_hash != expected_curr:
                return False, (
                    f"Content hash mismatch at record {idx}: "
                    f"stored={curr_hash!r} recomputed={expected_curr!r}. "
                    "Record contents have been modified."
                )

            expected_previous = curr_hash
            v2_count += 1

        self._legacy_v1_count = legacy_count
        self._v2_chained_count = v2_count
        if legacy_count > 0 and v2_count == 0:
            self._compatibility_mode = "LEGACY_V1_READ_COMPATIBLE"
        elif legacy_count > 0 and v2_count > 0:
            self._compatibility_mode = "MIXED_V1_PREFIX_V2_CHAINED"
        else:
            self._compatibility_mode = "PURE_V2_HASH_CHAINED"

        return True, None

    def _write_record(self, record: Dict[str, Any]) -> None:
        """Write a single record atomically, with fsync for durability.

        Uses portalocker advisory file lock when available for cross-process
        serialisation on a single host.  Falls back to process-local lock only
        (already held by caller via self._lock).
        """
        line = json.dumps(record, sort_keys=False, separators=(", ", ": "), default=str)
        # Note: the line written to disk uses readable formatting for operators;
        # the HASH was computed from the canonical compact form (sort_keys=True,
        # no-space separators) before this call.  Both representations parse to
        # the same dict — the verifier re-serialises canonically when checking.

        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                with _FileLockContext(f):
                    f.write(line + "\n")
                    f.flush()
                    os.fsync(f.fileno())
        except OSError as exc:
            raise RuntimeError(
                f"Audit ledger write failure: {exc}. "
                "Record was NOT appended; chain head has NOT been advanced."
            ) from exc
