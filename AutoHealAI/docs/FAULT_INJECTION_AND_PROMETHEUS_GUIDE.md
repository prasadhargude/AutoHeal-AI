# AutoHeal AI — Fault Injection, Auto-Recovery & Prometheus Verification Guide

**Release Version:** `v1.0.0-final`  
**Portal URL:** `http://localhost:80/overview`  
**Prometheus Query UI:** `http://localhost:9090/graph`  
**Grafana Dashboards:** `http://localhost:3001`  

> [!IMPORTANT]
> **How Recovery Modes Differ:**
> - **Web UI / Core Docker Stack (`ai-service`):** Runs in non-mutating safe mode (`dry_run=True` + Emergency Interlock active). Core containers (`postgres`, `ai-service`, Prometheus, Grafana, Tempo) are **permanently protected** (`HTTP 403` / Gate 1b `BLOCKED`).
> - **Genuine Live Docker Auto-Restart (`run_isolated_live_acceptance.py`):** Explicitly enables `AUTOHEAL_RECOVERY_ENABLED="true"` on the isolated disposable target `autoheal-demo-target`, performs a real `docker restart`, verifies 3 consecutive HTTP `200` probes, and writes a signed PDF report.
> - **Timed Fault Injector Experiments (`python -m fault_injector`):** Inject real controlled faults (`SERVICE_CRASH`, `CPU_OVERLOAD`, `MEMORY_PRESSURE`, `TRAFFIC_OVERLOAD`, `DATABASE_UNAVAILABLE`) for a bounded `15s` duration and **automatically clean up / restore** targets when finished.

---

## Quick Prometheus Setup Before Demonstrating

Open **`http://localhost:9090/graph`** (Prometheus UI) in a browser tab alongside **`http://localhost/overview`** (AutoHeal SRE Portal):
1. Click the **Graph** tab in Prometheus (not just Table) and set the time window to **`15m`** (15 minutes).
2. Enable **Auto-refresh** (or re-click **Execute** every 5 seconds — `scrape_interval` is `5s` in `monitoring/prometheus/prometheus.yml`).
3. Keep background traffic flowing if you want continuous HTTP rate/latency curves during tests:
   ```powershell
   # Optional: generate gentle baseline traffic through API Gateway (runs until Ctrl+C)
   while ($true) { curl.exe -s http://localhost:3000/api/web/health > $null; Start-Sleep -Seconds 1 }
   ```

---

## Scenario 1 — Real Hands-Off Container Auto-Recovery (`autoheal-demo-target`)

**What it demonstrates:** Complete closed-loop autonomous recovery (**Detect outage -> AI Task A/B/C -> Policy Approval -> Real `docker restart` -> 3-probe Verification -> Official PDF Report**).

### Command to Run
```powershell
cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
$env:PYTHONPATH="."
$env:AUTOHEAL_RECOVERY_ENABLED="true"
python scripts/run_isolated_live_acceptance.py --mode isolated-live --confirm-target autoheal-demo-target --auto-confirm
```
*(Omit `--auto-confirm` if you want to type `RESTART AUTOHEAL DEMO TARGET` live in front of examiners.)*

### How & What to Check
1. **Terminal Output:**
   - Starts `autoheal-demo-target` (`:8081`), verifies container metadata/labels (`python:3.12-alpine`, `com.docker.compose.project=autoheal-demo`).
   - Injects `HTTP_503_OUTAGE` -> detects 3 failures -> Task B predicts **`SERVICE_CRASH`** -> Policy approves **`RESTART_CONTAINER`** -> executes `docker restart` (`infrastructure_mutated=True`) -> verifies 3 healthy HTTP `200` probes.
2. **Container State Check (in second terminal):**
   ```powershell
   docker ps -a --filter name=autoheal-demo-target --format "table {{.Names}}\t{{.Status}}"
   curl.exe -sS http://127.0.0.1:8081/health
   ```
   - Expected: `{"status": "UP", "service": "autoheal-demo-target", ...}` after auto-restart completes.
3. **Generated Evidence Output:**
   - Saved under `AutoHealAI/reports/live_run_<timestamp>/` (PDF + SHA-256) and `AutoHealAI/data/live_run_<timestamp>/` (JSONL KB & audit logs).

