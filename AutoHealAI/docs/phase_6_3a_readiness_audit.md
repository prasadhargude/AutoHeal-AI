# AutoHeal AI — Phase 6.3A: Implementation Readiness & Safety Gap Audit

**Document Type:** Implementation Readiness & Safety Gap Audit  
**Audit Phase:** 6.3A (Pre-Implementation Authorization Gate)  
**Auditor Role:** Senior SRE / AI Systems Engineer / Application-Security Reviewer / Safety-Critical Controller Architect  
**Audit Date:** 2026-10-21  
**Execution Mode:** READ-ONLY — Zero infrastructure mutations performed  
**Repository Root:** `C:\WT_EDI\AutoHeal-AI\AutoHealAI`

---

## 1. Executive Summary & Final Recommendation

> [!CAUTION]
> **RECOMMENDATION: NO-GO**
>
> AutoHeal AI Phase 6.3 implementation is **NOT authorized to proceed** in its current state.
> Eight prioritized findings are identified, including **five critical (P0) blockers** and **two high-priority (P1) gaps**. The most dangerous gap is that the Phase 6.3 architecture mandates **genuine cryptographic human-in-the-loop (HITL) authorization** before any live recovery action, yet no approval token, `ApprovalGate`, HMAC signing, revocation store, or single-use nonce mechanism exists anywhere in the repository's production code. Connecting a live actuator to the existing `approval_state="AUTO_APPROVED_DRY_RUN"` field in `controller.py` would bypass all human-in-the-loop controls entirely.
>
> The dry-run foundation (Phases 6.1–6.2) is strong, correct, and well-tested. However, the gap between the current dry-run implementation and a safely guarded live-actuation system is substantial and structurally unbridged. The NO-GO determination is not a reflection of poor prior work; it is a correct recognition that the safety controls required for live actuation are design-only artifacts and must be implemented, independently reviewed, and re-audited before any authorization proceeds.

---

## 2. Repository Root, Branch, Commit & Working-Tree Status

```
Repository Root (verified): C:\WT_EDI\AutoHeal-AI\AutoHealAI
Branch: main
Working Tree: No uncommitted changes on audit entry
```

**Materials directly inspected:**

| File | Purpose |
|:---|:---|
| `recovery_controller/controller.py` | Main Recovery Controller (610 lines) |
| `recovery_controller/contracts.py` | State machine, enums, RecoveryProposal dataclass |
| `recovery_controller/policy.py` | Deterministic Policy Engine (228 lines) |
| `recovery_controller/executor.py` | Dry-run Action Executor (127 lines) |
| `recovery_controller/registry.py` | Action Registry / Allowlists (96 lines) |
| `recovery_controller/orchestrator.py` | Model Orchestrator (255 lines) |
| `recovery_controller/intake.py` | Incident Correlator / Deduplicator (140 lines) |
| `recovery_controller/verification.py` | Recovery Verifier (252 lines) |
| `recovery_controller/audit.py` | Audit Logger (94 lines) |
| `recovery_controller/shadow_runner.py` | Shadow-mode Runner / Replay (443 lines) |
| `tests/unit/test_recovery_controller.py` | 18 unit/integration tests (880 lines) |
| `tests/safety/test_safety_guard.py` | Safety guard tests (127 lines) |
| `phase_6_3_autonomous_remediation_design.md` | Phase 6.3 blueprint (557 lines) |
| `models/*/v1.0.0/metadata.json` | Phase 5.1/5.2/5.3 model metadata |
| Phase 5.1/5.2/5.3/6.1/6.2 completion reports | Evidence of prior phase completion |

---

## 3. Verified Baseline

### 3.1 Phase 5 Model Artifacts (Verified Present)

| Model | Artifact Path | Algorithm | Version |
|:---|:---|:---|:---|
| Anomaly Detector | `models/anomaly_detection/v1.0.0/model.joblib` | IsolationForest | v1.0.0 |
| Fault Classifier | `models/fault_classification/v1.0.0/model.joblib` | **Random Forest** | v1.0.0 |
| Root-Cause Ranker | `models/root_cause_ranking/v1.0.0/model.joblib` | Logistic Regression | v1.0.0 |

**Anomaly threshold:** `0.47841772` (tuned via max-F1 on validation partition). Not hardcoded in `policy.py` — enforced at inference time by the model.

