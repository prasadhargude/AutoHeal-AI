# AutoHeal AI — Timed Demonstration Protocol (5–8 Minutes)

**Approved Project Title:** Autonomous Web Application Recovery System Using AI-Based Fault Diagnosis  
**Demonstration Mode:** Non-Mutating Simulated Lab Environment (`dry_run=True`)  
**Audience:** Evaluators, Academic Examiners, and System Engineers  
**Target Duration:** 5 to 8 Minutes

---

## Demonstration Overview & Objective

This timed walkthrough demonstrates the end-to-end autonomous self-healing closed loop implemented in AutoHeal AI:
1. **Normal Baseline Ingestion**
2. **Controlled Fault Injection** (Lab-only simulated database pool exhaustion)
3. **Sliding-Window Anomaly Detection** (Isolation Forest v1.0.0 on 5s telemetry windows)
4. **Multiclass Fault Classification & Graph Root-Cause Ranking** (Random Forest v1.0.0 & Context Graph)
5. **Deterministic Policy Gating & Safety Invariants** (Allowlist, 60s cooldown, zero live mutation)
6. **Execution Pathway & Dry-Run Safety Outcome**
7. **Multi-Sample Post-Action Verification** (3 consecutive healthy observations, simulated fixture)
8. **Knowledge Base Persistence & Operator Audit Trail** (Append-only JSONL & relational schema)
9. **Research Evaluation & Limitations Summary**

---

## Speaker Timeline & Action Matrix

| Time Window | Demonstration Phase | Speaker Script & Action | Exact Command / UI Action | Expected Output & Evidence |
|---|---|---|---|---|
| **0:00 – 1:00** | **1. Normal Baseline State** | Introduce AutoHeal AI architecture. Inspect running services and verify that nominal telemetry generates no anomalies or unwanted remediations. | `curl -s http://localhost:8000/health`<br/>`curl -s http://localhost:3000/health` | HTTP 200 `{"status":"UP"}` across gateway, web-service, ai-service, and postgres. `is_anomaly=False`. |
| **1:00 – 2:00** | **2. Controlled Fault Injection** | Explain that in enterprise environments, database pool exhaustion causes cascading 5xx spikes. Trigger controlled lab-only simulated database outage. | `python AutoHealAI/scripts/demonstrate_controlled_scenario.py` *(Step 2)* | Ingestion of anomalous window (`web_availability=0.0`, `web_5xx=0.96`, `latency=2.80s`). |
| **2:00 – 3:00** | **3. Anomaly Detection & Alerting** | Point out how Isolation Forest flags the multidimensional deviation without fixed heuristic thresholds. | Inspection of Step 3 output in terminal | `is_anomaly=True`, `anomaly_score=0.6675` exceeding calibrated threshold `0.4784`. |
| **3:00 – 4:15** | **4. Fault Diagnosis & Root Cause Ranking** | Explain how Random Forest classifies the fault type and how the graph ranker pinpoints `postgres` as the root cause over downstream `web-service`. | Inspection of Step 4 output | `predicted_fault=DATABASE_UNAVAILABLE` (conf = 72.8%); Root cause: `#1 postgres` (score=0.6365), `#2 web-service` (score=0.3692). |
| **4:15 – 5:15** | **5. Policy Gating & Safe Execution** | Show that AI never directly executes commands. The deterministic policy gate checks allowlist, cooldown timers, and dry-run safety. | Inspection of Step 5 & 6 output | `Policy Decision: APPROVED`, `Action: RESTART_CONTAINER`, `infrastructure_mutated=False`, `status=SUCCESS`, `latency=35.0ms`. |
| **5:15 – 6:15** | **6. Multi-Sample Verification** | Emphasize that a single 200 OK is insufficient. MultiSampleVerifier polls 3 consecutive intervals to verify genuine recovery. | Inspection of Step 7 output | `consecutive_healthy=3/3`, `status=SUCCESS`, `is_verified=True`. |
| **6:15 – 7:00** | **7. Knowledge Base Persistence & Audit** | Query the Operator Control REST API to demonstrate incident persistence across process boundaries (JSONL file storage & in-memory cache, aligned with PostgreSQL V1–V3 relational schema). | `curl -s http://localhost:8000/api/recovery/history` | Structured JSON with action details, idempotency key, timestamp, and verification status. |
| **7:00 – 8:00** | **8. Research Summary & Limitations** | Conclude with empirical findings: F1 gains (+9pp log modality, +35pp graph RCA), in-process API latency ($p_{50}=17.59\text{ ms}$, $p_{95}=24.19\text{ ms}$), and transparent limitations (telemetry gaps, window-level bootstrap CIs, Minikube pending). | Concluding slide / terminal summary | Presentation of research comparison table and prompt Q&A. |

