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
docker compose up --exit-code-from flyway flyway
```
Confirm `flyway` completes with exit code `0`.

### Step 4: Start core backend services (`web-service` and `ai-service`)
```powershell
docker compose up -d --wait web-service ai-service
```

### Step 5: Start the API Gateway and Frontend UI (`api-gateway` and `frontend`)
```powershell
docker compose up -d --wait --remove-orphans api-gateway frontend
```

### Step 6: Start the Observability pipeline (`tempo`, `otel-collector`, `prometheus`, `grafana`)
```powershell
docker compose up -d tempo otel-collector
docker compose up -d --wait prometheus grafana
```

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
```

Open in your browser:
- **AutoHeal AI SRE Operations Platform:** `http://localhost/overview`
- **API Gateway Health:** `http://localhost:3000/health`
- **FastAPI Interactive API Docs:** `http://localhost:8000/docs`
- **Prometheus:** `http://localhost:9090`
- **Grafana:** `http://localhost:3001` *(credentials from `AutoHealAI\.env`, e.g., `admin` / `autoheal_grafana_2026` or `.env` override)*

---

## 4. Running Fault Simulations & Demonstrations Safely

1. **Via Web UI (Recommended Dry-Run Mode):**
   - Open `http://localhost/fault-lab` (**Fault & Recovery Lab**).
   - Select a supported fault scenario (e.g. `SCN_SVC_CRASH_WEB`), keep **Dry-Run Mode** enabled (live infrastructure mutations remain disabled unless explicitly authorized), and run the simulation.
   - Inspect the generated incident under **Incidents** (`/incidents`) and download or verify the official PDF under **Reports Center** (`/reports`).
   - *Safety Note:* `postgres` and observability/control-plane targets are permanently protected (`HTTP 403` denial + Gate 1b `BLOCKED` policy outcome regardless of confidence, dry-run setting, or `AUTOHEAL_RECOVERY_ENABLED`).

2. **Via CLI Safe Dry-Run Script:**
   ```powershell
   cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
   $env:PYTHONPATH="."
   python scripts/demonstrate_controlled_scenario.py
   ```

3. **Optional Disposable Demo Target (`autoheal-demo-target` on port `8081`):**
   ```powershell
   cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
   docker compose -p autoheal-demo -f docker-compose.demo.yml up -d
   Invoke-RestMethod -Uri "http://127.0.0.1:8081/health"
   ```
   Inject fault into the disposable target:
   ```powershell
   Invoke-RestMethod -Uri "http://127.0.0.1:8081/fault/inject" -Method POST -ContentType "application/json" -Body '{"target":"autoheal-demo-target","fault_type":"HTTP_503_OUTAGE"}'
   ```
   Clean up the disposable demo container when done:
   ```powershell
   docker compose -p autoheal-demo -f docker-compose.demo.yml down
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

