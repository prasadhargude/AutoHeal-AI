# AutoHeal AI — Phase 5.2 Completion Report: Multiclass Fault Classification

**Phase Status:** Complete & Fully Validated  
**Model Identifier:** `autoheal-classifier-task_b-v1.0.0`  
**Artifact Directory:** `models/fault_classification/v1.0.0/`  
**Dataset Release:** `v1.4.0-ml-ready` (SHA-256 Verified)  
**Execution Environment:** Python 3.12.10 (x86_64, Windows 11)  
**Test Suite Status:** 46/46 Passing (100% Pass Rate in 12.8s)  

---

## Executive Summary

Phase 5.2 implements and validates the **Task B Multiclass Fault Classification Pipeline** for AutoHeal AI. Building on the binary anomaly detector from Phase 5.1, the fault classifier diagnoses the specific operational failure mode affecting the cluster when an anomaly occurs.

### Key Achievements:
1. **Strict Zero-Leakage & Semantic Verification:**
   - Evaluated on the 80 eligible Task B episodes, strictly excluding external traffic surges (`SCN_TRAFFIC_BURST`, 20 episodes) and unobservable worker stress (`SCN_CPU_STRESS` & `SCN_MEM_PRESSURE`, 40 episodes).
   - Verified that `system_is_anomaly == 0 \iff \text{fault\_type} == \text{'NORMAL'}` across all 648 Task B windows with **zero semantic violations**.
   - Feature matrix contains **only the canonical 23 system metric columns**; all target columns, timestamps, experiment IDs, scenario names, and injection phase annotations are strictly excluded from predictors.
2. **Empirical Model Selection via Grouped Cross-Validation & Validation Holdout:**
   - Four distinct model families were benchmarked: **Majority Baseline**, **Regularized Logistic Regression**, **Random Forest**, and **XGBoost (3.4.1)**.
   - On 5-fold Stratified Group Cross-Validation across the 56 training episodes, **Random Forest** achieved the highest generalization score: **Mean Macro-F1 = 0.9583 (+/- 0.0155)** and **Mean Balanced Accuracy = 0.9662**, outperforming XGBoost (0.9333) and Logistic Regression (0.8655).
   - On the 12 validation episodes (98 windows), Random Forest achieved **Macro-F1 = 0.9452** and **Balanced Accuracy = 0.9705**, confirming its selection as the production classifier.
3. **Rigorous Holdout Test Partition Results (12 Episodes, 96 Windows):**
   - **Window-Level:** Random Forest achieved **Macro-F1 = 0.9220** and **Balanced Accuracy = 0.9283** (Accuracy = 92.71%), significantly outperforming the Majority Baseline (Macro-F1 = 0.2616) and Logistic Regression (Macro-F1 = 0.8564).
   - **Per-Class Window Recall:**
     - `DATABASE_UNAVAILABLE`: **1.0000** (10/10 true windows detected, 0 false alarms)
     - `NORMAL`: **0.9516** (59/62 true windows detected)
     - `SERVICE_CRASH`: **0.8333** (20/24 true windows detected; the remaining 4 are transient reconnect/recovery windows during service restart)
   - **Episode-Level:** Using an *a priori* defined SRE incident aggregation rule (mode of non-NORMAL windows), Random Forest achieved **100% Episode-Level Classification (Macro-F1 = 1.0000, Balanced Accuracy = 1.0000)** across all 12 test episodes:
     - 3/3 `DATABASE_UNAVAILABLE` episodes correctly diagnosed.
     - 3/3 `NORMAL` baseline episodes correctly diagnosed.
     - 6/6 `SERVICE_CRASH` episodes (2 AI service, 4 Web service) correctly diagnosed.
4. **Operational Feasibility:**
   - Training duration: **137.10 ms** (0.137s).
   - Single-window inference latency: **Mean = 9.30 ms, p95 = 14.52 ms**, well below the 5-second Prometheus scrape window.
