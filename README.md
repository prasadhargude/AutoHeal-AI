# AutoHeal AI
**Autonomous Web Application Recovery System Using AI-Based Fault Diagnosis**

[![Architecture: Microservices](https://img.shields.io/badge/Architecture-Microservices-blue.svg)](#architecture-overview)
[![Docker: Compose v2](https://img.shields.io/badge/Docker-Compose%20v2-2496ED.svg?logo=docker&logoColor=white)](#quick-start--docker-compose-established-development-path)
[![Telemetry: OpenTelemetry](https://img.shields.io/badge/Telemetry-OpenTelemetry-F5A800.svg?logo=opentelemetry&logoColor=white)](#observability--telemetry-stack)
[![Metrics: Prometheus](https://img.shields.io/badge/Metrics-Prometheus-E6522C.svg?logo=prometheus&logoColor=white)](#observability--telemetry-stack)
[![Tracing: Tempo](https://img.shields.io/badge/Tracing-Grafana%20Tempo-F46800.svg?logo=grafana&logoColor=white)](#observability--telemetry-stack)
[![Database: PostgreSQL 16](https://img.shields.io/badge/Database-PostgreSQL%2016-336791.svg?logo=postgresql&logoColor=white)](#core-services)
[![Tests: 471 Passing](https://img.shields.io/badge/Tests-471%20Passed-brightgreen.svg)](#9-automated-testing--validation)

---

## 1. Project Description & Mission

**AutoHeal AI** is an autonomous self-healing microservice platform designed for high-availability distributed systems. Modern cloud architectures frequently experience transient faults: database connection pool exhaustion, cascading downstream timeouts, unhandled process crashes, memory pressure, and CPU throttling. Traditional incident resolution requires human Site Reliability Engineers (SREs) to inspect logs, correlate metrics, and execute runbooks—resulting in prolonged Mean Time to Recovery (MTTR) and service downtime.

AutoHeal AI implements an autonomous closed loop:
$$\text{Detect} \longrightarrow \text{Diagnose} \longrightarrow \text{Policy Gate} \longrightarrow \text{Execute Remediation} \longrightarrow \text{Verify} \longrightarrow \text{Audit}$$

1. **High-Frequency Observability**: 5-second interval Prometheus metrics and sliding aggregation windows continuously monitor system state.
2. **AI-Driven Multi-Model Diagnosis**: 
   - *Anomaly Detection:* Unsupervised Isolation Forest ($F_1 = 0.6271$) detects non-nominal performance deviations.
   - *Fault Classification:* Supervised Random Forest ($93.18\%$ accuracy, Macro $F_1 = 0.8977$) classifies root fault types (`DATABASE_UNAVAILABLE`, `SERVICE_CRASH`, `NORMAL`).
   - *Root-Cause Candidate Ranking:* Graph dependency-aware contextual ranker ($94.12\%$ Top-1 accuracy, $0.9706$ MRR) pinpoints the root offending microservice.
3. **Deterministic Safety Gating**: Strict deterministic policy rules prevent unsafe actions (in test runs, 0/10 unallowlisted targets were dispatched), enforcing a target allowlist, a 60-second cooldown gate against flapping, retry limits ($\le 2$), and a fail-closed emergency interlock.
4. **Post-Action Verification**: Multi-sample polling requires 3 consecutive healthy samples before declaring incident resolution.
5. **Audit Trail & Persistence**: Runtime controller incident history is persisted to an append-only JSONL log (`data/incident_knowledge_base.jsonl`) with in-memory lookup cache, while PostgreSQL relational tables are provisioned via Flyway migrations V1–V3 for application services and planned DB synchronization.

> [!WARNING]
> **LAB ENVIRONMENT SAFETY MANDATE:** Fault injection and autonomous recovery actuators are strictly intended for designated isolated laboratory environments. Live cluster mutation is disabled by default (`dry_run=True`); never run chaos tests against shared or production infrastructure.

---

## 2. Multi-Phase Roadmap Status

| Phase | Title | Focus & Scope | Status |
| :---: | :--- | :--- | :---: |
| **Phase 1** | Application Foundation | Multi-runtime baseline: Express Gateway, Spring Boot Web Service, FastAPI AI Service, React UI. | ✅ Completed |
| **Phase 2** | Containerization & DB | Docker multi-stage builds, Compose orchestration, PostgreSQL 16, Flyway migrations. | ✅ Completed |
| **Phase 3** | Industry-Grade Observability | OpenTelemetry SDKs, W3C traceparent propagation, OTel Collector, Tempo, Prometheus, Grafana. | ✅ Completed |
| **Phase 4** | Fault Injection & Datasets | Bounded fault adapters, 140 experiment campaigns, leakage-free 70/15/15 episode split. | ✅ Completed |
| **Phase 5** | AI Model Development | Isolation Forest, Random Forest Classifier, Graph Root Cause Ranker, Model Card. | ✅ Completed |
| **Phase 6–17** | Recovery Controller & Audit | State machine, safety gates, verifier, emergency interlock, operator REST API, audit logs. | ✅ Completed |
| **Phase 18** | Kubernetes Manifests | Rendered K8s manifests (`k8s/`). Cluster deployment pending authorization. | ⚠️ Manifests Verified |
| **Phase 19** | Integration & Reliability | 40 integration & safety tests, earlier baseline suite (`369` tests), research evaluation. | ✅ Completed |
| **Phase 20** | SRE Operations Platform, Demo & Handover | 10-section React 19 UI, Express 5 gateway, PostgreSQL permanent target protection, PDF Reports Center, **`471` tests passing**, 6m11s demonstration video, `v1.0.0-final` tag on consolidated `main`. | ⚠️ Partially Complete *(Live Minikube pending)* |

*Note on Kubernetes/Minikube:* Docker Compose is the established and verified development and demonstration path. Kubernetes manifests (`k8s/`) render cleanly via `kubectl kustomize`, but live Minikube cluster deployment remains pending explicit external cluster authorization.

---

## 3. Architecture & Core Services

```
                                  [ Operator / Web Browser ]
                                              │
                                              ▼ HTTP :80
                                   ┌──────────────────────┐
                                   │   autoheal-frontend  │
                                   │ (React / Nginx 1.27) │
                                   └──────────┬───────────┘
                                              │ /api/*
                                              ▼ HTTP :3000
         ┌────────────────────────────────────────────────────────────────────────┐
         │                          autoheal-api-gateway                          │
         │        (Express 5 / Node.js 20 / prom-client / OpenTelemetry SDK)      │
         └───────────────┬────────────────────────────────────────┬───────────────┘
                         │ W3C traceparent (:8080)                │ W3C traceparent (:8000)
                         ▼                                        ▼
         ┌───────────────────────────────┐        ┌───────────────────────────────┐
         │      autoheal-web-service     │        │      autoheal-ai-service      │
         │   (Spring Boot 4 / Java 21)   │        │     (FastAPI / Python 3.12)   │
         │    Micrometer Tracing Bridge  │        │   FastAPIInstrumentor + OTLP  │
         └───────────────┬───────────────┘        └───────────────┬───────────────┘
                         │ SQL (:5432)                            │
                         ▼                                        ▼
         ┌───────────────────────────────┐        ┌───────────────────────────────┐
         │      autoheal-postgres        │        │      Recovery Controller      │
         │         (PostgreSQL 16)       │◀───────│  (Policy Gate & Interlock)    │
         └───────────────────────────────┘        └───────────────────────────────┘
```

| Service | Runtime / Technology | Published Port | Internal Port | Health / Status Endpoint |
|---|---|---|---|---|
| `autoheal-frontend` | React 19 / Nginx 1.27 | `80` | `80` | `http://localhost/` |
| `autoheal-api-gateway` | Node.js 20 / Express 5 | `3000` | `3000` | `http://localhost:3000/health` |
| `autoheal-web-service` | Java 21 / Spring Boot 4 | `8080` | `8080` | `http://localhost:8080/actuator/health` |
| `autoheal-ai-service` | Python 3.12 / FastAPI | `8000` | `8000` | `http://localhost:8000/health` |
| `autoheal-postgres` | PostgreSQL 16 | `5432` | `5432` | `pg_isready -U autoheal_user` |
| `prometheus` | Prometheus v2.51.0 | `9090` | `9090` | `http://localhost:9090/-/healthy` |
| `tempo` | Grafana Tempo v2.4.1 | `3200` | `3200` | `http://localhost:3200/ready` |
| `grafana` | Grafana v10.4.1 | `3001` | `3000` | `http://localhost:3001/api/health` |
| `otel-collector` | OpenTelemetry Collector Core | `4317` (gRPC), `4318` (HTTP) | `4317`, `4318` | `http://localhost:13133/` |

---

## 4. Prerequisites & Validated Tool Versions

Ensure the following tools are installed on your host machine:

| Prerequisite | Minimum Required Version | Validated Version | Verification Command |
|---|---|---|---|
| **Operating System** | Windows 10/11, Ubuntu 22.04+, or macOS 13+ | Windows 11 x86_64 | `systeminfo` or `uname -a` |
| **Python** | 3.10+ | 3.12.10 | `python --version` |
| **Node.js** | 18.x+ | 20.18.0 | `node --version` |
| **Java JDK** | 21+ | OpenJDK 21.0.2 | `java -version` |
| **Docker Engine** | 24.0+ | Docker Desktop 26.1+ | `docker --version` |
| **Docker Compose**| v2.20+ | v2.27.0 | `docker compose version` |
| **Git** | 2.30+ | 2.45+ | `git --version` |

---

## 5. Environment Configuration

1. In the `AutoHealAI/` directory, copy the template `.env.example` to create `.env`:
   ```bash
   cd AutoHealAI
   cp .env.example .env
   # Or on Windows PowerShell:
   Copy-Item .env.example .env
   ```
2. Safe Default Configuration (already set in `.env.example`):
   ```env
   POSTGRES_DB=autoheal
   POSTGRES_USER=autoheal_user
   POSTGRES_PASSWORD=autoheal_secure_pass_2026
   DB_HOST=postgres
   DB_PORT=5432
   GATEWAY_PORT=3000
   WEB_SERVICE_URL=http://web-service:8080
   AI_SERVICE_URL=http://ai-service:8000
   WEB_SERVICE_PORT=8080
   AI_SERVICE_PORT=8000
   FRONTEND_PORT=80
   PROMETHEUS_PORT=9090
   GRAFANA_PORT=3001
   GRAFANA_ADMIN_USER=admin
   GRAFANA_ADMIN_PASSWORD=admin
   TEMPO_PORT=3200
   OTEL_COLLECTOR_GRPC_PORT=4317
   OTEL_COLLECTOR_HTTP_PORT=4318
   ```
> [!IMPORTANT]
> Never commit `.env` or production credentials to Git. `.env` is ignored in `.gitignore`.

---

## 6. Initial Setup & Dependency Installation

### Step 1: Install Python Dependencies
From the repository root:
```bash
python -m pip install --upgrade pip
pip install -r AutoHealAI/ai-service/requirements.txt
pip install pydantic fastapi scikit-learn scipy numpy psutil pyyaml requests httpx python-docx pytest
```

### Step 2: Model and Dataset Artifact Verification
Verify that the model artifacts and datasets are intact:
```bash
# Verify model integrity (SHA-256 checks against manifest)
python -c "import sys; sys.path.insert(0, 'AutoHealAI'); from recovery_controller.model_integrity import verify_model_artifacts; print('Models valid:', verify_model_artifacts())"
```
Output:
```
Models valid: True
```

---

## 7. Starting the Supported Local Environment (Docker Compose)

Docker Compose is the verified runtime environment. For full sequenced commands and troubleshooting, see [`AutoHealAI/HOW_TO_RUN.md`](AutoHealAI/HOW_TO_RUN.md).

### One-Click Startup (Windows)
```powershell
.\start-autoheal.bat
```

### Launch All Services Manually (Sequenced)
```bash
cd AutoHealAI
docker compose build web-service ai-service api-gateway frontend
docker compose up -d --wait postgres
docker compose up --exit-code-from flyway flyway
docker compose up -d --wait web-service ai-service
docker compose up -d --wait --remove-orphans api-gateway frontend
docker compose up -d tempo otel-collector
docker compose up -d --wait prometheus grafana
```

### Check Service Health & Readiness
Wait ~30 seconds for Spring Boot and PostgreSQL initialization, then verify:
```bash
# 1. Check container status
docker compose ps

# 2. Check Gateway health
curl -s http://localhost:3000/health
# Response: {"status":"UP","services":{"web":"UP","ai":"UP"}}

# 3. Check Spring Boot Web Service
curl -s http://localhost:8080/actuator/health
# Response: {"status":"UP"}

# 4. Check AI Diagnostic Service
curl -s http://localhost:8000/health
# Response: {"service":"ai-service","status":"UP"}

# 5. Check Operator Control API
curl -s http://localhost:8000/api/health
# Response: {"service":"recovery-controller","status":"UP","dry_run":true}
```

---

## 8. Reproducible Demonstration Scenario (Safe Dry-Run Mode)

You can trigger a controlled incident workflow without mutating your live environment:

### Step 1: Run End-to-End Incident Workflow Demonstration (Safe Dry-Run Mode)
```bash
python AutoHealAI/scripts/demonstrate_controlled_scenario.py
```
*Note:* The demonstration executes strictly in non-mutating dry-run mode (`dry_run=True`). All post-remediation observations are explicitly labeled as synthetic simulation fixtures to test verification and cooldown transitions without modifying host containers or real infrastructure.

Or execute the automated integration test directly:
```bash
python -m pytest AutoHealAI/tests/integration/test_phase_19_end_to_end_workflow.py -v
```

### Step 2: Inspect Diagnosis Evidence and Safety Gating
Query the Operator Control API to inspect the persisted incident:
```bash
# In Python / cURL:
python -c "import sys; sys.path.insert(0, 'AutoHealAI'); from recovery_controller.knowledge_base import IncidentKnowledgeBase; kb = IncidentKnowledgeBase(); print('Incidents recorded:', len(kb.list_incidents())); print('Recent:', kb.list_incidents(limit=1))"
```

### Step 3: Trigger Model Inference on Simulated Anomaly
```bash
python -c "import sys; sys.path.insert(0, 'AutoHealAI'); from recovery_controller.orchestrator import ModelOrchestrator; orch = ModelOrchestrator(); summary = orch.diagnose_window({'gw_availability': 1.0, 'web_availability': 0.0, 'web_http_5xx_rate': 0.95}); print('Anomaly:', summary.is_anomaly); print('Fault:', summary.predicted_fault); print('Root Cause:', summary.top1_root_cause); print('Confidence:', summary.fault_confidence)"
```
Expected output:
```
Anomaly: True
Fault: DATABASE_UNAVAILABLE
Root Cause: postgres
Confidence: 0.825
```

---

## 9. Automated Testing & Validation

The test suite covers unit contracts, integration workflows, safety/resilience invariants, knowledge-base persistence, and fixture compatibility.

```bash
# Run all repository tests (verified acceptance count: 471 passed, 0 failed)
cd AutoHealAI
OPENBLAS_NUM_THREADS=1 PYTHONPATH=. python -m pytest tests/ -q --tb=short

# Run dedicated Phase 19 integration and safety suite
python -m pytest tests/unit/test_phase_19_contracts.py tests/integration/test_phase_19_end_to_end_workflow.py tests/safety/test_phase_19_safety_resilience.py tests/unit/test_knowledge_base_persistence.py -v

# Run frontend lint and production build
cd frontend && npm run lint && npm run build
```
Current release verification: **`471 / 471` Python tests pass** (`88.66s`), expanding upon the earlier Phase 19 baseline (`369`) and Phase 20 close-out (`416`) milestones with permanent PostgreSQL target protection, contradiction/hypothesis checks, and Prometheus range-query verification.

---

## 10. Research Evaluation & Experiment Reproduction

To reproduce the scientific benchmarks from the Phase 19/20 research evaluation:

```bash
cd AutoHealAI

# 1. Run model benchmark and statistical comparison tests
python experiments/run_phase_19_research_evaluation.py

# 2. Run system overhead and latency benchmark
python experiments/measure_system_overhead.py
```

Generated Research Outputs:
- Raw metrics: `AutoHealAI/experiments/results/phase_19_research_evaluation_results.json`
- Markdown tables: `AutoHealAI/experiments/results/phase_19_comparison_tables.md`
- System overhead: `AutoHealAI/experiments/results/system_overhead_measurements.json`

---

## 11. Stopping, Resetting & Cleanup

### Normal Non-Destructive Stop
Stops all running containers while preserving PostgreSQL database volumes and audit logs:
```bash
cd AutoHealAI
docker compose stop
```

### Clean Teardown
Stops containers and removes network bindings:
```bash
docker compose down
```

### Complete Reset (DESTRUCTIVE TO LOCAL DATA)
> [!CAUTION]
> The `-v` flag deletes all PostgreSQL persistent volumes (`autoheal-postgres-data`), dropping all persisted incidents, audit logs, and metrics. Use only when performing a clean reinstall.
```bash
docker compose down -v
```

---

## 12. Troubleshooting & Common Failure Modes

| Issue / Symptom | Probable Root Cause | Resolution |
|---|---|---|
| `Port 5432 / 3000 / 8080 already in use` | A local service (e.g. host Postgres or Node) occupies the port. | Change port mapping in `.env` (e.g. `GATEWAY_PORT=3005`), or stop conflicting host services (`netstat -ano \| findstr 5432`). |
| `ModelIntegrityError: SHA-256 mismatch` | Model joblib artifact in `models/` was modified or corrupted. | Check git status for `models/`; restore from clean repository clone or run `verify_model_artifacts()`. |
| `FastAPI: ModuleNotFoundError: No module named 'recovery_controller'` | `AutoHealAI` directory is not in `PYTHONPATH`. | Run commands with `PYTHONPATH=.` or ensure `sys.path.insert(0, 'AutoHealAI')` is set. |
| `HikariPool connection timeout` | Postgres container still initializing when Spring Boot boots. | Wait 15 seconds; Spring Boot includes retry policies. Check database logs: `docker compose logs postgres`. |
| `Action blocked with reason: Cooldown active` | Policy safety gate prevented rapid-fire execution within the cooldown window (`300s` per-target / `120s` global). | Expected behavior. Wait for the cooldown window to expire before retrying remediation. |
| `403 Protected-target / Unallowlisted target` | Attempted recovery action on permanently protected (`postgres*`, Prometheus, Grafana, Tempo) or unallowlisted service. | Expected guardrail. Only `web-service`, `api-gateway`, and `autoheal-demo-target` are permitted recovery targets; PostgreSQL is permanently protected. |

---

## 13. Documentation Index

- Step-by-Step How to Run Guide: [`AutoHealAI/HOW_TO_RUN.md`](AutoHealAI/HOW_TO_RUN.md) & [`start-autoheal.bat`](start-autoheal.bat)
- Technical Architecture & System Design: [`AutoHealAI/docs/TECHNICAL_ARCHITECTURE.md`](AutoHealAI/docs/TECHNICAL_ARCHITECTURE.md)
- Detailed Architecture & Flow Diagrams: [`docs/diagrams/ARCHITECTURE_DIAGRAMS.md`](AutoHealAI/docs/diagrams/ARCHITECTURE_DIAGRAMS.md)
- Demonstration Script (5–8 minutes): [`docs/demonstration_script.md`](AutoHealAI/docs/demonstration_script.md)
- Release & Handover Checklist: [`docs/release_and_handover_checklist.md`](AutoHealAI/docs/release_and_handover_checklist.md)
- Model Integrity & Version Manifest: [`models/model_integrity_manifest.json`](AutoHealAI/models/model_integrity_manifest.json)
- Full Academic Report (DOCX): [`Documentation/Autonomous_Web_Application_Recovery_System_Using_AI-Based_Fault_Diagnosis.docx`](Documentation/Autonomous_Web_Application_Recovery_System_Using_AI-Based_Fault_Diagnosis.docx)
