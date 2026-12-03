# AutoHeal AI — Known Limitations and Future Work Log

**Approved Project Title:** Autonomous Web Application Recovery System Using AI-Based Fault Diagnosis  
**Document Version:** v1.0.0 (Phase 20 Handover)  
**Date:** 2026-10-29

---

## 1. Validated System Limitations

Every engineering project has empirical boundaries. Rather than obscuring gaps, this log documents known technical and experimental limitations of AutoHeal AI:

### 1. Telemetry Completeness Gap (66.24%)
- **Description:** Across the 1,068 system windows in `consolidated_system_windows_v1.4.0-ml-ready.csv`, 14,424 out of 42,720 audited metric cells are empty or NaN (missingness rate: $0.3376$, completeness: $66.24\%$).
- **Root Cause:** Dedicated Prometheus exporters (`postgres_exporter`, background Celery/worker exporter) were not deployed into the telemetry scrape loop during the initial Phase 4 chaos injection campaigns. Consequently, 9 feature columns (e.g., `pg_availability`, `pg_cpu_utilization`, `worker_availability`) are structurally unobserved and imputed with nominal defaults.
- **Impact:** AI models rely on edge signals (`web_service` error logs, connection pool dropouts, gateway 5xx rates) rather than direct relational database internal engine metrics.

### 2. Kubernetes / Minikube Cluster Runtime Acceptance Pending
- **Description:** Phase 18 delivered complete, modular Kubernetes manifests under `k8s/base` and `k8s/overlays/minikube`. These manifests render valid YAML via `kubectl kustomize` and pass all contract parsing tests.
- **Status:** **Pending external authorization.** In accordance with safety policies, no live mutation of a Kubernetes cluster or host hypervisor was performed in the automated execution environment.
- **Impact:** Cluster-level self-healing (e.g. real Pod deletion and rollout restart via the Kubernetes Python Client in a live Minikube VM) remains validated at the adapter unit test level, not on a physical or virtualized live cluster.

### 3. Episode-Level Statistical Power on Wilcoxon Test
- **Description:** While window-level paired testing with McNemar's test demonstrated strong statistical significance ($p = 6.3 \times 10^{-5}$) for Isolation Forest over static threshold heuristics, the per-episode Wilcoxon signed-rank test on macro $F_1$ yielded $p = 0.355$ ($W = 57.0$).
- **Root Cause:** The held-out test partition contains $n = 21$ episodes. While adequate for window-level evaluation ($n = 159$), sample size $n=21$ lacks statistical power to detect small effect sizes at the aggregated episode level.
- **Impact:** Conclusions regarding anomaly detection superiority are statistically proven at the individual telemetry window granularity, but per-episode variance warrants larger future test campaigns.

### 4. Low Variance in Local Container Bridge Distributed Traces
- **Description:** In local Docker Compose environments, network latency across the `autoheal-network` Linux bridge is sub-millisecond and exhibits zero standard deviation ($0.000\text{ s}$).
- **Impact:** Distributed trace span duration features were excluded from active Random Forest training to prevent zero-variance division. Trace instrumentation provides valuable waterfall visualization in Tempo, but root cause ranking currently leverages service error log counts and topology graph distance rather than trace latency anomalies.

### 5. Defensive Safety Gating Trade-Off (158/159 Blocked Windows)
- **Description:** In the Phase 19/20 safety gate ablation benchmark, 158 out of 159 held-out test windows were blocked or escalated by the policy engine.
- **Analysis:** 98 windows were healthy baseline (where blocking is the correct non-action), 25 were blocked by the 60-second cooldown gate to prevent flapping, and 6 were suppressed due to low model confidence ($<0.65$).
- **Trade-Off:** While this guarantees 100% adherence to safety constraints (zero unintended mutations, zero flapping), it also illustrates the risk of excessive blocking (under-remediation) if operational confidence thresholds or cooldowns are set too strictly.

---

## 2. Recommended Future Work

1. **Integration of `postgres_exporter`:** Add `prometheuscommunity/postgres-exporter` to `docker-compose.yml` to observe active connections, transaction lock wait times, and buffer cache hit ratios directly.
2. **Authorized Minikube Cluster Validation:** With explicit authorization, execute the Phase 18 acceptance plan on a local Minikube cluster: verify Pod rollout restarts, ingress routing, and service mesh fault recovery.
3. **Adaptive Dynamic Cooldowns:** Replace fixed 60-second cooldown timers with an exponential backoff or reinforcement-learning-tuned adaptive cooldown that adjusts based on service recovery velocity.
4. **Extended Multi-Cloud Chaos Testing:** Expand fault injection to simulate cross-availability-zone network latency, DNS resolution failures, and TLS certificate expiration.