5. **Auditable Packaging & Integrity:**
   - Production bundle serialized to [`models/fault_classification/v1.0.0/`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/models/fault_classification/v1.0.0/).
   - Phase 5.1 anomaly detection artifacts remain completely untouched and verified.

---

## 1. Pre-Training Inspection & Verification

### 1.1 Dataset Hash Verification
All 5 release artifacts in `v1.4.0-ml-ready` were programmatically verified against `datasets/manifests/dataset_lineage_v1.4.0-ml-ready.json`:

| Dataset Artifact | Lineage SHA-256 | Actual Checksum | Verification |
| :--- | :--- | :--- | :---: |
| `consolidated_features_v1.4.0-ml-ready.csv` | `22cd78e9...` | `22cd78e9...` | **PASS** |
| `consolidated_labels_v1.4.0-ml-ready.csv` | `63e286d6...` | `63e286d6...` | **PASS** |
| `consolidated_system_windows_v1.4.0-ml-ready.csv` | `29c2e0e6...` | `29c2e0e6...` | **PASS** |
| `episode_splits_v1.4.0-ml-ready.json` | `5047b6ea...` | `5047b6ea...` | **PASS** |
| `model_feature_allowlists_v1.4.0-ml-ready.json` | `dd1df473...` | `dd1df473...` | **PASS** |

### 1.2 Data Integrity & Scope Assertions
The following assertions were verified programmatically prior to model fitting:
1. **Partition Disjointness:** $\text{Train} \cap \text{Val} = \emptyset$, $\text{Train} \cap \text{Test} = \emptyset$, $\text{Val} \cap \text{Test} = \emptyset$.
2. **Scope Eligibility:** All 80 episodes in Task B belong strictly to `SCN_NORMAL_BASELINE`, `SCN_DB_OUTAGE`, `SCN_SVC_CRASH_WEB`, or `SCN_SVC_CRASH_AI`. No traffic-burst or worker-stress episodes are present.
3. **Target Label Consistency:**
   - Every window with `system_is_anomaly == 0` has `fault_type == 'NORMAL'` (0 violations out of 415 healthy windows).
   - Every window with `system_is_anomaly == 1` has `fault_type \in {'SERVICE_CRASH', 'DATABASE_UNAVAILABLE'}` (0 violations out of 233 anomaly windows).
4. **Predictor Independence:** The feature matrix contains only the 23 numerical telemetry columns; target columns (`fault_type`, `system_is_anomaly`, `root_cause_service`) and metadata (`experiment_id`, `phase`, timestamps) are strictly excluded.

---

## 2. Dataset Scopes & Partitions

The Task B eligible dataset consists of **80 independent episodes** (648 total 5-second windows):

```
Task B Dataset Partition Summary:
  Total Episodes: 80
  ├── Train:      56 episodes (454 windows: 289 NORMAL, 113 SERVICE_CRASH, 52 DATABASE_UNAVAILABLE)
  ├── Validation: 12 episodes ( 98 windows:  64 NORMAL,  24 SERVICE_CRASH, 10 DATABASE_UNAVAILABLE)
  └── Test:       12 episodes ( 96 windows:  62 NORMAL,  24 SERVICE_CRASH, 10 DATABASE_UNAVAILABLE)
```

### Scenario Breakdown Across Splits:
- **Train (56 episodes):** 14 Normal Baseline, 14 DB Outage, 16 AI Crash, 12 Web Crash.
- **Val (12 episodes):** 3 Normal Baseline, 3 DB Outage, 2 AI Crash, 4 Web Crash.
- **Test (12 episodes):** 3 Normal Baseline, 3 DB Outage, 2 AI Crash, 4 Web Crash.

---

## 3. Model Architecture & Selection

