"""Feature Leakage Prevention Guard.

Enforces strict separation between observable features and ground-truth labels,
preventing target leakage in downstream ML models (Anomaly Detection, Fault Classification, RCA).
"""

from __future__ import annotations

from typing import Any, Dict, List, Set
from fault_injector.core.ground_truth import ExperimentManifest
from fault_injector.dataset.windowing import TemporalWindow


class DataLeakageError(Exception):
    """Raised when ground-truth labels or configuration leaks into feature vectors."""
    pass


class LeakageGuard:
    """Enforces strict isolation of predictive features from ground-truth labels."""

    # Ground-truth labels and experimental shortcuts that must NEVER appear in feature tables
    PROHIBITED_FEATURE_COLUMNS: Set[str] = {
        "fault_type",
        "scenario_id",
        "expected_root_cause_service",
        "expected_affected_services",
        "is_anomaly",
        "system_is_anomaly",
        "service_is_anomaly",
        "root_cause_service",
        "is_root_cause",
        "target_service",
        "fault_active",
        "quality_status",
        "injection_succeeded",
        "impact_observed",
    }

    @classmethod
    def validate_features(cls, feature_record: Dict[str, Any]) -> None:
        """Validates that a feature dictionary contains zero prohibited target columns."""
        for col in cls.PROHIBITED_FEATURE_COLUMNS:
            if col in feature_record:
                raise DataLeakageError(
                    f"Data leakage detected! Prohibited ground-truth column '{col}' found in feature vector."
                )

    @staticmethod
    def create_label_record(
        window: TemporalWindow,
        manifest: ExperimentManifest,
        service_available: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Creates an independent, separate ground-truth label record for a window.

        Captures:
        - system_is_anomaly: 1 if cluster incident is active, 0 otherwise.
        - service_is_anomaly: 1 if this specific service is abnormal/failing/degraded, 0 if healthy/unaffected.
        - is_anomaly: alias for system_is_anomaly (preserving backwards compatibility).
        - fault_type: incident-level fault family.
        - root_cause_service: incident-level ground truth string.
        - is_root_cause: candidate-level ranking target (1 if this service is the true root cause, 0 otherwise).
        """
        is_baseline_run = manifest.fault_type in ("NORMAL", "NONE")
        
        # Determine if system-level incident is actively occurring
        if is_baseline_run or window.phase in ("BASELINE", "PRE_FAULT"):
            system_active = False
        elif window.phase == "FAULT_ACTIVE":
            system_active = True
        elif window.phase == "POST_FAULT":
            # If target service was crashed and remains unrecovered, system fault persists
            if manifest.target_service in ("web-service", "ai-service") and service_available == 0.0:
                system_active = True
            else:
                system_active = False
        else:
            system_active = False

        # Service-level anomaly determination:
        # A service is only anomalous if it is the root cause OR in the verified affected set
        is_rc = 1 if (system_active and window.service_name == manifest.expected_root_cause_service) else 0
        
        affected_set = set(manifest.expected_affected_services or [])
        is_affected = window.service_name in affected_set
        service_anom = 1 if (is_rc == 1 or (system_active and is_affected)) else 0

        expected_rc = manifest.expected_root_cause_service if system_active else "NONE"

        return {
            "experiment_id": window.experiment_id,
            "window_index": window.window_index,
            "service_name": window.service_name,
            "phase": "BASELINE" if is_baseline_run else window.phase,
            # System-level anomaly indicator
            "system_is_anomaly": 1 if system_active else 0,
            # Defensible service-level anomaly indicator (unaffected services remain 0)
            "service_is_anomaly": service_anom,
            # Backwards-compatible alias for system-level anomaly detection
            "is_anomaly": 1 if system_active else 0,
            # Target for Task B (Fault Family Classification)
            "fault_type": manifest.fault_type if system_active else "NORMAL",
            # Target for Task C (Incident-Level Root Cause Localization)
            "root_cause_service": expected_rc,
            # Target for Task C (Candidate-Level Ranking: 1 for true root cause candidate, 0 otherwise)
            "is_root_cause": is_rc,
        }
