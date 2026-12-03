"""Safety Guard, Allowlist Enforcement, and Preflight Verification.

Ensures all fault injection is strictly bounded, local-development only,
auditable, and protected by watchdogs and allowlists.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
from typing import Callable, Dict, List, Optional, Set
from fault_injector.core.config import ExperimentConfig


class SafetyViolationError(Exception):
    """Raised when an operation violates a safety policy."""
    pass


class SafetyGuard:
    """Enforces environment allowlists, execution approvals, and emergency watchdogs."""

    PERMITTED_TARGETS: Set[str] = {
        "web-service",
        "ai-service",
        "api-gateway",
        "postgres",
        "dedicated-worker",
    }

    PROTECTED_INFRASTRUCTURE: Set[str] = {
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
    }

    MAX_PERMITTED_DURATION_SECONDS: float = 120.0
    MIN_PERMITTED_DURATION_SECONDS: float = 5.0

    def __init__(self, config: ExperimentConfig) -> None:
        self.config = config
        self._watchdog_timer: Optional[threading.Timer] = None

    def validate_policy(self, execute: bool = False, confirm_local_dev: bool = False) -> None:
        """Validates all safety policies before any action is undertaken."""
        # Target allowlist validation
        target = self.config.target_service
        if target in self.PROTECTED_INFRASTRUCTURE:
            raise SafetyViolationError(
                f"Prohibited target: '{target}' is protected observability/control infrastructure."
            )
        if target not in self.PERMITTED_TARGETS:
            raise SafetyViolationError(
                f"Prohibited target: '{target}' is not in the permitted target allowlist: {sorted(self.PERMITTED_TARGETS)}"
            )

        # Duration bounds
        if self.config.duration_seconds > self.MAX_PERMITTED_DURATION_SECONDS:
            raise SafetyViolationError(
                f"Requested duration {self.config.duration_seconds}s exceeds maximum safety limit of {self.MAX_PERMITTED_DURATION_SECONDS}s."
            )
        if self.config.duration_seconds < self.MIN_PERMITTED_DURATION_SECONDS:
            raise SafetyViolationError(
                f"Requested duration {self.config.duration_seconds}s is below minimum resolution limit of {self.MIN_PERMITTED_DURATION_SECONDS}s."
            )

        # Execution approval check
        if execute and not confirm_local_dev:
            raise SafetyViolationError(
                "Real fault execution refused: missing mandatory confirmation flag '--confirm-local-dev'."
            )

    def verify_local_environment(self) -> Dict[str, bool]:
        """Preflight checks that Docker is installed, running, and accessible."""
        docker_path = shutil.which("docker")
        if not docker_path:
            raise SafetyViolationError("Docker executable not found on host PATH.")

        try:
            res = subprocess.run(
                [docker_path, "info"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            docker_alive = res.returncode == 0
        except Exception as e:
            raise SafetyViolationError(f"Failed to communicate with Docker daemon: {e}")

        if not docker_alive:
            raise SafetyViolationError("Docker daemon is not running or unresponsive.")

        return {
            "docker_available": True,
            "daemon_responsive": docker_alive,
        }

    def start_watchdog(self, timeout_seconds: float, emergency_callback: Callable[[], None]) -> None:
        """Starts an asynchronous emergency watchdog timer to force cleanup if execution hangs."""
        self.cancel_watchdog()
        self._watchdog_timer = threading.Timer(timeout_seconds, emergency_callback)
        self._watchdog_timer.daemon = True
        self._watchdog_timer.start()

    def cancel_watchdog(self) -> None:
        """Cancels any running watchdog timer."""
        if self._watchdog_timer and self._watchdog_timer.is_alive():
            self._watchdog_timer.cancel()
        self._watchdog_timer = None

    @staticmethod
    def sanitize_metadata(data: Dict[str, Any]) -> Dict[str, Any]:
        """Redacts sensitive values (passwords, tokens, credentials, secrets) from dictionaries."""
        secret_pattern = re.compile(r"(password|secret|token|credential|key|auth)", re.IGNORECASE)
        sanitized = {}
        for k, v in data.items():
            if secret_pattern.search(k):
                sanitized[k] = "[REDACTED]"
            elif isinstance(v, dict):
                sanitized[k] = SafetyGuard.sanitize_metadata(v)
            elif isinstance(v, list):
                sanitized[k] = [
                    SafetyGuard.sanitize_metadata(item) if isinstance(item, dict) else item
                    for item in v
                ]
            else:
                sanitized[k] = v
        return sanitized
