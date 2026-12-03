# AutoHeal AI — Official Demonstration Protocol & Execution Guide

**Project Title:** *Autonomous Web Application Recovery System Using AI-Based Fault Diagnosis*  
**Architecture:** Enterprise Distributed Multi-Tier Application & Autonomous Recovery Engine

---

## 1. Architectural Overview & System Separation

To ensure enterprise realism and maintain production security standards, AutoHeal AI separates concerns into two distinct planes:

```mermaid
flowchart TD
    subgraph AppPlane["APPLICATION PLANE (User-Facing / Business Tier)"]
        GW["API Gateway (:3000)<br/>Express Node.js"]
        WEB["Web Application (:8080)<br/>Spring Boot 4"]
        DB["Relational Database (:5432)<br/>PostgreSQL 16"]
        GW --> WEB
        WEB --> DB
    end

    subgraph SREPlane["CONTROL & RECOVERY PLANE (Operations / SRE Tier)"]
        MON["ServiceMonitor<br/>(3s Continuous Probing)"]
        AI["AI Diagnostic Suite<br/>(Isolation Forest + Random Forest)"]
        POL["Policy Engine<br/>(7 Deterministic Safety Gates)"]
        EXEC["Docker Execution Adapter<br/>(Verified Label/ID Guard)"]
        PORTAL["SRE Operations Portal (:8000)<br/>React + FastAPI Admin UI"]
        PDF["Incident Report Service<br/>(Cryptographic PDF Generator)"]

        MON --> AI
        AI --> POL
        POL --> EXEC
        MON --> PORTAL
        EXEC --> PDF
    end

    EXEC -.->|"Live Restart Mutation"| WEB
    MON -.->|"Non-Intrusive Liveness Probe"| WEB
    MON -.->|"Database Liveness Probe"| DB
```

1. **The Application Plane:**
   - The user-facing web services (`web-service`, `api-gateway`, `postgres`) handle business operations. End-users interact strictly with this tier and never see internal recovery infrastructure, fault injectors, or incident logs.
2. **The Control / SRE Plane:**
   - The administrative operations tier (`AutoHeal AI SRE Portal` on port 8000) continuously monitors cluster health, executes AI root-cause diagnosis upon failure, enforces safety guardrails, triggers recovery, and generates official downloadable PDF audit reports.
3. **Fault Injection Tooling:**
   - Realistic fault injection is triggered from dedicated operator tooling / CLI scripts—never from consumer web buttons.

---

## 2. Prerequisites & Preparation

Open PowerShell as Administrator (or standard user with Docker Desktop running):

```powershell
cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
$env:PYTHONPATH="."
```

Ensure Docker Desktop is running (`docker ps` returns active daemon).

---

## 3. Step-by-Step Live Demonstration Protocol

### Step 1: Launch the AutoHeal AI SRE Operations Portal

Start the SRE Operations Portal and background monitor:

```powershell
cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
python scripts/start_dashboard.py
```

- This starts the administrative portal on port 8000 and **automatically opens your web browser to `http://localhost:8000`**.
- In the browser, you will see the **Infrastructure Monitor & Liveness** view showing all monitored services (`web-service`, `api-gateway`, `postgres`, `autoheal-demo-target`) with nominal green `UP` status.

---

### Step 2: Inject the Controlled Fault (Terminal Execution)

Open a **second PowerShell terminal** and inject a real-world service crash into the monitored environment.

#### Option A: Live Isolated Docker Container (Recommended)

1. Launch the disposable target container:
   ```powershell
   cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
   docker-compose -p autoheal-demo -f docker-compose.demo.yml up -d
   ```

2. Confirm it is healthy:
   ```powershell
   Invoke-RestMethod -Uri "http://127.0.0.1:8081/health"
   # Output: status: UP, code: 200
   ```

3. Inject the real-world HTTP 503 outage:
   ```powershell
   Invoke-RestMethod -Uri "http://127.0.0.1:8081/fault/inject" -Method POST -ContentType "application/json" -Body '{"target":"autoheal-demo-target","fault_type":"HTTP_503_OUTAGE"}'
   ```

4. Confirm the service is now degraded:
   ```powershell
   Invoke-RestMethod -Uri "http://127.0.0.1:8081/health"
   # Output: HTTP Error 503: Service Unavailable
   ```

#### Option B: Automated End-to-End Orchestrator

Alternatively, run the complete verified acceptance pipeline in one command:
```powershell
$env:AUTOHEAL_RECOVERY_ENABLED="true"
$env:PYTHONPATH="."
python scripts/run_isolated_live_acceptance.py --mode isolated-live --confirm-target autoheal-demo-target --auto-confirm
```

---

### Step 3: Observe the Autonomous Self-Healing Sequence

Switch to your browser at **`http://localhost:8000`** and observe the automated sequence:

1. **Automated Incident Detection:**
   - The probe failure counter advances: `1 / 3` → `2 / 3` → `3 / 3`.
   - The service badge transitions from `UP` to `DEGRADED` to `DOWN`.
   - A yellow banner appears: **`Active Incident Detected: inc-...`**.
