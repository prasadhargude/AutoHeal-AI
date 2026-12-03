"""Backward-Compatibility and Tamper-Evidence Tests for Audit Subsystem (Phase 20).

Covers:
1. Schema v1 legacy plain JSONL records preserved untouched & read safely.
2. Schema v2 hash-chained records validated strictly.
3. Mixed-version archives ([v1 legacy prefix] + [v2 hash-chained suffix]),
   plus rejection of unchained records appended after v2 records.
4. Malformed JSON lines caught safely without crashing readers.
5. Secret redaction across RecoveryAuditLogger & StructuredAuditLogger.
6. Rotated operational logs (.1, .2) & permanent archive searches.
7. Read-only validation against repository's preserved experiments/audit/recovery_audit.jsonl.
"""

from __future__ import annotations

import datetime
import json
from pathlib import Path

import pytest

from recovery_controller.audit import GENESIS_HASH, SCHEMA_VERSION, RecoveryAuditLogger
from recovery_controller.audit_logger import StructuredAuditLogger


def _make_v1_record(idx: int, incident_id: str = "inc_legacy_001", extra_details: dict | None = None) -> dict:
    return {
        "audit_id": f"audit_legacy_{idx:04d}",
        "timestamp_utc": f"2026-10-20T12:00:{idx:02d}+00:00",
        "event_type": "INCIDENT_DETECTED" if idx == 0 else "POLICY_EVALUATION",
        "incident_id": incident_id,
        "lifecycle_state": "DETECTED",
        "performed_by": "RECOVERY_CONTROLLER_DRY_RUN",
        "details": extra_details or {"seq": idx},
    }


def test_legacy_v1_records_read_safely_and_preserved_verbatim(tmp_path: Path):
    """Pure Schema v1 plain JSONL file loads without integrity error and stays untouched."""
    ledger_path = tmp_path / "recovery_audit.jsonl"
    raw_lines = [json.dumps(_make_v1_record(0)), json.dumps(_make_v1_record(1))]
    original_text = "\n".join(raw_lines) + "\n"
    ledger_path.write_text(original_text, encoding="utf-8")

    lg = RecoveryAuditLogger(log_dir=tmp_path)
    ok, reason = lg.verify_chain_integrity()
    assert ok is True
    assert reason is None

    compat = lg.get_compatibility_status()
    assert compat["mode"] == "LEGACY_V1_READ_COMPATIBLE"
    assert compat["legacy_v1_count"] == 2
    assert compat["v2_hash_chained_count"] == 0
    assert compat["legacy_records_cryptographically_verified"] is False

    res = lg.read_events_compatible()
    assert len(res["events"]) == 2
    assert all(e["_schema_version_detected"] == 1 for e in res["events"])
    assert all(e["_hash_chain_verified"] is False for e in res["events"])
    # Original file content must never be rewritten
    assert ledger_path.read_text(encoding="utf-8") == original_text


def test_mixed_version_archive_preserves_v1_and_chains_v2(tmp_path: Path):
    """Appending v2 events after a v1 prefix creates a verified mixed-version ledger."""
    ledger_path = tmp_path / "recovery_audit.jsonl"
    v1_line = json.dumps(_make_v1_record(0, extra_details={"api_key": "raw-v1-secret"}))
    ledger_path.write_text(v1_line + "\n", encoding="utf-8")

    lg = RecoveryAuditLogger(log_dir=tmp_path)
    r_v2 = lg.log_event(
        event_type="INCIDENT_RESOLVED",
        incident_id="inc_v2_001",
        lifecycle_state="RESOLVED",
        details={"token": "raw-v2-secret"},
    )
    assert r_v2["schema_version"] == SCHEMA_VERSION
    assert r_v2["previous_record_hash"] == GENESIS_HASH

    lg_reopened = RecoveryAuditLogger(log_dir=tmp_path)
    ok, reason = lg_reopened.verify_chain_integrity()
    assert ok is True, reason
    compat = lg_reopened.get_compatibility_status()
    assert compat["mode"] == "MIXED_V1_PREFIX_V2_CHAINED"
    assert compat["legacy_v1_count"] == 1
    assert compat["v2_hash_chained_count"] == 1

    res = lg_reopened.read_events_compatible(redact=True)
    assert res["events"][0]["_schema_version_detected"] == 1
    assert res["events"][0]["_hash_chain_verified"] is False
    assert res["events"][0]["details"]["api_key"] == "[REDACTED]"
    assert res["events"][1]["_schema_version_detected"] == 2
    assert res["events"][1]["_hash_chain_verified"] is True
    assert res["events"][1]["details"]["token"] == "[REDACTED]"
    # Original line 0 still preserved byte-for-byte
    assert ledger_path.read_text(encoding="utf-8").splitlines()[0] == v1_line


