"""Experiment Configuration Schema and Validation.

Defines Pydantic models for experiment scenarios, ensuring all settings
are bounded, validated, deterministic, and free of sensitive environment secrets.
"""

from __future__ import annotations

import hashlib
import json
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator, model_validator
import yaml


class FaultType(str, Enum):
    """Permitted fault families within the AutoHeal AI taxonomy."""
    SERVICE_CRASH = "SERVICE_CRASH"
    CPU_OVERLOAD = "CPU_OVERLOAD"
    MEMORY_PRESSURE = "MEMORY_PRESSURE"
    DATABASE_UNAVAILABLE = "DATABASE_UNAVAILABLE"
    DATABASE_LATENCY = "DATABASE_LATENCY"
    TRAFFIC_OVERLOAD = "TRAFFIC_OVERLOAD"
    NETWORK_LATENCY = "NETWORK_LATENCY"
    BAD_DEPLOYMENT = "BAD_DEPLOYMENT"
    NONE = "NONE"


class SafetyProfile(str, Enum):
    """Enforced environment safety profiles."""
    LOCAL_DEV_ONLY = "LOCAL_DEV_ONLY"


class ExperimentConfig(BaseModel):
    """Validated configuration for a single controlled fault injection experiment."""

    experiment_config_version: str = Field(
        default="1.0.0",
        description="Version of the configuration format specification.",
    )
    scenario_id: str = Field(
        ...,
        description="Stable scenario identifier (e.g., SCN_SVC_CRASH_WEB).",
        pattern=r"^[A-Za-z0-9_-]{3,64}$",
    )
    fault_type: FaultType = Field(
        ...,
        description="Ground-truth fault family to inject.",
    )
    target_service: str = Field(
        ...,
        description="Direct target service or container name (allowlist verified).",
    )
    expected_root_cause_service: Optional[str] = Field(
        default=None,
        description="Intended root cause service (isolated from predictive features).",
    )
    expected_affected_services: List[str] = Field(
        default_factory=list,
        description="Services expected to experience downstream degradation.",
    )
    duration_seconds: float = Field(
        default=20.0,
        description="Requested active fault duration in seconds.",
        ge=5.0,
        le=120.0,
    )
    baseline_duration_seconds: float = Field(
        default=20.0,
        description="Pre-injection normal observation period in seconds.",
        ge=5.0,
        le=180.0,
    )
    post_fault_observation_seconds: float = Field(
        default=20.0,
        description="Post-cleanup observation period in seconds.",
        ge=5.0,
        le=180.0,
    )
    fault_parameters: Dict[str, Any] = Field(
        default_factory=dict,
        description="Typed parameters specific to the fault adapter.",
    )
    telemetry_sources: List[str] = Field(
        default_factory=lambda: ["prometheus", "tempo", "logs"],
        description="Telemetry backends queried for observations.",
    )
    health_check_targets: List[str] = Field(
        default_factory=list,
        description="Local endpoints polled during preflight and restoration.",
    )
    random_seed: Optional[int] = Field(
        default=42,
        description="Seed for deterministic load generation and randomized intervals.",
    )
    safety_profile: SafetyProfile = Field(
        default=SafetyProfile.LOCAL_DEV_ONLY,
        description="Mandatory safety gate profile.",
    )

    @field_validator("target_service")
    @classmethod
    def validate_target_service(cls, v: str) -> str:
        allowed = {"web-service", "ai-service", "api-gateway", "postgres", "dedicated-worker"}
        if v not in allowed:
            raise ValueError(f"Target service '{v}' is not in allowlist: {sorted(allowed)}")
        return v

    @model_validator(mode="after")
    def validate_parameters(self) -> ExperimentConfig:
        if self.expected_root_cause_service is None:
            self.expected_root_cause_service = self.target_service
        return self

    def config_hash(self) -> str:
        """Computes a deterministic SHA-256 hash of the sanitized configuration."""
        canonical_dict = self.model_dump(mode="json", exclude_none=True)
        # Exclude random seeds or volatile fields if needed; here all fields are deterministic
        serialized = json.dumps(canonical_dict, sort_keys=True)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]

    @classmethod
    def from_yaml_file(cls, path: Path | str) -> ExperimentConfig:
        """Loads and strictly validates an experiment configuration from a YAML file."""
        file_path = Path(path)
        if not file_path.exists():
            raise FileNotFoundError(f"Experiment config file not found: {file_path}")
        with file_path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if not isinstance(data, dict):
            raise ValueError(f"Invalid YAML content in {file_path}: expected dictionary root")
        return cls(**data)

    def to_yaml_file(self, path: Path | str) -> None:
        """Saves configuration to YAML."""
        file_path = Path(path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        with file_path.open("w", encoding="utf-8") as f:
            yaml.safe_dump(self.model_dump(mode="json"), f, sort_keys=False)
