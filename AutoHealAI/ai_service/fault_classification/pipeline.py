"""Production-grade Multiclass Fault Classification Pipeline for AutoHeal AI (Task B).

Supported Failure Classes:
- NORMAL: System operating under nominal telemetry baselines.
- DATABASE_UNAVAILABLE: PostgreSQL outage, connection refused, or broken pool.
- SERVICE_CRASH: Process termination or unreachability in Web Service or AI Service.
"""

from collections import Counter
from dataclasses import dataclass, field
import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union
import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import LabelEncoder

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

CLASS_LABELS: List[str] = [
    "DATABASE_UNAVAILABLE",
    "NORMAL",
    "SERVICE_CRASH",
]


@dataclass
class FaultClassificationResult:
    """Structured inference result for a single telemetry window."""

    predicted_fault: str
    confidence: float
    probabilities: Dict[str, float]
    features_used: List[str]
    timestamp_utc: str = field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "predicted_fault": self.predicted_fault,
            "confidence": round(self.confidence, 4),
            "probabilities": {k: round(v, 4) for k, v in self.probabilities.items()},
            "features_used": self.features_used,
            "timestamp_utc": self.timestamp_utc,
        }


@dataclass
class EpisodeClassificationResult:
    """Aggregated incident classification result for a multi-window episode."""

    episode_id: str
    predicted_fault: str
    confidence: float
    total_windows: int
    fault_windows_count: int
    class_distribution: Dict[str, int]
    window_predictions: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "episode_id": self.episode_id,
            "predicted_fault": self.predicted_fault,
            "confidence": round(self.confidence, 4),
            "total_windows": self.total_windows,
            "fault_windows_count": self.fault_windows_count,
            "class_distribution": self.class_distribution,
            "window_predictions": self.window_predictions,
        }


