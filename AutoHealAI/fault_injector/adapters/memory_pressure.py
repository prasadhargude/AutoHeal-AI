"""Memory Pressure Fault Adapter.

Spawns a bounded worker container that allocates a controlled amount of memory
under strict container memory ceilings without threatening host stability.
"""

from __future__ import annotations

import subprocess
import time
from typing import Any, Dict
from fault_injector.adapters.base import FaultAdapter
from fault_injector.core.config import ExperimentConfig


class MemoryPressureAdapter(FaultAdapter):
    """Generates bounded container memory pressure."""

    WORKER_IMAGE = "python:3.11-slim"
    WORKER_CONTAINER = "autoheal-stress-mem"

    def __init__(self, config: ExperimentConfig) -> None:
        super().__init__(config)
        self.worker_container = self.config.fault_parameters.get(
            "worker_container_name", self.WORKER_CONTAINER
        )
        self.memory_limit_mb = int(self.config.fault_parameters.get("memory_limit_mb", 256))

    def verify_preconditions(self) -> bool:
        cmd = ["docker", "ps", "-q", "-f", f"name={self.worker_container}"]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode == 0 and res.stdout.strip():
            self.emergency_cleanup()
        return True

    def activate(self) -> bool:
        alloc_mb = min(self.memory_limit_mb - 32, 200)
        max_run_sec = int(self.config.duration_seconds + 5)
        # Allocate bytes in memory and hold until timeout
        script = f"import time; b = bytearray({alloc_mb} * 1024 * 1024); time.sleep({max_run_sec})"
        cmd = [
            "docker", "run", "-d",
            "--name", self.worker_container,
            "--network", "autoheal-network",
            f"--memory={self.memory_limit_mb}m",
            "--rm",
            self.WORKER_IMAGE,
            "python", "-c", script,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return res.returncode == 0

    def terminate(self) -> bool:
        cmd = ["docker", "rm", "-f", self.worker_container]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return res.returncode == 0

    def verify_cleanup(self) -> bool:
        cmd = ["docker", "ps", "-q", "-f", f"name={self.worker_container}"]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return res.stdout.strip() == ""

    def emergency_cleanup(self) -> bool:
        return self.terminate()

    def get_status(self) -> Dict[str, Any]:
        cmd = ["docker", "inspect", self.worker_container]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return {"running": res.returncode == 0}
