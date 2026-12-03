"""Production-grade Candidate Root-Cause Ranking Pipeline for AutoHeal AI (Task C).

Candidate Pool:
- api-gateway: Reverse proxy / edge routing gateway (Express/Node.js).
- web-service: Core REST backend / business logic / database client (Spring Boot JVM).
- ai-service: Microservice inference / fault diagnosis engine (FastAPI/Python).
- postgres: Persistent relational data store (PostgreSQL 16).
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

CANDIDATE_SERVICES: List[str] = [
    "api-gateway",
    "web-service",
    "ai-service",
    "postgres",
]

CANDIDATE_FEATURE_COLUMNS: List[str] = [
    # 1. Candidate Identity (One-Hot)
    "is_api_gateway",
    "is_web_service",
    "is_ai_service",
    "is_postgres",
    # 2. Candidate Local Telemetry
    "cand_availability",
    "cand_request_rate",
    "cand_http_5xx_rate",
    "cand_cpu_utilization",
    "cand_process_memory_rss_bytes",
    "cand_trace_span_count",
    "cand_error_log_count",
    "cand_has_telemetry",
    # 3. Monitored Dependency & Cluster Shared Context
    "cluster_gw_availability",
    "cluster_gw_http_5xx_rate",
    "cluster_web_availability",
    "cluster_web_http_5xx_rate",
    "cluster_web_error_log_count",
    "cluster_ai_availability",
    "cluster_ai_http_5xx_rate",
    "cluster_ai_error_log_count",
    "cluster_pg_error_log_count",
]


@dataclass
class CandidateRankingResult:
    """Structured ranking result for a single incident window."""

    top1_candidate: str
    ranked_candidates: List[str]
    candidate_scores: Dict[str, float]
    confidence_margin: float
    timestamp_utc: str = field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "top1_candidate": self.top1_candidate,
            "ranked_candidates": self.ranked_candidates,
            "candidate_scores": {k: round(v, 4) for k, v in self.candidate_scores.items()},
            "confidence_margin": round(self.confidence_margin, 4),
            "timestamp_utc": self.timestamp_utc,
        }


@dataclass
class IncidentRankingResult:
    """Aggregated root-cause diagnosis for a multi-window episode."""

    episode_id: str
    top1_candidate: str
    ranked_candidates: List[str]
    mean_candidate_scores: Dict[str, float]
    window_count: int
    top1_window_votes: Dict[str, int]
    confidence: float
    timestamp_utc: str = field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "episode_id": self.episode_id,
            "top1_candidate": self.top1_candidate,
            "ranked_candidates": self.ranked_candidates,
            "mean_candidate_scores": {k: round(v, 4) for k, v in self.mean_candidate_scores.items()},
            "window_count": self.window_count,
            "top1_window_votes": self.top1_window_votes,
            "confidence": round(self.confidence, 4),
            "timestamp_utc": self.timestamp_utc,
        }


class DeterministicRootCauseRanker:
    """Rule-based baseline ranker implementing standard SRE dependency heuristics."""

    @staticmethod
    def rank_window(cluster_telemetry: Dict[str, Any]) -> CandidateRankingResult:
        """Rank candidates using deterministic dependency rules."""
        def _get_val(k: str, default: float) -> float:
            v = cluster_telemetry.get(k)
            if v is None or v == "":
                return default
            try:
                val = float(v)
                return default if np.isnan(val) else val
            except (ValueError, TypeError):
                return default

        ai_avail = _get_val("ai_availability", 1.0)
        web_avail = _get_val("web_availability", 1.0)
        gw_5xx = _get_val("gw_http_5xx_rate", 0.0)
        web_err = _get_val("web_error_log_count", 0.0)
        pg_err = _get_val("pg_error_log_count", 0.0)

        scores: Dict[str, float] = {
            "api-gateway": 0.0,
            "web-service": 0.0,
            "ai-service": 0.0,
            "postgres": 0.0,
        }

        # Rule 1: AI Service crashed -> AI Service root cause
        if ai_avail < 1.0:
            scores["ai-service"] = 1.0

        # Rule 2: Web Service crashed -> Web Service root cause
        if web_avail < 1.0:
            scores["web-service"] = 1.0

        # Rule 3: Web Service is UP but PostgreSQL logs errors or Web Service has DB connection errors
        if web_avail >= 1.0 and ai_avail >= 1.0 and (web_err > 0.0 or pg_err > 0.0 or gw_5xx > 0.0):
            scores["postgres"] = 0.9
            scores["web-service"] = 0.2

        ranked = sorted(CANDIDATE_SERVICES, key=lambda s: scores[s], reverse=True)
        top1 = ranked[0]
        margin = float(scores[ranked[0]] - scores[ranked[1]])

        return CandidateRankingResult(
            top1_candidate=top1,
            ranked_candidates=ranked,
            candidate_scores=scores,
            confidence_margin=margin,
        )


class RootCauseRanker:
    """Supervised Candidate Root-Cause Scorer and Ranker (Random Forest)."""

    def __init__(
        self,
        n_estimators: int = 100,
        max_depth: Optional[int] = 8,
        random_state: int = 42,
        candidate_services: Optional[List[str]] = None,
    ) -> None:
        self.n_estimators = n_estimators
        self.max_depth = max_depth
        self.random_state = random_state
        self.candidate_services = list(candidate_services or CANDIDATE_SERVICES)
        self.feature_columns = list(CANDIDATE_FEATURE_COLUMNS)

        self.imputer: Optional[SimpleImputer] = None
        self.model: Optional[RandomForestClassifier] = None
        self.metadata: Dict[str, Any] = {}

    @property
    def is_fitted(self) -> bool:
        return self.imputer is not None and self.model is not None

    @staticmethod
    def construct_candidate_features(
        candidate_service: str,
        cand_local_telemetry: Dict[str, Any],
        cluster_shared_context: Dict[str, Any],
    ) -> List[float]:
        """Construct the canonical 21-element candidate feature vector."""
        # 1. Identity
        is_gw = 1.0 if candidate_service == "api-gateway" else 0.0
        is_web = 1.0 if candidate_service == "web-service" else 0.0
        is_ai = 1.0 if candidate_service == "ai-service" else 0.0
        is_pg = 1.0 if candidate_service == "postgres" else 0.0

        # 2. Local Telemetry (None / empty string safely converted to np.nan)
        def _get_float(d: Dict[str, Any], k: str) -> float:
            v = d.get(k)
            if v is None or v == "":
                return np.nan
            try:
                return float(v)
            except (ValueError, TypeError):
                return np.nan

        def _get_float_default(d: Dict[str, Any], k: str, default: float) -> float:
            v = d.get(k)
            if v is None or v == "":
                return default
            try:
                val = float(v)
                return default if np.isnan(val) else val
            except (ValueError, TypeError):
                return default

        cand_avail = _get_float(cand_local_telemetry, "availability")
        cand_req = _get_float(cand_local_telemetry, "request_rate")
        cand_5xx = _get_float(cand_local_telemetry, "http_5xx_rate")
        cand_cpu = _get_float(cand_local_telemetry, "cpu_utilization")
        cand_mem = _get_float(cand_local_telemetry, "process_memory_rss_bytes")
        cand_spans = _get_float(cand_local_telemetry, "trace_span_count")
        cand_logs = _get_float(cand_local_telemetry, "error_log_count")
        cand_has_tele = 1.0 if candidate_service != "postgres" else 0.0

        # 3. Shared Context
        gw_avail = _get_float_default(cluster_shared_context, "gw_availability", 1.0)
        gw_5xx = _get_float_default(cluster_shared_context, "gw_http_5xx_rate", 0.0)
        web_avail = _get_float_default(cluster_shared_context, "web_availability", 1.0)
        web_5xx = _get_float_default(cluster_shared_context, "web_http_5xx_rate", 0.0)
        web_err = _get_float_default(cluster_shared_context, "web_error_log_count", 0.0)
        ai_avail = _get_float_default(cluster_shared_context, "ai_availability", 1.0)
        ai_5xx = _get_float_default(cluster_shared_context, "ai_http_5xx_rate", 0.0)
        ai_err = _get_float_default(cluster_shared_context, "ai_error_log_count", 0.0)
        pg_err = _get_float_default(cluster_shared_context, "pg_error_log_count", 0.0)

        return [
            is_gw, is_web, is_ai, is_pg,
            cand_avail, cand_req, cand_5xx, cand_cpu, cand_mem, cand_spans, cand_logs, cand_has_tele,
            gw_avail, gw_5xx, web_avail, web_5xx, web_err, ai_avail, ai_5xx, ai_err, pg_err
        ]

    def fit(
        self,
        X_train: np.ndarray,
        y_train: np.ndarray,
        training_episodes: Optional[List[str]] = None,
        dataset_version: Optional[str] = None,
        dataset_hash: Optional[str] = None,
    ) -> "RootCauseRanker":
        """Fit Median Imputer and Random Forest on training candidate rows."""
        self.imputer = SimpleImputer(strategy="median")
        X_imp = self.imputer.fit_transform(X_train)

        self.model = RandomForestClassifier(
            n_estimators=self.n_estimators,
            max_depth=self.max_depth,
            class_weight="balanced",
            random_state=self.random_state,
        )
        self.model.fit(X_imp, y_train)

        self.metadata = {
            "created_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "n_training_samples": int(X_train.shape[0]),
            "n_features": int(X_train.shape[1]),
            "feature_columns": self.feature_columns,
            "candidate_services": self.candidate_services,
            "random_seed": self.random_state,
            "n_estimators": self.n_estimators,
            "max_depth": self.max_depth,
            "dataset_version": dataset_version,
            "dataset_hash": dataset_hash,
            "training_episode_ids": training_episodes or [],
        }

        return self

    def predict_scores(self, X_candidates: np.ndarray) -> np.ndarray:
        """Predict root-cause probability score for candidate feature matrix."""
        if not self.is_fitted:
            raise RuntimeError("RootCauseRanker has not been fitted.")

        X_imp = self.imputer.transform(X_candidates)
        # Return probability of class 1 (is_root_cause=1)
        return self.model.predict_proba(X_imp)[:, 1]

    def rank_window(
        self,
        candidate_local_records: Dict[str, Dict[str, Any]],
        cluster_shared_record: Dict[str, Any],
    ) -> CandidateRankingResult:
        """Rank all 4 candidate services for a single incident window."""
        cand_matrix = []
        for svc in self.candidate_services:
            local_tele = candidate_local_records.get(svc, {})
            feat = self.construct_candidate_features(svc, local_tele, cluster_shared_record)
            cand_matrix.append(feat)

        scores_arr = self.predict_scores(np.array(cand_matrix, dtype=float))
        score_dict = {svc: float(scores_arr[i]) for i, svc in enumerate(self.candidate_services)}

        # Sort candidates descending by score
        ranked = sorted(self.candidate_services, key=lambda s: score_dict[s], reverse=True)
        top1 = ranked[0]
        margin = float(score_dict[ranked[0]] - score_dict[ranked[1]])

        return CandidateRankingResult(
            top1_candidate=top1,
            ranked_candidates=ranked,
            candidate_scores=score_dict,
            confidence_margin=margin,
        )

    def rank_episode(
        self,
        window_results: List[CandidateRankingResult],
        episode_id: str = "unspecified",
    ) -> IncidentRankingResult:
        """Aggregate sequential window rankings across an incident episode."""
        if not window_results:
            raise ValueError("Cannot aggregate empty window ranking list.")

        votes = Counter(r.top1_candidate for r in window_results)
        mean_scores = {
            svc: float(np.mean([r.candidate_scores[svc] for r in window_results]))
            for svc in self.candidate_services
        }

        # Plurality ranking with mean score tie-breaking
        ranked = sorted(
            self.candidate_services,
            key=lambda s: (votes[s], mean_scores[s]),
            reverse=True,
        )
        top1 = ranked[0]
        confidence = mean_scores[top1]

        return IncidentRankingResult(
            episode_id=episode_id,
            top1_candidate=top1,
            ranked_candidates=ranked,
            mean_candidate_scores=mean_scores,
            window_count=len(window_results),
            top1_window_votes=dict(votes),
            confidence=confidence,
        )

    def save(self, filepath: Union[str, Path]) -> Path:
        """Serialize complete ranker bundle to disk."""
        if not self.is_fitted:
            raise RuntimeError("Cannot save unfitted ranker.")

        dest = Path(filepath)
        dest.parent.mkdir(parents=True, exist_ok=True)

        bundle = {
            "n_estimators": self.n_estimators,
            "max_depth": self.max_depth,
            "random_state": self.random_state,
            "candidate_services": self.candidate_services,
            "feature_columns": self.feature_columns,
            "imputer": self.imputer,
            "model": self.model,
            "metadata": self.metadata,
        }

        joblib.dump(bundle, dest)
        return dest

    @classmethod
    def load(cls, filepath: Union[str, Path]) -> "RootCauseRanker":
        """Load saved ranker bundle from disk."""
        src = Path(filepath)
        if not src.exists():
            raise FileNotFoundError(f"Ranker artifact not found at: {src}")

        bundle = joblib.load(src)

        ranker = cls(
            n_estimators=bundle["n_estimators"],
            max_depth=bundle.get("max_depth", 8),
            random_state=bundle["random_state"],
            candidate_services=bundle["candidate_services"],
        )
        ranker.imputer = bundle["imputer"]
        ranker.model = bundle["model"]
        ranker.metadata = bundle.get("metadata", {})

        return ranker
