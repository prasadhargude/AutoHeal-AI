"""Model Inference Orchestrator for AutoHeal AI Recovery Controller.

Safely orchestrates the three Phase 5 models in read-only mode:
1. Task A: IsolationForestAnomalyDetector (models/anomaly_detection/v1.0.0/)
2. Task B: FaultClassifier (models/fault_classification/v1.0.0/)
3. Task C: RootCauseRanker (models/root_cause_ranking/v1.0.0/)
"""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from ai_service.anomaly.pipeline import IsolationForestAnomalyDetector, AnomalyPredictionResult
from ai_service.fault_classification.pipeline import FaultClassifier, FaultClassificationResult
from ai_service.root_cause.pipeline import RootCauseRanker, CandidateRankingResult, CANDIDATE_SERVICES


from recovery_controller.model_integrity import (
    ModelIntegrityError,
    load_manifest,
    verify_artifact,
)


@dataclass
class IncidentInferenceSummary:
    """Consolidated multi-model inference diagnostic report for a single telemetry window."""

    timestamp_utc: str
    is_anomaly: bool
    anomaly_score: float
    anomaly_threshold: float
    detector_version: str

    predicted_fault: str
    fault_confidence: float
    fault_probabilities: Dict[str, float]
    classifier_version: str

    top1_root_cause: str
    ranked_candidates: List[str]
    candidate_scores: Dict[str, float]
    ranker_confidence_margin: float
    ranker_version: str

    is_contradictory: bool
    contradiction_reasons: List[str]
    evidence_signals: List[str]
    telemetry_gaps: List[str]
    diagnostic_warnings: List[str] = field(default_factory=list)
    diagnosis_epistemic_status: str = "HYPOTHESIS"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp_utc": self.timestamp_utc,
            "anomaly_detection": {
                "version": self.detector_version,
                "is_anomaly": self.is_anomaly,
                "score": round(self.anomaly_score, 4),
                "threshold": round(self.anomaly_threshold, 4),
            },
            "fault_classification": {
                "version": self.classifier_version,
                "predicted_fault": self.predicted_fault,
                "confidence": round(self.fault_confidence, 4),
                "probabilities": {k: round(v, 4) for k, v in self.fault_probabilities.items()},
            },
            "root_cause_ranking": {
                "version": self.ranker_version,
                "top1_candidate": self.top1_root_cause,
                "ranked_candidates": self.ranked_candidates,
                "candidate_scores": {k: round(v, 4) for k, v in self.candidate_scores.items()},
                "confidence_margin": round(self.ranker_confidence_margin, 4),
            },
            "diagnostic_integrity": {
                "is_contradictory": self.is_contradictory,
                "contradiction_reasons": self.contradiction_reasons,
                "diagnostic_warnings": self.diagnostic_warnings,
                "diagnosis_epistemic_status": self.diagnosis_epistemic_status,
                "is_confirmed_root_cause": False,
                "evidence_signals": self.evidence_signals,
                "telemetry_gaps": self.telemetry_gaps,
            },
        }


