# AutoHeal AI — Architecture and System Flow Diagrams

**System Version:** v1.4.0-ml-ready / Phase 20 Handover  
**Approved Project Title:** Autonomous Web Application Recovery System Using AI-Based Fault Diagnosis  
**Diagram Standard:** Mermaid 10+ (GitHub / IDE renderable)

---

## 1. Overall System Architecture

The following diagram illustrates the active microservices, reverse proxy boundaries, AI diagnosis engine, recovery controller, and observability pipelines.

```mermaid
graph TB
    subgraph ClientLayer ["Client & Ingress Layer"]
        User["Operator / Web Client"]
        BrowserUI["autoheal-frontend<br/>(React 19 / Nginx 1.27)<br/>Port: 80"]
    end

    subgraph EdgeRouting ["Edge Gateway & Routing Boundary"]
        Gateway["autoheal-api-gateway<br/>(Node.js 20 / Express 5)<br/>Port: 3000"]
    end

    subgraph ApplicationCore ["Application Tier & Persistence"]
        WebService["autoheal-web-service<br/>(Spring Boot 4 / Java 21)<br/>Port: 8080"]
        PostgresDB[("autoheal-postgres<br/>(PostgreSQL 16)<br/>Port: 5432")]
    end

    subgraph IntelligencePlane ["Autonomous Intelligence Plane"]
        AIService["autoheal-ai-service<br/>(FastAPI / Python 3.12)<br/>Port: 8000<br/>• Isolation Forest (v1.0.0)<br/>• Random Forest (v1.0.0)<br/>• Dependency Ranker"]
        RecoveryCtrl["Recovery Controller<br/>(Deterministic Policy Engine)<br/>• Security Allowlist<br/>• Cooldown & Flap Gate<br/>• Multi-Sample Verifier"]
    end

    subgraph ObservabilityMesh ["Distributed Observability Mesh"]
        OTel["OpenTelemetry Collector<br/>Ports: 4317 / 4318"]
        Prom["Prometheus TSDB<br/>Port: 9090"]
        Tempo["Grafana Tempo (Traces)<br/>Port: 3200"]
        Grafana["Grafana Dashboards<br/>Port: 3001"]
    end

    User -->|HTTP / SPA| BrowserUI
    BrowserUI -->|Reverse Proxy /api/*| Gateway
    Gateway -->|HTTP + W3C traceparent| WebService
    Gateway -->|Diagnostic Queries| AIService
    WebService -->|HikariCP Connection Pool| PostgresDB

    %% Observability Data Flow
    Gateway -.->|OTLP Traces| OTel
    WebService -.->|OTLP Traces| OTel
    AIService -.->|OTLP Traces| OTel
    OTel -.->|Spans| Tempo
    Prom -.->|Scrape /metrics| Gateway
    Prom -.->|Scrape /actuator/prometheus| WebService
    Prom -.->|Scrape /metrics| AIService
    Grafana -.->|Query Metrics & Traces| Prom
    Grafana -.->|Query Trace Waterfalls| Tempo

    subgraph PersistenceStores ["Runtime Persistence"]
        KBStore[("Runtime JSONL KB &amp; Audit<br/>(data/incident_knowledge_base.jsonl<br/>&amp; JSONL audit logs)")]
    end

    %% Autonomous Self-Healing Closed Loop
    Prom ==>|Telemetry Sliding Windows| AIService
    AIService ==>|Diagnosis & Ranked Root Cause| RecoveryCtrl
    RecoveryCtrl ==>|Gated Dry-Run / Verified Remediation| WebService
    RecoveryCtrl ==>|JSONL Persistence (Aligned w/ PG V1-V3)| KBStore
```

---

## 2. End-to-End Incident Sequence

Chronological lifecycle of a detected incident from fault onset through diagnosis, policy gating, dry-run/remediation execution, post-action verification, and relational persistence.

