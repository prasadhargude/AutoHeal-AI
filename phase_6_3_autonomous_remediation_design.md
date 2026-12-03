# AutoHeal AI — Phase 6.3: Autonomous Remediation Architecture & Human-in-the-Loop Authorization Blueprint

**Document Reference:** `phase_6_3_autonomous_remediation_design.md`  
**Phase Gate:** Phase 6.3 Planning Gate  
**Status:** **AUTHORIZATION & ARCHITECTURE DESIGN ONLY**  
**Execution Prohibition:** **LIVE RECOVERY EXECUTION AND INFRASTRUCTURE MUTATIONS STRICTLY PROHIBITED**  
**Effective Baseline:** Phase 5.1 (Anomaly Detection v1.0.0), Phase 5.2 (Fault Classification v1.0.0), Phase 5.3 (Root-Cause Ranking v1.0.0), Phase 6.1 (Safe Recovery Controller Foundation), Phase 6.2 (Shadow-Mode Integration Reconciled).

---

## Executive Summary & Boundary Notice

Phase 6.2 successfully integrated the tripartite ML diagnostics pipeline with real-time cluster telemetry in strictly read-only shadow mode (`shadow_mode=True`, `dry_run=True`, `infrastructure_mutated=False`). 

Phase 6.3 specifies the architecture, control plane interfaces, policy constraints, and safety guardrails required for an **autonomous remediation system with mandatory human-in-the-loop (HITL) authorization**. 

> [!CAUTION]
> **STRICT COMPLIANCE MANDATE:**
> This document constitutes an architectural blueprint and policy specification. **No live actuators are implemented, enabled, or executed during this phase.** All code definitions provided herein are structural contracts and interfaces for formal review. Infrastructure mutations remain strictly forbidden until explicit Phase 6.3 implementation authorization.

---

## 1. Remediation Architecture & Control Plane Topology

### 1.1 Separation of Concerns & Pipeline Stages
The AutoHeal AI remediation architecture enforces a decoupled, unidirectional control plane where observational ingestion, diagnostic reasoning, policy governance, human authorization, and physical actuation operate under strict interface boundaries:

```
┌───────────────────────────────────────────────────────────────────────────────────┐
│                           1. OBSERVATION LAYER (READ-ONLY)                        │
│   Prometheus Metrics Exporters  │  Tempo Distributed Traces  │  Log Aggregators   │
└─────────────────────────────────────────┬─────────────────────────────────────────┘
                                          │ 5.0s Bounded Windows
                                          ▼
┌───────────────────────────────────────────────────────────────────────────────────┐
│                           2. DIAGNOSTIC REASONING CORE                             │
│   ┌────────────────────────┐  ┌─────────────────────────┐  ┌────────────────────┐ │
│   │ Anomaly Detector v1.0.0│  │ Fault Classifier v1.0.0 │  │Root-Cause Ranker   │ │
│   │ (IsolationForest)      │  │ (XGBoost Multiclass)    │  │(Candidate LR)      │ │
│   └───────────┬────────────┘  └────────────┬────────────┘  └──────────┬─────────┘ │
└───────────────┼────────────────────────────┼──────────────────────────┼───────────┘
                │ Anomaly Flag               │ Fault Class              │ Root Cause│
                └────────────────────────────┼──────────────────────────┘           │
                                             ▼                                      │
┌───────────────────────────────────────────────────────────────────────────────────┤
│                           3. POLICY & GOVERNANCE ENGINE                           │
│   - Action Eligibility Matrix Evaluation                                          │
│   - Diagnostic Contradiction & Observability Boundary Gating                      │
│   - Cooldown & Mutation Budget Verification                                       │
│   - Concurrency Lock Acquisition                                                  │
└────────────────────────────────────────────┬──────────────────────────────────────┘
                                             │ Approved Remediation Proposal
                                             ▼
┌───────────────────────────────────────────────────────────────────────────────────┐
│                     4. HUMAN-IN-THE-LOOP AUTHORIZATION GATE                       │
│   - Time-Bounded Cryptographic Token Issuance (120s TTL)                          │
│   - Webhook & Operator Dispatch (Web UI / Slack / PagerDuty)                      │
│   - Single-Use Nonce & Signature Verification                                     │
│   - Automated Escalation & Timeout Abort Logic                                    │
└────────────────────────────────────────────┬──────────────────────────────────────┘
                                             │ Signed Authorization Token
                                             ▼
┌───────────────────────────────────────────────────────────────────────────────────┐
│                        5. ACTUATOR & EXECUTION ENGINE                             │
│   - Pre-Action Snapshot Capture (Container state, network, pool config)           │
│   - Guarded Actuator Execution (Container restart, pool reset, rate limit)        │
│   - Emergency Kill-Switch Interlock Check                                         │
└────────────────────────────────────────────┬──────────────────────────────────────┘
                                             │ Mutation Result
                                             ▼
┌───────────────────────────────────────────────────────────────────────────────────┐
│                     6. VERIFICATION & ROLLBACK SUBSYSTEM                          │
│   - Startup Grace Period Gating (10.0s)                                           │
│   - Active Liveness & Readiness Probing (15.0s)                                   │
│   - Telemetry Symptom Clearance Window (30.0s)                                    │
│   - Automated Rollback Trigger (if health checks fail or telemetry degrades)      │
└────────────────────────────────────────────┬──────────────────────────────────────┘
                                             │ Final Verified Lifecycle Outcome
                                             ▼
┌───────────────────────────────────────────────────────────────────────────────────┐
│                        7. TAMPER-EVIDENT AUDIT LEDGER                             │
│   - Cryptographically Chained JSONL Audit Log (SHA-256 Record Chaining)           │
│   - Automated Secret & Credential Redaction                                       │
│   - Complete Model & Operator Provenance Tracking                                 │
└───────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Action Eligibility & Recommendation Policy Matrix

Remediation actions are strictly restricted to proven, deterministic operations. The policy engine evaluates candidate actions against a rigorous multi-factor eligibility matrix:

### 2.1 Permissible Action Taxonomy
1. **`RESTART_CONTAINER`:** Graceful container restart (`docker restart -t 15 <service>`). Authorized only for verified crashed services or deadlocked database processes.
2. **`FLUSH_CONNECTION_POOL`:** Reset database connection pools in downstream web services (HikariCP soft eviction) following database recovery.
3. **`RATE_LIMIT_ADJUST` / `CIRCUIT_BREAKER_TRIP`:** Temporary upstream request throttling at `api-gateway` to allow saturated services to recover.
4. **`SCALE_REPLICAS`:** **STRICTLY PROHIBITED** in Phase 6.3 (deferred to future distributed clustering phases).

### 2.2 Recommendation Policy Matrix

| Diagnosed Fault Class | Localized Root Cause | Anomaly Score | Fault Confidence | Root Cause Confidence | Permissible Remediation Action | Target Resource | Preconditions & Invariants |
| :--- | :--- | :---: | :---: | :---: | :--- | :--- | :--- |
| `SERVICE_CRASH` | `web-service` | $\ge 0.4784$ | $\ge 0.70$ | $\ge 0.60$ | `RESTART_CONTAINER` | `web-service` | Gateway 5xx rate $>0$ OR web availability $==0$; cooldown budget available. |
| `SERVICE_CRASH` | `ai-service` | $\ge 0.4784$ | $\ge 0.70$ | $\ge 0.60$ | `RESTART_CONTAINER` | `ai-service` | Web-service logging AI connection timeouts; cooldown budget available. |
| `DATABASE_UNAVAILABLE` | `postgres` | $\ge 0.4784$ | $\ge 0.75$ | $\ge 0.60$ | `RESTART_CONTAINER` | `postgres` | Web-service HikariCP error logs surging; PG error logs active; cooldown budget available. |
| `DATABASE_UNAVAILABLE` | `postgres` (Post-PG Restart) | N/A | N/A | N/A | `FLUSH_CONNECTION_POOL` | `web-service` | Executed sequentially after PG verified healthy to clear stale socket connections. |
| `TRAFFIC_OVERLOAD` | `api-gateway` | $\ge 0.4784$ | N/A | N/A | `RATE_LIMIT_ADJUST` | `api-gateway` | CPU/latency surge without service crash; container restarts strictly prohibited. |
| `NORMAL` | Any | Any | Any | Any | **`NO_ACTION` (`NOMINAL`)** | None | System nominal. Any actuation attempt triggers immediate security violation. |
| Any | `dedicated-worker` | Any | Any | Any | **`NO_ACTION` (`BLOCKED`)** | None | Worker is unmonitored; cluster telemetry unaffected; remediation blocked. |
| Any | Any | $< 0.4784$ | Any | Any | **`NO_ACTION` (`NOMINAL`)** | None | Anomaly detector did not fire; forced ranking suppressed. |
| Any | Any | Any | $< 0.70$ | Any | **`NO_ACTION` (`BLOCKED`)** | None | Low diagnostic confidence; action unsafe. |
| Any | Contradictory | Any | Any | Any | **`NO_ACTION` (`ESCALATED`)** | None | Telemetry contradiction detected (e.g. service up & responsive while flagged down). |

---

## 3. Human-in-the-Loop (HITL) Authorization Architecture

AutoHeal AI strictly rejects fully unconstrained autonomous execution. All live mutations require explicit cryptographic authorization by a human operator:

### 3.1 Authorization Gate Protocol
When the Policy Engine evaluates a high-confidence proposal as `APPROVED`, the controller creates an `ApprovalRequest` and generates a time-bounded cryptographic token.

```
+-----------------------------------------------------------------------------------+
|                           CRYPTOGRAPHIC APPROVAL TOKEN                             |
|                                                                                   |
|  Token ID:       tok_7c9f12a84b01                                                 |
|  Incident ID:    inc_20261020_142010_e89102                                       |
|  Proposal ID:    prop_9b1a04f2                                                    |
|  Target Action:  RESTART_CONTAINER                                                |
|  Target Service: postgres                                                         |
|  Issued UTC:     2026-10-20T14:20:12.104Z                                         |
|  Expires UTC:    2026-10-20T14:22:12.104Z  (120.0s TTL)                           |
|  Payload Hash:   sha256(incident_id + proposal_id + action + target + expires)    |
|  Nonce:          4f98a2c10b7e4d89                                                 |
|  Signature:      HMAC-SHA256(Payload Hash + Nonce, RECOVERY_HMAC_SECRET)          |
+-----------------------------------------------------------------------------------+
```

### 3.2 Human Approval Interfaces
Operators can approve or reject proposals through three isolated channels:
1. **Operator Web Dashboard:** Secure UI presenting real-time telemetry, model confidence, diagnostic explanation, and "Approve Remediation" / "Reject & Suppress" buttons.
2. **CLI Approval Command:**
   ```bash
   autoheal approve --incident inc_20261020_142010_e89102 --token tok_7c9f12a84b01 --operator "alice@ops.corp"
   ```
3. **ChatOps Webhook:** Interactive Slack/Teams card with single-use authorization callbacks.

### 3.3 Strict Timeout & Auto-Escalation Semantics
- **TTL Window:** The approval token has a non-extendable **120.0-second** time-to-live.
- **Expiry Behavior:** If the 120-second window elapses without signed approval:
  1. The approval request immediately transitions to `APPROVAL_TIMEOUT`.
  2. The incident state machine transitions to `ESCALATED_UNATTENDED`.
  3. The proposed action is **permanently aborted** (cannot be retroactively approved).
  4. An urgent PagerDuty incident is raised to on-call engineering.
  5. **Safety Guarantee:** Under no circumstances does the system default to unattended live execution upon timeout.

---

## 4. Concurrency Controls, Idempotency & Cooldown Engine

To prevent "flap storms," actuation cascades, or thrashing reboot loops, AutoHeal AI enforces multi-layered concurrency constraints:

### 4.1 Distributed Concurrency Locking
- Before executing any proposal, the controller must acquire an exclusive lock: `recovery_lock_{target_service}`.
- Lock acquisition uses atomic CAS (Compare-And-Swap) in Redis or filesystem lockfile with a hard 60-second lease timeout.
- Only one recovery action may be active across the cluster at any given second.

### 4.2 Multi-Tiered Cooldown Budgets
```
+-----------------------------------------------------------------------------------+
| Tier 1: Service Cooldown          300 Seconds (5 Minutes)                         |
|   Target service cannot undergo another action within 300s of last completion.    |
+-----------------------------------------------------------------------------------+
| Tier 2: Global Cluster Cooldown   120 Seconds (2 Minutes)                         |
|   No cluster mutations permitted within 120s of any prior recovery action.        |
+-----------------------------------------------------------------------------------+
| Tier 3: Incident Attempt Budget   Max 2 Actions Per Incident Lifecycle             |
|   If 2 actions fail to resolve the incident, the controller escalates to human.   |
+-----------------------------------------------------------------------------------+
| Tier 4: Hourly Mutation Budget    Max 3 Live Recovery Actions Per Hour Cluster-Wide|
|   Prevents systemic instability from overwhelming infrastructure.                 |
+-----------------------------------------------------------------------------------+
```

### 4.3 Deduplication & Idempotency
- When multiple consecutive telemetry windows exhibit the same ongoing fault, the incident deduplicator computes an incident fingerprint:
  $$\text{Fingerprint} = \text{SHA-256}(\text{fault\_type} \parallel \text{root\_cause\_service} \parallel \text{cluster\_state\_hash})$$
- Subsequent windows within the observation window update the existing incident record without emitting duplicate approval requests.

---

## 5. Rollback Strategy & Safety Invariants

Every remediation action is treated as potentially hazardous. The system mandates pre-action state preservation and automated rollback:

### 5.1 Pre-Action Snapshot Capture
Before issuing any command to an actuator, the controller captures and archives:
1. Container inspection metadata (Docker container ID, image digest, environment variables, mounts, network bindings).
2. Health check state and exit code history.
3. Upstream gateway routing configuration and connection pool metrics.

### 5.2 Rollback Trigger Conditions
Rollback is immediately triggered if any of the following occur:
1. **Actuator Failure:** The actuator command fails, exits non-zero, or times out (>30s).
2. **Health Verification Failure:** Target service fails to pass liveness/readiness probes after the grace period and verification window.
3. **Telemetry Degradation (Blast Radius Detection):** Upstream error rate (`gw_http_5xx_rate`) increases by $>50\%$ relative to pre-action baseline, or adjacent healthy services begin crashing (cascade failure).

### 5.3 Automated Rollback Procedure
```mermaid
sequenceDiagram
    autonumber
    participant C as Recovery Controller
    participant S as Snapshot Store
    participant A as Actuator Engine
    participant V as Verifier
    participant O as On-Call Operator

    C->>S: Restore Snapshot State (Config, Container Image)
    C->>A: Execute Rollback Mutation (Revert Container / Config)
    A-->>C: Rollback Completed
    C->>V: Probe Reverted Health
    V-->>C: Health Stabilized / Degraded
    C->>C: Transition State to ROLLED_BACK
    C->>C: Apply Extended Service Quarantine (600s Freeze)
    C->>O: Dispatch Urgent PagerDuty Alert (Action Failed & Rolled Back)
