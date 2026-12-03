"""Model Artifact Integrity Verification for AutoHeal AI.

Provides SHA-256 hash verification of Phase 5 production model artifacts
before deserialization, satisfying audit finding A4 (P2-02).

Design principles:
- Verify BEFORE deserialize: hash is computed on raw bytes; joblib.load()
  is never called on a file whose hash does not match.
- Fail closed: a missing artifact, missing reference hash, hash mismatch, or
  any I/O error raises ModelIntegrityError and prevents model loading.
- No self-proving: the expected digest comes from a version-controlled
  manifest (``model_integrity_manifest.json``), not from the artifact itself.
- Tamper-evident: the manifest's own SHA-256 is checked against a constant
  embedded in this module.  This constant was established by computing
  ``SHA-256(manifest bytes)`` immediately after the manifest was written from
  the verified Phase 5 baselines and is the human-reviewable trust anchor.

Limitation:
- The manifest is stored in the repository alongside the model files.
  An attacker with write access to the repository could modify both the
  artifact and the manifest.  This design provides integrity checking against
  accidental corruption and single-file tampering, not against a fully
  compromised repository.  External WORM / artifact registry protection
  is recommended for production deployments.

Phase A scope:
  This module is integrated into ModelOrchestrator._load_and_verify_models().
  It does not retrain, repack, or alter any model file.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Dict

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Path (relative to the models/ root) where the integrity manifest lives.
# ---------------------------------------------------------------------------
MANIFEST_FILENAME = "model_integrity_manifest.json"

# ---------------------------------------------------------------------------
# Trust anchor: SHA-256 of the manifest file itself.
# Established once from the verified Phase 5 baseline and embedded here for
# code-review visibility.  If the manifest is intentionally updated (e.g. when
# a new model version is released), this constant MUST be updated in the same
# commit and code-reviewed.
# ---------------------------------------------------------------------------
# Populated during Phase A after the manifest is written.
# Set to None to indicate the manifest anchor has not yet been established;
# when None, manifest-level tamper detection is skipped with a warning.
MANIFEST_EXPECTED_SHA256: str | None = "c29c2b826685351a711c3f1caabe5d476ce80324b2fe6df77acd7f49105d92a0"


class ModelIntegrityError(RuntimeError):
    """Raised when a model artifact fails integrity verification.

    The controller must not load or use any model after this exception.
    """


def _sha256_of_file(path: Path) -> str:
    """Compute lowercase hex SHA-256 of a file's raw bytes."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest(models_dir: Path) -> Dict[str, Any]:
    """Load and optionally verify the integrity manifest.

    Parameters
    ----------
    models_dir:
        Path to the ``models/`` directory containing ``model_integrity_manifest.json``.

    Returns
    -------
    dict
        The parsed manifest content.

    Raises
    ------
    ModelIntegrityError
        If the manifest file is missing or cannot be parsed.
    """
    manifest_path = models_dir / MANIFEST_FILENAME
    if not manifest_path.exists():
        raise ModelIntegrityError(
            f"Model integrity manifest not found at '{manifest_path}'. "
            "Run 'python -m recovery_controller.model_integrity --write-manifest' "
            "to generate it from the verified Phase 5 baselines."
        )

    # Verify the manifest file's own integrity if a trust anchor is available.
    if MANIFEST_EXPECTED_SHA256 is not None:
        actual_manifest_hash = _sha256_of_file(manifest_path)
        if actual_manifest_hash != MANIFEST_EXPECTED_SHA256.lower():
            raise ModelIntegrityError(
                f"Integrity manifest has been tampered with! "
                f"Expected SHA-256: {MANIFEST_EXPECTED_SHA256}, "
                f"Actual: {actual_manifest_hash}. "
                "The model artifact hashes cannot be trusted."
            )
    else:
        logger.warning(
            "ModelIntegrity: MANIFEST_EXPECTED_SHA256 is not set. "
            "Manifest-level tamper detection is disabled. "
            "Update recovery_controller/model_integrity.py after establishing "
            "the manifest trust anchor."
        )

    try:
        with open(manifest_path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (json.JSONDecodeError, OSError) as exc:
        raise ModelIntegrityError(
            f"Failed to parse model integrity manifest at '{manifest_path}': {exc}"
        ) from exc


def verify_artifact(
    artifact_path: Path,
    manifest: Dict[str, Any],
    artifact_key: str,
) -> None:
    """Verify a single model artifact against the manifest.

    MUST be called before ``joblib.load()`` or any deserialization.

    Parameters
    ----------
    artifact_path:
        Absolute path to the ``model.joblib`` file.
    manifest:
        Parsed manifest dict returned by ``load_manifest()``.
    artifact_key:
        Key into the manifest's ``artifacts`` section, e.g.
        ``"anomaly_detection/v1.0.0/model.joblib"``.

    Raises
    ------
    ModelIntegrityError
        On missing artifact, missing reference hash, hash mismatch, or I/O
        error.
    """
    if not artifact_path.exists():
        raise ModelIntegrityError(
            f"Model artifact not found: '{artifact_path}'."
        )

    artifacts_section: Dict[str, Any] = manifest.get("artifacts", {})
    if artifact_key not in artifacts_section:
        raise ModelIntegrityError(
            f"No reference hash found in manifest for key '{artifact_key}'. "
            "Cannot verify artifact integrity without a trusted baseline."
        )

    entry = artifacts_section[artifact_key]
    expected_hash: str | None = entry.get("sha256")
    if not expected_hash or not isinstance(expected_hash, str):
        raise ModelIntegrityError(
            f"Manifest entry for '{artifact_key}' is missing or has a malformed "
            f"'sha256' field: {entry!r}"
        )

    expected_hash = expected_hash.strip().lower()

    try:
        actual_hash = _sha256_of_file(artifact_path)
    except OSError as exc:
        raise ModelIntegrityError(
            f"Failed to read artifact for hashing: '{artifact_path}': {exc}"
        ) from exc

    if actual_hash != expected_hash:
        raise ModelIntegrityError(
            f"SHA-256 MISMATCH for '{artifact_key}'!\n"
            f"  Expected : {expected_hash}\n"
            f"  Actual   : {actual_hash}\n"
            "The model artifact may have been corrupted or tampered with. "
            "Restore from the verified Phase 5 backup before proceeding."
        )

    logger.info(
        "ModelIntegrity: artifact '%s' verified OK (SHA-256: %s…)",
        artifact_key,
        actual_hash[:16],
    )


def verify_all_artifacts(models_dir: Path) -> None:
    """Verify all three Phase 5 production model artifacts.

    Loads the manifest, then verifies each artifact before any deserialization.

    Parameters
    ----------
    models_dir:
        Path to the ``models/`` directory.

    Raises
    ------
    ModelIntegrityError
        If any artifact fails verification.
    """
    manifest = load_manifest(models_dir)

    artifact_keys = [
        ("anomaly_detection/v1.0.0/model.joblib",
         models_dir / "anomaly_detection" / "v1.0.0" / "model.joblib"),
        ("fault_classification/v1.0.0/model.joblib",
         models_dir / "fault_classification" / "v1.0.0" / "model.joblib"),
        ("root_cause_ranking/v1.0.0/model.joblib",
         models_dir / "root_cause_ranking" / "v1.0.0" / "model.joblib"),
    ]

    for key, path in artifact_keys:
        verify_artifact(path, manifest, key)

    logger.info(
        "ModelIntegrity: all %d Phase 5 production artifacts verified successfully.",
        len(artifact_keys),
    )
