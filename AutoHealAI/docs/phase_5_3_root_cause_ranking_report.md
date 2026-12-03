# AutoHeal AI — Phase 5.3 Completion Report: Candidate Root-Cause Ranking

**Phase Status:** Complete & Fully Validated  
**Model Identifier:** `autoheal-ranker-task_c-v1.0.0`  
**Artifact Directory:** `models/root_cause_ranking/v1.0.0/`  
**Dataset Release:** `v1.4.0-ml-ready` (SHA-256 Verified)  
**Execution Environment:** Python 3.12.10 (x86_64, Windows 11)  
**Test Suite Status:** 53/53 Passing (100% Pass Rate in 13.1s)  

---

## Executive Summary

Phase 5.3 delivers the implementation, validation, and auditable packaging of the **Task C Candidate Root-Cause Ranking Pipeline** for AutoHeal AI. Building on the Phase 5.1 binary anomaly detector and Phase 5.2 multiclass fault classifier, the candidate ranker pinpoints the specific microservice or backing datastore responsible for an operational incident.

### Key Achievements:
1. **Strict Data Contract & Partition Isolation:**
   - Evaluated on the 60 eligible Task C failure episodes across `SCN_DB_OUTAGE` (20), `SCN_SVC_CRASH_AI` (20), and `SCN_SVC_CRASH_WEB` (20).
   - Dedicated-worker stress (`SCN_CPU_STRESS`, `SCN_MEM_PRESSURE`, 40 episodes) and external traffic surges (`SCN_TRAFFIC_BURST`, 20 episodes) remain strictly excluded.
   - The candidate set is verified to be exactly: `api-gateway`, `web-service`, `ai-service`, and `postgres` (4 candidates per ranking instance).
   - Every incident window has exactly one positive root cause (`is_root_cause = 1`) and three negative candidates (`is_root_cause = 0`). Healthy baseline and post-recovery windows (235 windows) are restricted from forced root-cause ranking.
   - Split isolation verified: 42 Train (189 incident windows), 9 Validation (44 incident windows), and 9 Test (40 incident windows) are strictly disjoint at the episode level.
2. **Observability & Feature Representation for PostgreSQL:**
   - PostgreSQL does not emit application-runtime process metrics (e.g., JVM CPU/RAM, HTTP rates) in the Prometheus telemetry stack. Rather than fabricating synthetic signals or treating missingness as a failure signature, the feature representation combines:
     - **Candidate Identity (4 features):** One-hot indicators (`is_api_gateway`, `is_web_service`, `is_ai_service`, `is_postgres`).
     - **Candidate-Local Telemetry (8 features):** Availability, request rates, 5xx error rates, CPU, memory RSS, trace spans, and error logs, plus an explicit missingness indicator `cand_has_telemetry`.
     - **Shared Cluster Dependency Context (9 features):** Monitored signals including API Gateway 5xx rates, Web Service 5xx rates, Web Service DB error logs (reflecting HikariCP database pool timeouts), AI service availability, and PostgreSQL container error logs.
   - Zero-variance latency fields and unmonitored worker metrics were excluded. Ground-truth labels, scenario names, and fault injection phases were strictly excluded from predictors.
3. **Model Selection via Grouped CV & Validation Holdout:**
   - Benchmarked three architectures: **Deterministic SRE Baseline**, **Class-Weighted Logistic Regression**, and **Class-Weighted Random Forest**.
   - On 5-fold Stratified Group Cross-Validation across the 42 training episodes:
     - **Random Forest:** Mean Top-1 Accuracy = **0.9944 (+/- 0.0111)**, Mean MRR = **0.9972**.
     - **Logistic Regression:** Mean Top-1 Accuracy = 0.9359 (+/- 0.0332), Mean MRR = 0.9654.
   - On the 9 validation episodes (44 incident windows):
     - **Random Forest:** Top-1 Accuracy = **1.0000** (44/44), Top-3 Coverage = **1.0000**, MRR = **1.0000**.
     - **Logistic Regression:** Top-1 Accuracy = 0.9318 (41/44), Top-3 Coverage = 1.0000, MRR = 0.9659.
     - **Deterministic Baseline:** Top-1 Accuracy = 0.8409 (37/44), Top-3 Coverage = 0.9318, MRR = 0.9034.
   - Random Forest was selected as the production ranking model.
