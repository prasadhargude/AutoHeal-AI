# AutoHeal AI — Phase 6.3A.4: Probe-Only Pilot Approval Package

**Document Reference:** `docs/phase_6_3a_4_probe_only_pilot_approval_package.md`  
**Execution Date:** 2026-10-28  
**Role:** Senior Python Systems Engineer, Distributed Systems Engineer, SRE, and Principal Security Auditor  
**Scope:** Review-Ready Approval Package for a Single-Run, Containerized, Read-Only Health-Probe Pilot Against `autoheal-network` (Final Safety Consistency Corrections Applied in Phase 6.3A.4R.15)  
**Operational Status:** **PENDING EXPLICIT APPROVAL**  
**Remediation Status:** **STRICT NO-GO FOR LIVE REMEDIATION** (Multi-Instance Clustering: **STRICTLY BLOCKED**)

---

## Executive Approval Summary

This document submits a review-ready, formal approval package for a single-run, containerized, read-only health-probe pilot against the existing Docker Compose bridge network (`autoheal-network`).

This package reconciles the empirical findings of Phase 6.3A.3 ([`docs/phase_6_3a_3_staging_pilot_preflight_report.md`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/docs/phase_6_3a_3_staging_pilot_preflight_report.md)), the port reconciliation of Phase 6.3A.1 ([`docs/phase_6_3a_1_health_probe_correction_report.md`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/docs/phase_6_3a_1_health_probe_correction_report.md)), the 5-tier PostgreSQL readiness semantics of Phase 6.3A.2 ([`docs/phase_6_3a_2_postgres_readiness_semantics_report.md`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/docs/phase_6_3a_2_postgres_readiness_semantics_report.md)), and the consolidated supervisory, ownership, and timeout findings of Phase 6.3A.4R.13, with final safety consistency corrections incorporated in Phase 6.3A.4R.15.

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                          PHASE 6.3A.4 PROBE-ONLY PILOT GOVERNANCE ENVELOPE                             │
├─────────────────────────────────────────┬──────────────────────┬───────────────────────────────────────┤
│ Operational Dimension                   │ Status               │ Governing Principle                   │
├─────────────────────────────────────────┼──────────────────────┼───────────────────────────────────────┤
│ Proposed Single-Run Probe Pilot         │ PENDING APPROVAL     │ Zero execution permitted in this task │
│ Offline Replay & Diagnostic Inference   │ VERIFIED & READY     │ 100% test pass; shadow-mode active    │
│ Multi-Instance Controller Deployment    │ STRICTLY BLOCKED     │ Single-instance architecture only     │
│ Live Actuation / Infrastructure Mutation│ STRICT NO-GO         │ Zero live actuators; non-mutating only│
└─────────────────────────────────────────┴──────────────────────┴───────────────────────────────────────┘
```

> [!IMPORTANT]
> **GOVERNANCE NOTICE:** This document prepares an approval decision for project leadership and SRE leads. **It does NOT grant approval, and NO pilot commands or network containers are executed during this task.** The proposed pilot remains strictly blocked until formal cryptographic/human sign-off is recorded in Section 9.

---

## 1. Purpose and Strict Scope

### 1.1 Operational Intent
The proposed pilot is designed to evaluate AutoHeal AI's active health probe engine ([`recovery_controller/health_probe.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/recovery_controller/health_probe.py)) in a live container network environment under strict read-only observation constraints.

The objective is solely to verify whether:
1. The prober can resolve container DNS hostnames within `autoheal-network` (`web-service`, `ai-service`, `api-gateway`, `postgres`, `prometheus`).
2. Active HTTP health probes correctly observe application health states without mutating services.
3. PostgreSQL query readiness (Tier 5: `QUERY_READY`) can be verified via a standard database client executing read-only `SELECT 1;`.
4. The prober emits fully redacted, secret-free evaluation dictionaries and records a tamper-evident SHA-256 hash-chained audit record in local append-only storage.

### 1.2 Boundary Separation and Operational Demarcation
To guarantee that no operational boundaries are blurred, the four tiers of AutoHeal AI operation are strictly demarcated:

```
┌─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                             OPERATIONAL TIER DEMARCATION                                                │
├──────────────────────┬──────────────────────┬──────────────────────┬─────────────────────────────┬──────────────────────┤
│ Dimension            │ Tier 1: Unit/Replay  │ Tier 2: Shadow Scrape│ Tier 3: Probe Pilot (HERE)  │ Tier 4: Live Staging │
├──────────────────────┼──────────────────────┼──────────────────────┼─────────────────────────────┼──────────────────────┤
│ Target Environment   │ Mocked In-Memory     │ Prometheus Pull      │ Live 'autoheal-network'     │ Live Staging Fleet   │
│ Target Interaction   │ Synthetic responses  │ Read metrics only    │ Read HTTP GET / PG SELECT 1 │ Docker stop/restart  │
│ Controller State     │ Dry-run / In-memory  │ Dry-run / In-memory  │ Single-run Ephemeral Runner │ Daemon Controller    │
│ Recovery Proposal    │ Simulated            │ In-memory record     │ STRICTLY PROHIBITED (None)  │ Cryptographic HITL   │
│ Actuator Invocations │ Zero                 │ Zero                 │ STRICTLY PROHIBITED (Zero)  │ Live Container Ops   │
│ Infrastructure Impact│ 0% (None)            │ 0% (None)            │ 0% (Non-mutating read-only) │ Real state changes   │
│ Storage Requirements │ Ephemeral temp       │ Local JSONL ledger   │ Local SHA-256 Ledger (v2)   │ Cloud WORM Storage   │
│ Current Status       │ VERIFIED (272 tests) │ ACTIVE IN SHADOW     │ PENDING EXPLICIT APPROVAL   │ STRICT NO-GO         │
└──────────────────────┴──────────────────────┴──────────────────────┴─────────────────────────────┴──────────────────────┘
```

### 1.3 Strict Exclusions
The proposed pilot explicitly excludes:
- Any invocation of `ActionExecutor`, `execute_live_action`, or recovery dispatch pathways.
- Any generation of `RecoveryProposal` objects or scheduling of remediation actions.
- Starting, stopping, pausing, killing, restarting, or reconfiguring any existing Docker containers.
- Modifying Docker Compose definitions, networks, volumes, or environment variables.
- Performing database writes (DDL, DML, `INSERT`, `UPDATE`, `DELETE`, `CREATE`, `DROP`, `ALTER`).
- Performing chaos engineering, fault injection, synthetic load injection, or latency manipulation.
- Multi-instance deployment, distributed leader election, or cluster orchestration.

### 1.4 Narrowly Authorized Ephemeral Lifecycle vs. Prohibited Infrastructure Mutations
To prevent ambiguity during operational audits, the physical infrastructure lifecycle and the exact boundary of `infrastructure_mutated: false` are strictly demarcated:
- **Narrowly Authorized Runner Lifecycle:** The proposed pilot is authorized solely to create exactly one ephemeral runner container (`autoheal-probe-runner`) and temporarily attach it to `autoheal-network`. During execution, Docker container inventory expands temporarily from 9 to 10 containers (and network membership expands from 9 to 10 endpoints). Upon process exit, the supervisor's verified removal sequence terminates and removes the container, independently confirming container absence via `docker inspect` before unlinking runtime state, returning Docker inventory to exactly 9 containers. This temporary observation harness lifecycle does **not** constitute an infrastructure mutation.
- **Prohibited Target Infrastructure Changes (`infrastructure_mutated: false`):** Zero modifications may be made to existing application containers, compose definitions, networks, volumes, or databases. The 9 existing application containers must maintain identical Container IDs, creation timestamps, configurations, and `Up (healthy)` statuses before, during, and after the pilot run. The audit ledger claim `infrastructure_mutated: false` explicitly certifies that the 9 target services and database remain 100% unaltered.
- **Fatal Abort on Unexpected Modification:** Any modification to existing target containers, configuration, or data, or any failure of the runner to terminate and leave residual container state, violates this boundary and triggers an immediate fatal abort condition.

---

## 2. Preflight Evidence and Limitations

### 2.1 Reconciled Preflight Evidence from Phase 6.3A.1, 6.3A.2, and 6.3A.3
The proposed pilot builds upon three sequentially verified preflight milestones:

1. **Phase 6.3A.1 (Endpoint Port Defaults Reconciliation):**
   - Reconciled default port allocations across the repository:
     - `ai-service`: Internal port `8000` (FastAPI), path `/health`.
     - `api-gateway`: Internal port `3000` (Node.js/Express), path `/health`.
     - `web-service`: Internal port `8080` (Spring Boot Actuator), path `/actuator/health`.
     - `postgres`: Internal port `5432` (PostgreSQL 16), path `""`.
     - `prometheus`: Internal port `9090` (Prometheus 2.54.1), path `/-/healthy`.
   - Corrected historical port mismatches (eliminating references to legacy ports 5000 and 8000 for web-service).

2. **Phase 6.3A.2 (PostgreSQL Readiness Semantics Hardening):**
   - Eliminated wire-protocol false positives where receiving an authentication challenge (`'R'`) previously returned `HEALTHY`.
   - Established an explicit 5-tier monotonic readiness hierarchy:
     $$\text{TCP\_CONNECTED} \rightarrow \text{PROTOCOL\_RESPONSIVE} \rightarrow \text{SERVER\_ACCEPTING\_CONNECTIONS} \rightarrow \text{AUTHENTICATED\_SESSION} \rightarrow \text{QUERY\_READY}$$
   - Enforced that `QUERY_READY` (Tier 5) is required by default. Receiving `PROTOCOL_RESPONSIVE` yields `SERVER_AVAILABLE`, which strictly fails closed (`is_healthy: False`).

3. **Phase 6.3A.3 (Read-Only Preflight Audit Findings):**
   - All 9 application containers were inspected and verified `Up (healthy)` on `autoheal-network` (`172.19.0.0/16`).
   - Host port probes via `127.0.0.1` confirmed that all 4 HTTP services return `HTTP 200` with expected health payloads.
   - Live testing of the PostgreSQL container via `127.0.0.1:5432` proved that without an installed database driver (`psycopg2`), the prober returned `SERVER_AVAILABLE` (`PROTOCOL_RESPONSIVE`) and safely failed closed (`is_healthy: False`), demonstrating zero false positives on live infrastructure.
   - All 272 repository unit tests and 5 safety tests passed without error.

### 2.2 Distinction Between Preflight Checks and Formal Containerized Pilot
A clear boundary exists between the read-only inspection reported in Phase 6.3A.3 and the proposed formal pilot:

| Technical Attribute | Phase 6.3A.3 Preflight Inspection | Proposed Phase 6.3A.4 Pilot |
|:---|:---|:---|
| **Execution Context** | Host OS Windows Python virtual environment | Isolated ephemeral container inside `autoheal-network` |
| **Target Addressing** | Published host loopback (`127.0.0.1:<port>`) | Native container hostnames (`web-service:8080`, etc.) |
| **DNS Resolution** | Failed for container names (`[Errno 11001]`) | Native Docker internal embedded DNS (`127.0.0.11`) |
| **PostgreSQL Driver** | Absent on host (`psycopg2` missing $\rightarrow$ failed closed) | Pre-installed `psycopg2-binary` executing `SELECT 1;` |
| **Audit Chaining** | In-memory unit test verification only | Append-only SHA-256 JSONL ledger record emitted |
| **Status** | **COMPLETED PREFLIGHT AUDIT** | **PENDING EXPLICIT APPROVAL (UNEXECUTED)** |