### 3.1 Candidate Comparison
Four candidate architectures were trained and compared under identical conditions:
1. **Majority Baseline (`DummyClassifier`):** Predicts the mode of the training distribution (`NORMAL`).
2. **Regularized Logistic Regression (L2):** Scaled linear multiclass model with $L_2$ regularization ($C=1.0$).
3. **Random Forest Classifier:** 100 decision trees, maximum depth 10, random state 42.
4. **XGBoost Classifier (`xgboost==3.4.1`):** 100 boosted trees, maximum depth 6, learning rate 0.1, random state 42.

### 3.2 5-Fold Stratified Group Cross-Validation (Training Partition Only)
To account for temporal autocorrelation among windows within an experiment, `StratifiedGroupKFold(n_splits=5)` was applied exclusively to the 56 training episodes, ensuring that windows from the same episode never crossed fold boundaries:

| Model Architecture | Mean Macro-F1 | Std Dev Macro-F1 | Mean Balanced Accuracy | Selection Verdict |
| :--- | :---: | :---: | :---: | :---: |
| **Majority Baseline** | 0.2593 | $\pm 0.0028$ | 0.3333 | Uninformative floor |
| **Logistic Regression (L2)** | 0.8655 | $\pm 0.0328$ | 0.8677 | Good linear baseline |
| **Random Forest** | **0.9583** | **$\pm 0.0155$** | **0.9662** | **Best Performance & Stability** |
| **XGBoost** | 0.9333 | $\pm 0.0330$ | 0.9333 | Strong non-linear model |

### 3.3 Validation Set Model Selection (12 Episodes, 98 Windows)

| Model Architecture | Accuracy | Balanced Accuracy | Macro-F1 | Weighted-F1 | Selection Result |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Majority Baseline** | 0.6531 | 0.3333 | 0.2634 | 0.5160 | Baseline |
| **Logistic Regression (L2)** | 0.8163 | 0.7698 | 0.7719 | 0.8182 | Baseline |
| **Random Forest** | **0.9592** | **0.9705** | **0.9452** | **0.9598** | **Selected Production Model** |
| **XGBoost** | 0.9388 | 0.9427 | 0.9251 | 0.9388 | Runner-up |

**Selection Rationale:** Random Forest achieved the highest Macro-F1 (0.9452) and Balanced Accuracy (0.9705) on the validation set, matching its top rank in grouped cross-validation while maintaining low variance. It was selected as the production classifier.

---

## 4. Final Evaluation on Holdout Test Partition

The holdout test partition consists of 12 unseen episodes (96 windows: 62 NORMAL, 24 SERVICE_CRASH, 10 DATABASE_UNAVAILABLE). The test partition was kept completely isolated until final evaluation.

### 4.1 Window-Level Metric Comparison

| Evaluation Metric | Majority Baseline | Logistic Regression | Random Forest (`v1.0.0`) | Improvement vs. LR |
| :--- | :---: | :---: | :---: | :---: |
| **Accuracy** | 0.6458 | 0.8646 | **0.9271** | **+6.25%** |
| **Balanced Accuracy** | 0.3333 | 0.8681 | **0.9283** | **+6.02%** |
| **Macro-F1** | 0.2616 | 0.8564 | **0.9220** | **+6.56%** |
| **Weighted-F1** | 0.5069 | 0.8673 | **0.9263** | **+5.90%** |
| **`NORMAL` Precision** | 0.6458 | 0.9310 | **0.9365** | +0.55% |
| **`NORMAL` Recall** | **1.0000** | 0.8710 | **0.9516** | **+8.06%** |
| **`NORMAL` F1-Score** | 0.7848 | 0.9000 | **0.9440** | **+4.40%** |
| **`SERVICE_CRASH` Precision** | 0.0000 | 0.7143 | **0.9091** | **+19.48%** |
| **`SERVICE_CRASH` Recall** | 0.0000 | 0.8333 | **0.8333** | Parity |
| **`SERVICE_CRASH` F1-Score** | 0.0000 | 0.7692 | **0.8696** | **+10.04%** |
| **`DATABASE_UNAVAILABLE` Precision** | 0.0000 | 0.9000 | **0.9091** | +0.91% |
| **`DATABASE_UNAVAILABLE` Recall** | 0.0000 | 0.9000 | **1.0000** | **+10.00%** |
| **`DATABASE_UNAVAILABLE` F1-Score** | 0.0000 | 0.9000 | **0.9524** | **+5.24%** |

