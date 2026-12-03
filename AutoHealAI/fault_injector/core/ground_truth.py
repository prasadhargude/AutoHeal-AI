"""Ground-Truth Recorder and Durable Audit Journal.

Provides authoritative host-side experiment journaling and manifest generation.
Ground truth represents what was deliberately injected, strictly decoupled from
observed telemetry impact or diagnostic inferences.
"""

from __future__ import annotations

import datetime
import json
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ExperimentManifest(BaseModel):
    """Complete, immutable ground-truth manifest for an experiment run."""

    experiment_id: str
    schema_version: str = "1.0.0"
    scenario_id: str
    fault_type: str
    target_service: str
    expected_root_cause_service: str
    expected_affected_services: List[str] = Field(default_factory=list)
    created_at_utc: str
    baseline_started_at_utc: Optional[str] = None
    injection_requested_at_utc: Optional[str] = None
    fault_started_at_utc: Optional[str] = None
    fault_ended_at_utc: Optional[str] = None
    post_fault_started_at_utc: Optional[str] = None
    completed_at_utc: Optional[str] = None
    configured_duration_seconds: float
    observed_duration_seconds: Optional[float] = None
    config_hash: str
    code_revision: Optional[str] = None
    injection_succeeded: bool = False
    impact_observed: bool = False
    cleanup_succeeded: bool = False
    telemetry_complete: bool = False
    quality_status: str = "PENDING"  # ACCEPTED, ACCEPTED_WITH_WARNINGS, REJECTED, INCOMPLETE, CLEANUP_REQUIRED
    quality_reasons: List[str] = Field(default_factory=list)
    parameters: Dict[str, Any] = Field(default_factory=dict)
    status: str = "CREATED"


