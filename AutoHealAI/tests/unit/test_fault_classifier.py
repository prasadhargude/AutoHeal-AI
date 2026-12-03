"""Unit tests for AutoHeal AI Phase 5.2 Multiclass Fault Classification Pipeline.

Covers:
- Schema and class label validation
- Feature ordering & strictness
- Missing value semantics & median imputation
- Deterministic inference reproducibility
- Invalid & empty input validation
- Model serialization & deserialization consistency
- Episode aggregation logic
- Production model artifact verification
"""

import copy
from pathlib import Path
import tempfile
import numpy as np
import pytest

from ai_service.fault_classification.pipeline import (
    CLASS_LABELS,
    FEATURE_COLUMNS,
    EpisodeClassificationResult,
    FaultClassificationResult,
    FaultClassifier,
)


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
def synthetic_multiclass_train_data(nominal_window) -> tuple:
    """Generate synthetic training samples for NORMAL, SERVICE_CRASH, and DATABASE_UNAVAILABLE."""
    np.random.seed(42)
    X_list = []
    y_list = []

    # 1. Normal windows
    for _ in range(30):
        w = copy.deepcopy(nominal_window)
        w["gw_request_rate"] += float(np.random.normal(0, 0.2))
        X_list.append(w)
        y_list.append("NORMAL")

    # 2. Service crash windows
    for _ in range(20):
        w = copy.deepcopy(nominal_window)
        w["web_availability"] = 0.0
        w["gw_http_5xx_rate"] = 2.5
        w["web_error_log_count"] = 8.0
        X_list.append(w)
        y_list.append("SERVICE_CRASH")

    # 3. Database outage windows
    for _ in range(15):
        w = copy.deepcopy(nominal_window)
        w["pg_error_log_count"] = 12.0
        w["gw_http_5xx_rate"] = 1.8
        X_list.append(w)
        y_list.append("DATABASE_UNAVAILABLE")

    return X_list, y_list


@pytest.fixture
def fitted_classifier(synthetic_multiclass_train_data) -> FaultClassifier:
    """Fixture providing a fitted FaultClassifier."""
    X_train, y_train = synthetic_multiclass_train_data
    clf = FaultClassifier(n_estimators=30, max_depth=6, random_state=42)
    clf.fit(X_train, y_train)
    return clf


# -----------------------------------------------------------------------------
# 1. Schema & Class Validation Tests
# -----------------------------------------------------------------------------

def test_schema_and_class_validation(fitted_classifier, nominal_window):
    """Verify class labels, feature count, and strict feature presence checks."""
    assert sorted(CLASS_LABELS) == ["DATABASE_UNAVAILABLE", "NORMAL", "SERVICE_CRASH"]
    assert len(FEATURE_COLUMNS) == 23
    assert sorted(fitted_classifier.classes_) == sorted(CLASS_LABELS)

    # Missing column in strict mode raises ValueError
    bad_window = copy.deepcopy(nominal_window)
    del bad_window["gw_http_5xx_rate"]
    with pytest.raises(ValueError, match="Missing required feature column: 'gw_http_5xx_rate'"):
        fitted_classifier.predict(bad_window, strict_features=True)

    # Matrix with wrong feature dimension
    wrong_matrix = np.ones((2, 20))
    with pytest.raises(ValueError, match="Expected 23 features"):
        fitted_classifier.predict(wrong_matrix)


# -----------------------------------------------------------------------------
# 2. Missing Value & Imputation Tests
# -----------------------------------------------------------------------------

def test_missing_values_imputation(fitted_classifier, nominal_window):
    """Test that None, empty string, and np.nan are median-imputed without crashing."""
    w_none = copy.deepcopy(nominal_window)
    w_none["ai_cpu_utilization"] = None

    w_empty = copy.deepcopy(nominal_window)
    w_empty["ai_cpu_utilization"] = ""

    w_nan = copy.deepcopy(nominal_window)
    w_nan["ai_cpu_utilization"] = np.nan

    res_none = fitted_classifier.predict_window(w_none)
    res_empty = fitted_classifier.predict_window(w_empty)
    res_nan = fitted_classifier.predict_window(w_nan)

    assert res_none.predicted_fault == "NORMAL"
    assert res_empty.predicted_fault == "NORMAL"
    assert res_nan.predicted_fault == "NORMAL"
    assert np.isclose(res_none.confidence, res_empty.confidence, atol=1e-6)
    assert np.isclose(res_none.confidence, res_nan.confidence, atol=1e-6)


# -----------------------------------------------------------------------------
# 3. Feature Ordering Consistency Tests
# -----------------------------------------------------------------------------

def test_feature_ordering_consistency(fitted_classifier, nominal_window):
    """Test dictionary key reordering does not affect inference."""
    reversed_dict = {k: nominal_window[k] for k in reversed(list(nominal_window.keys()))}

    res_canonical = fitted_classifier.predict_window(nominal_window)
    res_reversed = fitted_classifier.predict_window(reversed_dict)

    assert res_canonical.predicted_fault == res_reversed.predicted_fault
    for c in CLASS_LABELS:
        assert np.isclose(
            res_canonical.probabilities[c],
            res_reversed.probabilities[c],
            atol=1e-9,
        )


