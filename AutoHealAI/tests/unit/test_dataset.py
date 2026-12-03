"""Unit tests for temporal windowing, feature leakage guard, and dataset validation."""

import datetime
from pathlib import Path
import pytest
from fault_injector.dataset.windowing import WindowBuilder
from fault_injector.dataset.leakage_guard import LeakageGuard, DataLeakageError
from fault_injector.dataset.validator import QualityValidator
from fault_injector.dataset.exporter import DatasetExporter
from fault_injector.core.ground_truth import ExperimentManifest


def test_window_builder_discretization():
    now = datetime.datetime.now(datetime.timezone.utc)
    start_iso = (now - datetime.timedelta(seconds=60)).isoformat()
    end_iso = now.isoformat()
    f_start_iso = (now - datetime.timedelta(seconds=40)).isoformat()
    f_end_iso = (now - datetime.timedelta(seconds=20)).isoformat()

    windows = WindowBuilder.generate_windows(
        experiment_id="exp_test_win",
        start_utc_iso=start_iso,
        end_utc_iso=end_iso,
        fault_start_utc_iso=f_start_iso,
        fault_end_utc_iso=f_end_iso,
        window_seconds=5.0,
    )

    assert len(windows) > 0
    phases = set(w.phase for w in windows)
    assert "BASELINE" in phases
    assert "FAULT_ACTIVE" in phases
    assert "POST_FAULT" in phases


def test_leakage_guard_rejects_labels_in_features():
    # Valid feature dictionary
    valid_features = {
        "experiment_id": "exp_01",
        "window_index": 0,
        "service_name": "web-service",
        "service_up": 1.0,
        "http_request_rate": 5.2,
    }
    LeakageGuard.validate_features(valid_features)

    # Leaked ground-truth label
    leaked_features = {
        "experiment_id": "exp_01",
        "window_index": 0,
        "service_name": "web-service",
        "fault_type": "SERVICE_CRASH",
    }
    with pytest.raises(DataLeakageError) as exc_info:
        LeakageGuard.validate_features(leaked_features)
    assert "fault_type" in str(exc_info.value)


def test_quality_validator_acceptance():
    manifest = ExperimentManifest(
        experiment_id="exp_val_01",
        scenario_id="SCN_SVC_CRASH_WEB",
        fault_type="SERVICE_CRASH",
        target_service="web-service",
        expected_root_cause_service="web-service",
        created_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        configured_duration_seconds=20.0,
        config_hash="abc",
        injection_succeeded=True,
        cleanup_succeeded=True,
    )

    # 4 baseline, 4 fault active, 4 post fault
    label_rows = (
        [{"phase": "BASELINE"}] * 4 +
        [{"phase": "FAULT_ACTIVE"}] * 4 +
        [{"phase": "POST_FAULT"}] * 4
    )
    feature_rows = [
        {"service_name": "web-service", "service_up": 0.0, "telemetry_missing": 0}
    ] * 12

    status, reasons, impact = QualityValidator.evaluate_quality(manifest, feature_rows, label_rows)
    assert status == "ACCEPTED"
    assert impact is True


def test_quality_validator_cleanup_failure():
    manifest = ExperimentManifest(
        experiment_id="exp_val_02",
        scenario_id="SCN_SVC_CRASH_WEB",
        fault_type="SERVICE_CRASH",
        target_service="web-service",
        expected_root_cause_service="web-service",
        created_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        configured_duration_seconds=20.0,
        config_hash="abc",
        injection_succeeded=True,
        cleanup_succeeded=False,  # Cleanup failed!
    )
    label_rows = [{"phase": "BASELINE"}] * 4
    feature_rows = [{"service_name": "web-service", "service_up": 0.0}] * 4

    status, reasons, impact = QualityValidator.evaluate_quality(manifest, feature_rows, label_rows)
    assert status == "CLEANUP_REQUIRED"