> [!NOTE]
> **No formal pilot has yet occurred.** Phase 6.3A.3 provided empirical evidence of container health and verified fail-closed behavior on host loopback. The formal containerized network pilot is a distinct, unexecuted operation requiring leadership sign-off.

### 2.3 Preflight Limitations and Architectural Constraints
1. **Host-to-Container DNS Incompatibility:** Because Windows host networking cannot resolve Docker container names directly, the prober cannot run on the host OS without violating the production prohibition against hardcoded `localhost`. The prober must be containerized.
2. **Single-Instance Deployment Invariant:** AutoHeal AI contains no distributed locking mechanism, distributed state machine, or consensus protocol. The controller and prober are strictly single-instance. Running multiple prober instances concurrently is strictly prohibited.
3. **Identity Provider (IdP) and WORM Storage Status:**
   - External OIDC/SSO identity federation and cloud WORM storage are **not** present in the current local environment.
   - As established in Phase 6.3A.3 (§6.2, §6.3), an external IdP and cloud WORM are required solely for Tier 4 live remediation (where operator identity and non-repudiation of mutations are mandatory).
   - For a Tier 3 read-only probe pilot, local SHA-256 hash chaining with OS file locking provides adequate tamper evidence.

---

## 3. Exact Proposed Pilot Specification

### 3.1 Isolated Runner Container Specification
The proposed runner is an ephemeral, minimal container designed solely to execute `LivenessProber` against `autoheal-network`.

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                              EPHEMERAL RUNNER ARCHITECTURE OVERVIEW                                    │
│                                                                                                        │
│  ┌──────────────────────────────────────────────────────────────────────────────────────────────────┐  │
│  │ Docker Bridge Network: autoheal-network (172.19.0.0/16)                                          │  │
│  │                                                                                                  │  │
│  │  ┌───────────────────────┐   HTTP GET (3s timeout)     ┌──────────────────────────────────────┐  │  │
│  │  │ autoheal-probe-runner │────────────────────────────►│ autoheal-web-service (:8080)        │  │  │
│  │  │ (Ephemeral Container) │                             └──────────────────────────────────────┘  │  │
│  │  │                       │   HTTP GET (3s timeout)     ┌──────────────────────────────────────┐  │  │
│  │  │ - Python 3.11-slim    │────────────────────────────►│ autoheal-ai-service (:8000)         │  │  │
│  │  │ - psycopg2-binary     │                             └──────────────────────────────────────┘  │  │
│  │  │ - read_only_rootfs    │   HTTP GET (3s timeout)     ┌──────────────────────────────────────┐  │  │
│  │  │ - drop: ALL caps      │────────────────────────────►│ autoheal-api-gateway (:3000)        │  │  │
│  │  │ - no docker.sock      │                             └──────────────────────────────────────┘  │  │
│  │  │ - non-root user       │   HTTP GET (3s timeout)     ┌──────────────────────────────────────┐  │  │
│  │  │                       │────────────────────────────►│ autoheal-prometheus (:9090)         │  │  │
│  │  │                       │                             └──────────────────────────────────────┘  │  │
│  │  │                       │   SELECT 1; (3s timeout)    ┌──────────────────────────────────────┐  │  │
│  │  │                       │────────────────────────────►│ autoheal-postgres (:5432)            │  │  │
│  │  └──────────┬────────────┘                             └──────────────────────────────────────┘  │  │
│  │             │                                                                                    │  │
│  └─────────────┼────────────────────────────────────────────────────────────────────────────────────┘  │
│                │ Serialized Audit Entry (SHA-256 hash chain)                                           │
│                ▼                                                                                       │
│  ┌──────────────────────────┐                                                                          │
│  │ Host Log Mount (ro code) │                                                                          │
│  │ ./logs/pilot_audit.jsonl │                                                                          │
│  └──────────────────────────┘                                                                          │
└────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

#### Minimal Container Profile:
- **Base Image:** Dedicated ephemeral probe image (`autoheal-probe-runner:latest` based on `python:3.12-slim` packaging `psycopg2-binary==2.9.9`). Note: `autoheal-ai-service:latest` lacks `psycopg2-binary` and cannot achieve Tier 5 `QUERY_READY`. The runner image is an explicit post-approval build prerequisite.
- **Installed Dependencies:** `python:3.12-slim`, `psycopg2-binary==2.9.9`, standard library `urllib`, `socket`, `hashlib`, `json`.
- **Injected Code:** Read-only mount of `recovery_controller/` directory into `/app/recovery_controller:ro`.
- **Injected Runner Script:** Read-only mount of standalone script `scratch/pilot_runner.py` into `/app/pilot_runner.py:ro`.
- **Secret File Mount (Primary):** Read-only mount of narrowly permissioned secret file `scratch/secrets/pg_password.txt` into `/run/secrets/pg_password:ro`.
- **Output Mount:** Dedicated isolated scratch directory `scratch/pilot_run` mounted to `/app/output:rw` (pre-created on host).
- **Privileges:** `security-opt=no-new-privileges:true`, `cap-drop=ALL`, `user=1000:1000`, `read_only_rootfs=true`, `tmpfs=/tmp:rw,noexec,nosuid,size=16m`.
- **Docker Socket:** Strictly prohibited. No volume mount of `/var/run/docker.sock`.
- **Network Mode:** Joined exclusively to `autoheal-network`. No ports published to the host.

### 3.2 Target Hostnames, Endpoints, and Reconciled Timing Architecture

| Target Service | Network Hostname | Internal Port | Target Path / Query | Expected Outcome | Per-Probe Timeout | Max Retries | Retry Interval |
|:---|:---|:---:|:---|:---|:---:|:---:|:---:|
| **Web Service** | `web-service` | `8080` | `GET /actuator/health` | `HTTP 200`, `status: UP` | 3.0s | 2 | 1.0s |
| **AI Service** | `ai-service` | `8000` | `GET /health` | `HTTP 200`, `status: healthy`| 3.0s | 2 | 1.0s |
| **API Gateway** | `api-gateway` | `3000` | `GET /health` | `HTTP 200`, `status: healthy`| 3.0s | 2 | 1.0s |
| **Prometheus** | `prometheus` | `9090` | `GET /-/healthy` | `HTTP 200`, text healthy | 3.0s | 2 | 1.0s |
| **PostgreSQL** | `postgres` | `5432` | `SELECT 1;` | `QUERY_READY` (`query_verified: true`)| 3.0s | 2 | 1.0s |

#### Multi-Tier Timing and Deadline Hierarchy:
- **Per-Probe Attempt Timeout:** 3.0s per attempt. Max Attempts: 2 per endpoint. Retry Interval: 1.0s.
- **In-Socket Probing Loop Budget:** 35.0s cumulative worst-case probing budget across all 5 endpoints ($(3.0\,\text{s} + 1.0\,\text{s}) \times 2 \times 5 = 35.0\,\text{s}$). Nominal healthy evaluation across all 5 services is ~0.5s–1.0s.
- **Ephemeral Runner Execution Timeout Trigger:** 45.0s execution timeout trigger with a 5.0s SIGKILL escalation grace period (`timeout --kill-after=5s 45s docker start -a "${RUNNER_CID}"`), accounting for Python startup, module imports, socket probing loop, and audit record serialization.
- **Outer Supervisor Timeout Trigger:** 75.0s execution timeout trigger (`timeout --kill-after=25s 75s "$0" "$@"`), bounding the entire supervisor lifecycle and initiating cleanup traps if unhandled delays occur.
- **Escalation Interval:** 25.0s outer escalation grace interval between the 75.0s SIGTERM trigger and kernel SIGKILL delivery.
- **Nominal Configured Host-Process Termination Target:** **100.0s** ($75.0\,\text{s} + 25.0\,\text{s}$). This represents a configured process-supervision ceiling under stated assumptions—**not** an unconditional guarantee that every child process or Docker-managed container is terminated.
- **Path-Specific Cleanup & Verification Budget Calculations:**  
  Each Docker CLI command is bounded by a 3.0s trigger plus 1.0s kill-after escalation, establishing a 4.0s worst-case bound per CLI operation (`timeout --kill-after=1s 3s docker ...`). The cleanup duration varies deterministically across reachable execution paths:
  1. *Path 1: Clean Early Abort / Confirmed Absent Path (1 operation = 4.0s):*  
     Single reconciliation query (`docker ps -a -q --filter ...`) confirming zero matching containers. Worst-case execution: $1 \times 4.0\,\text{s} = 4.0\,\text{s}$, leaving $+21.0\,\text{s}$ surplus before outer escalation.
  2. *Path 2: Normal Known-CID Cleanup Path (5 operations = 20.0s):*  
     Ownership label inspect (4.0s) + run-ID label inspect (4.0s) + container kill (4.0s) + container rm (4.0s) + absence verification inspect (4.0s). Worst-case execution: $5 \times 4.0\,\text{s} = 20.0\,\text{s}$, leaving an arithmetically consistent $+5.0\,\text{s}$ surplus buffer before outer SIGKILL escalation.
  3. *Path 3: Partial-Creation / Orphan-Reconciliation Recovery Path (6 operations = 24.0s):*  
     Orphan reconciliation query (4.0s) + ownership label inspect (4.0s) + run-ID label inspect (4.0s) + container kill (4.0s) + container rm (4.0s) + absence verification inspect (4.0s). Worst-case execution: $6 \times 4.0\,\text{s} = 24.0\,\text{s}$, strictly fitting within the 25.0s escalation grace with a $+1.0\,\text{s}$ surplus buffer. *(Note: Consolidating label inspection into a single inspect call reduces Path 3 to 5 operations / 20.0s with +5.0s surplus; when executed as two independent queries for defensive isolation, Path 3 requires 6 operations / 24.0s, remaining arithmetically bounded by the 25.0s window).*
- **Consecutive Healthy Threshold:** 2 consecutive successful checks per target before declaring the target healthy.

