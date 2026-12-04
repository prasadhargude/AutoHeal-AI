# AutoHeal AI — Step-by-Step How to Run Guide

**Release Version:** `v1.0.0-final`  
**Recommended Runtime:** Docker Compose (10-container full SRE stack)

---

## 1. Prerequisites & Required Ports

Ensure the following are installed before starting:

| Tool | Minimum Version | Check Command |
|---|---|---|
| **Docker Desktop / Engine** | 24.0+ (Compose v2.20+) | `docker --version` and `docker compose version` |
| **Python** *(for tests / local dev / CLI scripts)* | 3.10+ (validated 3.12) | `python --version` |
| **Node.js & npm** *(for frontend build / gateway local dev)* | Node 20.x+ | `node --version` |
| **Java JDK** *(optional for local non-Docker Spring Boot)* | 21+ | `java -version` |

Ensure these default host ports in `AutoHealAI/.env` are free (or adjust them in `AutoHealAI/.env`):
- `80` (`FRONTEND_PORT` — React 19 UI + Nginx reverse proxy)
- `3000` (`GATEWAY_PORT` — Express 5 API Gateway)
- `8080` (`WEB_SERVICE_PORT` — Spring Boot Web Service)
- `8000` (`AI_SERVICE_PORT` — FastAPI AI & Recovery Controller)
- `5432` (`DB_PORT` — PostgreSQL 16)
- `9090` (`PROMETHEUS_PORT` — Prometheus)
- `3001` (`GRAFANA_PORT` — Grafana)
- `3200` (`TEMPO_PORT` — Grafana Tempo)
- `4317`, `4318`, `8888`, `13133` (OpenTelemetry Collector)

> [!NOTE]
> Make sure **Docker Desktop is open and showing "Engine running"** before running any startup script or `docker compose` command.

---

## 2. Option A — One-Click Full App Startup (`.bat` File for Windows)

To build and launch the complete 10-container platform in proper dependency sequence automatically:

1. Double-click **`start-autoheal.bat`** at either:
   - `start-autoheal.bat` (repository root), or
   - `AutoHealAI\start-autoheal.bat`
2. Or run it from Command Prompt / PowerShell:
   ```powershell
   cd C:\WT_EDI\AutoHeal-AI
   .\start-autoheal.bat
   ```
   *(Optional flags: `--no-browser` skips auto-opening the browser; `--no-pause` exits immediately without waiting for a keypress.)*

**What `start-autoheal.bat` does automatically in sequence:**
1. Checks Docker daemon & Compose v2 availability (and attempts to start Docker Desktop if stopped).
2. Initializes `AutoHealAI\.env` from `.env.example` if missing and loads custom ports.
3. Builds application images (`web-service`, `ai-service`, `api-gateway`, `frontend`).
4. Starts `postgres` and waits until healthy, then runs `flyway` (`V1`–`V3` schema migrations).
5. Starts `web-service` and `ai-service` (waits healthy), then starts `api-gateway` and `frontend` (waits healthy).
6. Starts `tempo`, `otel-collector`, `prometheus`, and `grafana` (waits healthy).
7. Verifies every HTTP health endpoint (`/nginx-health`, `/health`, `/actuator/health`, `/api/overview`, `/-/healthy`, `/api/health`) and opens **`http://localhost/overview`** (or `http://localhost:<FRONTEND_PORT>/overview`).

To stop cleanly later (keeping PostgreSQL & Prometheus data):
```powershell
.\stop-autoheal.bat
```
To stop **and wipe persistent volumes** (fresh clean DB reset):
```powershell
.\stop-autoheal.bat --wipe
```

---

## 3. Option B — Manual Docker Startup Sequence (Exact Command Order)

If you prefer executing every Docker command step-by-step in PowerShell or Bash:

### Step 1: Enter `AutoHealAI` and prepare `.env`
```powershell
cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
if (-not (Test-Path ".env")) { Copy-Item .env.example .env }
```
*(Linux/macOS: `cd AutoHealAI && [ -f .env ] || cp .env.example .env`)*

### Step 2: Build the application service images
Always rebuild images after pulling code changes so `ai-service` includes `recovery_controller/`, `ai_service/`, `models/`, `experiments/`, and `fault_injector/`:
```powershell
docker compose build web-service ai-service api-gateway frontend
```

### Step 3: Start PostgreSQL and run Flyway database migrations (`V1`–`V3`)
```powershell
docker compose up -d --wait postgres
docker compose run --rm flyway
```
Confirm Flyway prints `Schema "public" is up to date` (or applies V1–V3) and exits `0`. *(Alternatively, skip Steps 3–6 and bring up all 10 containers in dependency order with a single command: `docker compose up -d --wait --remove-orphans`.)*

### Step 4: Start core backend services (`web-service` and `ai-service`)
```powershell
docker compose up -d --wait web-service ai-service
```