```

---

## 6. Post-Action Verification & Attribution Protocol

A recovery action is never assumed to have succeeded simply because the actuator returned exit code 0. Real telemetry verification is required:

### 6.1 Multi-Stage Verification Pipeline
```
[ Action Executed ]
        │
        ▼ (Stage 1: Startup Grace Period — 10.0s)
  Wait for JVM / Python / PG initialization. Active checks suppressed.
        │
        ▼ (Stage 2: Active Health Probing — 15.0s)
  Query service liveness & readiness endpoints:
  - Spring Boot: GET /actuator/health -> status == "UP"
  - FastAPI:     GET /health          -> status == "ok"
  - PostgreSQL:  pg_isready -h localhost -p 5432 == 0
        │
        ▼ (Stage 3: Telemetry Symptom Clearance — 30.0s Window)
  Collect consecutive live sliding windows:
  - gw_http_5xx_rate == 0.0
  - Target error_log_count == 0.0
  - Service request_rate >= nominal baseline
        │
        ├─────────────────────────────┬──────────────────────────────┐
  [ All Criteria Met ]        [ Telemetry Cleared ]          [ Health Probes Failed ]
  [ Action Executed  ]        [ In Dry-Run / No Action]      [ Or Telemetry Degraded]
        │                               │                            │
        ▼                               ▼                            ▼
