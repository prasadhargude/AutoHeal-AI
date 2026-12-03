# AutoHeal AI — Phase 4 Fault Scenario Catalogue
**Authoritative Taxonomy, Preconditions, Parameter Bounds, and Cleanup Verification**  
**Version:** 1.0.0  
**Status:** Canonical Reference  

---

## 1. Fault Taxonomy Overview

The AutoHeal AI fault injection framework defines an explicit, typed taxonomy of fault scenarios. Every scenario is bounded, deterministic, auditable, and reversible.

---

## 2. Supported Scenarios

### 2.1 SCN_SVC_CRASH_WEB — Spring Boot Web Service Outage
- **Fault Type:** `SERVICE_CRASH`
- **Target Service:** `web-service` (`autoheal-web-service`)
- **Expected Root Cause:** `web-service`
- **Expected Affected Services:** `api-gateway`, `web-service`
- **Default Duration:** 20.0s (Min: 5.0s, Max: 60.0s)
- **Mechanism:** Graceful Docker container stop (`docker compose stop -t 5 web-service`).
- **Observable Evidence:**
  - `up{job="web-service"} == 0` in Prometheus.
  - API Gateway returns HTTP 503 fallback: `{"service":"web-service","status":"DOWN","error":"Web service unavailable"}`.
  - `gateway_downstream_duration_seconds_count{status_code="503", target_service="web-service"}` increments.
- **Cleanup & Verification:** Container restarted via `docker compose start web-service`. Polled until `docker inspect` reports `running=true` and health status `healthy`.
- **Status:** **SUPPORTED (Empirically Verified in Pilot)**

### 2.2 SCN_SVC_CRASH_AI — FastAPI AI Diagnostic Service Outage
- **Fault Type:** `SERVICE_CRASH`
- **Target Service:** `ai-service` (`autoheal-ai-service`)
- **Expected Root Cause:** `ai-service`
- **Expected Affected Services:** `api-gateway`, `ai-service`
- **Default Duration:** 20.0s (Min: 5.0s, Max: 60.0s)
- **Mechanism:** Graceful Docker container stop (`docker compose stop -t 5 ai-service`).
- **Observable Evidence:**
  - `up{job="ai-service"} == 0` in Prometheus.
  - API Gateway returns HTTP 503 fallback: `{"service":"ai-service","status":"DOWN","error":"AI service unavailable"}`.
- **Cleanup & Verification:** Container restarted via `docker compose start ai-service` and verified healthy.
- **Status:** **SUPPORTED**

### 2.3 SCN_CPU_STRESS — Controlled Bounded CPU Stress
- **Fault Type:** `CPU_OVERLOAD`
- **Target Service:** `dedicated-worker` (`autoheal-stress-cpu`)
- **Expected Root Cause:** `dedicated-worker`
- **Expected Affected Services:** `dedicated-worker`
- **Default Duration:** 25.0s (Min: 5.0s, Max: 60.0s)
- **Mechanism:** Spawns an isolated container with hard CPU ceiling (`--cpus=1.0`) running a time-bounded mathematical loop.
- **Observable Evidence:** Measurable increase in host and container CPU consumption.
- **Cleanup & Verification:** Container removed via `docker rm -f autoheal-stress-cpu` and verified absent.
- **Status:** **SUPPORTED**

### 2.4 SCN_MEM_PRESSURE — Controlled Bounded Memory Pressure
- **Fault Type:** `MEMORY_PRESSURE`
- **Target Service:** `dedicated-worker` (`autoheal-stress-mem`)
- **Expected Root Cause:** `dedicated-worker`
- **Expected Affected Services:** `dedicated-worker`
- **Default Duration:** 25.0s (Min: 5.0s, Max: 60.0s)
- **Mechanism:** Spawns a container with hard memory ceiling (`--memory=256m`) allocating byte arrays up to 200MB.
- **Observable Evidence:** Memory allocation spike bounded by cgroup limit; zero host OOM or swap activation.
- **Cleanup & Verification:** Container stopped and removed via `docker rm -f autoheal-stress-mem`.
- **Status:** **SUPPORTED**

### 2.5 SCN_DB_OUTAGE — PostgreSQL Database Outage
- **Fault Type:** `DATABASE_UNAVAILABLE`
- **Target Service:** `postgres` (`autoheal-postgres`)
- **Expected Root Cause:** `postgres`
- **Expected Affected Services:** `postgres`
- **Default Duration:** 15.0s (Min: 5.0s, Max: 30.0s)
- **Mechanism:** Bounded container stop of PostgreSQL. Independent host journal ensures zero telemetry or audit loss. Persistent volume `autoheal_postgres_data` is preserved.
- **Observable Evidence:** Connection refused on port 5432; `pg_isready` returns non-zero.
- **Cleanup & Verification:** Container restarted via `docker compose start postgres`; verified ready via `pg_isready`.
- **Status:** **SUPPORTED**

### 2.6 SCN_TRAFFIC_BURST — Controlled Local HTTP Traffic Load
- **Fault Type:** `TRAFFIC_OVERLOAD`
- **Target Service:** `api-gateway`
- **Expected Root Cause:** `api-gateway`
- **Expected Affected Services:** `api-gateway`, `web-service`
- **Default Duration:** 20.0s (Min: 5.0s, Max: 45.0s)
- **Mechanism:** Multithreaded HTTP client generating 20–30 RPS (concurrency: 4) to `http://localhost:3000/api/web/health`.
- **Observable Evidence:** Elevation in `http_requests_total` rate and histogram latency shift in Prometheus.
- **Cleanup & Verification:** Generator worker thread pool stopped and joined.
- **Status:** **SUPPORTED**

---

## 3. Experimental & Blocked Scenarios

| Scenario ID | Fault Type | Status | Reason & Implementation Strategy |
|---|---|---|---|
| `SCN_NET_DELAY` | `NETWORK_LATENCY` | **BLOCKED** | Direct Linux `tc` packet shaping on host bridge violates safety boundaries. Requires dedicated development network proxy container (e.g. Toxiproxy) before deployment. |
| `SCN_BAD_DEPLOY` | `BAD_DEPLOYMENT` | **EXPERIMENTAL** | Requires isolated temporary Compose configuration fixture override without modifying tracked git files. |