### Step 5: Start the API Gateway and Frontend UI (`api-gateway` and `frontend`)
```powershell
docker compose up -d --wait --remove-orphans api-gateway frontend
```
*(Important: make sure both `api-gateway` AND `frontend` are passed so `http://localhost:80` / Nginx starts!)*

### Step 6: Start the Observability pipeline + Disposable Demo Target (`autoheal-demo-target`)
```powershell
docker compose up -d tempo otel-collector
docker compose up -d --wait prometheus grafana
docker compose -p autoheal-demo -f docker-compose.demo.yml up -d
```
*(Starting `docker-compose.demo.yml` brings up `autoheal-demo-target` on port `8081` so **all 5 services** on Service Monitoring report green **`UP`**.)*

### Step 7: Verify all running services and open the UI
```powershell
docker compose ps
curl.exe -fsS http://localhost:80/nginx-health
curl.exe -fsS http://localhost:3000/health
curl.exe -fsS http://localhost:8080/actuator/health
curl.exe -fsS http://localhost:8000/health
curl.exe -fsS http://localhost:80/api/overview
curl.exe -fsS http://localhost:9090/-/healthy
curl.exe -fsS http://localhost:3001/api/health
curl.exe -fsS http://localhost:8081/health
```

Open in your browser:
- **AutoHeal AI SRE Operations Platform:** `http://localhost/overview`
- **API Gateway Health:** `http://localhost:3000/health`
- **FastAPI Interactive API Docs:** `http://localhost:8000/docs`
- **Prometheus:** `http://localhost:9090`
- **Grafana:** `http://localhost:3001` *(credentials from `AutoHealAI\.env`, e.g., `admin` / `autoheal_grafana_2026` or `.env` override)*

---

## 4. Testing Different Faults, Service Monitoring & PDF Reports

### A. Testing Fault Scenarios from the Web UI (`http://localhost/fault-lab`)
Open **Fault & Recovery Lab** (`/fault-lab`) and run any of the browser-enabled dry-run scenarios:
1. **`SCN_ISOLATED_DEMO_TARGET_OUTAGE` (`autoheal-demo-target`):** Full `APPROVED` -> `DRY_RUN_SIMULATION` (`RESTART_CONTAINER`, `executed: true`, `infrastructure_mutated: false`) -> `RESOLVED_AFTER_RECOVERY` with complete telemetry, AI tasks A/B/C, policy table, execution, verification (3/3 probes), and PDF report.
2. **`SCN_SVC_CRASH_WEB` (`web-service`):** Real model outputs (`DATABASE_UNAVAILABLE` / `postgres`) preserved verbatim -> flagged `CONTRADICTED_HYPOTHESIS` -> Gate 1b `BLOCKED` (protected target `postgres`) -> `RECOVERED_EXTERNALLY`.
3. **`SCN_TRAFFIC_BURST` (`api-gateway`):** High gateway load (`gw_request_rate=185.0`, elevated latency & 5xx) evaluated through Task A/B/C and deterministic policy gates.
4. **`SCN_NORMAL_BASELINE` (`api-gateway`):** Healthy baseline telemetry (`gw_availability=1.0`, `web_availability=1.0`) demonstrating fail-closed policy abstention (`NORMAL` / Gate 1).
5. **Protected-Target Safety Proof (`SCN_DB_OUTAGE` on `postgres` or `SCN_SVC_CRASH_AI` on `ai-service`):** Server rejects direct mutations against protected infrastructure with **HTTP `403`** (`Protected-target policy denial`).

*(Note: Why are two rows in PDF Section 3 still marked `NOT AVAILABLE`? `PostgreSQL Engine CPU / Memory` requires `postgres_exporter` and `Worker Thread Telemetry` targets an uninstrumented worker, both intentionally omitted from this lab topology. All active telemetry rows, AI Task A/B/C sections, and Policy Gate sections populate with real measured/simulated values.)*

### B. Testing `autoheal-demo-target` Live Outages via PowerShell (`:8081`)
1. Start (or toggle) the disposable demo container:
   ```powershell
   cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
   .\start-demo-target.bat
   ```
   Confirm `http://localhost/services` shows **all 5 services (`api-gateway`, `web-service`, `ai-service`, `postgres`, `autoheal-demo-target`) as `UP`** (click **Start Monitoring** if probes are not running yet).