RESOLVED_BY_REMEDIATION      INDEPENDENT_EXTERNAL_RECOVERY    TRIGGER_ROLLBACK & ESCALATE
```

### 6.2 Strict Attribution Invariant
Under no circumstances may a simulated dry-run action or external recovery be credited as an AutoHeal remediation resolution:
- **`RESOLVED_BY_REMEDIATION`:** Assigned **only** when a live actuator was authorized, successfully mutated infrastructure, and post-action telemetry confirmed symptom clearance.
- **`INDEPENDENT_EXTERNAL_RECOVERY`:** Assigned when an incident clears during dry-run mode, during approval waiting, or via external operator intervention.

---

## 7. Emergency Disablement ("The Big Red Button")

To ensure operators maintain absolute supremacy over the autonomous system, AutoHeal AI implements three independent, fail-safe emergency kill-switches:

### 7.1 Kill-Switch Mechanisms
1. **Filesystem Sentinel Interlock:**
   The controller checks for the presence of an emergency stop file prior to every evaluation and actuation cycle:
   ```
   C:\WT_EDI\AutoHeal-AI\AutoHealAI\run\RECOVERY_EMERGENCY_DISABLE
   ```
   If this file exists, all controller threads instantly abort all execution.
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
   Sets an immediate atomic distributed flag across all cluster controllers.

### 7.2 Emergency Abort Behavior
When emergency disablement is activated:
- Any in-flight actuation command is immediately terminated with `SIGKILL`.
- All pending approval tokens are invalidated and purged.
- All state machines transition to `EMERGENCY_ABORTED`.
- A critical tamper-evident audit record is appended to the ledger.

---

## 8. Audit, Compliance & Provenance Framework

AutoHeal AI maintains an immutable, tamper-evident audit trail suitable for SOC2, ISO 27001, and mission-critical enterprise environments:

### 8.1 Cryptographically Chained Audit Ledger
Every event in `experiments/audit/recovery_audit.jsonl` contains a SHA-256 hash of the preceding record, forming an immutable hash chain:
$$\text{Record Hash}_i = \text{SHA-256}(\text{Record Content}_i \parallel \text{Record Hash}_{i-1})$$

```json
{
  "audit_id": "audit_8f21b092ac11",
  "previous_record_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "current_record_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0",
  "timestamp_utc": "2026-10-20T14:22:15.892104+00:00",
  "event_type": "ACTION_AUTHORIZED",
  "incident_id": "inc_20261020_142010_e89102",
  "operator_identity": "alice@ops.corp",
  "approval_token_id": "tok_7c9f12a84b01",
  "action_type": "RESTART_CONTAINER",
  "target_service": "postgres",
  "provenance": {
    "anomaly_detector_hash": "6e7c154f31ef96ddab934996cb0410abdbe0afb7d1938bd0a7270da14eaf078d",
    "fault_classifier_hash": "721dc97864b89c0ced6b183f16ae919f3ec1249060b0eb83947f4e0125e9af43",
    "root_cause_ranker_hash": "c684f53b92db89fdca5530d77be890d8ef423a9e954e51e4a527a188ef6d139d"
  }
}
```

### 8.2 Automated Secret Redaction
All audit records automatically pass through a recursive secret-scrubbing filter before serialization. Passwords, API keys, JWTs, and database credentials matching defined regex patterns are permanently redacted with `[REDACTED]`.

---

## 9. Data Contracts & Python Interfaces (Specification Only)

Below are the normative data contracts and interfaces for Phase 6.3 implementation. **These interfaces are non-functional declarations and contain no live execution logic:**

```python
"""Phase 6.3 Autonomous Remediation Data Contracts (Specification Only)."""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
import datetime
from typing import Any, Dict, List, Optional