4. **Holdout Test Partition Results (9 Episodes, 40 Incident Windows, 160 Candidate Rows):**
   - **Window-Level:**
     - **Top-1 Root-Cause Accuracy:** **0.9750** (39/40 windows correct).
     - **Top-3 Root-Cause Coverage:** **1.0000** (40/40 windows have true cause in Top-3).
     - **Mean Reciprocal Rank (MRR):** **0.9875**.
     - **Per-Root-Cause Window Accuracy:**
       - `postgres`: **1.0000** (10/10 true windows top-1)
       - `ai-service`: **1.0000** (9/9 true windows top-1)
       - `web-service`: **0.9524** (20/21 true windows top-1; 1 transient window ranked as rank 2)
   - **Episode-Level (Incident Aggregation):**
     - Using mean candidate confidence across incident windows, Random Forest achieved **100% Episode-Level Ranking Accuracy (Top-1 = 1.0000, Top-3 = 1.0000, MRR = 1.0000)** across all 9 test episodes:
       - 3/3 `postgres` outage episodes correctly ranked #1.
       - 2/2 `ai-service` crash episodes correctly ranked #1.
       - 4/4 `web-service` crash episodes correctly ranked #1.
5. **Operational Feasibility:**
   - Training duration: **209.04 ms** (0.209 s).
   - Single-window ranking latency: **Mean = 10.94 ms, p95 = 15.55 ms**, well within real-time streaming constraints.
6. **Auditable Artifacts & Preservation:**
   - Production bundle serialized under [`models/root_cause_ranking/v1.0.0/`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/models/root_cause_ranking/v1.0.0/).
   - Phase 5.1 (`models/anomaly_detection/v1.0.0/`) and Phase 5.2 (`models/fault_classification/v1.0.0/`) artifacts remain completely intact.
   - Full test suite passes: 53 tests (31 repository/safety/campaign + 7 Task A + 8 Task B + 7 Task C).

---

## 1. Step 1 — Audit the Candidate-Ranking Data

### 1.1 Dataset Release & Lineage Verification
All 5 release artifacts in `v1.4.0-ml-ready` were programmatically verified directly from disk against `datasets/manifests/dataset_lineage_v1.4.0-ml-ready.json` and the previously approved Phase 5.1/5.2 baselines:

| Dataset Artifact | Byte Size | Lineage SHA-256 | Actual Disk SHA-256 | Verification |
| :--- | :---: | :--- | :--- | :---: |
| `consolidated_features_v1.4.0-ml-ready.csv` | 702,581 B | `22cd78e9f5e98730bb71ab73ec7199682cf253af6499d5fffe2500d4d48a78b3` | `22cd78e9f5e98730bb71ab73ec7199682cf253af6499d5fffe2500d4d48a78b3` | **PASS** |
| `consolidated_labels_v1.4.0-ml-ready.csv` | 374,652 B | `63e286d610d5112401c1136d0682e09040865c5c00d976fd53033c80b162a4ae` | `63e286d610d5112401c1136d0682e09040865c5c00d976fd53033c80b162a4ae` | **PASS** |
| `consolidated_system_windows_v1.4.0-ml-ready.csv` | 278,753 B | `29c2e0e60dd500844095fbabd7ac8eb2f442b511e4eab9111f5e7ddcaaa02821` | `29c2e0e60dd500844095fbabd7ac8eb2f442b511e4eab9111f5e7ddcaaa02821` | **PASS** |
| `episode_splits_v1.4.0-ml-ready.json` | 22,677 B | `5047b6ea5e255116a6f96c7c9f527c756029fc1c54a48fd0881b8ec4f905005b` | `5047b6ea5e255116a6f96c7c9f527c756029fc1c54a48fd0881b8ec4f905005b` | **PASS** |
| `model_feature_allowlists_v1.4.0-ml-ready.json` | 3,955 B | `dd1df4731fc6628361b7b5d7556744707a3f3c989eedd28f988a35ce66c1f96e` | `dd1df4731fc6628361b7b5d7556744707a3f3c989eedd28f988a35ce66c1f96e` | **PASS** |

