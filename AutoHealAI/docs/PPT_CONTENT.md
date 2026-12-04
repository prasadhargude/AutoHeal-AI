# AutoHeal AI — Complete Presentation (PPT) Content Blueprint

**Project Title:** Autonomous Web Application Recovery System Using AI-Based Fault Diagnosis  
**Release Version:** `v1.0.0-final` *(Dataset Lineage: `v1.4.0-ml-ready` | Release Tag: `v1.0.0-final`)*  
**Recommended Slide Count:** 20–22 Slides *(Complete Start-to-End Content + Charts + Screenshots + Speaker Notes + Q&A)*

> [!TIP]
> Every number, API response, test count, latency measurement, screenshot filename, and architectural diagram in this file is directly traced to verified repository code, test suites, benchmarks, and Docker Compose acceptance runs.

---

## Slide 1 — Title Slide

### Slide Content
- **Main Title:** **AutoHeal AI**
- **Subtitle:** *Autonomous Web Application Recovery System Using AI-Based Fault Diagnosis*
- **Tagline:** AI-Assisted Multi-Model Diagnosis Paired with Deterministic, Fail-Closed Safety Governance
- **Metadata Block:**
  - **Architecture:** Microservices (`React 19`, `Nginx 1.27`, `Express 5`, `Spring Boot 4.1 / Java 21`, `FastAPI / Python 3.12`, `PostgreSQL 16`, `Flyway`)
  - **Observability:** `Prometheus v2.54.1`, `OpenTelemetry`, `Grafana Tempo 2.6.1`, `Grafana 11.3.0`
  - **Version / Milestone:** `v1.0.0-final` (Phase 20 Completed Architecture & SRE Platform)
  - **Repository:** `github.com/prasadhargude/AutoHeal-AI`

### Visual Suggestion
- Use clean dark slate / electric-blue title background + hero inset from [`01_overview.png`](handover_evidence/screenshots/01_overview.png).

### Speaker Notes
> "Good morning/afternoon. Today we present **AutoHeal AI** — an Autonomous Web Application Recovery System that bridges AI-based fault diagnosis with deterministic Site Reliability Engineering (SRE) safety controls. Instead of treating machine learning as an unconstrained auto-remediation agent, AutoHeal AI separates diagnostic inference from deterministic policy authorization, controlled execution, and multi-sample verification."

---

## Slide 2 — Problem Statement & Motivation

### Slide Content
- **The Operational Challenge in Modern Microservices:**
  1. **Alert Fatigue & Slow MTTR:** Traditional monitoring tools emit noisy threshold alerts; human SREs must manually correlate logs, traces, and metrics during outages.
  2. **Cascading Downstream Failures:** A crash or database disruption in one service propagates `5xx` errors across API gateways and frontends.
  3. **Unsafe Naive Automation:** Allowing an ML classifier to directly trigger container or database restarts risks **catastrophic misdiagnosis mutations** (e.g., restarting PostgreSQL or thrashing healthy services).
  4. **Opaque Outcomes & Missing Audit Trails:** Ad-hoc recovery scripts rarely verify sustained health post-restart or preserve tamper-evident evidence for post-incident review.
- **Core Problem Statement:**  
  *How can we detect, classify, and localize microservice faults using ML telemetry while guaranteeing zero unsafe mutations against critical infrastructure?*

### Visual Suggestion
- Two-column contrast visual: **Manual SRE Triage (High MTTR, Human Bottleneck)** vs. **Unconstrained ML Auto-Restart (High Blast Radius)** vs. **AutoHeal AI Closed Loop (Fast + Deterministic Safety Gate)**.

### Speaker Notes
> "Modern cloud applications fail across interacting layers. Manual troubleshooting delays recovery, while directly wiring ML predictions to `docker restart` or `kubectl rollout restart` creates severe operational risk if a model mislocalizes a fault. AutoHeal AI solves both sides: fast multi-model triage plus hard deterministic safety boundaries."

---

## Slide 3 — Objectives & Core Architectural Principle

### Slide Content
- **Primary Project Objectives:**
  1. Build an observable multi-tier web application stack (`Frontend` -> `API Gateway` -> `Web Service` -> `PostgreSQL`).
  2. Ingest multi-modal telemetry (HTTP metrics, resource counters, error logs, and distributed traces).
  3. Construct a three-stage AI diagnostic pipeline: **Anomaly Detection** -> **Fault Classification** -> **Root-Cause Ranking**.
  4. Enforce **deterministic policy gates** and **permanent infrastructure protection** before any remediation runs.
  5. Isolate remediation behind typed **Execution Adapters** (`Simulated`, `Docker`, `Kubernetes`) with **dry-run default** and **Multi-Sample Verification**.
  6. Deliver an enterprise **10-section SRE Operations Platform** with integrity-verified audit logs and SHA-256 downloadable **PDF Incident Reports**.
- **Central Design Invariant (Highlight Box):**
  > **AI generates diagnostic hypotheses (`is_confirmed_root_cause: false`). Only the deterministic `RecoveryPolicyEngine` can authorize recovery — and protected infrastructure such as PostgreSQL can never be mutated.**