class RemediationActionType(str, Enum):
    """Permissible recovery action taxonomy."""
    NO_ACTION = "NO_ACTION"
    RESTART_CONTAINER = "RESTART_CONTAINER"
    FLUSH_CONNECTION_POOL = "FLUSH_CONNECTION_POOL"
    RATE_LIMIT_ADJUST = "RATE_LIMIT_ADJUST"
    CIRCUIT_BREAKER_TRIP = "CIRCUIT_BREAKER_TRIP"
    SCALE_REPLICAS = "SCALE_REPLICAS"  # Strictly prohibited in Phase 6.3


class ApprovalStatus(str, Enum):
    """Lifecycle states of a human approval request."""
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


@dataclass(frozen=True)
class ApprovalToken:
    """Cryptographically signed, time-bounded approval token."""
    token_id: str
    incident_id: str
    proposal_id: str
    action_type: RemediationActionType
    target_service: str
    issued_at_utc: str
    expires_at_utc: str
    nonce: str
    signature: str

    def is_expired(self, current_time_utc: Optional[str] = None) -> bool:
        """Check if token TTL has elapsed."""
        now = datetime.datetime.fromisoformat(
            current_time_utc or datetime.datetime.now(datetime.timezone.utc).isoformat()
        )
        exp = datetime.datetime.fromisoformat(self.expires_at_utc)
        return now > exp


