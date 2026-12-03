"""Abstract Base Class for Fault Injection Adapters.

Every adapter implements bounded activation, deterministic termination,
and verified restoration of the modified targets.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict
from fault_injector.core.config import ExperimentConfig


class FaultAdapter(ABC):
    """Abstract interface for all controlled fault injection mechanisms."""

    def __init__(self, config: ExperimentConfig) -> None:
        self.config = config

    @property
    def scenario_id(self) -> str:
        return self.config.scenario_id

    @property
    def fault_type(self) -> str:
        return self.config.fault_type.value

    @property
    def target_service(self) -> str:
        return self.config.target_service

    @abstractmethod
    def verify_preconditions(self) -> bool:
        """Verifies that the target service and dependencies exist and are in healthy state."""
        pass

    @abstractmethod
    def activate(self) -> bool:
        """Injects or begins the fault scenario. Must be bounded and safe."""
        pass

    @abstractmethod
    def terminate(self) -> bool:
        """Removes the fault condition and begins target restoration."""
        pass

    @abstractmethod
    def verify_cleanup(self) -> bool:
        """Verifies that the system has returned to healthy state."""
        pass

    @abstractmethod
    def emergency_cleanup(self) -> bool:
        """Forced restoration called by watchdog or exception handlers."""
        pass

    @abstractmethod
    def get_status(self) -> Dict[str, Any]:
        """Returns observable diagnostic status of the target."""
        pass