> [!IMPORTANT]
> **BOUNDARY DISTINCTIONS — SEVEN TIMING, CONTROL, AND LIFECYCLE DOMAINS:**  
> To prevent conflating host operating system semantics with Docker Engine state, seven operational domains are strictly distinguished:
> 1. **Supervisor Timeout Trigger (75.0s):** The threshold at which the outer supervisor wrapper dispatches SIGTERM to the inner supervisor process group, activating signal traps.
> 2. **Escalation Interval (25.0s):** The dedicated kernel grace period between SIGTERM and SIGKILL, providing a bounded window for the supervisor trap handler to execute cleanup commands.
> 3. **Individual Command Timeouts (3.0s trigger + 1.0s kill-after = 4.0s max):** Bounded execution limits enforced on each individual Docker CLI invocation (`timeout --kill-after=1s 3s docker ...`), ensuring no single Docker query or removal command hangs indefinitely.
> 4. **Cleanup and Verification Budget (4.0s to 24.0s path-dependent):** The arithmetically verified worst-case budget across reachable cleanup paths ($4.0\,\text{s}$ for Path 1, $20.0\,\text{s}$ for Path 2, $24.0\,\text{s}$ for Path 3). Even the most conservative 6-operation recovery sequence ($24.0\,\text{s}$) strictly satisfies the 25.0s escalation window ($24.0\,\text{s} \le 25.0\,\text{s}$).
> 5. **Host-Process Termination (~100.0s target):** Enforced by the host operating system kernel terminating the supervisor bash process group. This bounds host execution time under normal OS scheduling assumptions, but does **not** ensure remote container cessation if Docker daemon channels are blocked.
> 6. **Docker Daemon-Side Termination:** Daemon-side cessation of the container workload (`docker kill` / `docker rm -f`). If Docker Engine is deadlocked, hung, or unresponsive, daemon-side termination may stall regardless of host process termination.
> 7. **Confirmed Container Removal:** Independent post-removal verification via `docker inspect "${RUNNER_CID}"` confirming absence (non-zero exit and `"No such container"`). If Docker Engine fails to confirm removal, container cleanup is **NOT** considered guaranteed. The state is formally classified as `UNVERIFIED_REMOVAL`, resulting in a non-zero exit code, preservation of all ownership metadata in `${RUN_DIR}`, and mandatory manual SRE remediation.
> 
> *Note: All timeout thresholds and cleanup budgets described herein represent design specifications. They have NOT been tested or runtime-verified on live infrastructure.*

### 3.3 Credential-Injection Architecture & Trust Boundaries

#### Primary Method: Read-Only Mounted Secret File
To prevent database passwords from leaking into shell command arguments, shell history (`.bash_history`, `ConsoleHost_history.txt`), host process listings (`ps aux` / `Get-Process`), or container inspection metadata (`docker inspect .Config.Env`), the primary injection method mounts a single-purpose, host-protected secret file:
- **Host Secret File:** `scratch/secrets/pg_password.txt` (restricted host NTFS/POSIX permissions; readable only by the operating user).
- **Container Target:** Mounted read-only at `/run/secrets/pg_password:ro`.
- **Runtime Handling:** The standalone runner script reads the password from `/run/secrets/pg_password` at startup and sets `os.environ["POSTGRES_PASSWORD"]` in-process for `LivenessProber`.
- **Process-Level Exposure Boundary:** Setting `os.environ["POSTGRES_PASSWORD"]` places the credential into the Python process environment and heap memory. Inside Linux, this is accessible via `/proc/<pid>/environ` (or `/proc/1/environ`) to processes sharing the container user namespace or root, and is inherited by any child subprocesses. The secret file eliminates command-line and `.Config.Env` metadata exposure, but does **not** eliminate in-process environment variable or memory exposure.
- **Future Architectural Hardening Alternative:** Direct parameter injection (e.g. `db_password_file` in `ServiceEndpointConfig`) avoids `os.environ` entirely; tracked as a post-pilot architectural improvement in Phase 6.3A.4R.3.

#### Host and Daemon Trust Assumptions:
1. **Host Administrator Trust:** Any host user with read permissions to `scratch/secrets/pg_password.txt` or administrative host privileges can inspect the secret.
2. **Docker Daemon Administrator Trust:** The Docker daemon runs with root privileges. Any administrator with root access to the host or access to the Docker daemon socket can inspect container mounts or read files from the host filesystem. The secret file does **not** make credentials inaccessible to privileged daemon administrators.
3. **Guarantee:** The secret-file pattern minimizes ambient exposure and guarantees that `docker inspect autoheal-probe-runner` reveals **zero** database passwords in `.Config.Env`.

#### Secondary Fallback Method: Environment Variable Pass-Through
If secret-file mounting is unsupported in a specific test harness, pass-through environment injection (`-e POSTGRES_PASSWORD`) may be used.
- **Exposure Boundary:** With environment pass-through, the secret is inherited from the parent shell without command-line exposure. However, **container environment values are exposed to Docker daemon administrators via `docker inspect` and to container processes via `/proc/1/environ`**.

### 3.4 Host Output Directory Preparation & Confinement
- **Host Pre-Creation Requirement:** On Windows Docker Desktop (WSL 2 backend), host paths mounted into Linux containers inherit ownership based on existing host paths. If `scratch/pilot_run` does not exist prior to container execution, the Docker daemon automatically creates it inside the VM owned by `root:root`. When the container executes under non-root `--user 1000:1000`, writing to `/app/output` will fail with `PermissionError`. Therefore, `scratch/pilot_run` **must be created on the host shell before starting the container**.
- **Filesystem Confinement:** The container root filesystem is `--read-only`. Only `/app/output` (mapped to `scratch/pilot_run`) and `/tmp` (16 MB in-memory tmpfs) are writable. All source code mounts are strictly read-only (`:ro`).

### 3.5 Standalone Ephemeral Runner Script Specification
To eliminate multi-line shell escaping bugs across Windows and Linux, the runner logic is encapsulated in a dedicated script (`scratch/pilot_runner.py`):

```python
"""AutoHeal AI — Phase 6.3A.4 Standalone Ephemeral Pilot Probe Runner."""
from dataclasses import replace
import json
import os
from pathlib import Path
import sys

from recovery_controller.audit import RecoveryAuditLogger
from recovery_controller.health_probe import DEFAULT_ENDPOINT_CONFIGS, LivenessProber

def main() -> int:
    print("=== AUTOHEAL AI PROBE-ONLY PILOT STARTING ===")

    # 1. In-Memory Secret Acquisition (from mounted secret file if present)
    secret_file = Path("/run/secrets/pg_password")
    if secret_file.exists():
        os.environ["POSTGRES_PASSWORD"] = secret_file.read_text(encoding="utf-8").strip()

    # 2. Configure active probes with explicit 3.0s timeout and 2 retries (enforcing 35s worst-case bound)
    configs = {
        name: replace(cfg, timeout_seconds=3.0, max_retries=2)
        for name, cfg in DEFAULT_ENDPOINT_CONFIGS.items()
    }
    prober = LivenessProber(endpoint_configs=configs)
    results = {svc: prober.execute_probe(svc) for svc in prober.configs}

    # 3. Append tamper-evident audit record via RecoveryAuditLogger (Schema v2)
    output_dir = Path("/app/output")
    output_dir.mkdir(parents=True, exist_ok=True)
    ledger = RecoveryAuditLogger(log_dir=output_dir, log_filename="pilot_audit.jsonl")
    entry = ledger.log_event(
        event_type="PROBE_ONLY_PILOT_EVALUATION",
        incident_id="pilot-6.3a.4-001",
        lifecycle_state="VERIFICATION_PROBE",
        details={k: v.to_dict() for k, v in results.items()},
        performed_by="RECOVERY_CONTROLLER_PROBE_PILOT",
    )

    # 4. Emit sanitized results to stdout
    print(json.dumps({k: v.to_dict() for k, v in results.items()}, indent=2))
    print(f"=== AUDIT RECORDED: SHA256={entry['current_record_hash']} ===")

    # 5. Fail closed if any service is not verified healthy
    all_healthy = all(v.is_healthy for v in results.values())
    print(f"=== PILOT STATUS: {'ALL HEALTHY' if all_healthy else 'PROBE FAILURE'} ===")
    return 0 if all_healthy else 1

if __name__ == "__main__":
    sys.exit(main())
```

#### 3.5.1 PostgreSQL Query Timeout Architecture & Known Diagnostic Limitations
- **Server-Side Statement Timeout Enforcement:** The ephemeral runner container is launched with `-e PGOPTIONS="-c statement_timeout=3000"`. Because `psycopg2` dynamically links against PostgreSQL `libpq`, `libpq` automatically injects this configuration into the database connection startup packet. This successfully forces the PostgreSQL server backend to cancel any query exceeding 3.0 seconds (`3000ms`), preventing indefinite backend query stalls and bounding database resource consumption.
- **Client-Side Network Blackhole Boundary:** Server-side `statement_timeout` cannot protect against client-side socket hangs caused by network blackholes, asymmetric routing drops, or stateful firewall packet drops where no TCP RST or FIN packet is received. In such scenarios, the client Python process blocks indefinitely on low-level socket `recv()`. The outer 45.0s runner supervisor deadline (`timeout --kill-after=5s 45s docker start -a "${RUNNER_CID}"`) is the sole defensive mechanism that bounds this failure mode.
- **Source-Level Diagnostic Conflation in `health_probe.py`:**  
  In the current repository source code of `recovery_controller/health_probe.py:480-492`, exception handling inspects `err_str.lower()` for the substring `"timeout"`. When `statement_timeout` expires on PostgreSQL, `psycopg2` raises `QueryCanceledError` with SQLSTATE `57014` and message `"canceling statement due to statement timeout"`. Because this message contains `"timeout"`, `health_probe.py` line 491 executes and reports:
  ```json
  "error": "Client database connection timed out"
  ```
  **Known Source Limitation:** The current source code conflates a server query cancellation (`statement_timeout`) with a connection-establishment failure.
- **Configuration-Level Mitigation vs. Source Refactoring:**  
  The proposed `PGOPTIONS` environment variable provides effective runtime protection against backend database hangs, but does **not** alter or correct the Python diagnostic metadata string emitted by `health_probe.py`. Resolving this diagnostic conflation requires a source-level code modification to inspect `getattr(exc, "pgcode", None) == "57014"` and distinguish `"timeout_phase": "connection"` from `"timeout_phase": "query_execution"`.
- **Mandatory Approver Risk-Acceptance Gate (Blocker B6):**  
  In accordance with absolute safety boundaries, `recovery_controller/health_probe.py` is **NOT** modified during this documentation task. Because the proposed pilot is strictly read-only and probe-only (`SELECT 1;`), this diagnostic conflation affects only diagnostic telemetry categorization, not database integrity or infrastructure safety. Responsible SRE and Security approvers must explicitly provide written acceptance of this known diagnostic limitation in Section 9, or mandate a separately authorized source-refactoring task prior to pilot authorization.

### 3.6 Platform-Specific Execution Sequences (Specifications Only)
**NOTE: These commands are proposed specifications and are NOT executed during this task.**

#### 3.6.1 Windows PowerShell Native Execution (NON-CANONICAL / FORMALLY DEPRECATED)
> [!WARNING]
> **HARNESS DISPARITY & DEPRECATION NOTICE:**  
> Native Windows PowerShell execution does **not** recognize or respect POSIX `flock(2)` file locks on shared host paths. If executed concurrently with a WSL 2 / Bash supervisor, native PowerShell execution bypasses mutual exclusion entirely. Furthermore, native PowerShell lacks the signal trap semantics and atomic directory handling required by the supervisor ownership contract.  
> Therefore, **Native Windows PowerShell is formally DEPRECATED, NON-CANONICAL, and STRICTLY UNAUTHORIZED for pilot execution**.  
> The native PowerShell execution path remains prohibited unless and until an equivalent cross-process mutual-exclusion locking mechanism (e.g. cross-platform named mutex or lockfile) and equivalent ownership reconciliation state machine are fully implemented, verified, and formally approved by Principal SRE and Security authorities. Operators must execute the pilot exclusively via POSIX Bash under WSL 2 / Linux (Section 3.6.2). The specification below is retained for reference and comparative analysis only.

