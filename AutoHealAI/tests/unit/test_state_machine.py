"""Unit tests for the experiment lifecycle state machine."""

import pytest
from fault_injector.core.state_machine import ExperimentState, StateMachine, StateTransitionError


def test_valid_lifecycle_progression():
    sm = StateMachine()
    assert sm.current_state == ExperimentState.CREATED

    sm.transition_to(ExperimentState.PREFLIGHT)
    assert sm.current_state == ExperimentState.PREFLIGHT

    sm.transition_to(ExperimentState.BASELINE)
    assert sm.current_state == ExperimentState.BASELINE

    sm.transition_to(ExperimentState.INJECTING)
    assert sm.current_state == ExperimentState.INJECTING

    sm.transition_to(ExperimentState.FAULT_ACTIVE)
    assert sm.current_state == ExperimentState.FAULT_ACTIVE

    sm.transition_to(ExperimentState.POST_FAULT_OBSERVATION)
    assert sm.current_state == ExperimentState.POST_FAULT_OBSERVATION

    sm.transition_to(ExperimentState.VALIDATING)
    assert sm.current_state == ExperimentState.VALIDATING

    sm.transition_to(ExperimentState.COMPLETED)
    assert sm.current_state == ExperimentState.COMPLETED
    assert sm.is_terminal is True


def test_illegal_transition_rejection():
    sm = StateMachine()
    with pytest.raises(StateTransitionError):
        # Cannot jump from CREATED directly to FAULT_ACTIVE
        sm.transition_to(ExperimentState.FAULT_ACTIVE)

    with pytest.raises(StateTransitionError):
        # Cannot jump from CREATED directly to COMPLETED
        sm.transition_to(ExperimentState.COMPLETED)


def test_abort_from_preflight():
    sm = StateMachine()
    sm.transition_to(ExperimentState.PREFLIGHT)
    sm.transition_to(ExperimentState.ABORTED)
    assert sm.current_state == ExperimentState.ABORTED
    assert sm.is_terminal is True
