"""Unit tests for fault adapters using mocked Docker subprocess responses."""

from unittest.mock import patch, MagicMock
from fault_injector.core.config import ExperimentConfig, FaultType
from fault_injector.adapters.service_crash import ServiceCrashAdapter
from fault_injector.adapters.traffic_load import TrafficLoadAdapter


def test_service_crash_preconditions_mock():
    cfg = ExperimentConfig(
        scenario_id="SCN_MOCK_CRASH",
        fault_type=FaultType.SERVICE_CRASH,
        target_service="web-service",
    )
    adapter = ServiceCrashAdapter(cfg)

    # Mock docker inspect returning running=True, health=healthy
    mock_inspect = MagicMock()
    mock_inspect.returncode = 0
    mock_inspect.stdout = '[{"State": {"Running": true, "Status": "running", "Health": {"Status": "healthy"}}}]'

    with patch("subprocess.run", return_value=mock_inspect):
        assert adapter.verify_preconditions() is True


def test_traffic_load_rejects_external_hosts():
    import pytest
    cfg = ExperimentConfig(
        scenario_id="SCN_MOCK_TRAFFIC",
        fault_type=FaultType.TRAFFIC_OVERLOAD,
        target_service="api-gateway",
        fault_parameters={"target_url": "https://google.com"},
    )
    with pytest.raises(ValueError) as exc_info:
        TrafficLoadAdapter(cfg)
    assert "Prohibited traffic target" in str(exc_info.value)


def test_baseline_adapter_noop():
    from fault_injector.adapters.baseline import BaselineAdapter
    cfg = ExperimentConfig(
        scenario_id="SCN_NORMAL_BASELINE",
        fault_type=FaultType.NONE,
        target_service="api-gateway",
        health_check_targets=[],
    )
    adapter = BaselineAdapter(cfg)
    assert adapter.verify_preconditions() is True
    assert adapter.activate() is True
    assert adapter.terminate() is True
    assert adapter.verify_cleanup() is True
    assert adapter.get_status()["mode"] == "OBSERVATIONAL_CONTROL"