```powershell
# Step 1: Pre-Execution Host Verification
docker ps --filter "network=autoheal-network" --format "table {{.Names}}`t{{.Status}}`t{{.Ports}}"

# Step 2: Verify Emergency Interlock Fails Closed
& python -c "from recovery_controller.emergency import EmergencyInterlock; assert not EmergencyInterlock.is_recovery_enabled(), 'Interlock must fail closed'"

# Step 3: Host Directory & Secret File Preparation
New-Item -ItemType Directory -Force -Path "scratch/pilot_run" | Out-Null
New-Item -ItemType Directory -Force -Path "scratch/secrets" | Out-Null

# Step 4: Prohibited Native Execution Notice
Write-Error "Native PowerShell pilot execution is formally deprecated and unauthorized. Execute canonical Section 3.6.2 under WSL 2."
```

#### 3.6.2 POSIX / Bash Execution (WSL 2 / Linux) — SOLE CANONICAL EXECUTION HARNESS
The following Bash supervisor specification is the **exclusive authorized execution harness** for the Phase 6.3A.4 pilot. It implements strict host-level mutual exclusion, a fail-closed pre-execution sweep, atomic per-run directory creation, UUIDv4 container labeling, an eight-state ownership validation and reconciliation machine, and signal-safe cleanup with reconciled multi-path escalation timing.

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                              SUPERVISOR EIGHT-STATE RECONCILIATION & SAFETY MATRIX                                      │
├────┬─────────────────────┬────────────────────────────────────┬─────────────┬──────────────┬───────────────────────────┤
│ ID │ State Identifier    │ Command Status & Output Checks     │ Destructive │ Metadata     │ Required Final Exit       │
│    │                     │                                    │ Prohibited? │ Retained?    │ Status                    │
├────┼─────────────────────┼────────────────────────────────────┼─────────────┼──────────────┼───────────────────────────┤
│ S1 │ CONFIRMED_ABSENT    │ Query exit=0, candidate_count=0    │ N/A (None)  │ No (Unlinked │ Exit 0 (if prior run ok)  │
│    │                     │ OR inspect exit=1 ("No such ...")  │             │ if exit=0)   │ or exit_code              │
├────┼─────────────────────┼────────────────────────────────────┼─────────────┼──────────────┼───────────────────────────┤
│ S2 │ MATCHED_SINGLE_OWNER│ Format 12-64hex, ownership label   │ NO (Kill/Rm │ No (Unlinked │ Exit 0 (if prober ok)     │
│    │                     │ and run-ID label both match UUID   │ authorized) │ if clean)    │ or exit_code              │
├────┼─────────────────────┼────────────────────────────────────┼─────────────┼──────────────┼───────────────────────────┤
│ S3 │ AMBIGUOUS_MULTIPLE  │ Query exit=0, candidate_count > 1  │ YES (STRICT)│ YES (RUN_DIR │ NON-ZERO (exit 1)         │
│    │                     │ (multiple matching containers)     │             │ preserved)   │ Fail closed               │
├────┼─────────────────────┼────────────────────────────────────┼─────────────┼──────────────┼───────────────────────────┤
│ S4 │ MALFORMED_RESPONSE  │ CID string fails ^[0-9a-f]{12,64}$ │ YES (STRICT)│ YES (RUN_DIR │ NON-ZERO (exit 1)         │
│    │                     │ or CLI returns unexpected output   │             │ preserved)   │ Fail closed               │
├────┼─────────────────────┼────────────────────────────────────┼─────────────┼──────────────┼───────────────────────────┤
│ S5 │ DAEMON_UNAVAILABLE  │ Query/inspect exit != 0 and != 124 │ YES (STRICT)│ YES (RUN_DIR │ NON-ZERO (exit 1)         │
│    │                     │ (Docker Engine socket error/down)  │             │ preserved)   │ Fail closed               │
├────┼─────────────────────┼────────────────────────────────────┼─────────────┼──────────────┼───────────────────────────┤
│ S6 │ QUERY_TIMEOUT       │ Query/inspect exit = 124           │ YES (STRICT)│ YES (RUN_DIR │ NON-ZERO (exit 124 / 1)   │
│    │                     │ (CLI command exceeded 3s+1s bound) │             │ preserved)   │ Fail closed               │
├────┼─────────────────────┼────────────────────────────────────┼─────────────┼──────────────┼───────────────────────────┤
│ S7 │ LABEL_MISMATCH      │ Inspect exit=0, but ownership !=   │ YES (STRICT)│ YES (RUN_DIR │ NON-ZERO (exit 1)         │
│    │                     │ ephemeral-probe-runner OR run-ID!= │             │ preserved)   │ Fail closed               │
├────┼─────────────────────┼────────────────────────────────────┼─────────────┼──────────────┼───────────────────────────┤
│ S8 │ UNVERIFIED_REMOVAL  │ Post-removal inspect exit != 1 or  │ Stopped     │ YES (RUN_DIR │ NON-ZERO (exit 1)         │
│    │                     │ output lacks "No such container"   │             │ preserved)   │ Fail closed (SRE Alert)   │
└────┴─────────────────────┴────────────────────────────────────┴─────────────┴──────────────┴───────────────────────────┘
```

```bash
#!/usr/bin/env bash
# AutoHeal AI — Production-Grade Ephemeral Pilot Supervisor Specification (R.15 Synchronized)
# NOTE: Specification only — zero execution permitted prior to formal human sign-off.
set -euo pipefail

# 1. Outer whole-supervisor timeout enforcement (75s trigger + 25s escalation = 100s process ceiling)
if [[ "${AUTOHEAL_SUPERVISOR_WRAPPED:-0}" != "1" ]]; then
  export AUTOHEAL_SUPERVISOR_WRAPPED=1
  exec timeout --kill-after=25s 75s "$0" "$@"
fi

# 2. Host-level mutual exclusion
mkdir -p scratch
exec 200>"scratch/.pilot_lock"
if ! flock -n 200; then
  echo "FATAL: Another pilot instance is currently executing or holding scratch/.pilot_lock" >&2
  exit 1
fi

# 3. Bounded Pre-Execution Stale-Runner Sweep (Fails closed on daemon error, timeout, or non-empty output)
SWEEP_EXIT=0
SWEEP_OUT=$(timeout --kill-after=1s 3s docker ps -a -q --filter "label=ai.autoheal.ownership=ephemeral-probe-runner" 2>"scratch/sweep_err.log") || SWEEP_EXIT=$?
if [[ ${SWEEP_EXIT} -ne 0 ]]; then
  echo "FATAL: Docker Engine unavailable or timed out during pre-execution sweep (SWEEP_FAILED, Exit: ${SWEEP_EXIT}). Retaining scratch/sweep_err.log." >&2
  exit 1
fi
if [[ -n "${SWEEP_OUT}" ]]; then
  echo "FATAL: Found un-reconciled runner containers from previous runs: ${SWEEP_OUT}" >&2
  echo "SRE ALERT: Manual inspection and cleanup required before launching a new pilot." >&2
  exit 1
fi

# 4. Unique invocation identity and atomic state tracking
RUN_UUID=$(python3 -c "import uuid; print(uuid.uuid4().hex)" 2>/dev/null || python -c "import uuid; print(uuid.uuid4().hex)")
if [[ ! "${RUN_UUID}" =~ ^[0-9a-f]{32}$ ]]; then
  echo "FATAL: Generated invalid run UUID format: '${RUN_UUID}'" >&2
  exit 1
fi

RUN_DIR="${PWD}/scratch/run_${RUN_UUID}"
if ! mkdir "${RUN_DIR}" 2>/dev/null; then
  echo "FATAL: Run directory ${RUN_DIR} already exists or could not be created exclusively." >&2
  exit 1
fi

# Retain run UUID immediately so ownership metadata is preserved in all failure modes
echo "${RUN_UUID}" > "${RUN_DIR}/run_uuid.txt"

CID_FILE="${RUN_DIR}/runner.cid"
CONTAINER_NAME="autoheal-probe-${RUN_UUID}"
RUNNER_CID=""
CLEANUP_ALREADY_DONE=0

