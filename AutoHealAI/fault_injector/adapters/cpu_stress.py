"""CPU Stress Fault Adapter.

Spawns an isolated, bounded worker container with strictly limited CPU cores
and execution timeout to generate controlled CPU contention without host destabilization.
"""

from __future__ import annotations

import subprocess
import time
from typing import Any, Dict
from fault_injector.adapters.base import FaultAdapter
from fault_injector.core.config import ExperimentConfig


class CpuStressAdapter(FaultAdapter):
    """Spawns and monitors a bounded container generating CPU pressure."""

    WORKER_IMAGE = "python:3.11-slim"
    WORKER_CONTAINER = "autoheal-stress-cpu"

    def __init__(self, config: ExperimentConfig) -> None:
        super().__init__(config)
        self.worker_container = self.config.fault_parameters.get(
            "worker_container_name", self.WORKER_CONTAINER
        )
        self.cpu_cores = str(self.config.fault_parameters.get("cpu_cores", 1.0))

    def verify_preconditions(self) -> bool:
        """Confirms that no dangling stress worker is already running."""
        cmd = ["docker", "ps", "-q", "-f", f"name={self.worker_container}"]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode == 0 and res.stdout.strip():
            # Clean up dangling worker if left over
            self.emergency_cleanup()
        return True

    def activate(self) -> bool:
        """Spawns the bounded CPU stress worker container."""
        # Calculate execution timeout slightly longer than duration for safety
        max_run_sec = int(self.config.duration_seconds + 5)
        # Python busy loop with internal timeout
        script = f"import time; end = time.time() + {max_run_sec}; [x*x for _ in iter(lambda: time.time() < end, False)]"
        cmd = [
            "docker", "run", "-d",
            "--name", self.worker_container,
            "--network", "autoheal-network",
            f"--cpus={self.cpu_cores}",
            "--rm",
            self.WORKER_IMAGE,
            "python", "-c", script,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return res.returncode == 0

    def terminate(self) -> bool:
        """Stops and removes the CPU worker container."""
        cmd = ["docker", "rm", "-f", self.worker_container]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return res.returncode == 0

    def verify_cleanup(self) -> bool:
        """Verifies the worker container is stopped and removed."""
        cmd = ["docker", "ps", "-q", "-f", f"name={self.worker_container}"]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return res.stdout.strip() == ""

    def emergency_cleanup(self) -> bool:
        return self.terminate()

    def get_status(self) -> Dict[str, Any]:
        cmd = ["docker", "inspect", self.worker_container]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return {"running": res.returncode == 0}
