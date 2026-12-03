"""Unit tests for AutoHeal AI Phase 5.1 Anomaly Detection Pipeline.

Covers:
- Feature ordering & strictness
- Missing value semantics & median imputation
- Deterministic inference reproducibility
- Invalid & empty input validation
- Model serialization & deserialization consistency
- Rule-based anomaly baseline heuristic rules
- Threshold tuning isolation
"""

import copy
from pathlib import Path
import tempfile
import numpy as np
import pytest

from ai_service.anomaly.pipeline import (
    FEATURE_COLUMNS,
    AnomalyPredictionResult,
    IsolationForestAnomalyDetector,
)
from ai_service.anomaly.rules import RuleBasedAnomalyDetector


@pytest.fixture
def nominal_window() -> dict:
    """Fixture providing a standard nominal telemetry window."""
    return {
        "gw_availability": 1.0,
        "gw_request_rate": 5.2,
        "gw_http_5xx_rate": 0.0,
        "gw_cpu_utilization": 0.065,
        "gw_process_memory_rss_bytes": 95000000.0,
        "gw_trace_span_count": 10.0,
        "gw_error_log_count": 0.0,
        "web_availability": 1.0,
        "web_request_rate": 3.8,
        "web_http_5xx_rate": 0.0,
        "web_cpu_utilization": 0.025,
        "web_process_memory_rss_bytes": 140000000.0,
        "web_trace_span_count": 0.0,
        "web_error_log_count": 0.0,
        "ai_availability": 1.0,
        "ai_request_rate": 1.8,
        "ai_http_5xx_rate": 0.0,
        "ai_cpu_utilization": 0.012,
        "ai_process_memory_rss_bytes": 65000000.0,
        "ai_trace_span_count": 0.0,
        "ai_error_log_count": 0.0,
        "pg_trace_span_count": 0.0,
        "pg_error_log_count": 0.0,
    }


@pytest.fixture
def synthetic_healthy_train_data(nominal_window) -> list:
    """Generate 50 synthetic healthy windows with small random perturbations."""
    np.random.seed(42)
    data = []
    for _ in range(50):
        w = copy.deepcopy(nominal_window)
        w["gw_request_rate"] += float(np.random.normal(0, 0.2))
        w["gw_cpu_utilization"] += float(np.random.normal(0, 0.005))
        w["web_cpu_utilization"] += float(np.random.normal(0, 0.003))
        w["ai_cpu_utilization"] += float(np.random.normal(0, 0.002))
        data.append(w)
    return data


@pytest.fixture
def fitted_detector(synthetic_healthy_train_data) -> IsolationForestAnomalyDetector:
    """Fixture providing a fitted detector calibrated with a synthetic validation set."""
    detector = IsolationForestAnomalyDetector(
        n_estimators=50,
        random_state=42,
        feature_columns=FEATURE_COLUMNS,
    )
    detector.fit(synthetic_healthy_train_data)
    # Synthetic validation set (30 healthy, 10 anomalous)
    val_data = copy.deepcopy(synthetic_healthy_train_data[:30])
    for i in range(10):
        crash_w = copy.deepcopy(synthetic_healthy_train_data[i])
        crash_w["web_availability"] = 0.0
        crash_w["gw_http_5xx_rate"] = 2.5
        crash_w["web_error_log_count"] = 5.0
        val_data.append(crash_w)
    val_labels = [0] * 30 + [1] * 10
    detector.tune_threshold(val_data, val_labels, method="max_f1")
    return detector


# -----------------------------------------------------------------------------
# 1. Feature Ordering & Schema Tests
# -----------------------------------------------------------------------------

