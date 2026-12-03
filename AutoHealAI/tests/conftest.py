"""Pytest root configuration and fixtures for AutoHeal AI test suites.

Enforces safe test isolation invariants:
- Default AUTOHEAL_RECOVERY_ENABLED=true for existing dry-run controller test suite,
  allowing full lifecycle dry-run validation without mutation.
- Dedicated interlock tests can override or delete this environment variable.
- Shared telemetry fixtures for nominal, crash, and database outage windows.
"""

from __future__ import annotations

import os
from typing import Any, Dict
import pytest


@pytest.fixture(autouse=True)
def default_recovery_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide AUTOHEAL_RECOVERY_ENABLED=true by default during unit tests.

    Tests that verify emergency-disabled behavior explicitly delete or modify
    this variable via monkeypatch.
    """
    monkeypatch.setenv("AUTOHEAL_RECOVERY_ENABLED", "true")


@pytest.fixture
def nominal_window() -> Dict[str, Any]:
    """Nominal system telemetry window."""
    return {
        "gw_availability": 1.0,
        "gw_request_rate": 5.0,
        "gw_http_5xx_rate": 0.0,
        "gw_cpu_utilization": 0.05,
        "gw_process_memory_rss_bytes": 90000000.0,
        "gw_trace_span_count": 10.0,
        "gw_error_log_count": 0.0,
        "web_availability": 1.0,
        "web_request_rate": 4.0,
        "web_http_5xx_rate": 0.0,
        "web_cpu_utilization": 0.03,
        "web_process_memory_rss_bytes": 140000000.0,
        "web_trace_span_count": 0.0,
        "web_error_log_count": 0.0,
        "ai_availability": 1.0,
        "ai_request_rate": 2.0,
        "ai_http_5xx_rate": 0.0,
        "ai_cpu_utilization": 0.015,
        "ai_process_memory_rss_bytes": 65000000.0,
        "ai_trace_span_count": 0.0,
        "ai_error_log_count": 0.0,
        "pg_trace_span_count": 0.0,
        "pg_error_log_count": 0.0,
    }


@pytest.fixture
def web_crash_window() -> Dict[str, Any]:
    """Telemetry window for an active web-service crash (derived from genuine dataset episode)."""
    return {
        "gw_availability": 1.0,
        "gw_request_rate": 0.4,
        "gw_http_5xx_rate": 0.4,
        "gw_cpu_utilization": 0.017,
        "gw_process_memory_rss_bytes": 91865088.0,
        "gw_trace_span_count": 0.0,
        "gw_error_log_count": 0.0,
        "web_availability": 0.0,
        "web_request_rate": 0.0,
        "web_http_5xx_rate": 0.0,
        "web_cpu_utilization": 0.0,
        "web_process_memory_rss_bytes": 0.0,
        "web_trace_span_count": 0.0,
        "web_error_log_count": 0.0,
        "ai_availability": 1.0,
        "ai_request_rate": 0.8,
        "ai_http_5xx_rate": 0.0,
        "ai_cpu_utilization": 0.006,
        "ai_process_memory_rss_bytes": 67514368.0,
        "ai_trace_span_count": 0.0,
        "ai_error_log_count": 0.0,
        "pg_trace_span_count": 0.0,
        "pg_error_log_count": 0.0,
    }


@pytest.fixture
def db_outage_window() -> Dict[str, Any]:
    """Telemetry window for a PostgreSQL outage."""
    return {
        "gw_availability": 1.0,
        "gw_request_rate": 5.2,
        "gw_http_5xx_rate": 0.60,
        "gw_cpu_utilization": 0.07,
        "gw_process_memory_rss_bytes": 92000000.0,
        "gw_trace_span_count": 15.0,
        "gw_error_log_count": 6.0,
        "web_availability": 1.0,
        "web_request_rate": 3.8,
        "web_http_5xx_rate": 0.55,
        "web_cpu_utilization": 0.04,
        "web_process_memory_rss_bytes": 145000000.0,
        "web_trace_span_count": 0.0,
        "web_error_log_count": 12.0,
        "ai_availability": 1.0,
        "ai_request_rate": 1.8,
        "ai_http_5xx_rate": 0.0,
        "ai_cpu_utilization": 0.012,
        "ai_process_memory_rss_bytes": 65000000.0,
        "ai_trace_span_count": 0.0,
        "ai_error_log_count": 0.0,
        "pg_trace_span_count": 0.0,
        "pg_error_log_count": 5.0,
    }