> [!NOTE]
> **Integrity Audit Note:** The physical files on disk have remained completely immutable since their initial release in Phase 4.5. An earlier draft of this report contained transcription errors in four of the hash strings in this table; the disk artifacts have been audited directly via PowerShell `Get-FileHash` and Python `hashlib.sha256` and confirmed 100% identical to the original immutable release `v1.4.0-ml-ready`.

### 1.2 Candidate Set & Invariant Contracts
The dataset audit programmatically asserted:
1. **Candidate Set Completeness:** Every ranking instance consists of exactly 4 services: `['api-gateway', 'web-service', 'ai-service', 'postgres']`.
2. **Single-Positive Invariant:** For all 273 incident windows across the 60 Task C episodes, exactly one candidate has `is_root_cause = 1` and three have `is_root_cause = 0`.
3. **Partition Disjointness & Window Grouping:**
   - 60 eligible episodes: 42 Train, 9 Validation, 9 Test.
   - All candidate rows for a given `(experiment_id, window_index)` and all windows of an experiment reside strictly within the same partition.
4. **Healthy Window Restriction:**
   - Across 508 total windows in the 60 eligible episodes, 235 windows have `is_root_cause == 0` for all 4 candidates (baseline healthy windows and post-recovery windows).
   - These 235 healthy windows are strictly excluded from forced candidate ranking to prevent forced attribution during non-incident periods.
5. **Excluded Scenarios:**
   - Worker stress (`SCN_CPU_STRESS`, `SCN_MEM_PRESSURE`, 40 episodes) and external traffic bursts (`SCN_TRAFFIC_BURST`, 20 episodes) are verified absent from Task C splits.

```
Task C Incident Partitions Summary:
  Train:      42 episodes | 189 incident windows | 756 candidate rows
  Validation:  9 episodes |  44 incident windows | 176 candidate rows
  Test:        9 episodes |  40 incident windows | 160 candidate rows
  Total:      60 episodes | 273 incident windows | 1,092 candidate rows
```

---

## 2. Step 2 — Observability & Feature Design

### 2.1 Observability Audit: The PostgreSQL Telemetry Challenge
In our microservice deployment:
- **`api-gateway` (Node.js/Express):** Emits process CPU, memory RSS, HTTP request rates, 5xx error rates, trace spans, and error logs.
- **`web-service` (Java/Spring Boot):** Emits process CPU, JVM memory, HTTP request/error rates, trace spans, and log events.
- **`ai-service` (Python/FastAPI):** Emits process CPU, memory RSS, HTTP request/error rates, trace spans, and log events.
- **`postgres` (PostgreSQL container):** Does **not** emit JVM or Node process runtime metrics or HTTP request rates in Prometheus. It emits container-level health/availability and database error log events.

**Feature Construction Strategy:**
To enable localization of PostgreSQL outages without fabricating CPU, RAM, or HTTP metrics or treating missing data as a failure:
1. **Candidate Identity (4 features):** One-hot categorical indicators (`is_api_gateway`, `is_web_service`, `is_ai_service`, `is_postgres`).
2. **Candidate-Local Telemetry (8 features):** `availability`, `request_rate`, `http_5xx_rate`, `cpu_utilization`, `process_memory_rss_bytes`, `trace_span_count`, `error_log_count`, and `cand_has_telemetry`.
   - For `postgres`, missing local metrics are explicitly set to `np.nan` and imputed via `SimpleImputer(strategy="median")`.
   - `cand_has_telemetry` is explicitly set to `0.0` for PostgreSQL and `1.0` for instrumented services.