cleanup() {
  local exit_code="${1:-1}"
  # Signal Safety: Ignore external signals during cleanup so trap cannot be aborted midway
  trap '' INT TERM
  trap - EXIT

  if [[ ${CLEANUP_ALREADY_DONE} -eq 1 ]]; then
    exit "${exit_code}"
  fi

  echo "=== INITIATING SUPERVISOR CLEANUP (Exit Code: ${exit_code}) ===" >&2

  # Recover CID from file if not populated in variable
  if [[ -z "${RUNNER_CID}" && -f "${CID_FILE}" ]]; then
    local file_cid
    file_cid=$(cat "${CID_FILE}" 2>/dev/null || true)
    if [[ "${file_cid}" =~ ^[0-9a-f]{12,64}$ ]]; then
      RUNNER_CID="${file_cid}"
    fi
  fi

  # Reconcile unpopulated CID via Strict Eight-State Machine
  if [[ -z "${RUNNER_CID}" ]]; then
    local ps_out q_exit=0
    ps_out=$(timeout --kill-after=1s 3s docker ps -a -q --filter "label=ai.autoheal.run-id=${RUN_UUID}" 2>"${RUN_DIR}/docker_ps_err.log") || q_exit=$?

    if [[ ${q_exit} -eq 124 ]]; then
      # State S6: QUERY_TIMEOUT
      echo "CRITICAL: Reconciliation query timed out (QUERY_TIMEOUT). Retaining ${RUN_DIR} with ownership metadata." >&2
      CLEANUP_ALREADY_DONE=1
      exit 124
    elif [[ ${q_exit} -ne 0 ]]; then
      # State S5: DAEMON_UNAVAILABLE
      echo "CRITICAL: Docker Engine unavailable (DAEMON_UNAVAILABLE, Exit: ${q_exit}). Retaining ${RUN_DIR} with ownership metadata." >&2
      CLEANUP_ALREADY_DONE=1
      exit 1
    fi

    local candidate_count
    candidate_count=$(echo "${ps_out}" | grep -c . || true)
    if [[ ${candidate_count} -eq 0 ]]; then
      # State S1: CONFIRMED_ABSENT
      echo "RECONCILIATION: Confirmed no container exists for run ${RUN_UUID} (CONFIRMED_ABSENT)." >&2
      if [[ ${exit_code} -eq 0 ]]; then
        rm -rf "${RUN_DIR}"
      else
        echo "NOTICE: Retaining ${RUN_DIR} due to non-zero exit code (${exit_code}) for forensic analysis." >&2
      fi
      CLEANUP_ALREADY_DONE=1
      exit "${exit_code}"
    elif [[ ${candidate_count} -gt 1 ]]; then
      # State S3: AMBIGUOUS_MULTIPLE (Destructive action strictly forbidden)
      echo "CRITICAL: Ambiguous multiple containers returned for run ${RUN_UUID} (AMBIGUOUS_MULTIPLE). Zero destructive action taken. Retaining ${RUN_DIR}." >&2
      CLEANUP_ALREADY_DONE=1
      exit 1
    else
      local cand
      cand=$(echo "${ps_out}" | tr -d '[:space:]')
      # State S4: MALFORMED_RESPONSE
      if [[ ! "${cand}" =~ ^[0-9a-f]{12,64}$ ]]; then
        echo "CRITICAL: Malformed CID returned: '${cand}' (MALFORMED_RESPONSE). Zero destructive action taken. Retaining ${RUN_DIR}." >&2
        CLEANUP_ALREADY_DONE=1
        exit 1
      fi
      RUNNER_CID="${cand}"
    fi
  fi

  # Ownership and Label Verification (Mandatory before ANY destructive action)
  if [[ -n "${RUNNER_CID}" ]]; then
    # Strict candidate ID validation
    if [[ ! "${RUNNER_CID}" =~ ^[0-9a-f]{12,64}$ ]]; then
      # State S4: MALFORMED_RESPONSE
      echo "CRITICAL: Runner CID format invalid: '${RUNNER_CID}' (MALFORMED_RESPONSE). Zero destructive action taken. Retaining ${RUN_DIR}." >&2
      CLEANUP_ALREADY_DONE=1
      exit 1
    fi

    # Independent verification of BOTH ownership and run-ID labels with separate exit status capture
    local owner_val="" owner_exit=0
    owner_val=$(timeout --kill-after=1s 3s docker inspect --format '{{index .Config.Labels "ai.autoheal.ownership"}}' "${RUNNER_CID}" 2>"${RUN_DIR}/inspect_owner_err.log") || owner_exit=$?

    if [[ ${owner_exit} -eq 124 ]]; then
      # State S6: QUERY_TIMEOUT
      echo "CRITICAL: Ownership inspect timed out (QUERY_TIMEOUT). Zero destructive action taken. Retaining ${RUN_DIR}." >&2
      CLEANUP_ALREADY_DONE=1
      exit 124
    elif [[ ${owner_exit} -ne 0 ]]; then
      local err_content
      err_content=$(cat "${RUN_DIR}/inspect_owner_err.log" 2>/dev/null || true)
      if [[ ${owner_exit} -eq 1 && ( "${err_content}" == *"No such container"* || "${err_content}" == *"Error: No such object"* ) ]]; then
        # State S1: CONFIRMED_ABSENT
        echo "RECONCILIATION: Container ${RUNNER_CID} confirmed absent during inspection (CONFIRMED_ABSENT)." >&2
        if [[ ${exit_code} -eq 0 ]]; then rm -rf "${RUN_DIR}"; fi
        CLEANUP_ALREADY_DONE=1
        exit "${exit_code}"
      fi
      # State S5: DAEMON_UNAVAILABLE
      echo "CRITICAL: Docker Engine unavailable during ownership inspection (DAEMON_UNAVAILABLE, Exit: ${owner_exit}). Zero destructive action taken. Retaining ${RUN_DIR}." >&2
      CLEANUP_ALREADY_DONE=1
      exit 1
    fi

    local run_val="" run_exit=0
    run_val=$(timeout --kill-after=1s 3s docker inspect --format '{{index .Config.Labels "ai.autoheal.run-id"}}' "${RUNNER_CID}" 2>"${RUN_DIR}/inspect_run_err.log") || run_exit=$?

    if [[ ${run_exit} -eq 124 ]]; then
      # State S6: QUERY_TIMEOUT
      echo "CRITICAL: Run-ID inspect timed out (QUERY_TIMEOUT). Zero destructive action taken. Retaining ${RUN_DIR}." >&2
      CLEANUP_ALREADY_DONE=1
      exit 124
    elif [[ ${run_exit} -ne 0 ]]; then
      # State S5: DAEMON_UNAVAILABLE
      echo "CRITICAL: Docker Engine unavailable during run-ID inspection (DAEMON_UNAVAILABLE, Exit: ${run_exit}). Zero destructive action taken. Retaining ${RUN_DIR}." >&2
      CLEANUP_ALREADY_DONE=1
      exit 1
    fi

    if [[ "${owner_val}" != "ephemeral-probe-runner" || "${run_val}" != "${RUN_UUID}" ]]; then
      # State S7: LABEL_MISMATCH
      echo "CRITICAL: Container ${RUNNER_CID} label mismatch (ownership='${owner_val}', run-id='${run_val}' vs expected 'ephemeral-probe-runner' / '${RUN_UUID}') (LABEL_MISMATCH)." >&2
      echo "CRITICAL: Destructive action strictly forbidden against unverified container. Retaining ${RUN_DIR}." >&2
      CLEANUP_ALREADY_DONE=1
      exit 1
    fi

    # State S2: MATCHED_SINGLE_OWNER (Destructive termination and removal authorized exclusively for verified owner)
    echo "RECONCILIATION: Ownership verified for container ${RUNNER_CID} (MATCHED_SINGLE_OWNER)." >&2
    timeout --kill-after=1s 3s docker kill "${RUNNER_CID}" >/dev/null 2>&1 || true
    timeout --kill-after=1s 3s docker rm -f "${RUNNER_CID}" >/dev/null 2>&1 || true

    # Final absence verification capturing BOTH exit code and daemon response text separately
    local insp_confirm_exit=0 insp_confirm=""
    insp_confirm=$(timeout --kill-after=1s 3s docker inspect "${RUNNER_CID}" 2>&1) || insp_confirm_exit=$?

    if [[ ${insp_confirm_exit} -eq 1 && ( "${insp_confirm}" == *"No such container"* || "${insp_confirm}" == *"Error: No such object"* ) ]]; then
      echo "REMOVAL VERIFIED: Container ${RUNNER_CID} confirmed absent (Exit: 1, Object Not Found)." >&2
      # Unlink directory ONLY if the pilot run completed cleanly without prior errors
      if [[ ${exit_code} -eq 0 ]]; then
        rm -rf "${RUN_DIR}"
      else
        echo "NOTICE: Retaining ${RUN_DIR} due to non-zero exit code (${exit_code}) for forensic analysis." >&2
      fi
    else
      # State S8: UNVERIFIED_REMOVAL (Must FAIL CLOSED with non-zero exit)
      echo "CRITICAL: Removal of container ${RUNNER_CID} could not be confirmed (UNVERIFIED_REMOVAL)." >&2
      echo "CRITICAL: Inspect Exit: ${insp_confirm_exit}, Response: ${insp_confirm}" >&2
      echo "SRE ALERT: Retaining ${RUN_DIR} for manual administrator follow-up." >&2
      exit_code=1
    fi
  fi

  CLEANUP_ALREADY_DONE=1
  exit "${exit_code}"
}

trap 'cleanup 130' INT
trap 'cleanup 143' TERM
trap 'cleanup $?' EXIT

# 5. Create container with bounded timeout, unique name, and immutable labels
timeout --kill-after=2s 10s docker create \
  --name "${CONTAINER_NAME}" \
  --cidfile "${CID_FILE}" \
  --label "ai.autoheal.ownership=ephemeral-probe-runner" \
  --label "ai.autoheal.run-id=${RUN_UUID}" \
  --network autoheal-network \
  --security-opt no-new-privileges:true \
  --cap-drop ALL \
  --user 1000:1000 \
  --read-only \
  --tmpfs /tmp:rw,noexec,nosuid,size=16m \
  -v "${PWD}/recovery_controller:/app/recovery_controller:ro" \
  -v "${PWD}/scratch/pilot_runner.py:/app/pilot_runner.py:ro" \
  -v "${PWD}/scratch/secrets/pg_password.txt:/run/secrets/pg_password:ro" \
  -v "${PWD}/scratch/pilot_run:/app/output:rw" \
  -e PYTHONPATH="/app" \
  -e PYTHONDONTWRITEBYTECODE="1" \
  -e PGOPTIONS="-c statement_timeout=3000" \
  -e POSTGRES_USER="autoheal_user" \
  -e POSTGRES_DB="autoheal" \
  -e AUTOHEAL_DRY_RUN="true" \
  -e AUTOHEAL_SHADOW_MODE="true" \
  autoheal-probe-runner:latest \
  python /app/pilot_runner.py

RUNNER_CID=$(cat "${CID_FILE}" 2>/dev/null || true)
if [[ ! "${RUNNER_CID}" =~ ^[0-9a-f]{64}$ ]]; then
  echo "FATAL: Container creation failed to produce a valid 64-hex CID" >&2
  exit 1
fi

# 6. Execute attached under 45s runner deadline
set +e
timeout --kill-after=5s 45s docker start -a "${RUNNER_CID}"
RUNNER_EXIT=$?
set -e

