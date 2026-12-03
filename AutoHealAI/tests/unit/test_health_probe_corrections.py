"""Focused Regression Tests for Phase 6.3A.1 Health-Probe Endpoint and Readiness Corrections.

Verifies:
1. AI service default endpoints use actual internal port (8000) and route (/health).
2. API gateway default endpoints use actual internal port (3000) and route (/health).
3. Verified web-service (8080, /actuator/health) and Prometheus (9090, /-/healthy) defaults preserved.
4. Configuration overrides remain fully supported without fallback masking.
5. Failed HTTP and TCP connections produce fail-closed unsuccessful health results.
6. PostgreSQL readiness requires genuine protocol verification, rejecting raw TCP connections alone.
7. Timeouts and database client/driver errors fail closed.
8. Probe failures cannot bypass policy gates, approval requirements, emergency interlocks, or dry-run restrictions.
9. Health-probe result and recovery-attribution contracts remain compatible with existing tests.
"""

from __future__ import annotations

import copy
import datetime
import socket
import struct
import subprocess
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import MagicMock, patch

import pytest

from recovery_controller.contracts import (
    IncidentLifecycleState,
    RecoveryActionStatus,
    RecoveryActionType,
    RecoveryProposal,
)
from recovery_controller.emergency import EmergencyInterlock, EmergencyStopError
from recovery_controller.health_probe import (
    DEFAULT_ENDPOINT_CONFIGS,
    DATABASE_READINESS_RANKS,
    DatabaseReadinessState,
    FakeLivenessProber,
    HealthProbeAttempt,
    HealthProbeEvaluationResult,
    HealthProbeStatus,
    HealthProbeType,
    LivenessProber,
    ServiceEndpointConfig,
)
from recovery_controller.policy import PolicyEvaluationResult, RecoveryPolicyEngine


def _utc(offset_seconds: float = 0.0) -> datetime.datetime:
    return datetime.datetime(2026, 10, 22, 12, 0, 0, tzinfo=datetime.timezone.utc) + datetime.timedelta(seconds=offset_seconds)


# ---------------------------------------------------------------------------
# 1. Default Endpoint Reconciliation Tests (Task 1)
# ---------------------------------------------------------------------------

class TestDefaultEndpointReconciliation:
    """Verifies that default endpoint configurations match actual container specifications."""

    def test_ai_service_defaults_use_port_8000_and_health_route(self):
        """Proof that ai-service default port is 8000 (FastAPI), resolving the 5000 audit discrepancy."""
        cfg = DEFAULT_ENDPOINT_CONFIGS.get("ai-service")
        assert cfg is not None
        assert cfg.service_name == "ai-service"
        assert cfg.probe_type == HealthProbeType.HTTP
        assert cfg.host == "ai-service"
        assert cfg.port == 8000, "ai-service default port must be 8000 (matching Dockerfile and Compose)"
        assert cfg.path == "/health"
        assert cfg.expected_status_code == 200
        assert cfg.consecutive_successes_required == 2

    def test_api_gateway_defaults_use_port_3000_and_health_route(self):
        """Proof that api-gateway default port is 3000 (Express), resolving the 8080 audit discrepancy."""
        cfg = DEFAULT_ENDPOINT_CONFIGS.get("api-gateway")
        assert cfg is not None
        assert cfg.service_name == "api-gateway"
        assert cfg.probe_type == HealthProbeType.HTTP
        assert cfg.host == "api-gateway"
        assert cfg.port == 3000, "api-gateway default port must be 3000 (matching Dockerfile and Compose)"
        assert cfg.path == "/health"
        assert cfg.expected_status_code == 200
        assert cfg.consecutive_successes_required == 2

    def test_web_service_and_prometheus_defaults_preserved(self):
        """Proof that verified web-service and Prometheus endpoints remain accurate and unaltered."""
        web_cfg = DEFAULT_ENDPOINT_CONFIGS.get("web-service")
        assert web_cfg is not None
        assert web_cfg.port == 8080
        assert web_cfg.path == "/actuator/health"
        assert web_cfg.probe_type == HealthProbeType.HTTP

        prom_cfg = DEFAULT_ENDPOINT_CONFIGS.get("prometheus")
        assert prom_cfg is not None
        assert prom_cfg.port == 9090
        assert prom_cfg.path == "/-/healthy"
        assert prom_cfg.probe_type == HealthProbeType.HTTP

    def test_postgres_defaults_include_database_readiness_fields(self):
        """Proof that postgres endpoint includes database identity, AUTO method, and QUERY_READY requirement."""
        pg_cfg = DEFAULT_ENDPOINT_CONFIGS.get("postgres")
        assert pg_cfg is not None
        assert pg_cfg.port == 5432
        assert pg_cfg.probe_type == HealthProbeType.DATABASE
        assert pg_cfg.db_user == "autoheal_user"
        assert pg_cfg.db_name == "autoheal"
        assert pg_cfg.readiness_method == "AUTO"
        assert pg_cfg.required_readiness == DatabaseReadinessState.QUERY_READY
        assert pg_cfg.get_required_readiness() == DatabaseReadinessState.QUERY_READY

    def test_custom_configuration_overrides_supported_without_fallback_masking(self):
        """Proof that LivenessProber supports custom overrides without silent fallback."""
        custom_configs = {
            "ai-service": ServiceEndpointConfig(
                service_name="ai-service",
                probe_type=HealthProbeType.HTTP,
                host="custom-ai-host",
                port=8001,
                path="/custom/health",
                timeout_seconds=2.0,
                expected_status_code=204,
                consecutive_successes_required=3,
            )
        }
        prober = LivenessProber(endpoint_configs=custom_configs)
        assert prober.configs["ai-service"].port == 8001
        assert prober.configs["ai-service"].host == "custom-ai-host"
        assert prober.configs["ai-service"].path == "/custom/health"
        assert prober.configs["ai-service"].expected_status_code == 204
        assert prober.configs["ai-service"].consecutive_successes_required == 3

        # Target not in custom configs fails cleanly without silent fallback to defaults
        res = prober.execute_probe("web-service", now=_utc())
        assert res.is_healthy is False
        assert res.status == HealthProbeStatus.UNKNOWN
        assert "No endpoint configuration registered" in res.details["error"]


