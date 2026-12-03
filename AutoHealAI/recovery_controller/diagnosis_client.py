"""Diagnosis Client for AutoHeal AI Recovery Controller (Phase 19).

Provides robust, contract-validated communication between the Recovery Controller
and the Python Diagnosis Service (DOCX Section 7.1-7.3).
Handles network timeouts, HTTP 503s, schema validation, and fallback abstention.
"""

from __future__ import annotations

import datetime
import json
import logging
from typing import Any, Dict, List, Optional
import requests

logger = logging.getLogger("autoheal.diagnosis_client")


class DiagnosisServiceError(Exception):
    """Raised when diagnosis service encounters an unrecoverable protocol error."""
    pass


class DiagnosisClient:
    """Client for invoking the AutoHeal AI Diagnosis Service."""

    def __init__(
        self,
        service_url: str = "http://localhost:8000",
        timeout_seconds: float = 5.0,
        direct_app: Optional[Any] = None,
    ) -> None:
        self.service_url = service_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.direct_app = direct_app

    def predict(
        self,
        telemetry_window: Optional[Dict[str, Any]] = None,
        incident_id: Optional[str] = None,
        service_features: Optional[Dict[str, Dict[str, Any]]] = None,
        candidate_telemetry: Optional[Dict[str, Dict[str, Any]]] = None,
        dependency_edges: Optional[List[Dict[str, Any]]] = None,
        deployment_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Send diagnostic inference request to diagnosis service.

        Falls back closed (abstain=True) if service is unavailable, times out,
        or returns invalid/malformed response.
        """
        payload: Dict[str, Any] = {
            "schema_version": "1.0",
            "incident_id": incident_id or f"inc-{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d%H%M%S')}",
            "window_end_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "telemetry_window": telemetry_window or {},
            "service_features": service_features,
            "candidate_telemetry": candidate_telemetry,
            "dependency_edges": dependency_edges or [],
            "deployment_context": deployment_context or {},
        }

        # 1. Direct in-memory ASGI app execution (when configured for testing/co-located)
        if self.direct_app is not None:
            return self._call_direct_asgi(payload)

        # 2. HTTP call to external diagnosis service
        endpoint = f"{self.service_url}/v1/diagnosis/predict"
        try:
            resp = requests.post(
                endpoint,
                json=payload,
                timeout=self.timeout_seconds,
                headers={"Content-Type": "application/json"},
            )
            if resp.status_code == 200:
                data = resp.json()
                self._validate_response_schema(data)
                return data
            elif resp.status_code == 503:
                logger.warning("Diagnosis service returned 503 Service Unavailable.")
                return self._build_abstain_response(
                    incident_id=payload["incident_id"],
                    reason="Diagnosis service returned 503 Service Unavailable; failing closed.",
                    status="SERVICE_UNAVAILABLE",
                )
            else:
                logger.warning("Diagnosis service error: status=%d, body=%s", resp.status_code, resp.text)
                return self._build_abstain_response(
                    incident_id=payload["incident_id"],
                    reason=f"Diagnosis service returned HTTP {resp.status_code}; failing closed.",
                    status="HTTP_ERROR",
                )
        except requests.exceptions.Timeout:
            logger.warning("Diagnosis service request timed out after %.1fs", self.timeout_seconds)
            return self._build_abstain_response(
                incident_id=payload["incident_id"],
                reason=f"Diagnosis service timed out after {self.timeout_seconds}s; failing closed.",
                status="TIMEOUT",
            )
        except requests.exceptions.ConnectionError as exc:
            logger.warning("Diagnosis service connection error: %s", exc)
            return self._build_abstain_response(
                incident_id=payload["incident_id"],
                reason=f"Diagnosis service unreachable ({exc.__class__.__name__}); failing closed.",
                status="CONNECTION_ERROR",
            )
        except Exception as exc:
            logger.error("Unexpected error contacting diagnosis service: %s", exc)
            return self._build_abstain_response(
                incident_id=payload["incident_id"],
                reason=f"Unexpected error: {str(exc)}; failing closed.",
                status="UNEXPECTED_ERROR",
            )

    def _call_direct_asgi(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Execute request directly against ASGI app or internal handler without socket overhead."""
        try:
            from main import DiagnosisRequest, predict_diagnosis
            req = DiagnosisRequest(
                schema_version=payload.get("schema_version", "1.0"),
                incident_id=payload.get("incident_id"),
                window_end_utc=payload.get("window_end_utc"),
                telemetry_window=payload.get("telemetry_window"),
                service_features=payload.get("service_features"),
                candidate_telemetry=payload.get("candidate_telemetry"),
                dependency_edges=payload.get("dependency_edges"),
                deployment_context=payload.get("deployment_context"),
            )
            resp = predict_diagnosis(req)
            data = resp.model_dump() if hasattr(resp, "model_dump") else resp.dict()
            self._validate_response_schema(data)
            return data
        except Exception as exc:
            return self._build_abstain_response(
                incident_id=payload.get("incident_id"),
                reason=f"Direct app execution error: {str(exc)}",
                status="DIRECT_APP_ERROR",
            )

    @staticmethod
    def _validate_response_schema(data: Dict[str, Any]) -> None:
        """Validate critical fields in diagnosis response contract."""
        required = ["schema_version", "anomaly", "fault_candidates", "root_cause_candidates", "abstain"]
        missing = [f for f in required if f not in data]
        if missing:
            raise DiagnosisServiceError(f"Malformed diagnosis response: missing fields {missing}")

    @staticmethod
    def _build_abstain_response(
        incident_id: Optional[str],
        reason: str,
        status: str = "SAFE_ABSTAIN",
    ) -> Dict[str, Any]:
        """Construct fail-closed safe abstention response."""
        return {
            "schema_version": "1.0",
            "incident_id": incident_id,
            "model_version": "fallback-safe",
            "anomaly": {
                "detected": False,
                "score": 0.0,
                "threshold": 0.5,
            },
            "fault_candidates": [
                {"fault_type": "NORMAL", "score": 1.0},
            ],
            "root_cause_candidates": [],
            "top1_root_cause": "NONE",
            "abstain": True,
            "decision_note": reason,
            "diagnostic_integrity": {
                "is_contradictory": False,
                "contradiction_reasons": [],
                "evidence_signals": [],
                "telemetry_gaps": ["ALL_SIGNALS_UNAVAILABLE"],
            },
            "client_status": status,
        }
