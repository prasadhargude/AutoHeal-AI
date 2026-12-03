"""Unit and Safety Tests for Model Artifact Integrity Verification (Phase A: A4).

Validates:
1. Valid model artifacts matching the trusted manifest pass verification.
2. Altered artifact bytes trigger immediate ModelIntegrityError (SHA-256 mismatch).
3. Missing artifact file triggers ModelIntegrityError.
4. Missing reference hash in manifest triggers ModelIntegrityError.
5. Malformed manifest JSON triggers ModelIntegrityError.
6. Manifest tampering (modifying manifest contents without updating trust anchor) triggers ModelIntegrityError.
7. ModelOrchestrator fails closed on tampered or corrupted model artifacts and never loads them.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import pytest

from recovery_controller.model_integrity import (
    ModelIntegrityError,
    _sha256_of_file,
    load_manifest,
    verify_artifact,
    verify_all_artifacts,
    MANIFEST_EXPECTED_SHA256,
)
from recovery_controller.orchestrator import ModelOrchestrator


def test_sha256_of_file_helper(tmp_path: Path):
    """Verify SHA-256 computation helper on known string."""
    test_file = tmp_path / "sample.bin"
    test_file.write_bytes(b"AutoHeal-AI Phase A Verification")
    expected = hashlib.sha256(b"AutoHeal-AI Phase A Verification").hexdigest()

    assert _sha256_of_file(test_file) == expected


def test_production_manifest_loads_and_matches_trust_anchor():
    """Verify that the repository's production manifest matches its trust anchor constant."""
    repo_models_dir = Path("models")
    manifest = load_manifest(repo_models_dir)

    assert "_schema_version" in manifest
    assert "artifacts" in manifest
    assert len(manifest["artifacts"]) == 3
    assert "anomaly_detection/v1.0.0/model.joblib" in manifest["artifacts"]
    assert "fault_classification/v1.0.0/model.joblib" in manifest["artifacts"]
    assert "root_cause_ranking/v1.0.0/model.joblib" in manifest["artifacts"]


def test_verify_all_production_artifacts():
    """Verify that all three Phase 5 model artifacts in the repository pass integrity check."""
    repo_models_dir = Path("models")
    # Must succeed without raising
    verify_all_artifacts(repo_models_dir)


def test_altered_artifact_bytes_detected(tmp_path: Path):
    """Verify that any alteration of artifact bytes causes a SHA-256 mismatch failure."""
    dummy_model = tmp_path / "model.joblib"
    dummy_model.write_bytes(b"GENUINE_TRAINED_WEIGHTS_V1")
    real_hash = hashlib.sha256(b"GENUINE_TRAINED_WEIGHTS_V1").hexdigest()

    manifest = {
        "artifacts": {
            "test_model/model.joblib": {"sha256": real_hash}
        }
    }

    # Initial check passes
    verify_artifact(dummy_model, manifest, "test_model/model.joblib")

    # Now tamper with 1 byte of the model artifact
    dummy_model.write_bytes(b"CORRUPTED_TAMPERED_WEIGHTS_")

    with pytest.raises(ModelIntegrityError) as exc_info:
        verify_artifact(dummy_model, manifest, "test_model/model.joblib")

    assert "SHA-256 MISMATCH" in str(exc_info.value)


def test_missing_artifact_file_detected(tmp_path: Path):
    """Verify that a missing model artifact file raises ModelIntegrityError."""
    missing_file = tmp_path / "non_existent.joblib"
    manifest = {
        "artifacts": {
            "non_existent.joblib": {"sha256": "abcdef123456"}
        }
    }

    with pytest.raises(ModelIntegrityError) as exc_info:
        verify_artifact(missing_file, manifest, "non_existent.joblib")

    assert "not found" in str(exc_info.value)


def test_missing_reference_hash_in_manifest(tmp_path: Path):
    """Verify that an artifact missing from the manifest raises ModelIntegrityError."""
    dummy_file = tmp_path / "model.joblib"
    dummy_file.write_bytes(b"DATA")
    manifest = {"artifacts": {}}

    with pytest.raises(ModelIntegrityError) as exc_info:
        verify_artifact(dummy_file, manifest, "unregistered_key")

    assert "No reference hash found in manifest" in str(exc_info.value)


def test_malformed_manifest_entry(tmp_path: Path):
    """Verify that an artifact entry with malformed/missing sha256 field raises ModelIntegrityError."""
    dummy_file = tmp_path / "model.joblib"
    dummy_file.write_bytes(b"DATA")
    manifest = {
        "artifacts": {
            "key": {"sha256": None}
        }
    }

    with pytest.raises(ModelIntegrityError) as exc_info:
        verify_artifact(dummy_file, manifest, "key")

    assert "malformed" in str(exc_info.value)


def test_tampered_manifest_fails_trust_anchor(tmp_path: Path):
    """Verify that modifying the manifest file without updating the trust anchor fails closed."""
    manifest_file = tmp_path / "model_integrity_manifest.json"
    manifest_file.write_text(json.dumps({"tampered": True}), encoding="utf-8")

    # MANIFEST_EXPECTED_SHA256 is pinned to the real baseline, so this temp manifest must fail
    with pytest.raises(ModelIntegrityError) as exc_info:
        load_manifest(tmp_path)

    assert "Integrity manifest has been tampered with" in str(exc_info.value)


def test_orchestrator_fails_closed_on_integrity_error(tmp_path: Path):
    """Verify that ModelOrchestrator refuses to load models and raises ModelIntegrityError on hash mismatch."""
    # Create fake model directory structure
    anom_dir = tmp_path / "anomaly_detection" / "v1.0.0"
    anom_dir.mkdir(parents=True)
    fake_anom = anom_dir / "model.joblib"
    fake_anom.write_bytes(b"TAMPERED_BYTES")
    (anom_dir / "metadata.json").write_text("{}", encoding="utf-8")

    fault_dir = tmp_path / "fault_classification" / "v1.0.0"
    fault_dir.mkdir(parents=True)
    (fault_dir / "model.joblib").write_bytes(b"TAMPERED_BYTES")
    (fault_dir / "metadata.json").write_text("{}", encoding="utf-8")

    rc_dir = tmp_path / "root_cause_ranking" / "v1.0.0"
    rc_dir.mkdir(parents=True)
    (rc_dir / "model.joblib").write_bytes(b"TAMPERED_BYTES")
    (rc_dir / "metadata.json").write_text("{}", encoding="utf-8")

    # Point orchestrator at repo root models dir (which has real hashes) but fake model dirs
    with pytest.raises(ModelIntegrityError):
        ModelOrchestrator(
            repo_root=Path("."),
            anomaly_model_dir=anom_dir,
            fault_model_dir=fault_dir,
            root_cause_model_dir=rc_dir,
            verify_integrity=True,
        )
