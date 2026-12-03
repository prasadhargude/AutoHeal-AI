"""Active Health Probing and Verification Engine for AutoHeal AI (Phase C).

Implements Stage 2 active health probing across HTTP, TCP, and Database endpoints,
supporting configurable service addresses, finite timeouts, bounded retries,
and consecutive healthy check requirements.

Safety Invariants:
- Never hardcodes or assumes 'localhost' points to a containerized service.
- Requires consecutive healthy probe outcomes before verifying recovery.
- Preserves explicit distinctions between AUTHENTIC_REMEDIATION,
  INDEPENDENT_EXTERNAL_RECOVERY, SIMULATED_UNATTRIBUTED, and ESCALATION.
- Uses injected fake probe handlers in tests to avoid contacting live infrastructure.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime
from enum import Enum
import logging
import os
import shutil
import socket
import struct
import subprocess
from typing import Any, Callable, Dict, List, Optional, Tuple
import urllib.request
import urllib.error
import uuid

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Enums and Typed Contracts
# ---------------------------------------------------------------------------

class HealthProbeType(str, Enum):
    """Supported active health probe protocols."""
    HTTP = "HTTP"
    TCP = "TCP"
    DATABASE = "DATABASE"


class HealthProbeStatus(str, Enum):
    """Explicit outcome of an individual health probe attempt."""
    HEALTHY = "HEALTHY"
    SERVER_AVAILABLE = "SERVER_AVAILABLE"
    UNHEALTHY = "UNHEALTHY"
    TIMEOUT = "TIMEOUT"
    UNKNOWN = "UNKNOWN"


class DatabaseReadinessState(str, Enum):
    """Explicit database readiness hierarchy tiers.

    Tiers:
    1. TCP_CONNECTED: Socket connection established; no protocol interaction.
    2. PROTOCOL_RESPONSIVE: Server responded to Postgres startup packet with auth challenge (e.g. SASL, MD5).
    3. SERVER_ACCEPTING_CONNECTIONS: pg_isready confirmed server is accepting connections.
    4. AUTHENTICATED_SESSION: Database client completed authentication handshake (or AuthOk received).
    5. QUERY_READY: Verified read-only 'SELECT 1' execution succeeded.
    """
    TCP_CONNECTED = "TCP_CONNECTED"
    PROTOCOL_RESPONSIVE = "PROTOCOL_RESPONSIVE"
    SERVER_ACCEPTING_CONNECTIONS = "SERVER_ACCEPTING_CONNECTIONS"
    AUTHENTICATED_SESSION = "AUTHENTICATED_SESSION"
    QUERY_READY = "QUERY_READY"


DATABASE_READINESS_RANKS: Dict[DatabaseReadinessState, int] = {
    DatabaseReadinessState.TCP_CONNECTED: 1,
    DatabaseReadinessState.PROTOCOL_RESPONSIVE: 2,
    DatabaseReadinessState.SERVER_ACCEPTING_CONNECTIONS: 3,
    DatabaseReadinessState.AUTHENTICATED_SESSION: 4,
    DatabaseReadinessState.QUERY_READY: 5,
}


@dataclass(frozen=True)
class ServiceEndpointConfig:
    """Configured target endpoint specification. Never defaults to localhost."""

    service_name: str
    probe_type: HealthProbeType
    host: str
    port: int
    path: str = "/health"
    timeout_seconds: float = 5.0
    expected_status_code: int = 200
    consecutive_successes_required: int = 2
    max_retries: int = 3
    retry_interval_seconds: float = 1.0
    db_user: Optional[str] = None
    db_name: Optional[str] = None
    readiness_method: str = "AUTO"  # "AUTO", "POSTGRES_PROTOCOL", "PG_ISREADY", "CLIENT"
    required_readiness: DatabaseReadinessState = DatabaseReadinessState.QUERY_READY

    def get_required_readiness(self) -> DatabaseReadinessState:
        """Resolve required readiness state safely regardless of whether enum or string was passed."""
        if isinstance(self.required_readiness, DatabaseReadinessState):
            return self.required_readiness
        try:
            return DatabaseReadinessState(str(self.required_readiness))
        except (ValueError, KeyError):
            return DatabaseReadinessState.QUERY_READY


# Configured default endpoints for services in docker-compose environment
DEFAULT_ENDPOINT_CONFIGS: Dict[str, ServiceEndpointConfig] = {
    "web-service": ServiceEndpointConfig(
        service_name="web-service",
        probe_type=HealthProbeType.HTTP,
        host="web-service",
        port=8080,
        path="/actuator/health",
        expected_status_code=200,
        consecutive_successes_required=2,
    ),
    "ai-service": ServiceEndpointConfig(
        service_name="ai-service",
        probe_type=HealthProbeType.HTTP,
        host="ai-service",
        port=8000,
        path="/health",
        expected_status_code=200,
        consecutive_successes_required=2,
    ),
    "api-gateway": ServiceEndpointConfig(
        service_name="api-gateway",
        probe_type=HealthProbeType.HTTP,
        host="api-gateway",
        port=3000,
        path="/health",
        expected_status_code=200,
        consecutive_successes_required=2,
    ),
    "postgres": ServiceEndpointConfig(
        service_name="postgres",
        probe_type=HealthProbeType.DATABASE,
        host="postgres",
        port=5432,
        path="",
        consecutive_successes_required=2,
        db_user="autoheal_user",
        db_name="autoheal",
        readiness_method="AUTO",
        required_readiness=DatabaseReadinessState.QUERY_READY,
    ),
    "prometheus": ServiceEndpointConfig(
        service_name="prometheus",
        probe_type=HealthProbeType.HTTP,
        host="prometheus",
        port=9090,
        path="/-/healthy",
        expected_status_code=200,
        consecutive_successes_required=2,
    ),
}


@dataclass
class HealthProbeAttempt:
    """Record of a single probe attempt."""

    attempt_number: int
    timestamp_utc: str
    status: HealthProbeStatus
    latency_ms: float
    details: Dict[str, Any]


@dataclass
class HealthProbeEvaluationResult:
    """Aggregated outcome of multi-attempt health probe sequence."""

    probe_id: str
    target_service: str
    probe_type: HealthProbeType
    is_healthy: bool
    status: HealthProbeStatus
    consecutive_successes: int
    total_attempts: int
    attempts: List[HealthProbeAttempt]
    evaluated_at_utc: str
    details: Dict[str, Any]

    @property
    def query_verified(self) -> bool:
        """Indicates whether application query readiness (SELECT 1) was verified."""
        return bool(self.details.get("query_verified", False))

    @property
    def readiness_state(self) -> Optional[str]:
        """Database readiness state tier achieved, if applicable."""
        return self.details.get("readiness_state")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "probe_id": self.probe_id,
            "target_service": self.target_service,
            "probe_type": self.probe_type.value,
            "is_healthy": self.is_healthy,
            "status": self.status.value,
            "consecutive_successes": self.consecutive_successes,
            "total_attempts": self.total_attempts,
            "evaluated_at_utc": self.evaluated_at_utc,
            "attempts": [
                {
                    "attempt": a.attempt_number,
                    "timestamp": a.timestamp_utc,
                    "status": a.status.value,
                    "latency_ms": round(a.latency_ms, 2),
                    "details": a.details,
                }
                for a in self.attempts
            ],
            "details": self.details,
        }


# ---------------------------------------------------------------------------
# Liveness Prober Protocol & Implementation
# ---------------------------------------------------------------------------

class LivenessProber:
    """Configurable active health prober."""

    def __init__(
        self,
        endpoint_configs: Optional[Dict[str, ServiceEndpointConfig]] = None,
        custom_probe_handler: Optional[Callable[[ServiceEndpointConfig], Tuple[HealthProbeStatus, float, Dict[str, Any]]]] = None,
    ) -> None:
        self.configs = endpoint_configs or dict(DEFAULT_ENDPOINT_CONFIGS)
        self.custom_probe_handler = custom_probe_handler

    def execute_probe(
        self,
        target_service: str,
        now: Optional[datetime.datetime] = None,
    ) -> HealthProbeEvaluationResult:
        """Execute bounded multi-attempt health probe requiring consecutive successes."""
        if now is None:
            now = datetime.datetime.now(datetime.timezone.utc)

        config = self.configs.get(target_service)
        if config is None:
            return HealthProbeEvaluationResult(
                probe_id=f"probe-{uuid.uuid4()}",
                target_service=target_service,
                probe_type=HealthProbeType.HTTP,
                is_healthy=False,
                status=HealthProbeStatus.UNKNOWN,
                consecutive_successes=0,
                total_attempts=0,
                attempts=[],
                evaluated_at_utc=now.isoformat(),
                details={"error": f"No endpoint configuration registered for target service '{target_service}'."},
            )

        attempts: List[HealthProbeAttempt] = []
        consecutive_successes = 0

        for attempt_idx in range(1, config.max_retries + 1):
            attempt_time = now.isoformat()

            if self.custom_probe_handler is not None:
                # Use injected test handler
                status, latency_ms, details = self.custom_probe_handler(config)
            else:
                # Execute real network probe
                status, latency_ms, details = self._dispatch_probe(config)

            attempts.append(
                HealthProbeAttempt(
                    attempt_number=attempt_idx,
                    timestamp_utc=attempt_time,
                    status=status,
                    latency_ms=latency_ms,
                    details=details,
                )
            )

            # Evaluate whether this attempt satisfies the configured readiness threshold
            is_attempt_qualifying = False
            if config.probe_type == HealthProbeType.DATABASE:
                required_readiness = config.get_required_readiness()
                required_rank = DATABASE_READINESS_RANKS.get(required_readiness, 5)

                achieved_state_str = details.get("readiness_state")
                achieved_rank = 0
                if achieved_state_str:
                    try:
                        achieved_rank = DATABASE_READINESS_RANKS.get(DatabaseReadinessState(achieved_state_str), 0)
                    except ValueError:
                        achieved_rank = 0
                elif status == HealthProbeStatus.HEALTHY:
                    achieved_rank = 5

                # For QUERY_READY (rank 5), status must be HEALTHY and query_verified must be True
                if required_rank == 5:
                    is_attempt_qualifying = (
                        status == HealthProbeStatus.HEALTHY
                        and achieved_rank >= 5
                        and details.get("query_verified", False) is True
                    )
                else:
                    # For lower thresholds (e.g. SERVER_ACCEPTING_CONNECTIONS or PROTOCOL_RESPONSIVE),
                    # SERVER_AVAILABLE or HEALTHY with sufficient rank satisfies criteria
                    is_attempt_qualifying = (
                        status in (HealthProbeStatus.HEALTHY, HealthProbeStatus.SERVER_AVAILABLE)
                        and achieved_rank >= required_rank
                    )
            else:
                is_attempt_qualifying = (status == HealthProbeStatus.HEALTHY)

            if is_attempt_qualifying:
                consecutive_successes += 1
                if consecutive_successes >= config.consecutive_successes_required:
                    # Target has satisfied consecutive qualifying threshold
                    break
            else:
                consecutive_successes = 0

        is_healthy = consecutive_successes >= config.consecutive_successes_required
        final_status = (
            attempts[-1].status
            if attempts
            else HealthProbeStatus.UNKNOWN
        )

        res_details: Dict[str, Any] = {
            "endpoint": f"{config.host}:{config.port}{config.path}",
            "consecutive_required": config.consecutive_successes_required,
            "consecutive_achieved": consecutive_successes,
        }
        if config.probe_type == HealthProbeType.DATABASE:
            req_rd = config.get_required_readiness()
            last_attempt_details = attempts[-1].details if attempts else {}
            res_details["required_readiness"] = req_rd.value
            res_details["readiness_state"] = last_attempt_details.get("readiness_state")
            res_details["query_verified"] = last_attempt_details.get("query_verified", False)
            if not is_healthy and final_status == HealthProbeStatus.SERVER_AVAILABLE:
                res_details["readiness_gap"] = (
                    f"Server is available ({res_details['readiness_state']}) but does not meet "
                    f"required query readiness ({req_rd.value}). Fails closed for recovery verification."
                )

        return HealthProbeEvaluationResult(
            probe_id=f"probe-{uuid.uuid4()}",
            target_service=target_service,
            probe_type=config.probe_type,
            is_healthy=is_healthy,
            status=final_status,
            consecutive_successes=consecutive_successes,
            total_attempts=len(attempts),
            attempts=attempts,
            evaluated_at_utc=now.isoformat(),
            details=res_details,
        )

    def _dispatch_probe(self, config: ServiceEndpointConfig) -> Tuple[HealthProbeStatus, float, Dict[str, Any]]:
        """Dispatch protocol-specific probe to the configured endpoint."""
        t_start = datetime.datetime.now(datetime.timezone.utc)

        if config.probe_type == HealthProbeType.HTTP:
            url = f"http://{config.host}:{config.port}{config.path}"
            req = urllib.request.Request(url, headers={"User-Agent": "AutoHeal-LivenessProber/1.0"})
            try:
                with urllib.request.urlopen(req, timeout=config.timeout_seconds) as resp:
                    latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
                    if resp.status == config.expected_status_code:
                        return HealthProbeStatus.HEALTHY, latency, {"status_code": resp.status}
                    return HealthProbeStatus.UNHEALTHY, latency, {"status_code": resp.status, "reason": "Status mismatch"}
            except urllib.error.HTTPError as exc:
                latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
                return HealthProbeStatus.UNHEALTHY, latency, {"status_code": exc.code, "error": str(exc)}
            except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
                latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
                return HealthProbeStatus.TIMEOUT, latency, {"error": str(exc)}
            except Exception as exc:
                latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
                return HealthProbeStatus.UNKNOWN, latency, {"error": str(exc)}

        elif config.probe_type == HealthProbeType.TCP:
            try:
                with socket.create_connection((config.host, config.port), timeout=config.timeout_seconds):
                    latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
                    return HealthProbeStatus.HEALTHY, latency, {"connection": "TCP handshake succeeded"}
            except (socket.timeout, TimeoutError):
                latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
                return HealthProbeStatus.TIMEOUT, latency, {"error": "TCP connection timed out"}
            except Exception as exc:
                latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
                return HealthProbeStatus.UNHEALTHY, latency, {"error": str(exc)}

        else:  # DATABASE
            return self._probe_database(config, t_start)

    def _probe_database(
        self,
        config: ServiceEndpointConfig,
        t_start: datetime.datetime,
    ) -> Tuple[HealthProbeStatus, float, Dict[str, Any]]:
        """Execute a genuine protocol-level database readiness probe.

        Safety and Verification Invariants:
        - NEVER reports HEALTHY on a raw TCP socket connection alone.
        - Verifies that PostgreSQL is ready to serve client queries via:
          1. Subprocess pg_isready utility (if present on system PATH and allowed by method).
          2. Installed Python database client driver (e.g. psycopg/psycopg2) executing 'SELECT 1'.
          3. Native PostgreSQL v3.0 wire protocol startup handshake.
        - Fails closed (UNHEALTHY/TIMEOUT) on connection refusal, timeouts, authentication rejection,
          database startup in progress (57P03), or unavailable dependencies.
        - Strictly read-only; zero DDL, DML, or mutations.
        - Sanitizes all secrets; never constructs unsafe shell commands or logs credentials.
        """
        user = config.db_user or os.getenv("POSTGRES_USER", "autoheal_user")
        db = config.db_name or os.getenv("POSTGRES_DB", "autoheal")
        method = config.readiness_method.upper()

        # 1. Prefer Installed Python DB client driver (psycopg / psycopg2) when query readiness is required
        # or when explicitly requested via CLIENT / PSYCOPG method.
        client_mod = None
        for mod_name in ("psycopg", "psycopg2"):
            try:
                client_mod = __import__(mod_name)
                break
            except ImportError:
                pass

        if method in ("CLIENT", "PSYCOPG") and client_mod is None:
            latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
            return HealthProbeStatus.UNHEALTHY, latency, {
                "protocol": "postgresql",
                "method": "client_query",
                "readiness_state": None,
                "query_verified": False,
                "error": "Required client driver (psycopg/psycopg2) not installed. Refusing fallback (fail-closed).",
            }

        if client_mod is not None and method in ("CLIENT", "PSYCOPG", "AUTO"):
            try:
                conn_kwargs: Dict[str, Any] = {
                    "host": config.host,
                    "port": config.port,
                    "user": user,
                    "dbname": db,
                    "connect_timeout": int(max(1, config.timeout_seconds)),
                }
                password = os.getenv("POSTGRES_PASSWORD")
                if password:
                    conn_kwargs["password"] = password
                conn = client_mod.connect(**conn_kwargs)
                try:
                    with conn.cursor() as cur:
                        cur.execute("SELECT 1;")
                        row = cur.fetchone()
                        latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
                        if row and row[0] == 1:
                            return HealthProbeStatus.HEALTHY, latency, {
                                "protocol": "postgresql",
                                "method": "client_query",
                                "status": "query_ready",
                                "readiness_state": DatabaseReadinessState.QUERY_READY.value,
                                "query_verified": True,
                            }
                        return HealthProbeStatus.UNHEALTHY, latency, {
                            "protocol": "postgresql",
                            "method": "client_query",
                            "readiness_state": DatabaseReadinessState.AUTHENTICATED_SESSION.value,
                            "query_verified": False,
                            "error": "Query 'SELECT 1' returned unexpected result",
                        }
                finally:
                    conn.close()
            except Exception as exc:
                latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
                err_str = str(exc)
                if (
                    isinstance(exc, (TimeoutError, socket.timeout))
                    or "timeout" in err_str.lower()
                    or "timed out" in err_str.lower()
                    or "timeout" in type(exc).__name__.lower()
                ):
                    return HealthProbeStatus.TIMEOUT, latency, {
                        "protocol": "postgresql",
                        "method": "client_query",
                        "readiness_state": None,
                        "query_verified": False,
                        "error": "Client database connection timed out",
                    }
                # When client driver is invoked (whether explicitly requested or in AUTO mode), connection failures fail closed
                if method in ("CLIENT", "PSYCOPG", "AUTO"):
                    return HealthProbeStatus.UNHEALTHY, latency, {
                        "protocol": "postgresql",
                        "method": "client_query",
                        "readiness_state": None,
                        "query_verified": False,
                        "error": f"Client database connection failed: {type(exc).__name__}",
                    }

        # 2. pg_isready utility execution (if requested or in AUTO mode when client is not available)
        pg_isready_bin = shutil.which("pg_isready")
        if method in ("PG_ISREADY", "AUTO") and pg_isready_bin is not None:
            cmd = [
                pg_isready_bin,
                "-h", config.host,
                "-p", str(config.port),
                "-t", str(int(max(1, config.timeout_seconds))),
            ]
            if user:
                cmd.extend(["-U", user])
            if db:
                cmd.extend(["-d", db])

            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=config.timeout_seconds,
                    shell=False,
                )
                latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
                if proc.returncode == 0:
                    # pg_isready confirms server is accepting connections (Level 3), NOT verified SELECT 1 query readiness
                    return HealthProbeStatus.SERVER_AVAILABLE, latency, {
                        "protocol": "postgresql",
                        "method": "pg_isready",
                        "status": "server_accepting_connections",
                        "readiness_state": DatabaseReadinessState.SERVER_ACCEPTING_CONNECTIONS.value,
                        "query_verified": False,
                        "target": f"{config.host}:{config.port}",
                    }
                else:
                    return HealthProbeStatus.UNHEALTHY, latency, {
                        "protocol": "postgresql",
                        "method": "pg_isready",
                        "readiness_state": None,
                        "query_verified": False,
                        "error": f"pg_isready exited with code {proc.returncode}: {proc.stderr.strip() or proc.stdout.strip()}",
                        "target": f"{config.host}:{config.port}",
                    }
            except subprocess.TimeoutExpired:
                latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
                return HealthProbeStatus.TIMEOUT, latency, {
                    "protocol": "postgresql",
                    "method": "pg_isready",
                    "readiness_state": None,
                    "query_verified": False,
                    "error": "pg_isready execution timed out",
                }
            except Exception as exc:
                latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
                return HealthProbeStatus.UNHEALTHY, latency, {
                    "protocol": "postgresql",
                    "method": "pg_isready",
                    "readiness_state": None,
                    "query_verified": False,
                    "error": str(exc),
                }

        # If user explicitly requested PG_ISREADY but binary is not found: fail closed
        if method == "PG_ISREADY":
            latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
            return HealthProbeStatus.UNHEALTHY, latency, {
                "protocol": "postgresql",
                "method": "pg_isready",
                "readiness_state": None,
                "query_verified": False,
                "error": "Required utility 'pg_isready' not found on PATH. Refusing fallback (fail-closed).",
            }

        # 3. Native PostgreSQL Wire Protocol 3.0 Startup Handshake (Standard for AUTO and POSTGRES_PROTOCOL)
        if method in ("AUTO", "POSTGRES_PROTOCOL"):
            try:
                user_bytes = user.encode("utf-8")
                db_bytes = db.encode("utf-8")
                params = b"user\x00" + user_bytes + b"\x00database\x00" + db_bytes + b"\x00\x00"
                # StartupMessage length includes length itself (4 bytes) + version (4 bytes) + params
                packet_len = 4 + 4 + len(params)
                # Protocol version 3.0: 196608 (0x00030000)
                startup_packet = struct.pack("!II", packet_len, 196608) + params

                with socket.create_connection((config.host, config.port), timeout=config.timeout_seconds) as sock:
                    sock.settimeout(config.timeout_seconds)
                    sock.sendall(startup_packet)

                    # Read message type (1 byte) and message length (4 bytes)
                    header = sock.recv(5)
                    latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0

                    if len(header) < 5:
                        return HealthProbeStatus.UNHEALTHY, latency, {
                            "protocol": "postgresql_v3",
                            "method": "protocol_handshake",
                            "readiness_state": DatabaseReadinessState.TCP_CONNECTED.value,
                            "query_verified": False,
                            "error": "PostgreSQL closed connection during protocol startup handshake",
                        }

                    msg_type = header[0:1]
                    msg_len = struct.unpack("!I", header[1:5])[0]
                    body = sock.recv(msg_len - 4) if msg_len > 4 else b""

                    # Backend responds with 'R' for Authentication request
                    if msg_type == b"R":
                        auth_type = struct.unpack("!I", body[:4])[0] if len(body) >= 4 else -1
                        auth_names = {0: "AuthOk", 3: "CleartextPassword", 5: "MD5Password", 10: "SASL"}
                        auth_name = auth_names.get(auth_type, f"AuthRequest({auth_type})")
                        # NOTE: An authentication challenge (or AuthOk response) confirms protocol responsiveness
                        # and server availability (Level 2/4), but DOES NOT establish verified query readiness (SELECT 1).
                        # Returns SERVER_AVAILABLE with query_verified=False.
                        readiness = (
                            DatabaseReadinessState.AUTHENTICATED_SESSION.value
                            if auth_type == 0
                            else DatabaseReadinessState.PROTOCOL_RESPONSIVE.value
                        )
                        return HealthProbeStatus.SERVER_AVAILABLE, latency, {
                            "protocol": "postgresql_v3",
                            "method": "protocol_handshake",
                            "status": "protocol_responsive",
                            "readiness_state": readiness,
                            "query_verified": False,
                            "auth_response": auth_name,
                        }

                    elif msg_type == b"E":
                        # Backend returned ErrorResponse packet. Parse SQLSTATE error fields.
                        err_fields: Dict[str, str] = {}
                        idx = 0
                        while idx < len(body):
                            field_code = body[idx:idx + 1]
                            if field_code == b"\x00":
                                break
                            idx += 1
                            null_pos = body.find(b"\x00", idx)
                            if null_pos != -1:
                                val = body[idx:null_pos].decode("utf-8", errors="replace")
                                err_fields[field_code.decode("ascii", errors="replace")] = val
                                idx = null_pos + 1
                            else:
                                break

                        sqlstate = err_fields.get("C", "UNKNOWN")
                        err_msg = err_fields.get("M", "Database returned ErrorResponse")

                        # 57P03: ERRCODE_CANNOT_CONNECT_NOW (server is starting up or in recovery)
                        # 57P01: admin shutdown
                        # Authentication failures or refusal fail closed
                        return HealthProbeStatus.UNHEALTHY, latency, {
                            "protocol": "postgresql_v3",
                            "method": "protocol_handshake",
                            "readiness_state": None,
                            "query_verified": False,
                            "sqlstate": sqlstate,
                            "error": f"Database rejected connection: {err_msg} ({sqlstate})",
                        }

                    else:
                        return HealthProbeStatus.UNHEALTHY, latency, {
                            "protocol": "postgresql_v3",
                            "method": "protocol_handshake",
                            "readiness_state": None,
                            "query_verified": False,
                            "error": f"Non-PostgreSQL or unexpected protocol response: {msg_type!r}",
                        }

            except (socket.timeout, TimeoutError):
                latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
                return HealthProbeStatus.TIMEOUT, latency, {
                    "protocol": "postgresql_v3",
                    "method": "protocol_handshake",
                    "readiness_state": None,
                    "query_verified": False,
                    "error": "Database protocol connection timed out",
                }
            except Exception as exc:
                latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
                return HealthProbeStatus.UNHEALTHY, latency, {
                    "protocol": "postgresql_v3",
                    "method": "protocol_handshake",
                    "readiness_state": None,
                    "query_verified": False,
                    "error": str(exc),
                }

        # Fallback if unknown readiness method: fail closed
        latency = (datetime.datetime.now(datetime.timezone.utc) - t_start).total_seconds() * 1000.0
        return HealthProbeStatus.UNHEALTHY, latency, {
            "error": f"Unsupported database readiness method '{config.readiness_method}'. Fail-closed.",
        }


# ---------------------------------------------------------------------------
# Fake Liveness Prober for Tests
# ---------------------------------------------------------------------------

class FakeLivenessProber(LivenessProber):
    """Deterministic fake prober for test automation without network dependency."""

    def __init__(
        self,
        canned_status: HealthProbeStatus = HealthProbeStatus.HEALTHY,
        canned_latency_ms: float = 15.0,
        fails_remaining: int = 0,
        canned_readiness_state: Optional[DatabaseReadinessState] = None,
        canned_query_verified: Optional[bool] = None,
    ) -> None:
        self.canned_status = canned_status
        self.canned_latency_ms = canned_latency_ms
        self.fails_remaining = fails_remaining
        self.canned_readiness_state = canned_readiness_state
        self.canned_query_verified = canned_query_verified
        super().__init__(custom_probe_handler=self._fake_handler)

    def _fake_handler(self, config: ServiceEndpointConfig) -> Tuple[HealthProbeStatus, float, Dict[str, Any]]:
        if self.fails_remaining > 0:
            self.fails_remaining -= 1
            return HealthProbeStatus.UNHEALTHY, 50.0, {
                "fake_failure": "Simulated probe failure",
                "readiness_state": None,
                "query_verified": False,
            }

        details: Dict[str, Any] = {"fake_response": "OK"}
        if config.probe_type == HealthProbeType.DATABASE:
            if self.canned_status == HealthProbeStatus.HEALTHY:
                details["readiness_state"] = (
                    self.canned_readiness_state.value
                    if self.canned_readiness_state
                    else DatabaseReadinessState.QUERY_READY.value
                )
                details["query_verified"] = (
                    self.canned_query_verified
                    if self.canned_query_verified is not None
                    else True
                )
            elif self.canned_status == HealthProbeStatus.SERVER_AVAILABLE:
                details["readiness_state"] = (
                    self.canned_readiness_state.value
                    if self.canned_readiness_state
                    else DatabaseReadinessState.SERVER_ACCEPTING_CONNECTIONS.value
                )
                details["query_verified"] = (
                    self.canned_query_verified
                    if self.canned_query_verified is not None
                    else False
                )
            else:
                details["readiness_state"] = (
                    self.canned_readiness_state.value
                    if self.canned_readiness_state
                    else None
                )
                details["query_verified"] = False

        return self.canned_status, self.canned_latency_ms, details