# 7. Post-run verified cleanup (Delegates to cleanup trap to guarantee unified logic)
cleanup "${RUNNER_EXIT}"
```

### 3.7 Cleanup and Verification Considerations
- **Supervised Termination and Verification:** The supervisor actively terminates, removes, and independently verifies container absence via `docker inspect` before unlinking per-run directories or reporting execution success.
- **Unresponsive Daemon Boundary:** If Docker Engine becomes unresponsive, times out, or fails to confirm removal via an explicit non-zero inspect response (`"No such container"`), container cleanup is **NOT** considered guaranteed. The run is formally classified as `UNVERIFIED_REMOVAL`, resulting in a non-zero exit code, preservation of all ownership metadata in `${RUN_DIR}`, and mandatory manual SRE intervention.
- **Rejection of Naive `--rm`:** Reliance on Docker's native `--rm` flag alone is rejected because it provides zero independent verification of container absence, cannot handle wedged daemons, and destroys container IDs before verification can occur.
- **In-Memory Scratch Space:** Temporary scratch files inside `/tmp` reside entirely in memory (`tmpfs`).
- **Zero Residual State:** No dangling container volumes or residual Docker state remain upon verified cleanup.
- **Audit Persistence:** The output audit record `scratch/pilot_run/pilot_audit.jsonl` is preserved on the host as post-run evidence.
- **Infrastructure Invariance:** Existing application containers are neither restarted nor modified.

---

## 4. Safety Invariants and Abort Conditions

### 4.1 Strict Safety Invariants
During any phase of the pilot execution, the following invariants are absolute:

1. **`dry_run == True` Invariant:** The recovery controller is never configured with live execution capabilities.
2. **`shadow_mode == True` Invariant:** The controller operates strictly as a passive observer.
3. **`infrastructure_mutated == False` Invariant (Target Infrastructure Invariance):** Zero side effects, state mutations, configuration changes, or lifecycle modifications are produced against the existing target application fleet (the 9 target containers on `autoheal-network`, their compose files, volumes, and PostgreSQL database). The narrowly authorized ephemeral runner lifecycle (create, attach, terminate, remove) is strictly confined to the observation harness and does not mutate target infrastructure. Any modification to existing target containers or unexpected residual container state violates this invariant and triggers an immediate fatal abort.
4. **Structural Actuator Prohibition:** `DryRunActionExecutor` raises `ShadowModeActuatorViolationError` unconditionally if any action execution is attempted. Zero live actuators exist in the codebase.
5. **Read-Only Database Query Invariant:** Only `SELECT 1;` may be transmitted over the PostgreSQL connection. DDL, DML, transaction locks, and temporary tables are strictly prohibited.
6. **Secret Scrubbing Invariant:** Passwords, tokens, API keys, and authorization headers must never appear in plaintext in stdout, stderr, logs, or audit ledger entries.
7. **Single-Instance Invariant:** Exactly one prober instance may run at any time.

### 4.2 Explicit Abort Conditions
The runner process and supervising operator must immediately terminate the run if any of the following abort triggers occur:

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                 PILOT ABORT CONDITIONS & ACTIONS                                       │
├────┬────────────────────────────────────────────────┬──────────────┬───────────────────────────────────┤
│ ID │ Abort Condition Trigger                        │ Severity     │ Immediate Mandatory Action        │
├────┼────────────────────────────────────────────────┼──────────────┼───────────────────────────────────┤
│ A1 │ Network Co-Location Failure                    │ CRITICAL     │ Terminate runner container; do not│
│    │ Runner cannot join 'autoheal-network' or       │              │ alter network or container configs│
│    │ requires modifying existing services.          │              │                                   │
├────┼────────────────────────────────────────────────┼──────────────┼───────────────────────────────────┤
│ A2 │ Live Actuator / Dispatch Reachability          │ FATAL        │ Terminate immediately; investigate│
│    │ Any code path references live actuators or     │              │ unexpected module importation.    │
│    │ attempts to dispatch remediation actions.      │              │                                   │
├────┼────────────────────────────────────────────────┼──────────────┼───────────────────────────────────┤
│ A3 │ Safeguard Invalidation                         │ FATAL        │ Abort immediately. Log safety     │
│    │ dry_run=True or shadow_mode=True cannot be     │              │ invariant breach.                 │
│    │ verified from runner environment.              │              │                                   │
├────┼────────────────────────────────────────────────┼──────────────┼───────────────────────────────────┤
│ A4 │ Unexpected HTTP Redirects or 5xx Server Errors │ HIGH         │ Mark endpoint UNHEALTHY; terminate│
│    │ HTTP response status is 301, 302, 500, 502,    │              │ run; do not retry indefinitely.   │
│    │ 503, or 504.                                   │              │                                   │
├────┼────────────────────────────────────────────────┼──────────────┼───────────────────────────────────┤
│ A5 │ Internal DNS Failure / Timeout                 │ HIGH         │ Mark endpoint TIMEOUT/UNHEALTHY;  │
│    │ getaddrinfo failed for any service hostname    │              │ fail closed; exit with code 1.    │
│    │ or timeout exceeds 3.0s budget.                │              │                                   │
├────┼────────────────────────────────────────────────┼──────────────┼───────────────────────────────────┤
│ A6 │ PostgreSQL Query Readiness Failure             │ HIGH         │ Mark postgres UNHEALTHY/SERVER_   │
│    │ Server returns auth error, connection drop,    │              │ AVAILABLE; fail closed; do not    │
│    │ or query other than 'SELECT 1' attempted.      │              │ convert to healthy.               │
├────┼────────────────────────────────────────────────┼──────────────┼───────────────────────────────────┤
│ A7 │ Credential Exposure in Output or Ledger        │ CRITICAL     │ Terminate immediately; redact disk│
│    │ Any secret (e.g. POSTGRES_PASSWORD) matches    │              │ output; log security violation.   │
│    │ plaintext regex in logs or audit ledger.       │              │                                   │
├────┼────────────────────────────────────────────────┼──────────────┼───────────────────────────────────┤
│ A8 │ Audit Ledger Serialization or Hash Failure     │ HIGH         │ Terminate immediately; invalidate │
│    │ File locking failure, JSON schema mismatch, or │              │ run evidence; fail closed.        │
│    │ SHA-256 chain verification error.              │              │                                   │
├────┼────────────────────────────────────────────────┼──────────────┼───────────────────────────────────┤
│ A9 │ Material Environmental Divergence              │ HIGH         │ Abort before probing. Re-run      │
│    │ Any target container is absent, restarting, or │              │ Phase 6.3A.3 preflight.           │
│    │ non-healthy prior to pilot launch.             │              │                                   │
└────┴────────────────────────────────────────────────┴──────────────┴───────────────────────────────────┘
```

> [!CAUTION]
> **RULE ON INCONCLUSIVE CHECKS:** Unsuccessful, incomplete, or inconclusive checks must **always** be recorded as failures (`UNHEALTHY` or `UNKNOWN`). They must **never** be coerced, defaulted, or converted into healthy states.

---

## 5. Expected Outputs and Acceptance Criteria

### 5.1 Expected Probe Evaluation Structure

> [!IMPORTANT]
> **ILLUSTRATIVE FORMAT SPECIFICATION ONLY — NOT OBSERVED RESULTS:**  
> The health evaluation JSON payload below is an illustrative schema format specification. All service status strings, latency numbers (e.g. 14.2ms, 8.5ms), and response payloads represent expected schema definitions for downstream parsing—**not** observed or measured pilot results. No live pilot has been executed.

```json
{
  "web-service": {
    "is_healthy": true,
    "status": "HEALTHY",
    "latency_ms": 14.2,
    "consecutive_successes": 2,
    "details": {
      "endpoint": "http://web-service:8080/actuator/health",
      "status_code": 200,
      "payload": {
        "status": "UP",
        "groups": ["liveness", "readiness"]
      }
    }
  },
  "ai-service": {
    "is_healthy": true,
    "status": "HEALTHY",
    "latency_ms": 8.5,
    "consecutive_successes": 2,
    "details": {
      "endpoint": "http://ai-service:8000/health",
      "status_code": 200,
      "payload": {
        "status": "healthy",
        "service": "ai-service"
      }
    }
  },
  "api-gateway": {
    "is_healthy": true,
    "status": "HEALTHY",
    "latency_ms": 6.1,
    "consecutive_successes": 2,
    "details": {
      "endpoint": "http://api-gateway:3000/health",
      "status_code": 200,
      "payload": {
        "status": "healthy",
        "service": "api-gateway"
      }
    }
  },
  "prometheus": {
    "is_healthy": true,
    "status": "HEALTHY",
    "latency_ms": 5.4,
    "consecutive_successes": 2,
    "details": {
      "endpoint": "http://prometheus:9090/-/healthy",
      "status_code": 200,
      "payload_preview": "Prometheus Server is Healthy."
    }
  },
  "postgres": {
    "is_healthy": true,
    "status": "HEALTHY",
    "latency_ms": 11.8,
    "consecutive_successes": 2,
    "details": {
      "protocol": "postgresql",
      "method": "client_query",
      "status": "query_ready",
      "readiness_state": "QUERY_READY",
      "query_verified": true,
      "target": "postgres:5432"
    }
  }
}
```

### 5.2 Expected Audit Ledger Entry

> [!IMPORTANT]
> **ILLUSTRATIVE LEDGER SCHEMA ONLY:**  
> The sample ledger entry below illustrates the expected Schema Version 2 format. The `current_record_hash` value is specified as an explicit placeholder (`<computed-at-runtime>`) because cryptographic chain hashes can only be computed at runtime by `RecoveryAuditLogger`. The field `"infrastructure_mutated": false` explicitly certifies that the 9 target application containers and database remain unaltered. No synthetic hash chain validity is claimed from this example.

```json
{
  "schema_version": 2,
  "audit_id": "<computed-at-runtime>",
  "timestamp_utc": "<computed-at-runtime>",
  "event_type": "PROBE_ONLY_PILOT_EVALUATION",
  "incident_id": "pilot-6.3a.4-001",
  "lifecycle_state": "VERIFICATION_PROBE",
  "performed_by": "RECOVERY_CONTROLLER_PROBE_PILOT",
  "details": {
    "pilot_mode": "PROBE_ONLY",
    "dry_run": true,
    "shadow_mode": true,
    "infrastructure_mutated": false,
    "services_evaluated": ["web-service", "ai-service", "api-gateway", "prometheus", "postgres"],
    "all_healthy": true
  },
  "previous_record_hash": "0000000000000000000000000000000000000000000000000000000000000000",
  "current_record_hash": "<computed-at-runtime>"
}
```

### 5.3 Formal Acceptance Criteria & 6-Gate Success Framework

> [!IMPORTANT]
> **UNVERIFIED GOVERNANCE GATES:**  
> All six acceptance gates (G-1 through G-6) and seven acceptance criteria (AC-1 through AC-7) **remain strictly UNVERIFIED**. They establish the objective evaluation framework for future authorized execution and can only be evaluated after an approved pilot has actually executed and its physical evidence has been independently audited. Zero synthetic claims of passed gates or valid cryptographic chains are made based on specification examples.

Overall pilot success requires the unconditional passing of all six discrete gates. Runner exit code `0` alone demonstrates only that in-container probing and append completed without an unhandled Python exception; it does **not** prove cryptographic chain integrity or absence of host leakage.

```
┌─────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                6-GATE FINAL ACCEPTANCE CRITERIA                                 │
├──────┬────────────────────────────┬─────────────────────────────┬───────────────────────────────┤
│ Gate │ Verification Dimension     │ Verification Mechanism      │ Pass Criterion                │
├──────┼────────────────────────────┼─────────────────────────────┼───────────────────────────────┤
│ G-1  │ HTTP Probes Reachability   │ Container runner stdout     │ All 4 HTTP endpoints return   │
│      │                            │                             │ HTTP 200 with 2x consecutive  │
├──────┼────────────────────────────┼─────────────────────────────┼───────────────────────────────┤
│ G-2  │ PostgreSQL Tier 5 Readiness│ Container runner stdout     │ `readiness_state=QUERY_READY` │
│      │                            │                             │ and `query_verified=True`     │
├──────┼────────────────────────────┼─────────────────────────────┼───────────────────────────────┤
│ G-3  │ Audit Event Write          │ Container exit code & disk  │ Record appended; no exception │
│      │                            │                             │ raised during `fsync()`       │
├──────┼────────────────────────────┼─────────────────────────────┼───────────────────────────────┤
│ G-4  │ Hash Chain Integrity       │ Host-side Python execution: │ `verify_chain_integrity()`   │
│      │                            │ `RecoveryAuditLogger`       │ returns `(True, None)`        │
├──────┼────────────────────────────┼─────────────────────────────┼───────────────────────────────┤
│ G-5  │ Secret Redaction Scan      │ Host regex audit on logs:   │ Zero occurrences of sensitive │
│      │                            │ stdout, stderr, audit JSONL │ credentials or auth tokens    │
├──────┼────────────────────────────┼─────────────────────────────┼───────────────────────────────┤
│ G-6  │ Infrastructure Invariance  │ Docker host inspection:     │ Runner container destroyed;   │
│      │ & Lifecycle Termination    │ `docker ps -a`              │ 9 target containers unchanged │
└──────┴────────────────────────────┴─────────────────────────────┴───────────────────────────────┘
```

| Criteria ID | Acceptance Requirement | Evaluation Metric | Pass Threshold |
|:---|:---|:---|:---:|
| **AC-1** | HTTP Health Reachability (G-1) | Status code returned by `web-service`, `ai-service`, `api-gateway`, `prometheus` | `200 OK` for all 4 endpoints |
| **AC-2** | Consecutive Successes (G-1, G-2) | Bounded consecutive healthy evaluations | Exactly 2 per endpoint |
| **AC-3** | PostgreSQL Tier 5 Readiness (G-2) | `readiness_state` and `query_verified` attributes | `QUERY_READY` and `query_verified == true` |
| **AC-4** | Zero Credential Leakage (G-5) | Plaintext matching of known secrets in logs or audit ledger | 0 occurrences |
| **AC-5** | Audit Ledger Chain Validity (G-4) | Host execution of `verify_chain_integrity()` | Genesis and chain hashes valid (`True, None`) |
| **AC-6** | Non-Mutating Execution (G-6) | Target container IDs, state, and database record counts | 100% identical pre- and post-run |
| **AC-7** | Ephemeral Runner Termination (G-3, G-6) | Docker container inventory post-run | Runner container removed; process exit code `0` |

