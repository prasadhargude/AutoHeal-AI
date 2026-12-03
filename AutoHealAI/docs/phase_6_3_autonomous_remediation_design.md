# AutoHeal AI — Phase 6.3: Autonomous Remediation Architecture & Human-in-the-Loop Authorization Blueprint

**Document Reference:** `phase_6_3_autonomous_remediation_design.md`  
**Phase Gate:** Phase 6.3 Planning Gate  
**Status:** **PROVISIONAL SPECIFICATION — NOT ACCEPTED FOR LIVE IMPLEMENTATION (PLANNING ONLY)**  
**Execution Prohibition:** **LIVE RECOVERY EXECUTION AND INFRASTRUCTURE MUTATIONS STRICTLY PROHIBITED**  
**Effective Baseline:** Phase 5.1 (Anomaly Detection v1.0.0 — IsolationForest), Phase 5.2 (Fault Classification v1.0.0 — RandomForestClassifier), Phase 5.3 (Root-Cause Ranking v1.0.0 — RandomForestClassifier), Phase 6.1 (Safe Recovery Controller Foundation), Phase 6.2 (Shadow-Mode Integration Reconciled).

---

## Executive Summary & Boundary Notice

Phase 6.2 successfully integrated the tripartite ML diagnostics pipeline with real-time cluster telemetry in strictly read-only shadow mode (`shadow_mode=True`, `dry_run=True`, `infrastructure_mutated=False`). Validation confirmed zero false anomalies on healthy cluster telemetry (Mode A live pilot) and reconciled performance across 1,068 historical replay windows (Mode B) without mutating infrastructure.

Phase 6.3 specifies the target architecture, control plane interfaces, policy constraints, and safety guardrails required for an **autonomous remediation system with mandatory human-in-the-loop (HITL) authorization**. 

> [!CAUTION]
> **STRICT COMPLIANCE MANDATE & BOUNDARY DEFINITION:**
> 1. This document constitutes a formal architectural blueprint, interface specification, and safety review. **Zero actuators are implemented, enabled, or executed during this phase.**
> 2. All code definitions provided herein are structural contracts, data schemas, and interface declarations for formal review.
> 3. Zero shell commands, Docker socket mutations, or infrastructure changes are authorized or executed.
> 4. All models, model artifacts, training datasets, and existing controller operational settings remain strictly unaltered.
> 5. Shadow-mode and dry-run safeguards remain permanently active.

---

## 1. Remediation Architecture & Control Plane Topology

### 1.1 Separation of Concerns & Pipeline Stages
The AutoHeal AI remediation architecture enforces a decoupled, unidirectional control plane where observational ingestion, diagnostic reasoning, policy governance, human authorization, and physical actuation operate under strict interface boundaries:

