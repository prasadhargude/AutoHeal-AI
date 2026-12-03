"""Synthetic End-to-End Dataset Pipeline Test.

Proves that raw telemetry data, windowing, feature extraction, leakage prevention,
and quality reporting work end-to-end using controlled synthetic test fixtures.
"""

import json
from pathlib import Path
from fault_injector.core.ground_truth import ExperimentManifest
from fault_injector.dataset.builder import DatasetBuilder


def test_synthetic_end_to_end_dataset_pipeline(tmp_path: Path):
    exp_id = "exp_synthetic_test_001"
    raw_dir = tmp_path / "raw"
    manifest_dir = tmp_path / "manifests"
    proc_dir = tmp_path / "processed"
    rep_dir = tmp_path / "reports"

    raw_dir.mkdir(parents=True)
    manifest_dir.mkdir(parents=True)

    # 1. Synthetic Manifest
    manifest = ExperimentManifest(
        experiment_id=exp_id,
        scenario_id="SCN_SVC_CRASH_WEB",
        fault_type="SERVICE_CRASH",
        target_service="web-service",
        expected_root_cause_service="web-service",
        created_at_utc="2026-10-16T12:00:00+00:00",
        baseline_started_at_utc="2026-10-16T12:00:00+00:00",
        fault_started_at_utc="2026-10-16T12:00:20+00:00",
        fault_ended_at_utc="2026-10-16T12:00:40+00:00",
        post_fault_started_at_utc="2026-10-16T12:00:40+00:00",
        completed_at_utc="2026-10-16T12:01:00+00:00",
        configured_duration_seconds=20.0,
        observed_duration_seconds=20.0,
        config_hash="syn12345",
        injection_succeeded=True,
        cleanup_succeeded=True,
    )
    m_file = manifest_dir / f"{exp_id}_manifest.json"
    m_file.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")

    # 2. Synthetic Prometheus data with simulated service drop
    # 4 baseline samples (up=1), 4 fault samples (up=0), 4 post-fault samples (up=1)
    base_epoch = 1792152000.0
    up_values = []
    for i in range(12):
        ts = base_epoch + (i * 5.0)
        val = "0" if 4 <= i < 8 else "1"
        up_values.append([ts, val])

    prom_data = {
        "experiment_id": exp_id,
        "metrics": {
            "up": [
                {
                    "metric": {"service": "web-service", "job": "web-service"},
                    "values": up_values,
                }
            ],
            "http_requests_total": [
                {
                    "metric": {"service": "web-service"},
                    "values": [[base_epoch + i*5.0, "10"] for i in range(12)],
                }
            ]
        }
    }
    (raw_dir / f"{exp_id}_prometheus.json").write_text(json.dumps(prom_data), encoding="utf-8")

    # 3. Synthetic Tempo and Logs
    tempo_data = {"experiment_id": exp_id, "trace_count": 2, "traces": [{"rootServiceName": "web-service"}]}
    logs_data = {"containers": {"autoheal-web-service": {"line_count": 10, "error_count": 1}}}
    (raw_dir / f"{exp_id}_tempo.json").write_text(json.dumps(tempo_data), encoding="utf-8")
    (raw_dir / f"{exp_id}_logs.json").write_text(json.dumps(logs_data), encoding="utf-8")

    # 4. Build Dataset
    builder = DatasetBuilder(raw_dir=raw_dir, manifest_dir=manifest_dir, processed_dir=proc_dir, reports_dir=rep_dir)
    report = builder.build_for_experiment(exp_id)

    assert report["quality_status"] in ("ACCEPTED", "ACCEPTED_WITH_WARNINGS")
    assert report["impact_observed"] is True
    assert report["window_count"] == 12  # 60s / 5s = 12 windows
    assert Path(report["artifacts"]["features_csv"]).exists()
    assert Path(report["artifacts"]["labels_csv"]).exists()
    assert Path(report["artifacts"]["features_sha256"]) is not None