3. **Shared Cluster Dependency Context (9 features):**
   - `cluster_gw_availability`: Downstream gateway health.
   - `cluster_gw_http_5xx_rate`: Upstream client-visible failures.
   - `cluster_web_availability`: Web service process health.
   - `cluster_web_http_5xx_rate`: Downstream error rate from web-service.
   - `cluster_web_error_log_count`: Web service DB connection pool errors (HikariCP connection timeouts during PostgreSQL outages).
   - `cluster_ai_availability`: AI service process health.
   - `cluster_ai_http_5xx_rate`: AI service error rate.
   - `cluster_ai_error_log_count`: AI service log errors.
   - `cluster_pg_error_log_count`: Monitored PostgreSQL error logs.

This 21-dimensional representation provides genuine telemetry evidence: when PostgreSQL fails, `web_availability` remains 1.0 (the Java service is up), but `web_error_log_count` surges with connection pool exceptions and `gw_http_5xx_rate` spikes. This enables the model to identify PostgreSQL as root cause through relational dependency evidence.

---

## 3. Step 3 — Baselines, Training & Model Selection

### 3.1 Model Architectures Evaluated
1. **Deterministic SRE Baseline:**
   - Implements explicit heuristic rules derived from service dependency topology:
     - If `ai_availability < 1.0`: Assign rank 1 to `ai-service`.
     - Else if `web_availability < 1.0`: Assign rank 1 to `web-service`.
     - Else if `web_availability >= 1.0` and `web_error_log_count > 0` or `pg_error_log_count > 0` or `gw_http_5xx_rate > 0`: Assign rank 1 to `postgres`.
     - Else: Assign default ranking (`web-service` > `postgres` > `ai-service` > `api-gateway`).
2. **Class-Weighted Logistic Regression:**
   - Linear scorer with `class_weight="balanced"`, `max_iter=1000`, `C=1.0`, fitted on median-imputed candidate features.
3. **Class-Weighted Random Forest:**
   - Non-linear ensemble with `n_estimators=100`, `max_depth=8`, `class_weight="balanced"`, `random_state=42`.

### 3.2 5-Fold Stratified Group Cross-Validation (Training Split: 42 Episodes)
To prevent data leakage, folds were grouped strictly by `experiment_id` so all windows of an experiment remained in either the train or validation fold.

| Model Candidate | Mean Top-1 Accuracy | Std Top-1 | Mean MRR |
| :--- | :---: | :---: | :---: |
| Logistic Regression Ranker | 0.9359 | $\pm 0.0332$ | 0.9654 |
| **Random Forest Ranker** | **0.9944** | **$\pm 0.0111$** | **0.9972** |

### 3.3 Validation Partition Evaluation (9 Episodes, 44 Incident Windows)
The validation holdout was evaluated prior to touching the test partition:

| Model | Window Top-1 | Window Top-3 | Window MRR | `postgres` Top-1 | `ai-service` Top-1 | `web-service` Top-1 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Deterministic SRE Baseline | 0.8409 | 0.9318 | 0.9034 | 1.0000 (10/10) | 0.7000 (7/10) | 0.8333 (20/24) |
| Logistic Regression Ranker | 0.9318 | 1.0000 | 0.9659 | 1.0000 (10/10) | 0.7000 (7/10) | 1.0000 (24/24) |
| **Random Forest Ranker** | **1.0000** | **1.0000** | **1.0000** | **1.0000 (10/10)** | **1.0000 (10/10)** | **1.0000 (24/24)** |

**Selection Decision:** Random Forest achieved zero classification error across all 44 validation incident windows, decisively outperforming the linear scorer and the heuristic baseline.

---

## 4. Step 4 — Holdout Test Partition Evaluation

### 4.1 Window-Level Test Results (40 Windows, 160 Candidate Rows)