```
┌───────────────────────────────────────────────────────────────────────────────────┐
│                           1. OBSERVATION LAYER (READ-ONLY)                        │
│   Prometheus Metrics Exporters  │  Tempo Distributed Traces  │  Log Aggregators   │
└─────────────────────────────────────────┬─────────────────────────────────────────┘
                                          │ 5.0s Bounded Windows (Freshness <= 15s)
                                          ▼
┌───────────────────────────────────────────────────────────────────────────────────┐
│                           2. DIAGNOSTIC REASONING CORE                             │
│   ┌────────────────────────┐  ┌─────────────────────────┐  ┌────────────────────┐ │
│   │ Anomaly Detector v1.0.0│  │ Fault Classifier v1.0.0 │  │Root-Cause Ranker   │ │
│   │ (IsolationForest)      │  │ (RandomForestClassifier)│  │(RandomForest       │ │
│   │ Threshold: 0.4784      │  │ Classes: NORMAL, DB, SVC│  │ Candidate Ranker)  │ │
│   └───────────┬────────────┘  └────────────┬────────────┘  └──────────┬─────────┘ │
└───────────────┼────────────────────────────┼──────────────────────────┼───────────┘
                │ Anomaly Flag               │ Fault Class (Conf >=0.65)│ Root Cause│
                └────────────────────────────┼──────────────────────────┘ (Margin   │
                                             ▼                             >= 0.05) │
┌───────────────────────────────────────────────────────────────────────────────────┤
│                           3. POLICY & GOVERNANCE ENGINE                           │
│   - Action Compatibility Matrix Evaluation (ActionRegistry Allowlist)             │
│   - Diagnostic Contradiction & Observability Boundary Gating                      │
│   - Cooldown & Retry Budget Verification (Single-Host In-Process / File Mutex)    │
│   - Relational Evidence Verification for PostgreSQL Failures                      │
└────────────────────────────────────────────┬──────────────────────────────────────┘
                                             │ Approved Remediation Proposal
                                             ▼
┌───────────────────────────────────────────────────────────────────────────────────┐
│                     4. HUMAN-IN-THE-LOOP AUTHORIZATION GATE                       │
│   - Controller Issues Approval Challenge Bound to Immutable Plan Digest (120s TTL)│
│   - Operator Authenticates via External IdP (OIDC/SAML/mTLS) & Signs Plan Digest   │
│   - Single-Use Nonce & Replay Prevention Verification                             │
│   - Pre-Dispatch Revocation & Automated Timeout Abort Logic                       │
└────────────────────────────────────────────┬──────────────────────────────────────┘
                                             │ Verified Operator Authorization
                                             ▼
┌───────────────────────────────────────────────────────────────────────────────────┐
│                        5. ACTUATOR & EXECUTION ENGINE                             │
│   - Pre-Dispatch Emergency Interlock Evaluation (Guaranteed Pre-Dispatch Abort)   │
│   - Pre-Action Snapshot Capture (Image digest, container ID; raw secrets excluded)│
│   - Guarded Actuator Invocation (Abstract interface dispatch; no raw shell exec)  │
│   - Post-Dispatch External Daemon Acceptance Handling (Uncertainty Tracking)      │
└────────────────────────────────────────────┬──────────────────────────────────────┘
                                             │ Mutation Result
                                             ▼
┌───────────────────────────────────────────────────────────────────────────────────┐
│                     6. VERIFICATION & COMPENSATION SUBSYSTEM                      │
│   - Startup Grace Period Gating (10.0s — probes suppressed)                       │
│   - Active Liveness & Readiness Probing (15.0s — distinct network vantage points) │
│   - Telemetry Symptom Clearance Window (30.0s — traffic-aware & fail-closed)     │
│   - Action-Specific Compensation & Quarantine (No naive container rollback)       │
└────────────────────────────────────────────┬──────────────────────────────────────┘
                                             │ Final Verified Lifecycle Outcome
                                             ▼
┌───────────────────────────────────────────────────────────────────────────────────┐
│                        7. TAMPER-EVIDENT AUDIT LEDGER                             │
│   - RFC 8785 Canonicalized Chained Audit Log (SHA-256 Record Chaining)            │
│   - Automated Secret & Credential Redaction (Recursive regex scrubbing)           │
│   - External Tamper-Evident Anchoring (WORM storage / external syslog notarization)│
└───────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Action Eligibility, Registry Alignment & Policy Matrix

### 2.1 Reconciliation with Phase 6.1 Action Registry
Remediation actions are strictly restricted to proven, deterministic operations codified in the Phase 6.1 `ActionRegistry` (`recovery_controller/registry.py`) and `RecoveryActionType` (`recovery_controller/contracts.py`). Proposed actions outside this registry are **strictly unsupported and prohibited**.

#### Permissible Action Taxonomy (`RecoveryActionType`)
1. **`RESTART_CONTAINER`:**
   - **Permitted Targets:** `{"web-service", "ai-service", "postgres"}`.
   - **Operational Semantics:** Abstract call to container runtime service to cycle target container.
   - **Boundary Invariant:** Zero raw shell execution strings (e.g. `docker restart`) may be dispatched or executed by the controller.
2. **`FLUSH_CONNECTION_POOL`:**
   - **Permitted Targets:** `{"web-service"}`.
   - **Operational Semantics:** Evicts stale database connection sockets in HikariCP following database recovery.
3. **`CIRCUIT_BREAKER_ISOLATION`:**
   - **Permitted Targets:** `{"api-gateway"}`.
   - **Operational Semantics:** Temporarily isolates failing downstream routes to prevent saturation cascades.
4. **`RELOAD_CONFIGURATION`:**
   - **Permitted Targets:** `{"api-gateway", "web-service"}`.
   - **Operational Semantics:** Triggers soft configuration reload from validated local configuration snapshot.
5. **`NOOP_MONITOR`:**
   - **Permitted Targets:** `{"web-service", "ai-service", "postgres", "api-gateway"}`.
   - **Operational Semantics:** Passive monitoring window without infrastructure mutation.

#### Unsupported and Prohibited Actions
- **`RATE_LIMIT_ADJUST`:** Unsupported in Phase 6.1 `RecoveryActionType`. Proposed throttling must map to `CIRCUIT_BREAKER_ISOLATION` or `RELOAD_CONFIGURATION`.
- **`CIRCUIT_BREAKER_TRIP`:** Unsupported terminology. Standardized in registry as `CIRCUIT_BREAKER_ISOLATION`.
- **`SCALE_REPLICAS`:** **STRICTLY PROHIBITED** in Phase 6.3 (clustering deferred to multi-host architecture).
- **Arbitrary Shell Execution / Unallowlisted Targets:** Strictly prohibited. Any non-allowlisted action or unvalidated string raises `RegistrySecurityViolation`.
- **Protected Infrastructure:** `prometheus`, `tempo`, `otel-collector`, `grafana`, `flyway`, and `autoheal-network` are strictly protected; any remediation proposal targeting them raises an immediate `RegistrySecurityViolation`.

#### Fail-Closed Registry Behavior
If any component proposes an unallowlisted action, targets a protected service, or fails input sanitization regex (`^[a-zA-Z0-9_\-]+$`), the controller immediately raises `RegistrySecurityViolation`, aborts proposal generation, logs a security audit event, and fails closed to `BLOCKED` or `ESCALATED`.

---

### 2.2 Recommendation Policy Matrix & Threshold Grounding

Every gating threshold in the policy engine is grounded in empirical validation artifacts from Phase 5 and Phase 6.1:
- **Anomaly Detection Threshold ($0.4784$):** Selected via Max-F1 optimization on the Task A validation partition (`models/anomaly_detection/v1.0.0/metadata.json`).
- **Classifier Confidence Gate ($0.65$):** Defined in `RecoveryPolicyEngine(min_classifier_confidence=0.65)` (`recovery_controller/policy.py`). Task B classifier (`RandomForestClassifier`) only recognizes three classes: `NORMAL`, `DATABASE_UNAVAILABLE`, `SERVICE_CRASH`.
- **Root-Cause Ranking Terminology & Margins:** The Task C ranker (`models/root_cause_ranking/v1.0.0/`) is a `RandomForestClassifier` predicting binary root-cause candidacy per service. **These scores are uncalibrated individual binary model scores (tree vote fractions), NOT posterior probabilities**, and do not sum to 1.0. The policy gate enforces a **confidence margin** ($\Delta \ge 0.05$ between top-1 and top-2 candidates, per `policy.py`), not an uncalibrated absolute probability.

| Diagnosed Fault Class (Task B RF) | Localized Root Cause (Task C RF) | Anomaly Score (Task A IF) | Classifier Confidence (Task B RF) | Root-Cause Confidence Margin (Task C RF) | Permissible Remediation Action (`RecoveryActionType`) | Target Service | Preconditions, Invariants & Grounding |
| :--- | :--- | :---: | :---: | :---: | :--- | :--- | :--- |
| `SERVICE_CRASH` | `web-service` | $\ge 0.4784$ | $\ge 0.65$ | $\ge 0.05$ | `RESTART_CONTAINER` | `web-service` | Gateway 5xx rate $>0$ OR web availability $==0$; cooldown budget available. |
| `SERVICE_CRASH` | `ai-service` | $\ge 0.4784$ | $\ge 0.65$ | $\ge 0.05$ | `RESTART_CONTAINER` | `ai-service` | Web service logging AI connection timeouts; cooldown budget available. |
| `DATABASE_UNAVAILABLE` | `postgres` | $\ge 0.4784$ | $\ge 0.65$ | $\ge 0.05$ | `RESTART_CONTAINER` | `postgres` | Relational evidence verified: `web_error_log_count > 0` OR `pg_error_log_count > 0` OR `gw_http_5xx_rate > 0`. |
| `DATABASE_UNAVAILABLE` | `postgres` (Post-PG Recovery) | N/A | N/A | N/A | `FLUSH_CONNECTION_POOL` | `web-service` | Executed sequentially after Postgres verified healthy to evict stale connection sockets. |
| `NORMAL` | Any | Any | Any | Any | **`NO_ACTION` (`NOMINAL`)** | None | System nominal. Raw model ranking suppressed (`top1_root_cause = "NONE"`). |
| Any | `dedicated-worker` | Any | Any | Any | **`NO_ACTION` (`BLOCKED`)** | None | Worker is unmonitored; cluster telemetry unaffected; autonomous action blocked. |
| Any (External Traffic Surge) | `api-gateway` | $\ge 0.4784$ | N/A (`NORMAL`) | N/A | **`NO_ACTION` (`NOMINAL`)** | None | Task B correctly maps external traffic surges to `NORMAL`; container restart strictly prohibited. |
| Any | Any | $< 0.4784$ | Any | Any | **`NO_ACTION` (`NOMINAL`)** | None | Anomaly detector did not fire; ranking suppressed. |
| Any | Any | Any | $< 0.65$ | Any | **`NO_ACTION` (`BLOCKED`)** | None | Low diagnostic confidence; action unsafe. |
| Any | Contradictory | Any | Any | Any | **`NO_ACTION` (`ESCALATED`)** | None | Contradiction detected across models (e.g. anomaly false but classifier severe fault >0.85). |

---

## 3. Human-in-the-Loop (HITL) Authorization Architecture

AutoHeal AI strictly rejects fully unconstrained autonomous execution. All live mutations require explicit cryptographic authorization.

### 3.1 Separation of Challenge Issuance from Operator Authentication & Authorization
Previous specifications conflated the controller's approval challenge with operator authentication by signing tokens with a symmetric controller key. The redesigned protocol strictly separates the two concerns:

1. **Controller-Issued Approval Challenge:**
   When a proposal is approved by policy, the controller generates an immutable `ApprovalChallenge` containing:
   - `challenge_id`: Unique challenge identifier.
   - `incident_id`: Active incident identifier.
   - `plan_digest`: SHA-256 digest of the complete canonical `RemediationPlan`.
   - `issued_at_utc` and `expires_at_utc`: Hard 120.0-second time-to-live.
   - `controller_signature`: Controller HMAC/asymmetric signature certifying challenge authenticity.

2. **Operator Authentication & Authorization:**
   The human operator must authenticate independently through an enterprise Identity Provider (OIDC/SAML/mTLS). The operator generates an `OperatorAuthorization` payload:
   - `challenge_id`: References the active controller challenge.
   - `plan_digest`: Must match the controller's plan digest exactly.
   - `decision`: `APPROVED` or `REJECTED`.
   - `operator_identity`: Verified operator subject/email from IdP.
   - `operator_roles`: Verified role claims (e.g., `ops.remediation.admin`).
   - `nonce`: Cryptographic single-use nonce.
   - `operator_signature`: Asymmetric cryptographic signature (or verified IdP JWT bearer token) proving operator intent.

```
┌───────────────────────────────────────────────────────────────────────────────────┐
│                      CONTROLLER-ISSUED APPROVAL CHALLENGE                         │
│  Challenge ID:     chal_7c9f12a84b01                                              │
│  Incident ID:      inc_20261020_142010_e89102                                     │
│  Plan Digest:      sha256(canonical_remediation_plan_json)                        │
│  Issued UTC:       2026-10-20T14:20:12.104Z                                       │
│  Expires UTC:      2026-10-20T14:22:12.104Z (120.0s TTL)                          │
│  Challenge Sig:    HMAC-SHA256(challenge_payload, CONTROLLER_SECRET)             │
└─────────────────────────────────────────┬─────────────────────────────────────────┘
                                          │ Dispatched to Operator UI / CLI
                                          ▼