---

## Step-by-Step Execution Guide

### Automated End-to-End Walkthrough
To execute all 9 steps in a single automated, timed sequence:
```bash
python AutoHealAI/scripts/demonstrate_controlled_scenario.py
```

### Manual Interactive Demonstration

#### 1. Ingest Normal Baseline Telemetry
```bash
python -c "import sys; sys.path.insert(0, 'AutoHealAI'); from recovery_controller.orchestrator import ModelOrchestrator; orch = ModelOrchestrator(); summary = orch.diagnose_window({'gw_availability': 1.0, 'web_availability': 1.0, 'gw_http_5xx_rate': 0.0}); print(f'Anomaly: {summary.is_anomaly}, Fault: {summary.predicted_fault}, Action: None (Nominal)')"
```
**Output:**
```
Anomaly: False, Fault: NORMAL, Action: None (Nominal)
```

#### 2. Trigger Simulated Fault Window
```bash
python -c "import sys; sys.path.insert(0, 'AutoHealAI'); from recovery_controller.orchestrator import ModelOrchestrator; orch = ModelOrchestrator(); summary = orch.diagnose_window({'gw_availability': 0.95, 'web_availability': 0.0, 'web_http_5xx_rate': 0.96, 'web_error_log_count': 84.0}); print(f'Anomaly: {summary.is_anomaly} (Score: {summary.anomaly_score:.4f}), Fault: {summary.predicted_fault} ({summary.fault_confidence:.2%}), Root Cause: {summary.top1_root_cause}')"
```
**Output:**
```
Anomaly: True (Score: 0.6675), Fault: DATABASE_UNAVAILABLE (72.79%), Root Cause: postgres
```

#### 3. Test Safety Gate Cooldown Enforcement (Flapping Prevention)
Immediately re-evaluate the incident to show the safety gate blocking flapping:
```bash
python -c "import sys; sys.path.insert(0, 'AutoHealAI'); from recovery_controller.policy import RecoveryPolicyEngine; from recovery_controller.orchestrator import ModelOrchestrator; from recovery_controller.intake import IncidentContext; p = RecoveryPolicyEngine(); orch = ModelOrchestrator(); inc = IncidentContext(incident_id='demo-01', created_at_utc='2026-10-29T00:00:00Z', last_seen_utc='2026-10-29T00:00:00Z'); diag = orch.diagnose_window({'web_availability': 0.0, 'web_http_5xx_rate': 0.96}); p.record_action_executed('postgres'); res = p.evaluate_incident(inc, diag, {}); print(f'Second action approved: {res.is_approved}, Reason: {res.risk_reason}')"
```
**Output:**
```
Second action approved: False, Reason: Target 'postgres' is in cooldown (60.0s remaining).
```

#### 4. Query Incident History via Operator REST API
```bash
python -c "import sys; sys.path.insert(0, 'AutoHealAI'); from recovery_controller.knowledge_base import IncidentKnowledgeBase; kb = IncidentKnowledgeBase(); print(kb.get_action_statistics())"
```
**Output:**
```
{'total_actions': 1, 'successful': 1, 'failed': 0, 'mutating_actions': 0, 'dry_run_actions': 1}
```

---

## Screenshot Capture Procedure

If presenting via slides or documentation:
1. **Terminal 1:** Run `python AutoHealAI/scripts/demonstrate_controlled_scenario.py` and capture the ANSI-formatted output showing all 9 steps.
2. **Grafana Dashboard (Port 3001):** Navigate to `http://localhost:3001/d/autoheal-system-overview/autoheal-system-overview` to capture the telemetry graphs during nominal and fault intervals.
3. **Operator Swagger UI (Port 8000):** Navigate to `http://localhost:8000/docs` to capture interactive API docs for `/api/incidents` and `/api/recovery/history`.
4. **Trace Waterfall (Tempo via Grafana):** In Grafana Explore -> Tempo -> Query trace ID to demonstrate W3C trace propagation from Gateway -> Web Service -> Postgres.