2. **Multi-Model AI Diagnosis:**
   - **Task A (Anomaly Detector):** Isolation Forest detects nominal baseline violation (Score: `0.544` > `0.478`).
   - **Task B (Fault Classifier):** Random Forest classifies the fault as **`SERVICE_CRASH`** with **`90.9% Confidence`**.
   - **Task C (Root Cause Ranker):** Graph-context ranker (non-GNN) localizes root cause to `autoheal-demo-target` (Margin: `0.983`).
   - **Integrity Guard:** Verifies zero contradictory diagnoses across models.
3. **Deterministic Safety Policy Evaluation:**
   - Checks all 7 gates:
     - Gate 1: Anomaly confirmed (`is_anomaly=True`).
     - Gate 2: Non-contradictory hypotheses.
     - Gate 3: Confidence (`0.909`) exceeds minimum threshold (`0.65`).
     - Gate 4: Target allowlist verified.
     - Gate 5 & 6: Cooldown and hourly budget satisfied.
     - Gate 7: Action compatibility verified → **`RESTART_CONTAINER` APPROVED**.
4. **Isolated Live Execution:**
   - `DockerExecutionAdapter` inspects container labels, verifies container ID, and executes `docker restart -t 5 <container_id>` in `6.05 seconds`.
5. **Sustained Recovery Verification:**
   - Evaluates 3 consecutive healthy probes (`HTTP 200 OK`).
   - Service state returns to **`UP`** (Green).
   - Incident closes with terminal outcome **`RESOLVED_AFTER_RECOVERY`**.

---

### Step 4: Inspect the Dedicated Problem & Solution Report

In the SRE Portal, click the top navigation tab:  
👉 **`📑 Incident Audit & Technical Reports`**

Review the two side-by-side technical panels:

#### 🚨 Panel 1: Problem Report (Root Cause Diagnosis)
- **Target Component:** `autoheal-demo-target`
- **Observed Symptoms:** HTTP 503 Outage across 3 consecutive debounced probes.
- **Telemetry Indicators:** Availability `0.0%`, HTTP 5xx Rate `40.0%`, Process RSS `0 B`.
- **AI Diagnosis Breakdown:**
  - Anomaly Detection: `Isolation Forest (Anomaly Confirmed)`
  - Fault Classification: `SERVICE_CRASH (90.9% Confidence)`
  - Root Cause Localization: `autoheal-demo-target (Top-1 Candidate, Margin 0.983)`
  - Model Integrity: `0 Contradictions detected`

#### 🛠️ Panel 2: How It Was Solved (Autonomous Remediation)
- **Safety Policy:** `APPROVED — All 7 Safety & Cooldown Gates Satisfied`
- **Executed Operation:** `RESTART_CONTAINER` dispatched on verified hex container ID.
- **Action Duration:** `6.05 seconds` (`infrastructure_mutated=True`).
- **Sustained Verification:** 3 consecutive HTTP 200 OK probes confirmed (Latencies: `9.8 ms`, `10.2 ms`, `9.5 ms`).
- **Terminal State:** `RESOLVED_AFTER_RECOVERY` (Zero residual fault).

---

### Step 5: Download the Official Cryptographically Sealed PDF Report

On the **Incident Audit & Technical Reports** page:

1. Scroll to the navy section titled **Download Official Cryptographically Sealed PDF Report**.
2. Click the green button:  
   👉 **`📥 Download PDF Incident Report`**
3. Your browser immediately downloads the official multi-page PDF (`incident_inc-...pdf`).

#### Verification of PDF Content:
- **Title:** *Autonomous Web Application Recovery System Using AI-Based Fault Diagnosis*
- **Terminal Badge:** `LIVE LAB EXECUTION — ISOLATED MUTATION VERIFIED` (Green)
- **Architecture Specification:** `Random Forest with dependency graph context (non-GNN architecture)`
- **Cryptographic Hash:** SHA-256 Checksum matching the knowledge base permanent audit archive.

---

## 4. Teardown & Environment Cleanup

When your demonstration is complete, tear down the disposable demo container:

```powershell
docker-compose -p autoheal-demo -f docker-compose.demo.yml down
```

All persistent evidence (audit JSONL, knowledge base records, generated PDF reports) remains safely archived in `AutoHealAI/data/` and `AutoHealAI/reports/`.

---

## 5. Presenter Talking Points for Evaluators / Reviewers

1. **The Problem:**
   *"Traditional IT monitoring only raises noisy alerts. By the time an engineer wakes up, checks logs, and restarts a container, customer impact has already occurred."*
2. **The AutoHeal AI Solution:**
   *"AutoHeal AI closes the loop: it continuously samples multi-tier telemetry, detects anomalies using Isolation Forest, classifies root-cause failure modes using Random Forest, verifies safety using a 7-gate deterministic policy engine, safely executes isolated recovery, verifies sustained recovery across 3 probes, and automatically publishes a cryptographically signed incident audit report."*
3. **Safety & Compliance:**
   *"Autonomous mutation is dangerous without safeguards. AutoHeal AI enforces strict target allowlists, per-service cooldown budgets, pre-mutation container label and ID inspections, and emergency stop interlocks to guarantee protected services are never touched."*
4. **Auditability:**
   *"Every decision—from raw probe telemetry to model probabilities and container restart timestamps—is sealed in append-only JSONL audit logs and compiled into an official PDF report for post-incident review."*