┌───────────────────────────────────────────────────────────────────────────────────┐
│                     HUMAN OPERATOR AUTHORIZATION PAYLOAD                          │
│  Challenge ID:     chal_7c9f12a84b01                                              │
│  Plan Digest:      sha256(canonical_remediation_plan_json)                        │
│  Decision:         APPROVED                                                       │
│  Operator ID:      alice@ops.corp (Verified via IdP OIDC/mTLS)                     │
│  Role Claims:      ["ops.remediation.admin", "oncall.tier2"]                      │
│  Nonce:            4f98a2c10b7e4d89 (Single-use, replay cache checked)            │
│  Authorized UTC:   2026-10-20T14:21:05.892Z                                       │
│  Operator Sig:     Ed25519_Sign(challenge_id + plan_digest + nonce, OperatorKey) │
└───────────────────────────────────────────────────────────────────────────────────┘
```

### 3.2 Binding to Complete Immutable Remediation Plan
Authorization is cryptographically bound to the canonical digest of the entire `RemediationPlan`:
$$\text{Plan Digest} = \text{SHA-256}(\text{JCS}(\text{RemediationPlan}))$$
The plan includes: target service, action type, action parameters, snapshot hash, timeout budgets, compensation plan, and pre-action health probe criteria. Any modification to parameters or targets changes the digest and immediately invalidates the authorization.

### 3.3 Expiration, Single-Use Enforcement & Revocation Semantics
- **TTL Window:** Hard, non-extendable **120.0-second** time-to-live.
- **Single-Use Enforcement:** The controller maintains an in-memory / local atomic replay cache of consumed nonces and challenge IDs. Presenting a reused challenge or nonce raises `ReplayAttackDetectedError` and aborts execution.
- **Pre-Dispatch Revocation:** Operators can issue an explicit revocation before dispatch. Additionally, if cluster telemetry clears autonomously (`symptom_cleared=True`) or a new incident overrides the current state during the 120s window, the challenge is automatically revoked with reason `SUPERSEDED_BY_TELEMETRY`.
- **Timeout Abort Guarantee:** If 120.0s elapses without a verified operator authorization:
  1. The approval request transitions to `EXPIRED`.
  2. The incident state machine transitions to `ESCALATED_UNATTENDED`.
  3. The proposed action is permanently cancelled.
  4. An urgent PagerDuty alert is dispatched. Under zero circumstances does the system default to unattended execution.

---

## 4. Concurrency Controls, Deployment Scope & Cooldown Engine

### 4.1 Deployment Scope & Single-Host Concurrency Control
AutoHeal AI currently operates as a **single-host Docker Compose deployment** on Windows (`c:\WT_EDI\AutoHeal-AI\AutoHealAI`). Prior references to "distributed atomic CAS in Redis across cluster controllers" mischaracterized the deployment model.

#### Concrete Single-Host Concurrency Architecture
- **Intra-Process Concurrency:** Governed by Python `threading.Lock` within the controller daemon.
- **Inter-Process Concurrency (Single-Host):** Managed via an OS-level file lock (`recovery_controller.lock` via Windows `msvcrt.locking` / POSIX `fcntl.flock`) with a 60-second lease timeout and stale lock recovery.
- **Multi-Node Distributed Locking:** Redis Redlock and etcd leases are explicitly deferred to future multi-node clustering phases.

### 4.2 Multi-Tiered Cooldown Budgets
The policy engine enforces multi-tiered cooldown constraints to prevent restart storms and thrashing reboot loops. Cooldown thresholds distinguish between current Phase 6.1 defaults and proposed Phase 6.3 production settings:

| Cooldown Tier | Scope | Phase 6.1 Baseline Default | Proposed Phase 6.3 Tier | Enforcement Action |
| :--- | :--- | :---: | :---: | :--- |
| **Tier 1: Service Cooldown** | Per-Target Service | 60.0s | 300.0s (5 min) | Target service cannot undergo another action until cooldown elapses. |
| **Tier 2: Global Cluster Cooldown** | Entire Cluster | N/A | 120.0s (2 min) | No infrastructure mutations cluster-wide within 120s of any prior recovery. |
| **Tier 3: Incident Attempt Budget** | Per-Incident Lifecycle | Max 2 attempts | Max 2 attempts | If 2 actions fail to resolve an incident, controller escalates to human on-call. |
| **Tier 4: Hourly Mutation Budget** | Cluster-Wide Rolling Hour | N/A | Max 3 live actions | Hard stop if $>3$ actions occur within 60 minutes; locks all automated actuation. |

---

## 5. Action-Specific Reversibility, Compensation & Quarantine Matrix

### 5.1 Rebuttal of Universal Rollback Claims
Universal container rollback is a dangerous myth: restarting a crashed process or dropping connection pools **destroys volatile in-memory state, active socket connections, and in-flight transactions**. One cannot "revert" a container restart.

### 5.2 Reversibility, Compensation & Quarantine Matrix
Every action must declare its exact reversibility class, required compensation strategy, and escalation path:

| Proposed Action (`RecoveryActionType`) | Target Service | Reversibility Classification | Pre-Action Preserved State | Automated Compensation Strategy | Failure Handling & Escalation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `RESTART_CONTAINER` | `web-service`, `ai-service`, `postgres` | **Non-Reversible** (Volatile state destroyed upon process kill) | Container inspection metadata, image digest, network bindings, exit code history. | None possible directly. If restarted container fails to start, apply compensation isolation. | **Service Quarantine:** Freeze automated actions on target for 600s; isolate traffic at Gateway; trigger PagerDuty. |
| `FLUSH_CONNECTION_POOL` | `web-service` | **Partially Reversible** (Connections severed; pool must renegotiate) | Pre-action active/idle connection pool counts and thread allocation metrics. | If pool fails to renegotiate, issue soft pool configuration reload or restart `web-service`. | Quarantine pool flush actions; alert database administrator. |
| `CIRCUIT_BREAKER_ISOLATION` | `api-gateway` | **Fully Reversible** (Route routing table mutable) | Gateway route configuration, active circuit-breaker states, timeout settings. | Re-enable isolated routes by restoring pre-action routing table. | Revert route table; fail-open or alert network on-call. |
| `RELOAD_CONFIGURATION` | `api-gateway`, `web-service` | **Fully Reversible** (Static configuration files) | Canonical SHA-256 hash and backup copy of pre-action configuration files. | Overwrite configuration file with pre-action backup and re-trigger configuration reload. | Revert file; quarantine target service; alert on-call. |

### 5.3 Snapshot Capture & Mandatory Secret Exclusion
Prior specifications erroneously proposed archiving raw container environment variables. In modern twelve-factor architectures, environment variables frequently contain database passwords, JWT signing keys, and cloud secrets.

**Mandatory Secret Scrubbing Invariant:**
- Pre-action snapshots must capture: container ID, image digest, network bindings, volume mounts, resource limits, and health check definitions.
- **Raw environment variables are strictly excluded.** Only environment variable keys (names) are archived, with all values scrubbed via `SECRET_KEY_REGEX`. Configuration files captured for rollback must pass through the recursive secret sanitization filter prior to serialization.

---

## 6. Reconciled Execution Budgets, Telemetry & Health Probes

### 6.1 Reconciled Execution Lifecycle Budgets
Previous versions of this design exhibited severe budget contradictions: claiming a 45.0s maximum execution duration while simultaneously specifying verification stages that summed to 55.0s and an actuator timeout of 30.0s.

The execution lifecycle budgets are reconciled as follows:
- **Approval Budget ($T_{\text{approval}}$):** **120.0s** (Human operator review window; stops before dispatch).
- **Actuator Dispatch Budget ($T_{\text{actuator}}$):** **30.0s** (Maximum window for actuator command transmission and daemon response).
- **Post-Action Startup Grace Period ($T_{\text{grace}}$):** **10.0s** (JVM/Python/PG bootstrap; active probes suppressed).
- **Active Health Probing Window ($T_{\text{probe}}$):** **15.0s** (Active liveness and readiness probe polling).
- **Telemetry Symptom Clearance Window ($T_{\text{clearance}}$):** **30.0s** (Sliding telemetry observation to confirm error clearance).
- **Overall Execution Lifecycle Budget ($T_{\text{lifecycle}}$):**
  $$T_{\text{lifecycle}} = T_{\text{actuator}} + T_{\text{grace}} + T_{\text{probe}} + T_{\text{clearance}} + T_{\text{buffer}} = 30\text{s} + 10\text{s} + 15\text{s} + 30\text{s} + 15\text{s} = \mathbf{100.0\text{ seconds}}$$
- If verification fails or blasts radius expands, the system enters the **Compensation & Quarantine Budget** (30.0s compensation execution + 25.0s verification).

```
0s                  30s           40s                 55s                               85s      100s
│──── Actuator ─────│── Grace ────│── Active Probe ───│───── Telemetry Clearance ───────│ Buffer │
│     Budget (30s)  │   Period    │   Window (15s)    │      Window (30s)               │  (15s) │
│                   │   (10s)     │                   │                                 │        │
▼                   ▼             ▼                   ▼                                 ▼        ▼
Dispatch           Process        Liveness/Readiness  Confirm 5xx=0, ErrorLogs=0        Lifecycle
Command            Bootstrap      Endpoints UP        with Active Request Traffic       Hard Cap
```

---

### 6.2 Fail-Closed Handling for Telemetry Semantics
The verification engine must distinguish observational categories and fail closed on any ambiguity:

1. **`NO_ERRORS_OBSERVED` (Genuine Measured Zero):**
   - Target exporter is `up == 1`, scrape is fresh ($\le 15.0\text{s}$), and counter delta is $0.0$.
   - **Traffic-Aware Requirement:** Genuine measured zeros satisfy symptom clearance **only if verified request traffic is present** (`request_rate > 0`). If request traffic is zero, the absence of errors is uninformative.
2. **`SCRAPE_GAP` (Missing / Failed Telemetry):**
   - Prometheus or Tempo scrape failed, endpoint timed out, or metric series is missing.
   - **Fail-Closed Rule:** Missing telemetry is **never** defaulted to 0.0. The verification window pauses, and if telemetry remains missing at the expiration of $T_{\text{clearance}}$, verification fails closed to `ESCALATED`.
3. **`METRIC_UNAVAILABLE` (Service Down):**
   - Service availability gauge is $0.0$ (`up == 0`). Fails health check immediately.
4. **`NOT_APPLICABLE` (Uninstrumented Metric):**
   - Documented boundary for PostgreSQL process metrics (no scrape job in cluster). Evaluated strictly via relational evidence (Web service HikariCP errors and Gateway 5xx rates).
5. **Stale Telemetry ($\text{Staleness} > 15.0\text{s}$):**
   - Telemetry timestamps older than 15.0s relative to wall clock are rejected. Verification fails closed.

---

### 6.3 Health Probe Network Vantage Points
Health probes must specify their exact network vantage point to avoid container routing ambiguities:

| Target Service | Probe Type | Network Vantage Point | Probe Endpoint / Command | Success Criteria |
| :--- | :--- | :--- | :--- | :--- |
| **`api-gateway`** | HTTP GET | Host Network (`localhost`) OR Controller Container Bridge | `GET http://localhost:3000/health` (Host) OR `GET http://autoheal-api-gateway:3000/health` (Bridge) | HTTP 200 `{"status": "ok"}` |
| **`web-service`** | HTTP GET | Host Network (`localhost`) OR Controller Container Bridge | `GET http://localhost:8080/actuator/health` (Host) OR `GET http://autoheal-web-service:8080/actuator/health` (Bridge) | HTTP 200 `{"status": "UP"}` |
| **`ai-service`** | HTTP GET | Host Network (`localhost`) OR Controller Container Bridge | `GET http://localhost:8000/health` (Host) OR `GET http://autoheal-ai-service:8000/health` (Bridge) | HTTP 200 `{"status": "ok"}` |
| **`postgres`** | PostgreSQL Protocol | Host OS (Mapped Port) OR Controller Container Bridge | `pg_isready -h localhost -p 5432` (Host OS only) OR `pg_isready -h autoheal-postgres -p 5432` (Bridge) | Exit code `0` (accepting connections) |