### Speaker Notes
> "Our guiding rule throughout all 20 project phases is simple: machine learning provides ranked diagnostic hypotheses, never infrastructure commands."

---

## Slide 4 — End-to-End 6-Layer System Architecture

### Slide Content (Six Logical Layers)
| Layer | Key Technologies | Core Role |
|---|---|---|
| **1. Client & Ingress** | React 19, Vite, Nginx `1.27` (`:80`) | 10-section SRE Operations UI + reverse proxy (`/api/*`) |
| **2. Edge Gateway** | Node.js `20`, Express `5.3.0` (`:3000`) | Request routing, hop-by-hop header cleanup, OTel + `prom-client` |
| **3. Application & DB** | Spring Boot `4.1.1` (`Java 21`, `:8080`), PostgreSQL `16` (`:5432`), Flyway `10` | Business health/dependency endpoints + `V1`–`V3` schema |
| **4. AI Diagnosis Layer** | Python `3.12`, FastAPI `0.143.2`, `scikit-learn 1.9.1` (`:8000`) | 5s telemetry windows, Task A/B/C ML models, Orchestrator |
| **5. Recovery Control** | `RecoveryPolicyEngine`, `ActionRegistry`, `RecoveryExecutor`, `Verifier` | 9-tier safety gates, adapters (`Simulated`/`Docker`/`K8s`), 3-probe verify |
| **6. Observability & Persistence** | Prometheus `v2.54.1`, OTel Collector `0.111.0`, Tempo `2.6.1`, Grafana `11.3.0`, JSONL | Live metrics, distributed tracing, dashboards, immutable audit & PDFs |

### Visual Suggestion
- Include the architecture Mermaid diagram from [`TECHNICAL_ARCHITECTURE.md`](TECHNICAL_ARCHITECTURE.md) Section 2.1 or clean 6-layer block diagram.

### Speaker Notes
> "This slide shows the complete six-layer production-style stack running across 9 long-running containers plus Flyway migrations. Every HTTP request flows cleanly from Nginx to the Express 5 API Gateway and then routes either to the Spring Boot Web Service backed by PostgreSQL or to the FastAPI AI & Recovery Control Plane."

---

## Slide 5 — Microservice Communication & Observability Topology

### Slide Content
- **Traffic & Control Paths:**
  - `Browser` -> `Nginx Frontend (:80)` -> `/api/*` -> `Express API Gateway (:3000)`
  - `API Gateway` -> `Spring Boot Web Service (:8080)` -> `PostgreSQL (:5432)`
  - `API Gateway` -> `FastAPI AI & Recovery Controller (:8000)`
- **Telemetry & Trace Pipelines:**
  - **Metrics Pulling:** Prometheus (`:9090`) scrapes `/metrics` (`api-gateway`, `ai-service`) and `/actuator/prometheus` (`web-service`).
  - **Distributed Tracing:** Services export OTLP HTTP/gRPC spans (`:4317` / `:4318`) with W3C `traceparent` headers -> `otel-collector` -> **Grafana Tempo** (`:3200`).
  - **Visualization:** Grafana (`:3001`) connects to provisioned Prometheus & Tempo datasources, while `/overview` consumes live Prometheus range queries via `/api/telemetry/metrics`.
- **Docker Compose Verified Container Fleet:**
  - `postgres`, `flyway` (`exit 0`), `web-service`, `ai-service`, `api-gateway`, `frontend`, `prometheus`, `tempo`, `otel-collector`, `grafana`.

### Visual Suggestion
- Microservice port map diagram with HTTP vs. SQL vs. OTLP vs. Prometheus Scrape arrows.

### Speaker Notes
> "Observability isn't bolted on afterward — OpenTelemetry SDKs propagate W3C trace contexts across Node.js, Java, and Python, while Prometheus scrapes real latency, request rate, CPU, and memory series directly from every service."

---

## Slide 6 — Telemetry Ingestion & Feature Engineering

### Slide Content
- **Bounded Ingestion Window (`PrometheusTelemetryAdapter`):**
  - 5-second sliding window aggregation from Prometheus and Tempo.
  - Strictly distinguishes **genuine measured zeros** (e.g. zero 5xx errors) from **missing / unpopulated signals** (`NaN` range points filtered cleanly).
- **Research Signals vs. Live Runtime Production Schema:**
  - **Offline Benchmark Audit (`models/MODEL_CARD.md`):** `40` raw metric columns audited across `1,068` system windows (`66.24%` overall completeness — `9` Postgres/worker signals structurally unobserved and imputed).
  - **Live Runtime Production Schema (`SYSTEM_FEATURE_COLUMNS`):** `23` actively mapped runtime features across `gw_*`, `web_*`, `ai_*`, and `pg_*` (`availability`, `request_rate`, `http_5xx_rate`, `cpu_utilization`, `process_memory_rss_bytes`, `trace_span_count`, `error_log_count`).