2. Inject a live fault into `autoheal-demo-target`:
   - **HTTP 503 Outage:**
     ```powershell
     Invoke-RestMethod -Uri "http://127.0.0.1:8081/fault/inject" -Method POST -ContentType "application/json" -Body '{"target":"autoheal-demo-target","fault_type":"HTTP_503_OUTAGE"}'
     ```
   - **Simulated Service Crash:**
     ```powershell
     Invoke-RestMethod -Uri "http://127.0.0.1:8081/fault/inject" -Method POST -ContentType "application/json" -Body '{"target":"autoheal-demo-target","fault_type":"SERVICE_CRASH"}'
     ```
   - **Simulated DB Failure Signature:**
     ```powershell
     Invoke-RestMethod -Uri "http://127.0.0.1:8081/fault/inject" -Method POST -ContentType "application/json" -Body '{"target":"autoheal-demo-target","fault_type":"DATABASE_UNAVAILABLE"}'
     ```
3. Verify `autoheal-demo-target` reports `HTTP 503` (and transitions to `DOWN` in `/services` after 3 failed probes):
   ```powershell
   curl.exe -i http://127.0.0.1:8081/health
   ```
4. Clear the fault cleanly and watch probes restore `UP`:
   ```powershell
   Invoke-RestMethod -Uri "http://127.0.0.1:8081/fault/clear" -Method POST -ContentType "application/json" -Body '{"target":"autoheal-demo-target"}'
   ```
5. To stop the disposable demo container:
   ```powershell
   .\start-demo-target.bat stop
   ```

### C. Testing Live `web-service` & Verifying `postgres` Health in Compose
- **Verify `postgres` live readiness (`SELECT 1` + Spring Boot JDBC):**
  ```powershell
  curl.exe -sS http://localhost:80/api/health/dependencies
  docker exec autoheal-postgres pg_isready -U autoheal_user -d autoheal
  ```
- **Test live `web-service` outage & recovery in Compose:**
  ```powershell
  docker stop autoheal-web-service
  curl.exe -i http://localhost:80/api/web/health          # Returns 503 DEGRADED/DOWN
  docker start autoheal-web-service
  curl.exe -i http://localhost:80/api/web/health          # Restores 200 UP
  ```
- **Test CLI Controlled Dry-Run Script:**
  ```powershell
  cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
  $env:PYTHONPATH="."
  python scripts/demonstrate_controlled_scenario.py
  ```

---

## 5. Local Development Mode (Without Docker for Frontend / Python API)

If you want to run Python tests or the Vite dev server directly on the host:

### Install Python Dependencies & Verify Models
```powershell
cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
pip install -r ai-service/requirements.txt
pip install pydantic httpx pytest pyyaml psutil python-docx
python -c "from recovery_controller.model_integrity import verify_model_artifacts; print('Models valid:', verify_model_artifacts())"
```

### Build Frontend Bundle
```powershell
cd C:\WT_EDI\AutoHeal-AI\AutoHealAI\frontend
npm install
npm run lint
npm run build
```

### Run Full Python Regression Suite (`471` Tests)
```powershell
cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
$env:OPENBLAS_NUM_THREADS="1"
$env:PYTHONPATH="."
python -m pytest tests -q --tb=short
```
*(All 471 Python tests and frontend ESLint/Vite production builds are verified passing on `main`.)*

---

## 6. Stopping & Cleanup Commands

- **Pause / stop without deleting data (`postgres_data`, `prometheus_data`, `grafana_data`, `tempo_data` preserved):**
  ```powershell
  cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
  docker compose stop
  ```
- **Remove containers and bridge network cleanly (volumes preserved):**
  ```powershell
  cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
  docker compose down --remove-orphans
  ```
- **Full clean reset (deletes Docker DB & metrics volumes):**
  ```powershell
  cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
  docker compose down -v --remove-orphans
  ```

---

## 7. Troubleshooting Common Issues

| Symptom | Cause | Fix |
|---|---|---|
| `autoheal-ai-service` restarts with `No module named 'recovery_controller'` | Running an old pre-Phase-20 cached Docker image. | Run `docker compose build --no-cache ai-service` then `start-autoheal.bat` (or `docker compose up -d --build`). |
| `Port 80 / 3000 / 8080 / 5432 already in use` | Another local server (IIS, host Postgres, Node, Nginx) occupies that port. | Stop the conflicting service (`netstat -ano \| findstr :80`) or change `FRONTEND_PORT` / `GATEWAY_PORT` / `DB_PORT` in `AutoHealAI\.env`. |
| `403 Protected-target policy denial` on `postgres` | Expected permanent security guard (`postgres` cannot be mutated). | Use an allowlisted stateless application target (`web-service`, `api-gateway`, or `autoheal-demo-target`). |
| `prometheus_available: false` in UI | `ai-service` container is missing `PROMETHEUS_URL=http://prometheus:9090`. | Verify latest `AutoHealAI\docker-compose.yml` is built & recreate `ai-service` (`docker compose up -d --force-recreate ai-service`). |
| `Kubernetes / Minikube cluster commands fail` | Live Minikube cluster is **not** provisioned in this repo release (Kustomize manifests validated offline only). | Use Docker Compose (`start-autoheal.bat`), which is the complete verified runtime. |