def test_dataset_exporter(tmp_path: Path):
    manifest = ExperimentManifest(
        experiment_id="exp_exp_01",
        scenario_id="SCN_TEST",
        fault_type="SERVICE_CRASH",
        target_service="web-service",
        expected_root_cause_service="web-service",
        created_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        configured_duration_seconds=20.0,
        config_hash="abc",
        injection_succeeded=True,
        cleanup_succeeded=True,
        quality_status="ACCEPTED",
    )
    features = [
        {"experiment_id": "exp_exp_01", "window_index": 0, "service_name": "web-service", "service_up": 1.0}
    ]
    labels = [
        {"experiment_id": "exp_exp_01", "window_index": 0, "service_name": "web-service", "phase": "BASELINE", "is_anomaly": 0}
    ]

    exporter = DatasetExporter(processed_dir=tmp_path / "proc", reports_dir=tmp_path / "rep")
    report = exporter.export(manifest, features, labels)

    assert report["quality_status"] == "ACCEPTED"
    assert Path(report["artifacts"]["features_csv"]).exists()
    assert Path(report["artifacts"]["labels_csv"]).exists()
    assert report["artifacts"]["features_sha256"] is not None


def test_feature_extractor_counter_delta_and_resets():
    from fault_injector.dataset.features import FeatureExtractor

    # 1. Normal monotonic counter increase
    series_monotonic = [{
        "values": [[100.0, "10"], [105.0, "18"], [110.0, "25"]]
    }]
    delta = FeatureExtractor._get_counter_delta(series_monotonic, 100.0, 105.0)
    assert delta == 8.0  # 18 - 10

    # 2. Counter reset (process restart: 25 -> 4)
    series_reset = [{
        "values": [[105.0, "25"], [110.0, "4"]]
    }]
    delta_reset = FeatureExtractor._get_counter_delta(series_reset, 105.0, 110.0)
    assert delta_reset == 4.0  # Reset to 0 and reached 4


def test_leakage_guard_candidate_root_cause_and_recovery():
    from fault_injector.dataset.windowing import TemporalWindow

    manifest = ExperimentManifest(
        experiment_id="exp_rc_01",
        scenario_id="SCN_SVC_CRASH_WEB",
        fault_type="SERVICE_CRASH",
        target_service="web-service",
        expected_root_cause_service="web-service",
        created_at_utc="2026-10-16T10:00:00+00:00",
        configured_duration_seconds=20.0,
        config_hash="abc",
    )

    w_fault_target = TemporalWindow("exp_rc_01", 2, 1010.0, 1015.0, "web-service", "FAULT_ACTIVE")
    w_fault_other = TemporalWindow("exp_rc_01", 2, 1010.0, 1015.0, "api-gateway", "FAULT_ACTIVE")

    lbl_target = LeakageGuard.create_label_record(w_fault_target, manifest)
    lbl_other = LeakageGuard.create_label_record(w_fault_other, manifest)

    # Candidate ranking check: target candidate is 1, other candidate is 0
    assert lbl_target["is_anomaly"] == 1
    assert lbl_target["is_root_cause"] == 1
    assert lbl_target["root_cause_service"] == "web-service"

    assert lbl_other["is_anomaly"] == 1
    assert lbl_other["is_root_cause"] == 0
    assert lbl_other["root_cause_service"] == "web-service"

    # Post-fault lingering outage check: if service still down (avail=0.0), remains anomalous
    w_post_down = TemporalWindow("exp_rc_01", 6, 1030.0, 1035.0, "web-service", "POST_FAULT")
    lbl_post_down = LeakageGuard.create_label_record(w_post_down, manifest, service_available=0.0)
    assert lbl_post_down["is_anomaly"] == 1
    assert lbl_post_down["is_root_cause"] == 1

    # Post-fault recovered check: when service is up (avail=1.0), returns to normal
    lbl_post_recovered = LeakageGuard.create_label_record(w_post_down, manifest, service_available=1.0)
    assert lbl_post_recovered["is_anomaly"] == 0
    assert lbl_post_recovered["is_root_cause"] == 0
    assert lbl_post_recovered["root_cause_service"] == "NONE"


