"""Isolation Forest anomaly detection pipeline for AutoHeal AI.

Implements an auditable, reproducible anomaly detection pipeline using
scikit-learn Isolation Forest trained strictly on healthy telemetry windows.
"""

from dataclasses import dataclass, field
import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union
import joblib
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support
from sklearn.preprocessing import StandardScaler


FEATURE_COLUMNS: List[str] = [
    "gw_availability",
    "gw_request_rate",
    "gw_http_5xx_rate",
    "gw_cpu_utilization",
    "gw_process_memory_rss_bytes",
    "gw_trace_span_count",
    "gw_error_log_count",
    "web_availability",
    "web_request_rate",
    "web_http_5xx_rate",
    "web_cpu_utilization",
    "web_process_memory_rss_bytes",
    "web_trace_span_count",
    "web_error_log_count",
    "ai_availability",
    "ai_request_rate",
    "ai_http_5xx_rate",
    "ai_cpu_utilization",
    "ai_process_memory_rss_bytes",
    "ai_trace_span_count",
    "ai_error_log_count",
    "pg_trace_span_count",
    "pg_error_log_count",
]


@dataclass
class AnomalyPredictionResult:
    """Structured result returned by single-window anomaly inference."""

    is_anomaly: bool
    anomaly_score: float
    threshold: float
    is_above_threshold: bool
    features_used: List[str]
    timestamp_utc: str = field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "is_anomaly": self.is_anomaly,
            "anomaly_score": round(self.anomaly_score, 6),
            "threshold": round(self.threshold, 6),
            "is_above_threshold": self.is_above_threshold,
            "features_used": self.features_used,
            "timestamp_utc": self.timestamp_utc,
        }


