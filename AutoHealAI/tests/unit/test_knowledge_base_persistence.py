"""Unit tests for IncidentKnowledgeBase persistence across process boundaries (Phase 20).

Validates:
1. IncidentKnowledgeBase writes typed records to append-only JSONL storage.
2. Fresh instances reconstructed across process boundaries correctly reload and index
   all historical incidents, observations, diagnoses, actions, and verifications.
3. Outcome statistics and verification linkages are preserved on disk reload.
4. Separate instances without persistent configuration start empty (fail-closed, no phantom data).
5. Explicitly documents the boundary: persistence is file-backed JSONL, while PostgreSQL
   relational schema exists via Flyway migrations for application services and planned DB sync.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from recovery_controller.contracts import (
    ActionRequest,
    ActionResult,
    RecoveryActionType,
    VerificationOutcome,
    VerificationStatus,
)
from recovery_controller.knowledge_base import (
    IncidentKnowledgeBase,
    KnowledgeBaseRecord,
    KnowledgeRecordType,
)


def test_knowledge_base_persistence_and_reconstruction(tmp_path: Path):
    """Test that a knowledge base persists all 5 core record types to disk and reloads them."""
    storage_file = tmp_path / "test_kb_store.jsonl"

    # Process 1: Create KB and record an entire incident lifecycle
    kb1 = IncidentKnowledgeBase(storage_path=str(storage_file))

    # 1. Record Incident
    inc_rec = kb1.record_incident(
        incident_id="inc-persist-001",
        severity="HIGH",
        trigger_type="ANOMALY_DETECTOR",
        service_name="web-service",
        details={"environment": "test_lab"},
    )
    assert inc_rec.record_type == KnowledgeRecordType.INCIDENT

    # 2. Record Observation
    obs_rec = kb1.record_observation(
        incident_id="inc-persist-001",
        feature_window={"gw_availability": 1.0, "web_http_5xx_rate": 0.85},
    )
    assert obs_rec.record_type == KnowledgeRecordType.OBSERVATION

    # 3. Record Diagnosis
    diag_rec = kb1.record_diagnosis(
        incident_id="inc-persist-001",
        fault_type="DATABASE_UNAVAILABLE",
        confidence=0.88,
        top_root_cause="postgres",
        model_version="v1.0.0",
    )
    assert diag_rec.record_type == KnowledgeRecordType.DIAGNOSIS

    # 4. Record Action
    act_req = ActionRequest(
        action_id="act-persist-001",
        incident_id="inc-persist-001",
        action_type=RecoveryActionType.FLUSH_CONNECTION_POOL,
        target_resource="postgres",
        idempotency_key="key-persist-001",
    )
    act_res = ActionResult(
        action_id="act-persist-001",
        incident_id="inc-persist-001",
        action_type=RecoveryActionType.FLUSH_CONNECTION_POOL,
        target_resource="postgres",
        status="DRY_RUN_COMPLETED",
        action_started_at_utc="2026-10-29T10:00:00Z",
        action_finished_at_utc="2026-10-29T10:00:01Z",
        duration_ms=45.2,
        command_exit_code=0,
        infrastructure_mutated=False,
    )
    act_rec = kb1.record_action(act_req, act_res)
    assert act_rec.record_type == KnowledgeRecordType.ACTION

    # 5. Record Verification
    verif = VerificationOutcome(
        verification_id="ver-persist-001",
        action_id="act-persist-001",
        incident_id="inc-persist-001",
        status=VerificationStatus.SUCCESS,
        verified_at_utc="2026-10-29T10:00:15Z",
        recovery_duration_seconds=14.0,
        consecutive_healthy_samples=3,
        is_verified=True,
    )
    ver_rec = kb1.record_verification(verif)
    assert ver_rec.record_type == KnowledgeRecordType.VERIFICATION

    # Verify on-disk file
    assert storage_file.exists()
    lines = storage_file.read_text(encoding="utf-8").strip().split("\n")
    assert len(lines) == 5

    # Process 2: Simulate process death and restart by constructing fresh instance pointing to file
    del kb1
    kb2 = IncidentKnowledgeBase(storage_path=str(storage_file))

    # Assert all records reconstructed
    assert len(kb2._records) == 5

    # Assert incident indexing
    inc = kb2.get_incident("inc-persist-001")
    assert inc is not None
    assert inc["incident_id"] == "inc-persist-001"
    assert len(inc["records"]) == 5
    assert len(inc["actions"]) == 1
    assert len(inc["verifications"]) == 1

    # Assert action lookup and verification association
    act = kb2.get_action("act-persist-001")
    assert act is not None
    assert act["action_type"] == RecoveryActionType.FLUSH_CONNECTION_POOL.value
    assert "verification" in act
    assert act["verification"]["status"] == VerificationStatus.SUCCESS.value

    # Assert verified success statistics
    stats = kb2.get_action_statistics()
    assert stats["total_attempts"] == 1
    assert stats["verified_successes"] == 1
    assert stats["failures"] == 0
    assert stats["success_rate"] == 1.0
    assert stats["average_recovery_duration_seconds"] == 14.0


def test_unconfigured_knowledge_base_starts_empty():
    """Verify that a fresh IncidentKnowledgeBase without storage_path starts with zero records."""
    kb_ephemeral = IncidentKnowledgeBase(storage_path=None)
    assert len(kb_ephemeral._records) == 0
    assert len(kb_ephemeral.list_incidents()) == 0
    assert kb_ephemeral.get_action_statistics()["total_attempts"] == 0