class ModelOrchestrator:
    """Read-only model orchestrator consuming verified Phase 5 production artifacts."""

    def __init__(
        self,
        repo_root: Optional[Path] = None,
        anomaly_model_dir: Optional[Path] = None,
        fault_model_dir: Optional[Path] = None,
        root_cause_model_dir: Optional[Path] = None,
        verify_integrity: bool = True,
    ) -> None:
        self.repo_root = Path(repo_root or ".")
        self.anomaly_dir = Path(anomaly_model_dir or (self.repo_root / "models" / "anomaly_detection" / "v1.0.0"))
        self.fault_dir = Path(fault_model_dir or (self.repo_root / "models" / "fault_classification" / "v1.0.0"))
        self.rc_dir = Path(root_cause_model_dir or (self.repo_root / "models" / "root_cause_ranking" / "v1.0.0"))
        self.verify_integrity = verify_integrity

        # Loaded model instances
        self.anomaly_detector: Optional[IsolationForestAnomalyDetector] = None
        self.fault_classifier: Optional[FaultClassifier] = None
        self.root_cause_ranker: Optional[RootCauseRanker] = None

        # Metadata records
        self.anomaly_metadata: Dict[str, Any] = {}
        self.fault_metadata: Dict[str, Any] = {}
        self.rc_metadata: Dict[str, Any] = {}

        self._load_and_verify_models()

    def _load_and_verify_models(self) -> None:
        """Load and verify serialized model artifacts and metadata in read-only mode."""
        # Pre-deserialization integrity verification (A4)
        anom_model_path = self.anomaly_dir / "model.joblib"
        anom_meta_path = self.anomaly_dir / "metadata.json"
        fault_model_path = self.fault_dir / "model.joblib"
        fault_meta_path = self.fault_dir / "metadata.json"
        rc_model_path = self.rc_dir / "model.joblib"
        rc_meta_path = self.rc_dir / "metadata.json"

        if self.verify_integrity:
            models_dir = self.repo_root / "models"
            manifest = load_manifest(models_dir)
            verify_artifact(anom_model_path, manifest, "anomaly_detection/v1.0.0/model.joblib")
            verify_artifact(fault_model_path, manifest, "fault_classification/v1.0.0/model.joblib")
            verify_artifact(rc_model_path, manifest, "root_cause_ranking/v1.0.0/model.joblib")

        # 1. Anomaly Detector
        if not anom_model_path.exists() or not anom_meta_path.exists():
            raise FileNotFoundError(f"Missing Anomaly Detection artifact at: {self.anomaly_dir}")

        with open(anom_meta_path, "r", encoding="utf-8") as f:
            self.anomaly_metadata = json.load(f)
        self.anomaly_detector = IsolationForestAnomalyDetector.load(anom_model_path)
        if not self.anomaly_detector.is_fitted:
            raise RuntimeError("Loaded AnomalyDetector is not fitted!")

        # 2. Fault Classifier
        if not fault_model_path.exists() or not fault_meta_path.exists():
            raise FileNotFoundError(f"Missing Fault Classification artifact at: {self.fault_dir}")

        with open(fault_meta_path, "r", encoding="utf-8") as f:
            self.fault_metadata = json.load(f)
        self.fault_classifier = FaultClassifier.load(fault_model_path)
        if not self.fault_classifier.is_fitted:
            raise RuntimeError("Loaded FaultClassifier is not fitted!")

        # 3. Root Cause Ranker
        if not rc_model_path.exists() or not rc_meta_path.exists():
            raise FileNotFoundError(f"Missing Root Cause Ranker artifact at: {self.rc_dir}")

        with open(rc_meta_path, "r", encoding="utf-8") as f:
            self.rc_metadata = json.load(f)
        self.root_cause_ranker = RootCauseRanker.load(rc_model_path)
        if not self.root_cause_ranker.is_fitted:
            raise RuntimeError("Loaded RootCauseRanker is not fitted!")

    def diagnose_window(
        self,
        system_window: Dict[str, Any],
        candidate_telemetry: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> IncidentInferenceSummary:
        """Execute end-to-end multi-model inference pipeline on a telemetry window."""
        now_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        evidence_signals: List[str] = []
        telemetry_gaps: List[str] = []
        contradictions: List[str] = []
        diagnostic_warnings: List[str] = []

        # Audit incoming signals and gaps
        for col in self.anomaly_detector.feature_columns:
            val = system_window.get(col)
            if val is None or val == "" or (isinstance(val, float) and np.isnan(val)):
                telemetry_gaps.append(col)
            else:
                evidence_signals.append(col)

        # 1. Anomaly Detection (gracefully impute telemetry gaps)
        anom_res = self.anomaly_detector.predict_window(system_window, strict_features=False)

        # 2. Fault Classification (gracefully impute telemetry gaps)
        fault_res = self.fault_classifier.predict_window(system_window, strict_features=False)

        # 3. Candidate Telemetry Preparation & Root Cause Ranking
        # Requirement 3: Run root-cause candidate ranking ONLY when an eligible incident
        # and candidate set are available. Do not rank a root cause during healthy conditions
        # simply because the ranker always returns an ordering.
        is_eligible_for_ranking = (
            anom_res.is_anomaly
            and fault_res.predicted_fault != "NORMAL"
            and fault_res.confidence >= 0.65
        )

        if is_eligible_for_ranking:
            cand_tele = candidate_telemetry or {}
            if not cand_tele:
                for s in CANDIDATE_SERVICES:
                    prefix = {
                        "api-gateway": "gw_",
                        "web-service": "web_",
                        "ai-service": "ai_",
                        "postgres": "pg_",
                    }.get(s, "")
                    cand_tele[s] = {
                        "availability": system_window.get(f"{prefix}availability"),
                        "request_rate": system_window.get(f"{prefix}request_rate"),
                        "http_5xx_rate": system_window.get(f"{prefix}http_5xx_rate"),
                        "cpu_utilization": system_window.get(f"{prefix}cpu_utilization"),
                        "process_memory_rss_bytes": system_window.get(f"{prefix}process_memory_rss_bytes"),
                        "trace_span_count": system_window.get(f"{prefix}trace_span_count"),
                        "error_log_count": system_window.get(f"{prefix}error_log_count"),
                    }

            rc_res = self.root_cause_ranker.rank_window(cand_tele, system_window)
            top1_root_cause = rc_res.top1_candidate
            ranked_candidates = rc_res.ranked_candidates
            candidate_scores = rc_res.candidate_scores
            ranker_confidence_margin = rc_res.confidence_margin
        else:
            top1_root_cause = "NONE"
            ranked_candidates = []
            candidate_scores = {s: 0.0 for s in CANDIDATE_SERVICES}
            ranker_confidence_margin = 0.0

        # 4. Consistency & Contradiction Auditing
        # Rule A: If detector says nominal (not anomaly), but classifier claims severe outage with high confidence
        if not anom_res.is_anomaly and fault_res.predicted_fault != "NORMAL" and fault_res.confidence > 0.85:
            contradictions.append(
                f"Contradiction: Anomaly detector reports normal baseline, but classifier reports {fault_res.predicted_fault} with {fault_res.confidence:.2f} confidence."
            )

        # Rule B: If classifier predicts DATABASE_UNAVAILABLE, root cause must be postgres or web-service (connection pool)
        if fault_res.predicted_fault == "DATABASE_UNAVAILABLE" and is_eligible_for_ranking:
            if top1_root_cause not in ["postgres", "web-service"]:
                contradictions.append(
                    f"Contradiction: Fault diagnosed as DATABASE_UNAVAILABLE, but root-cause ranker assigned top-1 to {top1_root_cause}."
                )

        # Rule C: If classifier predicts SERVICE_CRASH, root cause should be web-service or ai-service
        if fault_res.predicted_fault == "SERVICE_CRASH" and is_eligible_for_ranking:
            if top1_root_cause not in ["web-service", "ai-service", "api-gateway"]:
                contradictions.append(
                    f"Contradiction: Fault diagnosed as SERVICE_CRASH, but root-cause ranker assigned top-1 to {top1_root_cause}."
                )

        # Rule D: PostgreSQL prediction without direct database failure evidence
        pg_avail_raw = system_window.get("pg_availability")
        pg_err_val = float(system_window.get("pg_error_log_count") or 0.0)
        web_avail_raw = system_window.get("web_availability")
        if anom_res.is_anomaly and (fault_res.predicted_fault == "DATABASE_UNAVAILABLE" or top1_root_cause == "postgres"):
            pg_up = pg_avail_raw is not None and float(pg_avail_raw) >= 1.0
            if pg_err_val == 0.0 and (pg_avail_raw is None or pg_up):
                diagnostic_warnings.append(
                    f"Insufficient direct PostgreSQL failure evidence: models predicted '{fault_res.predicted_fault}' "
                    f"and ranked '{top1_root_cause}' #1 while pg_availability={pg_avail_raw if pg_avail_raw is not None else 'UNOBSERVED'} "
                    f"and pg_error_log_count=0.0 ({len(telemetry_gaps)} features imputed). Treat diagnosis as an unconfirmed hypothesis."
                )
                if pg_up and web_avail_raw is not None and float(web_avail_raw) == 0.0:
                    contradictions.append(
                        "Contradiction: Models predicted DATABASE_UNAVAILABLE and ranked 'postgres' first, "
                        "but PostgreSQL availability is 1.0 with 0 PostgreSQL error logs while web_availability=0.0."
                    )

        if telemetry_gaps:
            diagnostic_warnings.append(
                f"{len(telemetry_gaps)} of {len(self.anomaly_detector.feature_columns)} model input features were missing and imputed."
            )

        is_contradictory = len(contradictions) > 0
        if is_contradictory:
            epistemic_status = "CONTRADICTED_HYPOTHESIS"
        elif diagnostic_warnings:
            epistemic_status = "HYPOTHESIS_WITH_WARNINGS"
        else:
            epistemic_status = "HYPOTHESIS"

        return IncidentInferenceSummary(
            timestamp_utc=now_utc,
            is_anomaly=anom_res.is_anomaly,
            anomaly_score=anom_res.anomaly_score,
            anomaly_threshold=anom_res.threshold,
            detector_version=self.anomaly_metadata.get("model_version", "v1.0.0"),
            predicted_fault=fault_res.predicted_fault,
            fault_confidence=fault_res.confidence,
            fault_probabilities=fault_res.probabilities,
            classifier_version=self.fault_metadata.get("model_version", "v1.0.0"),
            top1_root_cause=top1_root_cause,
            ranked_candidates=ranked_candidates,
            candidate_scores=candidate_scores,
            ranker_confidence_margin=ranker_confidence_margin,
            ranker_version=self.rc_metadata.get("model_version", "v1.0.0"),
            is_contradictory=is_contradictory,
            contradiction_reasons=contradictions,
            evidence_signals=evidence_signals,
            telemetry_gaps=telemetry_gaps,
            diagnostic_warnings=diagnostic_warnings,
            diagnosis_epistemic_status=epistemic_status,
        )