```mermaid
sequenceDiagram
    autonumber
    participant Injector as Fault / Chaos Injector (Lab Only)
    participant Target as Target Service (e.g., web-service)
    participant Prom as Prometheus / OTel Collector
    participant Orch as ModelOrchestrator (AI Service)
    participant Policy as RecoveryPolicyEngine (Safety Gate)
    participant Exec as RecoveryExecutor (Adapter)
    participant Verifier as MultiSampleVerifier
    participant KB as IncidentKnowledgeBase / PostgreSQL

    Note over Injector,Target: 1. Controlled Outage Triggered in Lab
    Injector->>Target: Inject fault (e.g., SIGTERM crash or DB connection drop)
    Target-->>Target: Availability drops to 0.0, 5xx rate surges

    Note over Target,Prom: 2. High-Frequency Telemetry Ingestion
    Prom->>Target: Scrape health / metrics window (5s granularity)
    Prom->>Orch: Ingest aggregated telemetry window

    Note over Orch: 3. Multi-Model Diagnostic Pipeline
    Orch->>Orch: Step 3a: IsolationForest detects anomaly (score > 0.478)
    Orch->>Orch: Step 3b: RandomForest classifies fault (SERVICE_CRASH, conf=0.87)
    Orch->>Orch: Step 3c: Graph Ranker ranks root cause: web-service (rank=1)
    Orch->>Policy: Dispatch IncidentInferenceSummary

    Note over Policy: 4. Deterministic Safety & Policy Gating
    Policy->>Policy: Check target allowlist (web-service permitted)
    Policy->>Policy: Check fault class (SERVICE_CRASH in SUPPORTED_CLASSES)
    Policy->>Policy: Verify confidence >= 0.65 (actual: 0.87)
    Policy->>Policy: Check 60s target cooldown & flapping counter
    Policy-->>Exec: Approve RESTART_DEPLOYMENT (dry-run default)

    Note over Exec: 5. Safe Execution Boundary
    Exec->>Target: Execute adapter action (Simulated dry-run: infrastructure_mutated=False)
    Exec-->>Verifier: Execution completed (duration_ms, exit_code=0)

    Note over Verifier: 6. Multi-Sample Post-Action Verification
    loop 3 Polling Intervals (t = 2s, 4s, 6s)
        Verifier->>Target: Poll health check & error rate
        Target-->>Verifier: Return sample (HTTP 200, 5xx rate = 0.0)
    end
    Verifier-->>KB: Verification confirmed SUCCESS (3/3 healthy samples)

    Note over KB: 7. Audit Trail & Operator REST API
    KB->>KB: Persist proposal, decision rationale, action, and verification
    KB-->>User: Operator Dashboard retrieves via GET /api/recovery/history
```

---

## 3. Data Flow Architecture

The data flow highlights boundaries between raw telemetry ingestion, inference representations, deterministic policy evaluation, action dispatch, and audit storage.

```mermaid
flowchart LR
    subgraph TelemetryIngestion ["1. Telemetry Ingestion"]
        T1["HTTP Metrics<br/>(Availability, Rates, Latencies)"]
        T2["Process Telemetry<br/>(CPU %, Memory RSS)"]
        T3["Log Counters<br/>(Error, Exception Spans)"]
    end

    subgraph FeatureEngineering ["2. Feature Preprocessing"]
        FE1["Sliding Window Aggregator<br/>(5s Window, Imputation)"]
        FE2["Feature Vector Normalizer<br/>(40 Metric Features)"]
    end

    subgraph DiagnosticModels ["3. Multi-Model Diagnosis"]
        M1["Isolation Forest v1.0.0<br/>(Anomaly Detection: Score > Threshold)"]
        M2["Random Forest v1.0.0<br/>(Fault Classification: Conf >= 0.65)"]
        M3["Graph Context Ranker<br/>(Top-1 Root Cause Identification)"]
    end

    subgraph SafetyPolicy ["4. Deterministic Policy Gate"]
        G1{"Target in<br/>Allowlist?"}
        G2{"Confidence<br/>>= 0.65?"}
        G3{"Cooldown<br/>> 60s & Retries < 2?"}
        G4{"Contradictory<br/>Evidence?"}
    end

    subgraph ExecutionPlane ["5. Execution Boundary"]
        E1["Simulated Adapter<br/>(Dry-Run, Zero Mutation)"]
        E2["Docker Adapter<br/>(Lab Container Restart)"]
        E3["K8s Adapter<br/>(Rollout Restart Manifest)"]
    end

    subgraph VerificationAudit ["6. Verification & Persistence"]
        V1["Multi-Sample Polling<br/>(3 Healthy Checks)"]
        DB[("Runtime JSONL KB &amp; Audit Logs<br/>(Aligned with PostgreSQL V1-V3<br/>fault_events / recovery_actions schema)")]
    end

    T1 & T2 & T3 --> FE1 --> FE2
    FE2 --> M1 --> M2 --> M3
    M3 --> G1
    G1 -- No --> Block["Block & Abstain"]
    G1 -- Yes --> G2
    G2 -- No --> Block
    G2 -- Yes --> G3
    G3 -- No --> FlapBlock["Block (Cooldown / Flap)"]
    G3 -- Yes --> G4
    G4 -- Yes --> Block
    G4 -- No --> Approve["Policy Approved"]
    Approve --> E1
    E1 --> V1 --> DB
    Block --> DB
```

