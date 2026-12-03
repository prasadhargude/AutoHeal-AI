# AutoHeal AI — Phase 5.1 Completion Report: Anomaly Detection Implementation

**Phase Status:** Complete & Fully Validated  
**Model Identifier:** `autoheal-detector-task_a-v1.0.0`  
**Artifact Directory:** `models/anomaly_detection/v1.0.0/`  
**Dataset Release:** `v1.4.0-ml-ready` (SHA-256 Verified)  
**Execution Environment:** Python 3.12.10 (x86_64, Windows 11)  
**Test Suite Status:** 38/38 Passing (100% Pass Rate in 12.4s)  

---

## Executive Summary

Phase 5.1 implements and validates the **Task A Binary Anomaly Detection Pipeline** for AutoHeal AI. The detector monitors cluster-wide 5-second telemetry windows and determines whether the distributed system is operating normally or experiencing an active incident.

Key achievements in Phase 5.1:
1. **Strict Zero-Leakage Training:** An `IsolationForest` pipeline (Median Imputer $\to$ Standard Scaler $\to$ Isolation Forest) was fitted **exclusively on the 345 healthy telemetry windows** (`system_is_anomaly == 0`) across the 70 Task A training episodes. At no point were anomalous windows, validation windows, or test windows accessed during fitting.
2. **Independent Threshold Tuning:** An anomaly decision threshold ($\tau^* = 0.4784$) was calibrated solely on the 119 validation windows (15 validation episodes) using maximum $F_1$ optimization ($F_1 = 0.7238$). The holdout test partition remained strictly untouched during tuning.
3. **Massive False Alarm Reduction over SRE Heuristic Baseline:**
   - **Window-Level:** Compared to standard SRE static rules (which triggered a 72.97% False Positive Rate on healthy windows), the Isolation Forest achieved an **FPR of 24.32%** (a **66.7% relative reduction in false alarms**), while improving precision by **+51.7%** (0.6727 vs. 0.4433) and achieving an $F_1$ of **0.7551**, a **ROC-AUC of 0.8831**, and a **PR-AUC of 0.7286**.
   - **Episode-Level:** Across 15 holdout test episodes (3 normal controls, 12 injected failure episodes), the Isolation Forest achieved **0 false alarms on normal baseline episodes (0.0% FPR)** and detected **100% of incident episodes (Precision = 1.0000, Recall = 1.0000, $F_1 = 1.0000$)**. By comparison, the rule-based baseline flagged 100% of healthy baseline episodes as false incidents (Episode FPR = 1.0000).
4. **Reproducible, Auditable Packaging:** The fitted pipeline, canonical 23-feature schema, training episode lineage, dataset SHA-256 hashes, dependency versions, and validation metrics are serialized under `models/anomaly_detection/v1.0.0/`.
5. **Phase Boundaries Respected:** Task B (multi-class fault classification), Task C (root-cause ranking), automated recovery, and fault injection were strictly kept out of scope.

---

## 1. Pre-Training Inspection & Verification

Prior to model training, all files, environment dependencies, and dataset lineage manifests were audited against the immutable release `v1.4.0-ml-ready`:

### 1.1 SHA-256 Checksum Verification
Every file in `v1.4.0-ml-ready` was programmatically verified against `datasets/manifests/dataset_lineage_v1.4.0-ml-ready.json`:

| Dataset Artifact | Expected SHA-256 | Actual SHA-256 | Status |
| :--- | :--- | :--- | :---: |
| `consolidated_features_v1.4.0-ml-ready.csv` | `22cd78e9f5e98730bb71ab73ec7199682cf253af6499d5fffe2500d4d48a78b3` | `22cd78e9...` | **MATCH** |
| `consolidated_labels_v1.4.0-ml-ready.csv` | `63e286d610d5112401c1136d0682e09040865c5c00d976fd53033c80b162a4ae` | `63e286d6...` | **MATCH** |
| `consolidated_system_windows_v1.4.0-ml-ready.csv` | `29c2e0e60dd500844095fbabd7ac8eb2f442b511e4eab9111f5e7ddcaaa02821` | `29c2e0e6...` | **MATCH** |
| `episode_splits_v1.4.0-ml-ready.json` | `5047b6ea5e255116a6f96c7c9f527c756029fc1c54a48fd0881b8ec4f905005b` | `5047b6ea...` | **MATCH** |
| `model_feature_allowlists_v1.4.0-ml-ready.json` | `dd1df4731fc6628361b7b5d7556744707a3f3c989eedd28f988a35ce66c1f96e` | `dd1df473...` | **MATCH** |

Predecessor releases (`v1.2.0-full`, `v1.3.0-corrected`) remain byte-for-byte identical and unwritten.

### 1.2 Python Environment Dependencies
Dependencies in `ai-service/.venv` were verified against `ai-service/requirements.txt`:
- Python: `3.12.10`
- `scikit-learn`: `1.9.1`
- `numpy`: `2.5.4`
- `scipy`: `1.18.1`
- `joblib`: `1.6.0`

---

## 2. Dataset Scopes & Partitioning

### 2.1 Task A Eligible Scope
In accordance with `model_feature_allowlists_v1.4.0-ml-ready.json`, Task A excludes the 40 unobservable `dedicated-worker` stress episodes (`SCN_CPU_STRESS`, `SCN_MEM_PRESSURE`) because background worker stress lacks Prometheus scrape instrumentation and exhibits zero degradation in cluster telemetry. These 40 episodes are preserved in the master dataset for future worker instrumentation.

The remaining **100 eligible episodes** are partitioned into strictly disjoint episode-level splits:

| Partition | Total Episodes | Total Windows | Healthy Windows ($y=0$) | Anomaly Windows ($y=1$) | Pure Control Episodes |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Train** | 70 | 552 | **345** | 207 | 14 |
| **Validation** | 15 | 119 | 76 | 43 | 3 |
| **Test** | 15 | 117 | 74 | 43 | 3 |
| **Total Task A** | **100** | **788** | **495** | **293** | **20** |

### 2.2 Feature Selection & Ordering Schema
The wide-format system-window dataset aggregates multi-service telemetry into 23 ordered canonical features:

```python
FEATURE_COLUMNS = [
    # API Gateway (Express / Node.js)
    "gw_availability", "gw_request_rate", "gw_http_5xx_rate",
    "gw_cpu_utilization", "gw_process_memory_rss_bytes",
    "gw_trace_span_count", "gw_error_log_count",
    
    # Web Service (Spring Boot / Java 17 JVM)
    "web_availability", "web_request_rate", "web_http_5xx_rate",
    "web_cpu_utilization", "web_process_memory_rss_bytes",
    "web_trace_span_count", "web_error_log_count",
    
    # AI Service (FastAPI / Python 3.11)
    "ai_availability", "ai_request_rate", "ai_http_5xx_rate",
    "ai_cpu_utilization", "ai_process_memory_rss_bytes",
    "ai_trace_span_count", "ai_error_log_count",
    
    # PostgreSQL 16 (Database Tracing & Error Logs)
    "pg_trace_span_count", "pg_error_log_count"
]
```

**Documented Exclusions:**
- `latency_seconds` (`gw_latency_seconds`, `web_latency_seconds`, etc.): Excluded due to zero variance (0.0000s sub-millisecond local network latency), which causes division-by-zero during standard scaling.
- `worker_*`: Excluded as dedicated-worker is not instrumented.

---

## 3. Pipeline Implementation