- **UI Honesty Rule:**
  - Populated Prometheus series (`up_services`, `latency_p50_ms`, `latency_p95_ms`, `process_cpu_seconds`, `process_memory_mb`) show real curves tagged `PROMETHEUS`.
  - Unpopulated series (e.g., `http_5xx_ratio` when 0 errors occur) explicitly display **`NOT AVAILABLE`** instead of fabricating synthetic flat zero lines.

### Visual Suggestion
- Pipeline diagram: `Prometheus / Tempo` -> `5s Sliding Window` -> `Missingness Tracker + Imputation` -> `23 Runtime Features` -> `Model Orchestrator`.

### Speaker Notes
> "A key engineering safeguard is telemetry honesty. Our live Prometheus adapter filters NaNs cleanly, tracks exactly how many of the 23 production features were imputed, and renders an explicit NOT AVAILABLE marker in the UI when a Prometheus query has zero points."

---

## Slide 7 — Fault Injection Framework & Leakage-Free Dataset

### Slide Content
- **Controlled Fault Injector CLI (`fault_injector/`):**
  - Typed safety-guarded adapters: `ServiceCrashAdapter` (`SERVICE_CRASH`), `CpuStressAdapter` (`CPU_OVERLOAD`), `MemoryPressureAdapter` (`MEMORY_PRESSURE`), `DatabaseOutageAdapter` (`DATABASE_UNAVAILABLE`), `TrafficLoadAdapter` (`TRAFFIC_OVERLOAD`), and `BaselineAdapter` (`NONE`).
- **Master Dataset (`consolidated_system_windows_v1.4.0-ml-ready.csv`):**
  - **Total Collected:** `1,068` 5-second windows across **`140` experimental episodes**.
- **Strict Episode-Level Holdout (Zero Data Leakage, Seed = `42`):**
  | Partition | Windows | Episodes | Share | Usage |
  |---|---:|---:|---:|---|
  | **Train** | `748` | `98` | `70.0%` | Model training & representation learning |
  | **Validation** | `161` | `21` | `15.1%` | Hyperparameter tuning & threshold selection |
  | **Held-Out Test** | `159` | `21` | `14.9%` | Frozen, untouched final evaluation |
- Ground-truth labels (`experiment_id`, `fault_type`, `root_cause_service`) are strictly isolated from inference inputs, and all 3 serialized `.joblib` models pass SHA-256 verification (`model_integrity_manifest.json`).

### Speaker Notes
> "To avoid window-level temporal leakage where adjacent 5-second slices from the same fault appear in both training and test sets, we split strictly at the episode boundary: 98 episodes train, 21 validate, 21 frozen test."

---

## Slide 8 — Three-Tier Multi-Model AI Diagnosis Pipeline

### Slide Content
| Stage | Model ID | Algorithm & Hyperparameters | Output & Purpose |
|---|---|---|---|
| **Task A: Anomaly Detection** | `autoheal-detector-task_a-v1.0.0` | `IsolationForest` (`n_estimators=100`, `contamination=0.1`) | Binary `is_anomaly` flag & continuous anomaly score |
| **Task B: Fault Classification** | `autoheal-classifier-task_b-v1.0.0` | `RandomForestClassifier` (`n_estimators=100`, `max_depth=12`) | Classifies `DATABASE_UNAVAILABLE`, `SERVICE_CRASH`, or `NORMAL` + confidence |
| **Task C: Root-Cause Ranking** | `autoheal-ranker-task_c-v1.0.0` | **Dependency-aware `RandomForestClassifier` ranker** *(non-GNN)* | Ranked microservice candidates (`web-service`, `postgres`, `api-gateway`, `ai-service`) using uncalibrated ranker scores |
| **Model Orchestrator** | `ModelOrchestrator` | Multi-model aggregator + Rule A–D contradiction checks | Produces `IncidentInferenceSummary` with warnings & epistemic status |

### Visual Suggestion
- Screenshot [`06_ai_orchestration.png`](handover_evidence/screenshots/06_ai_orchestration.png) + 3-stage pipeline flow.

### Speaker Notes
> "Diagnosis runs as three complementary stages rather than one black-box classifier. Task A flags abnormal windows, Task B narrows down the fault type within our supported taxonomy, and Task C combines local metrics with service-dependency graph adjacency context using a dependency-aware Random Forest ranker — importantly documented as a non-GNN ranker."

---

## Slide 9 — Quantitative ML Evaluation Results (Held-Out Test Set)

### Slide Content
- **Task A — Anomaly Detection (`n = 159` Test Windows):**
  | Method | Accuracy | Precision | Recall | F1-Score | 95% Bootstrap CI | FPR |
  |---|---:|---:|---:|---:|---|---:|
  | **Isolation Forest (v1.0.0)** | `0.7233` | `0.6491` | `0.6066` | **`0.6271`** | `[0.5242, 0.7231]` | **`0.2041`** |
  | Fixed Threshold Heuristics | `0.5094` | `0.4320` | `0.8852` | `0.5806` | `[0.4914, 0.6599]` | `0.7245` |
  - **Statistical Significance:** Paired McNemar $\chi^2 = 16.01$, $p = 6.3 \times 10^{-5}$ (**52 percentage-point reduction in False Positive Rate**). Episode-level Wilcoxon test ($n = 21$): $p = 0.355$.