def test_feature_ordering_and_strictness(fitted_detector, nominal_window):
    """Test detector enforces exact feature schema and validates column presence."""
    # Strict mode raises ValueError if required feature is missing
    incomplete = copy.deepcopy(nominal_window)
    del incomplete["gw_availability"]
    with pytest.raises(ValueError, match="Missing required feature column: 'gw_availability'"):
        fitted_detector.score(incomplete, strict_features=True)

    # Dictionary keys in reversed order are properly extracted in canonical order
    reversed_dict = {k: nominal_window[k] for k in reversed(list(nominal_window.keys()))}
    score_normal = fitted_detector.score(nominal_window)
    score_reversed = fitted_detector.score(reversed_dict)
    assert np.isclose(score_normal[0], score_reversed[0], atol=1e-9)

    # Matrix input with incorrect column count is rejected
    wrong_cols_matrix = np.ones((1, len(FEATURE_COLUMNS) - 1))
    with pytest.raises(ValueError, match="Expected 23 features"):
        fitted_detector.score(wrong_cols_matrix)


# -----------------------------------------------------------------------------
# 2. Missing Value & Imputation Tests
# -----------------------------------------------------------------------------

def test_missing_value_semantics(nominal_window, synthetic_healthy_train_data):
    """Test that missing values are handled via trained median imputer without artificial zero-filling."""
    detector = IsolationForestAnomalyDetector(n_estimators=30, random_state=42)
    # In training, ai_cpu_utilization has a nominal positive value around 0.012
    detector.fit(synthetic_healthy_train_data)

    window_with_missing = copy.deepcopy(nominal_window)
    window_with_missing["ai_cpu_utilization"] = None  # Telemetry scrape gap
    window_with_empty_str = copy.deepcopy(nominal_window)
    window_with_empty_str["ai_cpu_utilization"] = ""  # Empty string in CSV

    # Neither should crash
    score_missing = detector.score(window_with_missing)
    score_empty = detector.score(window_with_empty_str)
    assert np.isfinite(score_missing[0])
    assert np.isclose(score_missing[0], score_empty[0], atol=1e-9)

    # Verify median imputer transformed value is strictly positive (not 0.0)
    ai_cpu_idx = FEATURE_COLUMNS.index("ai_cpu_utilization")
    assert detector.imputer.statistics_[ai_cpu_idx] > 0.005


# -----------------------------------------------------------------------------
# 3. Determinism Tests
# -----------------------------------------------------------------------------

def test_deterministic_predictions(fitted_detector, nominal_window):
    """Verify inference produces bit-identical scores across repeated calls."""
    res1 = fitted_detector.predict_window(nominal_window)
    res2 = fitted_detector.predict_window(nominal_window)

    assert res1.is_anomaly == res2.is_anomaly
    assert res1.anomaly_score == res2.anomaly_score
    assert res1.threshold == res2.threshold
    assert res1.features_used == res2.features_used


# -----------------------------------------------------------------------------
# 4. Invalid Input Tests
# -----------------------------------------------------------------------------

def test_invalid_input_handling(fitted_detector, nominal_window):
    """Test graceful handling and clear exceptions on invalid or malformed inputs."""
    # Uncastable string
    bad_val = copy.deepcopy(nominal_window)
    bad_val["gw_availability"] = "NOT_A_NUMBER"
    with pytest.raises(ValueError, match="Cannot cast feature"):
        fitted_detector.score(bad_val)

    # Empty dictionary
    with pytest.raises(ValueError, match="Missing required feature column"):
        fitted_detector.score({})

    # Unfitted detector raises RuntimeError
    unfitted = IsolationForestAnomalyDetector()
    with pytest.raises(RuntimeError, match="Detector has not been fitted"):
        unfitted.score(nominal_window)

    # Fitted but untuned detector raises RuntimeError on predict
    detector_untuned = IsolationForestAnomalyDetector()
    detector_untuned.fit([nominal_window])
    with pytest.raises(RuntimeError, match="threshold has not been set"):
        detector_untuned.predict(nominal_window)


# -----------------------------------------------------------------------------
# 5. Serialization & Deserialization Consistency Tests
# -----------------------------------------------------------------------------