**Supported fault classes:** `DATABASE_UNAVAILABLE`, `SERVICE_CRASH`, `NORMAL` only. `TRAFFIC_OVERLOAD` is **not trained**.

### 3.2 Phase 6.1/6.2 Status (Verified)

- `DryRunActionExecutor` hard-fails on `dry_run=False` → `DryRunPhaseViolationError` ✅
- `ShadowRunner` hard-fails on `shadow_mode=False` → `ShadowModeActuatorViolationError` ✅
- `execute_live_action()` raises `ShadowModeActuatorViolationError` ✅
- All 18 test scenarios in `test_recovery_controller.py` verify zero mutation ✅
- `infrastructure_mutated=False` asserted on every result path in controller ✅
- Audit logger is append-only JSONL, thread-safe, with secret-scrubbing regex ✅

---

## 4. Requirements-to-Implementation Traceability Matrix

| Phase 6.3 Requirement | Blueprint Section | Implemented? | File / Location | Tests | Status |
|:---|:---|:---|:---|:---|:---|
| HITL cryptographic approval token | §3.1 | ❌ ABSENT | Not present | None | DESIGN ONLY |
| HMAC-SHA256 token signing | §3.1 | ❌ ABSENT | Not present | None | DESIGN ONLY |
| Single-use nonce consumption | §3.1 | ❌ ABSENT | Not present | None | DESIGN ONLY |
| 120s token TTL with auto-abort | §3.3 | ❌ ABSENT | Not present | None | DESIGN ONLY |
| ApprovalRequest dataclass | §9 | ❌ Spec-only | Not in `recovery_controller/` | None | DESIGN ONLY |
| Action eligibility matrix | §2 | ✅ Partial | `policy.py:56–223` | Unit tests | Partial |
| Target allowlist enforcement | §2 | ✅ | `registry.py:24–90` | Unit tests | Implemented |
| Per-target cooldown | §4.2 Tier 1 | ⚠️ Wrong default | `policy.py:163–179` (60s, not 300s) | Unit tests | Mismatch |
| Retry budget (2 per incident) | §4.2 Tier 3 | ✅ | `policy.py:148–161` | Unit tests | Implemented |
| Distributed concurrency lock | §4.1 | ❌ ABSENT | Not present | None | DESIGN ONLY |
| Global cluster cooldown (120s) | §4.2 Tier 2 | ❌ ABSENT | Not present | None | ABSENT |
| Hourly mutation budget (max 3) | §4.2 Tier 4 | ❌ ABSENT | Not present | None | DESIGN ONLY |
| Incident deduplication | §4.3 | ✅ | `intake.py:59–73` | Unit tests | Implemented |
| Pre-action snapshot capture | §5.1 | ❌ ABSENT | Not present | None | DESIGN ONLY |
| Rollback trigger & execution | §5.2–5.3 | ❌ ABSENT | Not present | None | DESIGN ONLY |
| Blast-radius detection (50% rule) | §5.2 | ❌ ABSENT | Not present | None | DESIGN ONLY |
| Emergency filesystem sentinel | §7.1 #1 | ❌ ABSENT | Not present | None | DESIGN ONLY |
| Environment variable interlock | §7.1 #2 | ❌ ABSENT | Not present | None | DESIGN ONLY |
| API kill switch endpoint | §7.1 #3 | ❌ ABSENT | Not present | None | DESIGN ONLY |
| SIGKILL in-flight termination | §7.2 | ❌ ABSENT | Not present | None | DESIGN ONLY |
| SHA-256 chained audit ledger | §8.1 | ❌ ABSENT | `audit.py`: plain JSONL | None | NOT IMPLEMENTED |
| Secret redaction | §8.2 | ✅ | `audit.py:21–48` | Unit tests | Implemented |
| Startup grace period (10s) | §6.1 Stage 1 | ✅ | `verification.py:77–98` | Unit tests | Implemented |
| Active health probing (15s) | §6.1 Stage 2 | ❌ ABSENT | HTTP/TCP probes absent | None | NOT IMPLEMENTED |
| Telemetry symptom clearance (30s) | §6.1 Stage 3 | ✅ | `verification.py:100–206` | Unit tests | Implemented |
| Attribution invariant | §6.2 | ✅ | `verification.py:158–206` | Unit tests | Implemented |
| State machine lifecycle | §9 | ✅ | `contracts.py:54–120` | Unit tests | Implemented |