| Metric | Deterministic Baseline | Logistic Regression | Random Forest (Production) |
| :--- | :---: | :---: | :---: |
| **Top-1 Accuracy** | 0.8750 (35/40) | 0.9000 (36/40) | **0.9750 (39/40)** |
| **Top-3 Coverage** | 0.9250 (37/40) | 1.0000 (40/40) | **1.0000 (40/40)** |
| **Mean Reciprocal Rank (MRR)** | 0.9188 | 0.9417 | **0.9875** |
| `postgres` Top-1 Accuracy | 1.0000 (10/10) | 1.0000 (10/10) | **1.0000 (10/10)** |
| `ai-service` Top-1 Accuracy | 0.6667 (6/9) | 0.6667 (6/9) | **1.0000 (9/9)** |
| `web-service` Top-1 Accuracy | 0.9048 (19/21) | 0.9524 (20/21) | **0.9524 (20/21)** |

### 4.2 Incident-Level (Episode Aggregation) Results
In production SRE operations, candidate rankings across active incident windows are aggregated by computing the mean predicted candidate score across the episode.

| Metric | Deterministic Baseline | Logistic Regression | Random Forest (Production) |
| :--- | :---: | :---: | :---: |
| **Episode Top-1 Accuracy** | 1.0000 (9/9) | 1.0000 (9/9) | **1.0000 (9/9)** |
| **Episode Top-3 Coverage** | 1.0000 (9/9) | 1.0000 (9/9) | **1.0000 (9/9)** |
| **Episode MRR** | 1.0000 | 1.0000 | **1.0000** |
| `postgres` Episodes | 3/3 (1.0000) | 3/3 (1.0000) | **3/3 (1.0000)** |
| `ai-service` Episodes | 2/2 (1.0000) | 2/2 (1.0000) | **2/2 (1.0000)** |
| `web-service` Episodes | 4/4 (1.0000) | 4/4 (1.0000) | **4/4 (1.0000)** |

### 4.3 Detailed Test Episode Diagnoses & Ranked Candidates

All 9 test episodes with their ranked candidate order, true cause rank, and candidate mean scores:

| Episode ID | Scenario | True Root Cause | Predicted Top-1 | Full Predicted Ranking | True Rank | Mean Candidate Scores [gw, web, ai, pg] | Windows |
| :--- | :--- | :---: | :---: | :--- | :---: | :---: | :---: |
| `exp_scn_db_outage_86903170` | `SCN_DB_OUTAGE` | `postgres` | `postgres` | `postgres` > `web` > `gw` > `ai` | 1 | [0.0125, 0.0161, 0.0016, 0.9527] | 4 |
| `exp_scn_db_outage_f2075021` | `SCN_DB_OUTAGE` | `postgres` | `postgres` | `postgres` > `ai` > `web` > `gw` | 1 | [0.0073, 0.0231, 0.0245, 0.9684] | 3 |
| `exp_scn_db_outage_f7bbd5f8` | `SCN_DB_OUTAGE` | `postgres` | `postgres` | `postgres` > `ai` > `gw` > `web` | 1 | [0.0033, 0.0000, 0.0245, 0.9861] | 3 |
| `exp_scn_svc_crash_ai_91f812a1` | `SCN_SVC_CRASH_AI` | `ai-service` | `ai-service` | `ai` > `postgres` > `web` > `gw` | 1 | [0.0072, 0.0151, 0.9451, 0.0494] | 5 |
| `exp_scn_svc_crash_ai_cae6d46f` | `SCN_SVC_CRASH_AI` | `ai-service` | `ai-service` | `ai` > `web` > `postgres` > `gw` | 1 | [0.0034, 0.0866, 0.7788, 0.0666] | 4 |
| `exp_scn_svc_crash_web_63fe0305` | `SCN_SVC_CRASH_WEB` | `web-service` | `web-service` | `web` > `ai` > `postgres` > `gw` | 1 | [0.0051, 0.9996, 0.0252, 0.0220] | 5 |
| `exp_scn_svc_crash_web_ac5b56b8` | `SCN_SVC_CRASH_WEB` | `web-service` | `web-service` | `web` > `ai` > `postgres` > `gw` | 1 | [0.0037, 0.9995, 0.1250, 0.0467] | 5 |
| `exp_scn_svc_crash_web_de2f3586` | `SCN_SVC_CRASH_WEB` | `web-service` | `web-service` | `web` > `postgres` > `ai` > `gw` | 1 | [0.0103, 0.9206, 0.1378, 0.1683] | 5 |
| `exp_scn_svc_crash_web_fa2edee4` | `SCN_SVC_CRASH_WEB` | `web-service` | `web-service` | `web` > `postgres` > `ai` > `gw` | 1 | [0.0084, 0.9923, 0.0548, 0.0579] | 6 |

