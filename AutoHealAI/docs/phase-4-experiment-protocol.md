# AutoHeal AI — Phase 4 Experiment Protocol & Research Guidelines
**Scientific Methodology, Temporal Alignment, Isolation, and Reproducibility**  
**Version:** 1.0.0  
**Status:** Canonical Reference  

---

## 1. Experimental Timeline & Temporal Resolution

AutoHeal AI's Prometheus observability pipeline operates on a **5.0-second global scrape interval**. To ensure sufficient discrete telemetry observations during all phases, every controlled experiment enforces the following temporal structure:

```
[Baseline Observation: 20s] ──► [Fault Injection: 20s] ──► [Restoration & Post-Fault Observation: 20s]
      (4 discrete windows)           (4-5 discrete windows)              (4-5 discrete windows)
```

### 1.1 Temporal Window Definitions
- **Window Size:** 5.0 seconds (aligned with Prometheus TSDB step).
- **BASELINE:** Normal, fault-free operating conditions. Used for Isolation Forest anomaly detection training.
- **PRE_FAULT:** Transition interval immediately preceding fault activation.
- **FAULT_ACTIVE:** Confirmed interval where the fault condition is active on the target.
- **POST_FAULT:** Interval following verified cleanup and service restoration. Verifies return to baseline.

---

## 2. Research Safety & Isolation Protocol

To ensure valid scientific results and avoid inter-experiment contamination:

1. **Pre-Experiment Isolation:**
   - Preflight check confirms all 9 containers are running and healthy.
   - Prometheus active targets API is polled: 5/5 scrape targets must report status `UP`.
2. **Post-Experiment Quenching Period:**
   - A minimum of 15 seconds of stabilization time must elapse between consecutive experiments.
   - Cleanup is verified by polling `docker inspect` health status and Prometheus `up == 1`.
3. **Random Seed Management:**
   - Any randomized parameter (traffic distribution, interval jitter) must record its `random_seed` in the manifest for deterministic reproduction.
4. **Episode Splitting (Preventing Train/Test Leakage):**
   - **Crucial ML Rule:** When training future models, whole experiment episodes must be partitioned together using GroupKFold (`group=experiment_id`). Individual time-window rows from the same experiment must NEVER be randomly split across train and test sets.

---

## 3. Campaign Scaling Guidelines

- **Pilot Phase (Current):** Execute single, verified pilot runs per scenario family to prove safety, telemetry completeness, cleanup, and dataset formatting.
- **Full Campaign Target:** 25–30 independent repetitions per supported fault scenario across varied load profiles, yielding approximately 3,000–4,000 labeled 5-second feature windows for model training.