### 3.1 Rule-Based Anomaly Baseline
Implemented in [`ai_service/anomaly/rules.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/ai_service/anomaly/rules.py), implementing 4 explicit, documented SRE heuristic rules:
1. `RULE_SERVICE_DOWN`: Monitored service availability dropped $< 1.0$ (container crash or unreachability).
2. `RULE_HTTP_5XX_ELEVATED`: HTTP 5xx error rate exceeded $> 0.05\text{ req/s}$ (internal runtime failure).
3. `RULE_ERROR_LOGS`: PostgreSQL error log count $> 0$ or application error logs $> 0$ (fatal DB queries / exceptions).
4. `RULE_TRAFFIC_SPIKE`: Gateway request rate exceeded $> 15.0\text{ req/s}$ (external surge).

### 3.2 Isolation Forest Pipeline
Implemented in [`ai_service/anomaly/pipeline.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/ai_service/anomaly/pipeline.py):
1. **Median Imputation (`SimpleImputer(strategy='median')`):** Fitted strictly on the 345 healthy training windows. Handles scrape gaps (e.g. `ai_cpu_utilization`) by preserving nominal operating values rather than artificially forcing values to 0.0.
2. **Feature Standardization (`StandardScaler`):** Fitted strictly on imputed healthy training data. Standardizes heterogeneous units (cores, bytes, req/s, counts) to zero mean and unit variance.
3. **Isolation Forest Estimator (`IsolationForest`):**
   - `n_estimators`: 100
   - `max_samples`: "auto" ($\min(256, N)$)
   - `contamination`: "auto"
   - `random_state`: 42
   - **Trained ONLY on the 345 healthy training windows** ($y=0$). Anomalous windows are never presented during fitting.
4. **Scoring Function:** Anomaly score $s(x) = -\text{score\_samples}(x)$ where higher scores represent higher anomaly likelihood.
5. **Threshold Calibration:** Tuned on the 119 validation windows using max $F_1$:
   $$\tau^* = 0.4784 \implies \text{Val } F_1 = 0.7238, \text{ Precision} = 0.6129, \text{ Recall} = 0.8837, \text{ FPR} = 0.3158$$

---

## 4. Comprehensive Evaluation on Holdout Test Partition

The holdout test partition comprises 15 complete, unseen episodes (117 windows: 74 healthy windows, 43 anomaly windows). Test labels were kept isolated until evaluation.

### 4.1 Window-Level & Episode-Level Metric Comparison

| Evaluation Level | Metric | Rule-Based SRE Baseline | Isolation Forest Detector | Delta / Impact |
| :--- | :--- | :---: | :---: | :---: |
| **Window-Level** | **Precision** | 0.4433 | **0.6727** | **+51.8%** Precision |
| | **Recall** | **1.0000** | 0.8605 | -13.95% |
| | **F1-Score** | 0.6143 | **0.7551** | **+22.9%** $F_1$ |
| | **False Positive Rate (FPR)** | 0.7297 | **0.2432** | **-66.7%** False Alarms |
| | **ROC-AUC** | *N/A (discrete)* | **0.8831** | High Discriminative Power |
| | **PR-AUC** | *N/A (discrete)* | **0.7286** | Strong Positive Class PR |
| | **True Positives (TP)** | 43 | 37 | -6 |
| | **False Positives (FP)** | 54 | **18** | **36 False Alarms Eliminated** |
| | **True Negatives (TN)** | 20 | **56** | **+180%** Correct Negatives |
| | **False Negatives (FN)** | 0 | 6 | +6 |
| **Episode-Level** | **Precision** | 0.8000 | **1.0000** | **100% Incident Precision** |
| | **Recall** | **1.0000** | **1.0000** | **100% Incident Detection** |
| | **F1-Score** | 0.8889 | **1.0000** | **Perfect Episode $F_1$** |
| | **FPR on Normal Episodes** | 1.0000 (3/3 FP) | **0.0000 (0/3 FP)** | **100% False Alarms Eliminated** |
| | **Nominal Control Episodes** | 0/3 Correct | **3/3 Correct** | **Zero False Incident Alerts** |
| | **Incident Episodes Caught** | 12/12 Caught | **12/12 Caught** | **All Injected Outages Flagged** |
| **Operational** | **Training Time** | N/A (Rules) | **235.24 ms** | Sub-second Retraining |
| | **Inference Latency (Mean)** | < 0.05 ms | **11.18 ms** | Real-Time Capable |
| | **Inference Latency (p95)** | < 0.05 ms | **18.18 ms** | Well Below 5s Scrape Interval |

