"""PostgreSQL Database Outage Fault Adapter.

Controls bounded unavailability of PostgreSQL while preserving volume data
and ensuring ground truth is logged to the independent host journal.
"""

from __future__ import annotations

import subprocess
import time
from typing import Any, Dict
from fault_injector.adapters.base import FaultAdapter
from fault_injector.core.config import ExperimentConfig


class DatabaseOutageAdapter(FaultAdapter):
    """Controls the bounded stop and verified recovery of the PostgreSQL container."""

    CONTAINER_NAME = "autoheal-postgres"

    def __init__(self, config: ExperimentConfig) -> None:
        super().__init__(config)

    def _check_db_ready(self) -> bool:
        cmd = [
            "docker", "exec", self.CONTAINER_NAME,
            "pg_isready", "-U", "autoheal_user", "-d", "autoheal",
        ]
        res = subprocess.run(cmd, capture_output=True, check=False)
        return res.returncode == 0

    def verify_preconditions(self) -> bool:
        """Confirms that PostgreSQL is running and ready."""
        try:
            return self._check_db_ready()
        except Exception:
            return False

    def activate(self) -> bool:
        """Stops the PostgreSQL container gracefully."""
        timeout_sec = self.config.fault_parameters.get("stop_timeout_seconds", 5)
        cmd = ["docker", "compose", "stop", "-t", str(timeout_sec), "postgres"]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return res.returncode == 0

    def terminate(self) -> bool:
        """Starts the PostgreSQL container back up."""
        cmd = ["docker", "compose", "start", "postgres"]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return res.returncode == 0

    def verify_cleanup(self, max_wait_seconds: float = 30.0) -> bool:
        """Polls pg_isready until the database is ready for queries."""
        deadline = time.monotonic() + max_wait_seconds
        while time.monotonic() < deadline:
            try:
                if self._check_db_ready():
                    return True
            except Exception:
                pass
            time.sleep(1.0)
        return False

    def emergency_cleanup(self) -> bool:
        cmd = ["docker", "compose", "up", "-d", "postgres"]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return res.returncode == 0

    def get_status(self) -> Dict[str, Any]:
        return {"ready": self._check_db_ready()}
