import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
try:
    from prometheus_fastapi_instrumentator import Instrumentator
except ImportError:
    Instrumentator = None

try:
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    OTEL_AVAILABLE = True
except ImportError:
    OTEL_AVAILABLE = False

# ==============================================================================
# OpenTelemetry Distributed Tracing Initialization
# ==============================================================================
tracer_provider = None
otel_disabled = os.getenv("OTEL_SDK_DISABLED", "").lower() in ("true", "1") or os.getenv("PYTEST_CURRENT_TEST") is not None
if OTEL_AVAILABLE and not otel_disabled:
    service_name = os.getenv("OTEL_SERVICE_NAME", "ai-service")
    otlp_endpoint = os.getenv(
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT",
        os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel-collector:4318/v1/traces"),
    )
    resource = Resource.create({"service.name": service_name})
    tracer_provider = TracerProvider(resource=resource)
    span_processor = BatchSpanProcessor(OTLPSpanExporter(endpoint=otlp_endpoint))
    tracer_provider.add_span_processor(span_processor)
    trace.set_tracer_provider(tracer_provider)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    # Flush and clean up tracer provider on service termination
    if tracer_provider is not None:
        tracer_provider.shutdown()


app = FastAPI(
    title="AutoHeal AI Service",
    description="AI-based fault diagnosis and recovery service",
    version="1.0.0",
    lifespan=lifespan,
)

if OTEL_AVAILABLE and tracer_provider is not None:
    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=tracer_provider,
        excluded_urls="metrics",
    )

# ==============================================================================
# Prometheus Metrics Instrumentation
# ==============================================================================
if Instrumentator is not None:
    Instrumentator(
        should_group_status_codes=False,
        should_ignore_untemplated=True,
        excluded_handlers=["/metrics"],
    ).instrument(app).expose(app, endpoint="/metrics")
else:
    @app.get("/metrics")
    def metrics_fallback():
        return "# HELP ai_service_up Status of AI Service\n# TYPE ai_service_up gauge\nai_service_up 1\n"


from pathlib import Path
import sys
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

# Ensure repo root is on Python path for internal modules
base_dir = Path(__file__).resolve().parent
default_repo_root = base_dir if (base_dir / "recovery_controller").exists() else base_dir.parent
repo_root = Path(os.getenv("AUTOHEAL_REPO_ROOT", str(default_repo_root)))
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from recovery_controller.orchestrator import ModelOrchestrator, IncidentInferenceSummary

_orchestrator: Optional[ModelOrchestrator] = None


def get_orchestrator() -> ModelOrchestrator:
    """Lazy-load and cache the verified production multi-model orchestrator."""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = ModelOrchestrator(repo_root=repo_root)
    return _orchestrator


# ==============================================================================
# DOCX Section 7: API Schemas for Diagnosis
# ==============================================================================


class DiagnosisRequest(BaseModel):
    schema_version: str = "1.0"
    incident_id: Optional[str] = None
    window_end_utc: Optional[str] = None
    telemetry_window: Optional[Dict[str, Any]] = None
    service_features: Optional[Dict[str, Dict[str, Any]]] = None
    dependency_edges: Optional[List[Dict[str, Any]]] = None
    deployment_context: Optional[Dict[str, Any]] = None
    candidate_telemetry: Optional[Dict[str, Dict[str, Any]]] = None


class AnomalyDetail(BaseModel):
    detected: bool
    score: float
    threshold: float


class FaultCandidate(BaseModel):
    fault_type: str
    score: float


class RootCauseCandidate(BaseModel):
    service: str
    rank: int
    score: float
    evidence_ids: List[str] = Field(default_factory=list)


class DiagnosticIntegrityDetail(BaseModel):
    is_contradictory: bool
    contradiction_reasons: List[str] = Field(default_factory=list)
    evidence_signals: List[str] = Field(default_factory=list)
    telemetry_gaps: List[str] = Field(default_factory=list)


class DiagnosisResponse(BaseModel):
    schema_version: str = "1.0"
    incident_id: Optional[str] = None
    model_version: str
    anomaly: AnomalyDetail
    fault_candidates: List[FaultCandidate]
    root_cause_candidates: List[RootCauseCandidate]
    top1_root_cause: str
    abstain: bool
    decision_note: str
    diagnostic_integrity: DiagnosticIntegrityDetail


