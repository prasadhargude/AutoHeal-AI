# AutoHeal AI — Service Topology & Telemetry Architecture Mapping (Phase 18)

This document provides the authoritative, source-backed architectural mapping between the Docker Compose environment, the Kubernetes Minikube lab environment (`autoheal-lab`), the ML diagnostic feature pipeline, and autonomous recovery actions.

---

## 1. Docker Compose to Kubernetes Resource Mapping

| Docker Compose Service | Kubernetes Resource | Kind | Replicas | Ports / Exposure | Health / Readiness Probe | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `postgres` | `postgres` | `Deployment`, `Service` | 1 | `5432` (ClusterIP) | Exec: `pg_isready -U autoheal_user -d autoheal` | Database backend, mounted `emptyDir` in test lab. |
| `web-service` | `web-service` | `Deployment`, `Service` | 2 | `8080` (ClusterIP) | HTTP: `/actuator/health`, `/health` | Spring Boot 4 backend; rolling updates enabled. |
| `ai-service` | `ai-service` | `Deployment`, `Service` | 1 | `8000` (ClusterIP) | HTTP: `/health` | FastAPI ML diagnostic service. |
| `api-gateway` | `api-gateway` | `Deployment`, `Service` | 1 | `3000` (NodePort `:30080`) | HTTP: `/health` | Node.js Express edge gateway. |
| `frontend` | `frontend` | `Deployment`, `Service` | 1 | `80` (ClusterIP) | HTTP: `/nginx-health` | React / Vite UI served via Nginx. |
| `prometheus` | `prometheus` | `Deployment`, `Service`, `ConfigMap` | 1 | `9090` (ClusterIP) | HTTP: `/-/healthy`, `/-/ready` | Metrics ingestion engine scraping application pods. |
| `otel-collector` | *Mapped to Prometheus & App OTLP* | Telemetry Pipeline | - | `4317` (gRPC), `4318` (HTTP) | Internal probe | In-cluster traces forward via OTLP; metrics scraped by Prometheus. |

---

## 2. Fault Scenarios to Kubernetes Remediation Targets

| Fault Scenario ID | Failure Mode | Trigger / Anomaly | Affected Component | Target Deployment | Authorized Recovery Actions |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `FAULT-CPU-01` | High CPU Saturation | CPU utilization > 85% for >= 15s | `web-service` or `ai-service` | `web-service`, `ai-service` | `SCALE_DEPLOYMENT` (bounded [1, 5]), `RESTART_DEPLOYMENT` |
| `FAULT-MEM-02` | Memory Leak / OOMKill | RSS growth > threshold, container restarts | `web-service` or `ai-service` | `web-service`, `ai-service` | `ROLLBACK_DEPLOYMENT` (to known-good revision), `RESTART_DEPLOYMENT` |
| `FAULT-DB-03` | Connection Pool Exhaustion | Active DB connections saturated, timeout spike | `web-service` -> `postgres` | `web-service` | `RESTART_DEPLOYMENT`, `FLUSH_CONNECTION_POOL` |
| `FAULT-CRASH-04` | Service Crash Loop | Pod crash / unhandled exception / 503 errors | `api-gateway` or `web-service` | `web-service`, `api-gateway` | `ROLLBACK_DEPLOYMENT` (to known-good revision), `RESTART_DEPLOYMENT` |
| `FAULT-LATENCY-05` | Gateway Latency Spike | P95 latency > 2000ms, downstream timeout | `api-gateway` | `api-gateway` | `RESTART_DEPLOYMENT`, `CIRCUIT_BREAKER_ISOLATION` |

---

## 3. Metrics, Health Endpoints, and Verification Signals

| Target Service | Metrics Endpoint | Health Endpoint | Verification Signals Evaluated by `RecoveryVerifier` | Verification Thresholds |
| :--- | :--- | :--- | :--- | :--- |
| `api-gateway` | `/metrics` | `/health` | `gw_availability`, `gw_http_5xx_rate`, `gw_latency_p95_ms` | `gw_availability == 1.0`, `gw_http_5xx_rate <= 0.01` |
| `web-service` | `/actuator/prometheus` | `/health`, `/actuator/health` | `web_availability`, `web_http_5xx_rate`, `web_cpu_utilization` | `web_availability == 1.0`, `web_http_5xx_rate <= 0.01` |
| `ai-service` | `/metrics` | `/health` | `ai_availability`, `ai_http_5xx_rate`, `ai_latency_p95_ms` | `ai_availability == 1.0`, `ai_http_5xx_rate <= 0.01` |
| `postgres` | Scraped via exporter / internal | `pg_isready` probe | Pod readiness condition, active connection count | DB connectivity established |

---

## 4. Telemetry and Incident Workflow Dependencies

The incident lifecycle follows a strict pipeline:
1. **Prometheus Telemetry Ingestion**: Ingests metrics from `web-service:8080`, `ai-service:8000`, `api-gateway:3000` into `PrometheusTelemetryAdapter`.
2. **Feature Mapping**: Formats metrics into the canonical 23-feature vector defined in `SYSTEM_FEATURE_COLUMNS`.
3. **ML Diagnosis**: `ModelOrchestrator` diagnoses root cause and recommends a typed action proposal.
4. **Policy & Interlock Evaluation**: `RecoveryPolicyEngine` checks allowed actions, and `EmergencyInterlock` checks safety boundary.
5. **Kubernetes Actuation (`KubernetesExecutionAdapter`)**:
   - Explicit context validation (`--context=minikube`).
   - Strict namespace confinement (`autoheal-lab`).
   - Known-good rollback validation from trusted revisions registry.
   - Bounded scaling (`[1, 5]`).
   - Rollout status monitoring (`kubectl rollout status`).
6. **Application-Level Sustained Verification**:
   - `RecoveryVerifier.verify_polling` confirms multi-sample sustained recovery.
   - Decoupled from rollout exit code: exit code 0 does not constitute recovery if application health remains degraded.
7. **Knowledge Base Persistence**:
   - Results recorded in `IncidentKnowledgeBase` updating action effectiveness strictly from verified outcomes.