### Prometheus PromQL Prompts
*(Since `autoheal-demo-target` is isolated outside the core Prometheus scrape targets, check AI/Gateway metrics during normal portal inspection using):*
- **All scraped job health (`1 = UP`, `0 = DOWN`):**
  ```promql
  up{job=~"api-gateway|web-service|ai-service|otel-collector|prometheus"}
  ```
- **Gateway -> Downstream call rate:**
  ```promql
  sum by (target_service, status_code) (rate(gateway_downstream_duration_seconds_count[1m]))
  ```

---

## Scenario 2 — Live Service Monitoring Fault + Manual/API Clear on `:8081`

**What it demonstrates:** Real-time background probe tracking (`UP` -> `DEGRADED` -> `DOWN` -> Incident Opened -> Cleared/Restarted -> `UP` + PDF in Reports Center).

### Commands to Run
*(Note: Scenario 1 tears down `autoheal-demo-target` when it finishes, so always start `.\start-demo-target.bat` first before calling port `8081`.)*
```powershell
# 0. Start autoheal-demo-target on port 8081 (skip if already Up)
cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
.\start-demo-target.bat

# 1. Ensure monitoring background loop is running
Invoke-RestMethod -Uri "http://localhost:80/api/monitor/start" -Method POST

# 2. Inject HTTP 503 fault (also supports fault_type: "SERVICE_CRASH" or "DATABASE_UNAVAILABLE")
Invoke-RestMethod -Uri "http://127.0.0.1:8081/fault/inject" -Method POST -ContentType "application/json" -Body '{"target":"autoheal-demo-target","fault_type":"HTTP_503_OUTAGE"}'
```
Wait **~15 seconds** (3 failed 5-second probes), then restore using **either** command:
```powershell
# Recover Option A: Clear fault via REST API
Invoke-RestMethod -Uri "http://127.0.0.1:8081/fault/clear" -Method POST -ContentType "application/json" -Body '{"target":"autoheal-demo-target"}'

# Recover Option B: Direct container restart (clears ephemeral fault flag)
docker restart autoheal-demo-target
```

### How & What to Check
1. **Service Monitoring UI (`http://localhost/services`):**
   - Click `autoheal-demo-target`. Watch **Consecutive Failure Counter** advance `1/3 -> 2/3 -> 3/3` and badge turn **`DOWN`**.
   - After clearing/restarting, watch **Consecutive Recovery Counter** reach `3/3` and status return to **`UP`**.
2. **CLI Probe Check:**
   ```powershell
   curl.exe -i http://127.0.0.1:8081/health
   # Faulted: HTTP/1.0 503 Service Unavailable
   # Recovered: HTTP/1.0 200 OK
   ```
3. **Incidents & Reports UI (`http://localhost/incidents` and `http://localhost/reports`):**
   - Open the newly created `inc-autoheal-demo-target-*` incident and inspect its 3-page PDF report.

### Prometheus PromQL Prompts
- **Portal API traffic & status codes recorded by `ai-service` while UI/monitoring runs:**
  ```promql
  sum by (job, status_code) (rate(http_requests_total[1m]))
  ```
- **`ai-service` process CPU & memory during diagnosis:**
  ```promql
  rate(process_cpu_seconds_total{job="ai-service"}[1m])
  ```

---

## Scenario 3 — Timed Spring Boot Crash & Auto-Restore (`SCN_SVC_CRASH_WEB`)

**What it demonstrates:** Real container crash on `web-service` (`docker stop`), gateway `503` cascade detection, and automatic container restoration (`docker start`) after 15 seconds.

### Command to Run
```powershell
cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
$env:PYTHONPATH="."
python -m fault_injector run -c experiments/configs/web_service_crash.yaml --execute --confirm-local-dev
```
*(Runs `10s` baseline -> `15s` container stop -> auto-restart -> `10s` post-fault observation.)*

### How & What to Check
1. **During the `15s` Outage Window (in second terminal):**
   ```powershell
   curl.exe -i http://localhost:3000/api/web/health
   # Expected during fault: HTTP/1.1 503 Service Unavailable
   # Expected after auto-cleanup (~20s later): HTTP/1.1 200 OK
   ```
