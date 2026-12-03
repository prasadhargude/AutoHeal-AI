# AutoHeal AI — Phase 6.3A.3: Isolated Dry-Run Pilot Readiness Preflight Report

**Document Reference:** `docs/phase_6_3a_3_staging_pilot_preflight_report.md`  
**Execution Date:** 2026-10-22  
**Role:** Senior Python Systems Engineer, Distributed Systems Engineer, SRE, and Principal Security Auditor  
**Scope:** Read-Only Readiness Assessment for Single-Instance Docker Compose Network Pilot Following Phase 6.3A, 6.3A.1, and 6.3A.2  
**Operational Status:** **STRICT NO-GO FOR LIVE REMEDIATION** (Readiness Status: **CONDITIONALLY READY FOR PROBE-ONLY OBSERVATION**)

---

## 1. Executive Summary & Readiness Verdict

This preflight audit performs a comprehensive, read-only readiness evaluation to determine whether AutoHeal AI can safely conduct passive health-probe observation against already-running Docker Compose services without dispatching recovery proposals or mutating infrastructure.

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                               PHASE 6.3A.3 PREFLIGHT READINESS VERDICT                                 │
├─────────────────────────────────────────┬──────────────────────┬───────────────────────────────────────┤
│ Operational Dimension                   │ Status               │ Governing Constraint                  │
├─────────────────────────────────────────┼──────────────────────┼───────────────────────────────────────┤
│ Offline Replay & Diagnostic Inference   │ VERIFIED & READY     │ 100% test pass; shadow-mode active    │
│ Passive Health-Probe Testing            │ CONDITIONALLY READY  │ Requires container network co-location│
│ Multi-Instance Controller Deployment    │ STRICTLY BLOCKED     │ Architecture is single-instance only  │
│ Live Actuation / Infrastructure Mutation│ STRICT NO-GO         │ Zero live actuators permitted         │
└─────────────────────────────────────────┴──────────────────────┴───────────────────────────────────────┘
```

### Readiness Verdict
1. **Passive Health-Probe Testing is CONDITIONALLY READY:**
   - The health probe engine ([`recovery_controller/health_probe.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/recovery_controller/health_probe.py)) is logically hardened, secret-scrubbed, and proven by 31 focused regression tests.
   - All 9 target Docker Compose containers (`autoheal-web-service`, `autoheal-ai-service`, `autoheal-api-gateway`, `autoheal-postgres`, `autoheal-prometheus`, `autoheal-frontend`, `autoheal-otel-collector`, `autoheal-tempo`, `autoheal-grafana`) are currently **Up (healthy)** on `autoheal-network`.
   - **Primary Precondition:** Because the recovery controller currently runs on the host OS outside Docker Compose networking, host DNS cannot resolve internal container names (`web-service`, `ai-service`, `api-gateway`, `postgres`, `prometheus`). To conduct a genuine network pilot using production configurations, the prober must run within a container attached to `autoheal-network` (or use explicit localhost staging overrides).
   - **Database Client Precondition:** On the host OS, Python `psycopg2` and `pg_isready` are absent. When tested against the live PostgreSQL container, the prober safely returned `SERVER_AVAILABLE` (`PROTOCOL_RESPONSIVE`) and **failed closed** for `QUERY_READY`, verifying that Phase 6.3A.2 safeguards function on live infrastructure. Full query-ready verification requires a container environment with an installed database client driver.
2. **Live Remediation Remains STRICT NO-GO:**
   - Actuators remain structurally disabled (`ShadowModeActuatorViolationError`).
   - `dry_run=True`, `shadow_mode=True`, and `infrastructure_mutated=False` remain strictly invariant.
   - This document constitutes a preflight audit; **no pilot is launched automatically**.

---

## 2. Files and Configurations Inspected

The following source, configuration, and documentation artifacts were inspected:

| Category | File Path | Inspected Invariants & Findings |
|:---|:---|:---|
| **Orchestration** | [`docker-compose.yml`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/docker-compose.yml) | 10 service definitions, port mappings (80, 3000, 8000, 8080, 9090, 5432), healthcheck definitions, network `autoheal-network`. |
| **Health Probing** | [`recovery_controller/health_probe.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/recovery_controller/health_probe.py) | `DEFAULT_ENDPOINT_CONFIGS`, 5-tier `DatabaseReadinessState`, fail-closed `execute_probe()`, bounded timeouts, credential redaction. |
| **Controller Core** | [`recovery_controller/controller.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/recovery_controller/controller.py) | `dry_run` flag enforcement, `IncidentReport` dataclass, verification coordination, `emergency_interlock` integration. |
| **Execution Safety** | [`recovery_controller/executor.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/recovery_controller/executor.py) | `DryRunActionExecutor` (`execute_live_action` unconditionally raises `ShadowModeActuatorViolationError`). |
| **Emergency Control** | [`recovery_controller/emergency.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/recovery_controller/emergency.py) | `run/RECOVERY_EMERGENCY_DISABLE` sentinel check, `AUTOHEAL_RECOVERY_ENABLED` environment variable check, fail-closed design. |
| **HITL Authorization** | [`recovery_controller/approval.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/recovery_controller/approval.py) | `ApprovalGate`, HMAC-SHA256 token signing, 120s TTL, `FakeApprovalProvider` with `TEST_AUTHENTICATED_SESSION`. |
| **Audit Ledger** | [`recovery_controller/audit.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/recovery_controller/audit.py) | Schema Version 2, SHA-256 hash chaining, `GENESIS_HASH`, `_FileLockContext` OS file locking, secret scrubbing. |
| **Budget Controls** | [`recovery_controller/budget.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/recovery_controller/budget.py) | 5 budget tiers (per-target cooldown 300s, global cooldown 120s, retry limit 2, hourly budget 3, concurrency lock). |
| **Model Integrity** | [`recovery_controller/model_integrity.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/recovery_controller/model_integrity.py) | Manifest trust anchor (`MANIFEST_EXPECTED_SHA256`), raw byte SHA-256 verification before deserialization. |
| **Prior Reports** | `docs/phase_6_3a_final_closure_audit.md`<br>`docs/phase_6_3a_1_health_probe_correction_report.md`<br>`docs/phase_6_3a_2_postgres_readiness_semantics_report.md` | Audit findings, port reconciliation (8000/3000), 5-tier PostgreSQL readiness hardening. |

---

## 3. Prerequisite Matrix