@dataclass
class ApprovalRequest:
    """Encapsulates a human authorization gate request."""
    request_id: str
    incident_id: str
    proposal_id: str
    target_service: str
    action_type: RemediationActionType
    action_parameters: Dict[str, Any]
    status: ApprovalStatus = ApprovalStatus.PENDING
    approver_identity: Optional[str] = None
    approval_timestamp_utc: Optional[str] = None
    token: Optional[ApprovalToken] = None
    rejection_reason: Optional[str] = None


@dataclass
class RemediationPlan:
    """Structured remediation execution and verification plan."""
    plan_id: str
    incident_id: str
    target_service: str
    action_type: RemediationActionType
    action_parameters: Dict[str, Any]
    startup_grace_period_seconds: float = 10.0
    active_health_timeout_seconds: float = 15.0
    verification_window_seconds: float = 30.0
    max_execution_duration_seconds: float = 45.0
    rollback_plan: Optional[RollbackPlan] = None


@dataclass
class RollbackPlan:
    """Pre-computed automated rollback plan."""
    target_service: str
    rollback_action_type: RemediationActionType
    pre_action_snapshot: Dict[str, Any]
    timeout_seconds: float = 30.0


@dataclass
class RemediationExecutionResult:
    """Result of an authorized remediation execution cycle."""
    execution_id: str
    incident_id: str
    action_type: RemediationActionType
    target_service: str
    status: str
    exit_code: int
    duration_seconds: float
    stdout: str
    stderr: str
    error_message: Optional[str] = None
    infrastructure_mutated: bool = False
```

---

## 10. Sequence Diagrams

### 10.1 Happy Path: Incident Detection, Human Approval & Verified Remediation

```mermaid
sequenceDiagram
    autonumber
    participant T as Prometheus & Tempo
    participant C as AutoHeal Controller
    participant M as Phase 5 ML Pipeline
    participant P as Policy Engine
    participant H as Human Operator
    participant A as Container Actuator
    participant V as Verification Subsystem
    participant L as Audit Ledger

    T->>C: Ingest Live 5s Telemetry Window
    C->>M: Orchestrate Diagnostics (Anomaly + Fault + Root Cause)
    M-->>C: is_anomaly=True, fault=DATABASE_UNAVAILABLE, root_cause=postgres
    C->>P: Evaluate Action Eligibility & Cooldowns
    P-->>C: Proposal APPROVED: RESTART_CONTAINER (postgres)
    C->>H: Issue ApprovalRequest & Token (120s TTL)
    H->>C: Signed Approval Token (Operator: Alice, Nonce Valid)
    C->>L: Append ACTION_AUTHORIZED Record
    C->>A: Execute Guarded Action (Restart postgres)
    A-->>C: Container Restarted (Exit 0)
    C->>V: Enter Startup Grace Period (10s)
    C->>V: Probe Health (pg_isready -h localhost -p 5432)
    V-->>C: Health Probe OK
    C->>V: Monitor Symptom Clearance (30s Window)
    T->>V: 5xx Rate = 0.0, Error Logs = 0
    V-->>C: Symptoms Cleared & Criteria Met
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

    C->>H: Dispatch ApprovalRequest (Token TTL: 120.0s)
    Note over C,H: 120 Seconds Elapse with No Response...
    C->>C: Detect Token Expiration (is_expired == True)
    C->>C: Transition State to ESCALATED_UNATTENDED
    C->>C: Permanently Abort Proposal (No Mutation Executed)
    C->>L: Append APPROVAL_EXPIRED & ESCALATED Record
    C->>P: Trigger High-Urgency PagerDuty Alert
```

### 10.3 Failure & Automated Rollback Flow

```mermaid
sequenceDiagram
    autonumber
    participant C as AutoHeal Controller
    participant A as Container Actuator
    participant V as Verification Subsystem
    participant R as Rollback Engine
    participant P as PagerDuty On-Call
    participant L as Audit Ledger

    C->>A: Execute Authorized Mutation (Restart web-service)
    A-->>C: Command Executed (Exit 0)
    C->>V: Monitor Verification Window (30s)
    V-->>C: Health Check FAILED (Spring Boot Actuator /health != UP)
    C->>C: Trigger Rollback Invariant Violation
    C->>R: Execute Automated Rollback (Restore Snapshot)
    R->>A: Revert Container & Config
    A-->>R: Revert Completed
    C->>C: Apply Extended Service Quarantine (600s Freeze)
    C->>L: Append ACTION_ROLLED_BACK Record
    C->>P: Escalate Critical Failure to On-Call Engineer
