"""Structured Incident Audit Logger and Secret Redaction Module for AutoHeal AI (Phase 20 Extension).

Implements centralized structured JSON logging for the entire incident lifecycle with:
- Strict JSON schema adherence
- Regex-based secret redaction (passwords, JWTs, API keys, Authorization headers)
- Configurable log rotation and retention
- Thread-safe append-only persistence
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import datetime
import json
import logging
import os
from pathlib import Path
import re
import threading
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Sensitive key patterns to redact
SECRET_KEY_PATTERNS = re.compile(
    r"(password|passwd|pwd|secret|token|jwt|bearer|authorization|api[_-]?key|private[_-]?key)",
    re.IGNORECASE,
)

# Sensitive string patterns (e.g. JWT tokens, Bearer headers, standard API keys)
JWT_PATTERN = re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")
BEARER_PATTERN = re.compile(r"Bearer\s+[A-Za-z0-9_.-]+", re.IGNORECASE)
API_KEY_PATTERN = re.compile(r"(?:key|token|secret)\s*[:=]\s*['\"]?([A-Za-z0-9_.-]{16,})['\"]?", re.IGNORECASE)
PASSWORD_STR_PATTERN = re.compile(
    r"(password|passwd|pwd|secret|api[_-]?key|token)\s*([:=])\s*['\"]?([^'\"\s,;&]+)['\"]?",
    re.IGNORECASE,
)


def redact_secrets(val: Any) -> Any:
    """Recursively redact secrets, credentials, and tokens from data structures."""
    if isinstance(val, dict):
        redacted = {}
        for k, v in val.items():
            if SECRET_KEY_PATTERNS.search(str(k)):
                redacted[k] = "***REDACTED***"
            else:
                redacted[k] = redact_secrets(v)
        return redacted
    elif isinstance(val, (list, tuple, set)):
        return [redact_secrets(item) for item in val]
    elif isinstance(val, str):
        # Redact JWTs and Bearer tokens in strings
        s = JWT_PATTERN.sub("***REDACTED_JWT***", val)
        s = BEARER_PATTERN.sub("Bearer ***REDACTED***", s)
        s = PASSWORD_STR_PATTERN.sub(r"\1\2***REDACTED***", s)
        return s
    return val


@dataclass
class IncidentAuditEvent:
    """Canonical structured incident audit event conforming to Part E."""

    timestamp_utc: str
    level: str  # "INFO", "WARNING", "ERROR", "CRITICAL"
    service_name: str
    component: str  # "monitor", "controller", "diagnosis", "policy", "executor", "verifier", "report_service"
    event_type: str  # e.g. "SERVICE_HEALTH_CHANGED", "INCIDENT_OPENED", "DIAGNOSIS_COMPLETED", etc.
    incident_id: Optional[str] = None
    run_id: Optional[str] = None
    action_id: Optional[str] = None
    correlation_id: Optional[str] = None
    trace_id: Optional[str] = None
    fault_type: Optional[str] = None
    severity: Optional[str] = None
    lifecycle_state: Optional[str] = None
    policy_decision: Optional[str] = None
    reason_code: Optional[str] = None
    execution_status: Optional[str] = None
    verification_status: Optional[str] = None
    duration_ms: Optional[float] = None
    message: str = ""
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary with secret redaction applied."""
        d = {
            "timestamp_utc": self.timestamp_utc,
            "level": self.level,
            "service_name": self.service_name,
            "component": self.component,
            "event_type": self.event_type,
            "incident_id": self.incident_id,
            "run_id": self.run_id,
            "action_id": self.action_id,
            "correlation_id": self.correlation_id,
            "trace_id": self.trace_id,
            "fault_type": self.fault_type,
            "severity": self.severity,
            "lifecycle_state": self.lifecycle_state,
            "policy_decision": self.policy_decision,
            "reason_code": self.reason_code,
            "execution_status": self.execution_status,
            "verification_status": self.verification_status,
            "duration_ms": round(self.duration_ms, 2) if self.duration_ms is not None else None,
            "message": redact_secrets(self.message),
            "details": redact_secrets(self.details),
        }
        return d