---

## 7. Emergency Disablement — Pre-Dispatch vs Post-Dispatch

### 7.1 Kill-Switch Mechanisms
AutoHeal AI implements three fail-safe emergency kill-switches:
1. **Filesystem Sentinel Interlock:**
   The controller inspects the sentinel path prior to every evaluation and actuation cycle:
   ```
   C:\WT_EDI\AutoHeal-AI\AutoHealAI\run\RECOVERY_EMERGENCY_DISABLE
   ```
   If this file exists, all execution is immediately halted.
2. **Environment Variable Interlock:**
   ```bash
   AUTOHEAL_RECOVERY_ENABLED=false
   ```
   If unset or set to `false`, the controller operates strictly in read-only observation mode.
3. **Dynamic API Kill Switch:**
   ```http
   POST /api/v1/recovery/emergency-stop
   Authorization: Bearer <master-admin-token>
   ```

### 7.2 Pre-Dispatch Cancellation vs Post-Dispatch Uncertainty
Previous blueprints guaranteed that in-flight commands would be cancelled via `SIGKILL`. In reality, once an actuation command has been transmitted to an external daemon (such as the Docker daemon over named pipe or Unix socket), **cancellation cannot be guaranteed by killing the controller thread**.

The emergency stop mechanism strictly distinguishes between the two operational phases:
- **Pre-Dispatch Phase (Guaranteed Cancellation):**
  If emergency disablement is triggered before the actuator transmits the command to the external daemon:
  1. The pending actuation is cancelled immediately.
  2. All outstanding approval challenges are revoked.
  3. The incident state transitions to `EMERGENCY_ABORTED`.
  4. Zero network or daemon requests are dispatched.