class FaultClassifier:
    """Multiclass Fault Classifier implementing reproducible Random Forest pipeline."""

    def __init__(
        self,
        n_estimators: int = 100,
        max_depth: Optional[int] = 10,
        random_state: int = 42,
        feature_columns: Optional[List[str]] = None,
    ) -> None:
        self.n_estimators = n_estimators
        self.max_depth = max_depth
        self.random_state = random_state
        self.feature_columns = list(feature_columns or FEATURE_COLUMNS)

        self.imputer: Optional[SimpleImputer] = None
        self.label_encoder: Optional[LabelEncoder] = None
        self.model: Optional[RandomForestClassifier] = None
        self.metadata: Dict[str, Any] = {}
        self.classes_: List[str] = []

    @property
    def is_fitted(self) -> bool:
        return (
            self.imputer is not None
            and self.label_encoder is not None
            and self.model is not None
        )

    def _prepare_matrix(
        self,
        data: Union[np.ndarray, List[Dict[str, Any]], Dict[str, Any]],
        strict_features: bool = True,
    ) -> np.ndarray:
        """Extract canonical feature matrix with validation."""
        if isinstance(data, dict):
            data = [data]

        if isinstance(data, list) and len(data) > 0 and isinstance(data[0], dict):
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
        X_train: Union[np.ndarray, List[Dict[str, Any]]],
        y_train: Union[np.ndarray, List[str]],
        training_episodes: Optional[List[str]] = None,
        dataset_version: Optional[str] = None,
        dataset_hash: Optional[str] = None,
    ) -> "FaultClassifier":
        """Fit Median Imputer and Random Forest on Task B training data only."""
        X = self._prepare_matrix(X_train)
        y = np.asarray(y_train)

        # 1. Fit LabelEncoder
        self.label_encoder = LabelEncoder()
        y_enc = self.label_encoder.fit_transform(y)
        self.classes_ = [str(c) for c in self.label_encoder.classes_]

        # 2. Fit Median Imputer on training partition
        self.imputer = SimpleImputer(strategy="median")
        X_imp = self.imputer.fit_transform(X)

        # 3. Fit Random Forest Classifier
        self.model = RandomForestClassifier(
            n_estimators=self.n_estimators,
            max_depth=self.max_depth,
            random_state=self.random_state,
        )
        self.model.fit(X_imp, y_enc)

        self.metadata = {
            "created_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "n_training_samples": int(X.shape[0]),
            "n_features": int(X.shape[1]),
            "feature_columns": self.feature_columns,
            "classes": self.classes_,
            "random_seed": self.random_state,
            "n_estimators": self.n_estimators,
            "max_depth": self.max_depth,
            "dataset_version": dataset_version,
            "dataset_hash": dataset_hash,
            "training_episode_ids": training_episodes or [],
        }

        return self

    def predict_proba(
        self,
        X: Union[np.ndarray, List[Dict[str, Any]], Dict[str, Any]],
        strict_features: bool = True,
    ) -> np.ndarray:
        """Predict class probabilities for input windows."""
        if not self.is_fitted:
            raise RuntimeError("Classifier has not been fitted.")

        X_mat = self._prepare_matrix(X, strict_features=strict_features)
        X_imp = self.imputer.transform(X_mat)
        return self.model.predict_proba(X_imp)

    def predict(
        self,
        X: Union[np.ndarray, List[Dict[str, Any]], Dict[str, Any]],
        strict_features: bool = True,
    ) -> np.ndarray:
        """Predict string class labels for input windows."""
        if not self.is_fitted:
            raise RuntimeError("Classifier has not been fitted.")

        probas = self.predict_proba(X, strict_features=strict_features)
        pred_indices = np.argmax(probas, axis=1)
        return np.array([self.classes_[i] for i in pred_indices])

    def predict_window(
        self,
        window: Dict[str, Any],
        strict_features: bool = True,
    ) -> FaultClassificationResult:
        """Perform single-window classification inference."""
        probas = self.predict_proba(window, strict_features=strict_features)[0]
        pred_idx = int(np.argmax(probas))
        pred_label = self.classes_[pred_idx]
        confidence = float(probas[pred_idx])

        prob_dict = {cls_name: float(probas[i]) for i, cls_name in enumerate(self.classes_)}

        return FaultClassificationResult(
            predicted_fault=pred_label,
            confidence=confidence,
            probabilities=prob_dict,
            features_used=list(self.feature_columns),
        )

    def aggregate_episode(
        self,
        window_predictions: List[str],
        window_probabilities: Optional[List[Dict[str, float]]] = None,
        episode_id: str = "unspecified",
    ) -> EpisodeClassificationResult:
        """Aggregate sequential window predictions for an episode into an incident classification.

        SRE Incident Decision Rule:
        1. If all windows are predicted as 'NORMAL', the incident state is 'NORMAL'.
        2. If any window is predicted as a fault ('DATABASE_UNAVAILABLE' or 'SERVICE_CRASH'),
           the episode is classified as the mode (plurality) among fault-predicted windows.
        3. If there is a tie among fault modes, the class with the highest average probability breaks the tie.
        """
        total_windows = len(window_predictions)
        if total_windows == 0:
            raise ValueError("Cannot aggregate empty window list.")

        class_dist = dict(Counter(window_predictions))
        fault_preds = [p for p in window_predictions if p != "NORMAL"]

        if not fault_preds:
            # Entire episode classified as NORMAL
            norm_confs = (
                [p.get("NORMAL", 1.0) for p in window_probabilities]
                if window_probabilities
                else [1.0]
            )
            return EpisodeClassificationResult(
                episode_id=episode_id,
                predicted_fault="NORMAL",
                confidence=float(np.mean(norm_confs)),
                total_windows=total_windows,
                fault_windows_count=0,
                class_distribution=class_dist,
                window_predictions=window_predictions,
            )

        # Find most common fault class
        fault_counts = Counter(fault_preds)
        most_common = fault_counts.most_common()
        top_count = most_common[0][1]
        candidates = [cls_name for cls_name, cnt in most_common if cnt == top_count]

        if len(candidates) == 1 or not window_probabilities:
            chosen_fault = candidates[0]
        else:
            # Tie breaker: average probability
            avg_probs = {}
            for cand in candidates:
                avg_probs[cand] = np.mean([prob_dict.get(cand, 0.0) for prob_dict in window_probabilities])
            chosen_fault = max(avg_probs.items(), key=lambda item: item[1])[0]

        # Calculate confidence for chosen fault
        if window_probabilities:
            fault_confs = [
                prob_dict.get(chosen_fault, 0.0)
                for w_pred, prob_dict in zip(window_predictions, window_probabilities)
                if w_pred == chosen_fault
            ]
            confidence = float(np.mean(fault_confs)) if fault_confs else 1.0
        else:
            confidence = float(fault_counts[chosen_fault] / len(fault_preds))

        return EpisodeClassificationResult(
            episode_id=episode_id,
            predicted_fault=chosen_fault,
            confidence=confidence,
            total_windows=total_windows,
            fault_windows_count=len(fault_preds),
            class_distribution=class_dist,
            window_predictions=window_predictions,
        )

    def save(self, filepath: Union[str, Path]) -> Path:
        """Serialize complete classifier bundle to disk."""
        if not self.is_fitted:
            raise RuntimeError("Cannot save unfitted classifier.")

        dest = Path(filepath)
        dest.parent.mkdir(parents=True, exist_ok=True)

        bundle = {
            "n_estimators": self.n_estimators,
            "max_depth": self.max_depth,
            "random_state": self.random_state,
            "feature_columns": self.feature_columns,
            "classes": self.classes_,
            "imputer": self.imputer,
            "label_encoder": self.label_encoder,
            "model": self.model,
            "metadata": self.metadata,
        }

        joblib.dump(bundle, dest)
        return dest

    @classmethod
    def load(cls, filepath: Union[str, Path]) -> "FaultClassifier":
        """Load saved classifier bundle from disk."""
        src = Path(filepath)
        if not src.exists():
            raise FileNotFoundError(f"Classifier artifact not found at: {src}")

        bundle = joblib.load(src)

        classifier = cls(
            n_estimators=bundle["n_estimators"],
            max_depth=bundle.get("max_depth", 10),
            random_state=bundle["random_state"],
            feature_columns=bundle["feature_columns"],
        )
        classifier.classes_ = bundle["classes"]
        classifier.imputer = bundle["imputer"]
        classifier.label_encoder = bundle["label_encoder"]
        classifier.model = bundle["model"]
        classifier.metadata = bundle.get("metadata", {})

        return classifier