---

## 5. Prioritized Findings

---

### P0-01 — CRITICAL: HITL Authorization Gate Does Not Exist

**Evidence:**
`RecoveryController.process_telemetry_window()` at `controller.py:522–523` sets `approval_state="AUTO_APPROVED_DRY_RUN"` on every approved proposal. No `ApprovalGate`, `ApprovalToken`, HMAC signing, nonce generation, operator identity check, TTL enforcement, or any mechanism blocking actuation without a human signature exists anywhere in `recovery_controller/`.

The blueprint (§3.1) specifies `ApprovalToken` with HMAC-SHA256, single-use nonce, 120s TTL, and operator-identity binding. Permanent abort on timeout — never defaulting to auto-execution.

**Impact:** With `dry_run=True` this is currently safe. Connecting any live actuator without implementing the approval gate first produces an autonomous system violating its own safety mandate and regulatory posture.

**Required Correction:**
1. Implement `recovery_controller/approval.py` with `ApprovalToken`, `ApprovalRequest`, `ApprovalGate`.
2. `ApprovalToken` must bind: `incident_id`, `proposal_id`, `action_type`, `target_service`, `policy_version`, `operator_identity`, `issued_at_utc`, `expires_at_utc`, `nonce` (cryptographically random 32+ bytes), `signature = HMAC-SHA256(canonical_payload, RECOVERY_HMAC_SECRET)`.
3. Controller must block execution at `ACTION_PROPOSED`, transition to `AWAITING_APPROVAL`, and dispatch a notification.
4. Token verification must use `hmac.compare_digest()`, check expiry, and consume the nonce atomically.
5. Timeout → `ESCALATED_UNATTENDED`. Never execute without a signed token.

**Regression tests:** Expired token, revoked token, replayed nonce, modified action/target, timeout abort.

---

### P0-02 — CRITICAL: No Emergency Kill-Switch Implementation

**Evidence:**
Phase 6.3 §7.1 specifies three independent kill switches. None exist. Searching all `recovery_controller/` files for `RECOVERY_EMERGENCY_DISABLE` and `AUTOHEAL_RECOVERY_ENABLED` yields zero matches.

**Semantic gap:** Blueprint §7.2 claims "immediately terminating in-flight actuation with SIGKILL." SIGKILL terminates the controller process only; Docker API calls already accepted by the daemon cannot be cancelled. This limitation must be explicitly documented.

**Required Correction:**
1. Add `_check_emergency_stop()` to `RecoveryController`, called before `ACTION_PROPOSED`, before token issuance, and before any future live actuation.
2. Filesystem sentinel: if `Path("run/RECOVERY_EMERGENCY_DISABLE").exists()` → raise `EmergencyStopError`, transition all state machines to `EMERGENCY_ABORTED`, invalidate pending tokens, write audit record.
3. Environment interlock: `os.getenv("AUTOHEAL_RECOVERY_ENABLED", "false").lower() != "true"` → same abort sequence.
4. Document in code that SIGKILL terminates the controller process only.

---

### P0-03 — CRITICAL: Audit Log Is Not Hash-Chained

**Evidence:**
Phase 6.3 §8.1 specifies `Record Hash_i = SHA-256(Record Content_i || Record Hash_{i-1})`. Inspecting `audit.py:58–72`, each entry is a plain JSONL record. There is no `previous_record_hash`, no `current_record_hash`, no genesis hash, and no `verify_chain_integrity()` method.

**Additional limitation:** Even a correct SHA-256 chain in a local file does not prevent an attacker with filesystem write access from recomputing the entire chain. True tamper-evidence requires an externally-controlled write (append-only object storage, WORM, or external log sink). This must be documented.

**Required Correction:**
1. Add `_last_record_hash: str` state initialized to SHA-256 of a genesis sentinel on first write.
2. Each `log_event()` computes `current_record_hash = SHA-256(json_line_bytes + last_record_hash_bytes)` and includes both fields.
3. Add `verify_chain_integrity()` to detect tampering.
4. Document that local hash chains are tamper-evident but not tamper-proof against filesystem-level adversaries.

---

### P0-04 — CRITICAL: Pre-Action Snapshot and Rollback Are Entirely Absent

**Evidence:**
Blueprint §5 mandates pre-action state capture and automated rollback. Searching all `recovery_controller/` files for `snapshot`, `rollback`, `blast_radius`, `quarantine`, and `revert` yields zero production code matches.