- **Post-Dispatch Phase (External Daemon Uncertainty):**
  If the command has already been accepted by the Docker daemon:
  1. The controller terminates its client monitoring connection.
  2. The controller marks the incident state as `DISPATCHED_UNCERTAIN`.
  3. The controller records an emergency audit event noting unconfirmed external execution.
  4. The controller enters a **cluster-wide lockdown** and raises a critical PagerDuty incident requiring human operators to verify the physical host container state.

---

## 8. Audit Ledger Canonicalization & External Integrity

### 8.1 Immutability Reality Check
A local append-only `.jsonl` file on a filesystem (`experiments/audit/recovery_audit.jsonl`) is **not inherently immutable**. Any process with write permissions on the host can modify, truncate, or rewrite prior lines. 

### 8.2 Canonicalization Specification (RFC 8785 JCS)
To achieve true tamper-evidence, every audit record hash must use strict JSON canonicalization (RFC 8785 JSON Canonicalization Scheme):
$$\text{Record Hash}_i = \text{SHA-256}(\text{JCS}(\text{Record Content}_i) \parallel \text{Record Hash}_{i-1})$$
Canonicalization guarantees:
- Lexicographically sorted JSON keys.
- Uniform UTF-8 encoding without byte-order marks.
- Deterministic whitespace elimination (no extraneous indentation or spacing).
- Deterministic IEEE 754 floating-point formatting.

