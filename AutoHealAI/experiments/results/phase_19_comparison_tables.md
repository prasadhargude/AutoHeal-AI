# AutoHeal AI — Phase 19 Research Evaluation Report

**Generated:** 2026-11-01T09:14:19.548280+00:00  
**Dataset Lineage:** `v1.4.0-ml-ready` | **Random Seed:** 42  

### Dataset Partition Reconciliation
- **Total Windows Audited:** 1068 across 140 episodes
- **Training Partition:** 748 windows (98 episodes, 70.0%) — model training and representation learning
- **Validation Partition:** 161 windows (21 episodes, 15.1%) — hyperparameter tuning, threshold calibration, feature selection
- **Held-Out Test Partition:** 159 windows (21 episodes, 14.9%) — frozen, untouched benchmark partition

---

## 1. Anomaly Detection: Fixed Thresholds vs. Isolation Forest

| Model | Accuracy | Precision | Recall | F1-Score | 95% Bootstrap CI (F1) | FPR |
|---|---|---|---|---|---|---|
| **Isolation Forest (Trained v1.0.0)** | 0.7233 | 0.6491 | 0.6066 | **0.6271** | [0.5242, 0.7231] | 0.2041 |
| Fixed Threshold Heuristics | 0.5094 | 0.432 | 0.8852 | 0.5806 | [0.4914, 0.6599] | 0.7245 |

- **Paired McNemar's Test:** Statistic = 16.0147, p-value = 6.3e-05 (Significant: True)
- **Wilcoxon Signed-Rank Test (per-episode F1):** Statistic = 57.0, p-value = 0.354878

---

## 2. Fault Classification: Rules vs. Random Forest vs. Decision Tree

| Model | Overall Accuracy | Macro F1 | Weighted F1 | 95% Bootstrap CI (Macro F1) |
|---|---|---|---|---|
| **Random Forest (Trained v1.0.0)** | **0.9318** | **0.8977** | **0.9321** | [0.8182, 0.9594] |
| Decision Tree Baseline (Depth=5) | 0.8939 | 0.8397 | 0.8951 | [0.7413, 0.9138] |
| SRE Rule-Based Heuristics | 0.3636 | 0.3579 | 0.4621 | [0.2676, 0.4429] |

### Per-Class F1 Scores (Random Forest)
- `DATABASE_UNAVAILABLE`: 0.8696 (Prec: 0.7692, Rec: 1.0)
- `SERVICE_CRASH`: 0.8696 (Prec: 0.9091, Rec: 0.8333)
- `NORMAL`: 0.9538 (Prec: 0.9588, Rec: 0.949)

---

## 3. Root-Cause Ranking: Feature-Only vs. Dependency-Aware

| Ranker Formulation | Top-1 Accuracy | Top-2 Accuracy | MRR (Mean Reciprocal Rank) | Evaluated Windows |
|---|---|---|---|---|
| **Dependency-Aware (Cluster Graph Context)** | **0.9412** | **1.0** | **0.9706** | 34 |
| Feature-Only Local Metrics | 0.5882 | 0.7647 | 0.7377 | 34 |

---

## 4. Modality Ablation (Signal Sensitivity)

| Feature Modality | Precision | Recall | Anomaly F1-Score |
|---|---|---|---|
| Metrics Only (Availability, Rates, CPU, Memory) | 0.617 | 0.4754 | 0.537 |
| Metrics + Error Logs | 0.6491 | 0.6066 | 0.6271 |
| **Combined Multimodal (Metrics + Logs + Traces)** | **0.6491** | **0.6066** | **0.6271** |

---

## 5. Recovery Decisions: With Safety Gate vs. Without Gate (Simulation Only)

| Metric | With Safety Gate (AutoHeal AI) | Without Safety Gate (Naive Agent Simulation) |
|---|---|---|
| Total Windows Evaluated | 159 | 159 |
| Actions Approved (Dry-Run) | 1 | 32 |
| Actions Blocked / Escalated | **158** | 0 |
| Low-Confidence Diagnoses Suppressed | 6 | 0 (Dispatched unsafely) |
| Cooldown Violations Prevented | 25 | 23 (Flapping) |
| Unallowlisted Targets Dispatched | **0 (Zero)** | 6 |
| Infrastructure Mutation Risk | **Zero (0.0%)** | HIGH |

### Nuanced Interpretation of Safety Gate Ablation (158/159 Blocked Windows)
The blocking of 158 out of 159 windows reflects intentional architectural constraints:
1. **Nominal Windows (98 windows):** In unperturbed baseline conditions, blocking actions is the ground-truth correct non-action, preventing erroneous interventions.
2. **Cooldown Suppression (25 windows):** During sustained fault episodes spanning consecutive 5-second windows, the 60-second cooldown gate blocks follow-up actions once a remediation has been dispatched, successfully preventing flapping cycles.
3. **Low-Confidence Gating (6 windows):** Diagnoses with confidence below 0.65 are suppressed to prevent misdirected actions.
4. **Operational Trade-Off:** While this demonstrates 100% adherence to safety constraints (zero unallowlisted actions, zero uncontrolled mutations), high blocking rates reflect strict defensive gating rather than diagnostic accuracy. An overly restrictive gate risks under-remediation (inaction on genuine degradations); operational deployment requires balancing safety invariants against responsiveness.

> **Safety Notice:** Safety gate was evaluated in non-executing simulation mode only. Safety gates are never disabled for real cluster remediation.
