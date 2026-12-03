"""Strict Action Registry, Target Allowlists, and Execution Guardrails.

Enforces strict allowlists for recovery actions and target services.
Strictly blocks arbitrary shell execution, unallowlisted containers,
and protected observability infrastructure.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Set
from recovery_controller.contracts import RecoveryActionType


class RegistrySecurityViolation(Exception):
    """Raised when an unallowlisted action, target, or prohibited command is attempted."""
    pass


class ActionRegistry:
    """Registry maintaining strictly allowlisted recovery actions and target services."""

    # Allowlisted operational targets (protected databases & observability planes excluded)
    PERMITTED_TARGETS: Set[str] = {
        "web-service",
        "ai-service",
        "api-gateway",
        "autoheal-demo-target",
    }

    # Protected infrastructure that must never be stopped, restarted, rolled back, scaled, or modified
    PROTECTED_INFRASTRUCTURE: Set[str] = {
        "postgres",
        "postgresql",
        "autoheal-postgres",
        "database",
        "db",
        "postgres-db",
        "prometheus",
        "tempo",
        "otel-collector",
        "grafana",
        "flyway",
        "autoheal-prometheus",
        "autoheal-tempo",
        "autoheal-otel-collector",
        "autoheal-grafana",
        "autoheal-flyway",
        "autoheal-network",
    }

    # Action-to-target compatibility matrix
    ACTION_COMPATIBILITY: Dict[RecoveryActionType, Set[str]] = {
        RecoveryActionType.RESTART_CONTAINER: {"web-service", "ai-service", "autoheal-demo-target"},
        RecoveryActionType.FLUSH_CONNECTION_POOL: {"web-service"},
        RecoveryActionType.CIRCUIT_BREAKER_ISOLATION: {"api-gateway"},
        RecoveryActionType.RELOAD_CONFIGURATION: {"api-gateway", "web-service", "autoheal-demo-target"},
        RecoveryActionType.NOOP_MONITOR: {"web-service", "ai-service", "api-gateway", "autoheal-demo-target"},
        RecoveryActionType.RESTART_DEPLOYMENT: {"web-service", "ai-service", "api-gateway"},
        RecoveryActionType.ROLLBACK_DEPLOYMENT: {"web-service", "ai-service", "api-gateway"},
        RecoveryActionType.SCALE_DEPLOYMENT: {"web-service", "ai-service", "api-gateway"},
    }

    # Safe container name regex (alphanumeric, dashes, underscores only)
    SAFE_IDENTIFIER_PATTERN = re.compile(r"^[a-zA-Z0-9_\-]+$")

    # Fault-class to recommended remediation action mapping (DOCX Section 7 & 9)
    RECOMMENDED_ACTION_MAPPING: Dict[str, RecoveryActionType] = {
        "DATABASE_UNAVAILABLE": RecoveryActionType.FLUSH_CONNECTION_POOL,
        "SERVICE_CRASH": RecoveryActionType.RESTART_DEPLOYMENT,
        "NORMAL": RecoveryActionType.NOOP_MONITOR,
    }

    @classmethod
    def validate_action_target(
        cls,
        action: RecoveryActionType,
        target: str,
    ) -> None:
        """Validate that the action and target are permitted, compatible, and safe."""
        if not isinstance(action, RecoveryActionType):
            raise RegistrySecurityViolation(f"Unrecognized action type: '{action}'")

        if not target or not isinstance(target, str):
            raise RegistrySecurityViolation(f"Invalid target service identifier: '{target}'")

        # Sanitize string to prevent command injection
        if not cls.SAFE_IDENTIFIER_PATTERN.match(target):
            raise RegistrySecurityViolation(f"Security violation: Target identifier '{target}' contains illegal characters.")

        if cls.is_protected(target):
            raise RegistrySecurityViolation(
                f"Security violation: Target '{target}' is protected observability/control/database infrastructure."
            )

        if target not in cls.PERMITTED_TARGETS:
            raise RegistrySecurityViolation(
                f"Security violation: Target '{target}' is not in permitted service allowlist: {sorted(cls.PERMITTED_TARGETS)}"
            )

        allowed_for_action = cls.ACTION_COMPATIBILITY.get(action, set())
        if target not in allowed_for_action:
            raise RegistrySecurityViolation(
                f"Incompatible action: Action '{action.value}' is not permitted on target '{target}'. "
                f"Permitted targets for this action: {sorted(allowed_for_action)}"
            )

    @classmethod
    def is_protected(cls, service_name: Optional[str]) -> bool:
        """Check if service belongs to permanently protected infrastructure (database/observability/control)."""
        if not service_name or not isinstance(service_name, str):
            return False
        return service_name.strip().lower() in cls.PROTECTED_INFRASTRUCTURE