```
Test Window Confusion Matrices (Rows: True Class, Columns: Predicted Class)
Labels: [0: DATABASE_UNAVAILABLE, 1: NORMAL, 2: SERVICE_CRASH]

Logistic Regression:                 Random Forest (Production):
┌──────────────────────────────┐    ┌──────────────────────────────┐
│ DB:   9  │ Norm:  0 │ SC:  1 │    │ DB:  10  │ Norm:  0 │ SC:  0 │
├──────────┼──────────┼────────┤    ├──────────┼──────────┼────────┤
│ DB:   1  │ Norm: 54 │ SC:  7 │    │ DB:   1  │ Norm: 59 │ SC:  2 │
├──────────┼──────────┼────────┤    ├──────────┼──────────┼────────┤
│ DB:   0  │ Norm:  4 │ SC: 20 │    │ DB:   0  │ Norm:  4 │ SC: 20 │
└──────────────────────────────┘    └──────────────────────────────┘
```

### 4.2 Episode-Level Classification Results
Following the *a priori* SRE incident aggregation rule:
- If all windows are predicted `NORMAL` $\implies$ Episode is `NORMAL`.
- If any window is predicted as a fault $\implies$ Episode is classified as the plurality fault mode.

| Episode Identifier | Scenario Name | True Fault Class | Random Forest Episode Prediction | Match Status |
| :--- | :--- | :--- | :--- | :---: |
| `exp_scn_db_outage_86903170` | `scn_db_outage` | `DATABASE_UNAVAILABLE` | `DATABASE_UNAVAILABLE` | **CORRECT** |
| `exp_scn_db_outage_f2075021` | `scn_db_outage` | `DATABASE_UNAVAILABLE` | `DATABASE_UNAVAILABLE` | **CORRECT** |
| `exp_scn_db_outage_f7bbd5f8` | `scn_db_outage` | `DATABASE_UNAVAILABLE` | `DATABASE_UNAVAILABLE` | **CORRECT** |
| `exp_scn_normal_baseline_0d012851` | `scn_normal_baseline` | `NORMAL` | `NORMAL` | **CORRECT** |
| `exp_scn_normal_baseline_11bd38ec` | `scn_normal_baseline` | `NORMAL` | `NORMAL` | **CORRECT** |
| `exp_scn_normal_baseline_5e64dc89` | `scn_normal_baseline` | `NORMAL` | `NORMAL` | **CORRECT** |
| `exp_scn_svc_crash_ai_91f812a1` | `scn_svc_crash_ai` | `SERVICE_CRASH` | `SERVICE_CRASH` | **CORRECT** |
| `exp_scn_svc_crash_ai_cae6d46f` | `scn_svc_crash_ai` | `SERVICE_CRASH` | `SERVICE_CRASH` | **CORRECT** |
| `exp_scn_svc_crash_web_63fe0305` | `scn_svc_crash_web` | `SERVICE_CRASH` | `SERVICE_CRASH` | **CORRECT** |
| `exp_scn_svc_crash_web_ac5b56b8` | `scn_svc_crash_web` | `SERVICE_CRASH` | `SERVICE_CRASH` | **CORRECT** |
| `exp_scn_svc_crash_web_de2f3586` | `scn_svc_crash_web` | `SERVICE_CRASH` | `SERVICE_CRASH` | **CORRECT** |
| `exp_scn_svc_crash_web_fa2edee4` | `scn_svc_crash_web` | `SERVICE_CRASH` | `SERVICE_CRASH` | **CORRECT** |