class StructuredAuditLogger:
    """Centralized, thread-safe structured incident audit logger with rotation and permanent archive."""

    def __init__(
        self,
        log_file_path: Optional[str] = None,
        permanent_archive_path: Optional[str] = None,
        max_file_size_bytes: int = 5 * 1024 * 1024,  # 5 MB
        max_backup_files: int = 5,
    ) -> None:
        self.log_file_path = Path(
            log_file_path
            or os.getenv("AUTOHEAL_AUDIT_LOG_PATH", "data/incident_audit.jsonl")
        )
        self.permanent_archive_path = Path(
            permanent_archive_path
            or os.getenv(
                "AUTOHEAL_PERMANENT_AUDIT_PATH",
                str(self.log_file_path.parent / "incident_audit_permanent.jsonl"),
            )
        )
        self.max_file_size_bytes = max_file_size_bytes
        self.max_backup_files = max_backup_files
        self._lock = threading.Lock()
        self._in_memory_events: List[IncidentAuditEvent] = []
        self._max_in_memory = 1000

        # Ensure directories exist
        self.log_file_path.parent.mkdir(parents=True, exist_ok=True)
        self.permanent_archive_path.parent.mkdir(parents=True, exist_ok=True)

    def log(
        self,
        event_type: str,
        service_name: str,
        component: str,
        level: str = "INFO",
        incident_id: Optional[str] = None,
        run_id: Optional[str] = None,
        action_id: Optional[str] = None,
        correlation_id: Optional[str] = None,
        trace_id: Optional[str] = None,
        fault_type: Optional[str] = None,
        severity: Optional[str] = None,
        lifecycle_state: Optional[str] = None,
        policy_decision: Optional[str] = None,
        reason_code: Optional[str] = None,
        execution_status: Optional[str] = None,
        verification_status: Optional[str] = None,
        duration_ms: Optional[float] = None,
        message: str = "",
        details: Optional[Dict[str, Any]] = None,
    ) -> IncidentAuditEvent:
        """Create, record, and persist an audit event."""
        now_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        event = IncidentAuditEvent(
            timestamp_utc=now_utc,
            level=level,
            service_name=service_name,
            component=component,
            event_type=event_type,
            incident_id=incident_id,
            run_id=run_id,
            action_id=action_id,
            correlation_id=correlation_id,
            trace_id=trace_id,
            fault_type=fault_type,
            severity=severity,
            lifecycle_state=lifecycle_state,
            policy_decision=policy_decision,
            reason_code=reason_code,
            execution_status=execution_status,
            verification_status=verification_status,
            duration_ms=duration_ms,
            message=message,
            details=details or {},
        )

        with self._lock:
            self._in_memory_events.append(event)
            if len(self._in_memory_events) > self._max_in_memory:
                self._in_memory_events.pop(0)

            self._persist_event(event)

        return event

    def _rotate_if_needed(self) -> None:
        """Rotate log file if size exceeds maximum configured threshold."""
        try:
            if not self.log_file_path.exists():
                return
            if self.log_file_path.stat().st_size >= self.max_file_size_bytes:
                for i in range(self.max_backup_files - 1, 0, -1):
                    src = self.log_file_path.with_name(f"{self.log_file_path.stem}.{i}{self.log_file_path.suffix}")
                    dst = self.log_file_path.with_name(f"{self.log_file_path.stem}.{i+1}{self.log_file_path.suffix}")
                    if src.exists():
                        if dst.exists():
                            dst.unlink()
                        src.rename(dst)
                first_backup = self.log_file_path.with_name(f"{self.log_file_path.stem}.1{self.log_file_path.suffix}")
                if first_backup.exists():
                    first_backup.unlink()
                self.log_file_path.rename(first_backup)
        except Exception as e:
            logger.warning(f"Audit log rotation failed: {e}")

    def _persist_event(self, event: IncidentAuditEvent) -> None:
        """Append event to operational log (rotated) and permanent archive if incident-related."""
        try:
            self._rotate_if_needed()
            event_line = json.dumps(event.to_dict()) + "\n"
            with open(self.log_file_path, "a", encoding="utf-8") as f:
                f.write(event_line)

            # Permanent retention: incident-specific events are never rotated or purged
            if event.incident_id:
                with open(self.permanent_archive_path, "a", encoding="utf-8") as f_perm:
                    f_perm.write(event_line)
        except Exception as e:
            logger.error(f"Failed to write audit event to disk: {e}")

    def get_events_for_incident(self, incident_id: str) -> List[Dict[str, Any]]:
        """Retrieve all recorded audit events for a given incident across memory, active, rotated, and permanent stores."""
        results: List[Dict[str, Any]] = []
        seen_keys = set()

        def add_event(data: Dict[str, Any]):
            if data.get("incident_id") == incident_id:
                key = (
                    data.get("timestamp_utc"),
                    data.get("event_type"),
                    data.get("lifecycle_state"),
                    data.get("message"),
                )
                if key not in seen_keys:
                    seen_keys.add(key)
                    results.append(data)

        with self._lock:
            # 1. In-memory
            for ev in self._in_memory_events:
                add_event(ev.to_dict())

        # 2. Permanent archive (immune to rotation)
        if self.permanent_archive_path.exists():
            with open(self.permanent_archive_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            add_event(json.loads(line))
                        except Exception:
                            continue

        # 3. Active log file
        if self.log_file_path.exists():
            with open(self.log_file_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            add_event(json.loads(line))
                        except Exception:
                            continue

        # 4. Rotated backup files (e.g. .1, .2)
        for i in range(1, self.max_backup_files + 1):
            rotated_file = self.log_file_path.with_name(
                f"{self.log_file_path.stem}.{i}{self.log_file_path.suffix}"
            )
            if rotated_file.exists():
                with open(rotated_file, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line:
                            try:
                                add_event(json.loads(line))
                            except Exception:
                                continue

        # Sort chronologically by timestamp
        results.sort(key=lambda x: x.get("timestamp_utc", ""))
        return results

    def get_recent_events(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Retrieve recent audit events."""
        with self._lock:
            return [ev.to_dict() for ev in self._in_memory_events[-limit:]]

    def get_storage_info(self) -> Dict[str, Any]:
        """Return sanitized storage architecture info distinguishing operational and permanent logs."""
        rotated_count = sum(
            1
            for i in range(1, self.max_backup_files + 1)
            if self.log_file_path.with_name(f"{self.log_file_path.stem}.{i}{self.log_file_path.suffix}").exists()
        )
        return {
            "operational_log": {
                "filename": self.log_file_path.name,
                "exists": self.log_file_path.exists(),
                "size_bytes": self.log_file_path.stat().st_size if self.log_file_path.exists() else 0,
                "max_file_size_bytes": self.max_file_size_bytes,
                "max_backup_files": self.max_backup_files,
                "rotated_backups_present": rotated_count,
                "retention_policy": "Size-rotated operational log (5 MB x 5 backups)",
            },
            "permanent_archive": {
                "filename": self.permanent_archive_path.name,
                "exists": self.permanent_archive_path.exists(),
                "size_bytes": self.permanent_archive_path.stat().st_size if self.permanent_archive_path.exists() else 0,
                "retention_policy": "Append-only unrotated permanent incident audit archive",
            },
        }

    def search_events(
        self,
        incident_id: Optional[str] = None,
        action_id: Optional[str] = None,
        correlation_id: Optional[str] = None,
        service: Optional[str] = None,
        event_type: Optional[str] = None,
        level: Optional[str] = None,
        component: Optional[str] = None,
        start_utc: Optional[str] = None,
        end_utc: Optional[str] = None,
        source: str = "all",  # "all" | "operational" | "permanent"
        limit: int = 100,
        offset: int = 0,
    ) -> Dict[str, Any]:
        """Query structured audit events across operational and permanent audit stores."""
        results: List[Dict[str, Any]] = []
        seen_keys = set()
        malformed_lines_skipped = 0

        def _read_jsonl(path: Path, store_label: str) -> None:
            nonlocal malformed_lines_skipped
            if not path.exists():
                return
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                        if not isinstance(data, dict):
                            malformed_lines_skipped += 1
                            continue
                    except Exception:
                        malformed_lines_skipped += 1
                        continue
                    key = (
                        data.get("timestamp_utc"),
                        data.get("event_type"),
                        data.get("incident_id"),
                        data.get("message"),
                    )
                    if key not in seen_keys:
                        seen_keys.add(key)
                        rec = redact_secrets(data)
                        rec["_storage_source"] = store_label
                        results.append(rec)

        if source in ("all", "permanent"):
            _read_jsonl(self.permanent_archive_path, "PERMANENT_ARCHIVE")

        if source in ("all", "operational"):
            _read_jsonl(self.log_file_path, "OPERATIONAL_LOG")
            for i in range(1, self.max_backup_files + 1):
                rotated = self.log_file_path.with_name(
                    f"{self.log_file_path.stem}.{i}{self.log_file_path.suffix}"
                )
                _read_jsonl(rotated, f"OPERATIONAL_ROTATED_{i}")

        with self._lock:
            for ev in self._in_memory_events:
                d = redact_secrets(ev.to_dict())
                if source == "permanent" and not d.get("incident_id"):
                    continue
                key = (
                    d.get("timestamp_utc"),
                    d.get("event_type"),
                    d.get("incident_id"),
                    d.get("message"),
                )
                if key not in seen_keys:
                    seen_keys.add(key)
                    d["_storage_source"] = "IN_MEMORY_BUFFER"
                    results.append(d)

        # Apply filters
        filtered: List[Dict[str, Any]] = []
        for ev in results:
            if incident_id and incident_id.lower() not in str(ev.get("incident_id") or "").lower():
                continue
            if action_id and action_id.lower() not in str(ev.get("action_id") or "").lower():
                continue
            if correlation_id and correlation_id.lower() not in str(ev.get("correlation_id") or "").lower():
                continue
            if service and ev.get("service_name") != service:
                continue
            if event_type and ev.get("event_type") != event_type:
                continue
            if level and ev.get("level") != level:
                continue
            if component and ev.get("component") != component:
                continue
            ts = ev.get("timestamp_utc") or ""
            if start_utc and ts < start_utc:
                continue
            if end_utc and ts > end_utc:
                continue
            filtered.append(ev)

        filtered.sort(key=lambda x: x.get("timestamp_utc", ""), reverse=True)
        total = len(filtered)
        return {
            "events": filtered[offset : offset + limit],
            "total": total,
            "limit": limit,
            "offset": offset,
            "malformed_lines_skipped": malformed_lines_skipped,
            "storage_info": self.get_storage_info(),
        }


# Global singleton instance
_global_audit_logger: Optional[StructuredAuditLogger] = None


def get_audit_logger() -> StructuredAuditLogger:
    global _global_audit_logger
    if _global_audit_logger is None:
        _global_audit_logger = StructuredAuditLogger()
    return _global_audit_logger