def test_unchained_record_after_v2_rejected_as_tamper(tmp_path: Path):
    """Appending an unchained v1-shaped record AFTER a v2 hash-chained record fails integrity check."""
    lg = RecoveryAuditLogger(log_dir=tmp_path)
    lg.log_event("EVT_V2", "inc_v2", "DETECTED", {"ok": True})
    with open(lg.log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(_make_v1_record(9)) + "\n")

    ok, reason = lg.verify_chain_integrity()
    assert ok is False
    assert "after schema_version=2" in (reason or "")


def test_malformed_records_handled_safely_without_crashing_reader(tmp_path: Path):
    """Malformed JSON lines fail strict verify but are skipped cleanly by compatible readers."""
    ledger_path = tmp_path / "recovery_audit.jsonl"
    ledger_path.write_text(
        json.dumps(_make_v1_record(0)) + "\n{corrupt_json_line\n" + json.dumps(_make_v1_record(1)) + "\n",
        encoding="utf-8",
    )
    lg = RecoveryAuditLogger(log_dir=tmp_path)
    ok, reason = lg.verify_chain_integrity()
    assert ok is False
    assert "Malformed JSON" in (reason or "")

    res = lg.read_events_compatible()
    assert len(res["events"]) == 2
    assert res["malformed_lines_skipped"] == 1


def test_structured_audit_logger_rotated_permanent_redaction_and_malformed(tmp_path: Path):
    """Test rotated backups (.1), permanent archive, secret redaction, and malformed line reporting."""
    op_path = tmp_path / "incident_audit.jsonl"
    perm_path = tmp_path / "incident_audit_permanent.jsonl"

    # Very small max_file_size_bytes triggers rotation cleanly
    sa = StructuredAuditLogger(
        log_file_path=str(op_path),
        permanent_archive_path=str(perm_path),
        max_file_size_bytes=350,
        max_backup_files=3,
    )
    for idx in range(5):
        sa.log(
            event_type="ACTION_COMPLETED",
            service_name="web-service",
            component="executor",
            incident_id=f"inc-rot-{idx}",
            message=f"Bearer topsecret-token-{idx} completed",
            details={"db_password": f"pw-{idx}", "safe_idx": idx},
        )

    # Inject a malformed line into active operational log
    with open(op_path, "a", encoding="utf-8") as f:
        f.write("{truncated_bad_json\n")

    rotated_1 = op_path.with_name("incident_audit.1.jsonl")
    assert rotated_1.exists()

    # Fresh reader instance (empty in-memory cache) reads from disk rotated + permanent stores
    reader = StructuredAuditLogger(
        log_file_path=str(op_path),
        permanent_archive_path=str(perm_path),
        max_file_size_bytes=350,
        max_backup_files=3,
    )
    all_res = reader.search_events(source="all", limit=50)
    assert all_res["malformed_lines_skipped"] == 1
    assert all_res["total"] == 5
    for ev in all_res["events"]:
        assert "topsecret-token" not in ev["message"]
        assert ev["details"]["db_password"] == "***REDACTED***"

    perm_only = reader.search_events(source="permanent", limit=50)
    assert perm_only["total"] == 5
    assert all(e["_storage_source"] == "PERMANENT_ARCHIVE" for e in perm_only["events"])

    op_only = reader.search_events(source="operational", limit=50)
    assert op_only["total"] >= 1
    assert any(
        e["_storage_source"].startswith("OPERATIONAL_ROTATED_")
        for e in op_only["events"]
    )


def test_repo_legacy_recovery_audit_ledger_read_compatible():
    """Verify the repository's preserved 2026-10-20 legacy ledger loads cleanly without error."""
    repo_root = Path(__file__).resolve().parent.parent.parent
    audit_dir = repo_root / "experiments" / "audit"
    target_file = audit_dir / "recovery_audit.jsonl"
    if not target_file.exists():
        pytest.skip("Repository legacy recovery_audit.jsonl not present.")

    before_bytes = target_file.read_bytes()
    lg = RecoveryAuditLogger(log_dir=audit_dir)
    ok, reason = lg.verify_chain_integrity()
    assert ok is True, f"Expected legacy compatibility pass, got: {reason}"
    compat = lg.get_compatibility_status()
    assert compat["mode"] == "LEGACY_V1_READ_COMPATIBLE"
    assert compat["legacy_v1_count"] == 882
    assert target_file.read_bytes() == before_bytes

