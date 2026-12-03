"""Service Crash Fault Adapter.

Simulates the unavailability of an allowlisted application container
(e.g., web-service, ai-service) via graceful container stop and verified restart.
"""

from __future__ import annotations

import json
import subprocess
import time
from typing import Any, Dict
from fault_injector.adapters.base import FaultAdapter
from fault_injector.core.config import ExperimentConfig


class ServiceCrashAdapter(FaultAdapter):
    """Controls the stopping and verified restart of an allowlisted Compose service."""

    SERVICE_CONTAINER_MAP = {
        "web-service": "autoheal-web-service",
        "ai-service": "autoheal-ai-service",
        "api-gateway": "autoheal-api-gateway",
    }

    def __init__(self, config: ExperimentConfig) -> None:
        super().__init__(config)
        self.container_name = self.SERVICE_CONTAINER_MAP.get(self.target_service)
        if not self.container_name:
            raise ValueError(f"Unknown or non-containerized target service: '{self.target_service}'")
        self._initial_state: Optional[Dict[str, Any]] = None

    def _inspect_container(self) -> Dict[str, Any]:
        """Runs docker inspect to query current container state and health."""
        cmd = ["docker", "inspect", self.container_name]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            return {"exists": False, "running": False, "status": "not_found"}
        try:
            data = json.loads(res.stdout)[0]
            state = data.get("State", {})
            return {
                "exists": True,
                "running": state.get("Running", False),
                "status": state.get("Status", "unknown"),
                "health": state.get("Health", {}).get("Status", "none"),
                "exit_code": state.get("ExitCode", 0),
            }
        except Exception:
            return {"exists": True, "running": False, "status": "parse_error"}

    def verify_preconditions(self) -> bool:
        """Confirms that the target container exists, is running, and is healthy."""
        status = self._inspect_container()
        self._initial_state = status
        is_ready = status.get("exists", False) and status.get("running", False)
        # If container has healthcheck, ensure it is healthy
        if status.get("health") not in ("healthy", "none"):
            is_ready = False
        return is_ready

    def activate(self) -> bool:
        """Gracefully stops the target container using docker compose."""
        timeout_sec = self.config.fault_parameters.get("stop_timeout_seconds", 5)
        cmd = ["docker", "compose", "stop", "-t", str(timeout_sec), self.target_service]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            return False

        # Validate that the container is actually not running
        status = self._inspect_container()
        return not status.get("running", True)

    def terminate(self) -> bool:
        """Restores the stopped container via docker compose start."""
        cmd = ["docker", "compose", "start", self.target_service]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return res.returncode == 0

    def verify_cleanup(self, max_wait_seconds: float = 30.0) -> bool:
        """Polls until the container is running and healthy (or passes deadline)."""
        deadline = time.monotonic() + max_wait_seconds
        while time.monotonic() < deadline:
            status = self._inspect_container()
            if status.get("running", False):
                health = status.get("health", "none")
                if health in ("healthy", "none"):
                    return True
            time.sleep(1.0)
        return False

    def emergency_cleanup(self) -> bool:
        """Emergency fallback: forces docker compose up -d for the service."""
        cmd = ["docker", "compose", "up", "-d", self.target_service]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return res.returncode == 0

    def get_status(self) -> Dict[str, Any]:
        return self._inspect_container()
