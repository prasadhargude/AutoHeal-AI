"""Dataset Builder.

Transforms raw telemetry and experiment manifests into structured, versioned,
leakage-free ML feature tables and ground-truth labels without reinjecting faults.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict
from fault_injector.core.ground_truth import ExperimentManifest
from fault_injector.dataset.windowing import WindowBuilder
from fault_injector.dataset.features import FeatureExtractor
from fault_injector.dataset.leakage_guard import LeakageGuard
from fault_injector.dataset.validator import QualityValidator
from fault_injector.dataset.exporter import DatasetExporter


class DatasetBuilder:
    """Processes raw observations and manifests into finalized datasets."""

    def __init__(
        self,
        raw_dir: Path | str = "datasets/raw",
        manifest_dir: Path | str = "datasets/manifests",
        processed_dir: Path | str = "datasets/processed",
        reports_dir: Path | str = "datasets/reports",
    ) -> None:
        self.raw_dir = Path(raw_dir)
        self.manifest_dir = Path(manifest_dir)
        self.exporter = DatasetExporter(processed_dir, reports_dir)

    def build_for_experiment(self, experiment_id: str) -> Dict[str, Any]:
        """Builds processed dataset artifacts from previously recorded raw telemetry."""
        manifest_file = self.manifest_dir / f"{experiment_id}_manifest.json"
        if not manifest_file.exists():
            raise FileNotFoundError(f"Manifest not found for experiment: {experiment_id}")

        with manifest_file.open("r", encoding="utf-8") as f:
            manifest_dict = json.load(f)
        manifest = ExperimentManifest(**manifest_dict)

        # Load raw telemetry
        prom_file = self.raw_dir / f"{experiment_id}_prometheus.json"
        tempo_file = self.raw_dir / f"{experiment_id}_tempo.json"
        logs_file = self.raw_dir / f"{experiment_id}_logs.json"

        raw_prom = json.loads(prom_file.read_text(encoding="utf-8")) if prom_file.exists() else {}
        raw_tempo = json.loads(tempo_file.read_text(encoding="utf-8")) if tempo_file.exists() else {}
        raw_logs = json.loads(logs_file.read_text(encoding="utf-8")) if logs_file.exists() else {}

        # 1. Generate aligned temporal windows
        # Fallback to created_at if baseline_started_at is missing
        start_iso = manifest.baseline_started_at_utc or manifest.created_at_utc
        end_iso = manifest.completed_at_utc or manifest.created_at_utc
        f_start_iso = manifest.fault_started_at_utc or start_iso
        f_end_iso = manifest.fault_ended_at_utc or end_iso

        windows = WindowBuilder.generate_windows(
            experiment_id=experiment_id,
            start_utc_iso=start_iso,
            end_utc_iso=end_iso,
            fault_start_utc_iso=f_start_iso,
            fault_end_utc_iso=f_end_iso,
            target_service=manifest.target_service,
        )

        # 2. Extract feature rows and label rows
        feature_rows = []
        label_rows = []
        for w in windows:
            feat = FeatureExtractor.extract_features(w, raw_prom, raw_tempo, raw_logs)
            raw_avail = feat.get("availability")
            avail_val = float(raw_avail) if isinstance(raw_avail, (int, float)) or (isinstance(raw_avail, str) and raw_avail not in ("", "None")) else None
            lbl = LeakageGuard.create_label_record(w, manifest, service_available=avail_val)
            feature_rows.append(feat)
            label_rows.append(lbl)

        # 3. Quality evaluation
        quality_status, quality_reasons, impact_observed = QualityValidator.evaluate_quality(
            manifest, feature_rows, label_rows
        )
        manifest.quality_status = quality_status
        manifest.quality_reasons = quality_reasons
        manifest.impact_observed = impact_observed

        # Save updated manifest
        with manifest_file.open("w", encoding="utf-8") as f:
            f.write(manifest.model_dump_json(indent=2))

        # 4. Export sanitized features, independent labels, and quality report
        report = self.exporter.export(manifest, feature_rows, label_rows)
        return report