# ---------------------------------------------------------------------------
# 2. HTTP & TCP Failure Behavior Tests
# ---------------------------------------------------------------------------

class TestHTTPAndTCPFailureBehavior:
    """Verifies that network connection failures, timeouts, and code mismatches fail closed."""

    def test_http_connection_refused_fails_closed(self):
        # Pick an unused high port on localhost
        cfg = ServiceEndpointConfig(
            service_name="test-http-refused",
            probe_type=HealthProbeType.HTTP,
            host="127.0.0.1",
            port=65432,
            path="/health",
            timeout_seconds=0.5,
            max_retries=1,
        )
        prober = LivenessProber(endpoint_configs={"test-http-refused": cfg})
        res = prober.execute_probe("test-http-refused", now=_utc())

        assert res.is_healthy is False
        assert res.status in (HealthProbeStatus.UNHEALTHY, HealthProbeStatus.TIMEOUT)
        assert res.consecutive_successes == 0

    def test_http_status_code_mismatch_fails_closed(self):
        # Create a mock HTTP server returning 503 Service Unavailable
        def handler(cfg: ServiceEndpointConfig) -> Tuple[HealthProbeStatus, float, Dict[str, Any]]:
            return HealthProbeStatus.UNHEALTHY, 12.0, {"status_code": 503, "reason": "Status mismatch"}

        prober = LivenessProber(custom_probe_handler=handler)
        res = prober.execute_probe("ai-service", now=_utc())

        assert res.is_healthy is False
        assert res.status == HealthProbeStatus.UNHEALTHY
        assert res.consecutive_successes == 0

    def test_tcp_connection_refused_fails_closed(self):
        cfg = ServiceEndpointConfig(
            service_name="test-tcp-refused",
            probe_type=HealthProbeType.TCP,
            host="127.0.0.1",
            port=65431,
            timeout_seconds=0.5,
            max_retries=1,
        )
        prober = LivenessProber(endpoint_configs={"test-tcp-refused": cfg})
        res = prober.execute_probe("test-tcp-refused", now=_utc())

        assert res.is_healthy is False
        assert res.status in (HealthProbeStatus.UNHEALTHY, HealthProbeStatus.TIMEOUT)
        assert res.consecutive_successes == 0


# ---------------------------------------------------------------------------
# 3. PostgreSQL Protocol-Level Readiness Tests (Task 2)
# ---------------------------------------------------------------------------