### 4.4 Error & Discrepancy Analysis
- **Single Window Discrepancy in `exp_scn_svc_crash_web_de2f3586` (Window 1):**
  - In this initial window of the web-service crash, the web service process crash had just been initiated by the fault injector. Container availability was already reporting 0, but Prometheus had not yet scraped the new state for all endpoints.
  - The model assigned `postgres` rank 1 (score 0.44) and `web-service` rank 2 (score 0.41), resulting in Rank 2 for the true cause.
  - In the subsequent 4 windows of the episode, the model correctly and unambiguously ranked `web-service` as rank 1 (score > 0.98), yielding a decisive aggregate Top-1 diagnosis (`web-service` score 0.9206 vs `postgres` 0.1683).
- **Zero PostgreSQL Misattributions:** In all 10 PostgreSQL incident windows across the 3 test episodes, PostgreSQL was ranked Top-1 with mean confidence > 0.95.

### 4.5 Latency & Operational Performance
Benchmarked across 200 consecutive ranking inferences on standard CPU:
- **Training Duration:** **209.04 ms** (0.209 s)
- **Single-Window Ranking Latency:**
  - Mean: **10.94 ms**
  - Median: **10.32 ms**
  - p95: **15.55 ms**
  - p99: **24.80 ms**
- **SLA Assessment:** Latency is less than 0.4% of the 5-second Prometheus collection interval, supporting near-instantaneous incident localization.

---

## 5. Step 5 — Saved Model Artifacts & Audit Trail

The finalized candidate ranking pipeline is packaged and stored under [`models/root_cause_ranking/v1.0.0/`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/models/root_cause_ranking/v1.0.0/).

### 5.1 Artifact Files and SHA-256 Hashes

| File | Exact Byte Size | Size (KB / MB) | SHA-256 Checksum | Description |
| :--- | :---: | :---: | :--- | :--- |
| `model.joblib` | 437,255 B | 427.01 KB (0.42 MB) | `C684F53B92DB89FDCA5530D77BE890D8EF423A9E954E51E4A527A188EF6D139D` | Serialized scikit-learn bundle (SimpleImputer + RandomForestClassifier) |
| `metadata.json` | 6,160 B | 6.02 KB | `00C665D4112A59A2DEFC261D52CCCE0FEB96E59E096F6CD61B9663910BB99A2C` | Model metadata, 21-feature schema, hyperparameters, split IDs, dependency versions |
| `evaluation_metrics.json` | 9,711 B | 9.48 KB | `A97F461558DC678A3BDC84474477A7985D42E75B29D363B618B5A46E7B1C1FD6` | Complete window-level and episode-level holdout metrics and diagnoses |

> [!NOTE]
> **Artifact Size Discrepancy Resolution:** An earlier draft incorrectly referenced `1.06 MB` for `model.joblib`, which was the file size of the Phase 5.1 anomaly detection Isolation Forest artifact (`models/anomaly_detection/v1.0.0/model.joblib`, 1,049,101 bytes = 1.05 MB). The actual disk artifact for Task C is exactly **437,255 bytes (427.01 KB)** with SHA-256 `C684F53B92DB89FDCA5530D77BE890D8EF423A9E954E51E4A527A188EF6D139D`. Re-execution of the test partition using this exact artifact in memory verified 100% numerical identity with all reported evaluation metrics.