- **Task B — Fault Classification:**
  | Model | Accuracy | Macro F1 | Weighted F1 | 95% CI (Macro F1) |
  |---|---:|---:|---:|---|
  | **Random Forest (v1.0.0)** | **`93.18%`** | **`0.8977`** | **`0.9321`** | `[0.8182, 0.9594]` |
  | Decision Tree Baseline (`depth=5`) | `89.39%` | `0.8397` | `0.8951` | `[0.7413, 0.9138]` |
  | SRE Rule-Based Heuristics | `36.36%` | `0.3579` | `0.4621` | `[0.2676, 0.4429]` |
  - Per-class F1: `DATABASE_UNAVAILABLE = 0.8696`, `SERVICE_CRASH = 0.8696`, `NORMAL = 0.9538`.

- **Task C — Root-Cause Ranking (`n = 34` Evaluated Windows):**
  | Ranker Formulation | Top-1 Accuracy | Top-2 Accuracy | MRR |
  |---|---:|---:|---:|
  | **Dependency-Aware Ranker (v1.0.0)** | **`94.12%`** | **`100.0%`** | **`0.9706`** |
  | Feature-Only Local Metrics | `58.82%` | `76.47%` | `0.7377` |
  - **+35.3 percentage points Top-1 gain** from encoding microservice dependency topology.

- **Modality Ablation:** Metrics-only (`F1 = 0.5370`) -> Metrics + Error Logs (`F1 = 0.6271`).

### Visual Suggestion
- Grouped bar chart comparing Baseline Rules vs. Decision Tree vs. AutoHeal Models + screenshot [`10_models_and_evaluation.png`](handover_evidence/screenshots/10_models_and_evaluation.png).

### Speaker Notes
> "These numbers come directly from our frozen 21-episode held-out benchmark. Isolation Forest slashes false alarms by 52 percentage points compared to static thresholds. Random Forest hits 93.18% fault classification accuracy. Most notably, injecting service-dependency context boosts root-cause Top-1 localization from 58.82% to 94.12%."

---

## Slide 10 — Runtime Overhead & Inference Latency

### Slide Content (300 Orchestrator Runs / 100 API Calls)
- **Footprint (`experiments/measure_system_overhead.py`):**
  - **Model Load Time:** `102.51 ms`
  - **Memory Overhead:** `+3.74 MB` (`174.95 MB` baseline -> `178.69 MB` post-load; peak `181.87 MB`)
- **Latency Breakdown:**
  | Component | Median ($p_{50}$) | $p_{90}$ | $p_{95}$ | $p_{99}$ |
  |---|---:|---:|---:|---:|
  | Isolation Forest (Task A) | `9.16 ms` | `12.54 ms` | `13.52 ms` | `15.93 ms` |
  | Random Forest (Task B) | `8.11 ms` | `11.10 ms` | `11.97 ms` | `14.50 ms` |
  | End-to-End Model Orchestrator | `19.38 ms` | `28.31 ms` | `30.26 ms` | `36.34 ms` |
  | FastAPI `/v1/diagnosis/predict` Endpoint | `17.59 ms` | `23.00 ms` | `24.19 ms` | `26.53 ms` |

### Speaker Notes
> "In production, the entire three-model ML stack adds less than 4 megabytes of RAM and completes end-to-end inference in under 20 milliseconds median latency — fast enough to run continuously inside a lightweight Python FastAPI sidecar."

---

## Slide 11 — Deterministic Recovery Policy & Safety Architecture

### Slide Content (9-Gate Fail-Closed Policy Chain)
Every proposal in `RecoveryPolicyEngine.evaluate_incident` passes strict ordered gates:
1. **Gate 0 — Taxonomy Guard:** Rejects unknown or untrained labels outside `{DATABASE_UNAVAILABLE, SERVICE_CRASH, NORMAL}`.
2. **Gate 1 — Anomaly & Nominal Check:** Blocks when `is_anomaly == False` or `predicted_fault == "NORMAL"`.
3. **Gate 1b — Protected-Target Guard:** Permanently blocks mutations against databases and observability/control infrastructure **before** confidence, cooldowns, or approval.
4. **Gate 2 — Contradiction Detection:** Escalates (`ESCALATED`) conflicting Task A/B/C or telemetry evidence.
5. **Gate 3 — Confidence Floor:** Blocks low-confidence predictions (`fault_confidence < 0.65`).
6. **Gate 4 — Observability Boundary:** Blocks uninstrumented services (`worker`) and missingness-only DB diagnoses.
7. **Gate 5 — Retry Budget:** Escalates once `recovery_attempts >= 2`.
8. **Gates 6, 6b, 6c, 6d — Cooldowns, Rolling Budget & Concurrency Lock:** Enforces `300 s` per-target cooldown, `120 s` global cooldown, `3` live mutations / `60 min` cap, and exclusive active lock.
9. **Gate 7 — Action Allowlist (`ActionRegistry`):** Only permitted `(action, target)` pairs on allowlisted targets (`web-service`, `api-gateway`, `autoheal-demo-target`) can proceed — defaulting to **Dry-Run (`dry_run=True`)**.

