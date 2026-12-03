"""Incident Intake, Window Correlation, and Deduplication Module.

Correlates streaming telemetry windows into unified incident contexts,
tracks consecutive anomaly window streaks, and suppresses duplicate events.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime
import hashlib
from typing import Any, Dict, List, Optional, Set, Tuple
import uuid


@dataclass
class IncidentContext:
    """State tracking for an active or historical operational incident."""

    incident_id: str
    created_at_utc: str
    last_seen_utc: str
    window_count: int = 1
    consecutive_anomaly_count: int = 1
    is_active: bool = True
    seen_window_signatures: Set[str] = field(default_factory=set)
    telemetry_history: List[Dict[str, Any]] = field(default_factory=list)
    recovery_attempts: int = 0
    last_recovery_time_utc: Optional[str] = None
    target_recovery_history: Dict[str, List[str]] = field(default_factory=dict)
    initial_fault: Optional[str] = None
    initial_root_cause: Optional[str] = None
    initial_diagnosis: Optional[Dict[str, Any]] = None
    observation_source: str = "LIVE"

    def record_initial_diagnosis(self, fault: str, root_cause: Optional[str], details: Optional[Dict[str, Any]] = None) -> None:
        """Lock in the immutable initial diagnosis for this incident."""
        if self.initial_fault is None:
            self.initial_fault = fault
            self.initial_root_cause = root_cause
            self.initial_diagnosis = details or {}


class IncidentCorrelator:
    """Manages incident lifecycle contexts, temporal correlation, and deduplication."""

    def __init__(
        self,
        incident_inactivity_timeout_seconds: float = 30.0,
        anomaly_confirmation_streak: int = 1,
    ) -> None:
        self.inactivity_timeout = incident_inactivity_timeout_seconds
        self.anomaly_streak_threshold = anomaly_confirmation_streak

        # Active incident tracking
        self.active_incident: Optional[IncidentContext] = None
        self.incident_history: List[IncidentContext] = []

    @staticmethod
    def _compute_window_signature(window: Dict[str, Any]) -> str:
        """Compute deterministic signature for window deduplication."""
        # Key on experiment_id + window_index if present, otherwise hash key metrics
        if "experiment_id" in window and "window_index" in window:
            return f"{window['experiment_id']}_{window['window_index']}"
        sig_data = [
            str(window.get("gw_availability")),
            str(window.get("web_availability")),
            str(window.get("ai_availability")),
            str(window.get("gw_http_5xx_rate")),
            str(window.get("web_http_5xx_rate")),
            str(window.get("web_error_log_count")),
        ]
        return hashlib.sha256(":".join(sig_data).encode("utf-8")).hexdigest()[:16]

    def correlate_window(
        self,
        system_window: Dict[str, Any],
        is_anomaly: bool,
        observation_source: str = "LIVE",
    ) -> Tuple[Optional[IncidentContext], bool]:
        """Correlate a telemetry window into an incident context.

        Returns:
            Tuple[Optional[IncidentContext], bool]: (incident_context, is_duplicate)
        """
        now_dt = datetime.datetime.now(datetime.timezone.utc)
        now_iso = now_dt.isoformat()
        window_sig = self._compute_window_signature(system_window)

        # 1. Nominal / Healthy Window Case
        if not is_anomaly:
            if self.active_incident and self.active_incident.is_active:
                # Check if incident has timed out or resolved
                last_seen_dt = datetime.datetime.fromisoformat(self.active_incident.last_seen_utc)
                if (now_dt - last_seen_dt).total_seconds() >= self.inactivity_timeout:
                    self.active_incident.is_active = False
                    self.incident_history.append(self.active_incident)
                    self.active_incident = None
            return None, False

        # 2. Anomalous Window Case
        if self.active_incident is not None and self.active_incident.is_active:
            # Check for duplicate window
            if window_sig in self.active_incident.seen_window_signatures:
                return self.active_incident, True  # Duplicate window detected

            # Existing ongoing incident
            self.active_incident.last_seen_utc = now_iso
            self.active_incident.window_count += 1
            self.active_incident.consecutive_anomaly_count += 1
            self.active_incident.seen_window_signatures.add(window_sig)
            self.active_incident.telemetry_history.append(system_window)
            return self.active_incident, False

        # 3. New Incident Intake
        inc_id = f"inc_{now_dt.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        new_inc = IncidentContext(
            incident_id=inc_id,
            created_at_utc=now_iso,
            last_seen_utc=now_iso,
            window_count=1,
            consecutive_anomaly_count=1,
            is_active=True,
            seen_window_signatures={window_sig},
            telemetry_history=[system_window],
            observation_source=observation_source,
        )
        self.active_incident = new_inc
        return new_inc, False

    def close_active_incident(self, reason: str = "RESOLVED") -> Optional[IncidentContext]:
        """Explicitly close and archive the active incident."""
        if self.active_incident is not None:
            self.active_incident.is_active = False
            inc = self.active_incident
            self.incident_history.append(inc)
            self.active_incident = None
            return inc
        return None