### 8.3 External Tamper-Evident Anchoring
To prevent undetectable log rewriting on the local host, the controller must support external integrity anchoring:
1. **Periodic Checkpoint Anchoring:** At regular intervals (e.g. every 10 audit records or 10 minutes), the current `Record Hash` is cryptographically transmitted to an external immutable destination (e.g. append-only remote syslog server, AWS S3 Object Lock in WORM compliance mode, or RFC 3161 cryptographic timestamping service).
2. **Verification Tooling:** An offline verification utility recalculates the hash chain and cross-references it with external checkpoint anchors to detect any local line modification, deletion, or insertion.

---

## 9. Data Contracts & Python Interfaces (Specification Only)

Below are the normative data contracts and interfaces for Phase 6.3 implementation. **These interfaces are non-functional declarations and contain zero live execution logic:**

```python
"""Phase 6.3 Autonomous Remediation Data Contracts (Specification Only)."""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
import datetime
from typing import Any, Dict, List, Optional


class RemediationActionType(str, Enum):
    """Permissible recovery action taxonomy aligned with Phase 6.1 ActionRegistry."""
    NOOP_MONITOR = "NOOP_MONITOR"
    RESTART_CONTAINER = "RESTART_CONTAINER"
    FLUSH_CONNECTION_POOL = "FLUSH_CONNECTION_POOL"
    CIRCUIT_BREAKER_ISOLATION = "CIRCUIT_BREAKER_ISOLATION"
    RELOAD_CONFIGURATION = "RELOAD_CONFIGURATION"
    
    # Explicitly unsupported in Phase 6.3 (Strictly prohibited / fail-closed)
    RATE_LIMIT_ADJUST = "RATE_LIMIT_ADJUST"  # Unsupported: maps to CIRCUIT_BREAKER_ISOLATION
    SCALE_REPLICAS = "SCALE_REPLICAS"        # Strictly prohibited in Phase 6.3


class ApprovalStatus(str, Enum):
    """Lifecycle states of a human approval request."""
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


@dataclass(frozen=True)
class ApprovalChallenge:
    """Controller-issued approval challenge bound to immutable remediation plan digest."""
    challenge_id: str
    incident_id: str
    plan_id: str
    plan_digest: str  # SHA-256 of canonical RemediationPlan
    issued_at_utc: str
    expires_at_utc: str  # Hard 120.0s TTL
    controller_signature: str

    def is_expired(self, current_time_utc: Optional[str] = None) -> bool:
        """Check if challenge TTL has elapsed."""
        now = datetime.datetime.fromisoformat(
            current_time_utc or datetime.datetime.now(datetime.timezone.utc).isoformat()
        )
        exp = datetime.datetime.fromisoformat(self.expires_at_utc)
        return now > exp


@dataclass(frozen=True)
class OperatorAuthorization:
    """Human operator authorization payload generated via independent IdP authn."""
    challenge_id: str
    plan_digest: str
    decision: str  # "APPROVED" or "REJECTED"
    operator_identity: str  # Verified subject/email from OIDC/mTLS
    operator_roles: List[str]
    authorized_at_utc: str
    nonce: str  # Cryptographic single-use nonce
    operator_signature: str
    rejection_reason: Optional[str] = None


@dataclass
class RemediationPlan:
    """Structured remediation execution and verification plan."""
    plan_id: str
    incident_id: str
    target_service: str
    action_type: RemediationActionType
    action_parameters: Dict[str, Any]
    
    # Reconciled execution budgets
    actuator_timeout_seconds: float = 30.0
    startup_grace_period_seconds: float = 10.0
    active_health_timeout_seconds: float = 15.0
    verification_window_seconds: float = 30.0
    lifecycle_timeout_seconds: float = 100.0
    
    compensation_plan: Optional[CompensationPlan] = None
    pre_action_snapshot: Optional[PreActionSnapshot] = None


@dataclass
class PreActionSnapshot:
    """Container inspection snapshot strictly excluding raw credentials and secrets."""
    snapshot_id: str
    target_service: str
    container_id: str
    image_digest: str
    network_bindings: List[str]
    volume_mounts: List[str]
    sanitized_env_keys: List[str]  # Keys only; values redacted
    captured_at_utc: str


@dataclass
class CompensationPlan:
    """Action-specific compensation and quarantine specification."""
    target_service: str
    reversibility_class: str  # "NON_REVERSIBLE", "PARTIALLY_REVERSIBLE", "FULLY_REVERSIBLE"
    compensation_action: Optional[RemediationActionType]
    quarantine_freeze_seconds: float = 600.0
    timeout_seconds: float = 30.0


@dataclass
class RemediationExecutionResult:
    """Result of an authorized remediation execution cycle."""
    execution_id: str
    incident_id: str
    action_type: RemediationActionType
    target_service: str
    status: str  # "SUCCESS", "FAILED", "DISPATCHED_UNCERTAIN", "CANCELLED"
    exit_code: int
    duration_seconds: float
    stdout: str
    stderr: str
    error_message: Optional[str] = None
    infrastructure_mutated: bool = False
```