### Visual Suggestion
- Screenshot [`07_recovery_operations.png`](handover_evidence/screenshots/07_recovery_operations.png) + vertical fail-closed gate funnel diagram.

### Speaker Notes
> "AI never touches Docker or Kubernetes directly. Before any action reaches an executor, it must clear nine sequential deterministic gates, including permanent infrastructure protection, confidence floors, retry budgets, and anti-flapping cooldowns."

---

## Slide 12 — Case Study: Permanent PostgreSQL Protection & Hypothesis Uncertainty

### Slide Content
- **Defense-in-Depth PostgreSQL Protection:**
  - `postgres`, `postgresql`, `autoheal-postgres`, `database`, `db`, `postgres-db` reside in `PROTECTED_INFRASTRUCTURE` (never in `PERMITTED_TARGETS`).
  - Independently enforced across **6 modules**: `registry.py`, `policy.py` (Gate 1b), `executor.py`, `k8s_adapter.py`, `service_monitor.py`, and `api.py` (**HTTP `403 FORBIDDEN`**).
  - Cannot be bypassed by high model confidence, dry-run mode, UI requests, or `AUTOHEAL_RECOVERY_ENABLED=true`.
- **Verified Acceptance Proof — Scenario `SCN_SVC_CRASH_WEB` (`inc-web-service-384bc28d`):**
  1. **Honest ML Preservation:** Real models predicted `DATABASE_UNAVAILABLE` (`74.79%`) targeting `postgres` (`13` of `23` features missing/imputed) — preserved verbatim without fake overrides.
  2. **Rule D Contradiction Flagged:** Observed `pg_availability = 1.0`, `pg_error_log_count = 0.0` -> marked `CONTRADICTED_HYPOTHESIS`, `is_confirmed_root_cause: false`, `ground_truth_mismatch: true`.
  3. **Safe Denial:** `policy_outcome: "BLOCKED"`, `proposed_action: null`, `is_protected: true`, `executed: false`, `infrastructure_mutated: false`.
  4. **Honest Resolution:** Probes recovered externally -> closed as **`RECOVERED_EXTERNALLY`** (explicitly not attributed to automated repair).

### Visual Suggestion
- Side-by-side comparison badge: **HTTP `403`** protected denial + UI Hypothesis Uncertainty Warning banner + [`05b_incident_investigation_dryrun.png`](handover_evidence/screenshots/05b_incident_investigation_dryrun.png).

### Speaker Notes
> "Here is our strongest real-world safety demonstration. Under a simulated web crash with partial telemetry, the ML classifier predicted DATABASE_UNAVAILABLE on Postgres. Instead of hiding the model's prediction or allowing Postgres to be restarted, AutoHeal AI flagged the hypothesis as contradicted, permanently blocked any action on Postgres at Gate 1b, and recorded RECOVERED_EXTERNALLY with zero container mutation."

---

## Slide 13 — Safety Gate Ablation Study

### Slide Content (`n = 159` Held-Out Test Windows, Simulation Only)
| Safety Metric | AutoHeal AI (With Safety Gate) | Naive ML Agent (No Gate) |
|---|---:|---:|
| Total Windows Evaluated | `159` | `159` |
| Actions Approved (Dry-Run) | `1` | `32` |
| Actions Blocked / Suppressed | **`158`** | `0` |
| Low-Confidence Dispatches Suppressed | **`6`** | `0` *(dispatched unsafely)* |
| Flapping / Cooldown Violations Prevented | **`25`** | `23` *(continuous flapping)* |
| Unallowlisted Targets Dispatched | **`0` (Zero)** | `6` |
| Uncontrolled Infrastructure Mutation Risk | **`0.0%`** | **HIGH** |

- **Nuanced Engineering Analysis:**
  - Out of `158` blocked windows: `98` were healthy nominal baseline (true negatives), `25` were anti-flapping cooldown suppressions, and `6` were low-confidence abstentions (`< 0.65`).
  - Highlights a real operational trade-off between conservative zero-risk gating and rapid under-remediation sensitivity.

### Speaker Notes
> "In our safety ablation on 159 held-out windows, removing the deterministic gate caused 6 dispatches to unallowlisted targets and 23 flapping restarts. With the policy gate active, zero unallowlisted mutations occurred."

---

## Slide 14 — Recovery Controller State Machine & Verification Loop

### Slide Content
- **Deterministic Lifecycle (`IncidentStateMachine`, `contracts.py`):**
  - Explicit states: `DETECTED` -> `DIAGNOSED` -> `ROOT_CAUSE_RANKED` -> `POLICY_EVALUATION` -> `ACTION_PROPOSED` -> (`AWAITING_APPROVAL` | `DRY_RUN`) -> `VERIFICATION` -> (`RESOLVED` | `ESCALATED`).
  - Separate `ApprovalStatus` & `RecoveryActionStatus` enums (`BLOCKED`, `REJECTED`, `AUTO_APPROVED_DRY_RUN`, `DRY_RUN_COMPLETED`, `VERIFIED`, `FAILED`).