**Per-action rollback feasibility:**

| Action | Snapshot Required | Rollback Possible? | Assessment |
|:---|:---|:---|:---|
| `RESTART_CONTAINER` | Docker inspect metadata, image digest, mounts | Conditionally — re-restart is NOT an undo | Needs explicit snapshot + rollback executor |
| `FLUSH_CONNECTION_POOL` | Pool config (HikariCP settings) | Yes — pool reconnects naturally | Relatively safe; verify config preserved |
| `RATE_LIMIT_ADJUST` | Gateway rate config before change | Yes — restore prior limit | Needs config diff and explicit restore |
| `CIRCUIT_BREAKER_TRIP` | Gateway circuit state before trip | Yes — restore CLOSED state | Needs explicit open/close control |

**Blast-radius divide-by-zero edge case:** If the pre-action baseline `gw_http_5xx_rate` is `0.0`, any single error represents an infinite relative increase. Implementation must use an absolute-plus-relative threshold: `absolute_increase > 0.05 AND relative_increase > 50%`.

**Required Correction:**
1. Implement `recovery_controller/snapshot.py` with `PreActionSnapshot`.
2. Implement `recovery_controller/rollback.py` with per-action rollback procedures and verification.
3. Add blast-radius monitoring in the verification loop.
4. Apply 600s service quarantine on rollback.

---

### P0-05 — CRITICAL: `TRAFFIC_OVERLOAD` Fault Class and `RATE_LIMIT_ADJUST` Action Are Untrained / Unimplemented

**Evidence:**
Phase 6.3 §2.2 policy matrix row: `TRAFFIC_OVERLOAD` → `api-gateway` → `RATE_LIMIT_ADJUST`. However:

1. The fault classifier was trained on three classes only: `DATABASE_UNAVAILABLE`, `SERVICE_CRASH`, `NORMAL`. The model will never output `TRAFFIC_OVERLOAD`.
2. `RecoveryActionType` in `contracts.py` contains `CIRCUIT_BREAKER_ISOLATION` and `RELOAD_CONFIGURATION` but not `RATE_LIMIT_ADJUST` or `CIRCUIT_BREAKER_TRIP`.
3. `ActionRegistry.ACTION_COMPATIBILITY` has no entry for `RATE_LIMIT_ADJUST`.
4. Phase 6.3 §9 spec lists `RATE_LIMIT_ADJUST` and `CIRCUIT_BREAKER_TRIP` as enum values absent from production `contracts.py`.

**Secondary inconsistency:** Per-fault confidence thresholds in the policy matrix (0.70 for `SERVICE_CRASH`, 0.75 for `DATABASE_UNAVAILABLE`) conflict with the single global threshold of 0.65 in `policy.py:100` and `orchestrator.py:178`.

**Required Correction:**
1. Remove `TRAFFIC_OVERLOAD` from the policy matrix until a trained model supports it.
2. Reconcile `contracts.py:RecoveryActionType` against the Phase 6.3 spec.
3. Resolve the per-fault-class confidence threshold discrepancy.

---

### P1-01 — HIGH: Cooldown System Implements Only 1 of 4 Required Tiers

**Evidence:**
`RecoveryPolicyEngine` in `policy.py` implements:
- ✅ Per-target cooldown (`cooldown_seconds` default `60.0s`) — blueprint Tier 1 requires `300s`
- ✅ Per-incident retry budget (`max_retries=2`) — Tier 3
- ❌ No global cluster cooldown (Tier 2, 120s)
- ❌ No hourly mutation budget (Tier 4, max 3/hour)

Without Tier 2 and Tier 4, the system can act on multiple services simultaneously during widespread failures — exactly the thrashing scenario (TH-01) the blueprint addresses.

**Required Correction:**
1. Change default `cooldown_seconds` from `60.0` to `300.0`.
2. Add `global_cooldown_seconds=120.0` tracked globally across all targets.
3. Add `max_hourly_budget=3` with a rolling 60-minute window.
4. Add concurrency locking (in-process lock minimum; document Redis/file lock for multi-instance).

---

### P1-02 — HIGH: Active Health Probing Is Missing From Verification Pipeline

**Evidence:**
Phase 6.3 §6.1 specifies three verification stages. `RecoveryVerifier` implements Stages 1 and 3 but Stage 2 (active health probing) is entirely absent — no HTTP, TCP, or `pg_isready` probing is performed.