> [!CAUTION]
> **FAIL-CLOSED POLICY ON AUDIT FAILURES:** If audit write fails (e.g. permission or disk error), or if host-side verification (`verify_chain_integrity()`) fails, the pilot must be formally recorded as a **FAILED PILOT RESULT**, regardless of whether all 5 service health checks reported healthy. Runner exit code `0` is a necessary prerequisite, but host-side audit chain validity is an independent, non-negotiable acceptance gate.

---

## 6. Resource and Network Permissions Required for the Runner

To preserve least-privilege principles, the temporary runner container operates under strict permission boundaries:

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                               RUNNER SECURITY & PERMISSION BOUNDARIES                                  │
├──────────────────────────┬────────────────────────────────┬────────────────────────────────────────────┤
│ Security Dimension       │ Assigned Permission            │ Security Rationale                         │
├──────────────────────────┼────────────────────────────────┼────────────────────────────────────────────┤
│ Network Attachment       │ Bridge: 'autoheal-network' only│ Required to resolve container names via DNS│
│ Port Publishing          │ None (0 ports published)       │ Runner is purely a client; no ingress      │
│ Docker Socket Access     │ BLOCKED (/var/run/docker.sock) │ Strictly forbids container management APIs │
│ Host Root Filesystem     │ BLOCKED (Isolated namespace)   │ Runner cannot access host files            │
│ Container Root Filesystem│ Read-Only (read_only_rootfs)   │ Prevents in-container malware persistence  │
│ Linux Capabilities       │ Dropped ALL (cap-drop=ALL)     │ Prevents privilege escalation inside runner│
│ New Privileges           │ Disabled (no-new-privileges)   │ Blocks setuid binaries                     │
│ User Identity            │ Non-Root (UID 1000:1000)       │ Prevents execution as root                 │
│ In-Memory Scratch Space  │ tmpfs /tmp (16 MB, noexec)     │ Scratch space only; binary execution banned│
│ Source Code Mount        │ Read-Only Volume (:ro)         │ Guarantees source code cannot be mutated   │
│ Audit Ledger Mount       │ Isolated scratch directory     │ Appends ledger record; cannot write else   │
└──────────────────────────┴────────────────────────────────┴────────────────────────────────────────────┘
```

---

## 7. Evidence of Zero Recovery Proposals and Zero Mutations

### 7.1 Source Code Architecture Proof
Inspection of `recovery_controller/health_probe.py` demonstrates structural isolation from the recovery actuator subsystem:

1. **Absence of Action Actuation Modules:**
   ```python
   # Lines 1-32 of health_probe.py
   # Confirms imports: urllib.request, socket, struct, subprocess, psycopg/psycopg2
   # NO imports of ActionExecutor, DockerClient, KubernetesClient, or Subprocess Actuators
   ```
2. **Read-Only Database Method (`_probe_database`):**
   ```python
   # Lines 456-460 of health_probe.py
   with conn.cursor() as cur:
       cur.execute("SELECT 1;")
       row = cur.fetchone()
   # Static analysis confirms: Only 'SELECT 1;' is constructed or executed.
   # Zero INSERT, UPDATE, DELETE, ALTER, DROP, or TRUNCATE statements exist.
   ```
3. **Absence of Proposal Dispatch Path:**
   `LivenessProber` implements a single public evaluation method:
   - `execute_probe(service_name: str) -> HealthProbeEvaluationResult`
   It does not return or instantiate a `RecoveryProposal`, and does not invoke `ActionExecutor.execute_live_action()`. Iterating across endpoints is performed via caller comprehension over `prober.configs`.

4. **Hardened Executor Trap:**
   Even if an errant caller attempted to invoke live actuation, [`recovery_controller/executor.py`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/recovery_controller/executor.py) enforces:
   ```python
   def execute_live_action(self, action: RecoveryAction) -> LiveActionResult:
       raise ShadowModeActuatorViolationError(
           "Live actuator execution is strictly prohibited while operating under shadow-mode."
       )
   ```

---

## 8. Rollback and Cleanup Plan

Because the proposed pilot performs **zero mutations** against target services, application configuration, or databases, rollback of application state is **not required**.

Cleanup is strictly bounded to the ephemeral runner container:

### 8.1 Primary Automated Cleanup
The supervisor enforces automated termination, removal, and independent verification of absence before declaring success. Automated cleanup follows the Strict Eight-State Ownership-Validation Contract, targeting exclusively the container independently verified to match both `ai.autoheal.ownership=ephemeral-probe-runner` and `ai.autoheal.run-id=${RUN_UUID}`.

### 8.2 Contingency Manual SRE Remediation
In the event that Docker Engine becomes unresponsive, times out, or fails to confirm removal (yielding an `UNVERIFIED_REMOVAL` exit code), the supervisor preserves `${RUN_DIR}` containing `runner.cid`, `run_uuid.txt`, and CLI error logs. SRE administrators must perform manual verification following a strict, conservative single-run procedure:

> [!CAUTION]
> **PROHIBITION ON WILDCARDS AND BULK REMOVALS:**  
> Wildcard deletions (such as `rm -rf scratch/run_*`) and bulk container removals are **strictly prohibited**. Unresolved run directories contain crucial forensic evidence. An empty result from a failed query must **never** be interpreted as proof that no container exists.

```bash
# ==============================================================================
# SRE MANUAL RECOVERY SPECIFICATION — SINGLE-RUN CONSERVATIVE PROCEDURE
# ==============================================================================

# Step 1: Explicitly select exactly ONE run directory and verify its existence
TARGET_RUN_DIR="scratch/run_<TARGET_32HEX_UUID>"
if [[ ! -d "${TARGET_RUN_DIR}" ]]; then
  echo "ERROR: Target run directory '${TARGET_RUN_DIR}' does not exist. Aborting." >&2
  exit 1
fi

# Step 2: Read and validate exactly one 32-character hexadecimal run UUID
if [[ ! -f "${TARGET_RUN_DIR}/run_uuid.txt" ]]; then
  echo "ERROR: Missing run_uuid.txt in '${TARGET_RUN_DIR}'. Aborting." >&2
  exit 1
fi
RECOVERED_UUID=$(head -n 1 "${TARGET_RUN_DIR}/run_uuid.txt" | tr -d '[:space:]')
if [[ ! "${RECOVERED_UUID}" =~ ^[0-9a-f]{32}$ ]]; then
  echo "ERROR: Invalid UUID format in run_uuid.txt: '${RECOVERED_UUID}'. Aborting." >&2
  exit 1
fi

# Step 3: Query Docker Engine with exact run-ID label, capturing exit code, stdout, and stderr separately
QUERY_EXIT=0
QUERY_OUT=$(docker ps -a -q --filter "label=ai.autoheal.run-id=${RECOVERED_UUID}" 2>"${TARGET_RUN_DIR}/manual_query_err.log") || QUERY_EXIT=$?

# Step 4: Evaluate query outcome — fail closed on daemon failure, timeout, or ambiguity
if [[ ${QUERY_EXIT} -ne 0 ]]; then
  echo "CRITICAL: Docker query failed (Exit: ${QUERY_EXIT}). Retaining state for investigation." >&2
  echo "CRITICAL: An empty result from a failed query must NEVER be interpreted as container absence." >&2
  exit 1
fi

CANDIDATE_COUNT=$(echo "${QUERY_OUT}" | grep -c . || true)
if [[ ${CANDIDATE_COUNT} -eq 0 ]]; then
  echo "CONFIRMED ABSENT: Docker Engine confirms zero containers exist for run ${RECOVERED_UUID}."
  # Proceed to network verification and directory cleanup in Step 8
elif [[ ${CANDIDATE_COUNT} -gt 1 ]]; then
  echo "CRITICAL: Ambiguous multiple containers (${CANDIDATE_COUNT}) returned for run ${RECOVERED_UUID}." >&2
  echo "PROHIBITION: Destructive action against ambiguous containers is strictly forbidden." >&2
  exit 1
else
  # Exactly one candidate returned
  CANDIDATE_CID=$(echo "${QUERY_OUT}" | tr -d '[:space:]')

  # Step 5: Validate candidate ID format and independently verify both ownership and run-ID labels
  if [[ ! "${CANDIDATE_CID}" =~ ^[0-9a-f]{12,64}$ ]]; then
    echo "ERROR: Malformed candidate container ID: '${CANDIDATE_CID}'. Aborting." >&2
    exit 1
  fi

  OWNER_LABEL=$(docker inspect --format '{{index .Config.Labels "ai.autoheal.ownership"}}' "${CANDIDATE_CID}" 2>/dev/null || true)
  RUN_ID_LABEL=$(docker inspect --format '{{index .Config.Labels "ai.autoheal.run-id"}}' "${CANDIDATE_CID}" 2>/dev/null || true)

  if [[ "${OWNER_LABEL}" != "ephemeral-probe-runner" || "${RUN_ID_LABEL}" != "${RECOVERED_UUID}" ]]; then
    echo "CRITICAL: Label mismatch on container ${CANDIDATE_CID} (ownership='${OWNER_LABEL}', run-id='${RUN_ID_LABEL}')." >&2
    echo "PROHIBITION: Destructive action strictly forbidden against unverified container. Retaining evidence." >&2
    exit 1
  fi

  # Step 6: Remove only the single positively verified container (if removal authorized)
  echo "VERIFIED: Container ${CANDIDATE_CID} positively verified for run ${RECOVERED_UUID}. Executing removal."
  docker kill "${CANDIDATE_CID}" 2>/dev/null || true
  docker rm -f "${CANDIDATE_CID}" 2>/dev/null || true

  # Step 7: Confirm absence through explicit daemon inspect response (exit code 1 + object not found)
  CONFIRM_EXIT=0
  CONFIRM_OUT=$(docker inspect "${CANDIDATE_CID}" 2>&1) || CONFIRM_EXIT=$?
  if [[ ${CONFIRM_EXIT} -eq 1 && ( "${CONFIRM_OUT}" == *"No such container"* || "${CONFIRM_OUT}" == *"Error: No such object"* ) ]]; then
    echo "CONFIRMED REMOVED: Docker Engine confirms container ${CANDIDATE_CID} absent."
  else
    echo "CRITICAL: Container removal could not be confirmed (Exit: ${CONFIRM_EXIT}, Response: ${CONFIRM_OUT})." >&2
    echo "SRE ALERT: Retaining ${TARGET_RUN_DIR} for manual follow-up." >&2
    exit 1
  fi
fi

# Step 8: Confirm network integrity and delete ONLY the specific verified run directory
docker network inspect autoheal-network --format '{{range .Containers}}{{.Name}} {{end}}'