### 5.2 Feature Schema Definition (21 Features)
```json
[
  "is_api_gateway",
  "is_web_service",
  "is_ai_service",
  "is_postgres",
  "cand_availability",
  "cand_request_rate",
  "cand_http_5xx_rate",
  "cand_cpu_utilization",
  "cand_process_memory_rss_bytes",
  "cand_trace_span_count",
  "cand_error_log_count",
  "cand_has_telemetry",
  "cluster_gw_availability",
  "cluster_gw_http_5xx_rate",
  "cluster_web_availability",
  "cluster_web_http_5xx_rate",
  "cluster_web_error_log_count",
  "cluster_ai_availability",
  "cluster_ai_http_5xx_rate",
  "cluster_ai_error_log_count",
  "cluster_pg_error_log_count"
]
```

### 5.3 Preservation of Existing Model Artifacts
Existing baseline models remain untouched and verified:
- **Phase 5.1 Anomaly Detection:** `models/anomaly_detection/v1.0.0/` (Untouched, verified).
- **Phase 5.2 Fault Classification:** `models/fault_classification/v1.0.0/` (Untouched, verified).

---

## 6. Step 6 — Boundaries, Limitations & Next Phase Readiness

### 6.1 Strict Boundaries Observed
- **Root-Cause Ranking Only:** No autonomous recovery controllers, restart actuators, or self-healing triggers were implemented or connected to model outputs.
- **No Physical Fault Injection:** No physical chaos injection or destructive operations were run against live infrastructure during Phase 5.3.
- **Strictly Disjoint Evaluation:** The holdout test partition remained completely untouched during model selection and hyperparameter configuration.

### 6.2 Uncertainty & Limitations
1. **Sample Size & Holdout Scope:**
   While the model achieved **100% Episode-Level Top-1 Accuracy** across all 9 test episodes and **97.5% Window-Level Top-1 Accuracy**, 9 holdout episodes (3 DB outage, 2 AI crash, 4 Web crash) represent a focused test set. These results should not be interpreted as empirical proof of flawless ranking on novel topologies or untested composite failures.
2. **Correlated Windows:**
   The 40 incident test windows are temporally correlated observations drawn from 9 independent episodes. Window-level accuracy should always be contextualized alongside episode-level incident aggregation.
3. **PostgreSQL Telemetry Dependency:**
   Because PostgreSQL lacks direct runtime process telemetry, its ranking depends on relational dependency signals (web-service DB error logs, gateway 5xx spikes). In a scenario where upstream services fail to log or emit errors during a database outage, root-cause localization confidence would degrade.

---

## 7. Test Suite Summary

The entire AutoHeal AI test suite was executed in the production Python 3.12 environment:
```
c:\WT_EDI\AutoHeal-AI\AutoHealAI\ai-service\.venv\Scripts\python.exe -m pytest tests -v
============================= 53 passed in 13.13s =============================
```
- **Task C Unit Tests:** 7/7 passing in [`tests/unit/test_root_cause_ranker.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/tests/unit/test_root_cause_ranker.py).
- **Task B Unit Tests:** 8/8 passing in [`tests/unit/test_fault_classifier.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/tests/unit/test_fault_classifier.py).
- **Task A Unit Tests:** 7/7 passing in [`tests/unit/test_anomaly_detector.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/tests/unit/test_anomaly_detector.py).
- **Safety & Campaign Tests:** 31/31 passing across safety guard, state machine, dataset pipeline, adapters, and ground truth logging.

---

## Sign-Off Gate

All requirements for Phase 5.3 have been satisfied:
- Data contract, candidate completeness, and partition isolation verified.
- PostgreSQL observability handled transparently without synthetic metrics.
- SRE deterministic baseline and supervised ranking models benchmarked.
- Evaluation metrics, ranked test incident table, and uncertainty analysis reported.
- Production model artifacts saved under `models/root_cause_ranking/v1.0.0/` with verified checksums.
- Existing models and dataset releases preserved without modification.

**Phase 5.3 is complete. Halting for user review before proceeding to Phase 6.**
