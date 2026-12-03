"""Unit tests for GroundTruthRecorder and journal persistence."""

import json
from pathlib import Path
from fault_injector.core.ground_truth import GroundTruthRecorder, ExperimentManifest


def test_journal_event_logging(tmp_path: Path):
    rec = GroundTruthRecorder("exp_test_123", journal_dir=tmp_path)
    rec.log_event("experiment_created", {"scenario": "TEST"})
    rec.record_fault_start()
    duration = rec.record_fault_end()

    assert rec.journal_file.exists()
    lines = rec.journal_file.read_text(encoding="utf-8").strip().split("\n")
    assert len(lines) == 3

    e1 = json.loads(lines[0])
    assert e1["event_type"] == "experiment_created"
    assert e1["experiment_id"] == "exp_test_123"

    e2 = json.loads(lines[1])
    assert e2["event_type"] == "fault_confirmed_active"

    e3 = json.loads(lines[2])
    assert e3["event_type"] == "fault_confirmed_ended"
    assert "observed_duration_seconds" in e3["payload"]


def test_manifest_serialization(tmp_path: Path):
    manifest = ExperimentManifest(
        experiment_id="exp_manifest_001",
        scenario_id="SCN_TEST",
        fault_type="SERVICE_CRASH",
        target_service="web-service",
        expected_root_cause_service="web-service",
        created_at_utc=GroundTruthRecorder.now_utc_iso(),
        configured_duration_seconds=20.0,
        config_hash="abc12345",
        status="COMPLETED",
    )
    rec = GroundTruthRecorder("exp_manifest_001", journal_dir=tmp_path)
    out_path = rec.save_manifest(manifest, manifest_dir=tmp_path)

    assert out_path.exists()
    loaded = json.loads(out_path.read_text(encoding="utf-8"))
    assert loaded["experiment_id"] == "exp_manifest_001"
    assert loaded["target_service"] == "web-service"