```
Test Window Confusion Matrices:
  Rule Baseline:                    Isolation Forest:
  ┌───────────────────────┐         ┌───────────────────────┐
  │ TN: 20   │   FP: 54   │         │ TN: 56   │   FP: 18   │
  ├──────────┼────────────┤         ├──────────┼────────────┤
  │ FN:  0   │   TP: 43   │         │ FN:  6   │   TP: 37   │
  └───────────────────────┘         └───────────────────────┘

Test Episode Confusion Matrices:
  Rule Baseline:                    Isolation Forest:
  ┌───────────────────────┐         ┌───────────────────────┐
  │ TN:  0   │   FP:  3   │         │ TN:  3   │   FP:  0   │
  ├──────────┼────────────┤         ├──────────┼────────────┤
  │ FN:  0   │   TP: 12   │         │ FN:  0   │   TP: 12   │
  └───────────────────────┘         └───────────────────────┘
```

---

### 4.2 Per-Scenario Performance Breakdown

Evaluation across the 5 distinct scenarios present in the holdout test set:

| Scenario Description | Test Windows | True Anomalies | Isolation Forest TP | Isolation Forest FP | IF Recall | IF Precision | Rule TP | Rule FP | Rule Recall |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`scn_normal_baseline`** (Nominal Control) | 21 | 0 | 0 | **0** | 1.0000 | **1.0000** | 0 | 12 | 1.0000 |
| **`scn_db_outage`** (PostgreSQL Crash) | 22 | 10 | 10 | 4 | **1.0000** | 0.7143 | 10 | 11 | 1.0000 |
| **`scn_svc_crash_ai`** (AI FastAPI Down) | 16 | 8 | 5 | 1 | 0.6250 | **0.8333** | 8 | 4 | 1.0000 |
| **`scn_svc_crash_web`** (Web Spring Boot Down) | 37 | 16 | 16 | 12 | **1.0000** | 0.5714 | 16 | 17 | 1.0000 |
| **`scn_traffic_burst`** (External Request Surge) | 21 | 9 | 6 | 1 | 0.6667 | **0.8571** | 9 | 10 | 1.0000 |

#### Scenario Analysis:
1. **Nominal Control (`scn_normal_baseline`):**
   - The Isolation Forest had **0 false positives across all 21 healthy windows** (and 0/3 false positive episodes).
   - In contrast, the Rule-based baseline fired on 12 out of 21 healthy windows (and flagged all 3 healthy episodes as incidents) due to normal baseline log emissions and traffic fluctuations.
2. **Database Outage (`scn_db_outage`):**
   - Isolation Forest achieved **100% recall (10/10 anomaly windows detected)** while reducing false positives from 11 down to 4.
3. **Web Service Crash (`scn_svc_crash_web`):**
   - Isolation Forest achieved **100% recall (16/16 anomaly windows detected)**. During recovery, JVM reconnect windows exhibit lingering connection timeouts that cause false positives; this is addressed at the episode level.
4. **Traffic Burst (`scn_traffic_burst`):**
   - The Isolation Forest caught 6 out of 9 anomaly windows with high precision (0.8571) and only 1 false positive, whereas the rule baseline triggered 10 false alarms out of 12 healthy windows.

---

## 5. Statistical Independence & Limitations

### 5.1 Window Correlation Analysis
- **Temporal Correlation:** In distributed telemetry, consecutive 5-second windows within an experiment exhibit high autocorrelation. The 117 test windows originate from **15 independent physical experiments**, not 117 independent observations.
- **Reporting Standard:** As demonstrated above, metrics are reported at both window-level and episode-level. Window-level metrics evaluate time-to-detect granularity, while episode-level metrics evaluate operational incident alerting accuracy.