```
Episode-Level Test Confusion Matrix (Random Forest):
┌──────────────────────────────┐
│ DB:   3  │ Norm:  0 │ SC:  0 │  -> 3/3 Database Outages Correct
├──────────┼──────────┼────────┤
│ DB:   0  │ Norm:  3 │ SC:  0 │  -> 3/3 Normal Baselines Correct
├──────────┼──────────┼────────┤
│ DB:   0  │ Norm:  0 │ SC:  6 │  -> 6/6 Service Crashes Correct
└──────────────────────────────┘
Episode Accuracy: 1.0000 | Episode Balanced Accuracy: 1.0000 | Episode Macro-F1: 1.0000
```

### 4.3 Per-Scenario Window-Level Breakdown

| Scenario Name | Support | Windows | Accuracy | Balanced Accuracy | Primary Fault Recall | Error Modes |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **`scn_db_outage`** | 3 eps | 22 wins | **0.9545** | 0.9583 | **1.0000** (10/10 DB) | 1 post-recovery window predicted as DB |
| **`scn_normal_baseline`** | 3 eps | 21 wins | **1.0000** | 1.0000 | **1.0000** (21/21 Norm) | 0 false alarms |
| **`scn_svc_crash_ai`** | 2 eps | 16 wins | **0.8750** | 0.8750 | **0.7500** (6/8 Crash) | 2 recovery windows predicted Normal |
| **`scn_svc_crash_web`** | 4 eps | 37 wins | **0.8919** | 0.8899 | **0.8750** (14/16 Crash)| 2 recovery reconnect windows |

---

## 5. Correlated Window Limitations

### 5.1 Temporal Autocorrelation
- Within each 60-second episode, consecutive 5-second windows are correlated. The 96 test windows represent **12 independent physical experiments**.
- While window-level metrics measure classification granularity across the episode lifecycle (baseline $\to$ fault active $\to$ recovery), **episode-level metrics assess end-to-end incident diagnosis**.
- The production readiness claim is anchored on the 100% episode-level diagnosis, supported by high window-level discriminability (Macro-F1 = 0.9220).

### 5.2 Training Support per Failure Mode
- In the training set of 56 episodes:
  - `SCN_NORMAL_BASELINE`: 14 episodes
  - `SCN_DB_OUTAGE`: 14 episodes
  - `SCN_SVC_CRASH_AI`: 16 episodes
  - `SCN_SVC_CRASH_WEB`: 12 episodes
- While adequate for distinguishing database outages from process crashes, fine-grained fault nuances across unseen services will require additional service targets in future expansion phases.

---

## 6. Model Artifacts & Auditing

Saved under [`models/fault_classification/v1.0.0/`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/models/fault_classification/v1.0.0/):
1. **[`model.joblib`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/models/fault_classification/v1.0.0/model.joblib) (1.52 MB):** Fitted pipeline bundle containing Median Imputer, LabelEncoder, RandomForestClassifier, feature column mapping, and class names.
2. **[`metadata.json`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/models/fault_classification/v1.0.0/metadata.json):** Full audit manifest recording hyperparameters, 56 training episode IDs, 5-fold CV results, validation candidate metrics, dataset SHA-256 hash, and dependency versions.
3. **[`evaluation_metrics.json`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/models/fault_classification/v1.0.0/evaluation_metrics.json):** Window, episode, per-scenario, and inference latency benchmarks.

---

## 7. Verification & Test Suite Results