2. **Service Monitoring (`http://localhost/services`):**
   - `web-service` drops from `UP` -> `DOWN`, opening a `web-service` incident, and recovers back to **`UP`** once restarted.
3. **Observability (`Prometheus`):** Watch `up{job="web-service"}` drop cleanly from `1` to `0`, then climb back to `1`.

### Prometheus PromQL Prompts (Enter in `http://localhost:9090/graph`)
- **Detect `web-service` outage (`1 = UP`, `0 = DOWN`):**
  ```promql
  up{job="web-service"}
  ```
- **Gateway -> `web-service` downstream `5xx` error burst:**
  ```promql
  sum by (target_service, status_code) (rate(gateway_downstream_duration_seconds_count{target_service="web-service"}[1m]))
  ```
- **Overall HTTP `5xx` error ratio (Alert `HighHttpErrorRate` formula):**
  ```promql
  sum(rate(http_requests_total{status_code=~"5.."}[1m])) / clamp_min(sum(rate(http_requests_total[1m])), 1)
  ```
  - **What to check:** `up{job="web-service"}` drops to **`0`** and `HighHttpErrorRate` / `5xx` rate spikes above **`0`** (`503`) during the 15s stop, then drops back to `0` (`5xx`) and `1` (`up`) when restored.

---

## Scenario 4 — Timed Gateway HTTP Traffic Burst (`SCN_TRAFFIC_BURST`)

**What it demonstrates:** Controlled high-concurrency HTTP burst (`20 req/s`, `4` concurrent workers for `15s`) against `http://localhost:3000/api/web/health`, returning to idle automatically when complete.

### Command to Run
```powershell
cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
$env:PYTHONPATH="."
python -m fault_injector run -c experiments/configs/traffic_burst.yaml --execute --confirm-local-dev
```

### How & What to Check
1. **AutoHeal Overview (`http://localhost/overview`):**
   - Watch **Gateway / Service Latency (p95 & p50)** chart update cleanly from live Prometheus data.
2. **Gateway Metrics Raw Check:**
   ```powershell
   curl.exe -sS http://localhost:3000/metrics | Select-String "http_requests_total|gateway_downstream"
   ```

### Prometheus PromQL Prompts (Enter in `http://localhost:9090/graph`)
- **Request throughput surge (requests/second):**
  ```promql
  sum by (job, route) (rate(http_requests_total{job="api-gateway"}[1m]))
  ```
- **95th percentile HTTP latency in milliseconds:**
  ```promql
  histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket[1m])) by (le)) * 1000
  ```
- **Downstream latency from Gateway to Spring Boot (`web-service`):**
  ```promql
  histogram_quantile(0.95, sum(rate(gateway_downstream_duration_seconds_bucket{target_service="web-service"}[1m])) by (le)) * 1000
  ```
  - **What to check:** Sharp spike in request rate (~`20 req/s`) and p95 latency during the 15-second burst, settling back cleanly afterward.

---

## Scenario 5 — Timed Bounded CPU Overload (`SCN_CPU_STRESS`)

**What it demonstrates:** Launches a resource-capped worker container (`autoheal-stress-cpu`, `cpu_cores: 1`, `load_percentage: 80` for `15s`) and automatically stops & removes the stress container when the timer completes.

### Command to Run
```powershell
cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
$env:PYTHONPATH="."
python -m fault_injector run -c experiments/configs/cpu_stress.yaml --execute --confirm-local-dev
```

### How & What to Check
1. **Docker Container & CPU Check (in second terminal during the 15s run):**
   ```powershell
   docker ps --filter name=autoheal-stress-cpu
   docker stats --no-stream autoheal-stress-cpu
   ```
   - Expected: `autoheal-stress-cpu` reaches ~`80–100%` CPU on 1 core while running, then disappears automatically when cleanup finishes.
2. **Isolation Verification:** Core services (`api-gateway`, `web-service`, `ai-service`, `postgres`) remain healthy `UP`.

### Prometheus PromQL Prompts
- **Verify core services stay `UP` and unimpacted under isolated CPU pressure:**
  ```promql
  up{job=~"api-gateway|web-service|ai-service"}
  ```
