"""Pre-Action State Snapshots for AutoHeal AI (Phase C).

Captures explicit, immutable snapshots of service and container state
prior to simulated or dry-run recovery actions.  Enforces freshness,
integrity checksums, and completeness checks.  Fails closed on any
missing or corrupted snapshot.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime
import hashlib
import json
import logging
from typing import Any, Callable, Dict, List, Optional
import uuid

from recovery_controller.contracts import RecoveryActionType

logger = logging.getLogger(__name__)

DEFAULT_SNAPSHOT_FRESHNESS_TTL_SECONDS: float = 60.0


class SnapshotError(Exception):
    """Base exception for snapshot capture and validation errors."""


class SnapshotValidationError(SnapshotError):
    """Raised when a snapshot is stale, incomplete, corrupted, or mismatched."""


@dataclass(frozen=True)
class PreActionSnapshot:
    """Immutable pre-action snapshot recording target service state."""

    snapshot_id: str
    incident_id: str
    action_type: RecoveryActionType
    target_service: str
    captured_at_utc: str
    freshness_ttl_seconds: float
    state_data: Dict[str, Any]
    is_complete: bool
    checksum: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "snapshot_id": self.snapshot_id,
            "incident_id": self.incident_id,
            "action_type": self.action_type.value,
            "target_service": self.target_service,
            "captured_at_utc": self.captured_at_utc,
            "freshness_ttl_seconds": self.freshness_ttl_seconds,
            "state_data": self.state_data,
            "is_complete": self.is_complete,
            "checksum": self.checksum,
        }


def compute_snapshot_checksum(state_data: Dict[str, Any]) -> str:
    """Compute deterministic SHA-256 checksum over canonical JSON of state data."""
    canonical_bytes = json.dumps(
        state_data,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(canonical_bytes).hexdigest()


def validate_snapshot(
    snapshot: Optional[PreActionSnapshot],
    expected_action: RecoveryActionType,
    expected_target: str,
    now: Optional[datetime.datetime] = None,
) -> None:
    """Validate snapshot presence, freshness, completeness, checksum, and target binding.

    Fails closed: raises SnapshotValidationError on any discrepancy.
    """
    if snapshot is None:
        raise SnapshotValidationError("Pre-action snapshot is required but is missing (None).")

    if not snapshot.is_complete:
        raise SnapshotValidationError(
            f"Pre-action snapshot '{snapshot.snapshot_id}' is marked incomplete. Refusing to proceed."
        )

    # Recompute and verify checksum
    recomputed = compute_snapshot_checksum(snapshot.state_data)
    if recomputed != snapshot.checksum:
        raise SnapshotValidationError(
            f"Pre-action snapshot '{snapshot.snapshot_id}' checksum mismatch: "
            f"stored='{snapshot.checksum}', recomputed='{recomputed}'. Snapshot corrupted."
        )

    # Check target and action type binding
    if snapshot.target_service != expected_target:
        raise SnapshotValidationError(
            f"Pre-action snapshot target '{snapshot.target_service}' does not match expected target '{expected_target}'."
        )
    if snapshot.action_type != expected_action:
        raise SnapshotValidationError(
            f"Pre-action snapshot action '{snapshot.action_type.value}' does not match expected action '{expected_action.value}'."
        )

    # Check freshness
    if now is None:
        now = datetime.datetime.now(datetime.timezone.utc)
    captured_dt = datetime.datetime.fromisoformat(snapshot.captured_at_utc)
    elapsed = (now - captured_dt).total_seconds()
    if elapsed > snapshot.freshness_ttl_seconds:
        raise SnapshotValidationError(
            f"Pre-action snapshot '{snapshot.snapshot_id}' is stale: "
            f"{elapsed:.1f}s elapsed (max TTL={snapshot.freshness_ttl_seconds:.1f}s)."
        )


class SnapshotManager:
    """Manages pre-action snapshot capture for all allowlisted actions."""

    def __init__(self, default_freshness_ttl: float = DEFAULT_SNAPSHOT_FRESHNESS_TTL_SECONDS) -> None:
        self.default_ttl = default_freshness_ttl

    def capture_snapshot(
        self,
        incident_id: str,
        action_type: RecoveryActionType,
        target_service: str,
        custom_state: Optional[Dict[str, Any]] = None,
        is_complete: bool = True,
        now: Optional[datetime.datetime] = None,
    ) -> PreActionSnapshot:
        """Capture a deterministic pre-action snapshot for the given action and target."""
        if now is None:
            now = datetime.datetime.now(datetime.timezone.utc)

        captured_at_utc = now.isoformat()

        if custom_state is not None:
            state_data = custom_state
        else:
            state_data = self._generate_default_state(action_type, target_service, captured_at_utc)

        checksum = compute_snapshot_checksum(state_data)

        return PreActionSnapshot(
            snapshot_id=f"snap-{uuid.uuid4()}",
            incident_id=incident_id,
            action_type=action_type,
            target_service=target_service,
            captured_at_utc=captured_at_utc,
            freshness_ttl_seconds=self.default_ttl,
            state_data=state_data,
            is_complete=is_complete,
            checksum=checksum,
        )

    def _generate_default_state(
        self,
        action_type: RecoveryActionType,
        target_service: str,
        timestamp: str,
    ) -> Dict[str, Any]:
        """Generate simulated pre-action baseline state depending on the action type."""
        target_hash = hashlib.sha256(target_service.encode()).hexdigest()[:12]

        if action_type == RecoveryActionType.RESTART_CONTAINER:
            return {
                "container_id": f"cont-{target_service}-{target_hash}",
                "image_digest": f"sha256:{hashlib.sha256((target_service + ':v1.0.0').encode()).hexdigest()}",
                "status": "RUNNING",
                "environment": {"SERVICE_NAME": target_service, "ENV": "production"},
                "mounts": ["/var/run/app", "/data/storage"],
                "port_bindings": {"8080/tcp": 8080},
                "resource_limits": {"memory_mb": 512, "cpus": 1.0},
                "captured_at": timestamp,
            }
        elif action_type == RecoveryActionType.FLUSH_CONNECTION_POOL:
            return {
                "pool_name": f"{target_service}-hikari-pool",
                "maximum_pool_size": 20,
                "minimum_idle": 5,
                "idle_timeout_ms": 30000,
                "connection_timeout_ms": 5000,
                "active_connections": 12,
                "idle_connections": 8,
                "captured_at": timestamp,
            }
        elif action_type == RecoveryActionType.CIRCUIT_BREAKER_ISOLATION:
            return {
                "circuit_name": f"{target_service}-circuit-breaker",
                "state": "CLOSED",
                "failure_rate_threshold": 50.0,
                "wait_duration_in_open_state_seconds": 60,
                "ring_buffer_size": 100,
                "captured_at": timestamp,
            }
        elif action_type == RecoveryActionType.RELOAD_CONFIGURATION:
            return {
                "config_file": f"/etc/autoheal/{target_service}.yaml",
                "content_hash": hashlib.sha256(f"initial-config-{target_service}".encode()).hexdigest(),
                "raw_content": f"# Configuration for {target_service}\nversion: 1.0.0\nlog_level: INFO\n",
                "last_modified_utc": timestamp,
                "captured_at": timestamp,
            }
        else:  # NOOP_MONITOR
            return {
                "baseline_http_5xx_rate": 0.0,
                "baseline_latency_p95_ms": 120.0,
                "captured_at": timestamp,
            }
