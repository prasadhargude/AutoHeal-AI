"""Normal Baseline Observational Control Adapter.

Coordinates pure observational episodes with zero fault injection,
serving as an empirical healthy control baseline under continuous traffic.
"""

from __future__ import annotations

import time
from typing import Any, Dict
import requests

from fault_injector.adapters.base import FaultAdapter
from fault_injector.core.config import ExperimentConfig


class BaselineAdapter(FaultAdapter):
    """Observational control adapter that injects zero faults into the cluster."""

    def __init__(self, config: ExperimentConfig) -> None:
        super().__init__(config)

    def verify_preconditions(self) -> bool:
        """Confirms that the target endpoints respond with HTTP 200."""
        for target in self.config.health_check_targets:
            try:
                resp = requests.get(target, timeout=2.0)
                if resp.status_code != 200:
                    return False
            except Exception:
                return False
        return True

    def activate(self) -> bool:
        """Observational control: performs zero fault injection."""
        return True

    def terminate(self) -> bool:
        """Observational control: zero cleanup needed."""
        return True

    def verify_cleanup(self, max_wait_seconds: float = 30.0) -> bool:
        """Verifies endpoints remain healthy."""
        return self.verify_preconditions()

    def emergency_cleanup(self) -> bool:
        return True

    def get_status(self) -> Dict[str, Any]:
        return {
            "mode": "OBSERVATIONAL_CONTROL",
            "fault_injected": False,
            "status": "HEALTHY",
        }
