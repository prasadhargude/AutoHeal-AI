# AutoHeal AI — Phase 4 Architecture & Design Document
**Controlled Fault Injection, Ground-Truth Collection, Telemetry Correlation, and Research Dataset Generation**  
**Classification:** Industry-Grade Engineering & Research Prototype  
**Date:** October 16, 2026  
**Status:** Approved & Implemented  

---

## 1. Executive Summary & Purpose

Phase 4 bridges AutoHeal AI's containerized infrastructure (Phase 2) and full-stack observability backbone (Phase 3) into a rigorous, reproducible research and engineering platform for AI-driven fault diagnosis.

The system injects controlled, allowlisted faults into running services, records immutable ground truth independently from target databases, correlates observations with Prometheus metrics, Tempo traces, and container logs, and constructs leakage-free ML datasets for future anomaly detection, fault classification, and root-cause localization (RCA).

---

## 2. Architecture & Component Interaction

```mermaid
flowchart TD
    subgraph CLI ["CLI Interface (fault_injector)"]
        CMD_VAL["validate"]
        CMD_SCN["scenarios"]
        CMD_RUN["run (--dry-run / --execute)"]
        CMD_REC["recover"]
        CMD_BLD["build-dataset"]
    end

    subgraph CoreEngine ["Core Experiment Engine"]
        CONTROLLER["ExperimentController\n(State Machine Orchestrator)"]
        SAFETY["SafetyGuard\n(Allowlists, Bounds, Watchdog)"]
        RECORDER["GroundTruthRecorder\n(Authoritative Host Journal)"]
        REGISTRY["ScenarioRegistry\n(Taxonomy & Preconditions)"]
    end

    subgraph Adapters ["Strictly Bounded Fault Adapters"]
        SVC_ADAPT["ServiceCrashAdapter\n(web-service, ai-service)"]
        CPU_ADAPT["CpuStressAdapter\n(Dedicated Worker)"]
        MEM_ADAPT["MemoryPressureAdapter\n(Dedicated Worker)"]
        DB_ADAPT["DatabaseOutageAdapter\n(postgres)"]
        TRAF_ADAPT["TrafficLoadAdapter\n(api-gateway load)"]
    end

    subgraph Observability ["Observability Backends"]
        PROM["Prometheus (:9090)\n(5s Step Range Queries)"]
        TEMPO["Grafana Tempo (:3200)\n(TraceQL Spans Search)"]
        LOGS["Docker Engine Logs\n(Sanitized Stream)"]
    end

    subgraph Pipeline ["Dataset Construction & Quality"]
        WIN["WindowBuilder\n(5.0s Tumbling Windows)"]
        FEAT["FeatureExtractor\n(Observable Metrics)"]
        LEAK["LeakageGuard\n(Strict Column Separation)"]
        VAL["QualityValidator\n(ACCEPTED / REJECTED)"]
        EXP["DatasetExporter\n(features.csv, labels.csv, manifest)"]
    end

    CMD_RUN --> CONTROLLER
    CMD_BLD --> WIN
    CONTROLLER --> SAFETY
    CONTROLLER --> RECORDER
    CONTROLLER --> REGISTRY
    REGISTRY --> Adapters
    CONTROLLER --> Observability
    Observability --> WIN
    WIN --> FEAT
    FEAT --> LEAK
    LEAK --> VAL
    VAL --> EXP
```

---

## 3. Core Component Responsibilities

### 3.1 Experiment Controller (`fault_injector/core/controller.py`)
- Coordinates the lifecycle state machine:
  `CREATED → PREFLIGHT → BASELINE → INJECTING → FAULT_ACTIVE → POST_FAULT_OBSERVATION → VALIDATING → COMPLETED`
- Default dry-run mode previews the run without mutating any container.
- Handles interruption and emergency cleanup in a `finally`-style architecture.

### 3.2 Safety Guard & Watchdog (`fault_injector/core/safety.py`)
- **Target Allowlist:** Only `web-service`, `ai-service`, `api-gateway`, `postgres`, and `dedicated-worker` are permitted. Protected infrastructure (`prometheus`, `tempo`, `otel-collector`, `grafana`) is strictly forbidden.
- **Duration Ceilings:** Fault duration strictly bounded between 5.0s and 120.0s.
- **Asynchronous Watchdog:** An independent thread timer arms during fault injection to guarantee emergency container restoration if the controller hangs.
- **Credential Sanitizer:** Automatically scrubs passwords, tokens, and authorization secrets before persistence.

### 3.3 Authoritative Ground-Truth Recorder (`fault_injector/core/ground_truth.py`)
- Writes append-only event logs to `experiments/journal/<experiment_id>.jsonl`.
- Dual timestamping: UTC ISO8601 wall-clock timestamps for global time alignment, and monotonic clock (`time.monotonic()`) for sub-millisecond duration measurements.
- **Independence:** Does not depend on the target PostgreSQL database; secondary PostgreSQL mirror is non-blocking and fails gracefully if PostgreSQL is the outage target.

### 3.4 Telemetry Orchestrator (`fault_injector/telemetry/`)
- **Prometheus Collector:** Executes HTTP range queries over 5-second steps matching the Prometheus scrape interval.
- **Tempo Collector:** Queries distributed trace spans matching the active experiment window.
- **Docker Log Collector:** Extracts container logs bounded by time with regex credential redaction.

### 3.5 Dataset Pipeline & Leakage Prevention (`fault_injector/dataset/`)
- **Temporal Windowing:** Divides the timeline into 5.0-second tumbling windows for each service.
- **Decoupled Tables:**
  - `features.csv`: Strictly observable metrics (RPS, error rate, memory bytes, CPU delta, span counts).
  - `labels.csv`: Ground-truth targets (`is_anomaly`, `fault_type`, `root_cause_service`).
- **Data Leakage Guard:** Throws `DataLeakageError` if ground-truth labels appear in feature vectors.
- **Quality Validator:** Enforces minimum window counts, verifies measurable impact, confirms post-fault cleanup, and tags records as `ACCEPTED`, `ACCEPTED_WITH_WARNINGS`, `REJECTED`, or `CLEANUP_REQUIRED`.

---

## 4. Security & Safety Model

1. **Subprocess Hardening:** All subprocess calls use explicit argument lists without `shell=True`.
2. **Local Development Enforcement:** Fault injection strictly requires `--confirm-local-dev`.
3. **Volume Preservation:** Database volume `autoheal_postgres_data` is strictly preserved during database outage experiments.
4. **Interrupted Experiment Detection:** `python -m fault_injector recover` scans the journal on startup and safely restores unclosed experiments.
