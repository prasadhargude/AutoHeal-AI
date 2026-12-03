# AutoHeal AI — Technical Architecture and System Design

**Project Title:** Autonomous Web Application Recovery System Using AI-Based Fault Diagnosis  
**Release Version:** `v1.0.0-final` *(Dataset Lineage: `v1.4.0-ml-ready`)*  
**Release Milestone:** Phase 20 Handover  
**Repository:** [prasadhargude/AutoHeal-AI](https://github.com/prasadhargude/AutoHeal-AI)  
**Primary Branch:** `main`  
**Diagram Standard:** Mermaid 10+ — GitHub-compatible Markdown  

---

## 1. System Overview

AutoHeal AI is an AI-assisted autonomous web application recovery platform designed to detect service anomalies, diagnose probable faults, evaluate recovery proposals against deterministic safety policies, and execute controlled remediation actions.

The system combines:
- Distributed microservices architecture.
- Infrastructure and application telemetry collection.
- Machine-learning-based anomaly detection and fault classification.
- Dependency-aware root-cause ranking.
- Deterministic recovery policy enforcement.
- Controlled remediation through execution adapters.
- Multi-sample post-recovery verification.
- PostgreSQL relational persistence and operational JSONL knowledge/audit storage.
- Centralized metrics, tracing, and operational dashboards.

The central design principle is **AI-assisted diagnosis with deterministic recovery authorization**. Machine-learning models identify anomalies and generate diagnostic hypotheses. They do not independently authorize infrastructure modifications; every recovery proposal must pass through the recovery policy and safety enforcement layers.

### 1.1 Architectural Objectives

| Objective | Implementation |
|---|---|
| **Fault detection** | Prometheus telemetry and Isolation Forest AI anomaly detection |
| **Fault classification** | Random Forest classifier (`DATABASE_UNAVAILABLE`, `SERVICE_CRASH`, `NORMAL`) |
| **Root-cause analysis** | Dependency-aware `RandomForestClassifier` ranker (non-GNN) |
| **Safe recovery** | Deterministic `RecoveryPolicyEngine` with fail-closed policy gates |
| **Infrastructure protection** | Protected-target registry (`ActionRegistry`) and independent execution guards |
| **Recovery execution** | Adapter-based execution boundary (`Simulated`, `Docker`, `Kubernetes`) |
| **Recovery verification** | Multi-sample post-remediation health verification |
| **Auditability** | PostgreSQL (`V1`–`V3`) and JSONL operational audit/knowledge records |
| **Observability** | Prometheus, OpenTelemetry Collector, Grafana Tempo, and Grafana |
| **Deployment** | Docker Compose runtime (verified) and Kubernetes Kustomize manifests (syntax-validated) |

### 1.2 High-Level Design Principles

- Separation of diagnosis and execution.
- Least-privilege recovery operations.
- Explicit protected-infrastructure exclusions.
- Fail-safe abstention when diagnostic evidence is insufficient or contradictory.
- No automatic infrastructure mutation based solely on an ML prediction.
- Auditable policy decisions and execution outcomes.
- Independent multi-sample verification after remediation.

---

## 2. Overall System Architecture

The platform is organized into six logical layers plus operational persistence:
1. **Client and Ingress Layer**
2. **Edge Gateway Layer**
3. **Application Services and Relational Persistence Layer**
4. **AI Diagnosis Layer**
5. **Deterministic Recovery Control Layer**
6. **Observability and Operational Persistence Layers**

### 2.1 Architecture Diagram

```mermaid
flowchart TB
    subgraph CLIENT["CLIENT AND INGRESS LAYER"]
        User["Operator / Web Client"]
        Frontend["React 19 Frontend<br/>Nginx 1.27<br/>Port 80"]
    end

    subgraph EDGE["EDGE GATEWAY LAYER"]
        Gateway["API Gateway<br/>Node.js 20 / Express 5<br/>Port 3000"]
    end

    subgraph APP["APPLICATION AND DATABASE LAYER"]
        Web["Spring Boot Web Service<br/>Java 21<br/>Port 8080"]
        PG[("PostgreSQL 16<br/>Port 5432")]
        Flyway["Flyway Migration Service<br/>V1 to V3"]
    end

    subgraph AI["AI DIAGNOSIS LAYER"]
        Telemetry["Telemetry Aggregation<br/>5s Sliding Windows"]
        Isolation["Isolation Forest<br/>Anomaly Detection"]
        Forest["Random Forest<br/>Fault Classification"]
        Ranker["Dependency-Aware RF Ranker<br/>Root Cause Ranking"]
        Orchestrator["Model Orchestrator"]
    end

    subgraph RECOVERY["RECOVERY CONTROL LAYER"]
        Policy["Deterministic Recovery Policy"]
        Registry["Target Allowlist &<br/>Protected Infrastructure Registry"]
        Flap["Cooldown, Budget &<br/>Concurrency Gates"]
        Executor["Recovery Executor"]
        Adapters["Execution Adapters<br/>Simulated / Docker / Kubernetes"]
        Verifier["Multi-Sample Recovery Verifier"]
    end

    subgraph OBS["OBSERVABILITY LAYER"]
        Prom["Prometheus<br/>Port 9090"]
        OTel["OpenTelemetry Collector<br/>Ports 4317 / 4318"]
        Tempo["Grafana Tempo<br/>Port 3200"]
        Grafana["Grafana<br/>Host 3001 / Container 3000"]
    end

    subgraph PERSIST["OPERATIONAL PERSISTENCE"]
        KB[("Incident Knowledge Base<br/>JSONL")]
        Audit[("Operational Audit Logs<br/>JSONL")]
    end

    User --> Frontend
    Frontend -->|"API Reverse Proxy"| Gateway
    Gateway --> Web
    Gateway --> Orchestrator
    Web --> PG
    Flyway -->|"Schema Initialization"| PG
    Prom -->|"Telemetry Windows"| Telemetry
    Telemetry --> Isolation
    Isolation --> Forest
    Forest --> Ranker
    Ranker --> Orchestrator
    Orchestrator -->|"Diagnostic Summary"| Policy
    Registry --> Policy
    Flap --> Policy
    Policy --> Executor
    Executor --> Adapters
    Adapters --> Web
    Adapters --> Verifier
    Verifier -->|"Verification Result"| KB
    Policy -->|"Decision Record"| Audit
    Executor -->|"Execution Record"| Audit
    Gateway -.-> OTel
    Web -.-> OTel
    Orchestrator -.-> OTel
    OTel --> Tempo
    Prom -.->|"Metrics Scraping"| Gateway
    Prom -.->|"Metrics Scraping"| Web
    Prom -.->|"Metrics Scraping"| Orchestrator
    Grafana --> Prom
    Grafana --> Tempo
    KB -.->|"Operational Learning Data"| Orchestrator
```

### 2.2 Component Responsibilities

| Component | Responsibility |
|---|---|
| **Frontend** | SRE Operations UI (`React 19`, 10 sections), Nginx reverse proxy (`/api/`) |
| **API Gateway** | Edge routing, API boundary, hop-by-hop header sanitization, trace propagation |
| **Web Service** | Spring Boot application APIs, Actuator Prometheus metrics, relational PostgreSQL queries |
| **AI Service** | Telemetry ingestion, ML diagnosis (`Task A/B/C`), policy evaluation, controller, PDF reporting |
| **Recovery Policy** | Deterministic fail-closed gate validation before action authorization |
| **Target Registry** | Maintains permitted action-target pairs and permanently protected infrastructure |
| **Recovery Executor** | Dispatches authorized remediation actions with independent guard re-checks |
| **Execution Adapters** | Abstracts simulated, Docker CLI, and Kubernetes deployment operations |
| **Recovery Verifier** | Evaluates post-action health across consecutive telemetry probes |
| **PostgreSQL** | Structured relational storage initialized via Flyway migrations `V1`–`V3` |
| **JSONL Knowledge Base & Audit** | Runtime incident records, integrity-chained audit entries, and PDF report lineage |
| **Prometheus** | Time-series scraping and range queries for live dashboard & telemetry windows |
| **OpenTelemetry & Tempo** | Distributed trace collection and trace storage |
| **Grafana** | Provisioned observability dashboards querying Prometheus and Tempo |

---

## 3. AI-Based Fault Diagnosis Architecture

The AI diagnosis engine transforms infrastructure telemetry into structured diagnostic hypotheses across complementary analysis stages rather than relying on a single classifier.

### 3.1 Diagnosis Pipeline

1. **Stage 1 — Telemetry Ingestion**: Collects service availability, HTTP 5xx error rates, request rates, CPU utilization, resident memory (RSS), trace span counts, and error log counters from Prometheus and Tempo.
2. **Stage 2 — Feature Preprocessing**: Telemetry is aggregated into bounded sliding windows. Offline benchmark training (`models/MODEL_CARD.md`) spans 40 raw signal columns (`66.24%` completeness across uninstrumented components), while live runtime ingestion (`PrometheusTelemetryAdapter.SYSTEM_FEATURE_COLUMNS`) maps signals onto the **23-column production feature vector**, explicitly distinguishing genuine measured zeros from missing/imputed signals.
3. **Stage 3 — Anomaly Detection (Task A)**: `IsolationForest` (`autoheal-detector-task_a-v1.0.0`) flags abnormal telemetry patterns and produces an anomaly score.
4. **Stage 4 — Fault Classification (Task B)**: `RandomForestClassifier` (`autoheal-classifier-task_b-v1.0.0`) classifies incidents within the supported taxonomy: `NORMAL`, `DATABASE_UNAVAILABLE`, or `SERVICE_CRASH`.
5. **Stage 5 — Root-Cause Ranking (Task C)**: A **dependency-aware `RandomForestClassifier` ranker** (`autoheal-ranker-task_c-v1.0.0`, non-GNN) incorporates topology adjacency context to score and rank candidate services (`web-service`, `postgres`, `api-gateway`, `ai-service`) using uncalibrated ranker scores.
6. **Stage 6 — Diagnostic Hypothesis & Contradiction Assessment**: `ModelOrchestrator` packages all outputs into an `IncidentInferenceSummary` with contradiction checks, feature missingness counts, diagnostic warnings, and epistemic status (`CONTRADICTED_HYPOTHESIS`, `HYPOTHESIS_WITH_WARNINGS`, `HYPOTHESIS`; `is_confirmed_root_cause: false`).

### 3.2 Diagnosis Data Flow

```mermaid
flowchart LR
    subgraph INPUT["1. TELEMETRY INPUT"]
        A["HTTP Availability & 5xx Metrics"]
        B["Process CPU & Memory Metrics"]
        C["Postgres Availability & Errors"]
        D["Trace Spans & Log Counters"]
    end

    subgraph PREPROCESS["2. FEATURE ENGINEERING"]
        E["5s Sliding Window Aggregator"]
        F["Missingness Tracking & Imputation"]
        G["Production Feature Mapping"]
        H["23 Runtime Feature Columns<br/>(40 Offline Research Signals)"]
    end

    subgraph MODELS["3. AI DIAGNOSIS MODELS"]
        I["Task A: Isolation Forest<br/>Anomaly Detection"]
        J["Task B: Random Forest<br/>Fault Classification"]
        K["Task C: Dependency-Aware RF Ranker<br/>Root Cause Ranking"]
        L["Model Orchestrator"]
    end

    subgraph OUTPUT["4. DIAGNOSTIC OUTPUT"]
        M["Predicted Fault Label"]
        N["Ranked Root Cause Candidates"]
        O["Confidence & Evidence Flags"]
        P["Rule D Contradiction & Hypothesis Status"]
    end

    A --> E
    B --> E
    C --> E
    D --> E
    E --> F
    F --> G
    G --> H
    H --> I
    I --> J
    J --> K
    K --> L
    L --> M
    L --> N
    L --> O
    L --> P
```

### 3.3 Contradictory Evidence Handling

A model prediction is always preserved verbatim as an **unconfirmed diagnostic hypothesis**, never overridden silently and never treated as automatic permission to mutate infrastructure.

For example, in the verified `SCN_SVC_CRASH_WEB` acceptance incident (`inc-web-service-384bc28d`):
- **Predicted fault (Task B):** `DATABASE_UNAVAILABLE` (`74.79%` confidence)
- **Top-ranked candidate (Task C):** `postgres`
- **Observed PostgreSQL telemetry:** `pg_availability = 1.0`, `pg_error_log_count = 0.0` (`13` of `23` runtime features missing/imputed)
- **Epistemic assessment:** `hypothesis_status = CONTRADICTED_HYPOTHESIS`, `is_confirmed_root_cause = false`, `is_contradictory = true`, `ground_truth_mismatch = true`
- **Policy outcome:** `BLOCKED` (protected target `postgres`), `proposed_action = null`, `executed = false`, `infrastructure_mutated = false`, terminal state `RECOVERED_EXTERNALLY`

---

## 4. Deterministic Recovery Policy and Safety Architecture

`RecoveryPolicyEngine` is the primary deterministic safety boundary between AI diagnostic hypotheses and execution adapters.

### 4.1 Deterministic Gate Sequence

`RecoveryPolicyEngine.evaluate_incident` evaluates every incident in strict fail-closed order:
1. **Gate 0 — Taxonomy Guard:** Rejects any fault label outside `SUPPORTED_FAULT_CLASSES` (`DATABASE_UNAVAILABLE`, `SERVICE_CRASH`, `NORMAL`).
2. **Gate 1 — Anomaly & Nominal Baseline:** Blocks recovery when `is_anomaly == False` or `predicted_fault == "NORMAL"`.
3. **Gate 1b — Protected-Target Denial (Pre-Approval):** Immediately returns `BLOCKED` if the candidate target is protected infrastructure (`postgres`, `postgresql`, `autoheal-postgres`, `database`, `db`, `postgres-db`, `prometheus`, `grafana`, `tempo`, `otel-collector`, `ai-service`, `flyway`). Executed **before** contradiction checks, confidence thresholds, cooldowns, budgets, or approvals.
4. **Gate 2 — Contradictory Model Outputs:** Escalates (`ESCALATED`) if Task A/B/C/telemetry checks flag contradictions.
5. **Gate 3 — Classifier Confidence Floor:** Blocks when `fault_confidence < 0.65`.
6. **Gate 4 — Observability Boundaries:** Blocks uninstrumented components (`worker` / `dedicated-worker`) and blocks inference driven purely by missing DB process telemetry without relational error evidence.
7. **Gate 5 — Retry Budget:** Escalates when incident `recovery_attempts >= max_retry_budget` (`2`).
8. **Gates 6, 6b, 6c, 6d — Cooldowns, Rolling Mutation Budget & Lock:** Enforces `300 s` per-target cooldown, `120 s` global cooldown, `3` live mutations per `60 min` rolling cap, and exclusive concurrency lock via `RecoveryBudgetGuard`.
9. **Gate 7 — Allowlist & Action-Target Compatibility:** Validates permitted action-target pairs via `ActionRegistry`.

### 4.2 Protected Infrastructure Enforcement

PostgreSQL and observability/control-plane targets are permanently excluded from permitted mutation targets across multiple independent layers so no confidence score, dry-run flag, `AUTOHEAL_RECOVERY_ENABLED=true` setting, or direct API request can bypass protection:
- `recovery_controller/registry.py` (`ActionRegistry.PROTECTED_INFRASTRUCTURE` & `is_protected`)
- `recovery_controller/policy.py` (Gate 1b pre-approval denial)
- `recovery_controller/executor.py` (`RecoveryExecutor`, `SimulatedExecutionAdapter`, `DockerExecutionAdapter`)
- `recovery_controller/k8s_adapter.py` (`KubernetesExecutionAdapter`)
- `recovery_controller/service_monitor.py` (`_dispatch_recovery_action`)
- `recovery_controller/api.py` (returns HTTP **`403 FORBIDDEN`** on protected-target requests)

Verified Compose API response when targeting `postgres`:
```json
{
  "detail": "Protected-target policy denial: Target 'postgres' is permanently protected infrastructure."
}
```

### 4.3 Recovery Policy Flow

```mermaid
flowchart TD
    A["Incident Inference Summary"] --> G0{"Gate 0: Supported Fault Class?"}
    G0 -->|"No"| BLK["Outcome: BLOCKED"]
    G0 -->|"Yes"| G1{"Gate 1: Anomaly & Non-NORMAL?"}
    G1 -->|"No"| BLK
    G1 -->|"Yes"| G1B{"Gate 1b: Protected Target?<br/>(PostgreSQL / Control / Obs)"}
    G1B -->|"Yes"| BLK
    G1B -->|"No"| G2{"Gate 2: Contradictory Evidence?"}
    G2 -->|"Yes"| ESC["Outcome: ESCALATED"]
    G2 -->|"No"| G3{"Gate 3: Confidence >= 0.65?"}
    G3 -->|"No"| BLK
    G3 -->|"Yes"| G4{"Gate 4: Observability Checks Pass?"}
    G4 -->|"No"| BLK
    G4 -->|"Yes"| G5{"Gate 5: Retry Budget Remaining?"}
    G5 -->|"No"| ESC
    G5 -->|"Yes"| G6{"Gates 6-6d: Cooldowns, Cap & Lock OK?"}
    G6 -->|"No"| BLK
    G6 -->|"Yes"| G7{"Gate 7: Allowlist & Target Valid?"}
    G7 -->|"No"| BLK
    G7 -->|"Yes"| APR["Policy Approved"]
    APR --> MOD{"Dry-Run Default or<br/>Approved Live Execution?"}
    MOD --> EXEC["Recovery Executor & Adapters"]
    BLK --> AUD["Persist Decision, KB & Audit"]
    ESC --> AUD
    EXEC --> AUD
```

### 4.4 Recovery Safety Guarantees

| Safety Mechanism | Purpose |
|---|---|
| **Target allowlist (`PERMITTED_TARGETS`)** | Restricts remediation to permitted stateless application targets (`web-service`, `api-gateway`, `autoheal-demo-target`) |
| **Protected infrastructure registry** | Permanently denies mutations against databases and observability/control infrastructure |
| **Taxonomy fail-closed guard** | Rejects unknown or untrained fault labels at Gate 0 |
| **Confidence threshold (`0.65`)** | Rejects low-confidence model classifications |
| **Contradiction detection** | Escalates conflicting cross-model or telemetry-contradicted diagnoses |
| **Per-target & global cooldowns** | Prevents repeated rapid restarts (`300 s` per-target, `120 s` global) |
| **Hourly rolling budget & lock** | Caps live mutations (`3 / 60 min`) and serializes active recoveries |
| **Dry-run default & emergency interlock** | Prevents unintended infrastructure mutation unless explicitly enabled and authorized |
| **Independent adapter guards** | Blocks protected targets inside execution adapters even if called directly |

---

## 5. End-to-End Incident Lifecycle

### 5.1 Incident Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    participant Injector as Fault Injector / Dry-Run Lab
    participant Target as Target Service (web-service)
    participant Prom as Prometheus & Tempo
    participant AI as AI Model Orchestrator
    participant Policy as Recovery Policy Engine
    participant Executor as Recovery Executor
    participant Verify as Multi-Sample Verifier
    participant Store as Persistence Layer (JSONL / Audit)
    participant UI as Operator Dashboard

    Note over Injector,Target: Controlled laboratory fault simulation or probe failure
    Injector->>Target: Trigger controlled scenario (or dry-run simulation)
    Target-->>Target: Availability / error signals degrade

    Note over Target,AI: Telemetry ingestion and AI diagnosis
    Prom->>Target: Scrape health and metrics
    Prom->>AI: Supply bounded 23-feature telemetry window
    AI->>AI: Task A — Isolation Forest anomaly detection
    AI->>AI: Task B — Random Forest fault classification
    AI->>AI: Task C — Dependency-aware RF root-cause ranking
    AI->>Policy: Submit IncidentInferenceSummary (unconfirmed hypothesis)

    Note over Policy: Deterministic fail-closed policy evaluation
    Policy->>Policy: Gates 0 & 1 (Taxonomy, Anomaly, NORMAL)
    Policy->>Policy: Gate 1b (Protected infrastructure exclusion)
    Policy->>Policy: Gates 2–7 (Contradiction, Confidence, Budgets, Allowlist)

    alt Policy Blocked or Escalated
        Policy->>Store: Persist BLOCKED / ESCALATED decision & audit trail
        Store-->>UI: Surface decision, hypothesis warning & outcome
    else Policy Approved
        Policy->>Executor: Submit RecoveryProposal
        Executor->>Executor: Re-check EmergencyInterlock & Protected Targets
        alt Dry-Run Mode (Default)
            Executor->>Target: Simulate plan (zero infrastructure mutation)
        else Authorized Live Adapter
            Executor->>Target: Dispatch allowlisted action
        end
        Executor->>Verify: Return ExecutionResult
        loop Consecutive Health Probes
            Verify->>Target: Poll health and recovery status
            Target-->>Verify: Return sample
        end
        alt Sustained Verification Passed
            Verify->>Store: Persist RESOLVED status & PDF report
            Store-->>UI: Show verified resolution
        else Verification Unverified or Timed Out
            Verify->>Store: Persist ESCALATED / unverified state
            Store-->>UI: Surface manual escalation & caveat
        end
    end
```

### 5.2 Recorded Terminal Incident Outcomes

Operational incidents record clear, non-misleading terminal outcomes across the dashboard and PDF reports:
- `RESOLVED`: Remediation action verified healthy across sustained post-action samples.
- `BLOCKED`: Policy engine or safety guard denied remediation.
- `REJECTED`: Target or execution boundary rejected an invalid/protected request.
- `FAILED`: Execution adapter reported command failure.
- `ESCALATED`: Contradictory diagnosis, exhausted retry budget, or verification failure requires human intervention.
- `RECOVERED_EXTERNALLY`: Target probes returned healthy externally with **zero automated infrastructure mutation** (for example, `inc-web-service-384bc28d` when `postgres` was blocked).
- `RESTART_SUCCEEDED_RECOVERY_UNVERIFIED`: Historical execution confirmed container restart command success without sustained multi-sample verification evidence (`inc-autoheal-demo-target-b1fd65fd`, `sample_history: []`).

---

## 6. Recovery Controller State Machine

Enforced deterministically by `IncidentStateMachine` in `recovery_controller/contracts.py`.

### 6.1 State Transition Diagram

```mermaid
stateDiagram-v2
    [*] --> DETECTED
    DETECTED --> DIAGNOSED: Task A/B completed
    DETECTED --> RESOLVED: Transient recovery
    DETECTED --> ESCALATED: Detection failure

    DIAGNOSED --> ROOT_CAUSE_RANKED: Task C ranked
    DIAGNOSED --> RESOLVED: Normal / external recovery
    DIAGNOSED --> ESCALATED: Contradiction / error

    ROOT_CAUSE_RANKED --> POLICY_EVALUATION: Submit to policy
    ROOT_CAUSE_RANKED --> ESCALATED: Telemetry invalid

    POLICY_EVALUATION --> ACTION_PROPOSED: Policy approved
    POLICY_EVALUATION --> RESOLVED: Blocked / external recovery
    POLICY_EVALUATION --> ESCALATED: Blocked / escalated

    ACTION_PROPOSED --> AWAITING_APPROVAL: Human-in-the-loop required
    ACTION_PROPOSED --> DRY_RUN: Safe simulation mode
    ACTION_PROPOSED --> ESCALATED: Interlock / budget block

    AWAITING_APPROVAL --> DRY_RUN: Fallback to simulation
    AWAITING_APPROVAL --> ESCALATED: Denied / timeout / revoked

    DRY_RUN --> VERIFICATION: Evaluate probes
    DRY_RUN --> ESCALATED: Simulation failure

    VERIFICATION --> RESOLVED: Sustained health / external recovery
    VERIFICATION --> ESCALATED: Timeout / failed probes

    RESOLVED --> [*]
    ESCALATED --> [*]
```

### 6.2 State & Authorization Enumeration Descriptions

| Category | States / Values | Role in `contracts.py` |
|---|---|---|
| **`IncidentLifecycleState`** | `DETECTED`, `DIAGNOSED`, `ROOT_CAUSE_RANKED`, `POLICY_EVALUATION`, `ACTION_PROPOSED`, `AWAITING_APPROVAL`, `DRY_RUN`, `VERIFICATION`, `RESOLVED`, `ESCALATED` | Governs strict state-machine progression (`IncidentStateMachine.ALLOWED_TRANSITIONS`) |
| **`ApprovalStatus`** | `PENDING`, `APPROVED`, `REJECTED`, `REVOKED`, `EXPIRED`, `TIMEOUT`, `AUTO_APPROVED_DRY_RUN`, `BLOCKED` | Tracks policy & operator authorization state |
| **`RecoveryActionStatus`** | `PROPOSED`, `BLOCKED`, `AWAITING_APPROVAL`, `APPROVAL_GRANTED`, `APPROVAL_REJECTED`, `DRY_RUN_COMPLETED`, `AWAITING_LIVE_VERIFICATION`, `SIMULATED_VERIFICATION`, `VERIFIED`, `FAILED`, `ESCALATED` | Tracks action-level execution and post-action verification outcomes |

---

## 7. Data Persistence Architecture

AutoHeal AI intentionally separates relational microservice/experiment tables from runtime SRE incident knowledge and tamper-evident audit logs.

### 7.1 PostgreSQL Relational Storage (`V1`–`V3`)

Flyway initializes PostgreSQL 16 across three sequential migrations:
- **`V1__initial_schema.sql`**: `services` (seeded with `api-gateway`, `web-service`, `ai-service`), `health_checks`, `fault_events`, `recovery_actions`, `audit_logs`.
- **`V2__experiment_ground_truth.sql`**: `experiments`, `experiment_events` (non-blocking secondary mirror of experimental campaigns and lifecycle events).
- **`V3__phase17_actions_verifications_kb.sql`**: `actions`, `verifications`, `knowledge_base_records`.

### 7.2 Operational JSONL & File Storage

Runtime recovery orchestration persists operational incident knowledge, integrity-chained v2 audit records (`data/audit_logs.jsonl` alongside 882 preserved legacy v1 records), and official SHA-256-indexed incident PDFs (`reports/incidents/`) on disk. JSONL stores operational controller history; it does not replace PostgreSQL relational tables used by `web-service` and Flyway migrations.

### 7.3 V1 Relational Entity-Relationship Diagram

*(Representative core V1 entities; `V2` and `V3` add `experiments`, `experiment_events`, `actions`, `verifications`, and `knowledge_base_records`.)*

```mermaid
erDiagram
    SERVICES ||--o{ HEALTH_CHECKS : "monitored_by"
    SERVICES ||--o{ FAULT_EVENTS : "experiences"
    FAULT_EVENTS ||--o{ RECOVERY_ACTIONS : "triggers"

    SERVICES {
        uuid id PK
        varchar_64 name UK
        varchar_128 display_name
        varchar_32 status
        varchar_255 health_endpoint
        timestamptz created_at
        timestamptz updated_at
    }

    HEALTH_CHECKS {
        bigserial id PK
        uuid service_id FK
        varchar_32 status
        integer response_time_ms
        text error_message
        timestamptz checked_at
    }

    FAULT_EVENTS {
        uuid id PK
        uuid service_id FK
        varchar_64 fault_type
        varchar_32 severity
        text description
        jsonb raw_payload
        timestamptz detected_at
        timestamptz resolved_at
    }

    RECOVERY_ACTIONS {
        uuid id PK
        uuid fault_event_id FK
        varchar_64 action_type
        varchar_32 status
        text execution_logs
        timestamptz triggered_at
        timestamptz completed_at
    }

    AUDIT_LOGS {
        bigserial id PK
        varchar_64 entity_type
        varchar_64 entity_id
        varchar_64 action
        varchar_64 performed_by
        jsonb details
        timestamptz created_at
    }
```

---

## 8. Docker Compose Deployment Architecture

Docker Compose is the verified local multi-container runtime environment (`AutoHealAI/docker-compose.yml`).

### 8.1 Active Services

| Service | Technology | Container / Default Host Port |
|---|---|---|
| **Frontend** | React 19 / Vite / Nginx 1.27 Alpine | `80` (`80:80`) |
| **API Gateway** | Node.js 20 / Express 5 Alpine | `3000` (`3000:3000`) |
| **Web Service** | Spring Boot / Java 21 Alpine | `8080` (`8080:8080`) |
| **AI Service** | FastAPI / Python 3.11 Slim | `8000` (`8000:8000`) |
| **PostgreSQL** | PostgreSQL 16 Alpine | `5432` (`5432:5432`) |
| **Prometheus** | Prometheus `v2.54.1` | `9090` (`9090:9090`) |
| **Tempo** | Grafana Tempo `2.6.1` | `3200` (`3200:3200`) |
| **Grafana** | Grafana `11.3.0` | `3000` (`3001:3000`) |
| **OpenTelemetry Collector** | `otel/opentelemetry-collector-contrib:0.111.0` | `4317`, `4318`, `8888`, `13133` |
| **Flyway** | Flyway `10-alpine` | One-off (`migrate` to `postgres:5432`) |

### 8.2 Deployment Topology

```mermaid
flowchart TB
    subgraph HOST["HOST MACHINE"]
        P80["Host Port 80"]
        P3000["Host Port 3000"]
        P8000["Host Port 8000"]
        P8080["Host Port 8080"]
        P5432["Host Port 5432"]
        P9090["Host Port 9090"]
        P3001["Host Port 3001"]
    end

    subgraph DOCKER["DOCKER BRIDGE NETWORK - autoheal-network"]
        FE["Frontend (Nginx)<br/>Port 80"]
        GW["API Gateway<br/>Port 3000"]
        WEB["Web Service<br/>Port 8080"]
        AI["AI Service<br/>Port 8000"]
        PG[("PostgreSQL 16<br/>Port 5432")]
        FW["Flyway Migration Container"]
        PROM["Prometheus<br/>Port 9090"]
        TEMPO["Grafana Tempo<br/>Port 3200"]
        GRAF["Grafana<br/>Port 3000"]
        OTEL["OTel Collector<br/>Ports 4317 / 4318"]
    end

    P80 --> FE
    P3000 --> GW
    P8000 --> AI
    P8080 --> WEB
    P5432 --> PG
    P9090 --> PROM
    P3001 --> GRAF
    FE -->|"/api proxy"| GW
    GW --> WEB
    GW --> AI
    WEB --> PG
    FW -.->|"V1 to V3 migrations"| PG
    GW -.-> OTEL
    WEB -.-> OTEL
    AI -.-> OTEL
    OTEL --> TEMPO
    PROM -.->|"Scrape metrics"| GW
    PROM -.->|"Scrape metrics"| WEB
    PROM -.->|"Scrape metrics"| AI
    GRAF --> PROM
    GRAF --> TEMPO
```

### 8.3 Runtime Verification Evidence

- Isolated acceptance runs (`-p autoheal-phase20-acceptance`) verified all 9 long-running containers healthy plus `flyway` completing `V1`–`V3` with exit code `0`.
- Live Spring Boot `/health`, `/health/dependencies` (`services_registered: 3`), `/actuator/prometheus`, outage drill (`503` on container stop), and recovery (`200` on restart) passed.
- Rebuilt post-edit Compose validation verified `PROMETHEUS_URL=http://prometheus:9090`, live `/api/telemetry/metrics`, direct `postgres` HTTP `403` protection, and `inc-web-service-384bc28d` before clean teardown via `down -v --rmi local`.

---

## 9. Kubernetes Deployment Architecture

Kubernetes manifests under `AutoHealAI/k8s/` define a `autoheal-lab` namespace deployment via Kustomize (`k8s/kustomization.yaml`).

### 9.1 Manifest Topology

```mermaid
flowchart TB
    subgraph K8S["KUBERNETES MANIFESTS - AutoHealAI/k8s (namespace: autoheal-lab)"]
        subgraph GATEWAY["INGRESS AND GATEWAY TIER"]
            GW["API Gateway Deployment<br/>1 Replica<br/>NodePort 3000 / 30080"]
            FE["Frontend Deployment<br/>1 Replica<br/>ClusterIP 80"]
        end

        subgraph APPLICATION["APPLICATION WORKLOADS"]
            WEB["Web Service Deployment<br/>2 Replicas<br/>ClusterIP 8080"]
            AI["AI Service Deployment<br/>1 Replica<br/>ClusterIP 8000"]
        end

        subgraph STORAGE["STATEFUL STORAGE"]
            PG[("PostgreSQL Deployment<br/>1 Replica<br/>ClusterIP 5432<br/>emptyDir Storage")]
        end

        subgraph MONITORING["OBSERVABILITY"]
            PROM["Prometheus Deployment<br/>1 Replica<br/>ClusterIP 9090"]
            CONFIG["prometheus-config ConfigMap"]
        end
    end

    FE --> GW
    GW --> WEB
    GW --> AI
    WEB --> PG
    CONFIG --> PROM
    PROM -.->|"Scrape Gateway"| GW
    PROM -.->|"Scrape Web Service"| WEB
    PROM -.->|"Scrape AI Service"| AI
```

### 9.2 Kubernetes Verification Boundary

```mermaid
flowchart TD
    A["Kubernetes Manifests (AutoHealAI/k8s)"] --> B["kubectl kustomize k8s"]
    B --> C{"Manifest Rendering Successful?"}
    C -->|"No"| D["Fix Manifest Errors"]
    D --> B
    C -->|"Yes"| E["Static & Unit Adapter Validation Passed"]
    E --> F["Live Cluster Provisioning"]
    F --> G{"Minikube CLI & Host Capacity Available?"}
    G -->|"No"| H["Runtime Verification NOT VERIFIED"]
    G -->|"Yes"| I["Deploy Workloads to autoheal-lab"]
    I --> J["Verify Pods, Services & Recovery"]
```

### 9.3 Current Kubernetes Status

| Verification Item | Status |
|---|---|
| `kubectl kustomize k8s` rendering (`16,715` chars) | **Passed** |
| Kubernetes adapter unit tests (`test_phase_18_kubernetes_adapter.py`, 30 tests) | **Passed** |
| PostgreSQL protected-target K8s guard tests (`test_postgres_protection.py`) | **Passed** |
| `minikube` CLI availability on host | **Not available** |
| Active `kubectl` cluster context | **Not configured (empty)** |
| Host resource check (`1,903 MB` free RAM, `3.75 GB` free disk) | **Insufficient for 6,144 MB VM** |
| Live pod deployment & restart recovery | **Not verified** |

---

## 10. Observability Architecture

### 10.1 Metrics (`Prometheus`)

Live container probing against `/api/telemetry/metrics` via Nginx confirmed:
- `prometheus_available: true`, `source: "PROMETHEUS"`, `prometheus_url: "http://prometheus:9090"`, `error: null`.
- **Populated real series**: `up_services` (`3` series / `72` pts), `latency_p50_ms` (`1` series / `24` pts), `latency_p95_ms` (`1` series / `24` pts), `process_cpu_seconds` (`3` series / `72` pts), `process_memory_mb` (`3` series / `72` pts).
- **Empty series honesty**: `http_5xx_ratio` (`0` pts during healthy 15-minute window) renders explicitly as `NOT AVAILABLE` in the UI rather than fabricated data.

### 10.2 Distributed Tracing & Visualization

`api-gateway`, `web-service`, and `ai-service` export OTLP traces (`4317`/`4318`) to `otel-collector`, which forwards spans to **Grafana Tempo** (`3200`). **Grafana** (`3001` host / `3000` container) provisions both Prometheus and Tempo datasources alongside pre-configured dashboards.

### 10.3 Observability Data Flow

```mermaid
flowchart LR
    subgraph SOURCES["APPLICATION SOURCES"]
        GW["API Gateway"]
        WEB["Web Service"]
        AI["AI Service"]
    end

    subgraph COLLECTION["COLLECTION"]
        PROM["Prometheus Scraper"]
        OTEL["OpenTelemetry Collector"]
    end

    subgraph STORAGE["OBSERVABILITY STORAGE"]
        TSDB[("Prometheus TSDB")]
        TEMPO[("Grafana Tempo")]
    end

    subgraph VISUALIZATION["CONSUMERS & UI"]
        GRAF["Grafana Dashboards"]
        API["/api/telemetry/metrics &<br/>Overview UI"]
    end

    GW -->|"Metrics"| PROM
    WEB -->|"Metrics"| PROM
    AI -->|"Metrics"| PROM
    GW -.->|"OTLP Traces"| OTEL
    WEB -.->|"OTLP Traces"| OTEL
    AI -.->|"OTLP Traces"| OTEL
    PROM --> TSDB
    OTEL --> TEMPO
    TSDB --> GRAF
    TEMPO --> GRAF
    TSDB --> API
```

---

## 11. Security and Reliability Considerations

### 11.1 Security Controls
- Target allowlist (`web-service`, `api-gateway`, `autoheal-demo-target`) and permanent protected exclusions (`postgres*`, observability, control-plane targets).
- Gate 1b pre-approval protected-target enforcement backed by HTTP `403 FORBIDDEN` at API endpoints and independent rejection inside execution adapters.
- Safe dry-run default mode and emergency interlock guarding live infrastructure mutations.
- Secret redaction in audit responses (`test_audit_search_secret_redaction_and_spa_routing`) and zero exposed secrets verified in demonstration video frames.

### 11.2 Reliability & Fail-Safe Behavior
- Bounded 5-second sliding telemetry windows and `NaN` range-query sanitization.
- Explicit epistemic flagging (`CONTRADICTED_HYPOTHESIS`, `HYPOTHESIS_WITH_WARNINGS`) and feature missingness disclosure.
- Fail-closed behavior: unconfirmed hypotheses, low confidence (`< 0.65`), cooldowns, or protected targets never escalate into infrastructure mutation.

---

## 12. Automated Testing and Verification Evidence

### 12.1 Verification Summary

| Verification | Verified Result |
|---|---|
| **Backend Python regression suite (`task-3992`)** | **`471 passed, 0 failed, 2 warnings`** in `88.66s` (`OPENBLAS_NUM_THREADS=1 PYTHONPATH=. python -m pytest tests -q --tb=short`) |
| **Frontend ESLint (`eslint .`)** | **`0` errors, `0` warnings** |
| **Frontend Vite production build (`vite build`)** | **Passed in `503ms`** (`36` modules, `dist/index.html`, `dist/assets/index-BYgW3RHr.css`, `dist/assets/index-DtjoTlwx.js`) |
| **Rebuilt Compose stack (`autoheal-phase20-acceptance`)** | **9 healthy services + `flyway` exit `0`** (torn down cleanly afterward) |
| **Prometheus telemetry API (`/api/telemetry/metrics`)** | **HTTP `200`**, `prometheus_available: true`, `5` populated real series |
| **PostgreSQL protected-target API block** | **HTTP `403`** (`Protected-target policy denial`) |
| **Corrected `SCN_SVC_CRASH_WEB` run (`inc-web-service-384bc28d`)** | `BLOCKED`, `is_protected: true`, `CONTRADICTED_HYPOTHESIS`, `RECOVERED_EXTERNALLY`, PDF `8,692` bytes (`%PDF-`, SHA-256 `92643df7710d4cf4b2a7d12df8881d1817f03e259ba2e4dd359a9359bfe2992d`) |
| **Kubernetes adapter tests + Kustomize render** | **Passed** (`30` unit tests + `16,715`-character render) |
| **Live Minikube cluster provisioning** | **Not verified** (`minikube` absent, zero `kubectl` contexts, host RAM/disk insufficient) |

### 12.2 Demonstration Screen Recording

| Property | Verified Value |
|---|---|
| **File** | `AutoHealAI/docs/handover_evidence/autoheal_ai_demonstration.webm` |
| **Duration** | `00:06:11.64` (`371.64s`) |
| **Resolution / Codec** | `1280 × 720`, VP8 (`25 fps`) |
| **File Size** | `31,064,040` bytes (`29.62 MB`) |
| **SHA-256** | `ed2a78ac5507cb5b39127823068e8a68126c7c3fa3b0cdc71c973f8a9374b910` |
| **Edge Browser Playback Validation** | **Passed** (`paused: false`, `currentTime: 1.5658s`, `error: null`) |
| **Visual Secret Inspection** | No exposed credentials observed across UI or video frames |

---

## 13. GitHub Release and Version Information

- **Repository:** `prasadhargude/AutoHeal-AI` (`main`)
- **Base Commit Prior to Consolidation:** `1cf073c`

| Ref / Commit | Description |
|---|---|
| `dc50066` *(tag: `v1.0.0-final`)* | Consolidated application source, Phase 20 SRE platform, PostgreSQL protection, Compose/Spring Boot acceptance, and demonstration artifacts |
| `55668e4` | Synchronized post-Compose Prometheus verification, `release_and_handover_checklist.md`, `release_version_manifest.json`, and `test_taxonomy_guard.py` (`471 / 471` pass) |

Supporting handover artifacts:
- `AutoHealAI/docs/release_and_handover_checklist.md`
- `AutoHealAI/manifests/release_version_manifest.json`
- `AutoHealAI/docs/handover_evidence/screenshots/` (15 UI verification screenshots)
- `AutoHealAI/docs/handover_evidence/autoheal_ai_demonstration.webm`

---

## 14. Known Limitations and Future Work

### 14.1 Outstanding Verification & Environmental Limitations
- Live Minikube cluster provisioning, actual Kubernetes pod deployment in `autoheal-lab`, and live Kubernetes restart/rollback acceptance testing remain **not verified** on the current host (`minikube` binary absent, zero `kubectl` contexts, `1,903 MB` free RAM, `3.75 GB` free disk).
- Runtime telemetry coverage reflects `66.24%` baseline dataset completeness; series with zero occurrences in the observation window (such as `http_5xx_ratio` during healthy runs) report unavailable rather than fabricated values.
- Episode-level Wilcoxon sample size ($n = 21$) limits statistical power relative to window-level McNemar testing.
- Historical record `inc-autoheal-demo-target-b1fd65fd` records `ver-ea045573` with `sample_history: []`, so its recovery remains `RESTART_SUCCEEDED_RECOVERY_UNVERIFIED`.
- Legacy v1 audit records (`882` lines) lack hash-chain digests and remain marked cryptographically unverified (`LEGACY_V1_READ_COMPATIBLE`).

### 14.2 Future Engineering Work
1. Provision a Kubernetes/Minikube cluster meeting the documented `6,144 MB` RAM requirement and execute live pod recovery verification.
2. Add dedicated PostgreSQL and worker Prometheus exporters to raise live telemetry feature completeness from `23` runtime signals toward full instrumentation.
3. Expand dependency-aware failure scenarios and evaluate probability calibration for Task C candidate scores.
4. Synchronize optional PostgreSQL mirror writes (`actions`, `verifications`, `knowledge_base_records`) if migrating runtime KB persistence away from JSONL.

---

## 15. Final Architecture Assessment

AutoHeal AI implements an AI-assisted web application recovery architecture that strictly separates machine-learning fault diagnosis from deterministic remediation authorization. Machine-learning outputs act strictly as hypotheses; permanent protected-target guards, fail-closed policy checks, emergency interlocks, and post-action verification prevent unsafe infrastructure mutations.

### Release Acceptance Summary

| Area | Assessment |
|---|---|
| **Application & SRE Operations Architecture** | Verified across FastAPI, Express 5, Spring Boot, and React 19 UI |
| **AI Diagnosis Pipeline (Task A / B / C)** | Implemented; contradiction and hypothesis safeguards verified |
| **Deterministic Recovery Safety & PostgreSQL Protection** | Verified across unit, safety (`471` tests), API (`HTTP 403`), and Compose |
| **Docker Compose Runtime & Spring Boot Outage Drill** | Verified (`9` healthy containers + Flyway `V1`–`V3`) |
| **Prometheus, Tempo & Grafana Observability** | Verified (`prometheus_available: true`, live series + explicit unavailable state) |
| **Frontend ESLint & Vite Production Build** | Passed (`0` errors, `503ms`) |
| **Demonstration Recording & Screenshots** | Verified (`00:06:11.64` WebM + Edge playback + `15` screenshots) |
| **Kubernetes Manifests (`Kustomize` & Adapter Unit Tests)** | Validated statically |
| **Live Kubernetes / Minikube Cluster Deployment** | **Not verified** (host resource and CLI constraints) |

**Overall Release Status:** **PARTIALLY COMPLETE** — Application, safety controls, `471 / 471` backend regression suite, Docker Compose runtime, Prometheus telemetry, frontend build, demonstration evidence, and GitHub synchronization are verified and pushed on `main`; only live Minikube cluster provisioning remains unverified under current host constraints.