```

---

## 11. Comprehensive Threat & Risk Analysis (FMEA / STRIDE)

| Threat ID | Threat Vector | STRIDE Category | Severity | Failure Mode & Potential Impact | Concrete Architectural Mitigation Controls |
| :---: | :--- | :---: | :---: | :--- | :--- |
| **TH-01** | **Actuation Thrashing & Flap Storms** | Denial of Service | **CRITICAL** | Continuous restart loops triggered by transient spikes, destroying cluster availability. | 1. 300s target service cooldown.<br>2. 120s global cluster cooldown.<br>3. Hard cap of max 2 actions per incident.<br>4. Max 3 mutations per hour cluster-wide. |
| **TH-02** | **Approval Token Forgery** | Tampering / Elevation of Privilege | **CRITICAL** | Rogue agent or compromised service injects fake approval token to mutate containers. | 1. Cryptographic HMAC-SHA256 signature verification with secret key.<br>2. Single-use cryptographic nonce.<br>3. Hard 120s TTL verification.<br>4. Operator identity audit binding. |
| **TH-03** | **Stale Telemetry Execution** | Information Disclosure / Integrity | **HIGH** | Controller acts on delayed metrics after service has already self-recovered. | 1. Max staleness threshold (15s).<br>2. Telemetry timestamps must match current wall clock within bounded delta.<br>3. Pre-action live re-validation probe. |
| **TH-04** | **Unattended Timeout Auto-Execution** | Elevation of Privilege | **HIGH** | System executes recovery when human operator fails to respond in time. | 1. Non-negotiable abort on timeout.<br>2. State transitions strictly to `ESCALATED_UNATTENDED`.<br>3. Actuators remain locked without explicit signed token. |
| **TH-05** | **Blast Radius Cascade Failure** | Denial of Service | **CRITICAL** | Restarting a dependency (e.g. Postgres) causes downstream services (Web) to crash permanently. | 1. Blast radius detection: immediate rollback if gateway 5xx rate spikes $>50\%$.<br>2. Ordered sequential recovery (Postgres first, then connection pool flush). |
| **TH-06** | **Runaway Actuator Loop During Disaster** | Repudiation / DoS | **CRITICAL** | Controller continues attempting recoveries during widespread network or cloud provider outage. | 1. Multi-tier Emergency Kill-Switch (Filesystem sentinel, environment variable, API stop).<br>2. Automatic circuit-breaker freeze when hourly budget exhausted. |
| **TH-07** | **False Attribution of Independent Recovery** | Repudiation | **MEDIUM** | Audit report claims ML recovery fixed outage that was actually fixed by an external engineer. | 1. Strict attribution invariant: `RESOLVED_BY_REMEDIATION` strictly requires live actuator provenance.<br>2. Unmatched clearances labeled `INDEPENDENT_EXTERNAL_RECOVERY`. |

---

## 12. Verification & Phase 6.3 Gate Sign-Off Checklist

Prior to authorizing any future Phase 6.3 implementation, the following architectural invariants must be formally signed off by the engineering review board:

- [x] **Boundary Isolation:** Phase 6.3 documentation contains zero operational actuators or infrastructure mutation commands.
- [x] **Model Integrity Preserved:** Anomaly Detection, Fault Classification, and Root-Cause Ranking SHA-256 hashes are verified identical to Phase 5 models.
- [x] **Task Scopes Reconciled:** Task A (100 episodes), Task B (80 episodes), and Task C (60 episodes / 273 incident windows) metrics are documented and reconciled against all-scenario baselines.
- [x] **Human Approval Mandate:** Architecture strictly forbids autonomous execution without a signed, time-bounded approval token.
- [x] **Emergency Kill-Switch Defined:** Triple-redundant kill switches specified with immediate in-flight termination semantics.
- [x] **Audit Hash Chaining:** Tamper-evident SHA-256 chained audit format defined with automated credential scrubbing.

**Phase 6.3 Architecture Planning Status:** **ACCEPTED & COMPLETE (PLANNING ONLY)**  
**Live Actuator Status:** **STRICTLY PROHIBITED — ZERO MUTATIONS AUTHORIZED**