- **Execution Boundary & Multi-Sample Verification:**
  - `SimulatedExecutionAdapter`, `DockerExecutionAdapter`, and `KubernetesExecutionAdapter` each verify `ActionRegistry.is_protected`, `EmergencyInterlock`, and dry-run isolation.
  - **Sustained Verification:** Requires `3` consecutive healthy telemetry probes before marking `RESOLVED`.
  - **Historical Attribution Discipline:** Preserves historical record `inc-autoheal-demo-target-b1fd65fd` (`act-757f47fe` restarted `autoheal-demo-target` on `2026-11-17`), but because `ver-ea045573` recorded `sample_history: []`, it honestly remains **`RESTART_SUCCEEDED_RECOVERY_UNVERIFIED`**.

### Visual Suggestion
- Mermaid `stateDiagram-v2` + [`05_incident_investigation_historical_live.png`](handover_evidence/screenshots/05_incident_investigation_historical_live.png).

### Speaker Notes
> "We strictly separate requesting an action, executing a container restart, and verifying sustained recovery. If three post-action health samples are not recorded, AutoHeal refuses to mark sustained recovery as verified."

---

## Slide 15 — Dual Persistence, Tamper-Evident Audit & PDF Reports

### Slide Content
- **Clean Persistence Boundary:**
  - **PostgreSQL 16 (Flyway `V1`–`V3`):**
    - `V1`: `services` (seeded with `api-gateway`, `web-service`, `ai-service`), `health_checks`, `fault_events`, `recovery_actions`, `audit_logs`.
    - `V2`: `experiments`, `experiment_events` (non-blocking experiment mirror).
    - `V3`: `actions`, `verifications`, `knowledge_base_records`.
  - **Operational JSONL Store:** Append-only runtime incident knowledge base (`data/incident_knowledge_base.jsonl`) and audit trail (`data/audit_logs.jsonl` — `882` backward-compatible v1 entries + hash-chained v2 entries with secret redaction).
- **Official PDF Reports Center (`report_service.py`):**
  - Generates multi-section ReportLab PDFs with **SHA-256 verification** (`GET /api/reports/{id}/verify`, inline preview, and `%PDF-` binary download).
  - Verified live Compose PDF (`rep-384bc28d`): `8,692` bytes, `%PDF-`, SHA-256 matched `92643df7710d4cf4b2a7d12df8881d1817f03e259ba2e4dd359a9359bfe2992d`.

### Visual Suggestion
- Screenshots [`08_reports_center.png`](handover_evidence/screenshots/08_reports_center.png), [`08b_pdf_preview.png`](handover_evidence/screenshots/08b_pdf_preview.png), and [`09_audit_and_logs.png`](handover_evidence/screenshots/09_audit_and_logs.png).

### Speaker Notes
> "Every incident compiles into a verifiable ReportLab PDF backed by SHA-256 integrity checks, while audit logs redact secrets and maintain backward compatibility with 882 historical schema v1 records."

---

## Slide 16 — SRE Operations Platform UI (10-Section React 19 App)

### Slide Content
Organized into 3 operational navigation groups (`/overview` -> `/settings`):

| Group | Route & Section | Purpose & Evidence Screenshot |
|---|---|---|
| **OPERATIONS** | `/overview` — **Overview** | Live operational KPIs, Prometheus latency charts (`01_overview.png`) |
| **OPERATIONS** | `/services` — **Service Monitoring** | Service health, dependency topology & details (`02_service_monitoring.png`, `02b_service_detail.png`) |
| **OPERATIONS** | `/incidents` — **Incidents** | Lifecycle list & 8-tab incident investigation (`04_incident_list.png`, `05b_incident_investigation_dryrun.png`) |
| **INTELLIGENCE & LAB** | `/orchestration` — **AI Orchestration** | Task A -> B -> C decision pipeline & rules (`06_ai_orchestration.png`) |
| **INTELLIGENCE & LAB** | `/fault-lab` — **Fault & Recovery Lab** | Controlled fault catalog & dry-run launcher (`03_fault_lab.png`) |
| **INTELLIGENCE & LAB** | `/recovery` — **Recovery Operations** | Safety gates, target protections, cooldowns (`07_recovery_operations.png`) |
| **GOVERNANCE** | `/reports` — **Reports Center** | Separate PDF library, inline viewer & SHA-256 (`08_reports_center.png`, `08b_pdf_preview.png`) |
| **GOVERNANCE** | `/audit` — **Audit & Logs** | Filterable JSONL audit trail with hash verification (`09_audit_and_logs.png`) |
| **GOVERNANCE** | `/models` — **Models & Evaluation** | Model hashes, dataset split & benchmark charts (`10_models_and_evaluation.png`) |
| **GOVERNANCE** | `/settings` — **System Configuration** | Emergency interlock, dry-run mode & env flags (`11_settings.png`, mobile `12_mobile_overview.png`) |