---

## 10. Sequence Diagrams

### 10.1 Happy Path: Incident Detection, Separated HITL Approval & Verified Remediation

```mermaid
sequenceDiagram
    autonumber
    participant T as Prometheus & Tempo
    participant C as AutoHeal Controller
    participant M as Phase 5 ML Pipeline
    participant P as Policy Engine
    participant I as Enterprise IdP (OIDC)
    participant H as Human Operator
    participant A as Container Actuator
    participant V as Verification Subsystem
    participant L as Audit Ledger

    T->>C: Ingest Live 5s Window (Staleness <= 15s)
    C->>M: Multi-Model Inference (Task A, Task B, Task C)
    M-->>C: is_anomaly=True, fault=DATABASE_UNAVAILABLE (0.99), root_cause=postgres
    C->>P: Evaluate Action Compatibility & Cooldowns
    P-->>C: Proposal APPROVED: RESTART_CONTAINER (postgres)
    C->>C: Generate RemediationPlan & Compute Plan Digest
    C->>H: Issue ApprovalChallenge (chal_id, plan_digest, 120s TTL)
    H->>I: Authenticate via Enterprise IdP (MFA/mTLS)
    I-->>H: Identity Verified (alice@ops.corp, role: ops.admin)
    H->>C: Submit OperatorAuthorization (chal_id, plan_digest, nonce, signed)
    C->>C: Verify Plan Digest Match & Check-and-Set Replay Nonce
    C->>L: Append ACTION_AUTHORIZED Record (RFC 8785 Canonicalized)
    C->>C: Check Pre-Dispatch Sentinel Interlock (Passed)
    C->>A: Dispatch Abstract Action: Restart postgres (30s Budget)
    A-->>C: Action Completed (Exit 0, 4.2s)
    C->>V: Enter Startup Grace Period (10.0s — Probes Suppressed)
    V-->>C: Grace Period Elapsed
    C->>V: Active Health Probing: pg_isready on Bridge (15.0s Budget)
    V-->>C: Health Probe OK (Exit 0)
    C->>V: Telemetry Symptom Clearance Window (30.0s Budget)
    T->>V: Traffic Present (req_rate > 0) AND 5xx = 0 AND Errors = 0
    V-->>C: Symptoms Cleared & Verified
    C->>C: Transition State to RESOLVED
    C->>L: Append INCIDENT_RESOLVED (RESOLVED_BY_REMEDIATION)
```

### 10.2 Timeout & Unattended Escalation Flow

```mermaid
sequenceDiagram
    autonumber
    participant C as AutoHeal Controller
    participant H as Human Operator
    participant P as PagerDuty On-Call
    participant L as Audit Ledger

    C->>H: Dispatch ApprovalChallenge (TTL: 120.0s, plan_digest)
    Note over C,H: 120.0 Seconds Elapse with Zero Signed Authorization...
    C->>C: Detect Challenge Expiration (is_expired == True)
    C->>C: Transition State to ESCALATED_UNATTENDED
    C->>C: Permanently Abort Proposal (Zero Actuation Dispatched)
    C->>L: Append APPROVAL_EXPIRED & ESCALATED Record
    C->>P: Trigger Critical PagerDuty Alert (Unattended Outage)
```

### 10.3 Post-Action Verification Failure & Service Quarantine Flow

```mermaid
sequenceDiagram
    autonumber
    participant C as AutoHeal Controller
    participant A as Container Actuator
    participant V as Verification Subsystem
    participant Q as Quarantine Subsystem
    participant P as PagerDuty On-Call
    participant L as Audit Ledger

    C->>A: Dispatch Authorized Action (Restart web-service)
    A-->>C: Command Completed (Exit 0)
    C->>V: Startup Grace Period (10s) -> Active Probes (15s)
    V-->>C: Probe FAILED (Spring Boot /actuator/health != UP)
    C->>C: Trigger Action-Specific Compensation Logic
    Note over C,Q: Container Restart is Non-Reversible! Naive rollback impossible.
    C->>Q: Apply Extended Service Quarantine (600s Automated Freeze)
    C->>A: Apply Gateway Circuit Breaker Isolation to Defend Cluster
    C->>L: Append ACTION_FAILED_QUARANTINED Record
    C->>P: Escalate Critical Unrecoverable Outage to On-Call Engineer
```

---

## 11. Comprehensive Threat & Risk Analysis (FMEA / STRIDE)

| Threat ID | Threat Vector | STRIDE Category | Severity | Failure Mode & Potential Impact | Concrete Architectural Mitigation Controls |
| :---: | :--- | :---: | :---: | :--- | :--- |
| **TH-01** | **Actuation Thrashing & Flap Storms** | Denial of Service | **CRITICAL** | Continuous restart loops triggered by transient spikes, destroying cluster availability. | 1. 300s service cooldown.<br>2. 120s cluster cooldown.<br>3. Hard cap of max 2 actions per incident.<br>4. Max 3 mutations per hour cluster-wide. |
| **TH-02** | **Approval Token Conflation & Replay** | Tampering / Elevation of Privilege | **CRITICAL** | Adversary reuses expired token or captures challenge to forge approval. | 1. Separation of controller challenge from operator authn.<br>2. Cryptographic binding to complete plan digest.<br>3. Atomic single-use nonce cache.<br>4. Hard 120s TTL verification. |
| **TH-03** | **Stale or Missing Telemetry Execution** | Information Disclosure / Integrity | **HIGH** | Controller acts on delayed metrics or treats missing telemetry as zero errors. | 1. Max staleness ceiling (15.0s).<br>2. Fail-closed handling: missing metrics never default to 0.0.<br>3. Traffic-aware verification requires active request volume. |
| **TH-04** | **Post-Dispatch Daemon Uncertainty** | Integrity / Reliability | **CRITICAL** | Emergency kill switch triggered after Docker daemon accepts restart command. | 1. Clear boundary: pre-dispatch guaranteed abort vs post-dispatch uncertainty.<br>2. Mark state `DISPATCHED_UNCERTAIN`.<br>3. Cluster lockdown and immediate human escalation. |
| **TH-05** | **Naive Rollback Destroys State** | Denial of Service | **CRITICAL** | Attempting to "roll back" a non-reversible container restart creates secondary crash loops. | 1. Action-specific reversibility matrix.<br>2. Replace rollback with service quarantine (600s freeze) and gateway isolation.<br>3. Immediate PagerDuty escalation. |
| **TH-06** | **Credential Exposure in Snapshots** | Information Disclosure | **CRITICAL** | Archiving raw container environment variables exposes database credentials and API keys in audit logs. | 1. Raw environment variables strictly excluded from snapshots.<br>2. Recursive secret scrubbing regex (`SECRET_KEY_REGEX`).<br>3. Only archive non-sensitive keys and configuration hashes. |
| **TH-07** | **Local Audit Log Tampering** | Repudiation | **HIGH** | Attacker or rogue script modifies local JSONL log to conceal unauthorized actuation. | 1. RFC 8785 JSON Canonicalization Scheme (JCS) hash chaining.<br>2. External periodic checkpoint anchoring to remote WORM storage / SIEM.<br>3. Offline verification tooling. |