---

## 4. PostgreSQL Entity-Relationship Diagram (ERD)

Derived directly from `database/migrations/V1__initial_schema.sql` and the operational knowledge base.

```mermaid
erDiagram
    SERVICES ||--o{ HEALTH_CHECKS : "monitored by"
    SERVICES ||--o{ FAULT_EVENTS : "experiences"
    FAULT_EVENTS ||--o{ RECOVERY_ACTIONS : "triggers"
    SERVICES ||--o{ AUDIT_LOGS : "audited under"

    SERVICES {
        uuid id PK "gen_random_uuid()"
        varchar_64 name UK "Unique identifier (e.g. web-service)"
        varchar_128 display_name "Human readable label"
        varchar_32 status "UP, DOWN, DEGRADED, UNKNOWN"
        varchar_255 health_endpoint "/actuator/health, /health"
        timestamptz created_at "Default CURRENT_TIMESTAMP"
        timestamptz updated_at "Trigger-updated"
    }

    HEALTH_CHECKS {
        bigserial id PK
        uuid service_id FK "References services(id)"
        varchar_32 status "UP, DOWN, TIMEOUT"
        integer response_time_ms "Round-trip probe duration"
        text error_message "Diagnostic failure detail"
        timestamptz checked_at "Indexed DESC"
    }

    FAULT_EVENTS {
        uuid id PK "gen_random_uuid()"
        uuid service_id FK "References services(id)"
        varchar_64 fault_type "SERVICE_CRASH, DATABASE_UNAVAILABLE, etc."
        varchar_32 severity "LOW, MEDIUM, HIGH, CRITICAL"
        text description "AI diagnosis summary"
        jsonb raw_payload "Telemetry snapshot at anomaly"
        timestamptz detected_at "Detection timestamp"
        timestamptz resolved_at "Verification closure timestamp"
    }

    RECOVERY_ACTIONS {
        uuid id PK "gen_random_uuid()"
        uuid fault_event_id FK "References fault_events(id)"
        varchar_64 action_type "RESTART_CONTAINER, ROLLBACK, SCALE, NOOP"
        varchar_32 status "PROPOSED, APPROVED, EXECUTED, VERIFIED, FAILED"
        text execution_logs "Adapter stdout / stderr log"
        timestamptz triggered_at "Action dispatch timestamp"
        timestamptz completed_at "Execution finish timestamp"
    }

    AUDIT_LOGS {
        bigserial id PK
        varchar_64 entity_type "service, fault_event, recovery_action"
        varchar_64 entity_id "Target identifier"
        varchar_64 action "PROPOSE, APPROVE, EXECUTE, ESCALATE"
        varchar_64 performed_by "SYSTEM, OPERATOR, SAFETY_GATE"
        jsonb details "Context, policy decision reason, parameters"
        timestamptz created_at "Audit record creation"
    }
```

---

## 5. Recovery Controller State Machine

Represents the explicit typed transitions enforced by `recovery_controller/contracts.py`.

```mermaid
stateDiagram-v2
    [*] --> DETECTED: Telemetry window triggers anomaly

    DETECTED --> TRIAGED: ModelOrchestrator completes classification & RCA
    DETECTED --> REJECTED: Low-confidence / Unknown fault / Missing telemetry

    TRIAGED --> PROPOSED: Safety gate approves proposed remediation
    TRIAGED --> BLOCKED: Cooldown active / Flapping detected / Unallowlisted target

    PROPOSED --> OPERATOR_APPROVED: Manual approval received via API
    PROPOSED --> AUTO_APPROVED_DRY_RUN: Dry-run simulation enabled (Default)

    OPERATOR_APPROVED --> EXECUTING: Executor adapter dispatches action
    AUTO_APPROVED_DRY_RUN --> EXECUTING: Dry-run adapter dispatches mock action

    EXECUTING --> VERIFYING: Adapter completes successfully (exit code 0)
    EXECUTING --> FAILED: Adapter command error / Exception raised

    VERIFYING --> RESOLVED: Multi-sample verifier passes (3/3 healthy samples)
    VERIFYING --> ESCALATED: Verification timeout / Persistent degradation

    FAILED --> ESCALATED: Max retry threshold exceeded (>= 2 retries)
    FAILED --> TRIAGED: Retry permitted within policy budget

    BLOCKED --> [*]: Audit persisted, no mutation
    REJECTED --> [*]: Audit persisted, no mutation
    RESOLVED --> [*]: Incident closed, cooldown started
    ESCALATED --> [*]: Human intervention alert dispatched
```