def test_cpu_semantics_unclipped_cores_resets_and_missing_samples():
    from fault_injector.dataset.features import FeatureExtractor
    from fault_injector.dataset.windowing import TemporalWindow

    w_ai = TemporalWindow("exp_cpu_01", 1, 100.0, 105.0, "ai-service", "FAULT_ACTIVE")
    w_web = TemporalWindow("exp_cpu_01", 1, 100.0, 105.0, "web-service", "FAULT_ACTIVE")

    # 1. Unclipped multi-core test: delta is 8.0s over 5.0s window -> 1.6 cores (must NOT be clipped to 1.0)
    prom_multicore = {
        "metrics": {
            "up": [{"metric": {"job": "ai-service"}, "values": [[102.5, "1"]]}],
            "process_cpu_seconds_total": [{
                "metric": {"job": "ai-service"},
                "values": [[100.0, "10.0"], [105.0, "18.0"]],
            }],
        }
    }
    feats_multicore = FeatureExtractor.extract_features(w_ai, prom_multicore, {}, {})
    assert feats_multicore["cpu_utilization"] == 1.6
    assert feats_multicore["cpu_utilization"] > 1.0  # Explicitly unclipped

    # 2. CPU Counter reset test: counter resets from 25.0 to 4.5 -> rate = 4.5 / 5.0 = 0.9 cores
    prom_reset = {
        "metrics": {
            "up": [{"metric": {"job": "ai-service"}, "values": [[102.5, "1"]]}],
            "process_cpu_seconds_total": [{
                "metric": {"job": "ai-service"},
                "values": [[100.0, "25.0"], [105.0, "4.5"]],
            }],
        }
    }
    feats_reset = FeatureExtractor.extract_features(w_ai, prom_reset, {}, {})
    assert feats_reset["cpu_utilization"] == 0.9

    # 3. Missing sample handling: up=1 but cpu series missing -> "" (not silently replaced with 0.0)
    prom_missing_ai = {
        "metrics": {
            "up": [{"metric": {"job": "ai-service"}, "values": [[102.5, "1"]]}],
        }
    }
    feats_missing_ai = FeatureExtractor.extract_features(w_ai, prom_missing_ai, {}, {})
    assert feats_missing_ai["cpu_utilization"] == ""

    # 4. Java web-service missing sample handling: up=1 but process_cpu_usage missing -> ""
    prom_missing_web = {
        "metrics": {
            "up": [{"metric": {"job": "web-service"}, "values": [[102.5, "1"]]}],
        }
    }
    feats_missing_web = FeatureExtractor.extract_features(w_web, prom_missing_web, {}, {})
    assert feats_missing_web["cpu_utilization"] == ""

    # 5. Java web-service valid CPU sample scaled by effective container capacity (12 cores)
    prom_valid_web = {
        "metrics": {
            "up": [{"metric": {"job": "web-service"}, "values": [[102.5, "1"]]}],
            "process_cpu_usage": [{"metric": {"job": "web-service"}, "values": [[102.5, "0.05"]]}],
        }
    }
    feats_valid_web = FeatureExtractor.extract_features(w_web, prom_valid_web, {}, {})
    # 0.05 fraction across 12 cores = 0.60 equivalent CPU cores
    assert feats_valid_web["cpu_utilization"] == 0.6

    # 6. Java uninitialized / negative CPU load (-1.0) -> evaluates to ""
    prom_neg_web = {
        "metrics": {
            "up": [{"metric": {"job": "web-service"}, "values": [[102.5, "1"]]}],
            "process_cpu_usage": [{"metric": {"job": "web-service"}, "values": [[102.5, "-1.0"]]}],
        }
    }
    feats_neg_web = FeatureExtractor.extract_features(w_web, prom_neg_web, {}, {})
    assert feats_neg_web["cpu_utilization"] == ""

    # 7. Cross-runtime unit consistency:
    # A Node.js service using 0.60 cores (3.0s over 5s) matches Java's 0.05 load on 12 cores (0.60 cores)
    prom_node_consistent = {
        "metrics": {
            "up": [{"metric": {"job": "ai-service"}, "values": [[102.5, "1"]]}],
            "process_cpu_seconds_total": [{
                "metric": {"job": "ai-service"},
                "values": [[100.0, "10.0"], [105.0, "13.0"]],
            }],
        }
    }
    feats_node = FeatureExtractor.extract_features(w_ai, prom_node_consistent, {}, {})
    assert feats_node["cpu_utilization"] == 0.6
    assert feats_node["cpu_utilization"] == feats_valid_web["cpu_utilization"]


