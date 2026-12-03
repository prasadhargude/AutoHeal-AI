"""Experiment Lifecycle State Machine.

Maintains explicit state transitions and ensures that an experiment
cannot skip preflight, baseline, cleanup, or validation steps.
"""

from __future__ import annotations

from enum import Enum
from typing import Dict, Set


class ExperimentState(str, Enum):
    """Lifecycle states of an AutoHeal AI fault injection run."""
    CREATED = "CREATED"
    PREFLIGHT = "PREFLIGHT"
    BASELINE = "BASELINE"
    INJECTING = "INJECTING"
    FAULT_ACTIVE = "FAULT_ACTIVE"
    POST_FAULT_OBSERVATION = "POST_FAULT_OBSERVATION"
    VALIDATING = "VALIDATING"
    COMPLETED = "COMPLETED"
    ABORTED = "ABORTED"
    FAILED = "FAILED"
    CLEANUP_REQUIRED = "CLEANUP_REQUIRED"
    INVALID_DATA = "INVALID_DATA"


class StateTransitionError(Exception):
    """Raised when an illegal state transition is attempted."""
    pass


class StateMachine:
    """Explicit state machine enforcing the lifecycle of an experiment run."""

    ALLOWED_TRANSITIONS: Dict[ExperimentState, Set[ExperimentState]] = {
        ExperimentState.CREATED: {
            ExperimentState.PREFLIGHT,
            ExperimentState.ABORTED,
        },
        ExperimentState.PREFLIGHT: {
            ExperimentState.BASELINE,
            ExperimentState.FAILED,
            ExperimentState.ABORTED,
        },
        ExperimentState.BASELINE: {
            ExperimentState.INJECTING,
            ExperimentState.FAILED,
            ExperimentState.ABORTED,
        },
        ExperimentState.INJECTING: {
            ExperimentState.FAULT_ACTIVE,
            ExperimentState.FAILED,
            ExperimentState.CLEANUP_REQUIRED,
        },
        ExperimentState.FAULT_ACTIVE: {
            ExperimentState.POST_FAULT_OBSERVATION,
            ExperimentState.CLEANUP_REQUIRED,
            ExperimentState.FAILED,
        },
        ExperimentState.POST_FAULT_OBSERVATION: {
            ExperimentState.VALIDATING,
            ExperimentState.CLEANUP_REQUIRED,
            ExperimentState.FAILED,
        },
        ExperimentState.VALIDATING: {
            ExperimentState.COMPLETED,
            ExperimentState.INVALID_DATA,
            ExperimentState.FAILED,
            ExperimentState.CLEANUP_REQUIRED,
        },
        # Terminal states
        ExperimentState.COMPLETED: set(),
        ExperimentState.ABORTED: set(),
        ExperimentState.FAILED: {ExperimentState.CLEANUP_REQUIRED},
        ExperimentState.CLEANUP_REQUIRED: {ExperimentState.FAILED, ExperimentState.ABORTED},
        ExperimentState.INVALID_DATA: set(),
    }

    def __init__(self, initial_state: ExperimentState = ExperimentState.CREATED) -> None:
        self._current_state = initial_state
        self._history: list[tuple[ExperimentState, float]] = []

    @property
    def current_state(self) -> ExperimentState:
        return self._current_state

    @property
    def is_terminal(self) -> bool:
        return len(self.ALLOWED_TRANSITIONS.get(self._current_state, set())) == 0

    def transition_to(self, new_state: ExperimentState) -> None:
        """Transitions to the target state if the edge is permitted."""
        allowed = self.ALLOWED_TRANSITIONS.get(self._current_state, set())
        if new_state not in allowed:
            raise StateTransitionError(
                f"Illegal transition from '{self._current_state.value}' to '{new_state.value}'. "
                f"Allowed destinations: {sorted(s.value for s in allowed)}"
            )
        self._current_state = new_state