**PostgreSQL networking gap:** Blueprint §6.1 shows `pg_isready -h localhost -p 5432`. In a Docker Compose deployment, `localhost` refers to the controller process's own network, not the `postgres` container. The correct address is the Docker Compose service name (e.g., `postgres:5432`). Hardcoding `localhost` would silently probe the wrong target.

**Required Correction:**
1. Add `LivenessProber` with configurable health endpoints per service.
2. Parameterize PostgreSQL host/port; never hardcode `localhost`.
3. Inject probing results into `VerificationEvaluationResult`.

---

### P2-01 — MEDIUM: `approval_state="AUTO_APPROVED_DRY_RUN"` Is a Latent Authorization Bypass

**Evidence:**
`controller.py:523` sets `approval_state="AUTO_APPROVED_DRY_RUN"` as a free-text string on every approved proposal. Any future code path reading this field and proceeding if non-empty bypasses the HITL gate.

**Required Correction:** Replace with a typed `ApprovalStatus` enum. The controller must only actuate if `approval_state == ApprovalStatus.APPROVED` AND a verified, unexpired `ApprovalToken` is presented.

---

### P2-02 — MEDIUM: Architecture Diagram Labels Wrong Fault Classifier Algorithm

**Evidence:**
Phase 6.3 §1.1 labels the fault classifier as `XGBoost Multiclass`. Phase 5.2 actually selected **Random Forest** (XGBoost macro-F1: 0.9333 vs Random Forest: 0.9583). The §12 checklist marks "Model Integrity Preserved" as passed, but no SHA-256 hash verification code exists in `recovery_controller/` and `metadata.json` files lack canonical `model_name`/`model_algorithm` top-level keys.

**Required Correction:**
1. Correct the architecture diagram to label the fault classifier as `Random Forest`.
2. Add SHA-256 hash verification of `model.joblib` files in `ModelOrchestrator._load_and_verify_models()`.

---

### P3-01 — LOW: Self-Attestation "Zero Operational Commands" Is Inaccurate

**Evidence:**
Phase 6.3 §12 asserts "Phase 6.3 documentation contains zero operational actuators or infrastructure mutation commands." Yet the document contains `docker restart -t 15 <service>` (§2.1), `pg_isready -h localhost -p 5432` (§6.1), and `autoheal approve ...` (§3.2).

**Required Correction:** Rephrase to: "No executable actuator code is deployed or enabled in the repository."

---

### P3-02 — LOW: `Tuple` Import Missing in `intake.py`

**Evidence:**
`intake.py:80` uses `Tuple[Optional[IncidentContext], bool]` as a return type but `Tuple` is absent from `from typing import ...` at line 12. This causes a `NameError` at module load on Python < 3.9.

**Required Correction:** Add `Tuple` to the `typing` import on line 12 of `intake.py`.

---

## 6. Cross-Document Consistency Table

| Attribute | Phase 5 Reports | Phase 6.1/6.2 Code | Phase 6.3 Blueprint | Consistent? |
|:---|:---|:---|:---|:---|
| Anomaly model | IsolationForest | IsolationForest | IsolationForest | ✅ |
| Fault classifier | **Random Forest** | Random Forest | **XGBoost** | ❌ Mismatch |
| Root-cause ranker | Logistic Regression | LR (metadata) | "Candidate LR" | ✅ (ambiguous) |
| Anomaly threshold | 0.47842 | Model inference | ≥ 0.4784 | ✅ |
| Fault confidence minimum | 0.65 (code) | 0.65 (code) | 0.70 / 0.75 per fault | ❌ GAP |
| Per-service cooldown | N/A | 60s default | 300s Tier 1 | ❌ Mismatch |
| `RESTART_CONTAINER` | ✅ | `contracts.py` | ✅ | ✅ |
| `RATE_LIMIT_ADJUST` | N/A | ❌ Absent | ✅ Specified | ❌ Missing |
| `CIRCUIT_BREAKER_TRIP` | N/A | ❌ Absent | ✅ Specified | ❌ Missing |
| `RELOAD_CONFIGURATION` | N/A | ✅ `contracts.py` | ❌ Absent | ❌ Diverged |
| `TRAFFIC_OVERLOAD` fault class | Not trained | Not in enum | Policy matrix row | ❌ Untrained |
| HITL approval gate | N/A | `approval_state` string | Full cryptographic gate | ❌ Design only |
| Hash-chained audit ledger | N/A | Plain JSONL | SHA-256 chained | ❌ Not implemented |
| Emergency kill switches | N/A | None | Triple-redundant | ❌ Design only |
| Pre-action snapshot | N/A | None | Required §5.1 | ❌ Design only |
| Rollback engine | N/A | None | Required §5.3 | ❌ Design only |