def test_model_serialization_consistency(fitted_detector, nominal_window):
    """Test model serialization to disk and exact deserialization consistency."""
    with tempfile.TemporaryDirectory() as tmpdir:
        model_path = Path(tmpdir) / "test_model.joblib"
        fitted_detector.save(model_path)
        assert model_path.exists()

        reloaded = IsolationForestAnomalyDetector.load(model_path)
        assert reloaded.is_fitted
        assert reloaded.threshold == fitted_detector.threshold
        assert reloaded.feature_columns == fitted_detector.feature_columns

        # Verify predictions match exactly
        orig_res = fitted_detector.predict_window(nominal_window)
        reloaded_res = reloaded.predict_window(nominal_window)

        assert orig_res.is_anomaly == reloaded_res.is_anomaly
        assert np.isclose(orig_res.anomaly_score, reloaded_res.anomaly_score, atol=1e-12)


# -----------------------------------------------------------------------------
# 6. Rule-Based Detector Baseline Tests
# -----------------------------------------------------------------------------

def test_rule_based_detector_baseline(nominal_window):
    """Verify rule-based detector heuristic boundary logic."""
    detector = RuleBasedAnomalyDetector()

    # Nominal window must not trigger any rules
    nom_eval = detector.evaluate_window(nominal_window)
    assert nom_eval["is_anomaly"] == 0
    assert len(nom_eval["triggered_rules"]) == 0

    # 1. Service Down
    down_w = copy.deepcopy(nominal_window)
    down_w["web_availability"] = 0.0
    down_eval = detector.evaluate_window(down_w)
    assert down_eval["is_anomaly"] == 1
    assert RuleBasedAnomalyDetector.RULE_SERVICE_DOWN in down_eval["triggered_rules"]

    # 2. HTTP 5xx Elevated
    err5xx_w = copy.deepcopy(nominal_window)
    err5xx_w["gw_http_5xx_rate"] = 0.2
    err5xx_eval = detector.evaluate_window(err5xx_w)
    assert err5xx_eval["is_anomaly"] == 1
    assert RuleBasedAnomalyDetector.RULE_HTTP_5XX_ELEVATED in err5xx_eval["triggered_rules"]

    # 3. PostgreSQL Error Logs
    pg_w = copy.deepcopy(nominal_window)
    pg_w["pg_error_log_count"] = 3.0
    pg_eval = detector.evaluate_window(pg_w)
    assert pg_eval["is_anomaly"] == 1
    assert RuleBasedAnomalyDetector.RULE_ERROR_LOGS in pg_eval["triggered_rules"]

    # 4. Traffic Spike
    spike_w = copy.deepcopy(nominal_window)
    spike_w["gw_request_rate"] = 25.0
    spike_eval = detector.evaluate_window(spike_w)
    assert spike_eval["is_anomaly"] == 1
    assert RuleBasedAnomalyDetector.RULE_TRAFFIC_SPIKE in spike_eval["triggered_rules"]


# -----------------------------------------------------------------------------
# 7. Production Model Artifact Validation Tests
# -----------------------------------------------------------------------------

def test_saved_production_model_artifact():
    """Verify the saved production model artifact in models/anomaly_detection/v1.0.0/."""
    artifact_path = Path("models/anomaly_detection/v1.0.0/model.joblib")
    if not artifact_path.exists():
        pytest.skip("Production model artifact has not been generated yet.")

    model = IsolationForestAnomalyDetector.load(artifact_path)
    assert model.is_fitted
    assert model.threshold is not None
    assert len(model.feature_columns) == 23

    # Test single-window inference
    dummy_input = {col: 1.0 for col in model.feature_columns}
    res = model.predict_window(dummy_input)
    assert isinstance(res, AnomalyPredictionResult)
    assert isinstance(res.is_anomaly, bool)
    assert isinstance(res.anomaly_score, float)