@app.get("/health")
def health():
    return {
        "service": "ai-service",
        "status": "UP",
    }


@app.post("/v1/diagnosis/predict", response_model=DiagnosisResponse)
def predict_diagnosis(request: DiagnosisRequest) -> DiagnosisResponse:
    """Execute end-to-end multi-model inference pipeline (DOCX Section 7.1-7.3).
    
    Scores telemetry window, identifies anomalies, classifies fault candidate,
    ranks root causes, and audits diagnostic integrity.
    """
    orch = get_orchestrator()

    # 1. Reconcile telemetry window: accept flat telemetry_window or nested service_features
    telemetry: Dict[str, Any] = {}
    if request.telemetry_window:
        telemetry.update(request.telemetry_window)
    elif request.service_features:
        # Flatten service_features dictionary to standard telemetry schema
        service_prefix_map = {
            "api-gateway": "gw_",
            "gateway": "gw_",
            "web-service": "web_",
            "order-service": "web_",  # DOCX example mapping
            "ai-service": "ai_",
            "postgres": "pg_",
            "database": "pg_",
        }
        for svc_name, feats in request.service_features.items():
            prefix = service_prefix_map.get(svc_name, f"{svc_name}_")
            for k, v in feats.items():
                col_name = f"{prefix}{k}"
                telemetry[col_name] = v

    # 2. Run multi-model diagnostic inference
    summary: IncidentInferenceSummary = orch.diagnose_window(
        system_window=telemetry,
        candidate_telemetry=request.candidate_telemetry,
    )

    # 3. Determine whether to abstain
    # Abstain when conditions are nominal, or when diagnostic evidence is contradictory,
    # or when fault confidence is below acceptable safety threshold (< 0.65).
    abstain = False
    decision_notes: List[str] = []

    if not summary.is_anomaly or summary.predicted_fault == "NORMAL":
        abstain = True
        decision_notes.append("System operating within nominal telemetry baseline.")
    elif summary.is_contradictory:
        abstain = True
        decision_notes.append(f"Contradictory diagnostic signals: {'; '.join(summary.contradiction_reasons)}")
    elif summary.fault_confidence < 0.65:
        abstain = True
        decision_notes.append(
            f"Low classification confidence ({summary.fault_confidence:.2f} < 0.65) for {summary.predicted_fault}."
        )
    else:
        decision_notes.append(
            f"Diagnosed {summary.predicted_fault} with confidence {summary.fault_confidence:.2f}. "
            f"Top root cause identified as '{summary.top1_root_cause}'."
        )

    # 4. Format fault candidates and root cause candidates
    fault_candidates = [
        FaultCandidate(fault_type=k, score=round(float(v), 4))
        for k, v in sorted(summary.fault_probabilities.items(), key=lambda x: x[1], reverse=True)
    ]

    root_cause_candidates = [
        RootCauseCandidate(
            service=svc,
            rank=idx + 1,
            score=round(float(summary.candidate_scores.get(svc, 0.0)), 4),
            evidence_ids=[f"ev-{svc[:3]}-{idx+1}"],
        )
        for idx, svc in enumerate(summary.ranked_candidates)
    ]

    return DiagnosisResponse(
        schema_version="1.0",
        incident_id=request.incident_id,
        model_version=summary.classifier_version,
        anomaly=AnomalyDetail(
            detected=summary.is_anomaly,
            score=round(summary.anomaly_score, 4),
            threshold=round(summary.anomaly_threshold, 4),
        ),
        fault_candidates=fault_candidates,
        root_cause_candidates=root_cause_candidates,
        top1_root_cause=summary.top1_root_cause,
        abstain=abstain,
        decision_note="; ".join(decision_notes),
        diagnostic_integrity=DiagnosticIntegrityDetail(
            is_contradictory=summary.is_contradictory,
            contradiction_reasons=summary.contradiction_reasons,
            evidence_signals=summary.evidence_signals,
            telemetry_gaps=summary.telemetry_gaps,
        ),
    )


# ==============================================================================
# Operator Recovery Controller API Mount (DOCX Section 7)
# ==============================================================================
try:
    from recovery_controller.api import app as operator_api_app
    app.mount("", operator_api_app)
except Exception:
    pass