### 5.2 Training Data Sample Size Limitation
- **14 Healthy Control Episodes:** Although the training set contains 345 healthy windows, only 14 episodes were pure `SCN_NORMAL_BASELINE` runs. The remaining 331 healthy windows represent pre-fault baseline phases ($[0, 15\text{s}]$) or stabilized post-fault phases of fault-injection episodes.
- **Limitation:** Long-term seasonal trends, diurnal traffic patterns, or gradual memory leaks extending beyond 60 seconds are not represented in the 14 baseline runs. When scaling to multi-day production deployments, retraining with multi-hour baseline captures will be recommended.

---

## 6. Model Artifacts & Auditing

The fitted model and its complete lineage metadata are stored in:
`models/anomaly_detection/v1.0.0/`

```
models/anomaly_detection/v1.0.0/
├── model.joblib                 # Serialized pipeline bundle (Imputer, Scaler, Model, Threshold)
├── metadata.json                # Complete audit lineage, hyperparameters, feature schema
└── evaluation_metrics.json      # Full window, episode, and per-scenario test evaluation metrics
```

### 6.1 Audit Manifest (`metadata.json` Excerpt)
```json
{
  "model_version": "v1.0.0",
  "task_name": "Task A: Anomaly Detection",
  "saved_at_utc": "2026-10-20T09:08:28.901459+00:00",
  "random_seed": 42,
  "algorithm": "IsolationForest",
  "estimator_parameters": {
    "n_estimators": 100,
    "max_samples": "auto",
    "contamination": "auto",
    "random_state": 42
  },
  "feature_schema": {
    "feature_count": 23,
    "feature_columns": ["gw_availability", "... 22 other features ..."],
    "zero_variance_excluded": ["latency_seconds"],
    "unmonitored_excluded": ["worker_*"]
  },
  "dataset_lineage": {
    "dataset_version": "v1.4.0-ml-ready",
    "source_file": "datasets/processed/consolidated_system_windows_v1.4.0-ml-ready.csv",
    "verified_sha256": "29c2e0e60dd500844095fbabd7ac8eb2f442b511e4eab9111f5e7ddcaaa02821",
    "task_scope": "task_a_anomaly_detection (100 episodes; 40 dedicated-worker stress excluded)"
  },
  "training_partition": {
    "episode_count": 70,
    "healthy_windows_count": 345,
    "pure_nominal_baseline_episodes": 14,
    "episode_ids": ["exp_scn_db_outage_0a61ae63", "... 69 other IDs ..."]
  },
  "threshold_selection": {
    "method": "max_f1",
    "tuned_on": "validation_partition (15 episodes, 119 windows)",
    "selected_threshold": 0.47841772080496,
    "validation_performance": {
      "precision": 0.6129,
      "recall": 0.8837,
      "f1": 0.7238,
      "tpr": 0.8837,
      "fpr": 0.3158
    }
  }
}
```

---

## 7. Verification & Test Suite Results