# -----------------------------------------------------------------------------
# 4. Determinism Tests
# -----------------------------------------------------------------------------

def test_deterministic_predictions(fitted_classifier, nominal_window):
    """Verify inference is bit-deterministic across repeated executions."""
    res1 = fitted_classifier.predict_window(nominal_window)
    res2 = fitted_classifier.predict_window(nominal_window)

    assert res1.predicted_fault == res2.predicted_fault
    assert res1.confidence == res2.confidence
    assert res1.probabilities == res2.probabilities


# -----------------------------------------------------------------------------
# 5. Invalid Input Tests
# -----------------------------------------------------------------------------

def test_invalid_input_handling(fitted_classifier, nominal_window):
    """Test clear error raising on malformed inputs."""
    # Uncastable string
    bad_val = copy.deepcopy(nominal_window)
    bad_val["gw_availability"] = "UNRECOGNIZED"
    with pytest.raises(ValueError, match="Cannot cast feature"):
        fitted_classifier.predict(bad_val)

    # Empty dictionary
    with pytest.raises(ValueError, match="Missing required feature column"):
        fitted_classifier.predict({})

    # Unfitted classifier
    unfitted = FaultClassifier()
    with pytest.raises(RuntimeError, match="Classifier has not been fitted"):
        unfitted.predict(nominal_window)


# -----------------------------------------------------------------------------
# 6. Serialization Consistency Tests
# -----------------------------------------------------------------------------

def test_serialization_and_deserialization(fitted_classifier, nominal_window):
    """Test saving and loading classifier preserves identical predictions."""
    with tempfile.TemporaryDirectory() as tmpdir:
        dest = Path(tmpdir) / "model.joblib"
        fitted_classifier.save(dest)
        assert dest.exists()

        reloaded = FaultClassifier.load(dest)
        assert reloaded.is_fitted
        assert reloaded.classes_ == fitted_classifier.classes_

        orig_res = fitted_classifier.predict_window(nominal_window)
        reloaded_res = reloaded.predict_window(nominal_window)

        assert orig_res.predicted_fault == reloaded_res.predicted_fault
        assert np.isclose(orig_res.confidence, reloaded_res.confidence, atol=1e-12)


# -----------------------------------------------------------------------------
# 7. Episode Aggregation Logic Tests
# -----------------------------------------------------------------------------

def test_episode_aggregation_logic(fitted_classifier):
    """Verify SRE incident aggregation decision rule."""
    # All NORMAL windows -> NORMAL episode
    res_normal = fitted_classifier.aggregate_episode(
        window_predictions=["NORMAL", "NORMAL", "NORMAL", "NORMAL"],
        episode_id="exp_norm_test",
    )
    assert isinstance(res_normal, EpisodeClassificationResult)
    assert res_normal.predicted_fault == "NORMAL"
    assert res_normal.fault_windows_count == 0

    # 1 Database window among 4 Normal windows -> DATABASE_UNAVAILABLE episode
    res_db = fitted_classifier.aggregate_episode(
        window_predictions=["NORMAL", "NORMAL", "DATABASE_UNAVAILABLE", "NORMAL"],
        episode_id="exp_db_test",
    )
    assert res_db.predicted_fault == "DATABASE_UNAVAILABLE"
    assert res_db.fault_windows_count == 1

    # Majority vote among fault windows: 2 Service Crash vs 1 Database Outage -> SERVICE_CRASH
    res_crash = fitted_classifier.aggregate_episode(
        window_predictions=["NORMAL", "SERVICE_CRASH", "DATABASE_UNAVAILABLE", "SERVICE_CRASH"],
        episode_id="exp_crash_test",
    )
    assert res_crash.predicted_fault == "SERVICE_CRASH"
    assert res_crash.fault_windows_count == 3

    # Empty list raises ValueError
    with pytest.raises(ValueError, match="Cannot aggregate empty window list"):
        fitted_classifier.aggregate_episode([])


# -----------------------------------------------------------------------------
# 8. Production Model Artifact Validation Tests
# -----------------------------------------------------------------------------

def test_saved_production_model_artifact(nominal_window):
    """Verify production model saved in models/fault_classification/v1.0.0/."""
    artifact_path = Path("models/fault_classification/v1.0.0/model.joblib")
    if not artifact_path.exists():
        pytest.skip("Production model artifact has not been generated yet.")

    model = FaultClassifier.load(artifact_path)
    assert model.is_fitted
    assert len(model.feature_columns) == 23
    assert sorted(model.classes_) == ["DATABASE_UNAVAILABLE", "NORMAL", "SERVICE_CRASH"]

    res = model.predict_window(nominal_window)
    assert isinstance(res, FaultClassificationResult)
    assert res.predicted_fault in model.classes_
    assert 0.0 <= res.confidence <= 1.0