---

## 7. Prioritized Remediation Sequence

```
Phase A — Complete BEFORE writing any live actuator code:
  A1. [P0-05] Reconcile action taxonomy; remove TRAFFIC_OVERLOAD from policy matrix
  A2. [P0-02] Implement emergency kill switches (filesystem sentinel + env-var)
  A3. [P3-02] Fix Tuple import in intake.py
  A4. [P2-02] Correct architecture diagram; add model hash verification

Phase B — Complete BEFORE implementing ApprovalGate:
  B1. [P0-03] Implement SHA-256 hash-chained audit logger + verify_chain_integrity()
  B2. [P1-01] Add Tier 2 / Tier 4 cooldowns; correct Tier 1 default to 300s

Phase C — Core safety implementation:
  C1. [P0-01] Implement approval.py: ApprovalToken, HMAC-SHA256, nonce, TTL, revocation
  C2. [P0-02] Integrate kill-switch checks at every controller decision point
  C3. [P0-04] Implement snapshot.py and rollback.py with per-action procedures
  C4. [P1-02] Implement LivenessProber with parameterized endpoints

Phase D — Integration and hardening:
  D1. [P2-01] Replace approval_state string with typed ApprovalStatus enum
  D2. Full end-to-end re-audit of the controller

Phase E — Authorization gate (FUTURE — requires external security review):
  E1. Independent cryptographic review of HMAC implementation
  E2. Full Phase 6.3A re-audit
  E3. Engineering review board sign-off on Phase 6.3 live implementation
```

---

## 8. Test Plan

### 8.1 Tests Identified as Safe and Non-Mutating (Inspected)

| Test | Safe? | Coverage |
|:---|:---|:---|
| `test_incident_lifecycle_valid_transitions` | ✅ | State machine happy path |
| `test_incident_lifecycle_invalid_transitions` | ✅ | Illegal transition rejection |
| `test_action_registry_allowlist_validation` | ✅ | Allowlist + command injection prevention |
| `test_dry_run_guarantee_fails_if_actuator_called` | ✅ | subprocess/os.system never called |
| `test_dry_run_flag_strictly_mandated` | ✅ | dry_run=False raises error |
| `test_recovery_policy_cooldown_enforcement` | ✅ | Cooldown blocking |
| `test_recovery_policy_retry_budget_exhaustion` | ✅ | Retry budget escalation |
| `test_contradictory_model_outputs_escalation` | ✅ | Contradiction gating |
| `test_low_confidence_model_output_blocked` | ✅ | Confidence threshold |
| `test_postgres_missingness_requires_relational_evidence` | ✅ | PG evidence gating |
| `test_uninstrumented_dedicated_worker_blocked` | ✅ | Worker exclusion |
| `test_audit_logger_append_only_and_secret_redaction` | ✅ | Audit + redaction |
| `test_recovery_verification_grace_period_and_resolution` | ✅ | Verification stages |
| `test_preservation_of_phase_5_model_artifacts` | ✅ | Model file presence |
| `test_end_to_end_controller_dry_run_workflow` | ✅ | Full lifecycle dry-run |
| `test_simulated_restart_never_marks_incident_resolved_from_fixture` | ✅ | Attribution invariant |
| `test_incident_resolves_only_when_genuine_health_observations_present` | ✅ | Live vs simulated distinction |
| `test_dry_run_infrastructure_actuator_strictly_never_called` | ✅ | End-to-end actuator isolation |

### 8.2 Tests Not Run (Require Explicit Authorization)

- `tests/safety/test_safety_guard.py` — requires fault injector module chain; `MockFaultAdapter` reaches Docker-connected paths requiring independent verification.
- Shadow runner live pilot — requires a running Prometheus-connected cluster.
- Historical dataset replay — safe in principle; requires explicit authorization for large I/O.

### 8.3 Required Future Tests (Not Yet Written — Must Pass Before Phase E)

