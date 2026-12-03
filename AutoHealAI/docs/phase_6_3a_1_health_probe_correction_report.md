# AutoHeal AI — Remediation Phase 6.3A.1: Health-Probe Endpoint & Readiness Correction Report

**Document Reference:** `docs/phase_6_3a_1_health_probe_correction_report.md`  
**Execution Date:** 2026-10-22  
**Role:** Senior Python Systems Engineer, Distributed Systems Engineer, SRE, and Principal Security Auditor  
**Scope:** Resolution of Endpoint Discrepancies and Database Readiness Checking Identified in `docs/phase_6_3a_final_closure_audit.md`  
**Operational Status:** **STRICT NO-GO FOR LIVE REMEDIATION** (Code Quality: **APPROVED** for dry-run simulation only)

---

## 1. Executive Summary & Operational Decision

Remediation Phase 6.3A.1 resolves the critical endpoint configuration and database-readiness gaps identified during the Phase 6.3A closure audit. Specifically:
1. Reconciled `DEFAULT_ENDPOINT_CONFIGS` in [`recovery_controller/health_probe.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/recovery_controller/health_probe.py) so default target ports match the actual internal container ports defined in [`docker-compose.yml`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/docker-compose.yml) and service Dockerfiles (`ai-service` $\rightarrow$ 8000, `api-gateway` $\rightarrow$ 3000).
2. Upgraded the PostgreSQL database health probe from a raw TCP socket connection check to a **genuine protocol-level readiness check** that verifies PostgreSQL frontend-backend protocol v3.0 communication, detects server startup/recovery errors (`57P03`), and fails closed if raw TCP or non-PostgreSQL ports are encountered.
3. Added a dedicated regression test suite ([`tests/unit/test_health_probe_corrections.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/tests/unit/test_health_probe_corrections.py)) containing 18 focused tests.
4. Verified that all **259 repository unit tests** and **5 safety tests** (264 total) pass with zero failures.

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                      PHASE 6.3A.1 OPERATIONAL DECISION SUMMARY                         │
├─────────────────────────────────────────┬──────────────────┬───────────────────────────┤
│ Evaluation Dimension                    │ Decision         │ Operational Constraint    │
├─────────────────────────────────────────┼──────────────────┼───────────────────────────┤
│ Endpoint & Database Readiness Code      │ APPROVED         │ Fully verified in tests   │
│ Single-Instance Dry-Run Pilot Readiness │ READY            │ Requires staging env setup│
│ Multi-Instance Cluster Controller       │ STRICTLY BLOCKED │ Single-instance only      │
│ Live Actuation / Infrastructure Mutation│ STRICT NO-GO     │ Zero live actuators       │
└─────────────────────────────────────────┴──────────────────┴───────────────────────────┘
```

---

## 2. Files Changed and Detailed Technical Rationale

| File Path | Nature of Change | Technical Rationale |
|:---|:---:|:---|
| [`recovery_controller/health_probe.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/recovery_controller/health_probe.py) | **Modified** | 1. Corrected `ai-service` default port from `5000` to `8000` (matching FastAPI uvicorn in Dockerfile and Compose).<br>2. Corrected `api-gateway` default port from `8080` to `3000` (matching Node.js Express in Dockerfile and Compose).<br>3. Extended `ServiceEndpointConfig` with `db_user`, `db_name`, and `readiness_method`.<br>4. Replaced raw TCP database probe with protocol-level readiness checking in `_probe_database()` supporting `pg_isready`, client drivers (`psycopg`/`psycopg2`), and native PostgreSQL v3.0 wire protocol handshakes with fail-closed semantics. |
| [`tests/unit/test_health_probe_corrections.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/tests/unit/test_health_probe_corrections.py) | **Created** | Implemented 18 comprehensive regression unit tests covering default endpoint reconciliation, custom configuration overrides, HTTP/TCP connection failure handling, PostgreSQL wire-protocol verification, raw TCP rejection, timeout enforcement, dependency missingness, and attribution contracts. |

---

## 3. Before-and-After Endpoint Matrix

Grounded in direct inspection of [`docker-compose.yml`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/docker-compose.yml), service source code, and Dockerfiles:

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                            ENDPOINT RECONCILIATION AUDIT MATRIX                                                  │
├───────────────┬──────────┬───────────────────────────────┬──────────────────────────┬──────────────────────────┬─────────────────┤
│ Service Name  │ Protocol │ Source-of-Truth Configuration │ Pre-Correction Target    │ Post-Correction Target   │ Audit Outcome   │
├───────────────┼──────────┼───────────────────────────────┼──────────────────────────┼──────────────────────────┼─────────────────┤
│ web-service   │ HTTP     │ Dockerfile EXPOSE 8080        │ web-service:8080         │ web-service:8080         │ VERIFIED        │
│               │          │ Compose SERVER_PORT 8080      │ /actuator/health         │ /actuator/health         │ (Preserved)     │
│               │          │ application.properties:8080   │                          │                          │                 │
├───────────────┼──────────┼───────────────────────────────┼──────────────────────────┼──────────────────────────┼─────────────────┤
│ ai-service    │ HTTP     │ Dockerfile EXPOSE 8000        │ ai-service:5000          │ ai-service:8000          │ RESOLVED        │
│               │          │ uvicorn --port 8000           │ /health                  │ /health                  │ (Port corrected │
│               │          │ Compose AI_SERVICE_PORT 8000  │ (Legacy Flask Default)   │ (FastAPI Port)           │  from 5000)     │
├───────────────┼──────────┼───────────────────────────────┼──────────────────────────┼──────────────────────────┼─────────────────┤
│ api-gateway   │ HTTP     │ Dockerfile EXPOSE 3000        │ api-gateway:8080         │ api-gateway:3000         │ RESOLVED        │
│               │          │ server.js PORT 3000           │ /health                  │ /health                  │ (Port corrected │
│               │          │ Compose GATEWAY_PORT 3000     │ (Copy-Paste Artifact)    │ (Express Port)           │  from 8080)     │
├───────────────┼──────────┼───────────────────────────────┼──────────────────────────┼──────────────────────────┼─────────────────┤
│ postgres      │ DATABASE │ Compose POSTGRES_PORT 5432    │ postgres:5432            │ postgres:5432            │ RESOLVED        │
│               │          │ pg_isready client check       │ (Raw TCP Connect Only)   │ (PG Protocol v3.0 /      │ (Upgraded to    │
│               │          │ autoheal_user / autoheal DB   │                          │  pg_isready Readiness)   │  Protocol Check)│
├───────────────┼──────────┼───────────────────────────────┼──────────────────────────┼──────────────────────────┼─────────────────┤
│ prometheus    │ HTTP     │ Compose port 9090             │ prometheus:9090          │ prometheus:9090          │ VERIFIED        │
│               │          │ /-/healthy endpoint           │ /-/healthy               │ /-/healthy               │ (Preserved)     │
└───────────────┴──────────┴───────────────────────────────┴──────────────────────────┴──────────────────────────┴─────────────────┘
```

---

## 4. PostgreSQL Protocol Readiness Method and Failure Behavior

### 4.1 Architectural Problem Resolved
Previously, [`recovery_controller/health_probe.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/recovery_controller/health_probe.py) verified database health via a simple TCP connection (`socket.create_connection((config.host, config.port))`).
As identified in `docs/phase_6_3a_final_closure_audit.md`, **a raw TCP connection does NOT prove PostgreSQL is ready to serve queries**:
- A PostgreSQL server in bootstrap, crash recovery, or WAL replay will accept TCP socket connections while actively rejecting queries with SQLSTATE `57P03` (`cannot_connect_now: the database system is starting up`).
- A non-database service (or raw TCP port proxy) listening on port 5432 would falsely report healthy.
- Exhaustion of PostgreSQL max connections (`too_many_connections`) still completes TCP three-way handshake before backend rejects the client.

### 4.2 Multi-Tier Protocol Readiness Engine
The updated `LivenessProber._probe_database()` implements three robust, ordered readiness mechanisms:

1. **Utility Tier: Subprocess `pg_isready` Execution**
   - If `readiness_method` is `"AUTO"` or `"PG_ISREADY"`, and `shutil.which("pg_isready")` is found on system PATH:
   - Executes `pg_isready -h <host> -p <port> -U <user> -d <db> -t <timeout>` with `shell=False` and bounded timeouts.
   - Exit code `0` returns `HealthProbeStatus.HEALTHY`. Non-zero exit codes (1: rejecting, 2: no response, 3: syntax error) return `UNHEALTHY` or `TIMEOUT`.
2. **Driver Tier: Python DB Client Query (`psycopg` / `psycopg2`)**
   - If `readiness_method` is `"AUTO"` or `"CLIENT"`/`"PSYCOPG"`, and a client driver is installed:
   - Connects with `connect_timeout` and executes read-only query `SELECT 1;`.
   - Result `1` verifies `HEALTHY`. Exceptions fail closed to `UNHEALTHY` or `TIMEOUT`.
3. **Wire Protocol Tier: Native PostgreSQL v3.0 Protocol Startup Handshake**
   - If `readiness_method` is `"AUTO"` or `"POSTGRES_PROTOCOL"` (standard zero-dependency mode):
   - Opens socket, builds standard PostgreSQL Protocol v3.0 `StartupMessage` packet:
     $$\text{Packet} = \text{Length (4B)} \parallel \text{Version } 196608 \text{ (4B)} \parallel \text{user}\x00\langle\text{user}\rangle\x00\text{database}\x00\langle\text{db}\rangle\x00\x00$$
   - Sends packet and parses backend response header (1-byte message type + 4-byte length):
     - **Type `'R'` (AuthenticationRequest):** Server accepted protocol and responded with auth challenge (`AuthOk` (0), `Cleartext` (3), `MD5` (5), or `SASL` (10)). Verifies that the PostgreSQL engine is initialized, active, and processing queries. Returns `HealthProbeStatus.HEALTHY`.
     - **Type `'E'` (ErrorResponse):** Parses error fields. If SQLSTATE is `57P03` (server starting up), `57P01` (shutdown), or auth rejection, returns `HealthProbeStatus.UNHEALTHY`.
     - **Non-PostgreSQL Response (Echo, HTTP, raw bytes):** First byte is not `'R'` or `'E'`. Returns `HealthProbeStatus.UNHEALTHY`.

### 4.3 Strict Safety & Fail-Closed Invariants
- **No Raw TCP Fallback:** A raw TCP connection alone **never** returns `HEALTHY`.
- **Fail-Closed on Missing Dependencies:** If an operator explicitly requests `readiness_method="PG_ISREADY"` or `"CLIENT"` and the binary/library is missing, it explicitly returns `UNHEALTHY` rather than falling back to an unverified TCP check.
- **Zero Secret Leakage:** Database passwords and sensitive connection parameters are strictly omitted from audit records and probe details.
- **Zero Mutations:** Zero DDL, DML, or database write operations are performed.

---

## 5. Test Suite Execution & Empirical Results

### 5.1 Focused Health-Probe Regression Test Suite
- **Command:** `c:\WT_EDI\AutoHeal-AI\AutoHealAI\ai-service\.venv\Scripts\python.exe -m pytest tests/unit/test_health_probe_corrections.py -v`
- **Collected:** 18 tests
- **Result:** **18 PASSED, 0 FAILED in 3.71 seconds**
- **Test Scenarios Verified:**
  1. `test_ai_service_defaults_use_port_8000_and_health_route`: PASSED
  2. `test_api_gateway_defaults_use_port_3000_and_health_route`: PASSED
  3. `test_web_service_and_prometheus_defaults_preserved`: PASSED
  4. `test_postgres_defaults_include_database_readiness_fields`: PASSED
  5. `test_custom_configuration_overrides_supported_without_fallback_masking`: PASSED
  6. `test_http_connection_refused_fails_closed`: PASSED
  7. `test_http_status_code_mismatch_fails_closed`: PASSED
  8. `test_tcp_connection_refused_fails_closed`: PASSED
  9. `test_raw_tcp_connection_without_postgres_protocol_fails_closed`: PASSED (Raw TCP echo server rejected)
  10. `test_postgres_protocol_handshake_auth_ok_succeeds`: PASSED
  11. `test_postgres_protocol_handshake_auth_challenge_succeeds`: PASSED
  12. `test_postgres_protocol_startup_error_57P03_fails_closed`: PASSED (57P03 startup error rejected)
  13. `test_explicit_pg_isready_missing_dependency_fails_closed`: PASSED
  14. `test_explicit_client_driver_missing_dependency_fails_closed`: PASSED
  15. `test_pg_isready_success_and_failure_handling`: PASSED
  16. `test_failed_probe_prevents_premature_recovery_resolution`: PASSED
  17. `test_probe_failure_cannot_bypass_emergency_interlock`: PASSED
  18. `test_probe_evaluation_result_serialization_contract`: PASSED

### 5.2 Full Repository Unit Test Suite Regression Run
- **Command:** `c:\WT_EDI\AutoHeal-AI\AutoHealAI\ai-service\.venv\Scripts\python.exe -m pytest tests/unit/ -v`
- **Collected:** 259 tests
- **Result:** **259 PASSED, 0 FAILED in 17.46 seconds**
- **Breakdown:**
  - `test_health_probe_corrections.py`: 18 passed
  - `test_phase_c_approval_and_rollback.py`: 39 passed
  - `test_phase_b_audit_and_budget.py`: 92 passed
  - `test_recovery_controller.py`: 18 passed
  - `test_taxonomy_guard.py`: 6 passed
  - `test_emergency_interlock.py`: 17 passed
  - `test_model_integrity.py`: 9 passed
  - `test_anomaly_detector.py`: 8 passed
  - `test_fault_classifier.py`: 12 passed
  - `test_root_cause_ranker.py`: 7 passed
  - `test_shadow_mode.py`: 13 passed
  - `test_adapters.py`, `test_campaign.py`, `test_config.py`, `test_dataset.py`, `test_ground_truth.py`, `test_state_machine.py`: 20 passed

### 5.3 Safety Guard Regression Run
- **Command:** `c:\WT_EDI\AutoHeal-AI\AutoHealAI\ai-service\.venv\Scripts\python.exe -m pytest tests/safety/test_safety_guard.py -v`
- **Collected:** 5 tests
- **Result:** **5 PASSED, 0 FAILED in 0.91 seconds**

### 5.4 Aggregate Test Count
- **Total Non-Mutating Tests Executed:** **264 tests**
- **Total Passing:** **264 tests (100.0%)**
- **Total Failures / Errors:** **0**
- **Infrastructure Mutations:** **0**

---

## 6. Dependency and Environment Limitations

1. **Host OS Tooling vs. Container Network:**
   - In the Windows host development environment, `pg_isready` is not installed on PATH and Python `psycopg2` C extensions are absent.
   - The native PostgreSQL v3.0 wire protocol handshake engine provides robust, zero-dependency protocol verification on the host.
   - When deployed inside the Docker Compose network (or containerized controller image), `pg_isready` or Python database drivers are automatically utilized if installed.
2. **Container Network Isolation:**
   - Default hosts (`web-service`, `ai-service`, `api-gateway`, `postgres`, `prometheus`) resolve via Docker Compose DNS (`autoheal-network`). They will not resolve on the host OS outside of Docker Compose container networking unless DNS or port-forwarding overrides are supplied.
   - Test suites safely use localhost test doubles and mock handlers to prevent external network coupling.

---

## 7. Preservation of Core Safety Invariants

- **`dry_run=True`:** Strictly enforced across all controller instances. Zero actuators were added or executed.
- **`shadow_mode=True`:** Preserved intact.
- **`infrastructure_mutated=False`:** Hardcoded in all execution and probe results.
- **Emergency Interlocks:** Sentinel file `run/RECOVERY_EMERGENCY_DISABLE` and `AUTOHEAL_RECOVERY_ENABLED="true"` fail closed before proposal generation and execution.
- **Audit Ledger Integrity:** Secret sanitization and SHA-256 hash chaining remain intact.

---

## 8. Remaining Prerequisites for a Staging Dry-Run Pilot

Before any isolated staging dry-run pilot (executing against live Docker Compose containers) can be initiated:
1. **Container Network Deployment:** The recovery controller must be started within `autoheal-network` so container hostnames (`ai-service:8000`, `api-gateway:3000`, `web-service:8080`, `postgres:5432`) resolve correctly.
2. **Upstream Operator Gateway:** Deploy an authenticated webhook receiver for operator token signing before enabling HITL gates.
3. **External Audit Anchoring:** Implement periodic audit hash shipping to external WORM storage.
4. **Actuator Execution Prohibition:** Physical actuators remain prohibited; pilot must run strictly with `dry_run=True`.

---

## 9. Final Safety Decision

Remediation Phase 6.3A.1 is **formally complete and verified**. All endpoint discrepancies and database readiness gaps have been resolved with passing tests.

**Operational Decision:** Maintain **STRICT NO-GO FOR LIVE REMEDIATION**. Live actuators, infrastructure mutations, and multi-instance cluster deployment remain strictly prohibited.