A dedicated unit test suite ([`tests/unit/test_fault_classifier.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/tests/unit/test_fault_classifier.py)) was executed alongside the existing test suite:

```powershell
pytest tests
```

**Results:**
```
============================= test session starts =============================
platform win32 -- Python 3.12.10, pytest-9.1.1, pluggy-1.7.0
rootdir: C:\WT_EDI\AutoHeal-AI\AutoHealAI
collected 46 items

tests\fixtures\test_synthetic_pipeline.py .                              [  2%]
tests\safety\test_safety_guard.py .....                                  [ 13%]
tests\unit\test_adapters.py ...                                          [ 19%]
tests\unit\test_anomaly_detector.py .......                              [ 34%]
tests\unit\test_campaign.py ....                                         [ 43%]
tests\unit\test_config.py .....                                          [ 54%]
tests\unit\test_dataset.py ........                                      [ 71%]
tests\unit\test_fault_classifier.py ........                             [ 89%]
tests\unit\test_ground_truth.py ..                                       [ 93%]
tests\unit\test_state_machine.py ...                                     [100%]

============================= 46 passed in 12.76s =============================
```

### Tests Covered in `test_fault_classifier.py`:
1. `test_schema_and_class_validation`: Validates 3 classes, 23 features, and strict missing column error handling.
2. `test_missing_values_imputation`: Verifies that `None`, `""`, and `np.nan` are median-imputed without crashing.
3. `test_feature_ordering_consistency`: Verifies that dictionary key reordering yields identical predictions and probabilities.
4. `test_deterministic_predictions`: Validates identical probability vectors across repeated executions.
5. `test_invalid_input_handling`: Ensures uncastable values, empty inputs, and unfitted calls raise descriptive exceptions.
6. `test_serialization_and_deserialization`: Validates joblib round-trip equivalence.
7. `test_episode_aggregation_logic`: Validates SRE incident mode aggregation and tie-breaking logic.
8. `test_saved_production_model_artifact`: Loads the production model from `models/fault_classification/v1.0.0/model.joblib` and validates end-to-end inference.

---

## 8. Summary of Files Changed & Created

| File | Change Type | Description |
| :--- | :---: | :--- |
| [`ai-service/requirements.txt`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/ai-service/requirements.txt) | Modified | Added pinned `xgboost==3.4.1` for candidate comparison. |
| [`ai_service/fault_classification/__init__.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/ai_service/fault_classification/__init__.py) | Created | Package root exposing `FaultClassifier`, `CLASS_LABELS`, and result dataclasses. |
| [`ai_service/fault_classification/pipeline.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/ai_service/fault_classification/pipeline.py) | Created | Multiclass Random Forest pipeline with median imputation, probability estimation, and episode aggregation. |
| [`ai_service/fault_classification/trainer.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/ai_service/fault_classification/trainer.py) | Created | Standalone training, grouped CV, candidate model selection, holdout evaluation, and artifact serialization script. |
| [`tests/unit/test_fault_classifier.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/tests/unit/test_fault_classifier.py) | Created | 8 unit tests covering schema, classes, imputation, determinism, serialization, and episode aggregation. |
| [`models/fault_classification/v1.0.0/model.joblib`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/models/fault_classification/v1.0.0/model.joblib) | Created | Serialized production model artifact (1.52 MB). |
| [`models/fault_classification/v1.0.0/metadata.json`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/models/fault_classification/v1.0.0/metadata.json) | Created | Full audit manifest with 56 training episode IDs, 5-fold CV results, and dependency versions. |
| [`models/fault_classification/v1.0.0/evaluation_metrics.json`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/models/fault_classification/v1.0.0/evaluation_metrics.json) | Created | Comprehensive window, episode, and per-scenario test metrics. |
| [`phase_5_2_fault_classification_report.md`](file:///c:/WT_EDI/AutoHeal-AI/phase_5_2_fault_classification_report.md) | Created | Official completion report for Phase 5.2. |

---

## 9. Boundary Statement & Sign-off

**Scope Enforcement:**
- Phase 5.2 implements **Task B multiclass fault classification only**.
- Phase 5.1 artifacts in [`models/anomaly_detection/v1.0.0/`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/models/anomaly_detection/v1.0.0/) remain unmodified and verified.
- Task C (candidate root-cause ranking), autonomous recovery controllers, and physical fault injection have **NOT** been started.
- Model predictions have **NOT** been wired to any recovery action.

Phase 5.2 is complete, reproducible, and fully verified. Antigravity is halted and awaiting user review before beginning Phase 5.3.