| Test Scenario | Priority | Notes |
|:---|:---|:---|
| Expired approval token → execution blocked | P0 | Requires ApprovalGate |
| Replayed nonce → rejected | P0 | Requires nonce store |
| Modified action/target after approval → invalidated | P0 | Canonical proposal binding |
| Forged HMAC signature → rejected | P0 | Requires HMAC verification |
| Token timeout → ESCALATED_UNATTENDED (never execute) | P0 | Core safety invariant |
| Filesystem sentinel present → all machines abort | P0 | Requires kill switch |
| `AUTOHEAL_RECOVERY_ENABLED=false` → observation only | P0 | Requires env-var interlock |
| Kill switch during `AWAITING_APPROVAL` → tokens invalidated | P0 | Race condition |
| Concurrent approval requests → only one proceeds | P0 | Concurrency |
| Global cluster cooldown blocks cross-service action | P1 | Requires Tier 2 |
| Hourly budget exhaustion → hard block | P1 | Requires Tier 4 |
| `pg_isready` probe to correct Docker host (not localhost) | P1 | Requires LivenessProber |
| Blast radius: baseline=0 → absolute threshold applied | P0 | Divide-by-zero edge case |
| Missing pre-action snapshot → execution blocked | P0 | Requires snapshot.py |
| Audit chain tamper → `verify_chain_integrity()` detects it | P0 | Requires hash chaining |
| `TRAFFIC_OVERLOAD` → policy never returns APPROVED | P0 | Guard against untrained class |

---

## 9. Implementation-Readiness Checklist

| Criterion | Status | Evidence |
|:---|:---|:---|
| Phase 5 ML models present and loadable | ✅ PASS | `orchestrator.py`, unit test |
| Dry-run actuator isolation enforced | ✅ PASS | `executor.py:70–74`, unit test |
| Policy gates (confidence, contradiction, budget) | ✅ PASS | `policy.py`, unit tests |
| Action allowlist and injection prevention | ✅ PASS | `registry.py`, unit test |
| State machine lifecycle enforced | ✅ PASS | `contracts.py`, unit tests |
| Simulated vs live attribution distinct | ✅ PASS | `verification.py:158–206`, unit test |
| Audit logger with secret redaction | ✅ PASS | `audit.py`, unit test |
| HITL cryptographic authorization | ❌ FAIL | Not present |
| Emergency kill switches | ❌ FAIL | Not present |
| Hash-chained audit ledger | ❌ FAIL | Plain JSONL only |
| Pre-action snapshot capture | ❌ FAIL | Not present |
| Rollback engine | ❌ FAIL | Not present |
| Blast-radius monitoring | ❌ FAIL | Not present |
| Tier 2 + Tier 4 cooldown budgets | ❌ FAIL | Not present |
| Active health probing in verification | ❌ FAIL | Not present |
| Action taxonomy reconciled | ❌ FAIL | TRAFFIC_OVERLOAD / RATE_LIMIT_ADJUST missing |
| All Phase 6.3 P0 tests written and passing | ❌ FAIL | Future tests not written |
| Independent HMAC security review | ❌ FAIL | HMAC not yet implemented |
| Architecture diagram accuracy | ❌ FAIL | XGBoost label incorrect |

**Pass Rate: 7 / 19 criteria (37%)**

---

## 10. Final Decision

**Phase 6.3 live remediation implementation authorization: DENIED.**

**Minimum pre-conditions for reconsideration, in order:**

1. Complete Remediation **Phase A** (taxonomy reconciliation, kill-switch foundation, import fix, diagram correction).
2. Complete Remediation **Phase B** (hash-chained audit, complete cooldown system).
3. Complete Remediation **Phase C** (HITL approval gate with HMAC + nonce + TTL, snapshot/rollback, liveness probing).
4. All P0 test scenarios in §8.3 written and passing.
5. Independent cryptographic review of the HMAC implementation.
6. A new Phase 6.3A re-audit conducted after Phases A–C are complete.

The current dry-run / shadow-mode foundation (Phases 6.1–6.2) is **correctly implemented and comprehensively tested**. It provides an excellent basis for Phase 6.3 implementation. The NO-GO finding reflects the magnitude of the remaining safety gap — not a failure of prior work.

---

*Audit complete. No live actuators were invoked. No model artifacts, datasets, manifests, or existing source files were modified. No Git commits were made. The repository remains in its pre-audit state.*