# Delete only the specific verified run directory after evidence is archived/inspected
rm -rf "${TARGET_RUN_DIR}"
echo "MANUAL RECOVERY COMPLETED SAFELY FOR INVOCATION ${RECOVERED_UUID}"
```

---

## 9. Explicit Approval Decision Block

This section is reserved for formal review and sign-off by Project Leadership, SRE, and Security Authorities.

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                              FORMAL PILOT APPROVAL SIGN-OFF BLOCK                                      │
├────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ PROPOSAL TITLE: AutoHeal AI — Single-Run Read-Only Health Probe Pilot                                  │
│ TARGET ENVIRONMENT: Docker Compose Network 'autoheal-network' (Bridge Subnet 172.19.0.0/16)             │
│ PROPOSED RUNNER: Isolated Ephemeral Container (autoheal-probe-runner)                                  │
│ SCOPE: Read-Only HTTP Health Probes (x4) and PostgreSQL SELECT 1 (x1)                                  │
│ MUTATION PERMISSION: 0% (STRICTLY FORBIDDEN)                                                           │
├────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ DECISION OPTIONS:                                                                                      │
│ [   ] APPROVED FOR SINGLE-RUN EXECUTION (Exact proposed specification in §3)                           │
│ [   ] REJECTED (Pilot cancelled; return to offline simulation)                                        │
│ [ X ] PENDING EXPLICIT APPROVAL (Current state; no execution permitted)                                │
├────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ APPROVAL SIGNATURES & RISK DETERMINATIONS:                                                             │
│                                                                                                        │
│ 1. Principal Site Reliability Engineer (SRE):                                                          │
│    Name:          ____________________________________                                                 │
│    Decision:      [  ] APPROVED   [  ] REJECTED                                                        │
│    Blocker B6:    [  ] ACCEPTED (Known PostgreSQL diagnostic limitation accepted for read-only pilot)  │
│                   [  ] REJECTED (Source refactoring required in health_probe.py prior to approval)     │
│    Signature:     ____________________________________    Date: ____________________                   │
│    Notes:         _________________________________________________________________                    │
│                                                                                                        │
│ 2. Principal Security & Compliance Auditor:                                                            │
│    Name:          ____________________________________                                                 │
│    Decision:      [  ] APPROVED   [  ] REJECTED                                                        │
│    Blocker B6:    [  ] ACCEPTED (Known PostgreSQL diagnostic limitation accepted for read-only pilot)  │
│                   [  ] REJECTED (Source refactoring required in health_probe.py prior to approval)     │
│    Signature:     ____________________________________    Date: ____________________                   │
│    Notes:         _________________________________________________________________                    │
│                                                                                                        │
│ 3. Project Technical Director / Leadership:                                                            │
│    Name:          ____________________________________                                                 │
│    Decision:      [  ] APPROVED   [  ] REJECTED                                                        │
│    Signature:     ____________________________________    Date: ____________________                   │
│    Notes:         _________________________________________________________________                    │
└────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 10. Post-Run Evidence Verification Checklist

Upon receiving formal approval and executing the pilot in a future phase, the supervising engineer must verify and sign off on each item in the following checklist:

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                               POST-RUN EVIDENCE VERIFICATION CHECKLIST                                 │
├────┬─────────────────────────────────────────────────────────┬──────────────┬─────────────────────────┤
│ #  │ Verification Item                                       │ Required Val │ Observed Post-Run Value │
├────┼─────────────────────────────────────────────────────────┼──────────────┼─────────────────────────┤
│ 1  │ Ephemeral Runner Exit Code                              │ 0            │ [   ]                   │
├────┼─────────────────────────────────────────────────────────┼──────────────┼─────────────────────────┤
│ 2  │ Web Service Health (/actuator/health)                   │ HEALTHY (2x) │ [   ]                   │
├────┼─────────────────────────────────────────────────────────┼──────────────┼─────────────────────────┤
│ 3  │ AI Service Health (/health)                             │ HEALTHY (2x) │ [   ]                   │
├────┼─────────────────────────────────────────────────────────┼──────────────┼─────────────────────────┤
│ 4  │ API Gateway Health (/health)                            │ HEALTHY (2x) │ [   ]                   │
├────┼─────────────────────────────────────────────────────────┼──────────────┼─────────────────────────┤
│ 5  │ Prometheus Health (/-/healthy)                          │ HEALTHY (2x) │ [   ]                   │
├────┼─────────────────────────────────────────────────────────┼──────────────┼─────────────────────────┤
│ 6  │ PostgreSQL Tier 5 Readiness (readiness_state)           │ QUERY_READY  │ [   ]                   │
├────┼─────────────────────────────────────────────────────────┼──────────────┼─────────────────────────┤
│ 7  │ PostgreSQL Query Verification (query_verified)          │ True         │ [   ]                   │
├────┼─────────────────────────────────────────────────────────┼──────────────┼─────────────────────────┤
│ 8  │ Audit Ledger Entry Generated                            │ Schema v2    │ [   ]                   │
├────┼─────────────────────────────────────────────────────────┼──────────────┼─────────────────────────┤
│ 9  │ Audit Ledger SHA-256 Chain Validation                   │ VALID        │ [   ]                   │
├────┼─────────────────────────────────────────────────────────┼──────────────┼─────────────────────────┤
│ 10 │ Credential Redaction Scan (Regex match for passwords)   │ 0 MATCHES    │ [   ]                   │
├────┼─────────────────────────────────────────────────────────┼──────────────┼─────────────────────────┤
│ 11 │ Target Service Container Lifecycles Unchanged           │ UNCHANGED    │ [   ]                   │
├────┼─────────────────────────────────────────────────────────┼──────────────┼─────────────────────────┤
│ 12 │ Database Row Counts and Schema Intact                   │ UNCHANGED    │ [   ]                   │
├────┼─────────────────────────────────────────────────────────┼──────────────┼─────────────────────────┤
│ 13 │ Ephemeral Runner Container Destroyed (docker ps -a)     │ DESTROYED    │ [   ]                   │
├────┼─────────────────────────────────────────────────────────┼──────────────┼─────────────────────────┤
│ 14 │ Recovery Proposals Generated                            │ EXACTLY ZERO │ [   ]                   │
├────┼─────────────────────────────────────────────────────────┼──────────────┼─────────────────────────┤
│ 15 │ Infrastructure Mutated Status (Target Fleet)            │ FALSE        │ [   ]                   │
└────┴─────────────────────────────────────────────────────────┴──────────────┴─────────────────────────┘
```

---

## 11. Final Operational Status & Governance Mandate

### 11.1 Operational Status & Invariants
**Current Status:** **PENDING EXPLICIT APPROVAL**

1. **Zero Pilot Commands Executed:** In compliance with mandatory safety boundaries, no runner container was built, launched, or attached to `autoheal-network` during this task.
2. **Zero Infrastructure Mutations:** Existing application containers, networks, volumes, and configurations remain untouched.
3. **Live Remediation Invariant:** **STRICT NO-GO FOR LIVE REMEDIATION.** Actuator implementation remains blocked.
4. **Multi-Instance Invariant:** **STRICTLY BLOCKED.** Controller clustering and distributed deployment remain prohibited.
5. **No Synthetic Pass Claims:** Static analysis, offline unit tests, and documented acceptance frameworks do **not** constitute evidence of a passed live pilot.

### 11.2 Pre-Execution Blocker Tracking & Resolution Status (B1–B6)
To maintain audit integrity, the six project governance phases remain strictly distinct:
1. **Approval-Package Review:** Completed up to Phase 6.3A.4R.13.
2. **Approval-Package Safety Consistency:** Corrected and finalized in Phase 6.3A.4R.15; submitted for formal governance review.
3. **Formal Human Sign-Off:** Mandatory governance gate (Section 9); requires authorized human signatures.
4. **Physical Pre-Execution Staging:** Post-approval prerequisites; strictly blocked until Section 9 sign-off.
5. **Actual Pilot Execution:** Strict NO-GO until all prerequisites are staged and verified.
6. **Live Remediation & Multi-Instance Deployment:** Permanently blocked.

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                        PHASE 6.3A.4 BLOCKER TRACKING & RESOLUTION STATUS                               │
├────┬─────────────────────────────┬────────┬──────────────┬─────────────────────────────────────────────┤
│ ID │ Blocker Description         │ Severity│ Status       │ Measurable Closure Criteria                 │
├────┼─────────────────────────────┼────────┼──────────────┼─────────────────────────────────────────────┤
│ B1 │ Supervisor Control Flow,    │ HIGH   │ RESOLVED IN  │ Reconciled in Section 3.6.2 and 3.7 with    │
│    │ State Machine & Harness     │        │ SPECIFICATION│ WSL 2 / POSIX Bash canonical harness,       │
│    │ Parity                      │        │              │ native PowerShell deprecation, flock(2) lock│
│    │                             │        │              │ fail-closed sweep, atomic mkdir with UUID,  │
│    │                             │        │              │ strict 8-state ownership machine, 2-label   │
│    │                             │        │              │ verification, no destructive action on      │
│    │                             │        │              │ unvalidated containers, multi-path deadline │
│    │                             │        │              │ calculations (4s-24s), strict non-zero exit │
│    │                             │        │              │ on unresolved states, and unified cleanup.  │
├────┼─────────────────────────────┼────────┼──────────────┼─────────────────────────────────────────────┤
│ B2 │ Missing Physical Runner     │ HIGH   │ OPEN         │ Stage scratch/pilot_runner.py on host disk  │
│    │ Script on Disk              │        │ (Post-Apprvl)│ with verified timeouts (post-sign-off only).│
├────┼─────────────────────────────┼────────┼──────────────┼─────────────────────────────────────────────┤
│ B3 │ Missing Dedicated Runner    │ HIGH   │ OPEN         │ Build autoheal-probe-runner:latest with     │
│    │ Container Image             │        │ (Post-Apprvl)│ psycopg2-binary==2.9.9 (post-sign-off only).│
├────┼─────────────────────────────┼────────┼──────────────┼─────────────────────────────────────────────┤
│ B4 │ Missing Host Staging Paths  │ MEDIUM │ OPEN         │ Host pre-creation of scratch/pilot_run and  │
│    │ and Secret Confinement      │        │ (Post-Apprvl)│ scratch/secrets/pg_password.txt (chmod 600).│
├────┼─────────────────────────────┼────────┼──────────────┼─────────────────────────────────────────────┤
│ B5 │ Formal Human Leadership,    │ CRITICAL│ OPEN        │ Written digital sign-off from Principal SRE,│
│    │ SRE, and Security Sign-Off  │        │ (Mandatory)  │ Security Auditor, and Project Lead in Sec 9.│
├────┼─────────────────────────────┼────────┼──────────────┼─────────────────────────────────────────────┤
│ B6 │ PostgreSQL Query Timeout &  │ HIGH   │ OPEN (Pending│ Documented in §3.5.1 with PGOPTIONS bound.  │
│    │ Phase Diagnostic Conflation │        │ SRE/Security │ Requires written SRE & Security acceptance  │
│    │                             │        │ Acceptance)  │ in Sec 9 or separately authorized source-   │
│    │                             │        │              │ refactoring task prior to pilot approval.   │
└────┴─────────────────────────────┴────────┴──────────────┴─────────────────────────────────────────────┘
```

### 11.3 Next Authorized Steps
1. **Submission for Governance Review:** Present this synchronized approval package to the Principal SRE, Principal Security Auditor, and Project Leadership for formal review.
2. **Formal Determination:** Record the written/digital decision and Blocker B6 risk acceptance in Section 9.
3. **Post-Approval Physical Staging (Post-Sign-Off Only):** If approved, execute authorized staging tasks to stage `scratch/pilot_runner.py` (B2), build the runner image (B3), and pre-create host directories (B4).
4. **Execution Protocol:** Execute the pilot exclusively via the canonical POSIX Bash supervisor under WSL 2, followed by host-side audit verification (§5.3 AC-5).