class GroundTruthRecorder:
    """Authoritative host-side journal recorder with optional non-blocking Postgres mirror."""

    def __init__(self, experiment_id: str, journal_dir: Path | str = "experiments/journal") -> None:
        self.experiment_id = experiment_id
        self.journal_dir = Path(journal_dir)
        self.journal_dir.mkdir(parents=True, exist_ok=True)
        self.journal_file = self.journal_dir / f"{self.experiment_id}.jsonl"
        self._start_mono: Optional[float] = None
        self._fault_start_mono: Optional[float] = None
        self._fault_end_mono: Optional[float] = None

    @staticmethod
    def now_utc_iso() -> str:
        """Returns current wall-clock timestamp in UTC ISO8601 format with timezone."""
        return datetime.datetime.now(datetime.timezone.utc).isoformat()

    @staticmethod
    def get_git_revision() -> Optional[str]:
        """Captures active Git commit hash if in a Git repository."""
        try:
            res = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if res.returncode == 0:
                return res.stdout.strip()
        except Exception:
            pass
        return None

    def log_event(self, event_type: str, payload: Optional[Dict[str, Any]] = None) -> None:
        """Appends an event synchronously to the host-side append-only journal."""
        entry = {
            "experiment_id": self.experiment_id,
            "event_type": event_type,
            "timestamp_utc": self.now_utc_iso(),
            "monotonic_time": time.monotonic(),
            "payload": payload or {},
        }
        with self.journal_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
            f.flush()

        # Non-blocking mirror to Postgres if available
        self._mirror_event_to_postgres(event_type, entry["timestamp_utc"], entry["payload"])

    def record_fault_start(self) -> None:
        self._fault_start_mono = time.monotonic()
        self.log_event("fault_confirmed_active")

    def record_fault_end(self) -> float:
        self._fault_end_mono = time.monotonic()
        duration = 0.0
        if self._fault_start_mono is not None:
            duration = self._fault_end_mono - self._fault_start_mono
        self.log_event("fault_confirmed_ended", {"observed_duration_seconds": round(duration, 3)})
        return duration

    def save_manifest(self, manifest: ExperimentManifest, manifest_dir: Path | str = "datasets/manifests") -> Path:
        """Saves the finalized immutable manifest to JSON."""
        out_dir = Path(manifest_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = out_dir / f"{self.experiment_id}_manifest.json"
        with manifest_path.open("w", encoding="utf-8") as f:
            f.write(manifest.model_dump_json(indent=2))

        # Mirror manifest to Postgres
        self._mirror_manifest_to_postgres(manifest)
        return manifest_path

    def _mirror_event_to_postgres(self, event_type: str, timestamp_utc: str, payload: Dict[str, Any]) -> None:
        """Secondary non-blocking mirror. Fails gracefully if PostgreSQL is unreachable."""
        # Using Docker exec psql or psycopg if present. If Postgres is down, ignore error.
        try:
            # We do a quick non-blocking docker exec if autoheal-postgres container is running
            # Sanitized JSON payload
            payload_str = json.dumps(payload).replace("'", "''")
            cmd = [
                "docker", "exec", "autoheal-postgres",
                "psql", "-U", "autoheal_user", "-d", "autoheal", "-c",
                f"INSERT INTO experiment_events (experiment_id, event_type, timestamp_utc, payload) "
                f"VALUES ('{self.experiment_id}', '{event_type}', '{timestamp_utc}', '{payload_str}'::jsonb);",
            ]
            subprocess.run(cmd, capture_output=True, timeout=2, check=False)
        except Exception:
            # PostgreSQL mirror must NEVER block or fail an experiment
            pass

    def _mirror_manifest_to_postgres(self, manifest: ExperimentManifest) -> None:
        """Secondary non-blocking mirror for experiment record."""
        try:
            affected_json = json.dumps(manifest.expected_affected_services).replace("'", "''")
            reasons_json = json.dumps(manifest.quality_reasons).replace("'", "''")
            params_json = json.dumps(manifest.parameters).replace("'", "''")
            obs_dur = f"{manifest.observed_duration_seconds}" if manifest.observed_duration_seconds is not None else "NULL"
            code_rev = f"'{manifest.code_revision}'" if manifest.code_revision else "NULL"
            b_start = f"'{manifest.baseline_started_at_utc}'" if manifest.baseline_started_at_utc else "NULL"
            f_start = f"'{manifest.fault_started_at_utc}'" if manifest.fault_started_at_utc else "NULL"
            f_end = f"'{manifest.fault_ended_at_utc}'" if manifest.fault_ended_at_utc else "NULL"
            p_start = f"'{manifest.post_fault_started_at_utc}'" if manifest.post_fault_started_at_utc else "NULL"
            c_utc = f"'{manifest.completed_at_utc}'" if manifest.completed_at_utc else "NULL"

            query = f"""
            INSERT INTO experiments (
                experiment_id, schema_version, scenario_id, fault_type, target_service,
                expected_root_cause_service, expected_affected_services, created_at_utc,
                baseline_started_at_utc, fault_started_at_utc, fault_ended_at_utc,
                post_fault_started_at_utc, completed_at_utc, configured_duration_seconds,
                observed_duration_seconds, config_hash, code_revision, injection_succeeded,
                impact_observed, cleanup_succeeded, telemetry_complete, quality_status,
                quality_reasons, parameters, status
            ) VALUES (
                '{manifest.experiment_id}', '{manifest.schema_version}', '{manifest.scenario_id}',
                '{manifest.fault_type}', '{manifest.target_service}', '{manifest.expected_root_cause_service}',
                '{affected_json}'::jsonb, '{manifest.created_at_utc}', {b_start}, {f_start}, {f_end},
                {p_start}, {c_utc}, {manifest.configured_duration_seconds}, {obs_dur},
                '{manifest.config_hash}', {code_rev}, {manifest.injection_succeeded},
                {manifest.impact_observed}, {manifest.cleanup_succeeded}, {manifest.telemetry_complete},
                '{manifest.quality_status}', '{reasons_json}'::jsonb, '{params_json}'::jsonb, '{manifest.status}'
            ) ON CONFLICT (experiment_id) DO UPDATE SET
                observed_duration_seconds = EXCLUDED.observed_duration_seconds,
                completed_at_utc = EXCLUDED.completed_at_utc,
                injection_succeeded = EXCLUDED.injection_succeeded,
                impact_observed = EXCLUDED.impact_observed,
                cleanup_succeeded = EXCLUDED.cleanup_succeeded,
                telemetry_complete = EXCLUDED.telemetry_complete,
                quality_status = EXCLUDED.quality_status,
                quality_reasons = EXCLUDED.quality_reasons,
                status = EXCLUDED.status;
            """
            cmd = ["docker", "exec", "autoheal-postgres", "psql", "-U", "autoheal_user", "-d", "autoheal", "-c", query]
            subprocess.run(cmd, capture_output=True, timeout=3, check=False)
        except Exception:
            pass

    @classmethod
    def find_incomplete_experiments(cls, journal_dir: Path | str = "experiments/journal") -> List[Dict[str, Any]]:
        """Scans the host journal directory for incomplete or interrupted experiments."""
        p = Path(journal_dir)
        if not p.exists():
            return []
        incomplete = []
        for file in p.glob("*.jsonl"):
            exp_id = file.stem
            events = []
            try:
                with file.open("r", encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            events.append(json.loads(line))
            except Exception:
                continue

            event_types = [e.get("event_type") for e in events]
            is_completed = "experiment_completed" in event_types or "experiment_aborted" in event_types
            has_cleanup = "cleanup_verified" in event_types or "cleanup_succeeded" in event_types
            if not is_completed or not has_cleanup:
                last_event = events[-1] if events else {}
                incomplete.append({
                    "experiment_id": exp_id,
                    "journal_file": str(file),
                    "last_event_type": last_event.get("event_type"),
                    "last_timestamp_utc": last_event.get("timestamp_utc"),
                    "cleanup_verified": has_cleanup,
                })
        return incomplete