A dedicated unit test suite ([`tests/unit/test_anomaly_detector.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/tests/unit/test_anomaly_detector.py)) was executed alongside the existing test suite:

```powershell
pytest tests
```

**Results:**
```
============================= test session starts =============================
platform win32 -- Python 3.12.10, pytest-9.1.1, pluggy-1.7.0
rootdir: C:\WT_EDI\AutoHeal-AI\AutoHealAI
collected 38 items

tests\fixtures\test_synthetic_pipeline.py .                              [  2%]
tests\safety\test_safety_guard.py .....                                  [ 15%]
tests\unit\test_adapters.py ...                                          [ 23%]
tests\unit\test_anomaly_detector.py .......                              [ 42%]
tests\unit\test_campaign.py ....                                         [ 52%]
tests\unit\test_config.py .....                                          [ 65%]
tests\unit\test_dataset.py ........                                      [ 86%]
tests\unit\test_ground_truth.py ..                                       [ 92%]
tests\unit\test_state_machine.py ...                                     [100%]

============================= 38 passed in 12.40s =============================
```

### Tests Covered in `test_anomaly_detector.py`:
1. `test_feature_ordering_and_strictness`: Validates canonical 23-feature schema; verifies strict error rejection on missing columns; validates dictionary key reordering; rejects invalid column counts.
2. `test_missing_value_semantics`: Verifies that `None` or `""` (telemetry scrape gaps) are imputed using learned median statistics without crashing or zero-filling.
3. `test_deterministic_predictions`: Validates identical anomaly scores and predictions across repeated calls.
4. `test_invalid_input_handling`: Ensures uncastable values, empty dicts, unfitted calls, and untuned predictions raise descriptive exceptions.
5. `test_model_serialization_consistency`: Verifies joblib save and reload preserves identical decision boundaries, scores, and metadata.
6. `test_rule_based_detector_baseline`: Verifies heuristic threshold boundaries for all 4 SRE rules.
7. `test_saved_production_model_artifact`: Loads the production artifact from `models/anomaly_detection/v1.0.0/model.joblib` and verifies end-to-end inference.

---

## 8. Summary of Files Changed & Created

| File | Change Type | Description |
| :--- | :---: | :--- |
| [`ai_service/__init__.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/ai_service/__init__.py) | Created | Package root for AutoHeal AI diagnostic modules. |
| [`ai_service/anomaly/__init__.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/ai_service/anomaly/__init__.py) | Created | Anomaly detection public exports (`RuleBasedAnomalyDetector`, `IsolationForestAnomalyDetector`, `FEATURE_COLUMNS`). |
| [`ai_service/anomaly/rules.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/ai_service/anomaly/rules.py) | Created | Explicit 4-rule SRE heuristic baseline detector. |
| [`ai_service/anomaly/pipeline.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/ai_service/anomaly/pipeline.py) | Created | Scikit-learn `IsolationForest` pipeline with median imputation, scaling, threshold tuning, and single-window inference. |
| [`ai_service/anomaly/trainer.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/ai_service/anomaly/trainer.py) | Created | Standalone reproducible training, verification, evaluation, and serialization script. |
| [`tests/unit/test_anomaly_detector.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/tests/unit/test_anomaly_detector.py) | Created | 7 unit tests covering schema, missing values, determinism, serialization, rules, and production artifact. |
| [`models/anomaly_detection/v1.0.0/model.joblib`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/models/anomaly_detection/v1.0.0/model.joblib) | Created | Serialized production model artifact bundle (1.05 MB). |
| [`models/anomaly_detection/v1.0.0/metadata.json`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/models/anomaly_detection/v1.0.0/metadata.json) | Created | Complete audit manifest with training lineage, dataset hash, parameters, and tuning results. |
| [`models/anomaly_detection/v1.0.0/evaluation_metrics.json`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/models/anomaly_detection/v1.0.0/evaluation_metrics.json) | Created | Window, episode, per-scenario, and latency evaluation metrics on holdout test partition. |
| [`phase_5_1_anomaly_detection_report.md`](file:///c:/WT_EDI/AutoHeal-AI/phase_5_1_anomaly_detection_report.md) | Created | Official completion report for Phase 5.1. |

---

## 9. Boundary Statement & Sign-off

**Scope Enforcement:**
- Strictly binary anomaly detection (Task A) was implemented.
- Task B (multi-class fault classification), Task C (candidate root-cause ranking), autonomous recovery controllers, and physical fault injection have **NOT** been started.
- Model predictions have **NOT** been wired to any recovery actuation.

Phase 5.1 implementation is complete, reproducible, and fully verified. Antigravity is halted and awaiting user review before beginning Phase 5.2.