---

## 6. Docker Compose Deployment Topology

Active multi-container architecture running in the verified local development environment.

```mermaid
graph TD
    subgraph HostNetwork ["Host Machine Boundary"]
        subgraph Ports ["Published Ports"]
            P80["Host :80"]
            P3000["Host :3000"]
            P8000["Host :8000"]
            P8080["Host :8080"]
            P5432["Host :5432"]
            P9090["Host :9090"]
            P3001["Host :3001"]
        end
    end

    subgraph DockerBridge ["Docker Bridge Network: autoheal-network (172.28.0.0/16)"]
        Frontend["autoheal-frontend<br/>Container :80"]
        Gateway["autoheal-api-gateway<br/>Container :3000"]
        WebService["autoheal-web-service<br/>Container :8080"]
        AIService["autoheal-ai-service<br/>Container :8000"]
        Postgres["autoheal-postgres<br/>Container :5432"]
        Flyway["autoheal-flyway<br/>(One-off Schema Init)"]
        Prometheus["prometheus<br/>Container :9090"]
        TempoSvc["tempo<br/>Container :3200"]
        GrafanaSvc["grafana<br/>Container :3000"]
        OTelCol["otel-collector<br/>Container :4317 / :4318"]
    end

    P80 --> Frontend
    P3000 --> Gateway
    P8000 --> AIService
    P8080 --> WebService
    P5432 --> Postgres
    P9090 --> Prometheus
    P3001 --> GrafanaSvc

    Frontend --> Gateway
    Gateway --> WebService
    Gateway --> AIService
    WebService --> Postgres
    Flyway -.->|Runs V1 migrations| Postgres
    Gateway & WebService & AIService -.-> OTelCol
    OTelCol -.-> TempoSvc
    Prometheus -.->|Scrapes| Gateway & WebService & AIService
    GrafanaSvc -.-> Prometheus & TempoSvc
```

---

## 7. Kubernetes Deployment Topology (Manifest vs Runtime Verified)

This diagram distinguishes the implemented, offline-validated manifests in `k8s/` from runtime-tested elements.

```mermaid
graph TB
    subgraph VerifiedManifests ["Kubernetes Manifests (AutoHealAI/k8s/ — Verified via Kustomize Rendering)"]
        subgraph GatewayManifest ["Ingress & Gateway Tier"]
            K8sGW["Deployment: api-gateway (2 Replicas)<br/>Service: api-gateway (NodePort :3000 / 30080)<br/>[Status: Manifest Validated ✅]"]
            K8sFront["Deployment: frontend (1 Replica)<br/>Service: frontend (ClusterIP :80)<br/>[Status: Manifest Validated ✅]"]
        end

        subgraph CoreAppManifest ["Core Workloads"]
            K8sWeb["Deployment: web-service (2 Replicas)<br/>Service: web-service (ClusterIP :8080)<br/>[Status: Manifest Validated ✅]"]
            K8sAI["Deployment: ai-service (1 Replica)<br/>Service: ai-service (ClusterIP :8000)<br/>[Status: Manifest Validated ✅]"]
        end

        subgraph StorageManifest ["Stateful Storage"]
            K8sPG["Deployment: postgres (1 Replica)<br/>Service: postgres (ClusterIP :5432)<br/>Volume: emptyDir (pg-storage)<br/>[Status: Manifest Validated ✅]"]
        end

        subgraph TelemetryManifest ["In-Cluster Observability"]
            K8sProm["Deployment: prometheus (1 Replica)<br/>Service: prometheus (NodePort :9090 / 30090)<br/>ConfigMap: prometheus-config<br/>Volume: emptyDir (prometheus-storage)<br/>[Status: Manifest Validated ✅]"]
        end
    end

    subgraph RuntimeVerificationStatus ["Cluster Runtime Acceptance Status"]
        K8sRender["kubectl kustomize AutoHealAI/k8s<br/>• Clean YAML rendering: PASS ✅<br/>• Syntax & contract checks: PASS ✅"]
        MinikubeCluster["Live Minikube Cluster Execution<br/>• Pod deployment on VM / bare-metal: PENDING AUTHORIZATION ⏳<br/>• Real node restarts: PENDING AUTHORIZATION ⏳"]
    end

    K8sGW --> K8sWeb
    K8sGW --> K8sAI
    K8sWeb --> K8sPG
    K8sProm -.->|Scrapes Pod Endpoints (5s scrape)| K8sGW & K8sWeb & K8sAI

    VerifiedManifests -.-> K8sRender
    K8sRender -.->|Requires Explicit Authorization| MinikubeCluster
```