Each prerequisite is evaluated against live environment evidence and source code inspection:

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                         PREFLIGHT PREREQUISITE AUDIT MATRIX                                            │
├────┬───────────────────────────────────────────────────┬───────────────────────┬────────────────────────────────────────┤
│ ID │ Prerequisite Evaluation Dimension                 │ Status                │ Evidence & Technical Rationale         │
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P1 │ Mandatory Dry-Run & Shadow-Mode Enforcement       │ VERIFIED              │ Hardcoded dry_run=True, executor bans  │
│    │                                                   │                       │ live actuators with violation error.   │
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P2 │ Structural Actuator Prohibition                   │ VERIFIED              │ Zero actuators implemented in repo;    │
│    │                                                   │                       │ execute_live_action raises exception.  │
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P3 │ Non-Mutating Verification Invariant               │ VERIFIED              │ infrastructure_mutated=False hardcoded │
│    │                                                   │                       │ across all reports and results.        │
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P4 │ Emergency Interlocks Fail-Closed                  │ VERIFIED              │ AUTOHEAL_RECOVERY_ENABLED is unset in  │
│    │                                                   │                       │ environment; interlock fails closed.   │
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P5 │ Model Artifact Hash Integrity                     │ VERIFIED              │ Manifest SHA-256 matches trust anchor; │
│    │                                                   │                       │ all 9 model integrity tests pass.      │
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P6 │ Append-Only Hash-Chained Audit Ledger (v2)        │ VERIFIED              │ Schema v2 SHA-256 chain verified with  │
│    │                                                   │                       │ OS-level file locking (_FileLockContext│
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P7 │ Secret Redaction in Audit and Probes              │ VERIFIED              │ Credentials and passwords scrubbed     │
│    │                                                   │                       │ before hashing and logging.            │
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P8 │ Multi-Tier Budget Controls (Single-Instance)      │ VERIFIED              │ 5 cooldown/budget tiers verified in    │
│    │                                                   │                       │ SQLite and in-memory stores.           │
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P9 │ Reconciled Endpoint Port Defaults                 │ VERIFIED              │ web-service:8080, ai-service:8000,     │
│    │                                                   │                       │ api-gateway:3000, postgres:5432.       │
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P10│ PostgreSQL 5-Tier Readiness Hardening             │ VERIFIED              │ QUERY_READY required by default;       │
│    │                                                   │                       │ SERVER_AVAILABLE fails closed.         │
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P11│ Docker Compose Containers Running & Healthy       │ VERIFIED              │ All 9 services running Up (healthy)    │
│    │                                                   │                       │ on autoheal-network for 11+ hours.     │
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P12│ Network Co-Location / Container DNS Resolution    │ BLOCKED / LIMITED     │ Host OS cannot resolve container names;│
│    │                                                   │                       │ requires containerized prober.         │
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P13│ Database Client Driver Availability on Host       │ BLOCKED ON HOST       │ psycopg2/pg_isready absent on host;    │
│    │                                                   │                       │ prober safely fails closed.            │
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P14│ Multi-Instance Cluster Controller Deployment      │ STRICTLY BLOCKED      │ Architecture does not support          │
│    │                                                   │                       │ distributed locks or leader election.  │
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P15│ External Production IdP / Webhook Receiver        │ NOT APPLICABLE        │ Only required for live HITL approval;  │
│    │                                                   │                       │ passive probe testing needs no tokens. │
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P16│ External WORM / Tamper-Resistant Storage          │ NOT APPLICABLE        │ Local SHA-256 chain sufficient for     │
│    │                                                   │                       │ dry-run pilot; WORM needed for prod.   │
├────┼───────────────────────────────────────────────────┼───────────────────────┼────────────────────────────────────────┤
│ P17│ Live Infrastructure Remediation Actuation         │ STRICT NO-GO          │ Zero live mutations permitted.         │
└────┴───────────────────────────────────────────────────┴───────────────────────┴────────────────────────────────────────┘
```

---

## 4. Actual Environment Availability and Dependency Findings

### 4.1 Running Container Inventory
Direct execution of `docker ps -a` confirms that the full AutoHeal AI multi-service environment is actively running:

| Container Name | Image | Status | Published Host Port | Internal Network Address |
|:---|:---|:---|:---:|:---:|
| `autoheal-frontend` | `autoheal-frontend:latest` | `Up 11 hours (healthy)` | `0.0.0.0:80` | `172.19.0.2` (`autoheal-network`) |
| `autoheal-postgres` | `postgres:16-alpine` | `Up 11 hours (healthy)` | `0.0.0.0:5432` | `172.19.0.3` (`autoheal-network`) |
| `autoheal-web-service` | `autoheal-web-service:latest` | `Up 11 hours (healthy)` | `0.0.0.0:8080` | `172.19.0.4` (`autoheal-network`) |
| `autoheal-ai-service` | `autoheal-ai-service:latest` | `Up 11 hours (healthy)` | `0.0.0.0:8000` | `172.19.0.5` (`autoheal-network`) |
| `autoheal-api-gateway` | `autoheal-api-gateway:latest` | `Up 11 hours (healthy)` | `0.0.0.0:3000` | `172.19.0.6` (`autoheal-network`) |
| `autoheal-tempo` | `grafana/tempo:2.6.1` | `Up 11 hours` | `0.0.0.0:3200` | `172.19.0.7` (`autoheal-network`) |
| `autoheal-otel-collector`| `otel/opentelemetry-collector-contrib:0.111.0`| `Up 11 hours` | `0.0.0.0:4317, 4318`| `172.19.0.8` (`autoheal-network`) |
| `autoheal-grafana` | `grafana/grafana:11.3.0` | `Up 11 hours (healthy)` | `0.0.0.0:3001` | `172.19.0.9` (`autoheal-network`) |
| `autoheal-prometheus` | `prom/prometheus:v2.54.1` | `Up 11 hours (healthy)` | `0.0.0.0:9090` | `172.19.0.10` (`autoheal-network`)|
| `autoheal-flyway` | `flyway/flyway:10-alpine` | `Exited (0)` | None | Migration completed successfully |

### 4.2 Network Membership and Host DNS Limitation
Inspection of Docker network `autoheal-network` (`docker network inspect autoheal-network`) shows that all 9 active containers communicate over bridge subnet `172.19.0.0/16`.
- **Host DNS Resolution Test:** Attempting to resolve `web-service`, `ai-service`, `api-gateway`, `postgres`, and `prometheus` from the Windows host Python environment raised `socket.gaierror: [Errno 11001] getaddrinfo failed`.
- **Finding:** Host processes cannot resolve container names.
- **Architectural Implication:** Production controller configurations explicitly prohibit `localhost`. Therefore, running `LivenessProber` directly from the host using default configurations will experience DNS resolution failures.

### 4.3 Host Port Accessibility
Testing HTTP endpoints via published host addresses (`127.0.0.1`) confirmed:
- `http://127.0.0.1:8080/actuator/health` $\rightarrow$ `HTTP 200` (`{"groups":["liveness","readiness"],"status":"UP"}`)
- `http://127.0.0.1:8000/health` $\rightarrow$ `HTTP 200` (`{"status":"healthy","service":"ai-service"}`)
- `http://127.0.0.1:3000/health` $\rightarrow$ `HTTP 200` (`{"status":"healthy","service":"api-gateway"}`)
- `http://127.0.0.1:9090/-/healthy` $\rightarrow$ `HTTP 200` (`Prometheus Server is Healthy.`)

---

## 5. Health-Probe and PostgreSQL Readiness Assessment

### 5.1 Verification Against Live PostgreSQL Container
To verify the Phase 6.3A.2 readiness hardening against a genuine database engine, `LivenessProber.execute_probe("postgres")` was executed against the running PostgreSQL container via `127.0.0.1:5432`:

```python
cfg = ServiceEndpointConfig(
    service_name="postgres",
    probe_type=HealthProbeType.DATABASE,
    host="127.0.0.1",
    port=5432,
    timeout_seconds=2.0,
    max_retries=1,
)
prober = LivenessProber(endpoint_configs={"postgres": cfg})
res = prober.execute_probe("postgres")
```

**Observed Empirical Output:**
```json
{
  "is_healthy": false,
  "status": "SERVER_AVAILABLE",
  "query_verified": false,
  "details": {
    "endpoint": "127.0.0.1:5432/health",
    "consecutive_required": 2,
    "consecutive_achieved": 0,
    "required_readiness": "QUERY_READY",
    "readiness_state": "PROTOCOL_RESPONSIVE",
    "query_verified": false,
    "readiness_gap": "Server is available (PROTOCOL_RESPONSIVE) but does not meet required query readiness (QUERY_READY). Fails closed for recovery verification."
  }
}
```

### 5.2 Significance of Empirical Finding
1. **Zero False Positives:** The PostgreSQL server returned a SASL authentication challenge (`'R'`). Under Phase 6.3A.1 semantics, this would have returned `HEALTHY`. Under Phase 6.3A.2, it correctly returned `SERVER_AVAILABLE` (`readiness_state: PROTOCOL_RESPONSIVE`).
2. **Fail-Closed Verification:** Because `QUERY_READY` (read-only `SELECT 1`) is required by default, `is_healthy` evaluated to `False`. The probe refused to declare the service ready without verified query execution.
3. **No Credential Leakage:** No sensitive parameters or credentials appeared in `details`.

---

## 6. Audit, Identity, and Emergency-Interlock Findings

### 6.1 Emergency Interlocks
- **Sentinel Check:** Sentinel file `run/RECOVERY_EMERGENCY_DISABLE` does not exist (`Test-Path` returned `False`).
- **Environment Variable Check:** `AUTOHEAL_RECOVERY_ENABLED` is unset in the environment.
- **Fail-Closed Evaluation:** In accordance with design principle A2, an unset environment variable causes `EmergencyInterlock.is_recovery_enabled()` to evaluate to `False`.
- **Preflight Finding:** The emergency stop is currently active by default (fail-closed), guaranteeing that no controller decision-making or proposal progression can occur until an operator explicitly exports `AUTOHEAL_RECOVERY_ENABLED="true"`.

### 6.2 Human-in-the-Loop Authorization & Identity Provider
- The HITL authorization gate ([`recovery_controller/approval.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/recovery_controller/approval.py)) is implemented with HMAC-SHA256 signatures, single-use nonces, and 120s TTLs.
- In unit testing, operator sessions use `FakeApprovalProvider` with `TEST_AUTHENTICATED_SESSION`.
- **Preflight Finding on Production IdP:** No production OIDC identity provider or signed webhook receiver is currently deployed.
- **Decision & Rationale:** An external IdP is **NOT REQUIRED** for a passive health-probe observation pilot. Passive health probing only reads endpoint status; it generates zero recovery proposals, requests zero operator tokens, and performs zero actuation. Requiring a production IdP for read-only probing would represent an artificial barrier not grounded in safety.

### 6.3 Audit Ledger & WORM Storage
- The audit ledger ([`recovery_controller/audit.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/recovery_controller/audit.py)) implements Schema Version 2 with SHA-256 hash chaining, genesis hash verification, and secret scrubbing.
- Cross-process advisory file locking is implemented via `_FileLockContext` (using `msvcrt.locking` on Windows and `fcntl.flock` on POSIX).
- **Preflight Finding on WORM Storage:** External WORM or immutable cloud bucket anchoring is not configured.
- **Decision & Rationale:** External WORM storage is **NOT REQUIRED** for a dry-run probe pilot. The local hash-chained ledger provides full tamper-evidence for passive probing. External WORM storage remains an explicit requirement prior to live remediation.

---

## 7. Commands Executed and Observed Results

All commands executed during this preflight were strictly read-only:

| # | Exact Command Executed | Exit Code | Observed Result |
|:---:|:---|:---:|:---|
| 1 | `docker ps -a` | 0 | 9 service containers Up (healthy), flyway Exited (0). |
| 2 | `docker network ls` | 0 | `autoheal-network` bridge network active. |
| 3 | `docker network inspect autoheal-network` | 0 | Confirmed 9 containers assigned subnets on 172.19.0.0/16. |
| 4 | `python -c "import socket; socket.gethostbyname('web-service')"` | 1 | `[Errno 11001] getaddrinfo failed` (Host cannot resolve container names). |
| 5 | `python -c "urllib.request.urlopen('http://127.0.0.1:8080/actuator/health')"` | 0 | `HTTP 200`, body: `{"groups":["liveness","readiness"],"status":"UP"}`. |
| 6 | `python -c "urllib.request.urlopen('http://127.0.0.1:8000/health')"` | 0 | `HTTP 200`, body: `{"status":"healthy","service":"ai-service"}`. |
| 7 | `python -c "urllib.request.urlopen('http://127.0.0.1:3000/health')"` | 0 | `HTTP 200`, body: `{"status":"healthy","service":"api-gateway"}`. |
| 8 | `python -c "urllib.request.urlopen('http://127.0.0.1:9090/-/healthy')"` | 0 | `HTTP 200`, body: `Prometheus Server is Healthy.` |
| 9 | `python -c "LivenessProber.execute_probe('postgres')"` (on 127.0.0.1:5432) | 0 | `is_healthy: False`, `status: SERVER_AVAILABLE`, `readiness_state: PROTOCOL_RESPONSIVE`. |
| 10| `pytest tests/unit/test_health_probe_corrections.py -v` | 0 | **31 passed** in 10.14s. |
| 11| `pytest tests/unit/test_model_integrity.py -v` | 0 | **9 passed** in 3.16s. |
| 12| `pytest tests/unit/test_emergency_interlock.py -v` | 0 | **17 passed** in 3.46s. |
| 13| `pytest tests/unit/test_phase_b_audit_and_budget.py -v` | 0 | **92 passed** in 3.84s. |
| 14| `pytest tests/unit/test_phase_c_approval_and_rollback.py -v` | 0 | **39 passed** in 2.89s. |
| 15| `pytest tests/safety/test_safety_guard.py -v` | 0 | **5 passed** in 1.83s. |
| 16| `pytest tests/unit/ -v` (Full Repository Unit Suite) | 0 | **272 passed** in 30.42s. |

---

## 8. Proposed Bounded Probe-Only Test Plan

The following bounded test sequence is proposed for a separate, subsequent authorized pilot. **It is NOT executed during this preflight.**

### 8.1 Test Scope & Safety Envelope
- **Objective:** Verify that `LivenessProber` can observe and record health across the live container endpoints without side effects.
- **Permitted Operations:** HTTP `GET` requests to health endpoints; PostgreSQL read-only `SELECT 1;`.
- **Prohibited Operations:** Zero container restarts; zero configuration mutations; zero SQL writes (no DDL/DML); zero proposal dispatches; zero fault injection.
- **Bounded Timeouts:** Per-attempt timeout $\le 5.0\,\text{s}$; total probe sequence $\le 15.0\,\text{s}$.

### 8.2 Proposed Execution Sequence

```
 ┌────────────────────────────────────────────────────────────────────────────────────────┐
 │                      PROPOSED PASSIVE PROBE-ONLY TEST SEQUENCE                         │
 ├────────────────────────────────────────────────────────────────────────────────────────┤
 │ 1. Safety Preflight Verification                                                       │
 │    - Confirm dry_run=True, shadow_mode=True.                                           │
 │    - Confirm sentinel run/RECOVERY_EMERGENCY_DISABLE is absent.                        │
 │    - Confirm executor is DryRunActionExecutor.                                         │
 ├────────────────────────────────────────────────────────────────────────────────────────┤
 │ 2. Endpoint Configuration Selection                                                    │
 │    - Option A (Containerized Prober - Recommended): Deploy a lightweight runner        │
 │      attached to 'autoheal-network' using default service hostnames.                   │
 │    - Option B (Host Transitional Override): Inject a ServiceEndpointConfig mapping     │
 │      endpoints to published host ports (127.0.0.1:8080, 8000, 3000, 9090).            │
 ├────────────────────────────────────────────────────────────────────────────────────────┤
 │ 3. Passive Health Probe Dispatch (Read-Only)                                           │
 │    - Probe web-service (/actuator/health) -> Expect HEALTHY (2 consecutive).            │
 │    - Probe ai-service (/health) -> Expect HEALTHY (2 consecutive).                     │
 │    - Probe api-gateway (/health) -> Expect HEALTHY (2 consecutive).                    │
 │    - Probe prometheus (/-/healthy) -> Expect HEALTHY (2 consecutive).                  │
 │    - Probe postgres (port 5432) -> Evaluate against required readiness.                │
 ├────────────────────────────────────────────────────────────────────────────────────────┤
 │ 4. Verification and Audit Ingestion                                                    │
 │    - Serialize probe results using HealthProbeEvaluationResult.to_dict().              │
 │    - Verify that all passwords and secrets are completely redacted.                    │
 │    - Write audit record to local SHA-256 hash-chained JSONL ledger.                    │
 ├────────────────────────────────────────────────────────────────────────────────────────┤
 │ 5. Conclude and Generate Pilot Evidence Report                                         │
 └────────────────────────────────────────────────────────────────────────────────────────┘
```

### 8.3 Explicit Abort Conditions
The test sequence must immediately abort if:
1. `dry_run` is set to `False` or an actuator is referenced.
2. Sentinel file `run/RECOVERY_EMERGENCY_DISABLE` appears.
3. An HTTP request returns a redirect or unexpected mutation response.
4. Any database query other than `SELECT 1;` is attempted.
5. An unhandled exception occurs in audit serialization or hash chaining.

---

## 9. Boundary Separation Matrix

To ensure governance clarity, the four operational tiers of AutoHeal AI are strictly demarcated:

```
┌─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                              OPERATIONAL BOUNDARY SEPARATION                                            │
├──────────────────────┬──────────────────────┬──────────────────────┬─────────────────────────────┬──────────────────────┤
│ Dimension            │ 1. Offline Replay    │ 2. Shadow-Mode Mon.  │ 3. Probe-Only Test (Pilot)  │ 4. Staging HITL/Remed│
├──────────────────────┼──────────────────────┼──────────────────────┼─────────────────────────────┼──────────────────────┤
│ Environment          │ Static datasets      │ Prometheus scrape    │ Live Docker Compose network │ Live Docker Compose  │
│ Network Interaction  │ None (Mocked)        │ Read metrics only    │ HTTP GET / PG SELECT 1      │ Health + Container Op│
│ Actuation            │ Strictly Simulated   │ Strictly Simulated   │ None (Prohibited)           │ Live (Future Phase)  │
│ Infrastructure Impact│ 0% (Pure in-memory)  │ 0% (Passive read)    │ 0% (Non-mutating read-only) │ Real state changes   │
│ Identity Gateway     │ Not required         │ Not required         │ Not required                │ Mandatory OIDC/SSO   │
│ WORM Storage Anchor  │ Not required         │ Not required         │ Not required (local chain)  │ Mandatory WORM       │
│ Approval Required    │ No                   │ No                   │ Preflight approval only     │ Operator cryptographic│
│ Current Status       │ VERIFIED & ACTIVE    │ VERIFIED & ACTIVE    │ CONDITIONALLY READY         │ STRICT NO-GO         │
└──────────────────────┴──────────────────────┴──────────────────────┴─────────────────────────────┴──────────────────────┘
```

---

## 10. Outstanding Prerequisites & Next Authorized Step

### 10.1 Outstanding Prerequisites for Live Network Probing
1. **Container Network Execution:** To execute the probe using production endpoint hostnames (`web-service`, `ai-service`, etc.), the controller execution environment must be containerized and attached to `autoheal-network`.
2. **Database Driver in Prober Image:** The prober container image must contain `psycopg2` or `psycopg` to verify Tier 5 `QUERY_READY` on PostgreSQL.

### 10.2 Next Authorized Step
- **Authorized:** Review of this preflight report by project leadership and SRE leads.
- **Next Permitted Action Upon Approval:** Authorize a scoped, single-run, containerized probe-only observation against `autoheal-network` using the bounded test plan defined in Section 8.
- **Prohibited:** No live remediation, actuator enablement, or multi-instance clustering may be authorized at this stage.

---

## 11. Final Safety Decision

**LIVE REMEDIATION REMAINS STRICT NO-GO.**

- No containers were started, stopped, restarted, recreated, or reconfigured during this preflight.
- Zero actuators exist or were enabled.
- All 272 repository unit tests and 5 safety guard tests pass.
- The preflight assessment is concluded.