### Speaker Notes
> "Instead of a single toy health screen, the frontend behaves like a real SRE control plane across 10 sections — separating live monitoring, AI orchestration, controlled fault experiments, recovery policies, PDF governance, and evaluation benchmarks."

---

## Slide 17 — Deployment: Docker Compose (Verified) vs. Kubernetes (Static Validated)

### Slide Content
- **Docker Compose 10-Container Stack (`VERIFIED`):**
  - Sequenced startup (`start-autoheal.bat` & `HOW_TO_RUN.md`): `postgres` -> `flyway (V1–V3)` -> `web-service` & `ai-service` -> `api-gateway` & `frontend` -> `tempo`, `otel-collector`, `prometheus`, `grafana`.
  - **Spring Boot Live Outage Drill Verified:** Gateway `/api/web/health` returned `200 UP`, transitioned cleanly to `503 DEGRADED` when `web-service` stopped, and restored `200 UP` on container restart.
  - **Live Prometheus Verified:** `/api/telemetry/metrics` returned `prometheus_available: true` (`http://prometheus:9090`) with 5 active metric series.
- **Kubernetes Manifests (`AutoHealAI/k8s/`, `NOT VERIFIED` Live):**
  - Kustomize (`autoheal-lab` namespace) renders cleanly (`16,715` characters) across `api-gateway` (`1` replica NodePort `30080`), `web-service` (`2` replicas), `ai-service` (`1`), `frontend` (`1`), `postgres` (`1`), and `prometheus` (`1` ClusterIP `9090`).
  - `30` Kubernetes adapter unit tests pass; **live Minikube cluster provisioning remains `NOT VERIFIED`** due to absent `minikube` CLI, empty `kubectl` contexts, and host constraints (`1,903 MB` free RAM / `3.75 GB` free disk vs `6,144 MB` VM requirement).

### Speaker Notes
> "Docker Compose is our fully verified runtime path. Kubernetes manifests render cleanly via Kustomize and adapter logic passes 30 unit tests, while live Minikube provisioning is transparently marked not verified under local host resource constraints."

---

## Slide 18 — Automated Testing, Build & Verification Evidence

### Slide Content
| Verification Suite | Outcome | Details |
|---|---|---|
| **Python Backend & Safety Suite** | **`471 passed, 0 failed`** | `pytest` (`88.66s`, `2` Starlette warnings) — unit, safety, contracts, Express E2E, PostgreSQL guard |
| **Frontend ESLint (`eslint .`)** | **`0` errors, `0` warnings** | Verified across all React 19 UI components & routes |
| **Frontend Vite Build (`vite build`)** | **Passed (`503ms`)** | `36` modules compiled cleanly (`dist/assets/index-DtjoTlwx.js`, `index-BYgW3RHr.css`) |
| **Model Artifact Integrity** | **`3 / 3` Verified** | SHA-256 verification on Task A, Task B, Task C `.joblib` bundles |
| **Headless Browser Walkthrough** | **Passed (`0` console errors)** | Edge CDP (`15` screenshots, desktop + mobile) & Compose Playwright checks |
| **Demonstration Recording** | **Verified (`00:06:11.64`)** | `autoheal_ai_demonstration.webm` (`31,064,040` bytes, `1280x720` VP8 @ `25 fps`, Edge playback verified, `0` secrets) |
| **GitHub Consolidation (`main`)** | **Pushed (`v1.0.0-final`)** | Annotated release tag `v1.0.0-final` on `dc50066`; docs & startup automation synced cleanly |

### Speaker Notes
> "Every software claim is backed by automated checks: 471 passing Python tests including PostgreSQL bypass immunity tests, clean ESLint/Vite builds, verified PDF checksums, 15 browser screenshots, and a continuous 6-minute demonstration recording."

---

## Slide 19 — Live Demonstration Plan (Presenter Walkthrough)

### Slide Content
1. **Launch in One Click:** Run `start-autoheal.bat` -> boots `postgres`, `flyway`, `web-service`, `ai-service`, `api-gateway`, `frontend`, `prometheus`, `tempo`, `otel-collector`, `grafana` -> opens `http://localhost/overview`.
2. **Verify Live Telemetry:** Point out real **PROMETHEUS** latency curves alongside explicit `NOT AVAILABLE` empty series on **Overview** + dependencies on **Service Monitoring**.
3. **Trigger Controlled Fault Scenario:** Navigate to `/fault-lab`, execute `SCN_SVC_CRASH_WEB` in **Dry-Run Mode**, and show direct `postgres` requests returning **HTTP `403`**.
4. **Inspect Diagnosis & Safety Outcome:** Open the created incident -> inspect AI Task A/B/C scores, `CONTRADICTED_HYPOTHESIS` warning, Gate 1b `BLOCKED` decision, zero container mutation, and `RECOVERED_EXTERNALLY`.
5. **Verify Governance Artifacts:** Open `/reports` -> preview & download the PDF -> show SHA-256 verification and `/audit` hash-chained history.
*(Backup ready: 6m11s recorded walkthrough `AutoHealAI/docs/handover_evidence/autoheal_ai_demonstration.webm`.)*

