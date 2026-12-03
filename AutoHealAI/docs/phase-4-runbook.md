# AutoHeal AI — Phase 4 Operational Runbook
**Step-by-Step Operator Procedures for Fault Injection, Telemetry Collection, and Dataset Management**  
**Version:** 1.0.0  
**Status:** Canonical Reference  

---

## 1. Prerequisites & Environment Verification

Before running any fault scenarios, verify that all Docker Compose services and observability backends are healthy:

```powershell
# In project root: C:\WT_EDI\AutoHeal-AI\AutoHealAI
docker compose ps
```
Expected output: 9 containers running (`postgres`, `web-service`, `ai-service`, `api-gateway`, `frontend`, `tempo`, `otel-collector`, `prometheus`, `grafana`), all in healthy state.

---

## 2. CLI Workflow Commands

The fault injector CLI is invoked using Python:

### 2.1 Validate Configurations & Preflight
Validates all YAML experiment scenario definitions against Pydantic models, duration ceilings, allowlists, and checks Docker daemon availability without touching any running service:
```powershell
.\ai-service\.venv\Scripts\python.exe -m fault_injector validate
```

### 2.2 List Registered Fault Scenarios
Lists all scenarios in the AutoHeal AI fault taxonomy, their parameter limits, and support statuses:
```powershell
.\ai-service\.venv\Scripts\python.exe -m fault_injector scenarios
```

### 2.3 Dry-Run Execution Preview (Default Mode)
Previews the exact planned experiment timeline, target container, expected affected services, duration, and safety parameters without mutating any container:
```powershell
.\ai-service\.venv\Scripts\python.exe -m fault_injector run --config experiments/configs/web_service_crash.yaml
```

### 2.4 Execute an Approved Controlled Experiment
Executes the approved experiment through all lifecycle phases (`PREFLIGHT` -> `BASELINE` -> `INJECTING` -> `FAULT_ACTIVE` -> `POST_FAULT_OBSERVATION` -> `VALIDATING` -> `COMPLETED`):
```powershell
.\ai-service\.venv\Scripts\python.exe -m fault_injector run --config experiments/configs/web_service_crash.yaml --execute --confirm-local-dev
```

### 2.5 Inspect & Recover Interrupted Experiments
Audits the host journal for any unclosed or dangling runs, and triggers emergency container restoration if needed:
```powershell
# Audit unclosed runs
.\ai-service\.venv\Scripts\python.exe -m fault_injector recover

# Trigger active restoration for a specific interrupted experiment
.\ai-service\.venv\Scripts\python.exe -m fault_injector recover --experiment-id <experiment_id>
```

### 2.6 Build Datasets from Previously Recorded Telemetry
Rebuilds windowed feature and label tables from previously captured raw telemetry without reinjecting faults:
```powershell
.\ai-service\.venv\Scripts\python.exe -m fault_injector build-dataset --experiment-id <experiment_id>
```

### 2.7 Validate Processed Dataset Quality
Validates processed datasets against leakage rules, minimum window thresholds, and observed impact:
```powershell
.\ai-service\.venv\Scripts\python.exe -m fault_injector validate-data
```

---

## 3. Running Unit and Safety Tests

Run the complete test suite with `pytest`:
```powershell
.\ai-service\.venv\Scripts\python.exe -m pytest tests/ -v
```
Expected result: 23/23 tests passing with 100% pass rate.