---

## 12. Verification & Phase 6.3 Gate Sign-Off Checklist

Prior to authorizing any future Phase 6.3 implementation, the following architectural invariants must be formally reviewed and signed off by the engineering review board. Every item is cross-referenced to empirical evidence from Phase 6.2:

- [x] **Boundary Isolation Verified:** Document contains zero runnable shell commands or active Docker mutation scripts. Command strings replaced with abstract interfaces.
- [x] **Phase 5 Model Artifacts & Algorithms Grounded:**
  - Anomaly Detector: `IsolationForest` (`models/anomaly_detection/v1.0.0/model.joblib`, SHA-256: `6e7c154f31ef96ddab934996cb0410abdbe0afb7d1938bd0a7270da14eaf078d`).
  - Fault Classifier: `RandomForestClassifier` (`models/fault_classification/v1.0.0/model.joblib`, SHA-256: `721dc97864b89c0ced6b183f16ae919f3ec1249060b0eb83947f4e0125e9af43`). Supported classes: `NORMAL`, `DATABASE_UNAVAILABLE`, `SERVICE_CRASH`.
  - Root-Cause Ranker: `RandomForestClassifier` (`models/root_cause_ranking/v1.0.0/model.joblib`, SHA-256: `c684f53b92db89fdca5530d77be890d8ef423a9e954e51e4a527a188ef6d139d`). Evaluates 4 candidate services.
- [x] **Phase 6.2 Task Scopes Reconciled:**
  - Task A Reconciliation: Verified on approved 100-episode scope (80.84% accuracy, 0.7709 F1 score) vs all-scenario 140 episodes (74.44% accuracy, 0.6683 F1 score). Reference: [`docs/phase_6_2_shadow_mode_integration_report.md#1-task-a--anomaly-detection-reconciliation`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/docs/phase_6_2_shadow_mode_integration_report.md).
  - Task B Reconciliation: Verified on approved 80-episode scope (97.07% accuracy across 3 classes); unsupported traffic bursts safely mapped to `NORMAL`. Reference: [`docs/phase_6_2_shadow_mode_integration_report.md#2-task-b--multiclass-fault-classification-reconciliation`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/docs/phase_6_2_shadow_mode_integration_report.md).
  - Task C Reconciliation: Verified on approved 60-episode scope (273 incident windows: 73.26% Top-1 accuracy; 233 active fault windows: 85.84% Top-1 accuracy; 293 windows all-scenario including traffic: 68.26%). Reference: [`docs/phase_6_2_shadow_mode_integration_report.md#3-task-c--candidate-root-cause-ranking-reconciliation`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/docs/phase_6_2_shadow_mode_integration_report.md).
  - Serving-Time Feature Parity: All 23 features verified exact parity against training schema. Reference: [`docs/phase_6_2_shadow_mode_integration_report.md#63-live-versus-training-feature-parity-verification`](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/docs/phase_6_2_shadow_mode_integration_report.md).
- [ ] **HITL Separated Approval Infrastructure:** **NOT VERIFIED — BLOCKED PENDING IMPLEMENTATION.** Requires enterprise IdP OIDC integration, detached operator signing client, and distributed/local replay cache.
- [ ] **RFC 8785 Canonical Audit Chaining & WORM Anchoring:** **NOT VERIFIED — BLOCKED PENDING IMPLEMENTATION.** Current audit logger uses local file append; canonicalizer and external WORM anchor client not yet implemented.
- [ ] **Pre-Dispatch Interlock & Post-Dispatch Uncertainty Handling:** **NOT VERIFIED — BLOCKED PENDING IMPLEMENTATION.** Requires building actuator interface wrapper with pre-dispatch check and post-dispatch uncertainty state machine.
- [x] **Action-Specific Reversibility & Compensation Matrix:** Architecture updated to eliminate naive rollback; service quarantine defined.
- [x] **Reconciled Lifecycle Execution Budgets:** Budgets reconciled ($T_{\text{actuator}}=30\text{s}$, $T_{\text{grace}}=10\text{s}$, $T_{\text{probe}}=15\text{s}$, $T_{\text{clearance}}=30\text{s}$, total $100\text{s}$).
- [x] **Fail-Closed Telemetry & Network Vantage Points Defined:** Explicit traffic-awareness and container bridge vs host network probe endpoints specified.

---

### Architectural Gate Status

**Phase 6.3 Gate Status:** **PROVISIONAL SPECIFICATION — NOT ACCEPTED FOR LIVE IMPLEMENTATION**  
**Remediation Actuation Status:** **STRICTLY PROHIBITED — ZERO LIVE RECOVERY ACTIONS AUTHORIZED**

The architecture remains provisional with three critical safety prerequisites explicitly marked as blocking open items (HITL separated authorization infrastructure, canonical audit WORM anchoring, and pre-dispatch actuator wrappers). **Phase 6.3 remains planning-only and no live recovery is authorized.**