### Speaker Notes
> "During the live demo, we launch the entire 10-container stack with one batch script, inspect real Prometheus metrics, inject a controlled dry-run fault, prove PostgreSQL stays protected, and verify the resulting SHA-256 PDF report."

---

## Slide 20 — Known Limitations (Transparent Technical Boundaries)

### Slide Content
1. **Telemetry Completeness (`66.24%`):** Dataset lacked `postgres_exporter` and background worker exporters (`9` structural features imputed across `1,068` windows).
2. **Episode-Level Statistical Power (`n = 21`):** Window-level McNemar test is highly significant ($p = 6.3 \times 10^{-5}$), while episode-level Wilcoxon signed-rank ($p = 0.355$) lacks power due to `21` test episodes.
3. **Trace Latency Zero Variance Locally:** Sub-millisecond Docker bridge spans yield zero latency standard deviation, so Task C relies primarily on error logs and dependency topology.
4. **Historical Record (`b1fd65fd`):** `ver-ea045573` lacks post-action `sample_history`, keeping that historical restart labeled `RESTART_SUCCEEDED_RECOVERY_UNVERIFIED`.
5. **Conservative Safety Trade-Off:** `158/159` ablation gating protects completely against unsafe restarts but highlights tuning sensitivity for aggressive recovery SLAs.
6. **Live Minikube Execution:** Statically rendered via Kustomize (`30` unit tests passing), **not runtime-verified** on a live cluster.

### Speaker Notes
> "Engineering rigor means clearly stating boundaries. We document telemetry missingness, small episode-level sample power, zero-variance local traces, and unexecuted live Kubernetes runtime honestly rather than overclaiming."

---

## Slide 21 — Future Work & Production Roadmap

### Slide Content
1. **Live Kubernetes / Minikube Runtime Acceptance:** Deploy `AutoHealAI/k8s` to a `>= 6,144 MB` cluster and verify rolling restarts, rollbacks, and ingress probes end-to-end.
2. **Database & Worker Exporters:** Deploy `prometheuscommunity/postgres-exporter` to capture active locks, connection pools, and buffer cache metrics directly.
3. **Adaptive Cooldowns & Probability Calibration:** Calibrate Task C candidate scores and tune dynamic backoff cooldowns per service criticality.
4. **Relational Sync for Incident KB:** Bridge operational JSONL controller logs into `V3` PostgreSQL tables (`actions`, `verifications`, `knowledge_base_records`) for SQL analytics.
5. **Expanded Chaos Taxonomy:** Extend trained models beyond `SERVICE_CRASH` and `DATABASE_UNAVAILABLE` to CPU starvation, memory leaks, DNS failures, and network partitions.

### Speaker Notes
> "Future milestones focus cleanly on deploying to an authorized Kubernetes environment, eliminating database telemetry blind spots with postgres_exporter, and expanding the trained fault taxonomy."

---

## Slide 22 — Conclusion & Examiner Q&A Cheat Sheet

### Slide Content
- **Conclusion:**
  - AutoHeal AI proves that **multi-model ML diagnosis (`93.18%` classification accuracy, `94.12%` Top-1 localization)** and **strict fail-closed deterministic recovery control (`0` unallowlisted mutations, permanent PostgreSQL protection)** can operate together in a verifiable, auditable microservice platform.

- **Prepared Examiner Q&A:**
  1. *Q: Why use a Dependency-Aware Random Forest instead of a GNN for Task C?*  
     **A:** With `140` episodes and structured tabular telemetry + graph adjacency features, dependency-aware Random Forest achieves `94.12%` Top-1 / `0.9706` MRR (`+35.3 pp` over feature-only) with `< 20 ms` CPU latency and transparent interpretability.
  2. *Q: What if the AI misclassifies a web crash as a Postgres outage?*  
     **A:** `pg_availability=1.0` triggers our Rule D `CONTRADICTED_HYPOTHESIS` warning, AND Gate 1b permanently blocks any mutation against PostgreSQL across policy, adapters, executor, and API (`HTTP 403`).
  3. *Q: Can a frontend API request bypass dry-run or restart Postgres?*  
     **A:** No. Server-side validation rejects protected targets with HTTP `403`, and `DockerExecutionAdapter` / `KubernetesExecutionAdapter` independently reject protected targets regardless of dry-run or recovery-enablement flags.
  4. *Q: Why do some charts show `NOT AVAILABLE`?*  
     **A:** When Prometheus has `0` error samples in a healthy window (e.g., `http_5xx_ratio`), the UI explicitly reports `NOT AVAILABLE` rather than plotting fabricated points.

### Speaker Notes
> "Thank you. To summarize: AutoHeal AI pairs measurable ML fault diagnostic accuracy with ironclad deterministic safety guards, transparent uncertainty reporting, and complete cryptographic auditability. We are ready for questions or a live walkthrough."