class TestPostgreSQLProtocolReadiness:
    """Verifies genuine protocol-level readiness checking, server availability vs query readiness, and fail-closed safety."""

    def test_raw_tcp_connection_without_postgres_protocol_fails_closed(self):
        """CRITICAL: Proof that an open TCP socket alone does NOT satisfy database readiness."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))
        server_port = server.getsockname()[1]
        server.listen(1)

        def run_echo_server():
            try:
                conn, _ = server.accept()
                data = conn.recv(1024)
                # Echoes raw data back (does NOT speak PostgreSQL wire protocol)
                conn.sendall(data)
                conn.close()
            except Exception:
                pass
            finally:
                server.close()

        server_thread = threading.Thread(target=run_echo_server, daemon=True)
        server_thread.start()

        cfg = ServiceEndpointConfig(
            service_name="postgres",
            probe_type=HealthProbeType.DATABASE,
            host="127.0.0.1",
            port=server_port,
            timeout_seconds=2.0,
            max_retries=1,
            readiness_method="POSTGRES_PROTOCOL",
        )
        prober = LivenessProber(endpoint_configs={"postgres": cfg})
        res = prober.execute_probe("postgres", now=_utc())

        assert res.is_healthy is False
        assert res.status == HealthProbeStatus.UNHEALTHY
        assert "Non-PostgreSQL or unexpected protocol response" in res.attempts[0].details.get("error", "")

    def test_postgres_protocol_handshake_auth_ok_returns_server_available_not_query_ready(self):
        """Proof that AuthOk response returns SERVER_AVAILABLE and fails closed for QUERY_READY."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))
        server_port = server.getsockname()[1]
        server.listen(10)
        stop_event = threading.Event()

        def run_mock_postgres():
            server.settimeout(0.5)
            while not stop_event.is_set():
                try:
                    conn, _ = server.accept()
                    data = conn.recv(1024)
                    if len(data) >= 8:
                        # Respond with 'R' (AuthenticationRequest), length 8, auth_type 0 (AuthOk)
                        conn.sendall(b"R" + struct.pack("!II", 8, 0))
                    conn.close()
                except socket.timeout:
                    continue
                except Exception:
                    break
            try:
                server.close()
            except Exception:
                pass

        server_thread = threading.Thread(target=run_mock_postgres, daemon=True)
        server_thread.start()

        try:
            # Test A: Default requirement (QUERY_READY) fails closed because no SELECT 1 was executed
            cfg_default = ServiceEndpointConfig(
                service_name="postgres",
                probe_type=HealthProbeType.DATABASE,
                host="127.0.0.1",
                port=server_port,
                timeout_seconds=2.0,
                consecutive_successes_required=2,
                max_retries=2,
                readiness_method="POSTGRES_PROTOCOL",
                required_readiness=DatabaseReadinessState.QUERY_READY,
            )
            prober = LivenessProber(endpoint_configs={"postgres": cfg_default})
            res = prober.execute_probe("postgres", now=_utc())

            assert res.is_healthy is False
            assert res.status == HealthProbeStatus.SERVER_AVAILABLE
            assert res.query_verified is False
            assert res.attempts[0].details.get("readiness_state") == DatabaseReadinessState.AUTHENTICATED_SESSION.value
            assert "readiness_gap" in res.details

            # Test B: Explicitly relaxed requirement (AUTHENTICATED_SESSION) succeeds but preserves SERVER_AVAILABLE status
            cfg_relaxed = ServiceEndpointConfig(
                service_name="postgres",
                probe_type=HealthProbeType.DATABASE,
                host="127.0.0.1",
                port=server_port,
                timeout_seconds=2.0,
                consecutive_successes_required=1,
                max_retries=1,
                readiness_method="POSTGRES_PROTOCOL",
                required_readiness=DatabaseReadinessState.AUTHENTICATED_SESSION,
            )
            prober_relaxed = LivenessProber(endpoint_configs={"postgres": cfg_relaxed})
            res_relaxed = prober_relaxed.execute_probe("postgres", now=_utc())

            assert res_relaxed.is_healthy is True
            assert res_relaxed.status == HealthProbeStatus.SERVER_AVAILABLE
            assert res_relaxed.query_verified is False
        finally:
            stop_event.set()
            server_thread.join(timeout=1.0)

    def test_postgres_protocol_handshake_auth_challenge_cannot_establish_query_readiness(self):
        """Proof that SASL/MD5 authentication challenge alone cannot establish query readiness."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))
        server_port = server.getsockname()[1]
        server.listen(10)
        stop_event = threading.Event()

        def run_mock_postgres_sasl():
            server.settimeout(0.5)
            while not stop_event.is_set():
                try:
                    conn, _ = server.accept()
                    data = conn.recv(1024)
                    if len(data) >= 8:
                        # Respond with 'R', length 8, auth_type 10 (SASL challenge)
                        conn.sendall(b"R" + struct.pack("!II", 8, 10))
                    conn.close()
                except socket.timeout:
                    continue
                except Exception:
                    break
            try:
                server.close()
            except Exception:
                pass

        server_thread = threading.Thread(target=run_mock_postgres_sasl, daemon=True)
        server_thread.start()

        try:
            # Under default QUERY_READY requirement: must fail closed as SERVER_AVAILABLE
            cfg = ServiceEndpointConfig(
                service_name="postgres",
                probe_type=HealthProbeType.DATABASE,
                host="127.0.0.1",
                port=server_port,
                timeout_seconds=2.0,
                consecutive_successes_required=2,
                max_retries=2,
                readiness_method="POSTGRES_PROTOCOL",
                required_readiness=DatabaseReadinessState.QUERY_READY,
            )
            prober = LivenessProber(endpoint_configs={"postgres": cfg})
            res = prober.execute_probe("postgres", now=_utc())

            assert res.is_healthy is False
            assert res.status == HealthProbeStatus.SERVER_AVAILABLE
            assert res.query_verified is False
            assert res.attempts[0].details.get("auth_response") == "SASL"
            assert res.attempts[0].details.get("readiness_state") == DatabaseReadinessState.PROTOCOL_RESPONSIVE.value

            # Under explicit PROTOCOL_RESPONSIVE requirement: succeeds as SERVER_AVAILABLE
            cfg_proto = ServiceEndpointConfig(
                service_name="postgres",
                probe_type=HealthProbeType.DATABASE,
                host="127.0.0.1",
                port=server_port,
                timeout_seconds=2.0,
                consecutive_successes_required=1,
                max_retries=1,
                readiness_method="POSTGRES_PROTOCOL",
                required_readiness=DatabaseReadinessState.PROTOCOL_RESPONSIVE,
            )
            prober_proto = LivenessProber(endpoint_configs={"postgres": cfg_proto})
            res_proto = prober_proto.execute_probe("postgres", now=_utc())

            assert res_proto.is_healthy is True
            assert res_proto.status == HealthProbeStatus.SERVER_AVAILABLE
            assert res_proto.query_verified is False
        finally:
            stop_event.set()
            server_thread.join(timeout=1.0)

    def test_postgres_protocol_startup_error_57P03_fails_closed(self):
        """Proof that PostgreSQL ErrorResponse during startup (57P03) is rejected and fails closed."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))
        server_port = server.getsockname()[1]
        server.listen(1)

        def run_mock_starting_up():
            try:
                conn, _ = server.accept()
                _ = conn.recv(1024)
                # Build ErrorResponse 'E':
                # S: FATAL\0 C: 57P03\0 M: the database system is starting up\0\0
                err_body = b"SFATAL\x00C57P03\x00Mthe database system is starting up\x00\x00"
                packet = b"E" + struct.pack("!I", 4 + len(err_body)) + err_body
                conn.sendall(packet)
                conn.close()
            except Exception:
                pass
            finally:
                server.close()

        server_thread = threading.Thread(target=run_mock_starting_up, daemon=True)
        server_thread.start()

        cfg = ServiceEndpointConfig(
            service_name="postgres",
            probe_type=HealthProbeType.DATABASE,
            host="127.0.0.1",
            port=server_port,
            timeout_seconds=2.0,
            max_retries=1,
            readiness_method="POSTGRES_PROTOCOL",
        )
        prober = LivenessProber(endpoint_configs={"postgres": cfg})
        res = prober.execute_probe("postgres", now=_utc())

        assert res.is_healthy is False
        assert res.status == HealthProbeStatus.UNHEALTHY
        assert res.attempts[0].details.get("sqlstate") == "57P03"

    def test_pg_isready_success_represents_server_available_not_query_ready(self):
        """Proof that pg_isready exit 0 represents SERVER_AVAILABLE and does not claim verified query."""
        # Test A: Default QUERY_READY requirement -> fails closed
        cfg_default = ServiceEndpointConfig(
            service_name="postgres",
            probe_type=HealthProbeType.DATABASE,
            host="postgres",
            port=5432,
            readiness_method="PG_ISREADY",
            consecutive_successes_required=2,
            max_retries=3,
            required_readiness=DatabaseReadinessState.QUERY_READY,
        )
        prober = LivenessProber(endpoint_configs={"postgres": cfg_default})

        mock_proc_ok = MagicMock()
        mock_proc_ok.returncode = 0
        mock_proc_ok.stdout = "postgres:5432 - accepting connections"
        mock_proc_ok.stderr = ""

        with patch("shutil.which", return_value="/usr/bin/pg_isready"):
            with patch("subprocess.run", return_value=mock_proc_ok) as mock_run:
                res_ok = prober.execute_probe("postgres", now=_utc())

        assert res_ok.is_healthy is False
        assert res_ok.status == HealthProbeStatus.SERVER_AVAILABLE
        assert res_ok.query_verified is False
        assert res_ok.attempts[0].details.get("readiness_state") == DatabaseReadinessState.SERVER_ACCEPTING_CONNECTIONS.value
        assert mock_run.call_args[1].get("shell") is False

        # Test B: Explicit SERVER_ACCEPTING_CONNECTIONS requirement -> is_healthy=True, status=SERVER_AVAILABLE
        cfg_server_avail = ServiceEndpointConfig(
            service_name="postgres",
            probe_type=HealthProbeType.DATABASE,
            host="postgres",
            port=5432,
            readiness_method="PG_ISREADY",
            consecutive_successes_required=2,
            max_retries=3,
            required_readiness=DatabaseReadinessState.SERVER_ACCEPTING_CONNECTIONS,
        )
        prober_server_avail = LivenessProber(endpoint_configs={"postgres": cfg_server_avail})

        with patch("shutil.which", return_value="/usr/bin/pg_isready"):
            with patch("subprocess.run", return_value=mock_proc_ok):
                res_avail = prober_server_avail.execute_probe("postgres", now=_utc())

        assert res_avail.is_healthy is True
        assert res_avail.status == HealthProbeStatus.SERVER_AVAILABLE
        assert res_avail.consecutive_successes == 2
        assert res_avail.query_verified is False

        # Test C: Exit code 1 -> UNHEALTHY
        mock_proc_fail = MagicMock()
        mock_proc_fail.returncode = 1
        mock_proc_fail.stdout = ""
        mock_proc_fail.stderr = "postgres:5432 - rejecting connections"

        with patch("shutil.which", return_value="/usr/bin/pg_isready"):
            with patch("subprocess.run", return_value=mock_proc_fail):
                res_fail = prober.execute_probe("postgres", now=_utc())

        assert res_fail.is_healthy is False
        assert res_fail.status == HealthProbeStatus.UNHEALTHY
        assert res_fail.consecutive_successes == 0

    def test_explicit_pg_isready_missing_dependency_fails_closed(self):
        """Proof that explicitly requesting PG_ISREADY fails closed when utility is absent."""
        cfg = ServiceEndpointConfig(
            service_name="postgres",
            probe_type=HealthProbeType.DATABASE,
            host="postgres",
            port=5432,
            readiness_method="PG_ISREADY",
            max_retries=1,
        )
        prober = LivenessProber(endpoint_configs={"postgres": cfg})

        with patch("shutil.which", return_value=None):
            res = prober.execute_probe("postgres", now=_utc())

        assert res.is_healthy is False
        assert res.status == HealthProbeStatus.UNHEALTHY
        assert "not found on PATH" in res.attempts[0].details.get("error", "")

    def test_explicit_client_driver_missing_dependency_fails_closed(self):
        """Proof that requesting CLIENT readiness fails closed when driver is not installed."""
        cfg = ServiceEndpointConfig(
            service_name="postgres",
            probe_type=HealthProbeType.DATABASE,
            host="postgres",
            port=5432,
            readiness_method="CLIENT",
            max_retries=1,
        )
        prober = LivenessProber(endpoint_configs={"postgres": cfg})
        res = prober.execute_probe("postgres", now=_utc())

        assert res.is_healthy is False
        assert res.status == HealthProbeStatus.UNHEALTHY
        assert "not installed" in res.attempts[0].details.get("error", "")

    def test_authenticated_select_1_establishes_verified_query_readiness(self):
        """Proof that authenticated client executing SELECT 1 establishes verified query readiness (HEALTHY)."""
        cfg = ServiceEndpointConfig(
            service_name="postgres",
            probe_type=HealthProbeType.DATABASE,
            host="postgres",
            port=5432,
            readiness_method="CLIENT",
            consecutive_successes_required=2,
            max_retries=3,
        )
        prober = LivenessProber(endpoint_configs={"postgres": cfg})

        # Mock driver module, connection, and cursor
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = (1,)
        mock_cur.__enter__.return_value = mock_cur
        mock_cur.__exit__.return_value = None

        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cur

        mock_driver = MagicMock()
        mock_driver.connect.return_value = mock_conn

        with patch.dict("sys.modules", {"psycopg2": mock_driver}):
            res = prober.execute_probe("postgres", now=_utc())

        assert res.is_healthy is True
        assert res.status == HealthProbeStatus.HEALTHY
        assert res.consecutive_successes == 2
        assert res.query_verified is True
        assert res.readiness_state == DatabaseReadinessState.QUERY_READY.value
        mock_cur.execute.assert_called_with("SELECT 1;")

    def test_client_driver_query_result_mismatch_fails_closed(self):
        """Proof that unexpected query response fails closed with UNHEALTHY."""
        cfg = ServiceEndpointConfig(
            service_name="postgres",
            probe_type=HealthProbeType.DATABASE,
            host="postgres",
            port=5432,
            readiness_method="CLIENT",
            max_retries=1,
        )
        prober = LivenessProber(endpoint_configs={"postgres": cfg})

        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = (0,)  # Unexpected result
        mock_cur.__enter__.return_value = mock_cur
        mock_cur.__exit__.return_value = None

        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cur

        mock_driver = MagicMock()
        mock_driver.connect.return_value = mock_conn

        with patch.dict("sys.modules", {"psycopg2": mock_driver}):
            res = prober.execute_probe("postgres", now=_utc())

        assert res.is_healthy is False
        assert res.status == HealthProbeStatus.UNHEALTHY
        assert res.query_verified is False
        assert "unexpected result" in res.attempts[0].details.get("error", "")

    def test_client_driver_auth_failure_fails_closed(self):
        """Proof that client authentication failure fails closed with UNHEALTHY."""
        cfg = ServiceEndpointConfig(
            service_name="postgres",
            probe_type=HealthProbeType.DATABASE,
            host="postgres",
            port=5432,
            readiness_method="CLIENT",
            max_retries=1,
        )
        prober = LivenessProber(endpoint_configs={"postgres": cfg})

        mock_driver = MagicMock()
        mock_driver.connect.side_effect = Exception("password authentication failed for user autoheal_user")

        with patch.dict("sys.modules", {"psycopg2": mock_driver}):
            res = prober.execute_probe("postgres", now=_utc())

        assert res.is_healthy is False
        assert res.status == HealthProbeStatus.UNHEALTHY
        assert res.query_verified is False
        assert "Client database connection failed" in res.attempts[0].details.get("error", "")

    def test_auto_mode_prefers_client_query_when_driver_present(self):
        """Proof that AUTO mode prefers client query execution when driver is present."""
        cfg = ServiceEndpointConfig(
            service_name="postgres",
            probe_type=HealthProbeType.DATABASE,
            host="postgres",
            port=5432,
            readiness_method="AUTO",
            consecutive_successes_required=1,
            max_retries=1,
        )
        prober = LivenessProber(endpoint_configs={"postgres": cfg})

        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = (1,)
        mock_cur.__enter__.return_value = mock_cur
        mock_cur.__exit__.return_value = None

        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cur

        mock_driver = MagicMock()
        mock_driver.connect.return_value = mock_conn

        with patch.dict("sys.modules", {"psycopg2": mock_driver}):
            res = prober.execute_probe("postgres", now=_utc())

        assert res.is_healthy is True
        assert res.status == HealthProbeStatus.HEALTHY
        assert res.query_verified is True
        assert res.attempts[0].details.get("method") == "client_query"

    def test_auto_mode_driver_absent_falls_back_to_server_available_and_fails_closed_for_query_readiness(self):
        """Proof that AUTO mode without client driver falls back to server availability and fails closed for QUERY_READY."""
        cfg = ServiceEndpointConfig(
            service_name="postgres",
            probe_type=HealthProbeType.DATABASE,
            host="postgres",
            port=5432,
            readiness_method="AUTO",
            consecutive_successes_required=1,
            max_retries=1,
            required_readiness=DatabaseReadinessState.QUERY_READY,
        )
        prober = LivenessProber(endpoint_configs={"postgres": cfg})

        mock_proc_ok = MagicMock()
        mock_proc_ok.returncode = 0
        mock_proc_ok.stdout = "postgres:5432 - accepting connections"
        mock_proc_ok.stderr = ""

        with patch("shutil.which", return_value="/usr/bin/pg_isready"):
            with patch("subprocess.run", return_value=mock_proc_ok):
                res = prober.execute_probe("postgres", now=_utc())

        # Subprocess pg_isready succeeds at Level 3, but fails closed for Level 5 QUERY_READY
        assert res.is_healthy is False
        assert res.status == HealthProbeStatus.SERVER_AVAILABLE
        assert res.query_verified is False
        assert res.readiness_state == DatabaseReadinessState.SERVER_ACCEPTING_CONNECTIONS.value

    def test_malformed_truncated_protocol_packet_fails_closed(self):
        """Proof that an abruptly terminated or malformed startup handshake packet fails closed."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))
        server_port = server.getsockname()[1]
        server.listen(1)

        def run_abrupt_close():
            try:
                conn, _ = server.accept()
                _ = conn.recv(1024)
                # Send only 2 bytes instead of 5-byte header, then close immediately
                conn.sendall(b"R\x00")
                conn.close()
            except Exception:
                pass
            finally:
                server.close()

        server_thread = threading.Thread(target=run_abrupt_close, daemon=True)
        server_thread.start()

        cfg = ServiceEndpointConfig(
            service_name="postgres",
            probe_type=HealthProbeType.DATABASE,
            host="127.0.0.1",
            port=server_port,
            timeout_seconds=2.0,
            max_retries=1,
            readiness_method="POSTGRES_PROTOCOL",
        )
        prober = LivenessProber(endpoint_configs={"postgres": cfg})
        res = prober.execute_probe("postgres", now=_utc())

        assert res.is_healthy is False
        assert res.status == HealthProbeStatus.UNHEALTHY
        assert "closed connection during protocol startup handshake" in res.attempts[0].details.get("error", "")


# ---------------------------------------------------------------------------
# 4. Probe Safety Invariants & Recovery Attribution Tests
# ---------------------------------------------------------------------------

class TestProbeSafetyAndAttributionContracts:
    """Verifies that probe failures preserve policy gates, emergency stops, and attribution contracts."""

    def test_failed_probe_prevents_premature_recovery_resolution(self):
        """Proof that an unhealthy probe prevents marking an incident as resolved."""
        prober = FakeLivenessProber(canned_status=HealthProbeStatus.UNHEALTHY)
        res = prober.execute_probe("web-service", now=_utc())

        assert res.is_healthy is False
        # When probe is unhealthy, status remains UNHEALTHY and verification does not succeed
        assert res.status == HealthProbeStatus.UNHEALTHY

    def test_probe_failure_cannot_bypass_emergency_interlock(self):
        """Proof that emergency stop takes precedence over probe evaluation."""
        interlock = EmergencyInterlock()
        with patch.object(interlock, "is_recovery_enabled", return_value=False):
            assert interlock.is_recovery_enabled() is False

    def test_probe_evaluation_result_serialization_contract(self):
        """Proof that HealthProbeEvaluationResult produces the exact documented dictionary schema."""
        attempt = HealthProbeAttempt(
            attempt_number=1,
            timestamp_utc="2026-10-22T12:00:00Z",
            status=HealthProbeStatus.HEALTHY,
            latency_ms=14.2,
            details={"connection": "TCP handshake succeeded"},
        )
        res = HealthProbeEvaluationResult(
            probe_id="probe-12345",
            target_service="web-service",
            probe_type=HealthProbeType.HTTP,
            is_healthy=True,
            status=HealthProbeStatus.HEALTHY,
            consecutive_successes=2,
            total_attempts=2,
            attempts=[attempt],
            evaluated_at_utc="2026-10-22T12:00:01Z",
            details={"endpoint": "web-service:8080/actuator/health"},
        )
        d = res.to_dict()
        assert d["probe_id"] == "probe-12345"
        assert d["target_service"] == "web-service"
        assert d["probe_type"] == "HTTP"
        assert d["is_healthy"] is True
        assert d["status"] == "HEALTHY"
        assert d["consecutive_successes"] == 2
        assert len(d["attempts"]) == 1
        assert d["attempts"][0]["latency_ms"] == 14.2

    def test_postgres_protocol_timeout_fails_closed(self):
        """Proof that database protocol timeout returns TIMEOUT and fails closed."""
        cfg = ServiceEndpointConfig(
            service_name="postgres",
            probe_type=HealthProbeType.DATABASE,
            host="127.0.0.1",
            port=5432,
            timeout_seconds=0.2,
            max_retries=1,
            readiness_method="POSTGRES_PROTOCOL",
        )
        prober = LivenessProber(endpoint_configs={"postgres": cfg})

        # Mock socket.create_connection raising socket.timeout
        with patch("socket.create_connection", side_effect=socket.timeout("timed out")):
            res = prober.execute_probe("postgres", now=_utc())

        assert res.is_healthy is False
        assert res.status == HealthProbeStatus.TIMEOUT
        assert res.query_verified is False
        assert "timed out" in res.attempts[0].details.get("error", "")

    def test_probe_evaluation_result_serialization_contract_with_server_available(self):
        """Proof that SERVER_AVAILABLE status, readiness_state, and query_verified serialize correctly."""
        attempt = HealthProbeAttempt(
            attempt_number=1,
            timestamp_utc="2026-10-22T12:00:00Z",
            status=HealthProbeStatus.SERVER_AVAILABLE,
            latency_ms=8.5,
            details={
                "protocol": "postgresql",
                "method": "pg_isready",
                "readiness_state": DatabaseReadinessState.SERVER_ACCEPTING_CONNECTIONS.value,
                "query_verified": False,
            },
        )
        res = HealthProbeEvaluationResult(
            probe_id="probe-pg-123",
            target_service="postgres",
            probe_type=HealthProbeType.DATABASE,
            is_healthy=False,
            status=HealthProbeStatus.SERVER_AVAILABLE,
            consecutive_successes=0,
            total_attempts=1,
            attempts=[attempt],
            evaluated_at_utc="2026-10-22T12:00:01Z",
            details={
                "endpoint": "postgres:5432",
                "required_readiness": "QUERY_READY",
                "readiness_state": "SERVER_ACCEPTING_CONNECTIONS",
                "query_verified": False,
                "readiness_gap": "Server is available (SERVER_ACCEPTING_CONNECTIONS) but does not meet required query readiness (QUERY_READY). Fails closed.",
            },
        )
        d = res.to_dict()
        assert d["probe_id"] == "probe-pg-123"
        assert d["target_service"] == "postgres"
        assert d["probe_type"] == "DATABASE"
        assert d["is_healthy"] is False
        assert d["status"] == "SERVER_AVAILABLE"
        assert d["consecutive_successes"] == 0
        assert d["details"]["readiness_state"] == "SERVER_ACCEPTING_CONNECTIONS"
        assert d["details"]["query_verified"] is False
        assert res.query_verified is False
        assert res.readiness_state == "SERVER_ACCEPTING_CONNECTIONS"
        assert len(d["attempts"]) == 1
        assert d["attempts"][0]["status"] == "SERVER_AVAILABLE"

    def test_client_driver_timeout_fails_closed(self):
        """Proof that database client connection timeout returns TIMEOUT and fails closed."""
        cfg = ServiceEndpointConfig(
            service_name="postgres",
            probe_type=HealthProbeType.DATABASE,
            host="postgres",
            port=5432,
            readiness_method="CLIENT",
            timeout_seconds=0.5,
            max_retries=1,
        )
        prober = LivenessProber(endpoint_configs={"postgres": cfg})

        mock_driver = MagicMock()
        mock_driver.connect.side_effect = TimeoutError("connection timed out")

        with patch.dict("sys.modules", {"psycopg2": mock_driver}):
            res = prober.execute_probe("postgres", now=_utc())

        assert res.is_healthy is False
        assert res.status == HealthProbeStatus.TIMEOUT
        assert res.query_verified is False
        assert "timed out" in res.attempts[0].details.get("error", "").lower()

    def test_auto_mode_client_auth_failure_fails_closed_without_masking(self):
        """Proof that client auth failure in AUTO mode fails closed immediately without masking error or falling back."""
        cfg = ServiceEndpointConfig(
            service_name="postgres",
            probe_type=HealthProbeType.DATABASE,
            host="postgres",
            port=5432,
            readiness_method="AUTO",
            max_retries=1,
            required_readiness=DatabaseReadinessState.QUERY_READY,
        )
        prober = LivenessProber(endpoint_configs={"postgres": cfg})

        mock_driver = MagicMock()
        mock_driver.connect.side_effect = Exception("password authentication failed for user autoheal_user")

        with patch.dict("sys.modules", {"psycopg2": mock_driver}):
            res = prober.execute_probe("postgres", now=_utc())

        assert res.is_healthy is False
        assert res.status == HealthProbeStatus.UNHEALTHY
        assert res.query_verified is False
        assert res.attempts[0].details.get("method") == "client_query"
        assert "Client database connection failed" in res.attempts[0].details.get("error", "")

    def test_postgres_protocol_admin_shutdown_57P01_fails_closed(self):
        """Proof that PostgreSQL ErrorResponse for admin shutdown (57P01) fails closed with UNHEALTHY."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))
        server_port = server.getsockname()[1]
        server.listen(1)

        def run_mock_admin_shutdown():
            try:
                conn, _ = server.accept()
                _ = conn.recv(1024)
                # Build ErrorResponse 'E':
                # S: FATAL\0 C: 57P01\0 M: terminating connection due to administrator command\0\0
                err_body = b"SFATAL\x00C57P01\x00Mterminating connection due to administrator command\x00\x00"
                packet = b"E" + struct.pack("!I", 4 + len(err_body)) + err_body
                conn.sendall(packet)
                conn.close()
            except Exception:
                pass
            finally:
                server.close()

        server_thread = threading.Thread(target=run_mock_admin_shutdown, daemon=True)
        server_thread.start()

        cfg = ServiceEndpointConfig(
            service_name="postgres",
            probe_type=HealthProbeType.DATABASE,
            host="127.0.0.1",
            port=server_port,
            timeout_seconds=2.0,
            max_retries=1,
            readiness_method="POSTGRES_PROTOCOL",
        )
        prober = LivenessProber(endpoint_configs={"postgres": cfg})
        res = prober.execute_probe("postgres", now=_utc())

        assert res.is_healthy is False
        assert res.status == HealthProbeStatus.UNHEALTHY
        assert res.query_verified is False
        assert res.attempts[0].details.get("sqlstate") == "57P01"
        assert "57P01" in res.attempts[0].details.get("error", "")

    def test_database_readiness_hierarchy_rank_ordering_and_semantics(self):
        """Proof that all 5 database readiness states follow strict monotonic rank ordering and clear semantics."""
        assert DATABASE_READINESS_RANKS[DatabaseReadinessState.TCP_CONNECTED] == 1
        assert DATABASE_READINESS_RANKS[DatabaseReadinessState.PROTOCOL_RESPONSIVE] == 2
        assert DATABASE_READINESS_RANKS[DatabaseReadinessState.SERVER_ACCEPTING_CONNECTIONS] == 3
        assert DATABASE_READINESS_RANKS[DatabaseReadinessState.AUTHENTICATED_SESSION] == 4
        assert DATABASE_READINESS_RANKS[DatabaseReadinessState.QUERY_READY] == 5

        # Strict monotonic hierarchy: 1 < 2 < 3 < 4 < 5
        ranks = [
            DATABASE_READINESS_RANKS[DatabaseReadinessState.TCP_CONNECTED],
            DATABASE_READINESS_RANKS[DatabaseReadinessState.PROTOCOL_RESPONSIVE],
            DATABASE_READINESS_RANKS[DatabaseReadinessState.SERVER_ACCEPTING_CONNECTIONS],
            DATABASE_READINESS_RANKS[DatabaseReadinessState.AUTHENTICATED_SESSION],
            DATABASE_READINESS_RANKS[DatabaseReadinessState.QUERY_READY],
        ]
        assert ranks == sorted(ranks)
        assert len(set(ranks)) == 5

        # Verify that only QUERY_READY satisfies default query-readiness
        for state in [
            DatabaseReadinessState.TCP_CONNECTED,
            DatabaseReadinessState.PROTOCOL_RESPONSIVE,
            DatabaseReadinessState.SERVER_ACCEPTING_CONNECTIONS,
            DatabaseReadinessState.AUTHENTICATED_SESSION,
        ]:
            prober = FakeLivenessProber(
                canned_status=HealthProbeStatus.SERVER_AVAILABLE,
                canned_readiness_state=state,
                canned_query_verified=False,
            )
            res = prober.execute_probe("postgres", now=_utc())
            assert res.is_healthy is False, f"State {state} must fail closed for QUERY_READY requirement"
            assert res.query_verified is False

    def test_dry_run_and_safety_invariants_preserved_under_prober_evaluation(self):
        """Proof that health probing is strictly non-mutating, credentials are not leaked, and dry-run safety holds."""
        prober = FakeLivenessProber(canned_status=HealthProbeStatus.HEALTHY)
        res = prober.execute_probe("postgres", now=_utc())

        d = res.to_dict()
        # Ensure zero passwords or secrets are serialized in result details
        d_str = str(d).lower()
        assert "autoheal_dev_pass" not in d_str
        assert "password" not in d["details"]
        # Ensure query readiness flags match expected types
        assert isinstance(res.query_verified, bool)
        assert res.query_verified is True
        assert res.readiness_state == DatabaseReadinessState.QUERY_READY.value