class IsolationForestAnomalyDetector:
    """Production-grade Isolation Forest anomaly detector.

    Strict Constraints Enforced:
    1. Fitted exclusively on healthy windows (system_is_anomaly == 0).
    2. Imputer and Scaler fitted solely on training partition.
    3. Missing values preserved via trained median imputation (never zero-filled blindly).
    4. Exact feature ordering enforced across training and inference.
    5. Threshold tuned on validation partition without accessing test data.
    """

    def __init__(
        self,
        n_estimators: int = 100,
        max_samples: Union[str, int, float] = "auto",
        contamination: Union[str, float] = "auto",
        random_state: int = 42,
        feature_columns: Optional[List[str]] = None,
        threshold: Optional[float] = None,
    ) -> None:
        self.n_estimators = n_estimators
        self.max_samples = max_samples
        self.contamination = contamination
        self.random_state = random_state
        self.feature_columns = list(feature_columns or FEATURE_COLUMNS)
        self.threshold = threshold

        self.imputer: Optional[SimpleImputer] = None
        self.scaler: Optional[StandardScaler] = None
        self.model: Optional[IsolationForest] = None
        self.metadata: Dict[str, Any] = {}

    @property
    def is_fitted(self) -> bool:
        """Check whether the pipeline components have been fitted."""
        return (
            self.imputer is not None
            and self.scaler is not None
            and self.model is not None
        )

    def _prepare_matrix(
        self,
        data: Union[np.ndarray, List[Dict[str, Any]], Dict[str, Any]],
        strict_features: bool = True,
    ) -> np.ndarray:
        """Convert input data (dict, list of dicts, or ndarray) into a 2D float array matching feature_columns."""
        if isinstance(data, dict):
            data = [data]

        if isinstance(data, list) and len(data) > 0 and isinstance(data[0], dict):
            # Extract features in exact order
            matrix = []
            for row in data:
                row_vals = []
                for col in self.feature_columns:
                    if col not in row and strict_features:
                        raise ValueError(f"Missing required feature column: '{col}'")
                    val = row.get(col)
                    if val is None or val == "" or (isinstance(val, float) and np.isnan(val)):
                        row_vals.append(np.nan)
                    else:
                        try:
                            row_vals.append(float(val))
                        except (ValueError, TypeError) as e:
                            raise ValueError(f"Cannot cast feature '{col}' value '{val}' to float: {e}")
                matrix.append(row_vals)
            return np.array(matrix, dtype=float)

        arr = np.asarray(data, dtype=float)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)

        if arr.shape[1] != len(self.feature_columns):
            raise ValueError(
                f"Expected {len(self.feature_columns)} features, but got matrix with {arr.shape[1]} columns."
            )
        return arr

    def fit(
        self,
        X_healthy: Union[np.ndarray, List[Dict[str, Any]]],
        training_episodes: Optional[List[str]] = None,
        dataset_version: Optional[str] = None,
        dataset_hash: Optional[str] = None,
    ) -> "IsolationForestAnomalyDetector":
        """Fit imputer, scaler, and Isolation Forest exclusively on healthy training data.

        Args:
            X_healthy: Feature matrix or list of dicts containing ONLY healthy windows.
            training_episodes: Optional list of episode IDs included in training.
            dataset_version: Optional version tag of the training dataset.
            dataset_hash: Optional SHA-256 hash of the dataset source file.
        """
        X = self._prepare_matrix(X_healthy)

        # 1. Fit median imputer on healthy windows
        self.imputer = SimpleImputer(strategy="median")
        X_imp = self.imputer.fit_transform(X)

        # 2. Fit standard scaler on healthy windows
        self.scaler = StandardScaler()
        X_scaled = self.scaler.fit_transform(X_imp)

        # 3. Fit Isolation Forest on scaled healthy windows
        self.model = IsolationForest(
            n_estimators=self.n_estimators,
            max_samples=self.max_samples,
            contamination=self.contamination,
            random_state=self.random_state,
        )
        self.model.fit(X_scaled)

        # Store training metadata
        self.metadata = {
            "created_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "n_training_samples": int(X.shape[0]),
            "n_features": int(X.shape[1]),
            "feature_columns": self.feature_columns,
            "random_seed": self.random_state,
            "n_estimators": self.n_estimators,
            "contamination": self.contamination,
            "dataset_version": dataset_version,
            "dataset_hash": dataset_hash,
            "training_episode_ids": training_episodes or [],
        }

        return self

    def score(
        self,
        X: Union[np.ndarray, List[Dict[str, Any]], Dict[str, Any]],
        strict_features: bool = True,
    ) -> np.ndarray:
        """Calculate anomaly score for the given data.

        Higher score denotes higher anomaly likelihood.
        Defined as: score(x) = - IsolationForest.score_samples(scaled(imputed(x)))
        """
        if not self.is_fitted:
            raise RuntimeError("Cannot compute anomaly score: Detector has not been fitted.")

        X_mat = self._prepare_matrix(X, strict_features=strict_features)
        X_imp = self.imputer.transform(X_mat)
        X_scaled = self.scaler.transform(X_imp)

        # score_samples returns opposite of average path length; lower is more abnormal.
        # We negate it so higher score denotes greater anomaly.
        scores = -self.model.score_samples(X_scaled)
        return scores

    def tune_threshold(
        self,
        X_val: Union[np.ndarray, List[Dict[str, Any]]],
        y_val: Union[np.ndarray, List[int]],
        method: str = "max_f1",
        num_candidates: int = 500,
    ) -> float:
        """Select anomaly classification threshold using validation partition only.

        Args:
            X_val: Validation feature matrix.
            y_val: True binary labels (0 = healthy, 1 = anomaly).
            method: Optimization criterion: 'max_f1' or 'youden_j'.
            num_candidates: Number of candidate thresholds to evaluate.

        Returns:
            Optimal threshold value.
        """
        if not self.is_fitted:
            raise RuntimeError("Cannot tune threshold: Detector has not been fitted.")

        y_true = np.asarray(y_val, dtype=int)
        scores = self.score(X_val)

        min_score = float(np.min(scores))
        max_score = float(np.max(scores))
        candidates = np.linspace(min_score, max_score, num_candidates)

        best_score_metric = -1.0
        best_threshold = float(candidates[0])
        best_details: Dict[str, float] = {}

        for th in candidates:
            preds = (scores >= th).astype(int)
            p, r, f1, _ = precision_recall_fscore_support(
                y_true, preds, average="binary", zero_division=0
            )
            cm = confusion_matrix(y_true, preds, labels=[0, 1])
            tn, fp, fn, tp = cm.ravel()
            tpr = tp / (tp + fn) if (tp + fn) > 0 else 0.0
            fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0

            if method == "max_f1":
                metric_val = f1
            elif method == "youden_j":
                metric_val = tpr - fpr
            else:
                raise ValueError(f"Unknown threshold tuning method: '{method}'")

            if metric_val > best_score_metric:
                best_score_metric = metric_val
                best_threshold = float(th)
                best_details = {
                    "precision": float(p),
                    "recall": float(r),
                    "f1": float(f1),
                    "tpr": float(tpr),
                    "fpr": float(fpr),
                    "youden_j": float(tpr - fpr),
                }

        self.threshold = best_threshold
        self.metadata["threshold_selection"] = {
            "method": method,
            "threshold": self.threshold,
            "validation_metric_value": best_score_metric,
            "validation_performance": best_details,
        }

        return self.threshold

    def predict(
        self,
        X: Union[np.ndarray, List[Dict[str, Any]], Dict[str, Any]],
        strict_features: bool = True,
    ) -> np.ndarray:
        """Predict binary anomaly flags (1 = anomaly, 0 = healthy)."""
        if self.threshold is None:
            raise RuntimeError("Cannot predict: Anomaly threshold has not been set or tuned.")

        scores = self.score(X, strict_features=strict_features)
        return (scores >= self.threshold).astype(int)

    def predict_window(
        self,
        window: Dict[str, Any],
        strict_features: bool = True,
    ) -> AnomalyPredictionResult:
        """Perform single-window reproducible inference with comprehensive metadata."""
        if not self.is_fitted or self.threshold is None:
            raise RuntimeError("Model is not fully fitted or threshold is not calibrated.")

        score_arr = self.score(window, strict_features=strict_features)
        score = float(score_arr[0])
        is_anom = bool(score >= self.threshold)

        return AnomalyPredictionResult(
            is_anomaly=is_anom,
            anomaly_score=score,
            threshold=float(self.threshold),
            is_above_threshold=is_anom,
            features_used=list(self.feature_columns),
        )

    def save(self, filepath: Union[str, Path]) -> Path:
        """Save detector pipeline, parameters, threshold, and metadata to disk."""
        if not self.is_fitted:
            raise RuntimeError("Cannot save unfitted detector.")

        dest = Path(filepath)
        dest.parent.mkdir(parents=True, exist_ok=True)

        bundle = {
            "n_estimators": self.n_estimators,
            "max_samples": self.max_samples,
            "contamination": self.contamination,
            "random_state": self.random_state,
            "feature_columns": self.feature_columns,
            "threshold": self.threshold,
            "imputer": self.imputer,
            "scaler": self.scaler,
            "model": self.model,
            "metadata": self.metadata,
        }

        joblib.dump(bundle, dest)
        return dest

    @classmethod
    def load(cls, filepath: Union[str, Path]) -> "IsolationForestAnomalyDetector":
        """Load saved detector bundle from disk."""
        src = Path(filepath)
        if not src.exists():
            raise FileNotFoundError(f"Detector artifact not found at: {src}")

        bundle = joblib.load(src)

        detector = cls(
            n_estimators=bundle["n_estimators"],
            max_samples=bundle["max_samples"],
            contamination=bundle["contamination"],
            random_state=bundle["random_state"],
            feature_columns=bundle["feature_columns"],
            threshold=bundle["threshold"],
        )
        detector.imputer = bundle["imputer"]
        detector.scaler = bundle["scaler"]
        detector.model = bundle["model"]
        detector.metadata = bundle.get("metadata", {})

        return detector
