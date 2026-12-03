"""Dataset Exporter and Quality Report Generator.

Serializes sanitized feature tables, independent ground-truth label tables,
and machine-readable quality reports with SHA-256 integrity checksums.
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List
from fault_injector.core.ground_truth import ExperimentManifest
from fault_injector.dataset.leakage_guard import LeakageGuard


class DatasetExporter:
    """Exports structured datasets and generates audit quality reports."""

    def __init__(
        self,
        processed_dir: Path | str = "datasets/processed",
        reports_dir: Path | str = "datasets/reports",
    ) -> None:
        self.processed_dir = Path(processed_dir)
        self.reports_dir = Path(reports_dir)
        self.processed_dir.mkdir(parents=True, exist_ok=True)
        self.reports_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _compute_file_sha256(file_path: Path) -> str:
        h = hashlib.sha256()
        with file_path.open("rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                h.update(chunk)
        return h.hexdigest()

    def export(
        self,
        manifest: ExperimentManifest,
        feature_rows: List[Dict[str, Any]],
        label_rows: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Validates leakage and exports features.csv, labels.csv, and quality_report.json."""
        exp_id = manifest.experiment_id

        # 1. Validate leakage on every single feature row
        for r in feature_rows:
            LeakageGuard.validate_features(r)

        # 2. Export features.csv
        features_path = self.processed_dir / f"{exp_id}_features.csv"
        if feature_rows:
            fieldnames = list(feature_rows[0].keys())
            with features_path.open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(feature_rows)

        # 3. Export labels.csv
        labels_path = self.processed_dir / f"{exp_id}_labels.csv"
        if label_rows:
            fieldnames = list(label_rows[0].keys())
            with labels_path.open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(label_rows)

        # 4. Generate Machine-Readable Quality Report
        feat_sha = self._compute_file_sha256(features_path) if features_path.exists() else None
        lbl_sha = self._compute_file_sha256(labels_path) if labels_path.exists() else None

        report = {
            "experiment_id": exp_id,
            "scenario_id": manifest.scenario_id,
            "fault_type": manifest.fault_type,
            "target_service": manifest.target_service,
            "expected_root_cause_service": manifest.expected_root_cause_service,
            "quality_status": manifest.quality_status,
            "quality_reasons": manifest.quality_reasons,
            "injection_succeeded": manifest.injection_succeeded,
            "impact_observed": manifest.impact_observed,
            "cleanup_succeeded": manifest.cleanup_succeeded,
            "total_feature_rows": len(feature_rows),
            "total_label_rows": len(label_rows),
            "window_count": len(set(r.get("window_index") for r in label_rows)),
            "phase_distribution": {
                "BASELINE": sum(1 for r in label_rows if r.get("phase") == "BASELINE"),
                "PRE_FAULT": sum(1 for r in label_rows if r.get("phase") == "PRE_FAULT"),
                "FAULT_ACTIVE": sum(1 for r in label_rows if r.get("phase") == "FAULT_ACTIVE"),
                "POST_FAULT": sum(1 for r in label_rows if r.get("phase") == "POST_FAULT"),
            },
            "artifacts": {
                "features_csv": str(features_path),
                "features_sha256": feat_sha,
                "labels_csv": str(labels_path),
                "labels_sha256": lbl_sha,
            },
        }

        report_path = self.reports_dir / f"{exp_id}_quality_report.json"
        with report_path.open("w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)

        return report
