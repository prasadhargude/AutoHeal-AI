"""Quality Validator for Experiment Records and Datasets.

Validates temporal window sufficiency, telemetry completeness, observed impact,
and cleanup verification to assign authoritative scientific acceptance statuses.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple
from fault_injector.core.ground_truth import ExperimentManifest


class QualityValidator:
    """Evaluates dataset quality and determines experiment acceptance."""

    MIN_WINDOWS_PER_PHASE = 2

    @classmethod
    def evaluate_quality(
        cls,
        manifest: ExperimentManifest,
        feature_rows: List[Dict[str, Any]],
        label_rows: List[Dict[str, Any]],
    ) -> Tuple[str, List[str], bool]:
        """Evaluates data quality and returns (quality_status, reasons, impact_observed).

        Outcomes: ACCEPTED, ACCEPTED_WITH_WARNINGS, REJECTED, INCOMPLETE, CLEANUP_REQUIRED.
        """
        reasons: List[str] = []

        # 1. Cleanup check
        if not manifest.cleanup_succeeded:
            return "CLEANUP_REQUIRED", ["Target failed post-fault cleanup restoration"], False

        # 2. Window count checks
        is_normal_baseline = manifest.fault_type in ("NORMAL", "NONE")
        baseline_windows = [r for r in label_rows if r.get("phase") in ("BASELINE", "PRE_FAULT")]
        fault_windows = [r for r in label_rows if r.get("phase") == "FAULT_ACTIVE"]
        post_windows = [r for r in label_rows if r.get("phase") == "POST_FAULT"]

        if len(baseline_windows) < cls.MIN_WINDOWS_PER_PHASE and not is_normal_baseline:
            reasons.append(f"Insufficient baseline windows: {len(baseline_windows)} < {cls.MIN_WINDOWS_PER_PHASE}")
        if len(fault_windows) < cls.MIN_WINDOWS_PER_PHASE and not is_normal_baseline:
            reasons.append(f"Insufficient fault active windows: {len(fault_windows)} < {cls.MIN_WINDOWS_PER_PHASE}")
        if len(post_windows) < cls.MIN_WINDOWS_PER_PHASE and not is_normal_baseline:
            reasons.append(f"Insufficient post-fault windows: {len(post_windows)} < {cls.MIN_WINDOWS_PER_PHASE}")

        # 3. Detect Observable Telemetry Impact
        impact_observed = False
        if is_normal_baseline:
            # In a normal baseline observational episode, 0 impact is the desired healthy state
            impact_observed = True
        else:
            # Check availability drop on target or gateway
            target_fault_rows = [
                r for r in feature_rows
                if r.get("service_name") == manifest.target_service
            ]
            for r in target_fault_rows:
                avail = r.get("availability")
                if avail == 0.0 or r.get("service_up") == 0.0:
                    impact_observed = True
                    break

            # Check HTTP 5xx rate on any service (especially gateway or target)
            for r in feature_rows:
                err_rate = r.get("http_5xx_rate")
                if isinstance(err_rate, (int, float)) and err_rate > 0.0:
                    impact_observed = True
                    break
                if r.get("gateway_downstream_503_rate", 0.0) > 0.0 or r.get("http_error_rate", 0.0) > 0.0:
                    impact_observed = True
                    break

            # Check CPU or Traffic stress impact
            for r in target_fault_rows:
                cpu = r.get("cpu_utilization") or r.get("cpu_seconds_rate")
                if isinstance(cpu, (int, float)) and cpu > 0.2:
                    impact_observed = True
                    break
                req_rate = r.get("request_rate") or r.get("http_request_rate")
                if isinstance(req_rate, (int, float)) and req_rate > 2.0:
                    impact_observed = True
                    break

            # Check container error logs
            total_log_errors = sum(r.get("log_error_count", 0) for r in feature_rows)
            if total_log_errors > 0:
                impact_observed = True

            if not impact_observed:
                reasons.append("No measurable telemetry impact observed during active fault period")

        # 4. Telemetry missingness check: Only count when feature was applicable but unavailable
        missing_count = sum(
            1 for r in feature_rows
            if r.get("feature_applicable") == 1 and r.get("feature_available") == 0
        )
        if missing_count > 0:
            reasons.append(f"Contains {missing_count} applicable but unavailable telemetry cells")

        # 5. Final quality determination
        if not manifest.injection_succeeded:
            return "REJECTED", reasons or ["Injection mechanism failed"], impact_observed

        if reasons:
            if not impact_observed:
                return "REJECTED", reasons, impact_observed
            return "ACCEPTED_WITH_WARNINGS", reasons, impact_observed

        return "ACCEPTED", ["All preflight, telemetry, impact, and cleanup criteria met"], impact_observed