- **Monitor Core Service Process CPU rate (comparison baseline):**
  ```promql
  sum by (job) (rate(process_cpu_seconds_total[1m]))
  ```
  - *(Note: `autoheal-stress-cpu` is an external ephemeral container measured via `docker stats` and `experiment` telemetry, so Prometheus confirms zero spillover into core services.)*

---

## Scenario 6 — Timed Bounded Memory Pressure (`SCN_MEM_PRESSURE`)

**What it demonstrates:** Spawns a memory-capped worker (`autoheal-stress-mem`, `256 MB` limit for `15s`) to test controlled memory exhaustion without triggering host OS swap thrashing, then removes it automatically.

### Command to Run
```powershell
cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
$env:PYTHONPATH="."
python -m fault_injector run -c experiments/configs/memory_pressure.yaml --execute --confirm-local-dev
```

### How & What to Check
```powershell
docker stats --no-stream autoheal-stress-mem
```
- Expected: `MEM USAGE / LIMIT` climbs near the `256MiB` ceiling for 15s, then `autoheal-stress-mem` exits and is removed cleanly.

### Prometheus PromQL Prompts
- **Resident Memory (MB) across core services & Spring Boot JVM heap:**
  ```promql
  process_resident_memory_bytes / (1024 * 1024)
  ```
- **Spring Boot JVM Memory Used (Heap vs Non-Heap in MB):**
  ```promql
  sum by (area) (jvm_memory_used_bytes{job="web-service"}) / (1024 * 1024)
  ```

---

## Scenario 7 — Timed PostgreSQL Outage & Permanent Protection Check (`SCN_DB_OUTAGE`)

**What it demonstrates:** Temporarily pauses/stops `autoheal-postgres` for `15s` while preserving persistent volumes and auto-restores it — proving both downstream JDBC failure cascading to `web-service` AND that **AutoHeal AI's recovery controller permanently refuses to mutate PostgreSQL**.

### Command to Run
```powershell
cd C:\WT_EDI\AutoHeal-AI\AutoHealAI
$env:PYTHONPATH="."
python -m fault_injector run -c experiments/configs/db_outage.yaml --execute --confirm-local-dev
```

### How & What to Check
1. **During the `15s` DB Outage (in second terminal):**
   ```powershell
   curl.exe -i http://localhost:3000/api/health/dependencies
   # Expected during outage: HTTP/1.1 503 with database status DOWN
   # Expected after recovery: HTTP/1.1 200 with {"database":{"status":"UP","services_registered":3}}
   ```
2. **Verify Protected-Target Policy Denial (API Level):**
   ```powershell
   Invoke-RestMethod -Uri "http://localhost:80/api/incidents/simulate-dry-run" -Method POST -ContentType "application/json" -Body '{"scenario_id":"SCN_DB_OUTAGE","target_service":"postgres","mode":"dry_run"}'
   ```
   - Expected: **HTTP `403`** — `"Protected-target policy denial: Target 'postgres' is permanently protected infrastructure."`

### Prometheus PromQL Prompts (Enter in `http://localhost:9090/graph`)
*(Tip: Trigger `curl.exe -s http://localhost:80/api/health/dependencies` once first so Spring Boot HikariCP metrics register.)*
- **HikariCP pending DB connections / connection acquisition timeouts:**
  ```promql
  hikaricp_connections_pending{job="web-service"}
  ```
- **HikariCP connection timeouts counter:**
  ```promql
  rate(hikaricp_connections_timeout_total{job="web-service"}[1m])
  ```
- **Gateway -> `web-service` `503` responses caused by DB failure:**
  ```promql
  sum by (status_code) (rate(gateway_downstream_duration_seconds_count{target_service="web-service"}[1m]))
  ```
  - **What to check:** During DB outage, `gateway_downstream_duration_seconds_count{status_code="503"}` spikes and `hikaricp_connections_pending` rises when `/api/health/dependencies` is called; after restoration, `status_code="200"` returns cleanly.

---

## Scenario 8 — Instant Web UI / API Dry-Run Faults (Populates Incidents, AI Trace & PDFs)

Run any of these from PowerShell (or click them in **`http://localhost/fault-lab`**) to generate full incident traces + AI Task A/B/C scores + Gate evaluations + downloadable 3-page PDFs immediately:

```powershell
# A. Full Approved Dry-Run Crash & Recovery Report (autoheal-demo-target)
Invoke-RestMethod -Uri "http://localhost:80/api/incidents/simulate-dry-run" -Method POST -ContentType "application/json" -Body '{"scenario_id":"SCN_ISOLATED_DEMO_TARGET_OUTAGE","target_service":"autoheal-demo-target","mode":"dry_run"}'

# B. Contradicted Hypothesis + Gate 1b Protected Block Proof (web-service -> postgres hypothesis)
Invoke-RestMethod -Uri "http://localhost:80/api/incidents/simulate-dry-run" -Method POST -ContentType "application/json" -Body '{"scenario_id":"SCN_SVC_CRASH_WEB","target_service":"web-service","mode":"dry_run"}'

# C. Gateway Traffic Burst Signature (api-gateway)
Invoke-RestMethod -Uri "http://localhost:80/api/incidents/simulate-dry-run" -Method POST -ContentType "application/json" -Body '{"scenario_id":"SCN_TRAFFIC_BURST","target_service":"api-gateway","mode":"dry_run"}'

# D. Healthy Baseline Abstention Check (api-gateway)
Invoke-RestMethod -Uri "http://localhost:80/api/incidents/simulate-dry-run" -Method POST -ContentType "application/json" -Body '{"scenario_id":"SCN_NORMAL_BASELINE","target_service":"api-gateway","mode":"dry_run"}'
```

### How & What to Check After Running Any Command Above
1. **`http://localhost/incidents/<returned_incident_id>`:**
   - **Summary & G. What Was Fixed:** Check `FINAL OUTCOME`, `INFRASTRUCTURE MUTATED` (`SIMULATED / NO MUTATION`), and honest caveat bullets.
   - **C. AI Diagnosis & D. Policy Decision:** Check Task A Isolation Forest score vs threshold (`0.4784`), Task B class/confidence, Task C candidate ranking (non-GNN), and Gate 0–7 results.
2. **`http://localhost/reports/<returned_incident_id>`:**
   - Inspect inline PDF preview, verify SHA-256 (`Verify Integrity` button), and download PDF — verify **Section 3 Telemetry**, **Section 4 AI Tasks A/B/C**, **Section 5 Policy Gates**, and **Section 9 Conclusion** are all populated.

---

## Prometheus Master PromQL Cheat Sheet (`http://localhost:9090/graph`)

| What You Want to Observe | Exact PromQL Prompt to Enter | Expected Healthy Value | Expected Fault Signature |
|---|---|---|---|
| **Service Scrape Up/Down** | `up{job=~"api-gateway\|web-service\|ai-service"}` | `1` for all 3 jobs | Drops to `0` on crashed service |
| **Inbound Request Rate (req/s)** | `sum by (job, status_code) (rate(http_requests_total[1m]))` | Low steady `200` rate | Spike in `200`/`503` lines |
| **HTTP `5xx` Error Ratio** | `sum(rate(http_requests_total{status_code=~"5.."}[1m])) / clamp_min(sum(rate(http_requests_total[1m])), 1)` | `0` (or empty if no 5xx) | Rises toward `0.5`–`1.0` (> `0.05` alert threshold) |
| **Global p95 Latency (ms)** | `histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket[1m])) by (le)) * 1000` | `< 50 ms` | Spikes `> 500 ms` during overload/failure |
| **Gateway -> Backend Call Rate** | `sum by (target_service, status_code) (rate(gateway_downstream_duration_seconds_count[1m]))` | `status_code="200"` | `status_code="503"` / `"502"` spikes |
| **CPU Usage Rate (cores/s)** | `sum by (job) (rate(process_cpu_seconds_total[1m]))` | `< 0.05` | Rises cleanly under load |
| **Process Memory RSS (MB)** | `process_resident_memory_bytes / (1024 * 1024)` | Stable MB | Tracks process restart drop/regrowth |
| **Spring Boot JVM Memory (MB)** | `sum by (area) (jvm_memory_used_bytes{job="web-service"}) / (1024 * 1024)` | Stable heap & nonheap | Drops on `web-service` restart |
| **HikariCP DB Pool Active/Pending** | `hikaricp_connections_active` / `hikaricp_connections_pending` | Active >= `0`, Pending `0` | Pending `> 0` during DB outage *(after first DB query)* |

